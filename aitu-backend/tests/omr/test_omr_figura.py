"""Plan 02, the nine fixes of the tab "Figura": one test per rule, named after the page that showed the fault, on small drawn pages (the style of ``test_omr_loop``)."""

from collections import Counter
from fractions import Fraction as F

import numpy as np
import pytest

from aitu_backend.sheet.sheet.data import Sheet
from aitu_backend.omr import app, assembly, rhythm, symbols
from aitu_backend.omr.assembly import Chord, Rest
from aitu_backend.omr.reading import Reading
from aitu_backend.omr.symbols import Head, Mark, PageSymbols, Stem
from test_omr_assembly import CLEFS, SP, W, head, names, page, sign, staffs
from test_omr_loop import beam, ledger_page, maps_of, number, prepared, read_stems, system_of
from test_omr_tied import note


def frames_of(*notes, **kw):
    return app.to_frames(Reading(sheet=Sheet(notes=list(notes)).sort()), **kw)


def one(fs, step, octave=5):
    return next(n for n in fs.notes if n.step == step and n.octave == octave)


# ------------------------------------------------------------------ hollow heads


def blanca_beside_a_beam():
    return note(0, "C", fig=2), note(0, "E", beam=1), note(F(1, 2), "F", beam=1)


def blanca_inside_a_beam():
    return note(0, "C", fig=16, beam=1), note(F(1, 4), "D", fig=2, beam=1), note(F(1, 2), "E", fig=16, beam=1), note(F(3, 4), "F", fig=8, beam=1)


def test_mazurkas_p23_a_blanca_beside_a_beam_note_stays_a_blanca():
    fs, info = frames_of(*blanca_beside_a_beam())
    assert one(fs, "C").figure == 2 and one(fs, "E").figure == 8
    assert info["problems"] == []


def test_mazurkas_p23_a_blanca_alone_in_its_column_gives_its_stem_the_figure_of_the_group():
    fs, info = frames_of(*blanca_inside_a_beam())
    d = one(fs, "D")
    assert d.figure == 2 and d.beam is not None and d.beam == one(fs, "C").beam
    assert app.stem_figures(fs.notes) == {(1, d.frame): 16}  # what most black heads of the group have
    assert info["problems"] == []


def test_mazurkas_p23_the_black_heads_of_a_stem_give_its_figure_before_the_group():
    fs, _ = frames_of(note(0, "C", fig=2, beam=1), note(0, "E", beam=1), note(F(1, 2), "F", fig=16, beam=1), note(F(3, 4), "G", fig=16, beam=1))
    c = one(fs, "C")
    assert app.stem_figures(fs.notes) == {(1, c.frame): 8}


def test_mazurkas_p23_a_unison_of_a_blanca_and_a_beam_note_stays_hollow():
    notes = note(0, "C", fig=2), note(0, "C", beam=1), note(F(1, 2), "F", beam=1)
    fs, _ = frames_of(*notes)
    c = one(fs, "C")
    assert c.figure == 2 and c.beam == one(fs, "F").beam
    assert one(frames_of(*notes, voices=False)[0], "C").figure == 8


def test_with_no_voices_a_blanca_takes_the_figure_and_the_beam_of_its_column():
    fs, info = frames_of(*blanca_beside_a_beam(), voices=False)
    assert one(fs, "C").figure == 8 and one(fs, "C").beam == one(fs, "E").beam is not None
    assert info["two_figures"] == 1 and info["problems"] == []


# ------------------------------------------------------------------ two voices


def two_beams():
    """A corchea line and a semicorchea line of one hand, together on the first column."""
    return ([note(0, "G", beam=1), note(F(1, 2), "A", beam=1)]
            + [note(F(k, 4), s, 4, 16, beam=2) for k, s in enumerate("CDEF")])


def test_etudes_p73_two_beamed_voices_in_a_column_keep_figure_and_beam():
    fs, info = frames_of(*two_beams())
    g, c = one(fs, "G"), one(fs, "C", 4)
    assert g.frame == c.frame and (g.figure, c.figure) == (8, 16)
    assert g.beam is not None and c.beam is not None and g.beam != c.beam
    assert info["problems"] == []


def test_etudes_p73_a_beam_runs_over_the_column_of_the_other_voice():
    fs, _ = frames_of(*two_beams())
    assert one(fs, "G").beam == one(fs, "A").beam is not None
    assert len({one(fs, s, 4).beam for s in "CDEF"}) == 1


def test_etudes_p73_a_head_on_two_beams_stays_on_the_larger_group():
    shared = note(0, "C", beam=1), note(0, "C", fig=16, beam=2)
    rest = note(F(1, 2), "D", beam=1), note(F(1, 4), "E", fig=16, beam=2), note(F(1, 2), "F", fig=16, beam=2)
    fs, _ = frames_of(*shared, *rest)
    assert one(fs, "C").beam == one(fs, "E").beam == one(fs, "F").beam is not None


def test_with_no_voices_a_column_is_one_chord_with_one_figure_and_one_beam():
    fs, info = frames_of(*two_beams(), voices=False)
    g, c = one(fs, "G"), one(fs, "C", 4)
    assert g.figure == c.figure and g.beam == c.beam
    assert info["two_figures"] == 2


# ------------------------------------------------------------------ a hollow voice and the drawing together


# ------------------------------------------------------------------ a digit beside a stem


def digit_beside(x, levels):
    """Two corcheas under one beam; the second stem stands at 260. A digit read as a tuplet number at ``x``."""
    mask = np.zeros((600, W), bool)
    beam(mask, 200, 262, 52)
    heads = [head(190, 0, 6), head(250, 0, 6)]
    marks = CLEFS + [Mark("tuplet_number", float(x), 75.0, 0.9, 0)]
    return [n.figure for n in read_stems(heads, [(200, 50, heads[0].y, [0], True, (0, 1)), (260, 50, heads[1].y, [1], True, levels)], marks, mask)]


