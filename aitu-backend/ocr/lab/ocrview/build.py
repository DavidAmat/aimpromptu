"""The OCR viewer (the user's request of 2026-12-08): every detection of the OCR of today on the dev and val crops, as JSON for a static page.

No LLM, no network run: the dense net's maps are read from the cache of 3.1.4 (``runs/l1-cache/D3L``), the geometry and the rules of
layer 1 (``lab/ocrs/layer1``) run on the CPU. The 07 reader's marks (clefs, armadura, octavas, trinos, notas de adorno) come from its page
cache. The errors per crop come from the runs already made (``l1-v4`` = our own OCR, ``e04`` = the 07 reader + size), not from a new run.

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m lab.ocrview.build [--limit N]

Output: ``/mnt/ssd2/aimpromptu/ocr/runs/ocrview/`` (``index.json``, ``crops/<id>.json``, ``masks/<id>.<kind>.png``) and the page
``index.html`` copied next to them. Served at ``http://192.168.0.112:8099/08/runs/ocrview/index.html``.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import shutil
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

os.environ.setdefault("AITU_L1_VERSION", "tips,gate,pairs,numbers,conf,clefs")
os.environ.setdefault("OMP_NUM_THREADS", "4")

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from lab.ocrs import layer1 as L  # noqa: E402
from lab.ocrs import layer1_net as N  # noqa: E402
from lab.ocrs.layer1_asm import head_name  # noqa: E402
from lab.ocrs.layer1_staff import ys_of  # noqa: E402

OCR = Path(__file__).resolve().parents[2]
RUNS = Path("/mnt/ssd2/aimpromptu/ocr/runs")
OUT = RUNS / "ocrview"
MAPS = RUNS / "l1-cache" / "D3L"
B07 = RUNS / "_cache" / "baseline07"
SAMPLES = OCR / "dataset" / "samples"
ANATOMY = {
    ("l1", "val"): RUNS / "l1-v4-val/val/anatomy.csv",
    ("l1", "dev"): RUNS / "l1-v4-dev/dev/anatomy.csv",
    ("07", "val"): RUNS / "e04-size-val-m31/val/anatomy.csv",
    ("07", "dev"): RUNS / "l1-base-e04-dev/dev/anatomy.csv",
}
HEAD_ERRORS = RUNS / "phase3.1/heads-r3/D3L/errors.csv"
KIND = ("filled", "hollow", "whole")
SP = 24.0
SIGN_NAME = {"#": "sostenido", "b": "bemol", "n": "becuadro", "x": "doble sostenido", "bb": "doble bemol"}


def r1(v):
    return round(float(v), 1)


def parse_ctx(ctx: str) -> dict:
    d = {k: v.split(",")[0] for k, v in re.findall(r"(\w+)=(\S+)", ctx)}
    return {"clefs": {k: v for k, v in d.items() if k in ("U", "L", "X", "Y")}, "key": d.get("key", "0")}


def load_anatomy():
    out = defaultdict(lambda: {"l1": [], "07": []})
    for (who, _split), p in ANATOMY.items():
        if not p.is_file():
            continue
        for r in csv.DictReader(open(p)):
            if r["severity"] != "critical":
                continue
            out[r["crop"]][who].append({"kind": r["kind"], "sub": r["subkind"], "detail": r["detail"], "truth": r["truth_text"], "read": r["read_text"]})
    return out


def load_head_errors():
    out = defaultdict(list)
    if HEAD_ERRORS.is_file():
        for r in csv.DictReader(open(HEAD_ERRORS)):
            out[r["crop"]].append({"x": r1(r["x"]), "y": r1(r["y"]), "what": r["missing_extra"], "staff": r["pentagrama"], "place": r["place"],
                                   "approx": r["x_approx"] == "1", "cause": r["cause"]})
    return out


def rec07(row: dict, ctx_staves) -> dict | None:
    """The 07 reader's marks inside the crop, in crop pixels."""
    from lab.ocrs.baseline07_ann import crop_region

    p = B07 / row["pdf_id"] / f"p{row['page']}.json"
    if not p.is_file():
        return None
    rec = json.loads(p.read_text())
    reg = crop_region(rec, row["box"], row["dpi"], ctx_staves)
    if reg is None:
        return None
    f, bx, by = reg["f"], row["box"][0], row["box"][1]
    W, H = row["box"][2] - bx, row["box"][3] - by
    cx = lambda x: r1(x / f - bx)  # noqa: E731
    cy = lambda y: r1(y / f - by)  # noqa: E731
    inside = lambda x: -10 <= x / f - bx <= W + 10  # noqa: E731
    s = rec["systems"][reg["system"]]
    pents = rec["pentagramas"]
    name = reg["staff_of"]
    out = {"clefs": [], "keys": [], "octavas": [], "trills": [], "grace": [], "heads": []}
    for st, x, clef in s.get("clefs", []):
        pi = s["staffs"][st] if st < len(s["staffs"]) else None
        if pi in name and inside(x):
            out["clefs"].append({"x": cx(x), "y0": cy(pents[pi]["top"]), "y1": cy(pents[pi]["bottom"]), "staff": name[pi], "clef": clef})
    if inside(s.get("key_x") or -1e9):
        out["keys"].append({"x": cx(s["key_x"]), "key": s["key"], "change": False})
    for kc in s.get("key_changes", []):
        x = kc.get("x") if isinstance(kc, dict) else kc[0]
        k = kc.get("key") if isinstance(kc, dict) else kc[1]
        if x is not None and inside(x):
            out["keys"].append({"x": cx(x), "key": k, "change": True})
    tops = [pents[i]["top"] for i in name] or [0]
    bots = [pents[i]["bottom"] for i in name] or [H * f]
    for o in rec.get("octavas", []):
        x0, x1, pi = o.get("x0"), o.get("x1"), o.get("pentagrama")
        if x0 is None or x1 is None or pi not in name or not (x1 / f - bx > 0 and x0 / f - bx < W):
            continue
        kind = ("15m" if o.get("octaves") == 2 else "8v") + ("a" if o.get("above") else "b")
        y = pents[pi]["top"] - 2.5 * rec["space"] if o.get("above") else pents[pi]["bottom"] + 2.5 * rec["space"]
        out["octavas"].append({"x0": cx(x0), "x1": cx(x1), "kind": kind, "y": cy(y), "staff": name[pi]})
    hy_of = {h["head"]: pents[u["pentagrama"]]["top"] for u in rec["units"] for h in u["heads"]}
    for t in rec.get("trills", []):
        x0 = t["x0"]
        x1 = t["x1"] if t["x1"] is not None else x0 + 1.5 * rec["space"]
        if x1 / f - bx > 0 and x0 / f - bx < W:
            hy = [hy_of[h] for h in t.get("heads", []) if h in hy_of]
            y = (min(hy) if hy else 0) - 1.5 * rec["space"]
            out["trills"].append({"x0": cx(x0), "x1": cx(x1), "kind": t["kind"], "y": cy(y)})
    for u in rec["units"]:
        if u["system"] != reg["system"] or u["pentagrama"] not in name or not (reg["lo"] <= u["x"] <= reg["hi"]):
            continue
        for h in u["heads"]:
            e = {"x": cx(h["x"]), "y": cy(h["y"]), "staff": name[u["pentagrama"]], "sign": {1: "#", -1: "b", 0: "n", 2: "x", -2: "bb"}.get(h.get("sign")), "grace": u.get("grace"), "small": u.get("small")}
            out["heads"].append(e)
            if u.get("grace"):
                out["grace"].append(e)
    out["space"] = r1(rec["space"] / f)
    _ = (tops, bots)
    return out


