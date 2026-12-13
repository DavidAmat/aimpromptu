"""The rule checks of alignment (``lab/granular/fix/columns/rules.py``, 3B.4.17) on tiny hand-made readings and boxes (CPU, no real file)."""

import pytest

from aitu_ocr.annotation import parse
from lab.granular.fix.columns import count as C
from lab.granular.fix.columns import rules as R
from lab.granular.fix.spacing import layout as LY
from lab.granular.fix.spacing import measure as M

HEAD = "ann 1\nctx U=treble L=bass key=0\n"  # the columns start on line 2 (0-based)


def head(line, part, unit, h, name, x, w=24.0, y=0.0):
    return {"line": line, "part": part, "unit": unit, "head": h, "name": name, "id": "h", "box": [x - w / 2, y, x + w / 2, y + 24], "est": False}


def run(text, heads):
    return R.check(None, text, {"crop": "t", "heads": heads, "marks": []})


def only(vs, rule):
    return [v for v in vs if v["rule"] == rule]


def test_rules_keys_and_no_boxes():
    assert set(R.RULES) == {"column-other-hand", "second-moves-column", "alteracion-moves-column", "grupo-symmetry", "chord-off-other-hand"}
    assert R.check(None, HEAD + "U: C5:4\n", None) == [] and R.check(None, HEAD + "U: C5:4\n", {}) == []


# ------------------------------------------------------------------ column-other-hand

TWO_COLS = HEAD + "U: C5:4\nL: C3:4\n"


def test_other_hand_overlap_in_two_columns_is_one_violation():
    vs = only(run(TWO_COLS, [head(2, "U", 0, 0, "C5", 60), head(3, "L", 0, 0, "C3", 66)]), "column-other-hand")  # overlap 18/24 = 0.75
    assert len(vs) == 1 and vs[0]["lines"] == [2, 3] and vs[0]["second"] is False and "line 2" in vs[0]["detail"] and "line 3" in vs[0]["detail"]
    assert vs[0]["overlap"] == pytest.approx(0.75)


def test_other_hand_no_violation_when_apart_or_in_one_column():
    assert not only(run(TWO_COLS, [head(2, "U", 0, 0, "C5", 60), head(3, "L", 0, 0, "C3", 96)]), "column-other-hand")  # overlap 0
    assert not only(run(TWO_COLS, [head(2, "U", 0, 0, "C5", 60), head(3, "L", 0, 0, "C3", 80)]), "column-other-hand")  # overlap 4/24
    one = HEAD + "U: C5:4 L: C3:4\n"
    assert not only(run(one, [head(2, "U", 0, 0, "C5", 60), head(2, "L", 0, 0, "C3", 62)]), "column-other-hand")


def test_other_hand_each_the_others_best_partner():
    # line 2: U + L in one column at x=60; line 3: another L overlapping that U: the first L is U's partner, so no violation
    t = HEAD + "U: C5:4 L: C3:4\nL: D3:4\n"
    assert not only(run(t, [head(2, "U", 0, 0, "C5", 60), head(2, "L", 0, 0, "C3", 60), head(3, "L", 0, 0, "D3", 66)]), "column-other-hand")


def test_other_hand_graces_are_left_out():
    t = HEAD + "U: C5:16 up gr\nL: C3:4\n"
    assert not only(run(t, [head(2, "U", 0, 0, "C5", 60), head(3, "L", 0, 0, "C3", 66)]), "column-other-hand")


def test_other_hand_second_flag():
    t = HEAD + "U: E4,F4:4 up\nL: C3:4\n"  # F4 printed across the up stem, on the right of E4
    hs = [head(2, "U", 0, 0, "E4", 60), head(2, "U", 0, 1, "F4", 84), head(3, "L", 0, 0, "C3", 66)]
    vs = only(run(t, hs), "column-other-hand")
    assert len(vs) == 1 and vs[0]["second"] is True
    u = C.units_of(parse(t), {"heads": hs})[(2, "U", 0)]
    assert R.second_displaced(u) == [1]
    far = [head(2, "U", 0, 0, "E4", 60), head(2, "U", 0, 1, "A4", 84), head(3, "L", 0, 0, "C3", 66)]  # not a step: not a second
    assert only(run(HEAD + "U: E4,A4:4 up\nL: C3:4\n", far), "column-other-hand")[0]["second"] is False


# ------------------------------------------------------------------ second-moves-column

SECOND = HEAD + "U: E4,F4:4 up\nU: C5:4\n"
SECOND_BOXES = [head(2, "U", 0, 0, "E4", 60), head(2, "U", 0, 1, "F4", 84), head(3, "U", 0, 0, "C5", 200)]


def test_second_moves_column_when_the_displaced_head_counts(monkeypatch):
    monkeypatch.setattr(LY, "STEM_X", False)
    vs = only(run(SECOND, SECOND_BOXES), "second-moves-column")  # x = median(60, 84) = 72, the stem side is 60
    assert len(vs) == 1 and vs[0]["line"] == 2 and vs[0]["median"] == pytest.approx(60.0) and "12.0 px" in vs[0]["detail"]


def test_second_does_not_move_the_column_with_the_switch(monkeypatch):
    monkeypatch.setattr(LY, "STEM_X", True)
    assert not only(run(SECOND, SECOND_BOXES), "second-moves-column")


