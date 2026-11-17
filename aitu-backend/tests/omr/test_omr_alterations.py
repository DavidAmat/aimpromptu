"""Plan 02b, phase 3 (alterations and key signature): one test per rule, named after the page that showed the fault.

* ``symbols.one_sign_per_peak``: two peaks of one sign class within 0.4 staff spaces are one printed sign (P010), and the overlapping sharps of a second stay two
  (Mazurkas p. 185);
* ``assembly._System._double_flats``: the halves of a double flat stand up to 1.6 staff spaces apart (P014: 1.32), with no head between them; two flats a step
  apart in height stay two;
* ``assembly._System._signs_of_a_chord`` in ``key_changes``: the signs right after a barline that stand each at the height of a head of the first chord are its
  alterations, not a key change (P009);
* the same rule in ``start_key``: a sign past the end of the shorter row of the two pentagramas that stands just before a head at its height is the alteration of the
  first note (Etudes p. 33, Mazurkas p. 29);
* ``assembly._System._uncross``: two signs given one at a time to the heads of one chord in the wrong order of height swap heads, so the signs of a second each find
  the head at their own height (P009, Mazurkas p. 115); a sign left over keeps no far head (Mazurkas p. 185).
"""

from test_omr_assembly import CLEFS, SP, head, names, page, sign, y_of
from test_omr_loop import clef_at, system_of

from aitu_backend.omr import assembly, symbols
from aitu_backend.omr.symbols import Mark

# ------------------------------------------------------------------ one sign per peak


def test_p010_two_peaks_of_one_flat_are_one_sign_and_the_next_note_keeps_its_key():
    """Etudes p. 115 (P010): the network gives the flat of a Gb two peaks 4 px apart (0.59 and 0.36). The weaker one stood at the height of the F beside the Gb, so the
    F took it and the app played E."""
    g, f = head(300, 0, 6), head(330, 0, 7)  # G4, then F4 a step lower
    flat = sign("acc_flat", 275, 0, 6)
    twin = Mark("acc_flat", 275.0, flat.y + 4.4, 0.36, 0)
    raw = CLEFS + [flat, twin]
    assert len(symbols.one_sign_per_peak(raw, SP)) == len(raw) - 1
    r, _, _ = page([g, f], marks=symbols.one_sign_per_peak(raw, SP), bars=[W_END])
    assert sorted(names(r)) == ["F4", "Gb4"]
    r, _, _ = page([head(300, 0, 6), head(330, 0, 7)], marks=raw, bars=[W_END])
    assert sorted(names(r)) == ["Fb4", "Gb4"]  # the fault, with both peaks


def test_p010_the_reader_keeps_one_sign_of_two_peaks():
    """The rule acts where the reader builds its signs from the peaks of the network (``read_symbols``)."""
    from test_omr_loop import read_symbols_of

    sym = read_symbols_of({"acc_flat": [(275.0, 120.0, 0.59), (275.0, 124.4, 0.36)], "head_black": [(300.0, 140.0, 0.9)]})
    assert [(m.cls, m.score) for m in sym.marks if m.cls.startswith("acc")] == [("acc_flat", 0.59)]


def test_p010_the_stronger_peak_stays():
    flat = Mark("acc_flat", 275.0, 120.0, 0.36, 0)
    twin = Mark("acc_flat", 275.0, 124.4, 0.59, 0)
    kept = symbols.one_sign_per_peak([flat, twin], SP)
    assert kept == [twin]


def test_mazurkas_p185_the_overlapping_sharps_of_a_second_stay_two_signs():
    """Mazurkas p. 185: the sharps of a second overlap; their three peaks stand 0.44 and 0.47 staff spaces apart. Each head of the second needs one."""
    sp = 20.27
    peaks = [Mark("acc_sharp", 831.4, 321.6, 0.50, 0), Mark("acc_sharp", 839.6, 318.0, 0.40, 0), Mark("acc_sharp", 848.1, 313.4, 0.70, 0)]
    assert len(symbols.one_sign_per_peak(peaks, sp)) == 3


def test_signs_of_two_classes_at_one_place_are_not_merged():
    a, b = Mark("acc_flat", 275.0, 120.0, 0.5, 0), Mark("acc_natural", 275.0, 123.0, 0.4, 0)
    assert len(symbols.one_sign_per_peak([a, b], SP)) == 2


# ------------------------------------------------------------------ double flats


W_END = 1398.0


