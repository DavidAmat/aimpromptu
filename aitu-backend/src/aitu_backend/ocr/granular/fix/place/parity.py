# Copied from aitu-backend/ocr/lab/granular/fix/place/parity.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""The parity step (3B.4.5, family E): a head beyond the staff whose scene place is even (on a ledger line) with no ledger line through its middle in the ink hangs in the space next to the last real line: its place is odd.

A post hoc step on the scene (scene JSON + image in, scene JSON out; the step is the switch: not running it is the base). For each head with an even place beyond the five lines (place <= -2 or >= 10):
look at the ink just left and right of the head's box for a ledger line at the head's height; a real line runs on BOTH sides of its head. No line on both sides -> the place moves one step to the odd place nearest
the float place of the ink (``Ink.place_in`` on the chain of ledger lines), a tie toward the staff. A head with a line through it keeps its place. A small head (a grace head) keeps its place when a line shows on ONE side
(``small_one_side``, 3B.4.7): its ledger line is short and often faint or broken on the other side.

    cd aitu-backend && PYTHONPATH=ocr CUDA_VISIBLE_DEVICES= taskset -c 26-27 .venv/bin/python -m aitu_backend.ocr.granular.fix.place.parity --split val --src <scene root> --out <trial folder>

Writes ``<out>/lineas-<split>``, ``<out>/crops-<split>``, ``index-<split>.json`` and ``parity-moves-<split>.json``. The shared root (and the source root) is never written.
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
import time
from pathlib import Path

import cv2
import numpy as np
from scipy.ndimage import map_coordinates

from ...scene import assemble as A
from ...scene import crop as C
from ...scene.ledger_posthoc import staffs_of

# --- the thresholds (the values of the prototype that measured ~24 of the 28 wrong scene-ledger heads on train and val)
STRIP_START = 2.0  # px between the head's box edge and the strip: the box edge is not the ink edge, the head's own rim must not count as a line
STRIP_W = 0.35  # spaces: width of the strip beside the head (as ``ink.LEDGER_W``)
WINDOW = 0.2  # spaces above and below the head's centre in which the line may run (a line goes through the middle of the head)
CONTRAST_EXT = 0.3  # spaces: the rows above and below a row that give its background (as ``ink.ledger_response``)
THR = 40.0  # grey levels of contrast of a row over its background: a line (as ``ink.LEDGER_THR``); the stronger side counts here, the raw ink guards the weaker one
RAW_MIN = 60.0  # grey levels of mean ink in the row on the WEAKER side: a real ledger line runs on both sides of its head, a stem or a beam edge on one
D_MIN = 0.3  # half spaces: the ink's float place must stand at least this far from the even place (the scene rounded it to that place: a float within 0.3 of it is a head on a line the chain found; calibration: 0 of 21 fixed heads
# on train + val, one at 0.02, stood nearer than 0.3 while 71 of 75 broken heads did, the chain's line being there even where the strips see none)
SMALL_ONE_SIDE = 1.0  # 1: a small head (grace, ``small`` in the scene) keeps its place when a line shows on ONE side: its ledger line is short and often broken or faint on the other side (gtrain liszt rhapsodies p0109 l2 h54 and p0025 l3 h26,
# moved wrongly with the both-sides test; one side only for every head lost 2 of 3 gval fixes, 1 of 3 on pdev and 5 of 15 on train, so it stays a rule of small heads); 0: both sides, as any head
PX_STEP = 2.0  # px between the columns of a strip
MIN_COLS = 3  # a strip with fewer columns (the image's edge) shows no line: a real line must run on both sides
OUTSIDE_MIN, OUTSIDE_MAX = -2, 10  # even places on a ledger line: <= -2 below the staff, >= 10 above it (0 and 8 are the staff's own outer lines)

DEFAULTS = {
    "strip_start": STRIP_START,
    "strip_w": STRIP_W,
    "window": WINDOW,
    "thr": THR,
    "raw_min": RAW_MIN,
    "d_min": D_MIN,
    "small_one_side": SMALL_ONE_SIDE,
}


def _strip(ic, y: np.ndarray, xs: np.ndarray) -> np.ndarray:
    """mean ink of the strip at each row y"""
    yy = np.repeat(y[:, None].astype(np.float32), len(xs), 1)
    xx = np.broadcast_to(xs.astype(np.float32)[None, :], (len(y), len(xs)))
    return map_coordinates(ic.inkf, [yy, xx], order=1, mode="nearest").mean(1)


def side_response(ic, box, sp: float, ys: np.ndarray, side: int, p: dict):
    """(contrast, raw) of the rows ys in the strip just left (side -1) or right (+1) of the box: contrast = ink minus the mean of the rows ``CONTRAST_EXT`` above and below; raw = the ink itself"""
    w = p["strip_w"] * sp
    if side < 0:
        xs = np.arange(box[0] - p["strip_start"] - w, box[0] - p["strip_start"], PX_STEP)
    else:
        xs = np.arange(box[2] + p["strip_start"], box[2] + p["strip_start"] + w, PX_STEP)
    xs = xs[(xs >= 0) & (xs < ic.W)]
    if len(xs) < MIN_COLS:
        none = np.full(len(ys), -1e3)
        return none, none
    ext = CONTRAST_EXT * sp
    raw = _strip(ic, ys, xs)
    return raw - 0.5 * (_strip(ic, ys - ext, xs) + _strip(ic, ys + ext, xs)), raw


