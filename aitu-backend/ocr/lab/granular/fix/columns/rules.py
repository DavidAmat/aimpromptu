"""The rule checks of alignment (3B.4.17): the user's hard rules on columns and on the symmetry of grupos, as code checks on a reading.

For ``lab/granular/rules/run.py`` (``check(scene, reading, boxes) -> [violation]``; the reading is the text of the ``.ann``, ``boxes`` its
``boxes.json`` in crop pixels, 24 px a staff space; no boxes -> no violation). ``line`` in a ``detail`` is the 0-based text line of the column
(the ``line`` of ``boxes["heads"]``). The checks use the switches as they stand when ``check`` runs (``fix.columns.flags``): the layout of rule 2
and the drawing of rules 3-5 are those of the module's CURRENT ``fix.spacing.layout`` / ``aitu_ocr.drawing`` switches.

- ``column-other-hand`` (on the reading): two units of different pentagramas (no nota de adorno) in different columns whose stem-side heads overlap
  sideways by more than ``OVERLAP_HALF`` of the narrower head, each the other's best partner (no unit of the other's pentagrama in its own column
  overlaps it that much). ``"second": true`` when either unit has a head across its stem by a second.
- ``second-moves-column`` (on the layout): a column that holds a head across its stem by a second whose ``x`` in ``layout.build`` stands more than
  ``COLUMN_TOL_PX`` from the median of the stem-side centres of its heads (the displaced heads left out; notas de adorno left out).
- ``alteracion-moves-column`` (on the drawing): the shift (drawn - printed, less the crop's offset) of a column that holds an alteración (a head
  with a sign, any unit of the column) differs from the mean shift of its neighbouring main columns by more than ``SIGN_SHIFT_SS``.
- ``grupo-symmetry`` (on the drawing): three members of one grupo printed at equal gaps (``count.symmetry``) drawn at gaps that differ by more
  than ``count.SYM_DRAW``.
- ``chord-off-other-hand`` (on the drawing): two units of different pentagramas (no nota de adorno) whose stem-side heads overlap in the print by
  more than ``OVERLAP_HALF`` of the narrower head, drawn with their stem-side anchors more than ``ANCHOR_SS`` apart.

A drawing that fails gives no violation for the last three (``measure.py`` counts those).
"""

from __future__ import annotations

import re
import statistics

from aitu_ocr.annotation import parse

from ..spacing import layout as LY
from ..spacing import measure as M
from . import count as C
from . import geom as G

SPACE = 24.0
#: Two heads overlap "in the print" when their sideways overlap is more than this share of the narrower head (the reader's ``OVERLAP_HALF``, rule b of the columns).
OVERLAP_HALF = 0.5
#: A column's x may differ from the median of its stem-side head centres by at most a quarter staff space (6 px): more is a column moved by something else than its stem side.
COLUMN_TOL_PX = 6.0
#: A column with an alteración may stand out of the line of its neighbours by at most half a staff space: the alteración takes room before the column, it does not move it.
SIGN_SHIFT_SS = 0.5
#: Two chords of different hands that the print aligns may be drawn at most half a staff space apart (the stem-side anchors).
ANCHOR_SS = 0.5
GRACE = ("gr", "gr/")
RULES = {
    "column-other-hand": f"two units of different pentagramas whose stem-side heads overlap by more than {OVERLAP_HALF} of the narrower head are in different columns",
    "second-moves-column": f"the x of a column that holds a second differs by more than {COLUMN_TOL_PX} px from the median of its stem-side head centres",
    "alteracion-moves-column": f"a column with an alteración is drawn more than {SIGN_SHIFT_SS} staff space off its neighbours' shift",
    "grupo-symmetry": f"three members of a grupo printed at equal gaps are drawn at gaps that differ by more than {C.SYM_DRAW} staff space",
    "chord-off-other-hand": f"two units of different hands aligned in the print are drawn with their stem-side anchors more than {ANCHOR_SS} staff space apart",
}
_NAME = re.compile(r"^([A-G])(-?\d+)")
_LETTERS = "CDEFGAB"


def _step(name: str | None) -> int | None:
    """The diatonic number of a head name ("F4" -> 31; a sign before or after the name does not matter)."""
    m = _NAME.match(re.sub(r"^[#bnx]+(?=[A-G])", "", name or ""))
    return int(m.group(2)) * 7 + _LETTERS.index(m.group(1)) if m else None


def _boxed(u: dict) -> list[int]:
    return [i for i, b in enumerate(u["boxes"]) if b is not None]