def test_etudes_p73_a_digit_left_of_the_stem_lets_the_short_beam_on_its_right_count():
    assert digit_beside(245, (1, 2)) == [8, 16]


def test_etudes_p73_a_digit_right_of_the_stem_lets_the_short_beam_on_its_left_count():
    assert digit_beside(275, (2, 1)) == [8, 16]


def test_etudes_p73_the_ink_on_the_side_of_the_digit_is_the_digit():
    assert digit_beside(245, (2, 1)) == [8, 8]
    assert digit_beside(275, (1, 2)) == [8, 8]


# ------------------------------------------------------------------ heads with no stem


def timed(x, figure=4, hand=1, beam_id=None):
    return Chord([0], hand, float(x), 0, True, figure=figure, beam=beam_id)


def negras_of(*xs):
    return [timed(x) for x in xs]


def no_stem(x, hand=1):
    return Chord([0], hand, float(x))


def solved(chords, length, numbers=(), edges=(), rests=()):
    return rhythm.solve(list(chords), list(rests), [head(0, 0, 0)], list(numbers), SP, F(length), list(edges), 1300.0, fixed=True)


def test_etudes_p56_a_line_whole_without_the_head_leaves_it_out_and_it_stands_at_the_middle():
    line = [timed(100), timed(200), timed(300)]
    free = no_stem(150)
    s = solved(line + [free], 3)
    assert [c.time for c in line] == [0, 1, 2]
    assert free.time == F(1, 2)
    assert s.checks["head with no stem left out of its line"] == 1


def test_mazurkas_p146_two_heads_in_one_gap_share_it():
    free = [no_stem(130), no_stem(160)]
    solved([timed(100), timed(200), timed(300)] + free, 3)
    assert [c.time for c in free] == [F(1, 3), F(2, 3)]


def test_mazurkas_p146_a_head_after_the_last_chord_stands_before_the_barline():
    free = no_stem(330)
    solved([timed(100), timed(200), timed(300), free], 3)
    assert free.time == F(5, 2)


def test_mazurkas_p23_a_line_that_adds_up_with_the_head_is_left_alone():
    line = [timed(100), timed(300)]
    free = no_stem(200)
    s = solved(line + [free], 3)
    assert [c.time for c in (line[0], free, line[1])] == [0, 1, 2]
    assert s.checks["head with no stem left out of its line"] == 0


def test_mazurkas_p23_a_line_that_adds_up_neither_way_keeps_the_head():
    line = [timed(100), no_stem(200), timed(300)]
    cols = rhythm._columns(line, SP)
    assert rhythm._no_stem([line], [rhythm._steps(line, cols)], cols, [], F(4), SP, Counter())[2] == []


def test_a_redonda_has_no_stem_to_lose_and_stays_in_its_line():
    whole = Chord([0], 1, 300.0, figure=1)
    line = negras_of(100, 200, 400, 500) + [whole]
    line.sort(key=lambda c: c.x)
    cols = rhythm._columns(line, SP)
    assert rhythm._no_stem([line], [rhythm._steps(line, cols)], cols, [], F(4), SP, Counter())[2] == []


def run_of(n, x0=100):
    return [timed(x0 + 40 * k, 8, beam_id=1) for k in range(n)]


def test_etudes_p56_a_digit_read_as_a_number_does_not_beat_the_printed_sum():
    """Six corcheas and a head with no stem: with the 6 of a fingering, 6 in 4 and a negra also fill a bar of 3."""
    line = run_of(6)
    free = no_stem(120)
    s = solved(line + [free], 3, [number(200, 60)])
    assert [c.time for c in line] == [F(k, 2) for k in range(6)] and not any(c.tuplet for c in line)
    assert s.checks["head with no stem left out of its line"] == 1


def test_etudes_p56_a_printed_number_counts_when_the_print_alone_does_not_add_up():
    line = run_of(5)
    free = no_stem(120)
    s = solved(line + [free], 2, [number(180, 60)])
    assert [c.time for c in line] == [F(2 * k, 5) for k in range(5)]
    assert s.checks["head with no stem left out of its line"] == 1


def slanted(hs, stems, strokes):
    """A system with thin strokes of ink between heads, by their indexes."""
    ps = staffs()
    ps.no_ledgers = ps.no_lines.copy()
    for a, b in strokes:
        for t in np.linspace(0, 1, 400):
            ps.no_ledgers[int(hs[a].y + t * (hs[b].y - hs[a].y)), int(hs[a].x + t * (hs[b].x - hs[a].x))] = 0
    s = system_of(CLEFS, hs, stems, ps=ps)
    for k, st in enumerate(stems):
        for i in st.heads:
            hs[i].stems.append(k)
    return s


def chord_and_loose(*loose):
    hs = [head(290, 0, 6), *loose]
    return hs, [Stem(300.0, 60.0, hs[0].y, [0], up=True)]


def test_etudes_p56_a_thin_slanted_stroke_joins_a_head_to_the_chord():
    hs, st = chord_and_loose(head(250, 0, 0))
    assert slanted(hs, st, [(0, 1)])._on_slanted_stems({0, 1}) == {0: [1]}


def test_etudes_p56_with_no_stroke_the_head_stays_alone():
    hs, st = chord_and_loose(head(250, 0, 0))
    assert slanted(hs, st, [])._on_slanted_stems({0, 1}) == {}


