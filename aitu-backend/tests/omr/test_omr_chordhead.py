"""Plan 02, a printed head of a chord that was dropped: one test per rule, named after the page that showed the fault, on small drawn pages (the style of ``test_omr_loop``)."""

import numpy as np

from test_omr_assembly import CLEFS, W, head, staffs
from test_omr_loop import read_symbols_of, system_of

# ------------------------------------------------------------------ a whole head on the tall ink of a stack of heads


def whole_with(other, rows=(120, 162), cols=(292, 308)):
    ps = staffs()
    ps.no_ledgers = np.full((600, W), 255, np.uint8)
    ps.no_ledgers[rows[0]:rows[1], cols[0]:cols[1]] = 0
    return 0 in system_of(CLEFS, [head(300, 0, 4, kind="whole")] + other, ps=ps).head_ids


def test_nocturnes_p80_a_whole_head_under_a_head_of_its_tall_ink_is_a_note():
    assert whole_with([head(300, 0, 2, kind="half")])


def test_preludes_p45_whole_heads_stacked_in_thirds_are_notes():
    assert whole_with([head(300, 0, 2, kind="whole"), head(300, 0, 6, kind="whole")])


def test_p063_tall_ink_with_no_head_on_it_stays_a_sign():
    assert not whole_with([])
    assert not whole_with([head(345, 0, 2, kind="half")])  # a head beside it, not on it


# ------------------------------------------------------------------ a black head under the floor that its stem proves


def stem_page(peaks, blobs, stem_rows=(150, 270), beam=None):
    stem = np.zeros((600, W), bool)
    stem[stem_rows[0]:stem_rows[1], 200:202] = True
    ink = np.zeros((600, W), bool)
    ink[stem_rows[0]:stem_rows[1], 200:202] = True
    for y in blobs:
        ink[int(y) - 9:int(y) + 10, 180:201] = True
    masks = {"stem": stem}
    if beam is not None:
        b = np.zeros((600, W), bool)
        b[beam[0]:beam[1], 180:260] = True
        masks["beam"] = b
        ink |= b
    return read_symbols_of(peaks, ink, **masks)


def at(sym, y):
    return [h for h in sym.heads if h.y == y]


def test_mazurkas_p22_a_weak_head_merged_with_the_head_beside_it_on_its_stem_is_a_note():
    sym = stem_page({"head_black": [(190.0, 170.0, 0.9), (190.0, 152.0, 0.27)]}, [152, 170])
    h = at(sym, 152.0)
    assert len(h) == 1 and h[0].kind == "black" and not h[0].small and h[0].stems == at(sym, 170.0)[0].stems


def test_mazurkas_p22_a_weak_peak_on_white_or_on_a_sure_head_is_no_head():
    assert not at(stem_page({"head_black": [(190.0, 170.0, 0.9), (190.0, 152.0, 0.27)]}, [170]), 152.0)  # no ink of a head
    assert len(stem_page({"head_black": [(190.0, 170.0, 0.9), (190.0, 160.0, 0.27)]}, [160, 170]).heads) == 1  # the same head twice


def test_polonaises_p86_a_weak_head_at_the_free_end_of_a_stem_with_no_head_is_a_note():
    assert at(stem_page({"head_black": [(190.0, 266.0, 0.25)]}, [266]), 266.0)


def test_barcarolle_a_weak_peak_far_from_the_heads_of_its_stem_or_on_a_beam_is_no_head():
    assert not at(stem_page({"head_black": [(190.0, 160.0, 0.9), (190.0, 264.0, 0.27)]}, [160, 264]), 264.0)  # the far end of a stem with a head
    assert not at(stem_page({"head_black": [(190.0, 264.0, 0.27)]}, [264], beam=(256, 272)), 264.0)  # the end of a beam
