# Copied from aitu-backend/ocr/lab/granular/fix/small/place.py by ocr/lab/export_app.py (lab commit f63f284e9400). Do not edit: change the lab and copy again.
"""3B.4.16 the place of a SMALL head on ledger lines, from the staff's geometry: a post hoc step ``scene JSON in -> scene JSON out``.

The scene's ``place`` of a head outside the staff comes from the ledger lines found on the ink beside the head (``det/figuras/ink.Ink.place``). Beside a small head
the ledger lines are short and partly hidden by the head, and the count may miss one: liszt rhapsodies p0114 l1 h73 (E6 read D6), chopin etudes p0095 l5 h6, h74.
Here the place is also computed from the five staff lines alone (the bottom line's y, the spacing of the staff at the head's x): ``geo = (y_bottom - y_centre) / (space / 2)``.
When ``geo`` is within ``Cfg.margin`` of a whole place and that place differs from the scene's, the scene's place takes it.

Measured on the matched heads of gval, gtrain and pdev (scene-8 against the truth, the perfect heads with real boxes; scratch ``pl.py`` of the notes): on small heads off the
staff, margin 0.2 fixes 6 heads (3 distinct) and breaks none of 418; on NORMAL heads the same rule breaks 35 heads and fixes none (the staff's spacing drifts more than
the ink's count fails), so it is for small heads only. The deepest ledger line the new place needs must stick out of the head in the ink (``ledger_seen``): pdev chopin feuille_d_album p0001 l4
h53, a small G3 hanging well below the second ledger line, has geo -5.82 but no third ledger line (F3 refused). ``ON = False`` (or ``on=False``) returns a copy, byte for byte. The input is never changed.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass

import numpy as np

from . import size as SZ

ON = True
VERSION = "small-place-1"


@dataclass(frozen=True)
class Cfg:
    margin: float = 0.2  # |geo - round(geo)| at most this (half spaces)
    ledger_hi: int = 9  # a place above this or below ledger_lo is off the staff
    ledger_lo: int = -1
    ledger_ink: bool = True  # the deepest ledger line the new place needs is in the ink beside the head
    stick: float = 0.3  # spaces beside the head where a ledger line sticks out
    ink_min: float = 0.5  # dark share of the best row (within ledger_dy px of the line) on one side
    ledger_dy: int = 5  # worn prints: liszt p0114 h73 has its line 2-5 px above the staff geometry, ink 0.57 on one side; chopin feuille p0001 h53 (no line) under 0.5 within 6 px


CFG = Cfg()


def geo_place(staff: dict, x: float, y: float) -> float:
    L = np.array(staff["lines"], float)
    xs = L[:, 0]
    ys = [float(np.interp(x, xs, L[:, 1 + k])) for k in range(5)]
    sp = (ys[4] - ys[0]) / 4.0
    return (ys[4] - y) / (0.5 * sp)


def ledger_seen(img, staff: dict, box, r: int, cfg: Cfg) -> bool:
    """the deepest ledger line that place ``r`` needs (r itself when it is on a line, else the line on the staff's side of it) sticks out of the head in the ink"""
    if img is None:
        return True
    line = r if r % 2 == 0 else (r + 1 if r < 0 else r - 1)
    L = np.array(staff["lines"], float)
    x = 0.5 * (box[0] + box[2])
    ys = [float(np.interp(x, L[:, 0], L[:, 1 + k])) for k in range(5)]
    sp = (ys[4] - ys[0]) / 4.0
    y = ys[4] - line * sp / 2.0
    w = max(3, int(round(cfg.stick * sp)))
    H, W = img.shape[:2]
    best = 0.0
    for x0, x1 in ((int(box[0]) - w, int(box[0]) - 1), (int(box[2]) + 1, int(box[2]) + w)):
        x0, x1 = max(0, x0), min(W, x1)
        if x1 <= x0:
            continue
        for yy in range(int(round(y)) - cfg.ledger_dy, int(round(y)) + cfg.ledger_dy + 1):
            if 0 <= yy < H:
                best = max(best, float((img[yy, x0:x1] < 128).mean()))
    return best >= cfg.ink_min


def _small_ids(scene: dict) -> set:
    m = SZ.measure(scene)
    ids = {h for h, v in m.items() if v.get("small") and not v.get("skip")}
    ids |= {h["id"] for h in scene["heads"] if h.get("small") and not (m.get(h["id"]) or {}).get("skip")}
    ids |= {hid for a in scene.get("adornos", []) for mm in a["members"] for hid in mm["heads"]}
    return ids


def apply(scene: dict, img=None, on: bool | None = None, cfg: Cfg | None = None) -> tuple[dict, dict]:
    cfg = cfg or CFG
    s = copy.deepcopy(scene)
    if not (ON if on is None else on):
        return s, {}
    small = _small_ids(s)
    staffs = {st["index"]: st for st in s["staffs"]}
    log, refused = [], []
    for h in s["heads"]:
        if h["id"] not in small or h.get("place") is None:
            continue
        st = staffs.get(h["pentagrama"])
        if st is None or st.get("small"):
            continue
        pl = int(h["place"])
        if cfg.ledger_lo <= pl <= cfg.ledger_hi:
            continue
        b = h["box"]
        g = geo_place(st, 0.5 * (b[0] + b[2]), 0.5 * (b[1] + b[3]))
        r = int(round(g))
        if r == pl or abs(g - r) > cfg.margin or cfg.ledger_lo <= r <= cfg.ledger_hi:
            continue
        if cfg.ledger_ink and not ledger_seen(img, st, b, r, cfg):
            refused.append({"head": h["id"], "old": pl, "new": r, "geo": round(g, 2), "why": "no-ledger-ink"})
            continue
        log.append({"head": h["id"], "old": pl, "new": r, "geo": round(g, 2)})
        h["place"] = r
    if log or refused:
        s.setdefault("params", {})["small_place"] = {"version": VERSION, "changes": log, "refused": refused}
    return s, {"place": len(log)} if log else {}


def step(scene: dict, img=None):
    return apply(scene, img)


def step_off(scene: dict, img=None):
    return apply(scene, img, on=False)
