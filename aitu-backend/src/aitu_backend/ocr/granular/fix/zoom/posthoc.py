# Copied from aitu-backend/ocr/lab/granular/fix/zoom/posthoc.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""3B.4.3 the zoom step on written scenes: the beam counts (left, right, figure) of the members of grupos and of adornos-grupo in the dense / small-note parts of a línea are re-read on
enlarged, overlapping tiles and replace the base ones, matched by palo. The structure of the base scene (which heads form which member) is kept.

    cd aitu-backend/ocr && CUDA_VISIBLE_DEVICES=0 taskset -c 22-23 ../.venv/bin/python -m aitu_backend.ocr.granular.fix.zoom.posthoc --split val --src /mnt/ssd2/aimpromptu/ocr/granular/scene/trial-ledger \\
        --out /mnt/ssd2/aimpromptu/ocr/granular/fix/zoom/trial-val-v1 [--off] [--lineas a,b]

The línea scenes, the crop scenes (cut again with the source index's shifts), ``index-<split>.json``, ``zoom-timing-<split>.json`` and ``zoom-changes-<split>.json`` go to ``--out``.
With ``--off`` the línea scenes and their PNGs are byte-identical to the source's (the detector is not even loaded). The shared roots and the source are never written.
"""

from __future__ import annotations

import argparse
import copy
import json
import shutil
import sys
import time
from collections import Counter
from pathlib import Path

import cv2

from . import density as D
from . import merge as M
from . import reconcile as RC
from . import tiles as T
from .density import Cfg, _cx

FIG = {1: 8, 2: 16, 3: 32, 4: 64}
BASE4 = Path("/mnt/ssd2/aimpromptu/ocr/granular/base4")


def _match(mem: dict, zms: list[dict], cfg: Cfg, taken: set):
    """the zoom member with the same palo as the base member (nearest x centre) not taken by another base member, or None"""
    best = None
    for z in zms:
        if id(z) not in taken and M.palo_match(mem["palo"], z["palo"], cfg):
            d = abs(_cx(mem["palo"]) - _cx(z["palo"]))
            if best is None or d < best[0]:
                best = (d, z)
    return best[1] if best else None


def part_scales(p: dict, cfg: Cfg) -> list[tuple[float, float]]:
    """[(f, z)] to read for a part, f = 1.0 first (z = the part's own); z = clip(z * f, Z_MIN, Z_MAX); a scale whose z was already taken (a clip at Z_MAX / Z_MIN) is read once"""
    out: list[tuple[float, float]] = []
    for f in sorted(set(cfg.scales) | {1.0}, key=lambda f: abs(f - 1.0)):
        zf = p["z"] if f == 1.0 else round(min(max(p["z"] * f, cfg.z_min), cfg.z_max), 3)
        if all(abs(zf - z) > 1e-6 for _, z in out):
            out.append((f, zf))
    return out


def _vote(vals: list, fs: list, base: int) -> int:
    """majority of the reads' values (one side's count); a tie: the read at f = 1.0, else the base count"""
    c = Counter(vals)
    top = max(c.values())
    w = [v for v, n in c.items() if n == top]
    if len(w) == 1:
        return w[0]
    one = [v for v, f in zip(vals, fs) if f == 1.0]
    return one[0] if one else base


def zoom_members(scene: dict, img, parts: list[dict], det, cfg: Cfg) -> tuple[list[dict], int]:
    """(the merged zoom members of all parts, number of tiles read). ``det`` is a ``tiles.TileReader`` (or anything with ``grupos(E, staffs)``); an object with a
    ``zoom_members(scene, parts)`` method (a test double) gives the members directly."""
    if hasattr(det, "zoom_members"):
        zm = det.zoom_members(scene, parts)
        return zm, 0
    from ...scene.ledger_posthoc import staffs_of

    staffs = staffs_of(scene, img.shape[1])
    out, n = [], 0
    res: dict = {}
    for p in parts:
        for f, zf in part_scales(p, cfg):
            res.setdefault(f, []).extend(T.read_part(img, staffs, {**p, "z": zf}, det, cfg))
    for f, r in res.items():
        n += len(r)
        out += [{**m, "scale": f} for m in M.merge(r, cfg)]
    return out, n


def apply_to_scene(scene: dict, img, det, on: bool = True, cfg: Cfg | None = None):
    """(the new scene, the changes [{"item", "member", "old": [l, r, fig], "new": [l, r, fig], "z"}]); the input is not changed. ``on=False``: an equal copy, no detector call."""
    cfg = cfg or Cfg()
    s = copy.deepcopy(scene)
    if not on:
        return s, []
    ps = D.parts(s, cfg)
    if not ps:
        return s, []
    zms, n_tiles = zoom_members(s, img, ps, det, cfg)
    by_part: dict = {}
    for z in zms:
        by_part.setdefault((z.get("part", 0), z.get("scale", 1.0)), []).append(z)
    scales = sorted({z.get("scale", 1.0) for z in zms}, key=lambda f: abs(f - 1.0)) or [1.0]
    mems = D.members_of(s)
    used: set = set()
    taken: dict = {f: set() for f in scales}
    changes = []
    for p in ps:
        for mem in mems:
            key = (mem["item"], mem["member"])
            if key in used or not D.eligible(mem, p, cfg):
                continue
            reads = []
            for f in scales:
                z = _match(mem, by_part.get((p["index"], f), []), cfg, taken[f])
                if z is None:
                    continue
                taken[f].add(id(z))
                reads.append((f, z))
            if not reads:
                continue
            used.add(key)
            m = mem["m"]
            old_l, old_r = m.get("left") or 0, m.get("right") or 0
            # a decoded grupo that ends where the base grupo goes on (or the other way) says nothing about the beams on that side: the base count stays there
            ls = [z["left"] if z["first"] == (mem["member"] == 0) else old_l for _, z in reads]
            rs = [z["right"] if z["last"] == (mem["member"] == mem["n"] - 1) else old_r for _, z in reads]
            fs = [f for f, _ in reads]
            l, r = _vote(ls, fs, old_l), _vote(rs, fs, old_r)
            mx = max(l, r)
            if mx not in FIG or (l, r) == (old_l, old_r):
                continue
            old = [m.get("left"), m.get("right"), m.get("figure")]
            m["left"], m["right"], m["figure"] = int(l), int(r), FIG[mx]
            changes.append({"item": mem["item"], "member": mem["member"], "old": old, "new": [int(l), int(r), FIG[mx]], "z": p["z"]})
    if cfg.reconcile and changes:
        items = {it["id"]: it for it in s.get("grupos", []) + [a for a in s.get("adornos", []) if a.get("kind") == "grupo"]}
        zdict = {(c["item"], c["member"]): c["z"] for c in changes}
        scope: dict = {}
        for p in ps:
            for mem in mems:
                if D.eligible(mem, p, cfg):
                    scope.setdefault(mem["item"], set()).add(mem["member"])
        for iid in sorted({c["item"] for c in changes}):
            zoomed = {m for (i, m) in used if i == iid}
            for r in RC.reconcile_item(items[iid], zoomed, scope.get(iid, set())):
                z = zdict.get((iid, r["member"]), next((c["z"] for c in changes if c["item"] == iid), None))
                changes.append({"item": iid, "member": r["member"], "old": r["old"], "new": r["new"], "z": z, "why": "reconcile"})
    if ps:
        s["params"] = dict(s.get("params") or {}, zoom={"parts": ps, "tiles": n_tiles, "members": [{k: m[k] for k in ("palo", "left", "right", "figure", "score", "z", "tile", "part", "first", "last")} | {"scale": m.get("scale", 1.0)} for m in zms], "changes": changes, "cfg": cfg.dict()})
    return s, changes


class LazyReader:
    """loads the detector at the first tile (only líneas with parts touch the GPU)"""

    def __init__(self, device: str = "cuda"):
        self.device, self._r = device, None

    def grupos(self, E, staffs):
        if self._r is None:
            self._r = T.TileReader(self.device)
        return self._r.grupos(E, staffs)


def run(split: str, src: Path, out: Path, cfg: Cfg | None = None, on: bool = True, only: set | None = None, crops: bool = True, device: str = "cuda", det=None) -> dict:
    from ...scene import assemble as A
    from ...scene import crop as C

    cfg = cfg or Cfg()
    out, src = Path(out).resolve(), Path(src).resolve()
    if out in (C.ROOT.resolve(), BASE4.resolve(), src):
        raise SystemExit("refused: the shared (or source) scenes are not written here")
    idx = json.loads((src / f"index-{split}.json").read_text())
    ld, cd = out / f"lineas-{split}", out / f"crops-{split}"
    ld.mkdir(parents=True, exist_ok=True)
    cd.mkdir(parents=True, exist_ok=True)
    index = {"lineas": [], "crops": {} if only is not None else idx["crops"], "version": idx.get("version", A.VERSION), "written": time.strftime("%Y-%m-%d %H:%M:%S")}
    by_linea: dict = {}
    for c, v in idx["crops"].items():
        by_linea.setdefault(v["linea"], []).append(c)
    det = det if det is not None else (LazyReader(device) if on else None)
    timing, all_changes, problems = {}, {}, []
    for name in idx["lineas"]:
        if only is not None and name not in only:
            continue
        t0 = time.perf_counter()
        sp = C.linea_path(split, name, src)
        sc = json.loads(sp.read_text())
        img = cv2.imread(str(sp.with_suffix(".png")), cv2.IMREAD_GRAYSCALE)
        new, ch = apply_to_scene(sc, img, det, on=on, cfg=cfg)
        bad = A.check_scene(new)
        if bad:
            problems.append((name, bad[:5]))
        C.write_scene(new, ld / f"{name}.json")
        shutil.copyfile(sp.with_suffix(".png"), (ld / f"{name}.json").with_suffix(".png"))
        index["lineas"].append(name)
        z = (new.get("params") or {}).get("zoom") or {}
        if ch:
            all_changes[name] = ch
        if crops:
            for c in by_linea.get(name, []):
                v = idx["crops"][c]
                index["crops"][c] = v
                old = json.loads((src / f"crops-{split}" / f"{c}.json").read_text())["image"]
                C.write_scene(C.cut_scene(new, c, v["shift"], old["size"], old.get("box_pt"), v.get("ncc")), cd / f"{c}.json")
        timing[name] = {"seconds": round(time.perf_counter() - t0, 3), "parts": len(z.get("parts", [])), "tiles": z.get("tiles", 0), "changes": len(ch)}
    (out / f"index-{split}.json").write_text(json.dumps(index))
    (out / f"zoom-timing-{split}.json").write_text(json.dumps(timing, indent=1))
    (out / f"zoom-changes-{split}.json").write_text(json.dumps(all_changes, indent=1))
    return {"lineas": len(index["lineas"]), "changes": sum(len(v) for v in all_changes.values()), "timing": timing, "problems": problems}


def summary(timing: dict) -> str:
    n = len(timing)
    withp = [t for t in timing.values() if t["parts"]]
    tot = sum(t["seconds"] for t in timing.values())
    tp = sum(t["seconds"] for t in withp)
    tiles = sum(t["tiles"] for t in withp)
    return (f"{n} líneas, {len(withp)} with parts, {tot / max(n, 1):.2f} s a línea, {tp / max(len(withp), 1):.2f} s a línea with parts, "
            f"{tiles / max(len(withp), 1):.1f} tiles a línea with parts")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--split", default="val", choices=("val", "train", "pval"))
    ap.add_argument("--src", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--off", action="store_true", help="the switch off: the scenes are written unchanged")
    ap.add_argument("--lineas", default=None, help="comma separated línea names (and no crop scenes)")
    ap.add_argument("--device", default="cuda")
    for f in ("h_norm", "small_ratio", "z_max", "z_min", "tile_w_sp", "overlap_sp", "normal_z"):
        ap.add_argument("--" + f.replace("_", "-"), type=float, default=None)
    ap.add_argument("--no-reconcile", action="store_true")
    ap.add_argument("--scales", default=None, help="e.g. 0.9,1.0,1.1: read each part at z * f and vote")
    ap.add_argument("--normal-dense", action="store_true", help="the extra trial: normal-size dense grupos at normal_z (off by default)")
    a = ap.parse_args(argv)
    cfg = Cfg()
    for f in ("h_norm", "small_ratio", "z_max", "z_min", "tile_w_sp", "overlap_sp", "normal_z"):
        if getattr(a, f) is not None:
            setattr(cfg, f, getattr(a, f))
    cfg.normal_dense = a.normal_dense
    cfg.reconcile = not a.no_reconcile
    if a.scales:
        cfg.scales = tuple(float(x) for x in a.scales.split(","))
    only = set(a.lineas.split(",")) if a.lineas else None
    t0 = time.perf_counter()
    r = run(a.split, Path(a.src), Path(a.out), cfg, on=not a.off, only=only, crops=only is None, device=a.device)
    print(f"{summary(r['timing'])}; {r['changes']} members changed; {time.perf_counter() - t0:.1f}s; problems: {len(r['problems'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())


_DET = None


def step(scene: dict, img):
    """The post hoc step in the form of ``base4.posthoc --step aitu_backend.ocr.granular.fix.zoom.posthoc:step``: ``(scene, img) -> (scene, info)``, the detector loaded once per process at the first dense part."""
    global _DET
    if _DET is None:
        _DET = LazyReader("cuda")
    s, changes = apply_to_scene(scene, img, _DET, on=True)
    return s, {"changes": len(changes), "parts": len((s.get("params") or {}).get("zoom", {}).get("parts", []))}


_DET_MS = None


def step_ms(scene: dict, img):
    """``step`` with the multi-scale vote (v3): scales (0.9, 1.0, 1.1); ``--step aitu_backend.ocr.granular.fix.zoom.posthoc:step_ms``"""
    global _DET_MS
    if _DET_MS is None:
        _DET_MS = LazyReader("cuda")
    s, changes = apply_to_scene(scene, img, _DET_MS, on=True, cfg=Cfg(scales=(0.9, 1.0, 1.1)))
    return s, {"changes": len(changes), "parts": len((s.get("params") or {}).get("zoom", {}).get("parts", []))}
