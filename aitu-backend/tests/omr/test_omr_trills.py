"""Trills (plan 02b, phase 5d): the signs on a drawn page, the note of each, the end of a line as a musical place, the small notes that end a trill, and
the app's drawing of the line to that place."""
from collections import Counter
from fractions import Fraction
from types import SimpleNamespace

import numpy as np
import pytest

from aitu_backend.sheet.sheet.data import Note
from aitu_backend.omr import symnet, trills

SP = 20.0


def _page(h=400, w=900):
    return np.full((h, w), 255, np.uint8)


def _paste(img, arr, x, y):
    a = (arr > 0)
    img[y:y + a.shape[0], x:x + a.shape[1]][a] = 0


def _wave(img, x0, x1, y, period=0.9, amp=0.18, thick=0.35):
    for x in range(x0, x1):
        c = y + amp * SP * np.sin(2 * np.pi * (x - x0) / (period * SP))
        img[int(c - thick * SP / 2):int(c + thick * SP / 2) + 1, x] = 0


def _arc(img, x0, x1, y, rise=0.8, thick=0.2):
    for x in range(x0, x1):
        u = (x - x0) / (x1 - x0)
        c = y - rise * SP * 4 * u * (1 - u)
        img[int(c - thick * SP / 2):int(c + thick * SP / 2) + 1, x] = 0


def _maps(img, text_boxes=(), curve_boxes=()):
    masks = np.zeros((len(symnet.MASKS), *img.shape), bool)
    ink = img < 128
    for x0, y0, x1, y1 in text_boxes:
        masks[symnet.MI["text"], y0:y1, x0:x1] = ink[y0:y1, x0:x1]
    for x0, y0, x1, y1 in curve_boxes:
        masks[symnet.MI["curve"], y0:y1, x0:x1] = ink[y0:y1, x0:x1]
    return symnet.Maps({}, masks)


def _tpl(kind, k=0):
    sp, t = trills.templates()[kind][k]
    assert abs(sp - SP) < 0.5  # the templates were cut from pages at 20 px per staff space
    return t


def _find(img, maps):
    return trills.find(maps, SimpleNamespace(space=SP, no_lines=img), [])


# ------------------------------------------------------------------ the wave


def test_polonaises_089_wave_is_a_wave_and_a_slur_is_not():
    """The wavy line repeats; a slur bends once (step 1: autocorrelation of the top edge)."""
    img = _page()
    _wave(img, 100, 400, 100)
    _arc(img, 100, 400, 300)
    ink = img < 128
    wave = trills.follow(ink, 101, 100, SP, 1)
    arc = trills.follow(ink, 101, 300, SP, 1)
    assert trills.is_wave(wave, SP)
    assert not trills.is_wave(arc, SP)
    assert wave[-1][0] >= 395  # the follow runs to the end of the line


def test_wave_goes_on_across_a_barline():
    img = _page()
    _wave(img, 100, 400, 100)
    img[40:200, 250:253] = 0  # a barline crosses the line
    tr = trills.follow(img < 128, 101, 100, SP, 1)
    assert tr[-1][0] >= 395


# ------------------------------------------------------------------ the symbols


def test_tr_with_line_tr_alone_and_short_sign():
    img = _page()
    t = _tpl("tr")
    _paste(img, t, 60, 40)
    _wave(img, 60 + t.shape[1] + 4, 60 + t.shape[1] + 200, 40 + int(1.7 * SP))
    _paste(img, t, 500, 40)  # "tr" alone
    s = _tpl("short")
    _paste(img, s, 500, 250)
    th, tw = t.shape
    maps = _maps(img, text_boxes=[(60, 40, 60 + tw, 40 + th), (500, 40, 500 + tw, 40 + th), (500, 250, 500 + s.shape[1], 250 + s.shape[0])],
                 curve_boxes=[(60 + tw + 4, 40, 60 + tw + 200, 40 + th)])
    signs = _find(img, maps)
    kinds = sorted((g.kind, g.line is not None) for g in signs)
    assert kinds == [("short", False), ("tr", False), ("tr", True)]
    line = next(g for g in signs if g.line)
    assert line.line[2] >= 60 + tw + 195


def test_ballades_031_te_is_not_tr():
    """A word that starts like "tr" ("te" of "ten." or "a tempo") is the letters it is confused with, not a trill."""
    img = _page()
    n = _tpl("not", 0)
    _paste(img, n, 300, 100)
    maps = _maps(img, text_boxes=[(300, 100, 300 + n.shape[1], 100 + n.shape[0])])
    assert [g for g in _find(img, maps) if g.kind == "tr"] == []


