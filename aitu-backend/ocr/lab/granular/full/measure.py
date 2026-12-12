"""Measure the stages of a set against the truths (Phase 3B.3.5), and score any folder of readings with the bench.

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-22 .venv/bin/python -m lab.granular.full.measure --set gval [--stages reader,final] [--again "<reason>"]
    ... --bench-folder <dir of <crop>.ann> --run <name>      # the bench on pasajes val (243 crops, 695 samples) for any folder; not tied to a set, not guarded

Per stage folder of ``full/<set>/``:
  (a) the per-crop measure of the granular sessions (``reader/measure.py _scores``): ``aitu_ocr.metrics.compare`` per crop, ``aggregate(...)["global"]`` (one row per crop), the critical
      differences, the crops with none;
  (b) ``pval`` only: ``lab.bench --ocr folder --split val --splits splits-3.1.csv`` (one row per SAMPLE, 695), run ``full-pval-<stage>`` under ``/mnt/ssd2/aimpromptu/ocr/runs/``.
Written: ``full/<set>/measure.md`` and ``measure.json``. This is the one step that opens the truths of ``gtest`` and ``pval``: it goes through the write-once guard of ``full/once.py``.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from aitu_ocr.metrics import ACCURACY, INTRA, NOTAS, aggregate, compare

from . import once, sets

ANN = sets.ANN
MAIN = (ACCURACY, INTRA, NOTAS)
STAGES = ("reader", "reader+samehead", "checker", "final")
RUNS = Path("/mnt/ssd2/aimpromptu/ocr/runs")


def score_folder(folder: Path, crops: list[str], ann_dir: Path = ANN) -> dict:
    """The per-crop measure of the readings in `folder` (a crop with no file reads as an empty text, as the bench does)."""
    folder = Path(folder)
    rows, per, missing = [], {}, []
    for c in crops:
        p = folder / f"{c}.ann"
        if not p.is_file():
            missing.append(c)
        cmp = compare((ann_dir / f"{c}.ann").read_text(), p.read_text() if p.is_file() else "")
        rows.append((c, "all", "all", cmp))
        per[c] = cmp.n_critical
    g = aggregate(rows)["global"]
    g = {k: (round(v, 6) if isinstance(v, float) else v) for k, v in g.items()}
    return {"crops": len(crops), "global": g, "critical": g["critical"], "crops_right": sum(1 for v in per.values() if v == 0),
            "crops_with_critical": sum(1 for v in per.values() if v), "missing_readings": missing}


def bench_folder(folder: Path, run_name: str, runs: Path = RUNS) -> dict:
    """``lab.bench --ocr folder --ann-dir <folder> --split val --splits splits-3.1.csv --run <name>``: returns its metrics.json."""
    from lab import bench

    return bench.run("folder", "val", dataset=sets.SAMPLES, runs=runs, run_name=run_name, ann_dir=Path(folder), splits=sets.SPLITS_31)


def _bench_line(m: dict) -> dict:
    g = m["global"]
    return {**{k: round(g[k], 6) for k in MAIN}, "critical": g["critical"], "samples": g["samples"], "crops": m["counts"]["crops"], "skipped_crops": m["counts"]["skipped_crops"],
            "readings_missing": m["counts"]["readings_missing"], "run": m["run"]}


def run(set_name: str, stages: list[str] | None = None, root: Path | None = None, bench: bool | None = None) -> dict:
    base = sets.set_dir(set_name, root)
    crops = list(sets.crops_of(set_name))
    stages = stages or [s for s in STAGES if (base / s).is_dir()]
    bench = (set_name == "pval") if bench is None else bench
    out = {"set": set_name, "crops": len(crops), "stages": {}}
    for st in stages:
        r = score_folder(base / st, crops)
        if bench:
            r["bench"] = _bench_line(bench_folder(base / st, f"full-{set_name}-{st}"))
        out["stages"][st] = r
    (base / "measure.json").write_text(json.dumps(out, indent=1))
    (base / "measure.md").write_text(markdown(out))
    return out


def markdown(res: dict) -> str:
    L = [f"# {res['set']}: {res['crops']} crops", "", "Per crop (one row a crop; `aitu_ocr.metrics.aggregate`):", "",
         "| stage | accuracy | intra-muestra | notas | critical | crops right | crops with critical | readings missing |", "|---|---|---|---|---|---|---|---|"]
    for st, r in res["stages"].items():
        g = r["global"]
        L.append(f"| {st} | {g[ACCURACY]:.4f} | {g[INTRA]:.4f} | {g[NOTAS]:.4f} | {r['critical']} | {r['crops_right']} | {r['crops_with_critical']} | {len(r['missing_readings'])} |")
    if any("bench" in r for r in res["stages"].values()):
        L += ["", "The bench (`lab.bench --ocr folder --split val`; one row a SAMPLE; the number to beat: 0.896 / 0.988 / 0.983):", "",
              "| stage | accuracy | intra-muestra | notas | critical | samples | crops | skipped crops | readings missing | run |", "|---|---|---|---|---|---|---|---|---|---|"]
        for st, r in res["stages"].items():
            b = r["bench"]
            L.append(f"| {st} | {b[ACCURACY]:.4f} | {b[INTRA]:.4f} | {b[NOTAS]:.4f} | {b['critical']} | {b['samples']} | {b['crops']} | {b['skipped_crops']} | {b['readings_missing']} | {b['run']} |")
    return "\n".join(L) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--set", choices=sets.SETS, dest="set_name")
    ap.add_argument("--stages", default=None, help="comma separated folder names under full/<set>/ (default: those that exist)")
    ap.add_argument("--bench-folder", default=None, help="score this folder of <crop>.ann with the bench (pasajes val) and print the global numbers")
    ap.add_argument("--run", default=None, help="the run name of --bench-folder")
    ap.add_argument("--again", default="", help="the reason, to measure gtest or pval a second time")
    a = ap.parse_args(argv)
    if a.bench_folder:
        if not a.run:
            ap.error("--bench-folder needs --run <name>")
        m = bench_folder(Path(a.bench_folder), a.run)
        print(json.dumps({**_bench_line(m), "strict": {k: round(v, 4) for k, v in m["global"].items() if "strict" in k or k == "accuracy (notas, place)"}, "minor": m["global"]["minor"]}, indent=1))
        print(f"report: {RUNS / a.run / 'val' / 'report.html'}")
        return 0
    if not a.set_name:
        ap.error("--set or --bench-folder")
    try:
        once.claim(a.set_name, "measure", a.again)
    except once.OnceRefused as e:
        print(f"refused: {e}", file=sys.stderr)
        return 2
    res = run(a.set_name, a.stages.split(",") if a.stages else None)
    print(markdown(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
