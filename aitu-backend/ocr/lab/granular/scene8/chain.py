"""scene-8 (Phase 3B.4.15, round 3): scene-7 scene -> frame (3B.4.14, ``fix.frame.chain``) -> figuras (3B.4.12, ``fix.figuras.chain``) -> signs (3B.4.13, ``fix.signs.chain``),
and the reader switches of 3B.4.13 (``fix.signs.chain.FLAGS``). A post hoc step ``scene JSON in -> scene JSON out`` (``base4.posthoc``'s contract).

``STEPS`` (module attribute, or ``SCENE8_STEPS=frame,figuras,signs``; empty = none) chooses the families and their order. With no family and the reader switches off the output is scene-7's.
Run it with ``scene8.run`` (sets the reader switches, then ``scene7.run7``).
"""

from __future__ import annotations

import importlib
import os

ALL = ("frame", "figuras", "signs")
STEPS = os.environ.get("SCENE8_STEPS", ",".join(ALL))
MODULES = {"frame": "lab.granular.fix.frame.chain", "figuras": "lab.granular.fix.figuras.chain", "signs": "lab.granular.fix.signs.chain"}


def steps() -> list[str]:
    return [s for s in STEPS.split(",") if s]


def apply(scene: dict, img) -> tuple[dict, dict]:
    info = {}
    for name in steps():
        mod = importlib.import_module(MODULES[name])
        scene, i = mod.apply(scene, img)
        if i:
            info[name] = i
    return scene, info
