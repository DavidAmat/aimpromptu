"""The count of a pair of palos raised by the ink (``predict.find_raised``): the net's count one low on one side of a pair where the ink shows one more bar.

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m pytest ocr/tests/test_granular_det_grupos_raise.py -q
"""

from lab.granular import grupos as G
from lab.granular.det.grupos import predict as P

from test_granular_grupos import Page


def _page(levels=3, xs=(60, 160, 260)):
    """palos up to three bars drawn over the whole width (levels bars 19 px apart, the first at the tips); -> (image, members with the counts of the truth)"""
    p = Page(w=420, h=420)
    for k in range(levels):
        p.bar(xs[0], 300 + 19 * k, xs[-1] + 4, 300 + 19 * k)
    ms = [p.note(xs[0], 380, 300, 0, levels), p.note(xs[1], 380, 300, levels, levels), p.note(xs[2], 380, 300, levels, 0)]
    return p.img, ms


def _with(ms, i, left=None, right=None):
    m = ms[i]
    out = list(ms)
    out[i] = G.Member(m.box, m.up, m.y_edge, m.left if left is None else left, m.right if right is None else right)
    return out


def test_the_truth_is_accepted_as_it_is():
    img, ms = _page()
    r, got, raised = P.find_raised(G, G.image(img), ms)
    assert r.ok and raised == [] and [(m.left, m.right) for m in got] == [(0, 3), (3, 3), (3, 0)]


def test_a_count_one_low_next_to_the_right_one_is_raised():
    img, ms = _page()
    ink = {}
    r, got, raised = P.find_raised(G, G.image(img), _with(ms, 0, right=2), ink)  # the first palo counted 0/2, the second says 3/3
    assert r.ok, r.reason
    assert raised == [(0, "right")] and [(m.left, m.right) for m in got] == [(0, 3), (3, 3), (3, 0)]
    assert ink == {(0, "right"): 3, (1, "left"): 3}
    r, got, raised = P.find_raised(G, G.image(img), _with(ms, 2, left=2))  # the same at the end of the grupo
    assert r.ok and raised == [(2, "left")] and (got[2].left, got[2].right) == (3, 0)


def test_the_refusal_says_where_the_ink_has_more():
    img, ms = _page()
    r = G.find_grupo(G.image(img), _with(ms, 0, right=2))
    assert not r.ok and r.more == (0, 3, 2)
    assert G.find_grupo(G.image(img), ms).more is None


def test_both_sides_low_are_not_believed_against_the_ink():
    img, ms = _page()
    low = [G.Member(m.box, m.up, m.y_edge, min(m.left, 2), min(m.right, 2)) for m in ms]  # 0/2 2/2 2/0 on three bars
    r, got, raised = P.find_raised(G, G.image(img), low)
    assert not r.ok and raised == [] and [(m.left, m.right) for m in got] == [(0, 2), (2, 2), (2, 0)]


def test_more_than_four_bars_are_never_counted():
    img, ms = _page(levels=3)
    P_MAX = P.MAX_LEVEL
    try:
        P.MAX_LEVEL = 2
        r, got, raised = P.find_raised(G, G.image(img), _with(ms, 0, right=2))
        assert not r.ok and raised == []
    finally:
        P.MAX_LEVEL = P_MAX


def test_the_ink_evidence_stays_when_nothing_is_accepted():
    # a refused grupo (a palo broken by the print) keeps the count the ink gave at the pair it could read
    img, ms = _page()
    img = img.copy()
    img[360:372, 258:268] = 255  # the third palo broken
    ink = {}
    r, got, raised = P.find_raised(G, G.image(img), _with(ms, 0, right=2), ink)
    assert not r.ok
    assert ink.get((0, "right")) == 3 and ink.get((1, "left")) == 3