def test_etudes_p56_a_head_on_the_stroke_makes_one_chord_on_the_page():
    hs, st = chord_and_loose(head(250, 0, 0))
    s = slanted(hs, st, [(0, 1)])
    s.prepare()
    assert [sorted(c.heads) for c in s.chord_list] == [[0, 1]]


def test_etudes_p56_a_fork_the_first_head_joins_the_chord_and_the_second_stays_alone():
    """The A flat and, after it, the A natural: a chord holds a step once."""
    hs, st = chord_and_loose(head(230, 0, 0), head(260, 0, 0))
    assert slanted(hs, st, [(0, 1), (0, 2)])._on_slanted_stems({0, 1, 2}) == {0: [1]}


def test_etudes_p56_a_head_of_a_step_of_the_chord_does_not_join_even_with_a_stroke():
    hs = [head(290, 0, 6), head(290, 0, 10), head(250, 0, 10)]
    st = [Stem(300.0, 60.0, hs[1].y, [0, 1], up=True)]
    assert slanted(hs, st, [(0, 2)])._on_slanted_stems({0, 1, 2}) == {}


# ------------------------------------------------------------------ flags and the mask of the beams


def beam_rows(rows=(170, 180), x0=60, x1=160):
    mask = np.zeros((500, 300), bool)
    mask[rows[0]:rows[1], x0:x1] = True
    return mask


def black():
    return Head(100.0, 300.0, "black", False, 0.9)


def test_nocturnes_p81_a_piece_grown_from_a_speck_of_the_network_does_not_lengthen_the_stem():
    s = Stem(111.0, 170.0, 255.0)
    speck = np.zeros((500, 300), bool)
    speck[172:175, 100:120] = True  # 60 pixels of the network, the rest grown along the ink
    assert symbols.stems_in_pieces([black()], [s], beam_rows(), 20.0, speck) == [s]


def test_nocturnes_p81_a_part_the_network_marked_is_a_beam():
    got = symbols.stems_in_pieces([black()], [Stem(111.0, 170.0, 255.0)], beam_rows(), 20.0, beam_rows())
    assert [(s.top, s.bottom) for s in got] == [(170.0, 300.0)]


def beam_on_a_ledger():
    """A short beam in the place of a ledger line, joining the tips of two pieces of stem; the network marked no beam. The head of the first stem lost the stretch up to the piece."""
    ps = ledger_page()
    ps.no_ledgers = ps.no_lines.copy()
    stem = np.zeros((600, W), bool)
    stem[198:270, 200:202] = True
    stem[198:270, 240:242] = True
    ink = ps.no_lines < 128
    return symbols.read_symbols(maps_of({"head_black": [(189.0, 316.0, 0.9)]}, stem=stem), ps, ink)


def test_dev9_a_beam_on_a_ledger_line_counts_though_the_network_did_not_mark_it():
    assert [(s.top, s.bottom) for s in beam_on_a_ledger().stems if s.x < 220] == [(198.0, 316.0)]


def under_a_beam_end(flag=None):
    return symbols.stems_in_pieces([black()], [Stem(111.0, 230.0, 302.0)], beam_rows((210, 220), 60, 112), 20.0, None, flag)


def test_waltzes_p73_a_stem_that_stops_under_the_end_of_a_beam_reaches_it():
    assert under_a_beam_end()[0].top == 210


def test_waltzes_p73_a_stem_that_ends_in_a_flag_is_whole():
    flag = np.zeros((500, 300), bool)
    flag[225:245, 112:128] = True
    assert under_a_beam_end(flag)[0].top == 230


def page_of(ink):
    ps = staffs()
    ps.no_lines = np.where(ink, 0, 255).astype(np.uint8)
    ps.no_ledgers = ps.no_lines.copy()
    return ps


def boxes(*rows):
    out = np.zeros((600, W), bool)
    for r0, r1, c0, c1 in rows:
        out[r0:r1, c0:c1] = True
    return out


def stem_top_on_a_page(ink, **masks):
    sym = symbols.read_symbols(maps_of({"head_black": [(100.0, 300.0, 0.9)]}, stem=boxes((230, 302, 111, 113)), **masks), page_of(ink), ink)
    return min(s.top for s in sym.stems if abs(s.x - 112) < 3)


def test_waltzes_p73_the_page_gives_the_flags_of_the_network_to_the_stem():
    band, flag = (190, 200, 60, 113), (225, 245, 113, 128)
    assert stem_top_on_a_page(boxes(band), beam=boxes(band)) == 190
    assert stem_top_on_a_page(boxes(band, flag), beam=boxes(band), flag=boxes(flag)) > 200


def test_nocturnes_p81_the_page_asks_what_the_network_marked():
    """A band of solid ink, of which the network marked a speck: ``beam_ink`` grows it."""
    band, speck = (170, 180, 60, 160), (170, 176, 100, 110)
    sym = symbols.read_symbols(maps_of({"head_black": [(100.0, 300.0, 0.9)]}, stem=boxes((170, 255, 111, 113)), beam=boxes(speck)), page_of(boxes(band)), boxes(band))
    assert max(s.bottom for s in sym.stems) < 260


# ------------------------------------------------------------------ short beams read as heads


def ink_of(*boxes):
    ink = np.zeros((500, 400), bool)
    for r0, r1, c0, c1 in boxes:
        ink[r0:r1, c0:c1] = True
    return ink


