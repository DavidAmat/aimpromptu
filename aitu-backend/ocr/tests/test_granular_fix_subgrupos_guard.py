"""3B.4.8: the guard on the checker's figure corrections of a grupo member (fix/subgrupos/guard.py), on a small synthetic scene and image."""

import numpy as np

from lab.granular.fix.subgrupos import guard as GD

IDS = {"h1": {"line": 3, "pentagrama": "U", "unit": 0, "head": 0}, "h2": {"line": 3, "pentagrama": "U", "unit": 1, "head": 0}, "h3": {"line": 3, "pentagrama": "U", "unit": 2, "head": 0},
       "h9": {"line": 3, "pentagrama": "U", "unit": 3, "head": 0}}


def _box(x):
    return [x - 15, 195, x + 15, 220]


BOXES = {"heads": [{"line": 3, "part": "U", "unit": i, "head": 0, "name": "C5", "id": f"s{i}", "box": _box(100 + 100 * i)} for i in range(3)]}
PALO_X = (100, 200, 300)


def _poly(level, x0, x1, y0, y1):
    return {"level": level, "stub": False, "points": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]}


def _scene(left_right=((0, 2), (2, 1), (1, 0)), stub=False):
    """a grupo of three members, palos up: two beams between the first two palos, one between the last two"""
    ms = [{"palo": [x - 1, 100, x + 1, 200], "up": True, "tip": [x, 100], "heads": [f"s{i}"], "left": lr[0], "right": lr[1], "figure": f}
          for i, (x, lr, f) in enumerate(zip(PALO_X, left_right, (16, 16, 8)))]
    polys = [_poly(0, 100, 300, 100, 112), _poly(1, 100, 200, 120, 132)]
    if stub:  # a second level the net drew as a stub beside the last palo (ink.py counts only runs within the polys' pack, stubs included)
        polys.append({**_poly(1, 260, 300, 120, 132), "stub": True})
    heads = [{"id": f"s{i}", "box": _box(x)} for i, x in enumerate(PALO_X)]
    return {"heads": heads, "grupos": [{"id": "g0", "members": ms, "polys": polys}]}


def _img(second_level_everywhere=False):
    im = np.full((300, 420), 255, np.uint8)
    for x in PALO_X:
        im[100:200, x - 1:x + 2] = 0
    im[100:112, 100:301] = 0  # the first beam
    im[120:132, 100:201 if not second_level_everywhere else 301] = 0  # the second one
    return im


def test_member_whose_ink_backs_the_scene_is_refused():
    # the middle member: ink left 2, right 1; scene 2 / 1 = a 16th. The checker's "32" comes from the rest of the grupo
    c = {"op": "figure", "head": "h2", "to": "32", "why": "same group as ..."}
    kept, refused = GD.guard([c], IDS, BOXES, _scene(), _img())
    assert not kept and len(refused) == 1
    assert "backs the scene" in refused[0]["why_refused"] and refused[0]["scene_head"] == "s1"


def test_member_whose_ink_disagrees_is_kept():
    # the last member: the scene says one beam on its left (an 8th), the ink shows two there: the checker's 16 may be right
    c = {"op": "figure", "head": "h3", "to": "16"}
    kept, refused = GD.guard([c], IDS, BOXES, _scene(stub=True), _img(second_level_everywhere=True))
    assert kept == [c] and not refused
    # the same correction on the scene's ink (one beam): refused
    kept, refused = GD.guard([c], IDS, BOXES, _scene(), _img())
    assert not kept and len(refused) == 1


def test_the_scene_figure_and_a_headless_image_keep():
    c = {"op": "figure", "head": "h2", "to": "16"}  # the scene's own figure
    assert GD.guard([c], IDS, BOXES, _scene(), _img())[0] == [c]
    c = {"op": "figure", "head": "h2", "to": "32"}  # no image: no ink to judge by
    assert GD.guard([c], IDS, BOXES, _scene(), None)[0] == [c]


def test_other_ops_and_heads_out_of_a_grupo_are_always_kept():
    cs = [{"op": "place", "head": "h2", "to": "D5"}, {"op": "sign", "head": "h2", "to": "#"}, {"op": "remove", "head": "h2"},
          {"op": "add", "beside": "h2", "where": "chord", "note": "E5"}, {"op": "figure", "head": "h9", "to": "8"}, {"op": "figure", "head": "h77", "to": "8"}]
    kept, refused = GD.guard(cs, IDS, BOXES, _scene(), _img())
    assert kept == cs and not refused


def test_shared_head_given_the_other_stems_figure_is_refused():
    # one head, two palos (a 16th up in one grupo, an 8th down in another): the checker gives the first stem the figure of the second
    sc = _scene()
    up = {"palo": [99, 100, 101, 200], "up": True, "tip": [100, 100], "heads": ["s0"], "left": 0, "right": 2, "figure": 16}
    dn = {"palo": [99, 200, 101, 300], "up": False, "tip": [100, 300], "heads": ["s0"], "left": 0, "right": 1, "figure": 8}
    sc["grupos"] = [{"id": "g1", "members": [up], "polys": []}, {"id": "g2", "members": [dn], "polys": []}]
    c = {"op": "figure", "head": "h1", "to": "8"}
    kept, refused = GD.guard([c], IDS, BOXES, sc, None)
    assert not kept and "shared head" in refused[0]["why_refused"]
    kept, refused = GD.guard([{"op": "figure", "head": "h1", "to": "32"}], IDS, BOXES, sc, None)
    assert len(kept) == 1  # a figure of neither stem, no ink: nothing to judge by


def test_shared_head_stem_from_the_text():
    text = "ann 1\nctx U=treble L=bass key=0\nU: C5:16 up b1 =C5:8 dn b2\nU: D5:16 up b1\n"
    ids = {"h1": {"column": 0, "pentagrama": "U", "unit": 0, "head": 0, "line": 3}}
    boxes = {"heads": [{"line": 3, "part": "U", "unit": 0, "head": 0, "name": "C5", "id": "s0", "box": _box(100)}]}
    sc = _scene()
    up = {"palo": [99, 100, 101, 200], "up": True, "tip": [100, 100], "heads": ["s0"], "left": 0, "right": 2, "figure": 16}
    dn = {"palo": [99, 200, 101, 300], "up": False, "tip": [100, 300], "heads": ["s0"], "left": 0, "right": 1, "figure": 8}
    sc["grupos"] = [{"id": "g1", "members": [up], "polys": []}, {"id": "g2", "members": [dn], "polys": []}]
    assert GD._stem_of(text, ids, "h1") == "up"
    kept, refused = GD.guard([{"op": "figure", "head": "h1", "to": "8"}], ids, boxes, sc, None, text)
    assert not kept and "other stem" in refused[0]["why_refused"]
