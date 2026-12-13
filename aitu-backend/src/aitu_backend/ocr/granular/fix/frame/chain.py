# Copied from aitu-backend/ocr/lab/granular/fix/frame/chain.py by ocr/lab/export_app.py (lab commit f63f284e9400). Do not edit: change the lab and copy again.
"""3B.4.14 round 3: every step of the family in one post hoc step ``scene JSON in -> scene JSON out``, in this order:
``sameside`` (a second on one side of a stem) -> ``gap`` (a head between two staffs: its grupo's pentagrama) -> ``keys`` (a change of armadura split) -> ``claves`` (the línea-start clefs and key dropped,
the claves network again on those líneas only, CPU) -> ``octavas`` (a dropped octava line with its number).

    run7 --step aitu_backend.ocr.granular.fix.frame.chain:apply

``STEPS`` (module attribute, read at every call) chooses the steps and their order; each step keeps its own ``ON`` switch. ``ON = False`` returns the scene unchanged. ``info`` = {step: its info} of the steps that changed something.
"""

from __future__ import annotations

import importlib

ON = True
STEPS = "sameside,gap,keys,claves,octavas"


def _changed(i) -> bool:
    if isinstance(i, dict):
        return any(_changed(v) for v in i.values())
    if isinstance(i, (list, tuple)):
        return len(i) > 0
    return bool(i)


def apply(scene: dict, img, on: bool | None = None) -> tuple[dict, dict]:
    if not (ON if on is None else on):
        return scene, {}
    info = {}
    for name in [s for s in STEPS.split(",") if s]:
        step = importlib.import_module(f"{__package__}.{name}")
        scene, i = step.apply(scene, img)
        if _changed(i):
            info[name] = i
    return scene, info