def mask_png(m: np.ndarray, shape, color, path: Path, thr=0.4):
    """A probability map at stride 8 of the crop -> a transparent PNG of the crop's size."""
    H, W = shape
    a = (m.astype(np.float32) >= thr).astype(np.uint8)
    big = cv2.resize(a, (a.shape[1] * 8, a.shape[0] * 8), interpolation=cv2.INTER_NEAREST)[:H, :W]
    a = np.zeros((H, W), np.uint8)
    a[: big.shape[0], : big.shape[1]] = big
    img = np.zeros((H, W, 4), np.uint8)
    img[..., 0], img[..., 1], img[..., 2] = color[2], color[1], color[0]
    img[..., 3] = a * 150
    cv2.imwrite(str(path), img, [cv2.IMWRITE_PNG_COMPRESSION, 9])


def one(cid: str, row: dict, split: str, samples: list, anat: dict, herr: list, maps: dict | None = None, out: Path | None = None) -> dict:
    """``maps`` (default: read from the l1-cache) and ``out`` (the folder of ``masks/``; default ``OUT``) are optional."""
    out = OUT if out is None else out
    img = cv2.imread(str(L.find_image(type("C", (), {"image": row["image"]})(), Path("/mnt/ssd2/aimpromptu/ocr/crops/dataset"))), cv2.IMREAD_GRAYSCALE)
    H, W = img.shape
    if maps is None:
        maps = N.load_maps(MAPS / f"{cid}.npz")
    ctx = parse_ctx(row["ctx"])
    names = list(ctx["clefs"])
    det = L.build_det(img, row, maps, row["ctx"])
    d = {"id": cid, "split": split, "image": row["image"], "W": W, "H": H, "ctx": row["ctx"], "samples": samples,
         "errors": anat, "head_errors": herr}
    if det is None:
        d["fail"] = "the segmenter and the ctx do not agree on the number of pentagramas"
        return d
    geo = det.geo
    staffs = []
    for i, s in enumerate(geo.own):
        x0, x1 = max(s["x0"], 0), min(s["x1"], W)
        a, b = ys_of(s, x0), ys_of(s, x1)
        staffs.append({"name": names[i] if i < len(names) else "?", "clef": ctx["clefs"].get(names[i] if i < len(names) else "", "?"),
                       "lines": [[r1(x0), r1(a[k]), r1(x1), r1(b[k])] for k in range(5)]})
    foreign = []
    for s in geo.foreign:
        x0, x1 = max(s["x0"], 0), min(s["x1"], W)
        a, b = ys_of(s, x0), ys_of(s, x1)
        if max(a[4], b[4]) < -5 or min(a[0], b[0]) > H + 5:
            continue
        foreign.append([[r1(x0), r1(a[k]), r1(x1), r1(b[k])] for k in range(5)])
    # clef in force at x for staff i: the ctx clef, changed by our clef blobs
    blobs = sorted(det.clefs, key=lambda c: c[1])

    def clef_at(si, x):
        c = ctx["clefs"].get(names[si] if si < len(names) else "", "treble")
        for bi, bx, bc in blobs:
            if bi == si and bx < x:
                c = bc
        return c

    heads, ledgers = [], []
    for k, h in enumerate(det.heads):
        w = (1.6 if h.kind == 2 else 1.25) * SP * (0.7 if h.small else 1.0)
        hh = 1.0 * SP * (0.7 if h.small else 1.0)
        c = clef_at(h.staff, h.x)
        letter, octv = head_name(h.place, c)
        other = None
        alt = "bass" if c == "treble" else "treble"
        l2, o2 = head_name(h.place, alt)
        other = f"{l2}{o2}"
        heads.append({"i": k, "x": r1(h.x), "y": r1(h.y), "w": r1(w), "h": r1(hh), "kind": KIND[h.kind % 3], "small": bool(h.small),
                      "staff": names[h.staff] if h.staff < len(names) else "?", "place": h.place, "name": f"{letter}{octv}", "if_other_clef": other,
                      "clef": c, "score": round(float(h.score), 2), "sure": bool(getattr(h, "sure", True))})
        led = geo.chain(h.staff, h.x, h.y) if (h.place < -1 or h.place > 9) else None
        if led is not None:
            for n in range(1, len(led.ys)):
                y = led.ys[n]
                if (led.direction > 0 and y <= h.y + 4) or (led.direction < 0 and y >= h.y - 4):
                    ledgers.append({"x0": r1(h.x - 0.9 * SP), "x1": r1(h.x + 0.9 * SP), "y": r1(y), "found": bool(led.found[n])})
    stems = []
    idx = {id(s): i for i, s in enumerate(det.stems)}
    for s in det.stems:
        stems.append({"x": r1(s.x), "y0": r1(min(s.tip, s.base)), "y1": r1(max(s.tip, s.base)), "up": bool(s.up), "tip": r1(s.tip),
                      "left": s.left, "right": s.right, "flags": s.flags, "heads": [h if isinstance(h, int) else det.heads.index(h) for h in s.heads]})
    # grupos: stems joined by líneas gruesas (union-find over the joins)
    par = list(range(len(det.stems)))

    def find(a):
        while par[a] != a:
            par[a] = par[par[a]]
            a = par[a]
        return a

    for a, b in det.joins:
        par[find(a)] = find(b)
    comp = defaultdict(list)
    for i in range(len(det.stems)):
        comp[find(i)].append(i)
    grupos = []
    for members in comp.values():
        if len(members) < 2:
            continue
        xs, ys = [], []
        for i in members:
            s = det.stems[i]
            xs += [s.x]
            ys += [s.tip, s.base]
            for h in s.heads:
                h = det.heads[h] if isinstance(h, int) else h
                xs += [h.x - 15, h.x + 15]
                ys += [h.y - 12, h.y + 12]
        members.sort(key=lambda i: det.stems[i].x)
        counts = "/".join(str(max(det.stems[i].left, det.stems[i].right)) for i in members)
        grupos.append({"x0": r1(min(xs) - 4), "y0": r1(min(ys) - 4), "x1": r1(max(xs) + 4), "y1": r1(max(ys) + 4), "stems": members, "n": len(members),
                       "counts": counts, "up": [bool(det.stems[i].up) for i in members]})
    d.update({
        "staffs": staffs, "foreign": foreign, "ledgers": ledgers, "heads": heads, "stems": stems, "grupos": grupos,
        "signs": [{"x": r1(s.x), "y": r1(s.y), "text": s.text, "name": SIGN_NAME.get(s.text, s.text), "small": bool(s.small)} for s in det.signs],
        "dots": [{"x": r1(p.x), "y": r1(p.y)} for p in det.dots],
        "digits": [{"x": r1(p.x), "y": r1(p.y)} for p in det.digits],
        "clefs": [{"staff": names[si] if si < len(names) else "?", "x": r1(x), "clef": c,
                   "y0": r1(min(staffs[si]["lines"][0][1], staffs[si]["lines"][0][3]) - 1.5 * SP),
                   "y1": r1(max(staffs[si]["lines"][4][1], staffs[si]["lines"][4][3]) + 1.5 * SP)} for si, x, c in det.clefs if si < len(staffs)],
        "bars": [{"x": r1(x), "kind": k} for x, k in det.bars],
        "ctxzone": [0, 0, r1(L.seg_info(row, img.shape)["xctx"] or 0), H] if det.first else None,
        "xr": [r1(det.xr[0]), r1(det.xr[1])],
    })
    mask_png(maps["beam"], (H, W), (230, 120, 0), out / "masks" / f"{cid}.beam.png")
    mask_png(maps["stem"], (H, W), (0, 150, 255), out / "masks" / f"{cid}.stem.png")
    try:
        d["r07"] = rec07(row, [(n, False) for n in names])
    except Exception as e:  # noqa: BLE001
        d["r07"] = None
        print(f"07 {cid}: {e!r}", file=sys.stderr)
    _ = idx
    return d


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--only", default="")
    a = ap.parse_args()
    (OUT / "crops").mkdir(parents=True, exist_ok=True)
    (OUT / "masks").mkdir(parents=True, exist_ok=True)
    split = {r["crop"]: r["split"] for r in csv.DictReader(open(SAMPLES / "splits-3.1.csv"))}
    rows = {}
    for line in open(SAMPLES / "crops.jsonl"):
        if line.strip():
            r = json.loads(line)
            rows[r["id"]] = r
    samples = defaultdict(list)
    for line in open(SAMPLES / "samples.jsonl"):
        r = json.loads(line)
        if r.get("status", "accepted") == "accepted":
            samples[r["crop"]].append({"section": r["section"], "sub": r["subsection"], "shows": r.get("shows", "")})
    anat = load_anatomy()
    herr = load_head_errors()
    ids = sorted(p.stem for p in MAPS.glob("*.npz"))
    if a.only:
        ids = [i for i in ids if a.only in i]
    if a.limit:
        ids = ids[: a.limit]
    index = []
    t0 = time.time()
    for n, cid in enumerate(ids):
        if cid not in rows:
            continue
        try:
            d = one(cid, rows[cid], split.get(cid, "?"), samples[cid], anat.get(cid, {"l1": [], "07": []}), herr.get(cid, []))
        except Exception as e:  # noqa: BLE001
            print(f"{cid}: {e!r}", file=sys.stderr)
            continue
        (OUT / "crops" / f"{cid}.json").write_text(json.dumps(d, separators=(",", ":")))
        ann = SAMPLES / "ann" / f"{cid}.ann"
        index.append({"id": cid, "split": d["split"], "samples": [[s["section"], s["sub"]] for s in samples[cid]],
                      "e_l1": dict(Counter(e["kind"] for e in d["errors"]["l1"])), "e_07": dict(Counter(e["kind"] for e in d["errors"]["07"])),
                      "head_err": len(herr.get(cid, [])), "n_heads": len(d.get("heads", [])), "fail": d.get("fail"),
                      "truth": ann.read_text() if ann.is_file() else None})
        if n % 25 == 0:
            print(f"{n}/{len(ids)} {time.time() - t0:.0f}s", file=sys.stderr, flush=True)
    (OUT / "index.json").write_text(json.dumps(index, separators=(",", ":")))
    allc = []
    for c in index:
        d = json.loads((OUT / "crops" / f"{c['id']}.json").read_text())
        d["truth"] = c["truth"]
        allc.append(d)
    (OUT / "all.json").write_text(json.dumps(allc, separators=(",", ":")))
    shutil.copy(Path(__file__).with_name("index.html"), OUT / "index.html")
    print(f"done: {len(index)} crops in {time.time() - t0:.0f}s -> {OUT}", file=sys.stderr)


if __name__ == "__main__":
    main()