def test_p014_a_double_flat_whose_halves_stand_1_32_staff_spaces_apart():
    """The Berceuse (P014): the two halves of the double flat of Abb5 stand 1.32 staff spaces apart; the old limit was 1.3, so the note played Ab5. On 136 real pages
    double flats measure 0.90 to 1.44."""
    h = head(300, 0, 3)  # C5
    marks = CLEFS + [sign("acc_flat", 250, 0, 3), sign("acc_flat", 250 + 1.32 * SP, 0, 3)]
    r, _, _ = page([h], marks=marks)
    assert names(r) == ["Cbb5"]


def test_polonaises_p16_a_double_flat_1_44_staff_spaces_wide():
    marks = CLEFS + [sign("acc_flat", 240, 0, 3), sign("acc_flat", 240 + 1.44 * SP, 0, 3)]
    r, _, _ = page([head(300, 0, 3)], marks=marks)
    assert names(r) == ["Cbb5"]


def test_two_flats_1_7_staff_spaces_apart_are_two_signs():
    """The next pair of flats at one height on the real pages stands 1.77 staff spaces apart (a key signature)."""
    s = system_of(CLEFS, [head(300, 0, 3)])
    a, b = sign("acc_flat", 230, 0, 3), sign("acc_flat", 230 + 1.7 * SP, 0, 3)
    assert [m.cls for m in s._double_flats([a, b])] == ["acc_flat", "acc_flat"]


def test_two_flats_with_a_head_between_them_are_the_signs_of_two_notes():
    hs = [head(222, 0, 3), head(262, 0, 3)]
    s = system_of(CLEFS, hs)
    a, b = sign("acc_flat", 200, 0, 3), sign("acc_flat", 200 + 1.5 * SP, 0, 3)
    assert [m.cls for m in s._double_flats([a, b])] == ["acc_flat", "acc_flat"]


def test_two_flats_of_a_chord_in_seconds_stand_a_step_apart_and_stay_two():
    s = system_of(CLEFS, [head(300, 0, 3), head(300, 0, 4)])
    a, b = sign("acc_flat", 250, 0, 4), sign("acc_flat", 250 + 1.2 * SP, 0, 3)
    assert [m.cls for m in s._double_flats([a, b])] == ["acc_flat", "acc_flat"]


# ------------------------------------------------------------------ the signs of a first chord after a barline (P009)


def p009(flat_x=541.0, start=(4, 1, 5)):
    """Three flats at the start; after the barline at 500, a chord E4 A4 Bb4 (A4 and Bb4 a second, on both sides of the stem) with a natural for E4, a natural
    for A4 and a flat for Bb4 that stands a little low, nearer in x to the A4; in the next bar an E4 that the key makes Eb4."""
    from test_omr_assembly import sign as sg

    heads = [head(560, 0, 8), head(560, 0, 5), head(584, 0, 4), head(900, 0, 8)]
    stems = [(572, 60, y_of(0, 8), [0, 1, 2], True), (912, 100, y_of(0, 8), [3], True)]
    rh = [sg("acc_flat", 60 + 20 * k, 0, s) for k, s in enumerate(start)]
    lh = [sg("acc_flat", 60 + 20 * k, 1, s) for k, s in enumerate((6, 3, 7)[:len(start)])]
    signs = [Mark("acc_natural", 505.0, y_of(0, 5), 0.9, 0), Mark("acc_natural", 520.0, y_of(0, 8), 0.9, 0), sg("acc_flat", flat_x, 0, 4.3)]
    return heads, stems, CLEFS + rh + lh + signs


def test_p009_the_signs_of_the_first_chord_after_a_barline_are_no_key_change():
    """Etudes p. 33 (P009): after a barline, a natural, a natural and a flat before the first chord were read as a key change from six flats to one, and the app drew
    the passage with one flat. Each sign stands at the height of its own head of the chord, and the chord stands 0.75 staff spaces after the last one."""
    heads, stems, marks = p009()
    r, s, _ = page(heads, stems=stems, marks=marks, bars=[500.0, 800.0, W_END])
    assert all(b.key == -3 for b in r.sheet.bars)
    assert names(r) == ["E4", "A4", "Bb4", "Eb4"]


