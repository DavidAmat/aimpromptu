# Copied from aitu-backend/ocr/lab/granular/scene/conflicts.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""Who owns a printed mark (3B.3.1.2): the rules between detectors that ``assemble.build_scene`` applies, and the audit that counts what is left in conflict.

Pure code (no network, no image beyond the ``Ink`` it is given). The rules, each with the reason that goes to ``dropped`` (``"detector": "scene"``):

- ``armadura``: a sign of an armadura is no alteración (``is_armadura_sign``), and no head in no unit (``head_on_armadura``).
- ``octava``: the dot of an octava's line is no puntillo, a digit of an octava is no número (``in_octava``).
- ``silencio``: the dot of a silencio is no puntillo of a nota (``is_silencio_dot``).
- ``silencio``: a small head of a figura, or of no unit, whose centre lies in a silencio's box is the rest's own blob (``head_in_silencio``).
- ``alteracion``: a puntillo of a nota inside an alteración's box is a stroke of that sign (``in_alteracion``).
- ``adorno``: a grupo or figura whose heads an adorno took is left out (``assemble``: ``grupos_de_adorno`` / ``figuras_de_adorno``).
- ``outside-pentagramas``: a head farther than ``OUTSIDE_SP`` staff spaces from every pentagrama of the línea with no ledger line found on the way is no note of the línea (a footnote's example printed under it).
- ``palo``: an orphan head that a stem of a figura or of a grupo member serves (``unit_serving``: the stem stands at the head's edge and runs over it) belongs to that unit: a second beside its neighbour, a head at the far end of a chord's stem.
- ``touch``: an orphan head stacked on (touching, within a head's width) a head that a figura or a grupo member holds is of that chord (``unit_touching``).
- orphans (``assemble``): every head the Grupos network is sure of that ends in no unit is an orphan (``why``), never lost in silence; only a head that a rule proved no note goes to ``dropped``.

``audit(scenes)`` counts the pairs of items of different detectors whose boxes overlap (IoU >= ``IOU`` or the centre of one inside the other) in finished scenes.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict

# each rule of this module can be switched off (the measure per step of 3B.3.1.2 runs the scenes with one more on each time); all on is the scene
ON = {"orphans": True, "outside": True, "armadura": True, "alteracion": True, "adopt": True, "silencio": True, "touch": True}

OUTSIDE_SP = 6.0
IOU = 0.3
# the reasons of a detector for dropping a head that prove it is no note of the línea (``figuras.predict``: "a head cut by the image's edge, far from its pentagrama: a note of the neighbour línea";
# "a head far from its pentagrama with no ledger lines: a text, a metronome mark"): see ``not_a_note``
# and, seen on all val scenes (the 7 heads of these two reasons: a slur's end, a dot, a "Ped." text, two heads of a metronome mark, a blob on a rest): "small-no-unit" and "no-palo" of ``adornos.predict``
# (a small head no unit holds / no stem could be found for). "chord-neighbour" (a small head beside a chord's head) is a real note and stays an orphan.
NOT_A_NOTE = {"cut-by-edge", "no-ledger-lines", "no-pentagrama", "small-no-unit", "no-palo"}


def ctr(b):
    return 0.5 * (b[0] + b[2]), 0.5 * (b[1] + b[3])


def area(b):
    return max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])


def inter(a, b):
    return max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))


def iou(a, b):
    i = inter(a, b)
    return i / max(1e-9, area(a) + area(b) - i)


def centre_in(a, b) -> bool:
    x, y = ctr(a)
    return b[0] <= x <= b[2] and b[1] <= y <= b[3]


def overlap(a, b, t: float = IOU) -> bool:
    """the audit's test: IoU >= t or the centre of one inside the other"""
    return iou(a, b) >= t or centre_in(a, b) or centre_in(b, a)


# ------------------------------------------------------------------------------------------------------------------------------ the rules


def is_armadura_sign(box, sign_boxes) -> bool:
    """a sign of an armadura is no alteración: it overlaps (IoU >= 0.3, or half of it inside) a sign or the box of an armadura"""
    return any(iou(box, b) >= IOU or inter(box, b) >= 0.5 * area(box) for b in sign_boxes)