def stub_up(extra=(), mask=None, stub=(113, 123, 178, 200), y=118.0):
    """A stem up at 200 with its head at 300 and a beam to the left. ``stub``: the ink of what reads as a head under the beam. Gives the heads, the stem and what ``beam_stubs`` returned."""
    ink = ink_of((100, 110, 100, 201), (100, 300, 199, 202), stub, *extra)
    heads = [Head(189.0, 300.0, "black", False, 0.9, stems=[0]), Head(189.0, y, "black", False, 0.87, stems=[0])]
    st = Stem(200.0, 100.0, 300.0, [0, 1], levels=(1, 0), up=True)
    got = symbols.beam_stubs(heads, [st], ink_of((100, 110, 100, 201)) if mask is None else mask, ink, 20.0, 10.0)
    return heads, st, got


def test_concerto_2_p34_a_short_beam_read_as_a_head_goes_and_the_level_goes_up():
    heads, st, got = stub_up()
    assert st.heads == [0] and heads[1].stems == [] and heads[1].loose
    assert st.levels == (2, 0)
    assert got[118, 185] and not got[300, 189]


def test_variations_p55_the_same_on_a_stem_down():
    ink = ink_of((290, 300, 199, 300), (100, 300, 199, 202), (277, 287, 200, 222))
    heads = [Head(211.0, 100.0, "black", False, 0.9, stems=[0]), Head(211.0, 282.0, "black", False, 0.87, stems=[0])]
    st = Stem(200.0, 100.0, 300.0, [0, 1], levels=(0, 1), up=False)
    symbols.beam_stubs(heads, [st], ink_of((290, 300, 199, 300)), ink, 20.0, 10.0)
    assert st.heads == [0] and heads[1].loose
    assert st.levels == (0, 2)


def round_head(ink, x, y):
    yy, xx = np.mgrid[:ink.shape[0], :ink.shape[1]]
    ink |= ((xx - x) / 12.0) ** 2 + ((yy - y) / 9.0) ** 2 <= 1
    return ink


def test_concerto_2_p34_a_head_alone_on_its_stem_proves_nothing():
    ink = ink_of((100, 110, 100, 201), (100, 300, 199, 202), (113, 123, 178, 200))
    heads = [Head(189.0, 118.0, "black", False, 0.87, stems=[0])]
    st = Stem(200.0, 100.0, 300.0, [0], levels=(1, 0), up=True)
    assert not symbols.beam_stubs(heads, [st], ink_of((100, 110, 100, 201)), ink, 20.0, 10.0).any()
    assert st.heads == [0]


def test_concerto_2_p34_the_page_counts_the_short_beam():
    band, stub = (100, 110, 100, 201), (113, 123, 178, 200)
    ink = boxes(band, stub, (100, 300, 199, 202))
    peaks = {"head_black": [(189.0, 300.0, 0.9), (189.0, 118.0, 0.87)]}
    sym = symbols.read_symbols(maps_of(peaks, stem=boxes((100, 300, 199, 202)), beam=boxes(band)), page_of(ink), ink)
    gone = next(h for h in sym.heads if h.y == 118.0)
    assert gone.loose and not gone.stems  # the ink under it is a beam now, so nothing brings it back
    assert sym.beam_mask[118, 185] and sym.extra_beams[118, 185]
    assert max(sym.stems[0].levels) == 2


def test_concerto_2_p34_a_real_head_that_touches_the_beam_on_one_side_stays():
    ink = round_head(ink_of((100, 110, 100, 201), (100, 300, 199, 202), (110, 118, 190, 196)), 189, 126)
    heads = [Head(189.0, 300.0, "black", False, 0.9, stems=[0]), Head(189.0, 126.0, "black", False, 0.9, stems=[0])]
    st = Stem(200.0, 100.0, 300.0, [0, 1], levels=(1, 0), up=True)
    assert not symbols.beam_stubs(heads, [st], ink_of((100, 110, 100, 201)), ink, 20.0, 10.0).any()
    assert st.heads == [0, 1]


def test_concerto_2_p34_a_head_with_its_ledger_line_marked_as_beam_stays():
    """The line ends 0.4 staff spaces past the head; a beam goes on further."""
    ledger = (105, 111, 170, 201)
    heads, st, got = stub_up(extra=[ledger], mask=ink_of(ledger))
    assert st.heads == [0, 1] and not got.any()


def test_dev9_00198_a_mask_over_a_real_head_joined_to_the_beam_by_a_stem_stays():
    """The ink of the head stops short of the beam, the mask lies on top of it, and a stem of the mask, too narrow for a beam, joins the two."""
    mask = ink_of((100, 110, 100, 201), (114, 120, 178, 196), (110, 114, 184, 189))
    heads, st, got = stub_up(mask=mask, stub=(116, 126, 178, 200), y=121.0)
    assert st.heads == [0, 1] and not got.any()


# ------------------------------------------------------------------ the foot of a digit on a beam


def tip_mask(*boxes):
    """A stem up at 60 with its tip at 100, and the beam at its tip going right, with ink beside it."""
    mask = np.zeros((220, 200), bool)
    for r0, r1, c0, c1 in boxes:
        mask[r0:r1, c0:c1] = True
    return mask


BEAM_AT_TIP = (100, 110, 60, 180)
TIP = dict(x=60.0, top=100.0, bottom=190.0, up=True)


def beams_at_tip(*boxes, **kw):
    return symbols._count(symbols._runs_at_tip(tip_mask(*boxes), Stem(**TIP, **kw), 1, 20.0), 10.0, 20.0)


def test_polonaises_p86_the_foot_of_a_digit_past_the_tip_does_not_count():
    assert beams_at_tip(BEAM_AT_TIP, (90, 97, 60, 72)) == 1


def test_nocturnes_p29_a_flat_foot_of_08_staff_spaces_past_the_tip_does_not_count():
    assert beams_at_tip(BEAM_AT_TIP, (90, 97, 60, 76)) == 1


