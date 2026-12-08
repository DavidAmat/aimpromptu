"""Tests of the geometry text (no network, no model call; needs the D2 detections of the 20 trial crops and the e00c reading, both on disk)."""

import re

import pytest

from lab.llm import geom as G
from lab.llm import trials as T

CID = "chopin__archive__rondeaus__p0038__l4__c1"


@pytest.fixture(scope="module")
def g():
    return G.build(T.crop_row(CID))


def test_text_has_the_sections_and_the_hint_ids(g):
    t = G.render(g)
    for head in ("STAVES", "BARS", "HEADS", "LEDGERS", "STEMS", "BEAMS", "SIGNS"):
        assert head in t
    assert re.search(r"^h15 U \d+,\d+ s8 E4", t, re.M) and "Staff space 24 px" in t
    assert len(t) < 4000 and "score" not in t.lower()


def test_head_steps_ledgers_and_beam_slopes(g):
    by = {h.k: h for h in g.heads}
    assert by[15].step == 8 and by[5].step == -4 and by[4].step == -2  # place 0 = bottom line = step 8
    assert [l["step"] for l in g.ledgers if l["staff"] == "L"].count(-4) == 3
    b1 = next(b for b in g.beams if b["name"] == "b1")
    assert b1["slope"] > 0 and b1["x2"] > b1["x1"] and b1["counts"] == [1, 2]  # a beam falling to the right, one beam at the first stem, two at the last


def test_staff_lines_follow_the_slant(g):
    u = next(s for s in g.staves if s.name == "U")
    assert u.yl[0] > u.yr[0] and u.line_y(0, g.W / 2) == pytest.approx((u.yl[0] + u.yr[0]) / 2)
    assert u.step_y(8, 0) == pytest.approx(u.yl[4])


def test_pitch_test_truth_parse_and_classify():
    from lab.llm import pitch_test as P

    tr = P.truth(CID)
    assert tr["U"][0] == ["A4"] and tr["L"][0] == ["E3", "C4", "E4"] and all(len(c) <= 3 for c in tr.values())
    an = P.parse_answer("U1: A4\nU2: E5\nL1: E3, C4\n**L2**: nonsense\n", ["U", "L"])
    assert an["U"][:2] == [["A4"], ["E5"]] and an["L"][0] == ["E3", "C4"] and an["U"][2] == []
    assert P.classify(["C4"], ["C4"], "treble") == [] and P.classify(["C4"], ["D4"], "treble") == ["one step off"]
    assert P.classify(["C4", "E4"], ["E4"], "treble")[0] == "missing chord head" and P.classify(["C4"], ["C5"], "treble") == ["octave"]
    assert "ledger" in P.classify(["C4", "E4"], ["E4", "E4"], "treble")[0]  # C4 is on a ledger line below a treble staff
