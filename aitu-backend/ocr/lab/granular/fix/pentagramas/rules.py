"""The rule checks of the pentagrama family (3B.4.1; contract ``lab/granular/rules/README.md``). The user's rule (gate G4): five parallel lines are a pentagrama.

- ``five-lines-pentagrama``: a five-line set that the finder (``detect.find_all``, run on the línea image) sees inside the crop's x range and that no staff of the scene covers (the same relation as
  ``staffs.complete``: the lines coincide with a scene staff, or continue it, or only partly share lines with it, which is not a new staff either);
- ``staff-cut-short``: a staff of the scene whose own found lines run on more than 2 spaces past its x0 or x1, the stretch lying inside the crop (the segmenter lost the lines under dense beams).

The línea image is found from ``scene["_linea"]["image"]["id"]`` under the scene roots of the sets (or ``scene["_linea"]["_png"]``); the finder result is cached per línea.
"""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from . import detect as D
from . import staffs as S

RULES = {
    "five-lines-pentagrama": "five parallel staff lines of the línea, inside the crop, are a pentagrama of the scene",
    "staff-cut-short": "a staff of the scene stops where its five lines go on (inside the crop)",
}

ROOTS = [Path("/mnt/ssd2/aimpromptu/ocr/granular/base4") / s / "scenes" for s in ("gval", "gtrain", "pdev")] + [Path("/mnt/ssd2/aimpromptu/ocr/granular/scene")]
SPLITS = ("val", "train", "pdev", "pval", "test")
_CACHE: dict = {}


def _png(image_id: str):
    for r in ROOTS:
        for sp in SPLITS:
            p = r / f"lineas-{sp}" / f"{image_id}.png"
            if p.is_file():
                return p
    return None


def _found(image_id: str):
    if image_id not in _CACHE:
        p = _png(image_id)
        _CACHE[image_id] = D.find_all(cv2.imread(str(p), cv2.IMREAD_GRAYSCALE), with_cut=False)[0] if p else None
    return _CACHE[image_id]


def check(scene, reading, boxes):
    lin = scene["_linea"]
    items = _found(lin["image"]["id"])
    if items is None:
        return []
    bx0, bx1 = scene["_box"][0], scene["_box"][2]
    staffs, _ = S.staffs_from_scene(lin)
    owner, rels = S.own(items, staffs)
    out = []
    skew = float(np.median([D.slope_of(g.cols) for g in staffs])) if staffs else 0.0
    for fi, f in enumerate(items):
        if fi in owner or any(r == "conflict" for _, r in rels[fi]):
            continue
        if staffs and abs(f["slope"] - skew) > S.SLOPE_TOL:
            continue
        if min(f["x1"], bx1) - max(f["x0"], bx0) <= 2 * f["space"]:
            continue
        out.append({"rule": "five-lines-pentagrama", "detail": f"five lines at spacing {f['space']} px, x {int(f['x0'])}-{int(f['x1'])}, y {float(np.nanmedian(f['cols'][0])):.0f}, no staff of the scene", "x0": f["x0"], "x1": f["x1"], "space": f["space"]})
    for gi, g in enumerate(staffs):
        pieces = [items[fi] for fi, og in owner.items() if og == gi]
        if not pieces:
            continue
        gx0, gx1 = S._ends(g.cols)
        sp = float(np.median([p["space"] for p in pieces]))
        ux0 = min(p["x0"] for p in pieces)
        ux1 = max(p["x1"] for p in pieces)
        for side, a, b in (("right", gx1, ux1), ("left", ux0, gx0)):
            if b - a > 2 * sp and min(b, bx1) - max(a, bx0) > sp:
                out.append({"rule": "staff-cut-short", "detail": f"staff {gi} ({lin['staffs'][gi]['role']}) x {gx0}-{gx1}, its lines go on to {int(ux1) if side == 'right' else int(ux0)}", "staff": gi, "side": side})
    return out
