"""Run the chain (or a part of it) on a set with ``base4.posthoc`` and keep the numbers: one process, the zoom detector loaded once.

    cd aitu-backend && PYTHONPATH=ocr OMP_NUM_THREADS=4 taskset -c 20-27 .venv/bin/python -m lab.granular.scene6.run --set gval \\
        --runs chain-gz=grupos,zoom,adornos,parity chain-zg=zoom,grupos,adornos,parity no-zoom=grupos,adornos,parity [--rules] [--device cpu|cuda] [--root DIR]

Each ``name=step,step,...`` is one trial: written to ``<root>/trials/<set>/<name>/`` (``scenes/``, ``reader/``, ``measure.md|json``, ``timing.json``, ``rules/`` with ``--rules``). ``<root>`` = ``/mnt/ssd2/aimpromptu/ocr/granular/scene6``.
The steps are those of ``chain.NAMES``, run in the order given. A trial that exists is skipped (``--again`` to redo it).
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

from ..base4 import posthoc as PH
from . import chain

ROOT = Path("/mnt/ssd2/aimpromptu/ocr/granular/scene6")


def trial_dir(root: Path, set_name: str, name: str) -> Path:
    return Path(root) / "trials" / set_name / name


PENT = Path("/mnt/ssd2/aimpromptu/ocr/granular/fix/pentagramas")


def pent_scenes(set_name: str, root: Path = ROOT) -> Path:
    """a scene root of the pentagramas input: ``<root>/inputs/<set>/`` = the índex and the línea scenes of 3B.4.1 (``fix/pentagramas/<set>/scenes``: base4's scenes with the staffs corrected and the changed
    líneas read again) with the crop scenes of base4 beside them (the step cuts the crop scenes again; it needs only their image size and box from the base). Symlinks, nothing copied."""
    split = {"gval": "val", "gtrain": "train", "pdev": "pdev"}[set_name]
    out = Path(root) / "inputs" / set_name
    out.mkdir(parents=True, exist_ok=True)
    for name, target in ((f"index-{split}.json", PENT / set_name / "scenes" / f"index-{split}.json"), (f"lineas-{split}", PENT / set_name / "scenes" / f"lineas-{split}"),
                         (f"crops-{split}", Path("/mnt/ssd2/aimpromptu/ocr/granular/base4") / set_name / "scenes" / f"crops-{split}")):
        if not (out / name).is_symlink():
            (out / name).symlink_to(target)
    return out


def run_one(set_name: str, name: str, steps: list[str], root: Path = ROOT, rules: bool = False, again: bool = False, src: Path | None = None) -> dict:
    out = trial_dir(root, set_name, name)
    if (out / "measure.json").is_file() and not again:
        return json.loads((out / "measure.json").read_text())
    if out.exists():
        shutil.rmtree(out)
    chain.TIMING.clear()
    t0 = time.perf_counter()
    orig = PH.apply_step
    if src is not None:  # another input scene root (``posthoc.run`` always starts from the base's); the base stays the base4 readings
        PH.apply_step = lambda set_name_, step_, out_, **kw: orig(set_name_, step_, out_, src=Path(src), **kw)
    try:
        res = PH.run(set_name, name, out, step=lambda s, i: chain.apply(s, i, steps=steps), rules=rules)
    finally:
        PH.apply_step = orig
    n = res["step"]["lineas"]
    timing = {"steps": steps, "lineas": n, "chain_seconds": round(time.perf_counter() - t0, 1),
              "per_step": {k: {"seconds": round(v[0], 2), "lineas": v[1], "ms_a_linea": round(1000 * v[0] / max(v[1], 1), 1)} for k, v in chain.TIMING.items()}}
    (out / "timing.json").write_text(json.dumps(timing, indent=1))
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--set", required=True, choices=("gval", "gtrain", "pdev"), dest="set_name")
    ap.add_argument("--runs", nargs="+", required=True, help="name=step,step,... (steps in order; empty steps = the identity)")
    ap.add_argument("--input", choices=("base4", "pent"), default="base4", help="the input scenes: base4's, or those of 3B.4.1 (``fix/pentagramas/<set>/scenes``); pent trials are named ``pent-<name>``")
    ap.add_argument("--rules", action="store_true")
    ap.add_argument("--again", action="store_true")
    ap.add_argument("--device", default=None, help="the zoom detector's device (default SCENE6_DEVICE or cuda)")
    ap.add_argument("--root", default=str(ROOT))
    a = ap.parse_args(argv)
    if a.device:
        chain.configure(device=a.device)
    for r in a.runs:
        name, _, st = r.partition("=")
        if a.input == "pent":
            name = "pent-" + name
        steps = [x for x in st.split(",") if x]
        t0 = time.perf_counter()
        res = run_one(a.set_name, name, steps, Path(a.root), a.rules, a.again, pent_scenes(a.set_name, Path(a.root)) if a.input == "pent" else None)
        b, n = res["base"]["all"], res["new"]["all"]
        print(f"[{a.set_name}] {name} ({','.join(steps) or 'identity'}): critical {b['critical']} -> {n['critical']}, better {len(res['compare']['better'])} worse {len(res['compare']['worse'])}, {time.perf_counter() - t0:.0f} s", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
