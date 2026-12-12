"""Tests of the bar-line measure of 3B.3.1 (``lab/granular/scene/bars_measure.py``): the truth against itself, planted changes."""
from types import SimpleNamespace

from aitu_ocr.annotation import parse
from lab.granular.scene.bars_measure import SBar, collapse, compare, seg_bars, truth_bars, truth_closes

ANN = """ann 1
ctx U=treble L=bass key=0
U: C4:4 up
bar
U: D4:4 up
bar double
U: E4:4 up
bar final
"""


def _sb(tb):
    return [SBar(b.kind, "x") for b in truth_bars(parse(ANN))][: len(tb)]


def test_truth_bars_and_closing():
    a = parse(ANN)
    assert [(b.kind, b.col) for b in truth_bars(a)] == [("normal", 1), ("double", 2), ("final", 3)]
    assert truth_closes(a)


def test_truth_against_itself_is_zero_errors():
    tb = truth_bars(parse(ANN))
    r = compare(tb, [SBar(b.kind, "x") for b in tb])
    assert r["rows"] == [] and r["right"] == 3


def test_planted_removed_bar_is_one_missing():
    tb = truth_bars(parse(ANN))
    r = compare(tb, [SBar(b.kind, "x") for b in tb][:2] + [])
    assert [x["type"] for x in r["rows"]] == ["missing"] and r["right"] == 2


def test_planted_kind_change_is_one_wrong_kind():
    tb = truth_bars(parse(ANN))
    s = [SBar("normal", "x"), SBar("normal", "x"), SBar("final", "x")]
    r = compare(tb, s)
    assert [(x["type"], x["truth"], x["seg"]) for x in r["rows"]] == [("wrong_kind", "double", "normal")]


def test_extra_bar_and_adjacent_collapse():
    tb = truth_bars(parse(ANN))
    r = compare(tb, [SBar(b.kind, "x") for b in tb] + [SBar("normal", "x")])
    assert [x["type"] for x in r["rows"]] == ["extra"]
    a = parse("ann 1\nctx U=treble L=bass key=0\nU: C4:4 up\nbar repeat-end\nkey 3#\nbar repeat-start\nU: D4:4 up\nbar\n")
    t = truth_bars(a)
    assert [b.adj for b in t] == [False, True, False]
    assert [b.kind for b in collapse(t)] == ["repeat-both", "normal"]


def test_segmenter_side_follows_the_format():
    bar = lambda k: SimpleNamespace(kind=k, x=0.0)
    c = lambda l, r, **kw: SimpleNamespace(left=bar(l), right=bar(r), cont_prev=False, cont_next=False, **kw)
    # left start/normal not written; inner and right written; a right "none" (cont_next) writes nothing
    s, f = seg_bars([c("start", "normal"), c("normal", "none")])
    assert [(b.kind, b.where) for b in s] == [("normal", "inner1")] and f["cont_next"]
    s, _ = seg_bars([c("repeat-start", "final")])
    assert [(b.kind, b.where) for b in s] == [("repeat-start", "left"), ("final", "right")]
