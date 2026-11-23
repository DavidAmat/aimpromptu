"""Plan 02, decoration notes invented from ink that is no printed head: the bar of a cut-time sign through the round end of its C (Sonatas p. 23), and a barline the network broke into
pieces, some marked as stem (Mazurkas p. 146). Small drawn pages, in the style of ``test_omr_loop``."""

import numpy as np

from aitu_backend.omr import symbols
from aitu_backend.omr.symbols import Stem
from test_omr_assembly import CLEFS, W, head, staffs
from test_omr_loop import read_symbols_of, system_of


def kept(top=120.0, bottom=180.0, small=True, more=(), **kw):
    """A head at y 140 on a stem down at x 292; ``more`` adds heads. True when the head stays a head."""
    hs = [head(300, 0, 4, small=small), *more]
    hs[0].stems.append(0)
    st = Stem(292.0, top, bottom, [0], up=False, small=small, **kw)
    return 0 in system_of(CLEFS, hs, [st]).head_ids


def test_sonatas_p23_a_bare_stroke_through_a_small_head_is_the_bar_of_a_cut_time_sign():
    assert not kept()


def test_sonatas_p23_a_head_at_the_end_of_its_stem_stays():
    assert kept(top=137.0)


def test_sonatas_p23_a_stroke_with_a_flag_or_a_beam_is_a_stem():
    assert kept(flags=1)
    assert kept(levels=(0, 1))


def test_piano_concerto_1_p3_a_stem_through_a_small_head_to_another_head_is_a_chord():
    assert kept(top=100.0, more=[head(300, 0, 0)])
    assert not kept(top=100.0)


def test_sonatas_p23_a_big_head_is_left_to_the_other_rules():
    assert kept(small=False)


def broken_barline(top=100, bottom=380):
    bars, stems = np.zeros((600, W), bool), np.zeros((600, W), bool)
    bars[200:280, 500:503] = True  # the piece the network calls barline crosses no pentagrama
    stems[top:205, 500:503] = True  # and it calls stem the rest, at both lines
    stems[275:bottom, 500:503] = True
    return bars, stems


def test_mazurkas_p146_a_barline_in_pieces_from_the_top_line_to_the_bottom_line_is_no_stem():
    bars, stems = broken_barline()
    got = symbols.stems_in_bars(stems, bars, staffs(), 20.0)
    assert not got[150, 501] and not got[240, 501] and not got[350, 501]


def test_mazurkas_p146_a_long_stem_that_ends_at_a_head_stays_a_stem():
    bars, stems = broken_barline(top=125)
    got = symbols.stems_in_bars(stems, bars, staffs(), 20.0)
    assert got[150, 501] and got[240, 501] and got[350, 501]


def test_mazurkas_p146_a_decoration_note_beside_a_broken_barline_takes_no_stem_from_it():
    bars, stems = broken_barline()
    sym = read_symbols_of({"head_black_small": [(509.0, 110.0, 0.9)]}, barline=bars, stem=stems)
    assert not sym.heads[0].stems
