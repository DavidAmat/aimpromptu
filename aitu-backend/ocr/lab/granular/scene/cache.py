"""A cache of what the detectors gave, so that ``assemble.build_scene`` (the conflicts, the orphans...) is iterated on without the GPU (3B.3.1.2).

    # once (GPU, ~17 min for the 169 val líneas; check nvidia-smi first): runs ``run.main`` as it is and records, from outside, the arguments of every ``build_scene`` call
    cd aitu-backend && OMP_NUM_THREADS=2 PYTHONPATH=ocr taskset -c 16-22 .venv/bin/python -m lab.granular.scene.cache capture --split val
    # as many times as wanted (CPU, seconds): the scenes of the current ``build_scene`` from the cache, in the layout of README section 2
    cd aitu-backend && OMP_NUM_THREADS=2 PYTHONPATH=ocr taskset -c 16-22 .venv/bin/python -m lab.granular.scene.cache rebuild --split val --out /mnt/ssd2/aimpromptu/ocr/granular/scene/trial-conflicts

The cache is ``<CACHE>/<split>/<línea>.pkl`` = {"args": the arguments of ``build_scene`` (``ic`` replaced by the grey image it holds), "crops": {crop id: the alignment of ``align_crop``}} and ``<CACHE>/<split>/index.json``
(the index ``run.main`` wrote). ``scene.py`` and ``run.py`` are not touched: the call of ``build_scene`` and ``align_crop`` is wrapped at run time on the modules' attributes.
"""

from __future__ import annotations

import argparse
import copy
import json
import pickle
import sys
import time
from pathlib import Path

from . import assemble as A
from . import crop as C

CACHE = Path("/mnt/ssd2/aimpromptu/ocr/granular/scene/cache-val")
ARGS = ("raw", "staffs", "ic", "image", "staff_meta", "compases", "bars", "params", "timing")


def _args_of(a, kw) -> dict:
    d = dict(zip(ARGS, a))
    d.update(kw)
    return d


def capture(split: str, extra: list, cache: Path = CACHE) -> int:
    """run ``run.main --split <split>`` writing to a scratch folder inside the cache, saving what ``build_scene`` received and the crops' alignments"""
    from . import run as R

    out = cache / split
    out.mkdir(parents=True, exist_ok=True)
    orig_build, orig_align = A.build_scene, C.align_crop

    def build(*a, **kw):
        d = _args_of(a, kw)
        rec = {k: v for k, v in d.items() if k != "ic"}
        rec["img"] = d["ic"].img
        name = (d["image"] or {}).get("id")
        if name:
            (out / f"{name}.pkl").write_bytes(pickle.dumps({"args": rec, "crops": {}}))
        return orig_build(*a, **kw)

    def align(scene, crop_id, *a, **kw):
        al = orig_align(scene, crop_id, *a, **kw)
        p = out / f"{scene['image']['id']}.pkl"
        if p.is_file():  # the línea was written when it was built (this run or a resumed one)
            d = pickle.loads(p.read_bytes())
            d["crops"][crop_id] = al
            p.write_bytes(pickle.dumps(d))
        return al

    A.build_scene, C.align_crop = build, align
    for mod in ("scene",):  # a scene module that imported the name itself
        m = sys.modules.get(f"{__package__}.{mod}")
        if m is not None and hasattr(m, "build_scene"):
            m.build_scene = build
    scratch = out / "run-out"
    try:
        rc = R.main(["--split", split, "--out", str(scratch)] + extra)
    finally:
        A.build_scene, C.align_crop = orig_build, orig_align
    idx = scratch / f"index-{split}.json"
    if idx.is_file():
        (out / "index.json").write_text(idx.read_text())
    return rc


def names_in(cache: Path, split: str = "val") -> list:
    """the líneas in the cache, sorted (the order of the index of ``run.main``: by pdf and page)"""
    return sorted(p.stem for p in (cache / split).glob("*.pkl"))


def _load(p: Path):
    from ..det.figuras import ink as I

    d = pickle.loads(p.read_bytes())
    a = copy.deepcopy(d["args"])
    img = a.pop("img")
    a["ic"] = I.Ink(img, a["staffs"])
    a["params"] = dict(a.get("params") or {}, thresholds=A.THR)
    return a, img, d["crops"]


def rebuild(split: str, out: Path, cache: Path = CACHE, only: set | None = None, build=None) -> dict:
    """the scenes of the current ``build_scene`` from the cache -> ``out`` (``lineas-<split>/``, ``crops-<split>/``, ``index-<split>.json``); returns {"lineas": n, "crops": n, "problems": [...]}"""
    build = build or A.build_scene
    src = cache / split
    ld, cd = out / f"lineas-{split}", out / f"crops-{split}"
    ld.mkdir(parents=True, exist_ok=True)
    cd.mkdir(parents=True, exist_ok=True)
    index = {"lineas": [], "crops": {}, "version": A.VERSION, "written": time.strftime("%Y-%m-%d %H:%M:%S")}
    problems = []
    for name in names_in(cache, split):
        if only is not None and name not in only:
            continue
        a, img, crops = _load(src / f"{name}.pkl")
        sc = build(**a)
        bad = A.check_scene(sc)
        if bad:
            problems.append((name, bad[:5]))
        C.write_scene(sc, ld / f"{name}.json", img)
        index["lineas"].append(name)
        for c, al in crops.items():
            cs = C.cut_scene(sc, c, al["shift"], al["size"], al["box_pt"], al["ncc"])
            bad = A.check_scene(cs)
            if bad:
                problems.append((c, bad[:5]))
            C.write_scene(cs, cd / f"{c}.json")
            dx, dy = al["shift"]
            index["crops"][c] = {"linea": name, "box": [dx, dy, dx + al["size"][0], dy + al["size"][1]], "shift": [dx, dy], "ncc": round(al["ncc"], 4)}
    (out / f"index-{split}.json").write_text(json.dumps(index))
    return {"lineas": len(index["lineas"]), "crops": len(index["crops"]), "problems": problems}


def scenes_from_cache(split: str = "val", cache: Path = CACHE, only: set | None = None):
    """yield (línea name, scene dict) from the cache with the current ``build_scene`` (no files written): for audits"""
    for name in names_in(cache, split):
        if only is None or name in only:
            a, _img, _crops = _load(cache / split / f"{name}.pkl")
            yield name, A.build_scene(**a)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("capture")
    c.add_argument("--split", default="val")
    c.add_argument("--cache", default=str(CACHE))
    c.add_argument("rest", nargs=argparse.REMAINDER, help="more arguments for run.main (--max-lineas, --threads...)")
    r = sub.add_parser("rebuild")
    r.add_argument("--split", default="val")
    r.add_argument("--cache", default=str(CACHE))
    r.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    if a.split not in C.SPLITS:
        print("val and train only", file=sys.stderr)
        return 2
    if a.cmd == "capture":
        return capture(a.split, [x for x in a.rest if x != "--"], Path(a.cache))
    out = Path(a.out)
    if out.resolve() == C.ROOT.resolve():
        print("refused: the shared scenes are not written here", file=sys.stderr)
        return 2
    t0 = time.perf_counter()
    r = rebuild(a.split, out, Path(a.cache))
    print(f"{r['lineas']} líneas, {r['crops']} crops in {time.perf_counter() - t0:.1f}s; problems: {len(r['problems'])}")
    for p in r["problems"][:10]:
        print("  problem", p)
    return 0


if __name__ == "__main__":
    sys.exit(main())
