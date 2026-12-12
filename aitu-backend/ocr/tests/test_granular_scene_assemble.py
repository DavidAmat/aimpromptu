"""The head of an alteración in the scene (`lab.granular.scene.assemble.alt_head`): the nearest head to the right, but the head at the sign's own place
when it stands in the same first column (a staggered chord)."""

from lab.granular.scene.assemble import ALT_REACH, ALT_SAME_COL, alt_head

SP = 24.0


def head(i, x, y, place, pent=0):
    return {"id": f"h{i}", "box": [x - 14, y - 11, x + 14, y + 11], "place": place, "pentagrama": pent}


def sign(x, y, place, pent=0):
    return {"box": [x - 8, y - 30, x + 8, y + 30], "place": place, "pentagrama": pent}


def test_nearest_head_when_it_is_at_the_place():
    heads = [head(0, 140, 200, 6), head(1, 200, 188, 7)]
    assert alt_head(sign(100, 200, 6), heads)[1] == "h0"


def test_staggered_chord_takes_the_head_at_the_sign_place():
    # the nearest head (place 9) stands just right of the sign; the head at the sign's place (10) is one head width farther, in the same chord
    heads = [head(0, 130, 214, 9), head(1, 160, 202, 10)]
    assert alt_head(sign(100, 202, 10), heads)[1] == "h1"


def test_a_later_column_at_the_same_place_is_not_taken():
    # the head at the sign's place is a later note, far beyond the first column: keep the nearest
    heads = [head(0, 130, 214, 9), head(1, 130 + ALT_SAME_COL + 30, 202, 10)]
    assert alt_head(sign(100, 202, 10), heads)[1] == "h0"


def test_left_of_the_sign_other_pentagrama_and_too_far_are_never_taken():
    heads = [head(0, 80, 200, 6), head(1, 140, 200, 6, pent=1), head(2, 100 + ALT_REACH + 20, 200, 6)]
    assert alt_head(sign(100, 200, 6), heads) is None
