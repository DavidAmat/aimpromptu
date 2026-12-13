"""3B.4.14 round 3: the two head steps one after the other: ``sameside`` (a second on one side of a stem) then ``gap`` (a head between two staffs in the wrong pentagrama).

    run7 --step lab.granular.fix.frame.heads_chain:apply

Each step keeps its own switch (``sameside.ON``, ``gap.ON``); ``info`` = {"sameside": ..., "gap": ...} of the steps that changed something. ``ON = False`` returns the scene unchanged.
"""

from __future__ import annotations

from . import gap, sameside

ON = True


def apply(scene: dict, img, on: bool | None = None) -> tuple[dict, dict]:
    if not (ON if on is None else on):
        return scene, {}
    info = {}
    for name, step in (("sameside", sameside), ("gap", gap)):
        scene, i = step.apply(scene, img)
        if i:
            info[name] = i
    return scene, info