def test_nocturnes_p29_past_the_tip_a_real_beam_is_twice_as_long():
    assert beams_at_tip(BEAM_AT_TIP, (90, 97, 60, 100)) == 2


def test_preludes_p18_a_narrow_piece_under_the_beam_does_not_count():
    assert beams_at_tip(BEAM_AT_TIP, (118, 126, 63, 74)) == 1


def test_preludes_p18_a_short_beam_under_the_beam_counts():
    assert beams_at_tip(BEAM_AT_TIP, (118, 126, 63, 79)) == 2  # 0.8 staff spaces, not touching the stem in the mask
    assert beams_at_tip(BEAM_AT_TIP, (118, 126, 60, 74)) == 2  # shorter, but it starts at the stem


def test_preludes_p18_beside_a_small_stem_the_shortest_beam_is_shorter():
    assert beams_at_tip(BEAM_AT_TIP, (118, 126, 63, 75), small=True) == 2
    assert beams_at_tip(BEAM_AT_TIP, (118, 126, 63, 75)) == 1


def test_preludes_p18_a_stem_of_small_heads_is_a_small_stem():
    heads = [Head(190.0, 300.0, "black", True, 0.9), Head(290.0, 300.0, "black", False, 0.9)]
    stems = [Stem(200.0, 200.0, 300.0), Stem(300.0, 200.0, 300.0)]
    symbols.link(heads, stems, np.zeros((500, 400), bool), 20.0)
    assert stems[0].small and not stems[1].small


def test_dev9_00144_a_piece_alone_on_a_stem_with_no_beam_stays():
    assert beams_at_tip((100, 108, 63, 74)) == 1


# ------------------------------------------------------------------ decoration notes and small print


def octave_of_small_notes(big_size=1.0):
    hs = [head(190, 0, -3, small=True, width=0.95), head(190, 0, 4, width=0.97), head(500, 0, 4, width=1.3)]
    hs[0].size, hs[1].size = 1.0, big_size
    return prepared(hs, [Stem(200.0, hs[0].y - 60, hs[1].y, [0, 1], up=True), Stem(510.0, 60.0, hs[2].y, [2], up=True)])


def test_rondeaus_p96_an_octave_of_decoration_notes_with_one_head_read_big_is_one_small_chord():
    a = next(c for c in octave_of_small_notes() if c.x < 300)
    assert sorted(a.heads) == [0, 1] and a.small


def test_p058_heads_of_two_measures_on_a_stem_stay_two_chords():
    assert len([c for c in octave_of_small_notes(big_size=1.6) if c.x < 300]) == 2


def test_waltzes_p43_the_flag_of_a_bare_small_stem_is_only_assumed():
    h = head(200, 0, 6, small=True)
    c = prepared([h], [Stem(210.0, 40.0, h.y, [0], up=True)])[0]
    assert c.plain and c.figure == 8


def test_waltzes_p43_a_flag_on_the_stem_is_no_assumption():
    h = head(200, 0, 6, small=True)
    assert not prepared([h], [Stem(210.0, 40.0, h.y, [0], up=True, flags=1)])[0].plain


def page_with_barline(heads, stems, mask, bars):
    st = []
    for i, (x, top, bottom, hs, up, levels) in enumerate(stems):
        st.append(Stem(float(x), float(top), float(bottom), list(hs), levels=levels, up=up))
        for h in hs:
            heads[h].stems.append(i)
    sym = PageSymbols(list(heads), st, [], list(CLEFS), [(float(x), 90.0, 400.0) for x in bars], [], 0.5 * SP)
    systems, _ = assembly.read_page(staffs(), sym, mask)
    return assembly.reading_of(systems).sheet.notes


def stuck_to_a_barline(bar):
    """The second stem runs on along the barline, 1.8 staff spaces past its beam."""
    mask = np.zeros((600, W), bool)
    beam(mask, 200, 262, 130)
    heads = [head(190, 0, 6), head(250, 0, 6)]
    return page_with_barline(heads, [(200, 130, heads[0].y, [0], True, (0, 1)), (260, 94, heads[1].y, [1], True, (1, 0))], mask, [bar, W - 2.0])


def test_scherzos_p45_a_stem_stuck_to_a_barline_finds_its_beam_under_the_tip():
    a, b = stuck_to_a_barline(261.0)
    assert a.beam is not None and a.beam == b.beam


def test_scherzos_p45_a_stem_that_long_with_no_barline_has_no_such_beam():
    a, b = stuck_to_a_barline(300.0)
    assert a.beam is None or a.beam != b.beam


def thin_beams(small):
    from test_omr_loop import small_stems

    mask = np.zeros((600, W), bool)
    mask[50:55, 200:262] = True
    mask[58:63, 200:262] = True
    return [c.level for c in small_stems(60, small=small, mask=mask)]


def test_scherzos_p45_two_thin_beams_of_small_notes_are_two():
    assert thin_beams(True) == [2, 2]


def test_scherzos_p45_big_notes_do_not_count_bands_that_thin():
    assert thin_beams(False) == [1, 1]


def bracket_page(rows):
    ps = ledger_page()
    ps.no_lines[:] = 255
    ps.no_lines[rows[0]:rows[1], 200:240] = 0
    mask = np.zeros((600, W), bool)
    mask[200:206, 240:260] = True  # the band that goes on past the end of the line
    return symbols.beams_on_ledgers([], [Stem(200.0, 200.0, 300.0)], ps, 20.0, mask)


def test_variations_p19_the_side_of_a_tuplet_bracket_read_as_a_ledger_line_is_no_beam():
    assert not bracket_page((199, 201)).any()