def test_second_moves_column_only_for_columns_with_a_second(monkeypatch):
    monkeypatch.setattr(LY, "STEM_X", False)
    t = HEAD + "U: E4,A4:4 up\nU: C5:4\n"  # a gap of a fifth: the head across is not a second
    assert not only(run(t, [head(2, "U", 0, 0, "E4", 60), head(2, "U", 0, 1, "A4", 84), head(3, "U", 0, 0, "C5", 200)]), "second-moves-column")


# ------------------------------------------------------------------ rules on the drawing (rows of measure.positions made by hand)

def row(line, part, unit, h, col, orig, drawn, grace=False):
    return {"line": line, "part": part, "unit": unit, "head": h, "name": "C5", "col": col, "grace": grace, "orig": orig, "drawn": drawn}


SIGNS = HEAD + "U: C5:4\nU: #D5:4\nU: E5:4\nU: F5:4\n"


def sign_rows(second_drawn):
    return [row(2, "U", 0, 0, 0, 2.0, 2.0), row(3, "U", 0, 0, 1, 4.0, second_drawn), row(4, "U", 0, 0, 2, 6.0, 6.0), row(5, "U", 0, 0, 3, 8.0, 8.0)]


def test_alteracion_moves_column():
    ann = parse(SIGNS)
    vs = R.alteracion_moves_column(ann, sign_rows(5.0))  # the column with the sign is drawn 1 staff space to the right of its line
    assert len(vs) == 1 and vs[0]["line"] == 3 and vs[0]["local"] == pytest.approx(1.0)
    assert not R.alteracion_moves_column(ann, sign_rows(4.3))
    plain = parse(HEAD + "U: C5:4\nU: D5:4\nU: E5:4\nU: F5:4\n")
    assert not R.alteracion_moves_column(plain, sign_rows(5.0))  # no sign in the column: not this rule


def test_alteracion_moves_column_graces_are_not_main_columns():
    ann = parse(SIGNS)
    rows = sign_rows(4.0) + [row(3, "U", 1, 0, 1, 3.0, 9.0, grace=True)]
    assert not R.alteracion_moves_column(ann, rows)


GRUPO = HEAD + "U: C5:8 up b1\nU: D5:8 up b1\nU: E5:8 up b1\n"
GRUPO_BOXES = {"heads": [head(2, "U", 0, 0, "C5", 60), head(3, "U", 0, 0, "D5", 120), head(4, "U", 0, 0, "E5", 180)]}


def grupo_rows(d):
    return [row(2 + i, "U", 0, 0, i, (60 + 60 * i) / 24, d[i]) for i in range(3)]


def test_grupo_symmetry_broken_and_kept():
    ann = parse(GRUPO)
    vs = R.grupo_symmetry(ann, GRUPO_BOXES, grupo_rows([2.5, 5.0, 6.5]))  # drawn gaps 2.5 and 1.5 for printed 2.5 and 2.5
    assert len(vs) == 1 and vs[0]["lines"] == [2, 3, 4] and vs[0]["grupo"] == 1 and vs[0]["drawn"] == [2.5, 1.5]
    assert not R.grupo_symmetry(ann, GRUPO_BOXES, grupo_rows([2.5, 5.0, 7.6]))  # 2.5 and 2.6: within SYM_DRAW
    assert len(R.grupo_symmetry(ann, GRUPO_BOXES, grupo_rows([2.5, 5.0, 7.5 + C.SYM_DRAW + 0.05]))) == 1


HANDS = HEAD + "U: C5:4\nL: C3:4\n"
HANDS_UNITS = [head(2, "U", 0, 0, "C5", 60), head(3, "L", 0, 0, "C3", 66)]  # aligned in the print


def test_chord_off_other_hand():
    us = C.units_of(parse(HANDS), {"heads": HANDS_UNITS})
    drawn = lambda a, b: [row(2, "U", 0, 0, 0, 2.5, a), row(3, "L", 0, 0, 1, 2.75, b)]
    vs = R.chord_off_other_hand(us, drawn(2.5, 3.5))
    assert len(vs) == 1 and vs[0]["lines"] == [2, 3] and vs[0]["gap"] == pytest.approx(1.0)
    assert not R.chord_off_other_hand(us, drawn(2.5, 2.9))
    far = C.units_of(parse(HANDS), {"heads": [head(2, "U", 0, 0, "C5", 60), head(3, "L", 0, 0, "C3", 120)]})  # not aligned in the print
    assert not R.chord_off_other_hand(far, drawn(2.5, 5.0))


def test_check_runs_the_drawing_rules_and_a_failed_drawing_gives_none(monkeypatch):
    rows = [row(2, "U", 0, 0, 0, 2.5, 2.5), row(3, "L", 0, 0, 1, 2.75, 4.0)]
    monkeypatch.setattr(M, "positions", lambda *a, **k: rows)
    vs = run(HANDS, HANDS_UNITS)
    assert [v["rule"] for v in vs] == ["column-other-hand", "chord-off-other-hand"]

    def boom(*a, **k):
        raise M.DrawError("no drawing")

    monkeypatch.setattr(M, "positions", boom)
    assert [v["rule"] for v in run(HANDS, HANDS_UNITS)] == ["column-other-hand"]


def test_check_on_a_drawn_reading_has_no_drawing_violation_when_aligned():
    t = HEAD + "U: C5:4 L: C3:4\nU: E5:4\n"
    vs = run(t, [head(2, "U", 0, 0, "C5", 60), head(2, "L", 0, 0, "C3", 60), head(3, "U", 0, 0, "E5", 180)])
    assert vs == []
