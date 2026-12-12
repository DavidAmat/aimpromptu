"""List by code the pasajes crops that were made wrong (3B.4.1, gate G4: "hay crops que cortan grupos o la mitad del pentagrama").

    cd aitu-backend/ocr && PYTHONPATH=. OMP_NUM_THREADS=3 CUDA_VISIBLE_DEVICES= taskset -c 18-19 ../.venv/bin/python -m lab.granular.fix.crops.flag [--limit N] [--procs 2]

Reads ``dataset/samples/crops.jsonl`` (1534 crops), the split of ``dataset/samples/splits-3.1.csv`` and the crop images only (``/mnt/ssd2/aimpromptu/ocr/crops/dataset/<crop>.png``; never a truth).
Runs ``edges.find_flags`` on each, writes ``bad-crops.csv`` next to this file (one row per crop and kind: crop, split, what, edge, confidence, who, evidence) and the raw findings
(``/mnt/ssd2/aimpromptu/ocr/granular/fix/crops/flags.json``). The page comes from ``page.py``.
"""

from __future__ import annotations

import argparse
import csv
import json
import time
from multiprocessing import Pool
from pathlib import Path

import cv2

from .edges import find_flags

ROOT = Path(__file__).resolve().parents[4]  # aitu-backend/ocr
CROPS = Path("/mnt/ssd2/aimpromptu/ocr/crops/dataset")
DATA = Path("/mnt/ssd2/aimpromptu/ocr/granular/fix/crops")
CSV = Path(__file__).with_name("bad-crops.csv")
RANK = {"low": 0, "medium": 1, "high": 2}
DEFAULT_KINDS = ("pentagrama-top", "pentagrama-bottom")  # the cuts that take a sample out by default (at least 3 lines inside: medium or high); the other kinds are for the user to decide


def default_filter(what: str, confidence: str) -> str:
    return "yes" if what in DEFAULT_KINDS and RANK[confidence] >= RANK["medium"] else "no"


def _one(cid: str):
    im = cv2.imread(str(CROPS / f"{cid}.png"), cv2.IMREAD_GRAYSCALE)
    if im is None:
        return cid, None, []
    return cid, [int(v) for v in im.shape], [dict(f, box=[int(v) for v in f["box"]]) for f in find_flags(im)]


def who(edge: str, seg: str) -> str:
    if edge in ("top", "bottom"):
        return f"segmenter linea ink box ({seg}), cut by the crop tool lab/prompts/images.py"
    return f"segmenter bar lines ({seg}), cut by the crop tool lab/prompts/images.py"


def merge(flags: list[dict]) -> list[dict]:
    """one finding per kind: the highest confidence, the union of the boxes, the notes of the strongest (and how many)"""
    by: dict[str, list[dict]] = {}
    for f in flags:
        by.setdefault(f["kind"], []).append(f)
    out = []
    for kind, fs in by.items():
        fs = sorted(fs, key=lambda f: -RANK[f["confidence"]])
        box = [min(f["box"][0] for f in fs), min(f["box"][1] for f in fs), max(f["box"][2] for f in fs), max(f["box"][3] for f in fs)]
        out.append({"kind": kind, "edge": fs[0]["edge"], "confidence": fs[0]["confidence"], "box": box, "boxes": [f["box"] for f in fs], "n": len(fs), "note": fs[0]["note"]})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--procs", type=int, default=2)
    a = ap.parse_args()
    rows = [json.loads(l) for l in open(ROOT / "dataset/samples/crops.jsonl")]
    split = {r["crop"]: r["split"] for r in csv.DictReader(open(ROOT / "dataset/samples/splits-3.1.csv"))}
    if a.limit:
        rows = rows[: a.limit]
    t0 = time.time()
    with Pool(a.procs) as p:
        res = p.map(_one, [r["id"] for r in rows], chunksize=8)
    DATA.mkdir(parents=True, exist_ok=True)
    raw = {cid: {"shape": shape, "flags": fl} for cid, shape, fl in res}
    (DATA / "flags.json").write_text(json.dumps(raw, default=int))
    seg = {r["id"]: r["seg_version"] for r in rows}
    out = []
    for cid, shape, fl in res:
        for f in merge(fl):
            ev = f"box x{f['box'][0]}-{f['box'][2]} y{f['box'][1]}-{f['box'][3]} of {shape[1]}x{shape[0]}; {f['note']}" + (f"; {f['n']} places" if f["n"] > 1 else "")
            out.append({"crop": cid, "split": split.get(cid, ""), "what": f["kind"], "edge": f["edge"], "confidence": f["confidence"], "default_filter": default_filter(f["kind"], f["confidence"]), "who": who(f["edge"], seg[cid]), "evidence": ev})
    out.sort(key=lambda r: (r["default_filter"] != "yes", -RANK[r["confidence"]], r["what"], r["crop"]))
    with open(CSV, "w", newline="") as fh:
        w = csv.DictWriter(fh, ["crop", "split", "what", "edge", "confidence", "default_filter", "who", "evidence"])
        w.writeheader()
        w.writerows(out)
    print(f"{len(rows)} crops in {time.time() - t0:.0f} s; {len(out)} rows, {len({r['crop'] for r in out})} crops -> {CSV}")


if __name__ == "__main__":
    main()