def test_dev9_a_slanting_beam_as_thick_as_a_beam_on_a_ledger_line_is_a_beam():
    assert bracket_page((197, 205))[200, 220]


# ------------------------------------------------------------------ small print in time


def small_note(x, hand=1, bar=0, figure=8, plain=True, beam_id=None):
    return Chord([0], hand, float(x), 0, True, level=1, figure=figure, small=True, plain=plain, bar=bar, beam=beam_id)


def small_line(x0, n, bar=0, hand=1, dx=40):
    return [small_note(x0 + dx * k, hand, bar) for k in range(n)]


def negras(n, hand=1, x0=100, dx=100):
    return [timed(x0 + dx * k, hand=hand) for k in range(n)]


def test_piano_concerto_1_p16_a_bar_of_small_notes_that_fills_is_in_time_negras_with_no_flag():
    line = small_line(100, 4)
    solved(line, 4)
    assert [c.time for c in line] == [0, 1, 2, 3]
    assert all(c.figure == 4 and not c.small and not c.grace for c in line)


def test_piano_concerto_1_p16_it_gives_its_heads_their_size_too():
    line = small_line(100, 4)
    heads = [head(0, 0, 0, small=True)]
    rhythm.solve(line, [], heads, [], SP, F(4), [], 1300.0, fixed=True)
    assert not heads[0].small


def test_piano_concerto_1_p16_with_no_big_note_a_flag_the_network_missed_makes_them_corcheas():
    line = small_line(100, 8)
    solved(line, 4)
    assert all(c.figure == 8 and not c.small for c in line)
    assert [c.time for c in line] == [F(k, 2) for k in range(8)]


def test_preludes_p45_beside_big_notes_no_flag_is_assumed_to_make_a_line_fill():
    line = small_line(100, 8, hand=2, dx=50)
    solved(negras(4) + line, 4)
    assert all(c.small for c in line)


def test_small_notes_that_do_not_fill_the_bar_stay_decoration_notes():
    line = small_line(100, 3) + negras(1, x0=300)
    solved(line, 4)
    assert all(c.small for c in line[:3])


@pytest.mark.parametrize("first,second", [(4, 3), (3, 4)])
def test_piano_concerto_1_p16_a_neighbour_bar_with_no_exact_sum_is_in_time_too(first, second):
    a, b = small_line(100, first), small_line(500, second, bar=1)
    solved(a + b, 4, edges=[450.0])
    assert not any(c.small for c in a + b)
    assert all(c.figure == 4 for c in a + b)


def test_piano_concerto_1_p16_small_print_goes_on_back_along_a_chain_of_bars():
    a, b, c = small_line(100, 3), small_line(500, 3, bar=1), small_line(900, 4, bar=2)
    solved(a + b + c, 4, edges=[450.0, 850.0])
    assert not any(n.small for n in a + b + c)


def test_piano_concerto_1_p16_beside_big_notes_such_a_bar_stays_decoration():
    a, b = negras(4), small_line(500, 3, bar=1)
    solved(a + b, 4, edges=[450.0])
    assert all(c.small for c in b)


def test_piano_concerto_1_p16_a_bar_of_big_notes_with_a_small_note_in_time_starts_no_small_print():
    a = negras(4) + [timed(100, 2, hand=2), small_note(300, hand=2), timed(400, hand=2)]
    b = small_line(600, 3, bar=1)
    solved(a + b, 4, edges=[550.0])
    assert not a[5].small and all(c.small for c in b)


def in_a_gap(x):
    """A left hand of a blanca, a small note, a negra, under four negras of the right hand."""
    c = small_note(x, hand=2)
    solved(negras(4) + [timed(100, 2, hand=2), c, timed(400, hand=2)], 4)
    return c


def test_preludes_p45_a_small_chord_in_a_gap_under_a_big_chord_is_in_time():
    c = in_a_gap(300)
    assert not c.small and c.time == 2 and c.figure == 4


def test_preludes_p45_one_off_the_vertical_line_is_a_decoration_note():
    c = in_a_gap(265)
    assert c.small and c.grace and c.figure == 8


def test_preludes_p45_a_big_chord_of_its_own_hand_or_a_rest_of_the_other_proves_nothing():
    c = small_note(300, hand=2)
    solved(negras_of(100, 200, 400) + [timed(100, 2, hand=2), timed(300, hand=2), c, timed(400, hand=2)], 4, rests=[Rest(300.0, 130.0, 1, F(1))])
    assert c.small


def test_preludes_p45_a_whole_line_of_small_notes_beside_big_notes_is_in_time():
    line = small_line(150, 4, hand=2, dx=100)  # on no vertical line of the big notes: the line itself is the proof
    solved(negras(4) + line, 4)
    assert not any(c.small for c in line)


def test_p058_a_small_note_on_a_beam_of_big_notes_stays_a_decoration_note():
    c = small_note(200, hand=2, plain=False, beam_id=1)
    line = [timed(100, 8, 2, 1), timed(150, 8, 2, 1), c, timed(250, 8, 2, 1)]
    solved(negras(2) + line, 2)
    assert c.small


def test_piano_concerto_1_p3_a_page_of_small_notes_votes_for_its_bar():
    line = small_line(100, 3)
    said = rhythm.bar_votes(line, [], SP, [])
    assert said[F(3)] >= 1 and said[F(3, 2)] == 0
    assert all(c.level == 1 and c.figure == 8 for c in line)  # the vote changes nothing


def test_piano_concerto_1_p3_small_notes_beside_big_ones_do_not_vote():
    said = rhythm.bar_votes(negras(3) + small_line(100, 5, hand=2), [], SP, [])
    assert said[F(3)] >= 1 and said[F(5)] <= 0


