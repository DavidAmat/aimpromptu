"""The rule checks of the rendering (3B.4.6): the drawing of a reading with its layout (the original's x) against the original's print.

For ``lab/granular/rules/run.py`` (``check(scene, reading, boxes) -> [violation]``; the reading is the text of the ``.ann``, ``boxes``
its ``boxes.json``; no boxes -> no violation). The drawing is the one of ``aitu_ocr.drawing.draw(ann, layout=...)``.

- ``rendering-order`` (rule 7 of the plan): two adjacent main columns drawn out of the original's x order (``measure.ORDER_TOL``);
- ``rendering-position``: the crop's mean error of the drawn x of the heads against the original's > ``LIMIT_MEAN`` or its max > ``LIMIT_MAX``
  (staff spaces; ``measure.py`` says how the error is taken);
- ``rendering-puntillo-over-head`` (part of rule 4): in the engraving drawn with the layout, an augmentation dot whose box overlaps the box of
  a notehead (``aitu_ocr.drawing.overlaps(eng, more=True)``).
"""

from __future__ import annotations

from aitu_ocr import drawing as D
from aitu_ocr.second_pass import second_pass

from . import layout as LY
from . import measure as M

#: The limits of ``rendering-position``, in staff spaces (the supervisor sets them).
LIMIT_MEAN = 0.5
LIMIT_MAX = 2.0
RULES = {
    "rendering-order": "two adjacent columns drawn out of the original's x order",
    "rendering-position": f"the mean error of the drawn x of the heads > {LIMIT_MEAN} staff space or the max > {LIMIT_MAX}",
    "rendering-puntillo-over-head": "an augmentation dot over the head of another note",
}


def engraving_with_layout(reading: str, layout: dict):
    """The engraving (``frames.draw``) of a reading drawn with its layout, as ``aitu_ocr.drawing.draw(ann, layout=...)`` does."""
    from aitu_backend.sheet.engrave import frames as E

    anns = D.clefs_placed([reading], layout) if D.CLEF_PLACE else [reading]
    res = second_pass(anns)
    places = D.places_of(anns, res.note_of, res.sheet, layout)
    out = D.render(res.sheet, places=places)  # the width and the places of the drawing
    if out.error:
        raise RuntimeError(out.error)
    return E.draw(E.plan(res.sheet, D._options(out.width, out.places)))


def dots_over_heads(eng) -> list[dict]:
    """[{"system", "x", "y"}] for every puntillo whose ink overlaps a notehead (``aitu_ocr.drawing.overlaps(eng, more=True)``, the ``dot-head``
    pairs; the engine draws a puntillo as a circle, an ``e`` prim)."""
    return [{"system": si, "x": x, "y": y} for kind, si, x, y in D.overlaps(eng, more=True) if kind == "dot-head"]


def check(scene, reading: str, boxes: dict | None) -> list[dict]:
    """The violations of one reading (see the module doc); a drawing that fails gives no violation (``measure.py`` counts those)."""
    if not boxes:
        return []
    lay = LY.build(reading, boxes)
    try:
        rows = M.positions(reading, boxes, lay)
    except M.DrawError:
        return []
    out = []
    st = M.crop_stats(rows)
    for p in st["order_pairs"]:
        out.append({"rule": "rendering-order", "detail": f"the column of line {p['b']} is drawn after the one of line {p['a']} but stands {p['back']} staff spaces to its left in the print", "where": {"lines": [p["a"], p["b"]], "back": p["back"]}})
    if st["mean_all"] is not None and (st["mean_all"] > LIMIT_MEAN or st["max_all"] > LIMIT_MAX):
        w = st["worst"][0] if st["worst"] else {}
        out.append({"rule": "rendering-position", "detail": f"mean error {st['mean_all']:.2f}, max {st['max_all']:.2f} staff spaces over {st['heads']} heads (limits {LIMIT_MEAN} / {LIMIT_MAX})", "where": {"mean": st["mean_all"], "max": st["max_all"], "worst": w}})
    try:
        for d in dots_over_heads(engraving_with_layout(reading, lay)):
            out.append({"rule": "rendering-puntillo-over-head", "detail": f"a puntillo at x={d['x']} (system {d['system']}) overlaps a notehead", "where": d})
    except Exception:  # noqa: BLE001 - a drawing that fails is not a violation of this rule
        pass
    return out
