"""Tests of lab/granular/alteraciones.py: the verdict on an answer, what is asked of the network, the rejected signs. No weights needed.

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m pytest ocr/tests/test_granular_alteraciones.py -q
"""

import json

import numpy as np
import pytest

from lab.granular import alteraciones as A


def row(**kw):
    return dict({"kind": "n", "box": [100, 60, 118, 130], "hy": 95.0, "peak": 0.99, "spread": 0.0, "apart": 0.0, "mask": 1.0}, **kw)


def test_a_sure_answer_is_taken():
    assert A.verdict(row()) is None


@pytest.mark.parametrize("change,why", [
    ({"box": [100, 60, 150, 130]}, "size"),  # as wide as two spaces: a neighbour inside
    ({"box": [100, 60, 118, 80]}, "size"),  # half a becuadro
    ({"hy": 115.0}, "not-at-its-head"),
    ({"peak": 0.4}, "unsure"),
    ({"spread": 9.0}, "unsure"),
    ({"apart": 5.0}, "networks-disagree"),
    ({"mask": 12.0}, "ink-disagrees"),
])
def test_an_answer_that_is_not_sure_is_rejected(change, why):
    assert A.verdict(row(**change)) == why


def test_a_flat_stands_on_its_bowl():
    assert A.verdict(row(kind="b", box=[100, 60, 122, 122], hy=104.0)) is None
    assert A.verdict(row(kind="b", box=[100, 60, 122, 122], hy=85.0)) == "not-at-its-head"


def test_a_sign_with_no_head_in_the_record_is_not_judged_by_it():
    assert A.verdict(row(hy=None)) is None


def test_box_reads_the_kept_answers(tmp_path, monkeypatch):
    monkeypatch.setattr(A, "OUT", tmp_path)
    A.load.cache_clear()
    (tmp_path / "c1.json").write_text(json.dumps({"n:3": row(), "n:4": row(peak=0.1)}))
    assert A.box("c1", A.key_of("n", 3)) == ([100, 60, 118, 130], None)
    assert A.box("c1", "n:4") == (None, "unsure")
    assert A.box("c1", "n:5") == (None, "not-measured")
    A.load.cache_clear()


def test_two_signs_of_an_armadura_are_not_the_same_ink():
    rows = {"armadura:U:ctx:1": {"box": [100, 10, 120, 70]}, "armadura:U:ctx:2": {"box": [102, 10, 122, 70]}, "armadura:U:ctx:3": {"box": [126, 30, 146, 90]}}
    assert A.same_sign_twice(rows, "armadura:U:ctx:1") == "same-sign-twice" and A.same_sign_twice(rows, "armadura:U:ctx:2") == "same-sign-twice"
    assert A.same_sign_twice(rows, "armadura:U:ctx:3") is None


def test_an_armadura_sign_is_looked_for_where_the_matcher_saw_it_when_the_key_is_wrong():
    img = np.full((300, 400), 255, np.uint8)
    img[110:180, 200:219] = 0
    r = A.answer([Net()], img, {"kind": "n", "cx": 209, "cy": 145, "hy": 230, "armadura": True, "also": [(145, 145)]})
    assert r["box"] == [200, 110, 219, 180] and r["hy"] is None


def test_the_tile_grows_to_hold_a_sign_at_its_border_whole():
    from types import SimpleNamespace

    from lab.granular import tiles as T

    cr = SimpleNamespace(W=500, H=300)
    assert T.with_whole_signs(cr, [100, 50, 200, 150], [[190, 60, 212, 130], [300, 60, 320, 130]]) == [100, 50, 218, 150]
    assert T.with_whole_signs(cr, [100, 50, 200, 150], [[197, 60, 220, 130]]) == [100, 50, 200, 150]  # hardly in: left out


def test_the_head_of_a_sign_is_the_one_of_its_name_at_its_right():
    heads = [{"name": "C5", "staff": "U", "x": x, "y": 100.0 + i} for i, x in enumerate((40, 130, 200))] + [{"name": "D5", "staff": "U", "x": 110, "y": 88.0}]
    assert A.head_y({"name": "C5", "staff": "U"}, {"x": 90, "y": 100}, heads) == 101.0
    assert A.head_y({"name": "C5"}, {"x": 190, "y": 100}, heads) == 102.0
    assert A.head_y({"name": "G4"}, {"x": 90, "y": 100}, heads) is None


def test_the_window_is_white_outside_the_crop():
    w = A.window(np.zeros((50, 50), np.uint8), -10, -20)
    assert w.shape == (A.H, A.W) and w[0, 0] == 255 and w[25, 15] == 0
    x = A.planes(w, "b", 30)
    assert x.shape == (7, A.H, A.W) and x[1, 30, 0] == 1 and x[3].all() and not x[2].any()


def lines(top=100.0):
    return [[0, top + 24 * k, 900, top + 24 * k] for k in range(5)]


def record(places, key, old="0", nat=0):
    """An armadura whose strokes stand where the places say (treble: 0 = bottom line)."""
    parts = [{"label": "armadura", "box": [0, 0, 1, 1]}]
    for i, pl in enumerate(places):
        y = 196 - pl * 12
        parts.append({"label": "signo-armadura", "box": [50 + 22 * i, y - 30, 70 + 22 * i, y + 30], "n": i + 1})
    return {"parts": parts, "fields": {"key": key, "old_key": old, "n_naturals": nat}}


def test_the_signs_of_an_armadura_stand_at_the_places_of_the_key():
    g = A.armadura_signs(record((8, 5, 9), "3#"), lines())
    assert [x["kind"] for x in g] == ["#"] * 3 and [x["hy"] for x in g] == [100, 136, 88]


def test_the_bass_armadura_is_two_places_lower():
    g = A.armadura_signs(record((6, 3), "2#"), lines())
    assert [x["hy"] for x in g] == [124, 160]


def test_the_becuadros_of_a_change_come_first():
    g = A.armadura_signs(record((4, 7, 8), "1#", "2b", 2), lines())
    assert [x["kind"] for x in g] == ["n", "n", "#"] and g[0]["hy"] == 148


class Net:
    """Says where the ink of the window begins and ends."""

    def __call__(self, x):
        import torch

        ink = x[:, 0] > 0.5
        ex, ey = torch.full((len(x), 2, A.W), -20.0), torch.full((len(x), 2, A.H), -20.0)
        for k in range(len(x)):
            xs, ys = torch.nonzero(ink[k].any(0))[:, 0], torch.nonzero(ink[k].any(1))[:, 0]
            ex[k, 0, xs.min()], ex[k, 1, xs.max()], ey[k, 0, ys.min()], ey[k, 1, ys.max()] = 20, 20, 20, 20
        return ink.float() * 20 - 10, ex, ey


def test_the_answer_comes_back_in_crop_pixels():
    img = np.full((300, 400), 255, np.uint8)
    img[110:171, 200:219] = 0
    r = A.ask(Net(), img, "n", 214, 136, 140)
    assert r["box"] == [200, 110, 219, 171] and r["spread"] == 0 and r["mask"] == 0 and r["peak"] > 0.99
