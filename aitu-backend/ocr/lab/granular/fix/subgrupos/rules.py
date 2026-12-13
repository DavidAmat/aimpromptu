"""The rule checks of the own-beams family (3B.4.8): the user's hard rule "a member's figure comes from the líneas gruesas its own palo reaches (full beams, partial beams, stubs), never from the rest of
its grupo; a staff line is never a línea gruesa" as code, for ``lab/granular/rules/run.py`` (``rules/README.md`` section 1).

``check(scene, reading, boxes)``: ``scene`` = the crop scene with the whole línea scene under ``scene["_linea"]`` (línea pixels), ``scene["_box"]`` (the crop's box in línea pixels), ``scene["_shift"]``
(crop pixel + shift = línea pixel). Both rules run on the grupos of the línea whose box centre lies in the crop's box; a violation's ``box`` is in the crop's pixels. Nothing of ``scene`` is changed, the
truth and the reading are never used. The ink is the línea's grey PNG found by the línea's name under the scene roots (the same image in any root); without it the check returns [] (a rule on the ink).

- ``subgrupo-own-beams``: a grupo member whose count on an inner side (a side that has a neighbour) differs by one from the líneas gruesas its own palo reaches in the ink (``ink.side_count``), where the
  other inner sides of the grupo that the ink can count all agree with the net: the local test of the step (``step.decide``, default ``step.CFG``).
- ``subgrupo-staff-line-beam``: a poly of a grupo (full beam or stub) whose ink, outside the other polys of the grupo, is no thicker than a staff line of the línea and lies along a staff line (its centre
  within ``STOL`` SP of a line's y): a staff line taken as a línea gruesa.
"""

from __future__ import annotations

import functools
import glob

import cv2
import numpy as np

from ..grupos import geom as G
from . import ink
from . import step as ST

ROOTS = ("/mnt/ssd2/aimpromptu/ocr/granular/scene6/*/scenes/lineas-*/", "/mnt/ssd2/aimpromptu/ocr/granular/base4/*/scenes/lineas-*/")
SP = 24.0
STOL = 0.2  # SP: the poly's ink lies along a staff line when its centre is this close to the line's y
STAFF_PLUS = 3.5  # px: "no thicker than a staff line" = at most the line's thickness (``ink.Staff``) plus this
STAFF_FILL = 0.6  # ... and fills at most this part of the poly's own part (a printed beam fills it, a staff line through a net's poly does not)
MIN_COLS = 5  # the poly's columns looked at (every 2 px, away from the palos) must be at least this many
MIN_SHARE = 0.6  # the part of those columns where the ink is thin and on a line

RULES = {
    "subgrupo-own-beams": "a grupo member whose count on an inner side differs by one from the líneas gruesas its own palo reaches in the ink, where the rest of the grupo agrees with the net (a stub given to the neighbour, a missed stub, a staff line taken)",
    "subgrupo-staff-line-beam": "a beam or stub poly of a grupo that is only a staff line in the ink (no thicker than a staff line, along a line of the pentagrama): a staff line is never a línea gruesa",
}


@functools.lru_cache(maxsize=4)
def _grey(name: str):
    for r in ROOTS:
        for p in sorted(glob.glob(r + f"{name}.png")):
            img = cv2.imread(p, cv2.IMREAD_GRAYSCALE)
            if img is not None:
                img.flags.writeable = False
                return img
    return None


_STAFF: dict = {}


def _staff(name: str, lin: dict, img):
    """``ink.Staff`` of the línea, kept for the last few líneas (the runner calls once per crop and the crops of a línea come together)"""
    if name not in _STAFF:
        if len(_STAFF) >= 4:
            _STAFF.pop(next(iter(_STAFF)))
        _STAFF[name] = ink.Staff(lin, img)
    return _STAFF[name]


def _inside(b, box) -> bool:
    cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
    return box[0] <= cx <= box[2] and box[1] <= cy <= box[3]


def _to_crop(b, shift) -> list:
    return [round(float(b[0]) - shift[0], 1), round(float(b[1]) - shift[1], 1), round(float(b[2]) - shift[0], 1), round(float(b[3]) - shift[1], 1)]


