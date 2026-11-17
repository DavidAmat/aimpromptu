"""Plan 02 phase 9, the regression set at every print size: the two rules that a drop at one size showed, on small drawn pages (the style of ``test_omr_loop``)."""

from aitu_backend.omr import symbols
from aitu_backend.omr.symbols import Mark, Stem
from test_omr_assembly import CLEFS, SP, head, page, y_of
from test_omr_loop import ledger_page


def test_regression_00027_a_beam_on_a_ledger_line_takes_its_own_ink_and_not_the_digit_under_it():
    """A 7 under a septuplet stands in the band of the beam that the removal of the ledger lines cleared, apart from it: its flat top was counted as one more beam."""
    ps = ledger_page()
    ps.no_lines[211:215, 214:228] = 0  # the top of the digit, half a staff space under the beam, not touching it
    ps.no_lines[215:226, 222:226] = 0
    got = symbols.beams_on_ledgers([], [Stem(200.0, 200.0, 300.0), Stem(240.0, 200.0, 300.0)], ps, SP)
    assert got[200, 220] and got[198, 230]
    assert not got[212, 220] and not got[220, 224]


def test_regression_00027_a_beam_on_a_ledger_line_keeps_ink_that_touches_it():
    ps = ledger_page()
    ps.no_lines[203:208, 205:235] = 0  # a second beam printed against the first one
    got = symbols.beams_on_ledgers([], [Stem(200.0, 200.0, 300.0), Stem(240.0, 200.0, 300.0)], ps, SP)
    assert got[206, 220]


def chord_with_a_dot(dot_x, dot_y, digit=None):
    heads = [head(300, 0, 5), head(500, 0, 5)]
    stems = [(312, 40, y_of(0, 5), [0], True), (512, 40, y_of(0, 5), [1], True)]
    marks = CLEFS + [Mark("dot", dot_x, dot_y, 0.34, 0)] + ([Mark("tuplet_number", *digit, 0.9, 0)] if digit else [])
    r, _, _ = page(heads, stems=stems, marks=marks)
    return [n.dots for n in sorted(r.sheet.notes, key=lambda n: n.time)]


def test_regression_00057_the_end_of_a_digit_beside_a_chord_is_no_dot_of_it():
    """The round end of a 3 that hangs from the triplet of the other hand, where the dot of the chord would stand: the chord became a dotted corchea and broke the vote of the bar."""
    assert chord_with_a_dot(325.0, y_of(0, 5), digit=(333.0, y_of(0, 5) - 9)) == [0, 0]


def test_regression_00057_a_dot_with_a_digit_further_off_stays_a_dot():
    assert chord_with_a_dot(325.0, y_of(0, 5), digit=(345.0, y_of(0, 5) - 30)) == [1, 0]
    assert chord_with_a_dot(325.0, y_of(0, 5)) == [1, 0]
