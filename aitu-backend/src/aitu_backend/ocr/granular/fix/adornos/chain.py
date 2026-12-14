# Copied from aitu-backend/ocr/lab/granular/fix/adornos/chain.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""The whole post hoc of 3B.4.2 on a línea scene: ``step.apply`` (rules palo, nopalo, chord, same_note) then ``place.apply`` (the place of small heads whose box is too thin).

    cd aitu-backend && OMP_NUM_THREADS=3 PYTHONPATH=ocr taskset -c 20-21 .venv/bin/python -m aitu_backend.ocr.granular.base4.posthoc --set gval --step aitu_backend.ocr.granular.fix.adornos.chain:apply --name adornos-all --out <dir> --rules

Switches: ``step.ON`` (per rule) and ``place.ON``; all off -> the scene unchanged."""
from __future__ import annotations
from . import step as ST, place as PL


def apply(scene: dict, img=None):
    sc, info = ST.apply(scene, img)
    sc, info2 = PL.apply(sc, img)
    out = dict(info or {})
    if info2: out["place"] = info2
    return sc, out
