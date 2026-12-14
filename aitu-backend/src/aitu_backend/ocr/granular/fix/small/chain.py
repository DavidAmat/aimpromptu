# Copied from aitu-backend/ocr/lab/granular/fix/small/chain.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""3B.4.16 small notes and dense passages: the post hoc chain after scene-8 (``scene JSON in -> scene JSON out``, ``base4.posthoc`` / ``scene8.run8``'s contract).

    size     ``fix.small.size``    the size of each head against the staff space and the normal heads of the línea -> ``small`` (the reader writes ``sm``)
    chords   ``fix.small.chords``  a filled head cut from its stem goes back to the chord of the grupo member whose palo it sits on (``join``; ``fill`` / ``palos`` off)
    place    ``fix.small.place``   the place of a small head on ledger lines from the staff's geometry when the ink count missed a line
    signs    ``fix.small.signs``   the alteraciones of small heads read again by the network on enlarged tiles of the zone
    heads    ``fix.small.heads``   a small chord head no detector found, stacked at the head end of a member's palo, found by its likeness to the staff's small heads

``STEPS`` (or env ``SMALL_STEPS=size,chords,place,signs,heads``; empty = none) chooses the steps and their order. No step: a deep copy (scene-8 byte for byte).

    cd aitu-backend && OMP_NUM_THREADS=3 CUDA_VISIBLE_DEVICES= PYTHONPATH=ocr taskset -c 22-25 .venv/bin/python -m aitu_backend.ocr.granular.scene8.run8 --set gval \\
        --step aitu_backend.ocr.granular.fix.small.chain:step --name chain1 --out /mnt/ssd2/aimpromptu/ocr/granular/fix/small/trials/gval/chain1 --rules
"""

from __future__ import annotations

import copy
import importlib
import os

ALL = ("size", "chords", "place", "signs", "heads")
MODULES = {k: f"aitu_backend.ocr.granular.fix.small.{k}" for k in ALL}
STEPS = os.environ.get("SMALL_STEPS", ",".join(ALL))


def steps() -> list[str]:
    s = [x.strip() for x in STEPS.split(",") if x.strip()]
    bad = [x for x in s if x not in ALL]
    if bad:
        raise ValueError(f"unknown steps {bad}: one of {ALL}")
    return s


def apply(scene: dict, img=None, names: list[str] | None = None) -> tuple[dict, dict]:
    names = steps() if names is None else names
    s, info = copy.deepcopy(scene), {}
    for n in names:
        s, i = importlib.import_module(MODULES[n]).apply(s, img)
        if i:
            info[n] = i
    return s, info


def step(scene: dict, img=None):
    return apply(scene, img)


def off(scene: dict, img=None):
    return apply(scene, img, names=[])