def stem_side(u: dict) -> list[int]:
    """The head indices of a unit (as written) on the normal side of its stem; only the heads with a box."""
    idx = _boxed(u)
    return [idx[i] for i in G.normal_heads([u["boxes"][i] for i in idx], G.stem_up(u["stem"]))] if idx else []


def second_displaced(u: dict) -> list[int]:
    """The head indices across the stem (``geom.displaced_heads``) that stand a step from another head of the unit (a second moved them)."""
    idx = _boxed(u)
    if len(idx) < 2:
        return []
    steps = {i: _step(u["names"][i]) for i in idx}
    out = []
    for j in G.displaced_heads([u["boxes"][i] for i in idx], G.stem_up(u["stem"])):
        i = idx[j]
        if steps[i] is not None and any(o != i and steps[o] is not None and abs(steps[o] - steps[i]) == 1 for o in idx):
            out.append(i)
    return out


def overlap(u: dict, v: dict) -> float:
    """The largest sideways overlap of a stem-side head of ``u`` with one of ``v``, as a share of the narrower of the two (0 when none)."""
    best = 0.0
    for i in stem_side(u):
        a = u["boxes"][i]
        for j in stem_side(v):
            b = v["boxes"][j]
            best = max(best, (min(a[2], b[2]) - max(a[0], b[0])) / max(min(a[2] - a[0], b[2] - b[0]), 1.0))
    return best


def _union(*us: dict) -> list[float]:
    bs = [u["boxes"][i] for u in us for i in stem_side(u)]
    return [round(min(b[0] for b in bs), 1), round(min(b[1] for b in bs), 1), round(max(b[2] for b in bs), 1), round(max(b[3] for b in bs), 1)]


def _pairs(us: dict):
    """Every pair of units of different pentagramas, neither a nota de adorno, both with a stem-side head."""
    keys = [k for k, u in us.items() if u["size"] not in GRACE and stem_side(u)]
    for ai, a in enumerate(keys):
        for b in keys[ai + 1:]:
            if a[1] != b[1]:
                yield a, b


# ------------------------------------------------------------------ 1. on the reading

def column_other_hand(us: dict) -> list[dict]:
    out = []
    for ka, kb in _pairs(us):
        u, v = us[ka], us[kb]
        if u["col"] == v["col"]:
            continue
        ov = overlap(u, v)
        if ov <= OVERLAP_HALF:
            continue
        # each is the other's best partner: no unit of v's pentagrama in u's column overlaps u that much, nor one of u's pentagrama in v's column v
        if any(w["col"] == u["col"] and k[1] == kb[1] and overlap(u, w) > OVERLAP_HALF for k, w in us.items() if w["size"] not in GRACE):
            continue
        if any(w["col"] == v["col"] and k[1] == ka[1] and overlap(v, w) > OVERLAP_HALF for k, w in us.items() if w["size"] not in GRACE):
            continue
        second = bool(second_displaced(u) or second_displaced(v))
        out.append({"rule": "column-other-hand", "line": ka[0], "box": _union(u, v), "second": second,
                    "lines": [ka[0], kb[0]], "overlap": round(ov, 3),
                    "detail": f"line {ka[0]} ({ka[1]}) and line {kb[0]} ({kb[1]}) overlap {ov:.2f} of the narrower head but stand in different columns" + (" (a second)" if second else "")})
    return out


# ------------------------------------------------------------------ 2. on the layout

def second_moves_column(us: dict, lay: dict, ref: dict | None = None) -> list[dict]:
    """A column that holds a head moved across its stem by a second and whose layout x differs by more than ``COLUMN_TOL_PX`` from the x the same
    layout gives with those heads left out (``ref``: ``layout.build`` with ``STEM_X`` on and the other switches as they are). ``ref`` None: the median
    of the stem-side heads (the old form, for callers without a reading)."""
    by_line: dict[int, list] = {}
    for k, u in us.items():
        by_line.setdefault(k[0], []).append((k, u))
    ref_x = {c["line"]: c.get("x") for c in (ref or {}).get("columns", [])}
    out = []
    for c in lay.get("columns", []):
        if c.get("x") is None:
            continue
        mine = [(k, u) for k, u in by_line.get(c["line"], []) if u["size"] not in GRACE]
        if not any(second_displaced(u) for _, u in mine):
            continue
        if ref is not None:
            m = ref_x.get(c["line"])
        else:
            xs = [G.cx(u["boxes"][i]) for _, u in mine for i in _boxed(u) if i not in second_displaced(u)]
            m = statistics.median(xs) if xs else None
        if m is None:
            continue
        if abs(c["x"] - m) > COLUMN_TOL_PX:
            out.append({"rule": "second-moves-column", "line": c["line"], "x": c["x"], "median": round(m, 2),
                        "detail": f"line {c['line']}: the column stands at x={c['x']:.1f}, {abs(c['x'] - m):.1f} px ({abs(c['x'] - m) / SPACE:.2f} staff spaces) from {m:.1f}, its x without the heads that a second moved across the stem"})
    return out