def test_waltzes_037_short_sign_touching_a_slur_is_kept():
    """A slur that touches the short sign does not make it a piece of a wavy line: the waves must go on outside the sign."""
    img = _page()
    s = _tpl("short")
    _paste(img, s, 300, 100)
    _arc(img, 300 + s.shape[1] - 2, 300 + s.shape[1] + 120, 100 + s.shape[0] // 2, rise=-0.6)
    maps = _maps(img, text_boxes=[(300, 100, 300 + s.shape[1], 100 + s.shape[0])])
    assert [g.kind for g in _find(img, maps)] == ["short"]


def test_short_sign_on_a_wavy_line_is_a_piece_of_the_line():
    img = _page()
    s = _tpl("short")
    _paste(img, s, 300, 100)
    _wave(img, 300 + s.shape[1], 300 + s.shape[1] + 160, 100 + s.shape[0] // 2)
    maps = _maps(img, text_boxes=[(300, 100, 300 + s.shape[1], 100 + s.shape[0])])
    assert [g for g in _find(img, maps) if g.kind == "short"] == []


# ------------------------------------------------------------------ the end of a line


def test_polonaises_089_end_between_two_left_hand_chords():
    """P051: the line of F#4 (155/6) ends between the left-hand chords of 163/6 and 165/6, three quarters of the way on the print."""
    onsets = [(Fraction(155, 6), 1381.0), (Fraction(161, 6), 1560.0), (Fraction(163, 6), 1640.0), (Fraction(165, 6), 1700.0), (Fraction(28), 1800.0)]
    end = trills.end_time(onsets, Fraction(155, 6), 1682.0, (Fraction(30), 2300.0))
    assert Fraction(163, 6) < end < Fraction(165, 6)
    assert end == Fraction(163, 6) + Fraction(3, 4) * Fraction(2, 6)


def test_end_after_the_last_onset_reaches_the_end_of_the_system():
    onsets = [(Fraction(0), 100.0), (Fraction(1), 300.0)]
    assert trills.end_time(onsets, Fraction(0), 900.0, (Fraction(3), 1000.0)) == Fraction(1) + Fraction(3, 4) * 2


# ------------------------------------------------------------------ the small notes that end a trill


def _n(step, alter, octave, time, *, grace=None, gslot=0, x=0.0, staff=1):
    n = Note(time=Fraction(time), staff=staff, step=step, alter=alter, octave=octave, figure=16 if grace else 4, grace=grace, gslot=gslot)
    n.at = (x, 0.0)
    return n


def test_mazurkas_163_closing_notes_of_the_trill_are_dropped():
    """P031: the trilled D#5, then the small notes C##5 and D#5 before the next note: they end the trill."""
    d = _n("D", 1, 5, 2, x=100)
    notes = [d, _n("C", 2, 5, 3, grace="unacc", gslot=0, x=140), _n("D", 1, 5, 3, grace="unacc", gslot=1, x=155), _n("E", 0, 5, 3, x=200)]
    assert [(n.step, n.alter) for n in trills.closing_notes(notes, [d])] == [("C", 2), ("D", 1)]


def test_decoration_note_far_from_the_trilled_note_stays():
    d = _n("D", 1, 5, 2, x=100)
    notes = [d, _n("A", 0, 5, 3, grace="unacc", x=150), _n("G", 0, 5, 3, x=200)]
    assert trills.closing_notes(notes, [d]) == []


def test_waltzes_043_decoration_notes_before_the_trilled_note_stay():
    """P075: the small notes D5 E5 before the trilled E5 begin the trill and are printed: they are not its end."""
    e = _n("E", 0, 5, 0, x=100)
    notes = [_n("D", 0, 5, 0, grace="unacc", x=60), _n("E", 0, 5, 0, grace="unacc", gslot=1, x=75), e, _n("F", 0, 5, 3, x=300)]
    assert trills.closing_notes(notes, [e]) == []


# ------------------------------------------------------------------ the link


def _system(notes):
    ps = SimpleNamespace(space=SP, pentagramas=[SimpleNamespace(top=100.0, bottom=180.0), SimpleNamespace(top=300.0, bottom=380.0)])
    s = SimpleNamespace(index=0, staffs=[0, 1], x0=0.0, x1=2000.0)
    r = SimpleNamespace(index=0, notes=notes, bars=[], checks=Counter())
    return ps, s, r


def test_sign_above_takes_the_upper_voice_and_below_the_lower():
    up = [_n("E", 0, 5, 1, x=500), _n("C", 0, 5, 1, x=500)]
    down = [_n("A", 0, 4, 1, x=500), _n("F", 0, 4, 1, x=500)]
    for n in up:
        n.stem, n.at = 1, (500.0, 120.0 if n.step == "E" else 130.0)
    for n in down:
        n.stem, n.at = 2, (500.0, 150.0 if n.step == "A" else 160.0)
    ps, s, r = _system(up + down)
    above = trills.Sign("tr", (495, 40, 532, 90))
    below = trills.Sign("short", (480, 200, 535, 225))
    trills.link([above, below], [s], [r], ps)
    assert {n.step for n in up if "trill" in n.ornaments} == {"E", "C"}
    assert not any("trill" in n.ornaments for n in down) and not any("shorttrill" in n.ornaments for n in up)
    assert {n.step for n in down if "shorttrill" in n.ornaments} == {"A", "F"}


def test_line_end_is_written_on_the_note():
    a = _n("F", 1, 4, Fraction(155, 6), x=500)
    a.stem, a.at = 1, (500.0, 150.0)
    lh = []
    for t, x in ((Fraction(161, 6), 700.0), (Fraction(163, 6), 800.0), (Fraction(165, 6), 900.0)):
        m = _n("E", 0, 3, t, x=x, staff=2)
        m.stem, m.at = 5, (x, 330.0)
        lh.append(m)
    ps, s, r = _system([a] + lh)
    trills.link([trills.Sign("tr", (490, 60, 527, 110), (530, 100, 870))], [s], [r], ps)
    assert a.ornaments == ("trill",) and Fraction(163, 6) < a.trill_end < Fraction(165, 6)


# ------------------------------------------------------------------ the app


def test_trill_frames_keep_the_place_between_two_onsets():
    """The app's columns differ from the reading's times; the end stays at the same share between the same two onsets."""
    note = SimpleNamespace()
    from aitu_backend.omr.app import trill_frames

    trill_frames([(note, Fraction(5, 2))], [(Fraction(2), 50), (Fraction(3), 58)])
    assert note.trill_end == 54.0  # a column of the app with two decimals at most (F1 ~>f54)


def test_mazurkas_163_link_drops_the_closing_notes():
    """P031 through the link: the "tr" over D#5 puts the sign on it and removes the two small notes that end the trill from the reading."""
    d = _n("D", 1, 5, 2, x=500)
    d.stem, d.at = 1, (500.0, 140.0)
    small = [_n("C", 2, 5, 3, grace="unacc", gslot=0, x=540), _n("D", 1, 5, 3, grace="unacc", gslot=1, x=555)]
    nxt = _n("E", 0, 5, 3, x=620)
    nxt.stem, nxt.at = 2, (620.0, 135.0)
    ps, s, r = _system([d, *small, nxt])
    trills.link([trills.Sign("tr", (490, 60, 527, 110))], [s], [r], ps)
    assert d.ornaments == ("trill",) and d.trill_end is None
    assert [n.step for n in r.notes] == ["D", "E"] and r.checks["small notes that end a trill"] == 2


def test_polonaises_posth_010_line_without_letters_inside_a_system_is_no_trill():
    """A short slur under two decoration notes waved like a line (Polonaises posth. p. 10): a wavy line with no letters only goes on from the system
    before, so inside a system it puts nothing on a note and drops no small note."""
    a = _n("D", 0, 5, 1, grace="unacc", x=480)
    b = _n("E", -1, 5, 1, grace="unacc", gslot=1, x=500)
    c = _n("F", 0, 5, 1, x=540)
    c.stem, c.at = 1, (540.0, 140.0)
    d = _n("G", 0, 5, 2, x=700)
    d.stem, d.at = 1, (700.0, 135.0)
    ps, s, r = _system([a, b, c, d])
    s.x0 = 0.0
    trills.link([trills.Sign("line", (520, 90, 540, 105), (520, 98, 640))], [s], [r], ps)
    assert len(r.notes) == 4 and not any(n.ornaments or n.trill_end is not None for n in r.notes)


def test_mazurkas_143_line_goes_on_into_the_next_system():
    """The line of A4 reaches the end of its system; the wavy line with no letters at the start of the next system is its rest, and gives its end."""
    ps = SimpleNamespace(space=SP, pentagramas=[SimpleNamespace(top=100.0, bottom=180.0), SimpleNamespace(top=300.0, bottom=380.0),
                                                 SimpleNamespace(top=600.0, bottom=680.0), SimpleNamespace(top=800.0, bottom=880.0)])
    s1 = SimpleNamespace(index=0, staffs=[0, 1], x0=100.0, x1=2000.0)
    s2 = SimpleNamespace(index=1, staffs=[2, 3], x0=100.0, x1=2000.0)
    a = _n("A", 0, 4, 0, x=300)
    a.stem, a.at = 1, (300.0, 150.0)
    first = [a]
    for t, x in ((3, 900.0), (6, 1500.0)):
        m = _n("A", 0, 4, t, x=x)
        m.stem, m.at = 1, (x, 150.0)
        first.append(m)
    second = []
    for t, x in ((9, 300.0), (12, 900.0), (15, 1500.0)):
        m = _n("A", 0, 4, t, x=x)
        m.stem, m.at = 1, (x, 650.0)
        second.append(m)
    r1 = SimpleNamespace(index=0, notes=first, bars=[], checks=Counter())
    r2 = SimpleNamespace(index=1, notes=second, bars=[], checks=Counter())
    signs = [trills.Sign("tr", (285, 40, 322, 90), (330, 80, 1995)), trills.Sign("line", (280, 570, 300, 590), (280, 580, 1100))]
    trills.link(signs, [s1, s2], [r1, r2], ps)
    assert signs[1].used and 12 < a.trill_end < 15
    assert not any(n.ornaments for n in second)