def head_on_armadura(box, sign_boxes) -> bool:
    """a head in no unit whose centre lies in a sign of an armadura (a natural or a flat of a key change that a network took for a small head) is no note"""
    return ON["armadura"] and any(centre_in(box, b) for b in sign_boxes)


def head_in_silencio(box, small, owner, sil_boxes, centre_only: bool = True) -> bool:
    """a small head of a figura (or in no unit) whose centre lies in the box of a silencio the network is sure of is the blob of that rest, not a note (a head of a grupo never is: stems say it is a note)"""
    return ON["silencio"] and bool(small) and owner in ("figura", "orphan") and any(centre_in(box, b) for b in sil_boxes)


def in_octava(box, oct_boxes, t: float = 0.5) -> bool:
    """a digit (número) or a dot (puntillo) that lies in the number or the line of an octava: it is that octava's own"""
    return any(inter(box, b) > t * area(box) for b in oct_boxes)


def number_is_octava_digit(box, oct_boxes) -> bool:
    return any(iou(box, b) > IOU or inter(box, b) > 0.5 * area(box) for b in oct_boxes)


def in_alteracion(box, alt_boxes, t: float = 0.8) -> bool:
    """a dot (puntillo of a nota) that lies inside an alteración's box (the head of a natural's stroke, a flat's loop) is a part of that sign: a puntillo is printed to the right of a head, never in a sign"""
    return ON["alteracion"] and any(inter(box, b) >= t * area(box) for b in alt_boxes)


def is_silencio_dot(box, silencios) -> bool:
    """the dot of a silencio (the silencio's own ``puntillo`` box) is no puntillo of a nota"""
    return any(s.get("puntillo") and iou(box, s["puntillo"]) > 0.5 for s in silencios)


def not_a_note(reason: str) -> bool:
    """does a detector's reason for dropping a head prove that it is NOT a note? (then the head goes to ``dropped``; any other head the Grupos network is sure of is an orphan)"""
    return not ON["orphans"] or str(reason) in NOT_A_NOTE


ADOPT_EDGE = 7.0  # px (0.3 space): a stem stands at a head's left or right edge within this
ADOPT_REACH = 12.0  # px (0.5 space): a head may lie this far beyond the end of the stem that serves it


def palo_serves(head, palo, edge: float = ADOPT_EDGE, reach: float = ADOPT_REACH):
    """does the stem ``palo`` serve the head box ``head``? The stem stands on one of the head's two sides (its centre x within ``edge`` px of the head's left or right edge) and the head's centre lies within
    the stem's y range (+- ``reach``): a second beside another head of a chord, a head at the far end of a long stem. -> the distance of the stem's centre to the nearest edge of the head, or None"""
    hx, hy = ctr(head)
    px = 0.5 * (palo[0] + palo[2])
    d = min(abs(px - head[0]), abs(px - head[2]))
    if d > edge or not (palo[1] - reach <= hy <= palo[3] + reach):
        return None
    return d


def unit_serving(head, palos):
    """palos = [(palo box, unit key)] -> the key of the unit whose stem serves ``head`` best (the nearest edge), or None"""
    best = None
    for p, key in palos if ON["adopt"] else ():
        if p is None:
            continue
        d = palo_serves(head, p)
        if d is not None and (best is None or d < best[0]):
            best = (d, key)
    return best[1] if best else None


TOUCH_GAP = 3.0  # px: two heads stacked in one chord touch (a head is about 25 px high)


def unit_touching(head, others):
    """others = [(head box, unit key)] of the heads that units hold -> the key of the unit holding the head that ``head`` is stacked on (the boxes touch or overlap vertically, the centres are less than one head's width apart
    horizontally: the same chord, a second or a third), the nearest one, or None. Two notes of a run never are that close."""
    if not ON["touch"]:
        return None
    hx, hy = ctr(head)
    hw = head[2] - head[0]
    best = None
    for b, key in others:
        gap = max(b[1] - head[3], head[1] - b[3])
        dx = abs(ctr(b)[0] - hx)
        if gap <= TOUCH_GAP and dx <= 1.0 * hw:
            d = math.hypot(dx, ctr(b)[1] - hy)
            if best is None or d < best[0]:
                best = (d, key)
    return best[1] if best else None


