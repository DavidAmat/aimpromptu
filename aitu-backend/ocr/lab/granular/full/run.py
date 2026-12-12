"""The driver of the whole OCR chain of 3B.3 on a set of crops (Phase 3B.3.5): scene -> reader -> checker (LLM, run by hand) -> same-head fix, each step measured.

    cd aitu-backend && OMP_NUM_THREADS=3 PYTHONPATH=ocr taskset -c 16-22 .venv/bin/python -m lab.granular.full.run --set gval|gtest|pval --steps scene,ocr,read,inputs,final,measure
        [--inputs-name <name>] [--run <combined run>] [--tag t] [--again "<reason>"] [--scene-root DIR] [--workers 2]

Sets (``full/sets.py``): ``gval`` (granular val, 190 crops), ``gtest`` (granular test, 187), ``pval`` (pasajes val with a truth, 243). ``gtest`` and ``pval`` are read exactly once: a
guarded step (``scene``, ``ocr``, ``read``, ``measure``; ``checker`` by hand: ``python -m lab.granular.full.once claim <set> checker``) refuses to run a second time unless ``--again "<reason>"``.

Steps, in this order whatever the order given:
  scene    ``lab.granular.scene.run`` in its fast mode (``--workers 1 --pages-in-flight 3 --helpers 5``, the GPU) for the crops of ``gtest`` (split name ``test``) or ``pval`` (``pval``) into the
           scene root (``index-<split>.json``, ``lineas-<split>/``, ``crops-<split>/``). ``gval``: skipped (its scenes are written), unless ``--scene-root`` points elsewhere
  ocr      ``pval`` only: ``lab.granular.run_ocr --split val`` (the staffs and bars the checker's patches use); the granular sets have it
  read     ``full/read.py``: the reader on the real scenes -> ``full/<set>/reader/``
  inputs   ``checker.sets.build_real("v2", <inputs-name>, full/<set>/reader/)`` -> ``checker/inputs/<inputs-name>/v2/`` (``--inputs-name``, default the set name)
  (the LLM calls: printed at the end of ``inputs``; run them by hand)
  final    ``full/final.py`` (needs ``--run``, the combined run; without it only ``reader+samehead``)
  measure  ``full/measure.py`` -> ``full/<set>/measure.{md,json}`` (the truths are opened here; the bench too for ``pval``)
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

from ..checker import sets as checker_sets
from . import final as final_mod
from . import measure as measure_mod
from . import once, read as read_mod, sets

STEPS = ("scene", "ocr", "read", "inputs", "final", "measure")
VARIANT = "v2"
FAST = ["--workers", "1", "--pages-in-flight", "3", "--helpers", "5"]


def checker_commands(inputs_name: str) -> list[str]:
    """The LLM steps of ``checker/README.md`` section 8 for `inputs_name` (run from aitu-backend, by the orchestrator)."""
    pre = "PYTHONPATH=ocr taskset -c 29-31 uv run python -m lab.granular.checker"
    s = inputs_name
    return [
        f"{pre}.run --set {s} --model sonnet --variant {VARIANT} --jobs 3",
        f"{pre}.verify --set {s} --run sonnet-{VARIANT}",
        f"{pre}.doubt_ask --set {s}",
        f"{pre}.combine --set {s} --runs sonnetver-{VARIANT} sonnetdoubt-{VARIANT}:-add --out best-{VARIANT}",
        f"{pre}.score --set {s} --runs best-{VARIANT}   # opens the truths: for gval only; gtest and pval are scored by full.measure",
    ]


def _sub(cmd: list[str]) -> int:
    print("$", " ".join(cmd), flush=True)
    return subprocess.run(cmd, env=dict(os.environ, PYTHONPATH=os.environ.get("PYTHONPATH", "ocr"))).returncode


def step_scene(a) -> int:
    split = sets.SCENE_SPLIT[a.set_name]
    if a.set_name == "gval" and not a.scene_root:
        print("scene: gval's scenes are written (scene-4); nothing to do (give --scene-root to write them again elsewhere)")
        return 0
    base = sets.set_dir(a.set_name)
    base.mkdir(parents=True, exist_ok=True)
    cf = base / "crops.txt"
    cf.write_text("".join(c + "\n" for c in sets.crops_of(a.set_name)))
    cmd = [sys.executable, "-m", "lab.granular.scene.run", "--split", split, *FAST]
    if a.set_name != "gval":  # gval: the granular val list of the scene run itself
        cmd += ["--crops-file", str(cf)]
    if a.scene_root:
        cmd += ["--out", a.scene_root]
    if a.again:
        cmd += ["--again", a.again]
    return _sub(cmd)


def step_ocr(a) -> int:
    if a.set_name != "pval":
        missing = [c for c in sets.crops_of(a.set_name) if not (checker_sets.bm.OCR_DIR / f"{c}.json").is_file()]
        print(f"ocr: {a.set_name} has the OCR of today already ({len(missing)} of {len(sets.crops_of(a.set_name))} crops without)")
        return 1 if missing else 0
    cmd = [sys.executable, "-m", "lab.granular.run_ocr", "--split", "val"]
    if a.again:
        cmd += ["--again", a.again]
    return _sub(cmd)


def step_read(a) -> int:
    try:
        once.claim(a.set_name, "read", a.again)
    except once.OnceRefused as e:
        print(f"refused: {e}", file=sys.stderr)
        return 2
    s = read_mod.run(a.set_name, scene_root=a.scene_root, workers=a.workers)
    print("read:", json.dumps({k: v for k, v in s.items() if k != "missing_crops"}))
    return 1 if s["missing_scenes"] else 0


def step_inputs(a) -> int:
    name = a.inputs_name or a.set_name
    reader = sets.set_dir(a.set_name) / "reader"
    rows = checker_sets.build_real(VARIANT, name, reader, skip_errors=True)
    bad = [r for r in rows if r.get("error")]
    lf = [r for r in rows if not r.get("error") and r.get("label_failures")]
    expected = len(sets.crops_of(a.set_name))
    summary = {"set": a.set_name, "inputs_name": name, "variant": VARIANT, "crops": len(rows) - len(bad), "expected": expected, "errors": [(r["crop"], r["error"]) for r in bad],
               "crops_with_label_failures": len(lf), "label_failures": sum(r["label_failures"] for r in lf)}
    (sets.set_dir(a.set_name) / f"inputs-{name}.json").write_text(json.dumps(summary, indent=1))
    print("inputs:", json.dumps({k: v for k, v in summary.items() if k != "errors"}), f"errors {len(bad)}")
    print("\nthe checker steps (LLM; run by hand from aitu-backend):")
    for c in checker_commands(name):
        print("  " + c)
    return 0


def step_final(a) -> int:
    st = final_mod.run(a.set_name, a.run, a.inputs_name, VARIANT, a.tag)
    print("final:", json.dumps({k: (len(v) if isinstance(v, list) else v) for k, v in st.items()}))
    return 0


def step_measure(a) -> int:
    try:
        once.claim(a.set_name, "measure", a.again)
    except once.OnceRefused as e:
        print(f"refused: {e}", file=sys.stderr)
        return 2
    res = measure_mod.run(a.set_name)
    print(measure_mod.markdown(res))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--set", required=True, choices=sets.SETS, dest="set_name")
    ap.add_argument("--steps", required=True, help=f"comma separated, of {','.join(STEPS)}")
    ap.add_argument("--inputs-name", default=None, help="the checker's set name (default: the set name); e.g. gval4, or gval-dry")
    ap.add_argument("--run", default=None, help="the combined checker run for `final` (best-v2)")
    ap.add_argument("--tag", default="", help="a suffix for the folders `checker` and `final`")
    ap.add_argument("--again", default="", help="the reason, to run a guarded step of gtest or pval a second time")
    ap.add_argument("--scene-root", default=None)
    ap.add_argument("--workers", type=int, default=2, help="processes of the reader")
    a = ap.parse_args(argv)
    want = [s for s in a.steps.split(",") if s]
    bad = [s for s in want if s not in STEPS]
    if bad:
        ap.error(f"unknown steps {bad}")
    for s in STEPS:
        if s in want:
            print(f"== {a.set_name}: {s}", flush=True)
            rc = globals()[f"step_{s}"](a)
            if rc:
                print(f"{s} failed or refused (exit {rc}); stopping", file=sys.stderr)
                return rc
    return 0


if __name__ == "__main__":
    sys.exit(main())
