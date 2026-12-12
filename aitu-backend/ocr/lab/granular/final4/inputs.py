"""Step 1-2 of the final run: the scene-6 readings into ``final4/<set>/reader/`` and the checker's inputs (``checker/inputs/f4-<set>/v2/``) with the OCR of that set.

    cd aitu-backend && PYTHONPATH=ocr taskset -c 20-27 .venv/bin/python -m lab.granular.final4.inputs --set gval|pdev [--readings] [--inputs]

``--readings`` copies ``scene6/<set>/reader/<crop>.ann`` and ``.boxes.json`` (the crops of the set only; the counts are checked: gval 190, pdev 133). ``--inputs`` builds the checker's inputs from them
(``checker/inputs.build`` with ``ocr=`` the OCR JSON of the crop from ``OCR_DIR[set]``: for gval the OCR of today of 3B.3.x, for pdev the one of 3B.4.0); it does not touch an existing answer.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

from ..checker import inputs as inp
from ..checker.sets import ROOT as CHECKER
from ..checker.sets import sure_doubts  # noqa: F401  (v2 prompts carry no doubts: kept for the signature of build_real)
from . import INPUTS_NAME, OCR_DIR, SCENE6, SETS, crops_of, set_dir


def copy_readings(set_name: str, src: Path | None = None) -> dict:
    """the scene-6 readings of the set's crops -> ``final4/<set>/reader``; returns the counts (the crop ids are those of ``crops_of``)"""
    src = Path(src) if src else SCENE6 / set_name / "reader"
    dst = set_dir(set_name) / "reader"
    dst.mkdir(parents=True, exist_ok=True)
    crops = crops_of(set_name)
    n_ann = n_box = 0
    missing = []
    for c in crops:
        a, b = src / f"{c}.ann", src / f"{c}.boxes.json"
        if not a.is_file():
            missing.append(c)
            continue
        shutil.copyfile(a, dst / a.name)
        n_ann += 1
        if b.is_file():
            shutil.copyfile(b, dst / b.name)
            n_box += 1
    extra = sorted(p.stem for p in src.glob("*.ann") if p.stem not in set(crops))
    return {"set": set_name, "crops": len(crops), "ann": n_ann, "boxes": n_box, "missing": missing, "extra_in_source": extra}


def build_inputs(set_name: str, variant: str = "v2", source: Path | None = None, crops: list[str] | None = None) -> list[dict]:
    """``checker/inputs/<f4-set>/<variant>/<crop>/`` for every reading of ``final4/<set>/reader`` (or ``source``); a crop whose inputs fail is recorded, not a stop"""
    src = Path(source) if source else set_dir(set_name) / "reader"
    name = INPUTS_NAME[set_name]
    out = CHECKER / "inputs" / name / variant
    rows = []
    for c in crops if crops is not None else crops_of(set_name):
        bpath = src / f"{c}.boxes.json"
        if not bpath.is_file():
            rows.append({"crop": c, "error": "no boxes.json"})
            continue
        boxes = json.loads(bpath.read_text())
        text = boxes.get("text") or (src / f"{c}.ann").read_text()
        opath = OCR_DIR[set_name] / f"{c}.json"
        if not opath.is_file():
            rows.append({"crop": c, "error": f"no OCR {opath}"})
            continue
        d = out / c
        d.mkdir(parents=True, exist_ok=True)
        (d / "proposed.ann").write_text(text)
        (d / "planted.json").write_text("null\n")
        (d / "boxes.json").write_text(json.dumps(boxes, ensure_ascii=False) + "\n")
        try:
            r = inp.build(c, text, boxes, d, variant=variant, ocr=json.loads(opath.read_text()))
        except Exception as e:  # noqa: BLE001 - recorded, the other crops go on
            rows.append({"crop": c, "error": repr(e)})
            continue
        rows.append({"crop": c, "images": len(r["images"]), "label_failures": r.get("label_failures"), "chars": len(r["prompt"]), "error": None})
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--set", required=True, choices=SETS, dest="set_name")
    ap.add_argument("--readings", action="store_true")
    ap.add_argument("--inputs", action="store_true")
    a = ap.parse_args(argv)
    if a.readings:
        st = copy_readings(a.set_name)
        (set_dir(a.set_name) / "readings.json").write_text(json.dumps(st, indent=1))
        print(json.dumps({k: (len(v) if isinstance(v, list) else v) for k, v in st.items()}))
        if st["ann"] != st["crops"]:
            return 1
    if a.inputs:
        rows = build_inputs(a.set_name)
        bad = [r for r in rows if r.get("error")]
        (set_dir(a.set_name) / "inputs.json").write_text(json.dumps(rows, indent=1))
        print(f"{a.set_name}: {len(rows)} crops, {len(bad)} without inputs: " + ", ".join(f"{r['crop']} ({r['error'][:60]})" for r in bad[:10]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
