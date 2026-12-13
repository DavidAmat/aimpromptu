"""Run the scene-7 chain (or a part of it) on a set against scene-6 and keep the numbers: one process, the adorno detector loaded once.

    cd aitu-backend && PYTHONPATH=ocr OMP_NUM_THREADS=4 taskset -c 18-23 .venv/bin/python -m lab.granular.scene7.run --set gval --rules \\
        --runs final=subgrupos,adornozoom,heads,ornament identity= heads-first=subgrupos,heads,ornament,adornozoom [--device cpu|cuda] [--root DIR]
    ... --set gval --scene6-rules          # the rule checks on scene-6 itself (all families), to ``<root>/scene6-rules/<set>/``

Each ``name=step,step,...`` is one trial. The trial named ``final`` is the output of scene-7: ``<root>/<set>/`` (``scenes/``, ``reader/``, ``measure.md|json``, ``rules/``, ``timing.json``);
any other name goes to ``<root>/trials/<set>/<name>/``. The input is scene-6's scenes (``scene6/<set>/scenes``, made with ``scene6.run --input pent``), the base for the measure is scene-6's reader.
The steps are those of ``chain.NAMES``, run in the order given (an empty list = the identity). A trial that exists is skipped (``--again`` to redo it). The rule checks run with ``drawing.CLEF_PLACE`` on.
``--identity`` after a trial with no steps: byte for byte against scene-6 (scene JSON, ``.ann``, ``.boxes.json``).
"""
from __future__ import annotations

import argparse
import filecmp
import json
import shutil
import sys
import time
from pathlib import Path

from ..base4 import SCENE_SPLIT, crops_of
from ..fix.heads import run6 as R6
from . import chain

ROOT = Path("/mnt/ssd2/aimpromptu/ocr/granular/scene7")


def trial_dir(root: Path, set_name: str, name: str) -> Path:
    return Path(root) / set_name if name == "final" else Path(root) / "trials" / set_name / name


def clef_place(on: bool = True) -> None:
    """the spacing rendering rules draw clef changes at their printed place (3B.4.10)"""
    from aitu_ocr import drawing as D

    D.CLEF_PLACE = on


def run_one(set_name: str, name: str, steps: list[str], root: Path = ROOT, rules: bool = False, again: bool = False, workers: int = 1) -> dict:
    out = trial_dir(root, set_name, name)
    if (out / "measure.json").is_file() and not again:
        return json.loads((out / "measure.json").read_text())
    if out.exists():
        shutil.rmtree(out)
    clef_place(True)
    chain.TIMING.clear()
    t0 = time.perf_counter()
    res = R6.run(set_name, name, out, step=lambda s, i: chain.apply(s, i, steps=steps), rules=rules, workers=workers)
    n = res["step"]["lineas"]
    timing = {"steps": steps, "lineas": n, "chain_seconds": round(time.perf_counter() - t0, 1), "read_seconds": res.get("read_seconds"),
              "per_step": {k: {"seconds": round(v[0], 2), "lineas": v[1], "ms_a_linea": round(1000 * v[0] / max(v[1], 1), 1)} for k, v in chain.TIMING.items()}}
    (out / "timing.json").write_text(json.dumps(timing, indent=1))
    return res


def scene6_rules(set_name: str, root: Path = ROOT) -> dict:
    """the rule checks (every family, ``CLEF_PLACE`` on) on scene-6's own scenes and readings -> ``<root>/scene6-rules/<set>/``"""
    from ..rules import run as RR

    clef_place(True)
    mods, skipped = RR.discover()
    r = RR.run_rules(crops_of(set_name), SCENE_SPLIT[set_name], R6.scene6_scenes(set_name), R6.scene6_reader(set_name), mods, set_name)
    out = Path(root) / "scene6-rules" / set_name
    RR.write(r, out, {"set": set_name, "readings": str(R6.scene6_reader(set_name)), "scenes": str(R6.scene6_scenes(set_name)), "split": SCENE_SPLIT[set_name], "families": sorted(mods), "skipped": skipped})
    return {"violations": len(r["violations"]), "counts": r["counts"]}


def identity(set_name: str, name: str = "identity", root: Path = ROOT) -> dict:
    """byte for byte against scene-6: the línea and crop scene files, the readings; -> {"files", "different": [...]}"""
    out = trial_dir(root, set_name, name)
    pairs = []
    for sub, base in (("scenes", R6.scene6_scenes(set_name)), ("reader", R6.scene6_reader(set_name))):
        for p in sorted((base).rglob("*")):
            if p.is_file() and p.suffix in (".json", ".ann") and p.name != "summary.json":  # summary.json holds paths and seconds
                pairs.append((p, out / sub / p.relative_to(base)))

    def same(p: Path, q: Path) -> bool:
        if not q.is_file():
            return False
        if p.name.startswith("index-"):  # the index differs by its ``written`` time only
            a, b = json.loads(p.read_text()), json.loads(q.read_text())
            a.pop("written", None), b.pop("written", None)
            return a == b
        return filecmp.cmp(p, q, shallow=False)

    bad = [str(q) for p, q in pairs if not same(p, q)]
    res = {"files": len(pairs), "different": bad[:20], "n_different": len(bad)}
    (out / "identity.json").write_text(json.dumps(res, indent=1))
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--set", required=True, choices=("gval", "gtrain", "pdev"), dest="set_name")
    ap.add_argument("--runs", nargs="*", default=[], help="name=step,step,... (steps in order; empty steps = the identity); ``final`` = the output folder of scene-7")
    ap.add_argument("--rules", action="store_true")
    ap.add_argument("--scene6-rules", action="store_true", help="the rule checks on scene-6 itself")
    ap.add_argument("--identity", default=None, metavar="NAME", help="check the trial NAME byte for byte against scene-6")
    ap.add_argument("--again", action="store_true")
    ap.add_argument("--device", default=None, help="the adorno detector's device (default SCENE7_DEVICE or cuda)")
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--root", default=str(ROOT))
    a = ap.parse_args(argv)
    if a.device:
        chain.configure(device=a.device)
    for r in a.runs:
        name, _, st = r.partition("=")
        steps = [x for x in st.split(",") if x]
        t0 = time.perf_counter()
        res = run_one(a.set_name, name, steps, Path(a.root), a.rules, a.again, a.workers)
        b, n = res["base_measure"]["all"], res["new"]["all"]
        print(f"[{a.set_name}] {name} ({','.join(steps) or 'identity'}): critical {b['critical']} -> {n['critical']}, better {len(res['compare']['better'])} worse {len(res['compare']['worse'])}, {time.perf_counter() - t0:.0f} s", flush=True)
    if a.scene6_rules:
        r = scene6_rules(a.set_name, Path(a.root))
        print(f"[{a.set_name}] scene-6 rules: {r['violations']} violations", flush=True)
    if a.identity:
        r = identity(a.set_name, a.identity, Path(a.root))
        print(f"[{a.set_name}] identity {a.identity}: {r['files']} files, {r['n_different']} different {r['different'][:3]}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
