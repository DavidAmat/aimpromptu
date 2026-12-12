"""3B.4.5: the guard on the checker's place corrections and the rule checks of family E (fix/place/guard.py, rules.py)."""

from lab.granular.fix.place import guard as GD
from lab.granular.fix.place import rules as RU


def _staff(index=0, top=100.0, x0=0, x1=1000):
    return {"index": index, "x0": x0, "x1": x1, "lines": [[x, top, top + 24, top + 48, top + 72, top + 96] for x in range(x0, x1 + 1, 32)]}


def _scene(heads, staffs=None):
    return {"staffs": staffs or [_staff()], "heads": heads, "image": {"id": "nope"}}


IDS = {"h6": {"line": 3, "pentagrama": "L", "unit": 0, "head": 0}}
BOXES = {"heads": [{"line": 3, "part": "L", "unit": 0, "head": 0, "name": "C3", "id": "h52", "box": [0, 0, 1, 1]}]}


def test_sure_inside_head_refused():
    # centre on the space between the 2nd and 3rd lines from the bottom: place 3 exactly
    h = {"id": "h52", "box": [200, 148, 230, 172], "pentagrama": 0, "place": 3}
    kept, refused = GD.guard([{"op": "place", "head": "h6", "to": "E3"}, {"op": "figure", "head": "h6", "to": 8}], IDS, BOXES, _scene([h]))
    assert [c["op"] for c in kept] == ["figure"]
    assert refused and refused[0]["read"] == "C3"


def test_doubtful_inside_head_kept():
    # centre half way between a line and a space (place 3.5): the checker may move it
    h = {"id": "h52", "box": [200, 142, 230, 166], "pentagrama": 0, "place": 3}
    kept, refused = GD.guard([{"op": "place", "head": "h6", "to": "D3"}], IDS, BOXES, _scene([h]))
    assert len(kept) == 1 and not refused


def test_unknown_head_kept():
    kept, refused = GD.guard([{"op": "place", "head": "h99", "to": "D3"}], IDS, BOXES, _scene([]))
    assert len(kept) == 1 and not refused


def test_rule_staff_cut_short():
    # staff 1 ends at x 300; a head at x 600 three spaces above it was put in staff 0 (five spaces below it)
    st0, st1 = _staff(0, 100.0), _staff(1, 412.0, 0, 300)
    h = {"id": "h1", "box": [590, 330, 620, 354], "pentagrama": 0, "place": -12}
    out = RU.check({**_scene([h], [st0, st1]), "_linea": _scene([h], [st0, st1]), "_box": [0, 0, 1000, 1000], "_shift": [0, 0]}, "ann 1\nctx U=treble L=treble key=0\n", None)
    rules = [v["rule"] for v in out]
    assert "place-staff-cut-short" in rules


def test_rule_text_vs_scene():
    h = {"id": "h52", "box": [200, 160, 230, 184], "pentagrama": 1, "place": 3}
    st = [_staff(0, 100.0), _staff(1, 400.0)]
    sc = _scene([h], st)
    text = "ann 1\nctx U=treble L=bass key=0\nL: E3:4\n"
    boxes = {"heads": [{"line": 2, "part": "L", "unit": 0, "head": 0, "name": "C3", "id": "h52", "box": [200, 160, 230, 184], "est": False, "again": False}]}
    out = RU.check({**sc, "_linea": sc, "_box": [0, 0, 1000, 1000], "_shift": [0, 0]}, text, boxes)
    assert [v["rule"] for v in out if v["rule"] == "place-text-vs-scene"] == ["place-text-vs-scene"]
    ok = RU.check({**sc, "_linea": sc, "_box": [0, 0, 1000, 1000], "_shift": [0, 0]}, text.replace("E3", "C3"), boxes)
    assert not [v for v in ok if v["rule"] == "place-text-vs-scene"]
