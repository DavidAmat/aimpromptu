"""final5/stages.py on hand-made annotations: the stale test, the policy kinds, the two guards and the switch, the same-head fix last (nothing here reads the data of /mnt/ssd2)."""

import json

from aitu_ocr.annotation import parse
from lab.granular.checker import inputs as inp
from lab.granular.final5 import stages as S

TRUTH = "ann 1\nctx U=treble L=bass key=0\nU: C4:4 L: C3:4\nU: E4:4\nbar\n"
WRONG = "ann 1\nctx U=treble L=bass key=0\nU: C4:4 L: C3:4\nU: D4:4\nbar\n"  # D4 for E4
TWICE = "ann 1\nctx U=treble L=bass key=0\nU: C4,C4:4 L: C3:4\nU: E4:4\nbar\n"  # a head written twice: same-head


def _boxes(*ids):
    return {"heads": [{"line": 2, "part": "U", "unit": i, "head": 0, "id": f"h{i}", "name": "C4", "box": [0, 0, 1, 1], "est": False} for i in ids], "marks": []}


def _stored(text, answer):
    _, ids = inp.listing(parse(text))
    return {"proposed": text, "ids": ids, "boxes": _boxes(0, 1), "answer": {"answer": {"corrections": answer}} if answer is not None else None}, ids


def _head(ids, column, staff="U"):
    return next(k for k, v in ids.items() if v["column"] == column and v["pentagrama"] == staff)


def test_stale_reason():
    st, _ = _stored(WRONG, [])
    assert S.stale_reason(WRONG, _boxes(0, 1), st) is None
    assert S.stale_reason(TRUTH, _boxes(0, 1), st) == "text"  # the reading changed
    assert S.stale_reason(WRONG, _boxes(0, 2), st) == "boxes"  # same text, other head ids
    assert S.stale_reason(WRONG, _boxes(0, 1), None) == "no inputs"
    assert S.head_signature(_boxes(3))[0] == [2, "U", 3, 0, "h3"]


def test_crop_texts(monkeypatch):
    monkeypatch.setattr(S, "place_guard", lambda cs, ids, boxes, scene, img: (list(cs), []))
    monkeypatch.setattr(S, "sub_guard", lambda cs, ids, boxes, scene, img, text=None: (list(cs), []))
    _, ids = inp.listing(parse(WRONG))
    st, _ = _stored(WRONG, [{"op": "place", "head": _head(ids, 1), "to": "E4"}, {"op": "sign", "head": _head(ids, 1), "to": "#"}])
    t = S.crop_texts(WRONG, _boxes(0, 1), st, {}, None)
    assert t["stale"] is None and t["checker"] == TRUTH and t["final-on"] == TRUTH and t["nochecker"] == WRONG  # the sign correction is not a kept kind
    assert t["plan"]["kept_ops"] == [0] and t["plan"]["place_refused"] == []
    # a stale crop: no checker, only the same-head fix
    t = S.crop_texts(TWICE, _boxes(0, 1), st, {}, None)
    assert t["stale"] == "text" and t["checker"] == TWICE and t["final-on"] == TRUTH and t["plan"] is None
    # no answer: not stale, nothing applied
    st2, _ = _stored(WRONG, None)
    t = S.crop_texts(WRONG, _boxes(0, 1), st2, {}, None)
    assert t["stale"] is None and t["no_answer"] and t["final-on"] == WRONG


def test_guards_and_switch(monkeypatch):
    _, ids = inp.listing(parse(WRONG))
    place = {"op": "place", "head": _head(ids, 1), "to": "E4"}
    fig = {"op": "figure", "head": _head(ids, 0), "to": "8"}
    st, _ = _stored(WRONG, [place, fig])
    monkeypatch.setattr(S, "place_guard", lambda cs, ids_, boxes, scene, img: ([], list(cs)) if cs[0]["op"] == "place" else (list(cs), []))  # refuses the place correction
    monkeypatch.setattr(S, "sub_guard", lambda cs, ids_, boxes, scene, img, text=None: ([c for c in cs if c["op"] != "figure"], [{**c, "why_refused": "x"} for c in cs if c["op"] == "figure"]))
    on = S.crop_texts(WRONG, _boxes(0, 1), st, {}, None, subgrupos=True)
    off = S.crop_texts(WRONG, _boxes(0, 1), st, {}, None, subgrupos=False)
    assert on["plan"]["place_refused"] == [0] and on["plan"]["sub_refused"] == [1]
    assert on["checker+subgrupos"] == WRONG and "C4:8" in on["checker"]  # the figure correction is kept without the subgrupos guard
    assert off["plan"]["sub_refused"] == [] and off["checker+subgrupos"] == off["checker"]
    assert "C4:8" in on["final-off"] and "C4:8" not in on["final-on"]