def ring(ink, x, y):
    yy, xx = np.mgrid[:ink.shape[0], :ink.shape[1]]
    ink |= (((xx - x) / 10.0) ** 2 + ((yy - y) / 8.0) ** 2 <= 1) & (((xx - x) / 7.0) ** 2 + ((yy - y) / 4.5) ** 2 > 1)
    return ink


def solid(ink, x, y):
    yy, xx = np.mgrid[:ink.shape[0], :ink.shape[1]]
    ink |= ((xx - x) / 10.0) ** 2 + ((yy - y) / 8.0) ** 2 <= 1
    return ink


def page_ink():
    return np.zeros((600, W), bool)


def small_head(score=0.5, stems=()):
    return Head(190.0, 130.0, "black", True, score, 0, 3, list(stems))


def test_piano_concerto_1_p16_an_unsure_small_head_with_an_empty_centre_is_a_half_head():
    h = small_head()
    symbols.small_halves([h], [], ring(page_ink(), 190, 130), staffs(), SP)
    assert h.kind == "half"


def test_piano_concerto_1_p16_a_pentagrama_line_through_its_centre_does_not_fill_it():
    yy, xx = np.mgrid[:600, :W]
    ink = (((xx - 190) / 12.0) ** 2 + ((yy - 130) / 9.0) ** 2 <= 1) & (((xx - 190) / 9.0) ** 2 + ((yy - 130) / 7.0) ** 2 > 1)
    ink[126:135, 170:210] = True  # its middle is ink: only the white shut in over and under the line shows
    assert symbols._fill(ink, 190, 130, SP) >= symbols.HOLLOW_FILL
    h = small_head()
    symbols.small_halves([h], [], ink, staffs(), SP)
    assert h.kind == "half"


def test_piano_concerto_1_p16_a_solid_head_or_a_sure_one_or_one_on_a_beam_stays_black():
    h = small_head()
    symbols.small_halves([h], [], solid(page_ink(), 190, 130), staffs(), SP)
    assert h.kind == "black"
    h = small_head(score=0.9)
    symbols.small_halves([h], [], ring(page_ink(), 190, 130), staffs(), SP)
    assert h.kind == "black"
    h = small_head(stems=[0])
    symbols.small_halves([h], [Stem(200.0, 60.0, 130.0, [0], levels=(0, 1), up=True)], ring(page_ink(), 190, 130), staffs(), SP)
    assert h.kind == "black"


def lost_ring(ink, levels=(0, 0), small=True):
    """A stem of small heads goes on down past its last head, to the ink at its bottom."""
    hs = [Head(190.0, 130.0, "black", small, 0.9, 0, 3, [0])]
    st = [Stem(200.0, 60.0, 200.0, [0], levels=levels, up=True)]
    symbols.small_halves(hs, st, ink, staffs(), SP)
    return hs, st[0]


def test_piano_concerto_1_p16_a_ring_at_the_end_of_a_stem_of_small_heads_is_its_lost_head():
    hs, st = lost_ring(ring(page_ink(), 190, 200))
    assert len(hs) == 2 and st.heads == [0, 1]
    assert [h.kind for h in hs] == ["half", "half"]
    assert hs[1].small and hs[1].stems == [0] and abs(hs[1].y - 200) <= 8


def test_piano_concerto_1_p16_no_ring_or_a_beam_or_big_heads_add_no_head():
    assert len(lost_ring(solid(page_ink(), 190, 200))[0]) == 1
    assert len(lost_ring(page_ink())[0]) == 1
    assert len(lost_ring(ring(page_ink(), 190, 200), levels=(0, 1))[0]) == 1
    assert len(lost_ring(ring(page_ink(), 190, 200), small=False)[0]) == 1


def test_piano_concerto_1_p16_a_stem_that_ends_on_its_head_has_lost_none():
    hs = [Head(190.0, 200.0, "black", True, 0.9, 0, 10, [0])]
    symbols.small_halves(hs, [Stem(200.0, 60.0, 200.0, [0], up=True)], ring(page_ink(), 190, 200), staffs(), SP)
    assert len(hs) == 1


def test_piano_concerto_1_p16_white_open_at_one_side_is_no_ring():
    ink = ring(page_ink(), 190, 200)
    ink[190:210, 170:190] = False  # only the right half of the ring: the white between a head and an accent
    assert len(lost_ring(ink)[0]) == 1


def peak_on_ring(score, ink):
    sym = symbols.read_symbols(maps_of({"head_black_small": [(190.0, 130.0, score)]}), page_of(ink), ink)
    return [h.kind for h in sym.heads]


def test_piano_concerto_1_p16_the_page_reads_a_small_half_head_under_the_floor_of_the_network():
    assert peak_on_ring(0.5, ring(page_ink(), 190, 130)) == ["half"]
    assert peak_on_ring(0.2, ring(page_ink(), 190, 130)) == ["half"]


def test_piano_concerto_1_p16_the_page_leaves_a_solid_peak_under_the_floor():
    assert peak_on_ring(0.2, solid(page_ink(), 190, 130)) == []


def sized_page(width=0.9, score=0.5, dx=20.0, staff=0, near=True):
    hs = [Head(100.0 + 40 * k, 130.0, "black", False, 0.9, 0, 3, width=1.25) for k in range(3)]
    doubtful = Head(300.0, 130.0, "black", False, score, 0, 3, width=width)
    mate = Head(300.0 + dx, 130.0, "black", True, 0.9, staff, 3, width=0.9)
    hs += [doubtful] + ([mate] if near else [])
    symbols.unsure_sizes(hs, SP)
    return doubtful.small