def line_through(ic, box, sp: float, p: dict):
    """(line?, [r_left, r_right], [raw_left, raw_right]) for the head's box"""
    cy = (box[1] + box[3]) / 2
    ys = np.arange(cy - p["window"] * sp, cy + p["window"] * sp + 0.01, 1.0)
    rl, wl = side_response(ic, box, sp, ys, -1, p)
    rr, wr = side_response(ic, box, sp, ys, 1, p)
    r = [float(rl.max()), float(rr.max())]
    raw = [float(wl.max()), float(wr.max())]
    return max(r) >= p["thr"] and min(raw) >= p["raw_min"], r, raw


def new_place(place: int, p0: float) -> int:
    """the odd place one step from ``place`` (an even place beyond the staff) nearest the float place ``p0``; a tie goes toward the staff"""
    toward = place + 1 if place < 0 else place - 1
    away = place - 1 if place < 0 else place + 1
    return toward if abs(p0 - toward) <= abs(p0 - away) else away


def apply_to_scene(scene: dict, img: np.ndarray, params: dict | None = None):
    """(the scene with the parity step applied, the moves [{"head", "old_place", "place", "p0", "r": [l, r], "raw": [l, r]}]); the input is not changed"""
    from ...det.figuras import ink as I

    p = {**DEFAULTS, **(params or {})}
    s = copy.deepcopy(scene)
    heads = s["heads"]
    ic = None
    moves = []
    for h in heads:
        pl, si = h.get("place"), h.get("pentagrama")
        if pl is None or si is None or pl % 2 != 0 or not (pl <= OUTSIDE_MIN or pl >= OUTSIDE_MAX):
            continue
        if ic is None:
            ic = I.Ink(img, staffs_of(s, img.shape[1]))
        b = h["box"]
        cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        ln = ic.lines_at(si, cx)
        sp = (ln[4] - ln[0]) / 4
        on, r, raw = line_through(ic, b, sp, p)
        if h.get("small") and p["small_one_side"]:
            on = max(r) >= p["thr"] and max(raw) >= p["raw_min"]
        if on:
            continue
        p0 = float(ic.place_in(si, ic.chain(si, cx, cy, 0.5 * (b[2] - b[0])), cx, cy))
        if abs(p0 - pl) < p["d_min"]:
            continue
        new = new_place(pl, p0)
        moves.append({"head": h["id"], "old_place": pl, "place": new, "p0": round(p0, 2), "r": [round(x, 1) for x in r], "raw": [round(x, 1) for x in raw]})
        h["place"] = new
    moved = {m["head"]: m for m in moves}
    for a in s["alteraciones"]:
        m = moved.get(a.get("head"))
        if m is not None and a.get("place") == m["old_place"]:
            a["place"] = m["place"]
    if moves:
        s["params"] = dict(s.get("params") or {}, place_parity=moves)
    return s, moves


def run(split: str, src: Path, out: Path, params: dict | None = None, only: set | None = None) -> dict:
    out = Path(out)
    if out.resolve() == C.ROOT.resolve() or out.resolve() == Path(src).resolve():
        raise SystemExit("refused: the shared (or source) scenes are not written here")
    idx = json.loads((Path(src) / f"index-{split}.json").read_text())
    ld, cd = out / f"lineas-{split}", out / f"crops-{split}"
    ld.mkdir(parents=True, exist_ok=True)
    cd.mkdir(parents=True, exist_ok=True)
    index = {"lineas": [], "crops": idx["crops"], "version": A.VERSION, "written": time.strftime("%Y-%m-%d %H:%M:%S")}
    by_linea: dict = {}
    for c, v in idx["crops"].items():
        by_linea.setdefault(v["linea"], []).append(c)
    n_moved, all_moves, problems = 0, {}, []
    for name in idx["lineas"]:
        if only is not None and name not in only:
            continue
        sc = json.loads(C.linea_path(split, name, Path(src)).read_text())
        img = cv2.imread(str(C.linea_path(split, name, Path(src)).with_suffix(".png")), cv2.IMREAD_GRAYSCALE)
        new, moves = apply_to_scene(sc, img, params)
        bad = A.check_scene(new)
        if bad:
            problems.append((name, bad[:5]))
        C.write_scene(new, ld / f"{name}.json", img)
        index["lineas"].append(name)
        if moves:
            all_moves[name] = moves
            n_moved += len(moves)
        for c in by_linea.get(name, []):
            v = idx["crops"][c]
            old = json.loads((Path(src) / f"crops-{split}" / f"{c}.json").read_text())["image"]
            cs = C.cut_scene(new, c, v["shift"], old["size"], old.get("box_pt"), v.get("ncc"))
            C.write_scene(cs, cd / f"{c}.json")
    (out / f"index-{split}.json").write_text(json.dumps(index))
    return {"lineas": len(index["lineas"]), "moved": n_moved, "moves": all_moves, "problems": problems}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--split", default="val", choices=C.SPLITS)
    ap.add_argument("--src", default=str(C.ROOT))
    ap.add_argument("--out", required=True)
    for k, v in DEFAULTS.items():
        ap.add_argument("--" + k.replace("_", "-"), type=float, default=v)
    a = ap.parse_args(argv)
    params = {k: getattr(a, k) for k in DEFAULTS}
    t0 = time.perf_counter()
    r = run(a.split, Path(a.src), Path(a.out), params)
    (Path(a.out) / f"parity-moves-{a.split}.json").write_text(json.dumps(r["moves"], indent=1))
    print(f"{r['lineas']} líneas, {r['moved']} heads moved in {len(r['moves'])} líneas, {time.perf_counter() - t0:.1f}s; params {params}; problems: {len(r['problems'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
