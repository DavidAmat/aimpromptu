# Copied from aitu-backend/ocr/lab/granular/fix/figuras/chain.py by ocr/lab/export_app.py (lab commit f63f284e9400). Do not edit: change the lab and copy again.
"""The steps of 3B.4.12 (figuras) in one post hoc step after the scene-7 chain: voices -> palos -> ganchos -> sub2 -> counts (``ON``: one switch each; all off = the scene unchanged).

    run7 --step aitu_backend.ocr.granular.fix.figuras.chain:step        # all on
    run7 --step aitu_backend.ocr.granular.fix.figuras.chain:off         # all off (identity)

``SCENE8_FIGURAS=voices,palos`` (env) chooses the steps when ``chain.configure()`` is called with no argument.
"""

from __future__ import annotations

import os

from . import ganchos, palos, sub2, voices

ORDER = ("voices", "palos", "ganchos", "sub2", "counts")
MODS = {"voices": voices, "palos": palos, "ganchos": ganchos, "sub2": sub2}  # + "counts" (imported late: counts imports chain)
ON = {k: True for k in ORDER}


def configure(names: str | None = None) -> dict:
    """set ``ON`` from a comma list (None: the env ``SCENE8_FIGURAS``, else all on)"""
    names = os.environ.get("SCENE8_FIGURAS") if names is None else names
    if names is not None:
        want = {n.strip() for n in names.split(",") if n.strip()}
        for k in ORDER:
            ON[k] = k in want
    return dict(ON)


def apply(scene: dict, img=None, on: dict | None = None) -> tuple[dict, dict]:
    if "counts" not in MODS:
        from . import counts

        MODS["counts"] = counts
    on = dict(ON if on is None else on)
    info = {}
    s = scene
    for k in ORDER:
        s, inf = MODS[k].apply(s, img, on=bool(on.get(k)))
        info[k] = inf
    return s, info


def step(scene: dict, img=None):
    return apply(scene, img)


def off(scene: dict, img=None):
    return apply(scene, img, on={k: False for k in ORDER})
