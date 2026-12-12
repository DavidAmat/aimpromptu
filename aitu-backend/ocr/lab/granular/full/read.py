"""The reader on the real scenes of a set, with no perfect scene and no truth (Phase 3B.3.5).

    cd aitu-backend && OMP_NUM_THREADS=3 PYTHONPATH=ocr taskset -c 16-22 .venv/bin/python -m lab.granular.full.read --set gval [--workers 2] [--again "<reason>"]

For each crop of the set: ``measure.real_inputs(crop, split, root)`` (the línea scene and the crop box), ``read.crop_bounds``, ``read.read(linea, ctx, lo, hi)``, the reading written to
``/mnt/ssd2/aimpromptu/ocr/granular/full/<set>/reader/<crop>.ann`` and ``.boxes.json`` (boxes shifted to the crop's pixels). The same as ``reader/measure.py run_crop`` does for
``--scenes real``, except that the truth is never opened: a crash is an empty reading made from the crop's ctx line (``read._empty``), its traceback goes to ``errors.txt``.
A crop with no scene is left out and listed in ``summary.json``.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import traceback
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from aitu_ocr.annotation import write

from ..reader import measure as M
from ..reader import perfect as P
from . import once, sets

MAX_WORKERS = 3


def read_crop(args) -> dict:
    """(crop, split, scene root, out folder) -> {"crop", "seconds", "error", "missing", "text", "boxes"}; writes the two files."""
    crop, split, root, out = args
    from ..reader import read as R

    t0 = time.time()
    ctx = P._crops()[crop]["ctx"]
    try:
        ri = M.real_inputs(crop, split, root)
    except M.MissingScene as e:
        return {"crop": crop, "missing": str(e)}
    dx, dy = ri["shift"]
    error, boxes = None, None
    try:
        lo, hi = R.crop_bounds(ri["linea"], ri["box"])
        ann, boxes = R.read(ri["linea"], ctx, lo, hi)
        if boxes is not None:
            boxes = M._shift_boxes(boxes, dx, dy)
        text = write(ann)
    except Exception:  # noqa: BLE001 - a crash is an empty reading, never a stop
        error = traceback.format_exc()
        text = write(R._empty(ctx, {}, "crash")[0])
        boxes = None
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{crop}.ann").write_text(text)
    if boxes is not None:
        (out / f"{crop}.boxes.json").write_text(json.dumps(boxes))
    else:
        (out / f"{crop}.boxes.json").unlink(missing_ok=True)
    return {"crop": crop, "seconds": round(time.time() - t0, 2), "error": error, "missing": None}


def run(set_name: str, crops: list[str] | None = None, out: Path | None = None, scene_root=None, workers: int = 1, split: str | None = None) -> dict:
    """Read `crops` (default: the set); write `<out>/<crop>.ann` + `.boxes.json` (default `full/<set>/reader/`) and `summary.json`; return the summary."""
    crops = list(crops if crops is not None else sets.crops_of(set_name))
    out = Path(out) if out else sets.set_dir(set_name) / "reader"
    root = M.resolve_scene_root(scene_root)
    split = split or sets.SCENE_SPLIT[set_name]
    jobs = [(c, split, str(root), str(out)) for c in crops]
    workers = max(1, min(int(workers), MAX_WORKERS))
    t0 = time.time()
    if workers == 1:
        res = [read_crop(j) for j in jobs]
    else:
        with ProcessPoolExecutor(max_workers=workers) as ex:
            res = list(ex.map(read_crop, jobs, chunksize=4))
    out.mkdir(parents=True, exist_ok=True)
    errors = [(r["crop"], r["error"]) for r in res if r.get("error")]
    (out / "errors.txt").write_text("".join(f"=== {c}\n{tb}\n" for c, tb in errors))
    missing = [(r["crop"], r["missing"]) for r in res if r.get("missing")]
    summary = {"set": set_name, "split": split, "scene_root": str(root), "crops": len(crops), "read": len(res) - len(missing), "read_errors": len(errors),
               "missing_scenes": len(missing), "missing_crops": [m[0] for m in missing], "seconds": round(time.time() - t0, 1),
               "seconds_per_crop": round(sum(r.get("seconds", 0) for r in res) / max(1, len(res) - len(missing)), 2)}
    (out / "summary.json").write_text(json.dumps(summary, indent=1))
    return summary


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--set", required=True, choices=sets.SETS, dest="set_name")
    ap.add_argument("--workers", type=int, default=1, help=f"processes, at most {MAX_WORKERS}")
    ap.add_argument("--scene-root", default=None)
    ap.add_argument("--out", default=None, help="default: full/<set>/reader/")
    ap.add_argument("--crops", default=None, help="comma separated crop ids (a test; not for the guarded sets)")
    ap.add_argument("--again", default="", help="the reason, to run the step a second time on gtest or pval")
    a = ap.parse_args(argv)
    if a.crops and sets.GRANULAR.get(a.set_name) != "val":
        print("refused: --crops only on gval", file=sys.stderr)
        return 2
    try:
        once.claim(a.set_name, "read", a.again)
    except once.OnceRefused as e:
        print(f"refused: {e}", file=sys.stderr)
        return 2
    s = run(a.set_name, a.crops.split(",") if a.crops else None, a.out, a.scene_root, a.workers)
    print(json.dumps({k: v for k, v in s.items() if k != "missing_crops"}), *(["missing:", ",".join(s["missing_crops"][:10])] if s["missing_crops"] else []))
    return 0


if __name__ == "__main__":
    sys.exit(main())