def test_piano_concerto_1_p16_a_narrow_doubtful_head_beside_a_small_one_is_small():
    assert sized_page()


def test_piano_concerto_1_p16_a_sure_or_wide_head_keeps_its_size():
    assert not sized_page(score=0.9)
    assert not sized_page(width=1.2)


def test_waltzes_p75_with_no_small_head_beside_it_it_keeps_its_size():
    assert not sized_page(near=False)
    assert not sized_page(dx=40.0)
    assert not sized_page(staff=1)


def test_piano_concerto_1_p16_the_page_asks_the_width_of_a_doubtful_head():
    peaks = {"head_black": [(100.0, 130.0, 0.9), (140.0, 130.0, 0.9), (180.0, 130.0, 0.9), (300.0, 130.0, 0.5)], "head_black_small": [(320.0, 130.0, 0.9)]}
    mask = boxes(*[(125, 135, x - 12, x + 13) for x in (100, 140, 180)], (125, 135, 291, 309), (125, 135, 311, 329))
    sym = symbols.read_symbols(maps_of(peaks, head=mask), page_of(page_ink()), page_ink())
    assert next(h for h in sym.heads if h.x == 300.0).small


def two_strokes(right=(100, 152)):
    ink = np.zeros((300, 300), bool)
    ink[100:152, 100:103] = True
    ink[right[0]:right[1], 110:113] = True
    return ink


def flat_read(ink, score=0.43):
    m = Mark("acc_flat", 106.0, 126.0, score)
    symbols.check_signs([m], ink, 20.0)
    return m.cls


def test_piano_concerto_1_p16_an_unsure_flat_with_two_strokes_of_one_height_is_a_sharp():
    assert flat_read(two_strokes()) == "acc_sharp"


def test_piano_concerto_1_p16_a_sure_flat_or_strokes_of_two_heights_stay_a_flat():
    assert flat_read(two_strokes(), score=0.9) == "acc_flat"
    assert flat_read(two_strokes((116, 168))) == "acc_flat"


def test_piano_concerto_1_p16_strokes_further_apart_than_those_of_a_sharp_stay_a_flat():
    ink = np.zeros((300, 300), bool)
    ink[100:152, 96:99] = True
    ink[100:152, 114:117] = True
    assert flat_read(ink) == "acc_flat"


def test_piano_concerto_1_p16_a_flat_with_one_stroke_stays_a_flat():
    ink = np.zeros((300, 300), bool)
    ink[100:152, 100:103] = True
    assert flat_read(ink) == "acc_flat"


def octave_chord(signs, small=True, top=0):
    a, b = head(300, 0, 7, small=small), head(300, 0, top, small=small)
    r, _, _ = page([a, b, head(500, 0, 4)], [(311, 80, a.y, [0, 1], True)], CLEFS + signs)
    return [n for n in names(r) if n != "B4"]


def test_piano_concerto_1_p16_a_sharp_on_one_small_head_holds_for_its_octave():
    assert octave_chord([sign("acc_sharp", 275, 0, 7)]) == ["F#4", "F#5"]


def test_piano_concerto_1_p16_big_heads_keep_their_own_signs():
    assert octave_chord([sign("acc_sharp", 275, 0, 7)], small=False) == ["F#4", "F5"]


def test_piano_concerto_1_p16_a_sharp_stays_on_its_head_in_any_other_interval():
    assert octave_chord([sign("acc_sharp", 275, 0, 7)], top=5) == ["F#4", "A4"]


def test_dev9_00155_a_natural_on_a_small_head_is_not_copied_to_its_octave():
    key = [sign("acc_sharp", 80, 0, 0), sign("acc_sharp", 80, 1, 2)]
    assert octave_chord(key + [sign("acc_natural", 275, 0, 7)]) == ["F4", "F#5"]


def chords_of_width(*widths, beam=None):
    """Chords of one head each, and their heads: only what the size of a system looks at."""
    from types import SimpleNamespace as NS

    heads = [NS(width=w) for w in widths]
    return [NS(heads=[i], beam=beam) for i in range(len(heads))], heads


def test_piano_concerto_2_p3_a_system_of_small_print_has_nothing_to_decorate():
    small, heads = chords_of_width(*[0.84] * 20)
    assert rhythm._printed_small(small, [], heads)


def test_piano_concerto_2_p3_heads_called_big_of_the_same_width_are_small_print_too():
    chords, heads = chords_of_width(*[0.84] * 30)
    assert rhythm._printed_small(chords[:20], chords[20:], heads)


def test_a_small_run_beside_big_print_is_no_system_of_small_print():
    chords, heads = chords_of_width(*[0.84] * 20, *[1.25] * 10)
    assert not rhythm._printed_small(chords[:20], chords[20:], heads)


def test_a_few_small_notes_say_nothing_about_the_print_of_a_system():
    chords, heads = chords_of_width(*[0.84] * (rhythm.SMALL_SYSTEM - 1))
    assert not rhythm._printed_small(chords, [], heads)


def test_with_no_heads_a_system_is_not_small_print():
    chords, _ = chords_of_width(*[0.84] * 20)
    assert not rhythm._printed_small(chords, [], [])


def test_piano_concerto_2_p3_a_smaller_head_with_no_beam_stays_a_decoration_note():
    chords, heads = chords_of_width(*[0.84] * 9, 0.55)
    assert rhythm._same_size(chords, chords, heads) == chords[:9]


def test_piano_concerto_2_p3_a_narrow_head_on_a_beam_is_music():
    chords, heads = chords_of_width(*[0.84] * 9, 0.55, beam=1)
    assert rhythm._same_size(chords, chords, heads) == chords