def test_p009_the_row_is_tested_sign_by_sign_against_the_heads_of_the_chord():
    heads, _, marks = p009()
    s = system_of(marks, heads)
    row = [m for m in marks if 500 < m.x < 560]
    assert s._signs_of_a_chord(row, 0)
    assert not s._signs_of_a_chord(row + [sign("acc_flat", 530, 0, 1)], 0)  # a fourth sign with no head of its own: a key signature row


def test_a_key_change_with_room_before_the_first_note_stays_a_key_change():
    """A real key change stands 2 staff spaces or more before the first head on the real pages (30 of 30), even when a head stands at the height of a sign."""
    heads = [head(200, 0, 4), head(600, 0, 4), head(600, 0, 0)]  # the chord B4 F5 after the change: a head at the height of each sign of the right hand
    marks = CLEFS + [sign("acc_flat", 80, 0, 4), sign("acc_flat", 80, 1, 6),
                     sign("acc_natural", 520, 0, 4), sign("acc_natural", 520, 1, 6), sign("acc_sharp", 550, 0, 0), sign("acc_sharp", 550, 1, 2)]
    r, _, _ = page(heads, stems=[(612, 40, y_of(0, 4), [1, 2], True)], marks=marks, bars=[500.0, W_END])
    assert r.sheet.bars[1].key == 1


def test_a_key_change_close_to_a_note_whose_signs_do_not_all_have_a_head_stays():
    heads = [head(200, 0, 4), head(600, 0, 4)]
    marks = CLEFS + [sign("acc_flat", 520, 0, 4), sign("acc_flat", 540, 0, 1), sign("acc_flat", 560, 0, 5),
                     sign("acc_flat", 520, 1, 6), sign("acc_flat", 540, 1, 3), sign("acc_flat", 560, 1, 7)]
    r, _, _ = page(heads, marks=marks, bars=[500.0, W_END])
    assert r.sheet.bars[1].key == -3


# ------------------------------------------------------------------ the sign of a first note after a key signature


def first_note(rh_extra=True, lh_extra=False):
    """Six flats in each pentagrama; a seventh flat on the step of F4, 2 staff spaces after the sixth, stands just before the first note F4 (Etudes p. 33)."""
    from aitu_backend.omr.assembly import FLAT_STEPS

    rh = [sign("acc_flat", 60 + 20 * k, 0, s) for k, s in enumerate(FLAT_STEPS["G2"][:6])]
    lh = [sign("acc_flat", 60 + 20 * k, 1, s) for k, s in enumerate(FLAT_STEPS["F4"][:6])]
    if rh_extra:
        rh.append(sign("acc_flat", 200, 0, FLAT_STEPS["G2"][6]))
    if lh_extra:
        lh.append(sign("acc_flat", 200, 1, FLAT_STEPS["F4"][6]))
    heads = [head(225, 0, FLAT_STEPS["G2"][6]), head(225, 1, FLAT_STEPS["F4"][6]), head(400, 0, FLAT_STEPS["G2"][6])]  # F4 and F2 first: each at the height of a seventh flat
    return heads, CLEFS + rh + lh


def test_etudes_p33_the_flat_of_the_first_note_is_not_a_seventh_flat_of_the_key():
    """Etudes p. 33: the right hand reads seven flats (six, and the flat of Fb4 just after them), the left hand six. The longer row won, so the whole system had seven
    flats and every F played Fb. The left hand is the witness: the extra flat stands 1.25 staff spaces before F4, at its height."""
    heads, marks = first_note()
    r, s, _ = page(heads, marks=marks, bars=[300.0, W_END])
    assert s.key == -6
    assert names(r)[-1] == "F4"


def test_with_seven_flats_in_both_pentagramas_the_key_has_seven():
    """With no shorter row as a witness, the seventh flat stays in the key even when the first notes stand at its height."""
    heads, marks = first_note(lh_extra=True)
    _, s, _ = page(heads, marks=marks, bars=[300.0, W_END])
    assert s.key == -7


def test_mazurkas_p29_the_sharp_of_the_first_bass_note_is_no_key_of_one_sharp():
    """Mazurkas p. 29 (and pp. 37 and 142, Minor works p. 19): in C major, the sharp of the first bass note F#3 stands right after the clef, and the system was read
    in one sharp."""
    heads = [head(100, 0, 4), head(100, 1, 1), head(400, 0, 0)]
    marks = CLEFS + [sign("acc_sharp", 75, 1, 1)]
    r, s, _ = page(heads, marks=marks, bars=[300.0, W_END])
    assert s.key == 0
    assert names(r)[-1] == "F5"


