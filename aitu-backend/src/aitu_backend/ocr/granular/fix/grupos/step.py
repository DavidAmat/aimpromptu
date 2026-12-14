# Copied from aitu-backend/ocr/lab/granular/fix/grupos/step.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""The whole 3B.4.4 post hoc step on a línea scene: ``restore`` (a grupo dropped as adorno whose heads are mostly not adorno heads is put back) then ``posthoc.apply``
(chord, join, extend: heads left out of a grupo because their palo is faint).

    python -m aitu_backend.ocr.granular.base4.posthoc --set gval --step aitu_backend.ocr.granular.fix.grupos.step:step --name <label> --out /mnt/ssd2/aimpromptu/ocr/granular/fix/grupos/<label> --rules

Each part keeps its own switch (``restore.ON``, ``posthoc.ON``); both off -> the scene unchanged. Order in 3B.4.7: before the adorno step of 3B.4.2.
"""

from __future__ import annotations

from . import posthoc, restore as R


def step(scene: dict, img=None):
    """(scene, {"restore": changes, "posthoc": changes}); the input is never changed"""
    s, rc = R.restore(scene, img)
    s, pc = posthoc.apply(s, img)
    return s, {"restore": rc, "posthoc": pc}