def staff_distance(ic, cx: float, cy: float):
    """-> (the distance in staff spaces from (cx, cy) to the nearest pentagrama of the línea (0 inside it), its index); (None, None) with no pentagrama"""
    best = (None, None)
    for i, s in enumerate(ic.staffs):
        ln = ic.lines_at(i, min(max(cx, s.x0), s.x1))
        sp = (ln[4] - ln[0]) / 4.0
        if sp <= 0:
            continue
        d = max(ln[0] - cy, cy - ln[4], 0.0) / sp
        if best[0] is None or d < best[0]:
            best = (d, i)
    return best


def outside_pentagramas(ic, cx: float, cy: float, got: int) -> bool:
    """a point farther than ``OUTSIDE_SP`` staff spaces from every pentagrama of the línea with no ledger line found on the way (``got`` = the ledger lines found, ``Ink.place(detail=True)``)"""
    if not ON["outside"]:
        return False
    d, _ = staff_distance(ic, cx, cy)
    return d is not None and d > OUTSIDE_SP and got == 0


# ------------------------------------------------------------------------------------------------------------------------------ the audit


def items_of(s: dict) -> list:
    """(kind, id, box) of every box of a scene that one detector owns; a head's kind is ``head:<owner>``, an octava is two items (``oct-num``, ``oct-line``)"""
    out = [(f"head:{h['owner']}", h["id"], h["box"]) for h in s["heads"]]
    out += [("alteracion", a["id"], a["box"]) for a in s["alteraciones"]]
    out += [(f"puntillo:{p['of']}", f"p{i}", p["box"]) for i, p in enumerate(s["puntillos"])]
    out += [("silencio", x["id"], x["box"]) for x in s["silencios"]]
    out += [("numero", f"n{i}", n["box"]) for i, n in enumerate(s["numeros"])]
    for i, o in enumerate(s["octavas"]):
        if o.get("numero"):
            out.append(("oct-numero", f"o{i}", o["numero"]))
        out.append(("oct-linea", f"o{i}", o["linea"]))
    out += [("trino", f"t{i}", t["box"]) for i, t in enumerate(s["trinos"])]
    out += [("clave", c["id"], c["box"]) for c in s["claves"]]
    for i, a in enumerate(s["armaduras"]):
        out += [("arm-signo", f"m{i}.{j}", sg["box"]) for j, sg in enumerate(a["signs"])]
    return out


def pairs_of(s: dict, t: float = IOU) -> list:
    """the overlapping pairs of items of different detectors of one scene: [(kind a, id a, kind b, id b, iou)], kinds sorted (two heads of different owners are of different detectors; the two boxes of one octava are one)"""
    it = items_of(s)
    out = []
    for i in range(len(it)):
        ka, ia, ba = it[i]
        for j in range(i + 1, len(it)):
            kb, ib, bb = it[j]
            if ka == kb or (ka.startswith("oct-") and kb.startswith("oct-") and ia == ib):
                continue
            if overlap(ba, bb, t):
                a, b = sorted(((ka, ia), (kb, ib)))
                out.append((a[0], a[1], b[0], b[1], round(iou(ba, bb), 3)))
    return out


def audit(scenes, t: float = IOU, n_examples: int = 3):
    """scenes: iterable of (name, scene dict) -> (Counter of (kind a, kind b), {pair of kinds: [(scene, id a, id b, iou)]}, Counter of the scene's own drops by (item, why))"""
    cnt: Counter = Counter()
    ex: dict = defaultdict(list)
    own: Counter = Counter()
    for name, s in scenes:
        for ka, ia, kb, ib, v in pairs_of(s, t):
            cnt[(ka, kb)] += 1
            if len(ex[(ka, kb)]) < n_examples:
                ex[(ka, kb)].append((name, ia, ib, v))
        for d in s["dropped"]:
            if d["detector"] == "scene":
                own[(d["item"], d["why"])] += 1
    return cnt, dict(ex), own


def head_in_unit_dist(a, b) -> float:
    return math.hypot(ctr(a)[0] - ctr(b)[0], ctr(a)[1] - ctr(b)[1])
