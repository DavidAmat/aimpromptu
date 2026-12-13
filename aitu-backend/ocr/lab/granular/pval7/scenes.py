"""The scene chain on pval: scene-5 (``scene.run``, run by hand) -> pentagramas -> scene-6 chain -> scene-7 chain (no truth, no reader).

    cd aitu-backend && PYTHONPATH=ocr:src OMP_NUM_THREADS=4 taskset -c 18-21 .venv/bin/python -m lab.granular.pval7.scenes pent|scene6|scene7

``pent``: ``fix.pentagramas.run.process`` / ``reread`` (the GPU for the líneas with an added staff) over the scene-5 root -> ``pent/`` (symlinks to scenes-5 for what did not change).
``scene6``: ``scene6.chain.apply`` (grupos, zoom, adornos, parity) on ``pent/`` -> ``scene6/scenes``. ``scene7``: ``scene7.chain.apply`` (subgrupos, adornozoom, heads, ornament) on scene-6 -> ``scene7/scenes``.
Both use ``base4.posthoc.apply_step`` (what ``scene6.run`` / ``scene7.run`` call) with the split name of pval added.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

from . import ROOT, SPLIT, pent, register_split, scene6, scene7, scenes5

STEPS6 = ["grupos", "zoom", "adornos", "parity"]
STEPS7 = ["subgrupos", "adornozoom", "heads", "ornament"]


def run_pent(device: str = "cuda") -> dict:
    """the pentagramas step on the scene-5 root -> ``pent/`` (the same as ``fix.pentagramas.run --scene`` for a set of the base)"""
    from ..fix.pentagramas import run as PR

    src, out = scenes5(), pent()
    idx = json.loads((src / f"index-{SPLIT}.json").read_text())
    names = [n for n in idx["lineas"] if (src / f"lineas-{SPLIT}" / f"{n}.json").is_file()]
    (out / f"lineas-{SPLIT}").mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    lines, changed = [], {}
    for n in names:
        r = PR.process(n, src, SPLIT, out / "draw", out / "draw-other")
        if r["added"] or r["extended"]:
            changed[n] = (r["_staffs"], r["_meta"])
        r.pop("_staffs"), r.pop("_meta")
        lines.append(r)
    (out / f"index-{SPLIT}.json").write_text((src / f"index-{SPLIT}.json").read_text())
    for n in names:
        for ext in (".png", ".json"):
            dst = out / f"lineas-{SPLIT}" / f"{n}{ext}"
            if ext == ".json" and n in changed:
                continue
            if dst.is_symlink() or dst.exists():
                dst.unlink()
            os.symlink(src / f"lineas-{SPLIT}" / f"{n}{ext}", dst)
    link = out / f"crops-{SPLIT}"
    if not link.is_symlink():
        link.symlink_to(src / f"crops-{SPLIT}")
    if changed:
        from lab.granular.scene import Scene

        sc_obj = Scene(device=device)
        for n, (ns, nm) in changed.items():
            info = PR.reread(n, src, SPLIT, out, sc_obj, ns, nm)
            for r in lines:
                if r["linea"] == n:
                    r["reread"] = info
            print("reread", n, info, flush=True)
    with open(out / "report.jsonl", "w") as f:
        for r in lines:
            f.write(json.dumps(r) + "\n")
    meta = {"scene_root": str(src), "lineas": len(lines), "changed": sorted(changed), "seconds": round(time.time() - t0, 1), "device": device}
    (out / "run.json").write_text(json.dumps(meta, indent=1))
    return meta


def run_chain(kind: str, device: str = "cuda") -> dict:
    """scene-6 (``kind`` = ``scene6``) or scene-7 (``scene7``) on the previous root; -> {"lineas", "changed", "seconds", "per_step"}"""
    register_split()
    from ..base4 import posthoc as PH

    if kind == "scene6":
        from ..scene6 import chain as CH

        os.environ["SCENE6_DEVICE"] = device
        CH.DEVICE = device
        src, out, steps = pent(), scene6(), STEPS6
    else:
        from ..scene7 import chain as CH
        from ..scene7.run import clef_place

        clef_place(True)
        CH.DEVICE = device
        src, out, steps = scene6(), scene7(), STEPS7
    CH.TIMING.clear()
    t0 = time.perf_counter()
    res = PH.apply_step("pval", lambda s, i: CH.apply(s, i, steps=steps), out, src=src)
    secs = round(time.perf_counter() - t0, 1)
    timing = {"steps": steps, "lineas": res["lineas"], "changed": res["changed"], "seconds": secs,
              "per_step": {k: {"seconds": round(v[0], 2), "lineas": v[1], "ms_a_linea": round(1000 * v[0] / max(v[1], 1), 1)} for k, v in CH.TIMING.items()}}
    (out.parent / "timing.json").write_text(json.dumps(timing, indent=1))
    return timing


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("what", choices=("pent", "scene6", "scene7"))
    ap.add_argument("--device", default="cuda")
    a = ap.parse_args(argv)
    r = run_pent(a.device) if a.what == "pent" else run_chain(a.what, a.device)
    print(json.dumps(r))
    return 0


if __name__ == "__main__":
    sys.exit(main())
