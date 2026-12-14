# Copied from aitu-backend/ocr/lab/granular/fix/signs/chain.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""3B.4.13: the post hoc steps of the family in one chain, after scene-7's: puntillos (``fix.puntillos.step``: the dot of an ignored stem, repeat-bar dots) -> small signs (``fix.signs.small``:
signs of small notes dropped by the size rule) -> arpegio pieces (``fix.ornament.arpegio2``: part C2). A switch each in ``STEPS``; with none the scene is returned unchanged.
The reader switches of the family (``reader.read``: ``SIGN_OTHER_PENT``, ``SIGN_NOHEAD_FAR``, ``SIGN_OVERLAP`` with ``SIGN_OVERLAP_MIN_SS=-0.2``, ``BAR_REPEAT_START``) are set apart (``--set-flag``).

    cd aitu-backend && OMP_NUM_THREADS=3 CUDA_VISIBLE_DEVICES= PYTHONPATH=ocr taskset -c 22-25 .venv/bin/python -m aitu_backend.ocr.granular.scene7.run7 --set gval --step aitu_backend.ocr.granular.fix.signs.chain:apply \\
        --set-flag aitu_backend.ocr.granular.reader.read:SIGN_OTHER_PENT=true --set-flag aitu_backend.ocr.granular.reader.read:SIGN_NOHEAD_FAR=true --set-flag aitu_backend.ocr.granular.reader.read:SIGN_OVERLAP=true \\
        --set-flag aitu_backend.ocr.granular.reader.read:SIGN_OVERLAP_MIN_SS=-0.2 --set-flag aitu_backend.ocr.granular.reader.read:BAR_REPEAT_START=true --name all --out /mnt/ssd2/aimpromptu/ocr/granular/fix/signs/trials/gval/all --rules
"""

from __future__ import annotations

from ..ornament import arpegio2
from ..puntillos import step as puntillos
from . import small

STEPS = ["puntillos", "small", "arpegio"]
FLAGS = {"SIGN_OTHER_PENT": True, "SIGN_NOHEAD_FAR": True, "SIGN_OVERLAP": True, "SIGN_OVERLAP_MIN_SS": -0.2, "BAR_REPEAT_START": True}


def apply(scene: dict, img, steps=None) -> tuple[dict, dict]:
    info = {}
    for name in STEPS if steps is None else steps:
        fn = {"puntillos": puntillos.apply, "small": small.apply, "arpegio": arpegio2.apply}[name]
        scene, i = fn(scene, img)
        if i:
            info[name] = i
    return scene, info


def set_reader_flags(on: bool = True) -> None:
    """the family's reader switches on (the values chosen) or back to their defaults (off)"""
    from ...reader import read as R

    for k, v in FLAGS.items():
        if on:
            setattr(R, k, v)
        else:
            setattr(R, k, {"SIGN_OVERLAP_MIN_SS": -0.1}.get(k, False))