# ------------------------------------------------------------------ 3-5. on the drawing

def alteracion_moves_column(ann, rows: list[dict]) -> list[dict]:
    ok = [r for r in rows if r["drawn"] is not None]
    if not ok:
        return []
    off = statistics.median(r["drawn"] - r["orig"] for r in ok)
    per: dict[int, list] = {}
    line_of: dict[int, int] = {}
    for r in ok:
        if r["grace"]:
            continue
        per.setdefault(r["col"], []).append(r["drawn"] - r["orig"] - off)
        line_of[r["col"]] = r["line"]
    shift = {ci: statistics.median(v) for ci, v in per.items()}
    order = sorted(shift)
    out = []
    for n, ci in enumerate(order):
        if not any(h.sign for us in ann.columns[ci].parts.values() for u in us for h in u.heads):
            continue
        nb = [shift[order[j]] for j in (n - 1, n + 1) if 0 <= j < len(order)]
        if not nb:
            continue
        local = shift[ci] - statistics.fmean(nb)
        if abs(local) > SIGN_SHIFT_SS:
            out.append({"rule": "alteracion-moves-column", "line": line_of[ci], "local": round(local, 3), "shift": round(shift[ci], 3),
                        "detail": f"line {line_of[ci]}: a column with an alteración is drawn {local:+.2f} staff spaces off its neighbours' shift (its own {shift[ci]:+.2f})"})
    return out


def grupo_symmetry(ann, boxes: dict, rows: list[dict]) -> list[dict]:
    return [{"rule": "grupo-symmetry", "line": s["lines"][0], "lines": s["lines"], "grupo": s["grupo"], "part": s["part"], "printed": s["printed"], "drawn": s["drawn"],
             "detail": f"{s['part']} b{s['grupo']} lines {s['lines']}: printed gaps {s['printed']} staff spaces, drawn {s['drawn']}"}
            for s in C.symmetry(ann, boxes, rows) if s["broken"]]


def chord_off_other_hand(us: dict, rows: list[dict]) -> list[dict]:
    drawn = {(r["line"], r["part"], r["unit"], r["head"]): r["drawn"] for r in rows}
    out = []
    for ka, kb in _pairs(us):
        u, v = us[ka], us[kb]
        ov = overlap(u, v)
        if ov <= OVERLAP_HALF:
            continue
        anchors = []
        for k, w in ((ka, u), (kb, v)):
            a, _ = C.unit_anchor(w, [drawn.get((k[0], k[1], k[2], j)) for j in range(len(w["boxes"]))])
            anchors.append(a)
        if None in anchors or abs(anchors[0] - anchors[1]) <= ANCHOR_SS:
            continue
        gap = abs(anchors[0] - anchors[1])
        out.append({"rule": "chord-off-other-hand", "line": ka[0], "lines": [ka[0], kb[0]], "box": _union(u, v), "overlap": round(ov, 3), "gap": round(gap, 3),
                    "detail": f"line {ka[0]} ({ka[1]}) and line {kb[0]} ({kb[1]}) overlap {ov:.2f} in the print but are drawn {gap:.2f} staff spaces apart"})
    return out


def check(scene, reading: str, boxes: dict | None) -> list[dict]:
    """The violations of one reading (see the module doc); no boxes -> []."""
    if not boxes:
        return []
    ann = parse(reading)
    us = C.units_of(ann, boxes)
    out = column_other_hand(us)
    lay = LY.build(reading, boxes)
    keep = LY.STEM_X
    try:
        LY.STEM_X = True
        ref = LY.build(reading, boxes)
    finally:
        LY.STEM_X = keep
    out += second_moves_column(us, lay, ref)
    try:
        rows = M.positions(reading, boxes, LY.build(reading, boxes))
    except Exception:  # noqa: BLE001 - a drawing that fails is no violation here (measure.py counts those)
        return out
    return out + alteracion_moves_column(ann, rows) + grupo_symmetry(ann, boxes, rows) + chord_off_other_hand(us, rows)
