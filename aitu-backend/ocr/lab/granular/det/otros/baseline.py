"""The baseline of the Trinos detector: what today's OCR gives (``det/README.md`` section 12, measured by ``measure.py``).

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m lab.granular.det.otros.baseline --split val [--out DIR]

The OCR of today (``granular/ocr/<crop>.json``, the format of ``lab/ocrview/build.py::one``; the production reader ``aitu_ocr`` too) has no trino output at all: its keys are staffs, foreign,
ledgers, heads, stems, grupos, signs (the alteraciones), dots, digits, clefs, bars. The letters "tr" and the wavy line are no head, stem, sign, dot or digit; so the baseline is an empty prediction: recall 0
on every kind, no false trino. (A trino is lost by today's OCR: the reader has no way to say it.) ``ocr_trinos`` is where a future OCR output would be read."""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path
from . import known as K, measure as M

KEYS_OF_TODAY = ("staffs", "foreign", "ledgers", "heads", "stems", "grupos", "signs", "dots", "digits", "clefs", "bars")


def ocr_trinos(o: dict) -> list:
    """the trinos the OCR of today reports: none (it has no key for them)"""
    return list(o.get("trinos", []))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0]); ap.add_argument("--split", default="val", choices=("train", "val", "test")); ap.add_argument("--out", type=Path, default=K.OUT / "baseline"); ap.add_argument("--read-test-once", action="store_true")
    a = ap.parse_args(argv)
    if a.split == "test" and not a.read_test_once: print("refused: granular test is read once, by the orchestrator (--read-test-once)", file=sys.stderr); return 2
    td, cd = a.out / f"tiles-{a.split}", a.out / f"crops-{a.split}"; td.mkdir(parents=True, exist_ok=True); cd.mkdir(parents=True, exist_ok=True)
    for s in K.tile_samples(a.split):
        sc = K.scene(s["crop"])
        if sc: (td / f"{s['id']}.json").write_text(json.dumps({"trinos": ocr_trinos(sc["ocr"])}))
    crops = K.crops_of(a.split)
    for c in crops:
        sc = K.scene(c)
        if sc: (cd / f"{c}.json").write_text(json.dumps({"trinos": ocr_trinos(sc["ocr"])}))
    for mode, d in (("tiles", td), ("crops", cd)):
        r = M.measure_tiles(d, a.split, 0.0) if mode == "tiles" else M.measure_crops(d, crops, 0.0); S = M.summarise(r["truth"], r["pred"]); print(f"baseline (OCR of today) {mode} {a.split}"); M.report(mode, S)
        (a.out / f"metrics-{mode}-{a.split}.json").write_text(json.dumps(S, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