def test_a_row_far_from_the_first_note_keeps_its_signs_when_the_other_row_lost_some():
    """Impromptus p. 29: one pentagrama shows one flat of six (the network missed five); the other row stands 3 staff spaces and more from the first head."""
    from aitu_backend.omr.assembly import FLAT_STEPS

    rh = [sign("acc_flat", 60 + 20 * k, 0, s) for k, s in enumerate(FLAT_STEPS["G2"][:6])]
    lh = [sign("acc_flat", 60, 1, FLAT_STEPS["F4"][0])]
    _, s, _ = page([head(300, 0, 4), head(300, 1, 2)], marks=CLEFS + rh + lh)
    assert s.key == -6


# ------------------------------------------------------------------ the signs of a second


def test_p009_the_signs_of_a_second_each_go_to_the_head_at_their_height():
    """Etudes p. 33 (P009): the flat of Bb4 stands nearer in x to the A4 of the second A4 Bb4; one sign at a time, it took the A4 and the natural of the A4 took the Bb4."""
    heads = [head(560, 0, 5), head(584, 0, 4)]
    marks = CLEFS + [Mark("acc_natural", 505.0, y_of(0, 5), 0.9, 0), sign("acc_flat", 541, 0, 4.3)]
    r, _, _ = page(heads, stems=[(572, 60, y_of(0, 5), [0, 1], True)], marks=marks)
    assert names(r) == ["A4", "Bb4"]


def test_mazurkas_p115_a_natural_and_a_sharp_before_a_second_go_to_their_own_heads():
    """Mazurkas p. 115: the natural stands further left and a little lower than the sharp, before the second D4 E4; one at a time, the sharp took the D4."""
    heads = [head(483, 0, 9), head(505, 0, 8)]  # D4, E4 (a second: E4 on the other side of the stem)
    marks = CLEFS + [Mark("acc_natural", 432.0, y_of(0, 9) - 1.5, 0.63, 0), Mark("acc_sharp", 456.0, y_of(0, 8) + 3.5, 0.85, 0)]
    r, s, _ = page(heads, stems=[(495, 60, y_of(0, 9), [0, 1], True)], marks=marks)
    assert names(r) == ["D4", "E#4"] and s.checks["signs of a chord uncrossed"] == 1


def test_mazurkas_p185_a_third_peak_of_two_sharps_does_not_take_a_far_head():
    """Mazurkas p. 185: three sharp peaks for the two overlapping sharps of a second; the third one has no head of its own, and the E5 six staff spaces to the right
    has no sign on the print."""
    sp = 20.27
    heads = [head(874, 0, 2), head(893, 0, 3), head(971, 0, 1)]
    for h, y in zip(heads, (310.9, 320.2, 300.5)):
        h.y = y
    marks = CLEFS + [Mark("acc_sharp", 831.4, 321.6, 0.50, 0), Mark("acc_sharp", 839.6, 318.0, 0.40, 0), Mark("acc_sharp", 848.1, 313.4, 0.70, 0)]
    s = system_of(marks, heads)
    s.sp = sp
    s.alterations(set())
    assert sorted(s.sign_of) == [0, 1]


def test_a_sign_with_no_head_at_its_height_stays_unused():
    heads = [head(300, 0, 4)]
    marks = CLEFS + [sign("acc_sharp", 270, 0, 4), sign("acc_sharp", 240, 0, 0)]
    r, s, _ = page(heads, marks=marks)
    assert names(r) == ["B#4"] and s.checks["sign without head"] == 1


def test_one_sign_for_one_head_when_two_signs_reach_it():
    """Two signs reach one head (a sign misread beside the right one): the nearer one at its height wins, as before."""
    heads = [head(300, 0, 4)]
    marks = CLEFS + [sign("acc_sharp", 275, 0, 4), sign("acc_flat", 245, 0, 4)]
    r, _, _ = page(heads, marks=marks)
    assert names(r) == ["B#4"]


def test_a_sign_goes_to_the_head_at_its_height_before_a_nearer_head_a_step_away():
    """The assignment keeps the order of the old one: a head at the height of the sign first (0.4 staff spaces), then the nearest."""
    heads = [head(300, 0, 4), head(335, 0, 5)]
    marks = CLEFS + [sign("acc_sharp", 280, 0, 5)]
    r, _, _ = page(heads, marks=marks)
    assert sorted(names(r)) == ["A#4", "B4"]