def _minus(iv: tuple, others: list) -> list:
    """the parts of the interval ``iv`` not covered by ``others``"""
    out = [iv]
    for lo, hi in others:
        nxt = []
        for a, b in out:
            if hi <= a or lo >= b:
                nxt.append((a, b))
                continue
            if lo > a:
                nxt.append((a, lo))
            if hi < b:
                nxt.append((hi, b))
        out = nxt
    return [(a, b) for a, b in out if b - a > 0.5]


def _poly_ink(img, g: dict, k: int, staff) -> tuple:
    """(columns looked at, columns where the ink of poly k outside the others is thin and on a staff line): per column the dark run of the poly's own part"""
    p = g["polys"][k]
    pts = p["points"]
    xs = [q[0] for q in pts]
    palos = [G.palo_x(m) for m in g["members"]]
    n = thin = 0
    for x in np.arange(min(xs) + 2, max(xs) - 1, 2.0):
        if any(abs(x - px) <= 4 for px in palos):
            continue
        r = G._y_at(pts, float(x))
        if r is None:
            continue
        others = []
        for j, q in enumerate(g["polys"]):
            if j == k:
                continue
            qx = [v[0] for v in q["points"]]
            if min(qx) <= x <= max(qx):
                s = G._y_at(q["points"], float(x))
                if s is not None:
                    others.append((s[0] - 1.0, s[1] + 1.0))
        parts = _minus(r, others)
        if not parts:
            continue
        col = img[:, int(round(x))] < ink.INK
        dk = [i for a, b in parts for i in range(max(0, int(a)), min(len(col), int(np.ceil(b)))) if col[i]]
        height = sum(b - a for a, b in parts)
        n += 1
        if not dk:
            continue
        c = float(np.mean(dk))
        # the ink (counted, not the longest run: a printed beam has white specks) is no thicker than a staff line, fills little of the poly, and lies along a line
        if len(dk) <= STAFF_FILL * height and any(abs(c - y) <= STOL * SP and len(dk) <= (w if w == w else 4.0) + STAFF_PLUS for y, w in staff.at(float(x))):
            thin += 1
    return n, thin


def check(scene: dict, reading: str, boxes: dict | None) -> list[dict]:
    lin = scene["_linea"]
    box, shift = scene["_box"], scene["_shift"]
    name = lin["image"]["id"]
    img = _grey(name)
    if img is None:
        return []
    out: list[dict] = []
    staff = _staff(name, lin, img)
    cfg = ST.CFG
    for g in lin.get("grupos", []):
        if not _inside(g["box"], box):
            continue
        if len(g.get("members", [])) >= 2:
            for r in ST.decide(ST.sides_of(lin, img, g, cfg, staff if cfg.smargin is not None else None), cfg):
                m = g["members"][r["member"]]
                out.append({"rule": "subgrupo-own-beams", "box": _to_crop(m["palo"], shift), "grupo": g["id"], "member": r["member"], "side": r["side"], "net": r["net"], "ink": r["new"],
                            "detail": f"grupo {g['id']} member {r['member']} {r['side']}: the net counts {r['net']}, the ink {r['new']} (columns {r['cols']}); the other {r['others']} sides of the grupo that the ink counts: {r['agree']} agree"})
        for k, p in enumerate(g.get("polys", [])):
            n, thin = _poly_ink(img, g, k, staff)
            if n >= MIN_COLS and thin >= MIN_SHARE * n:
                xs = [q[0] for q in p["points"]]
                ys = [q[1] for q in p["points"]]
                out.append({"rule": "subgrupo-staff-line-beam", "box": _to_crop([min(xs), min(ys), max(xs), max(ys)], shift), "grupo": g["id"], "poly": k, "level": p.get("level"), "stub": bool(p.get("stub")),
                            "detail": f"grupo {g['id']} poly {k} (level {p.get('level')}{', stub' if p.get('stub') else ''}): {thin} of {n} columns hold only a staff line's ink outside the other polys"})
    return out
