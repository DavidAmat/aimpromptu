"""The post hoc steps of 3B.4.10 in one step, after the scene-6 chain: chord heads (``fix.heads.step``) -> alteraciones of ornament signs (``fix.ornament.step``).

    python -m lab.granular.fix.heads.run6 --set gval --step lab.granular.fix.heads.chain:apply --name small [--rules]

Each step keeps its own switches (``fix.heads.step.SAME_PLACE`` / ``SECOND_OFF``, ``fix.ornament.step.ON``). The input is never changed (each step copies).
"""
from __future__ import annotations


def apply(scene, img):
    from . import step as H
    from ..ornament import step as O

    info = {}
    r = H.apply(scene, img)
    scene, i1 = r if isinstance(r, tuple) else (r, None)
    r = O.apply(scene, img)
    scene, i2 = r if isinstance(r, tuple) else (r, None)
    if i1:
        info["heads"] = i1
    if i2:
        info["ornament"] = i2
    return scene, info
