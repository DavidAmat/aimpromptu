"""Text is not a note (plan 02b, phase 5c): a head that its ledger lines do not prove, inside a box of text, is a letter (Mazurkas p. 22, the "o" of
"poco rall."; Polonaises p. 26, the "a" of "accel."; Nocturnes p. 26, the note of a metronome mark). The words are drawn with Pillow's own font and
read by the real text detector (``omr.textboxes``)."""

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

from aitu_backend.omr import symbols, textboxes
from aitu_backend.omr.staffs import PageStaffs

SPACE = 20.0
TOP = 400.0  # the top line of the pentagrama; a step is half a staff space, so step -11 stands 110 px above it

needs_detector = pytest.mark.skipif(textboxes.detector() is None, reason="no text detector model")


class FakeStaff:
    def __init__(self, top, x0=50.0, x1=1150.0):
        self.top, self.bottom, self.x0, self.x1, self.space = top, top + 80.0, x0, x1, SPACE

    def y(self, line, x):
        return self.top + line * SPACE


def page(word="poco rall.", x=300, y=270):
    """A page without staff lines (``no_lines``) holding one word at (x, y), and its text mask; returns the staffs, the mask and the box of
    every letter, so that a test can put a head on one of them."""
    img = Image.new("L", (1200, 800), 255)
    d = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=34)
    d.text((x, y), word, fill=0, font=font)
    letters, cx = [], x
    for ch in word:
        b = d.textbbox((cx, y), ch, font=font)
        letters.append(b)
        cx += d.textlength(ch, font=font)
    ps = PageStaffs((800, 1200), SPACE, 3.0, pentagramas=[FakeStaff(TOP)])
    ps.no_lines = np.asarray(img).copy()
    ink = ps.no_lines < 128
    return ps, ink.copy(), letters


def head_on(letter, step=-11, stems=()):
    x0, y0, x1, y1 = letter
    return symbols.Head((x0 + x1) / 2, (y0 + y1) / 2, "half", False, 0.5, 0, step, list(stems))


def unpaint(text, letter):
    """The network paints a letter it takes for a head as head, not text."""
    x0, y0, x1, y1 = letter
    text[int(y0):int(y1) + 1, int(x0):int(x1) + 1] = False


@needs_detector
def test_mazurkas_022_the_o_of_poco_is_no_note():
    ps, text, letters = page()
    h = head_on(letters[3])  # the last "o" of "poco", 5 ledger lines above the pentagrama, none printed
    unpaint(text, letters[3])
    assert symbols.heads_in_text([h], ps, text) == 1
    assert h.loose and h.text


@needs_detector
def test_nocturnes_026_a_head_with_a_stem_in_a_word_is_no_note_either():
    ps, text, letters = page("to ( o = 40")
    h = head_on(letters[5], step=-10, stems=[0])  # the note of a metronome mark has a stem
    unpaint(text, letters[5])
    assert symbols.heads_in_text([h], ps, text) == 1


@needs_detector
def test_a_box_the_network_does_not_paint_as_text_keeps_its_head():
    ps, text, letters = page("bo")  # a flat and a hollow head read as the word "bo" by the detector
    text[:] = False
    h = head_on(letters[1])
    assert symbols.heads_in_text([h], ps, text) == 0
    assert not h.loose


@needs_detector
def test_a_head_with_its_ledger_lines_stays_inside_a_word_box():
    ps, text, letters = page()
    h = head_on(letters[3])
    unpaint(text, letters[3])
    for i in range(1, 6):  # the 5 ledger lines between the head and the pentagrama, in the ink (under the "ff" of a real page)
        y = int(TOP - i * SPACE)
        ps.no_lines[y - 1:y + 2, int(h.x - 16):int(h.x + 17)] = 0
    assert symbols.heads_in_text([h], ps, text) == 0
    assert not h.loose


@needs_detector
def test_a_head_on_its_pentagrama_is_never_looked_at():
    ps, text, letters = page()
    h = head_on(letters[3], step=4)
    unpaint(text, letters[3])
    assert symbols.heads_in_text([h], ps, text) == 0


def test_the_ledger_lines_in_the_ink_are_counted_in_order_from_the_pentagrama():
    ps, _, _ = page("")
    h = symbols.Head(600.0, TOP - 110.0, "black", False, 0.9, 0, -11)
    for i in (1, 2, 4, 5):  # the third place is empty
        y = int(TOP - i * SPACE)
        ps.no_lines[y - 1:y + 2, 584:617] = 0
    lines = ps.no_lines < 128
    assert symbols.ledgers_needed(-11) == (-1, 5)
    assert symbols.ledgers_needed(13) == (1, 2)
    assert symbols.ledgers_needed(3) == (0, 0)
    assert symbols.ledgers_in_ink(ps, lines, h, -1, 5) == 2


def test_with_no_detector_no_head_changes(monkeypatch):
    ps, text, letters = page()
    h = head_on(letters[3])
    monkeypatch.setattr(textboxes, "detector", lambda: None)
    assert symbols.heads_in_text([h], ps, text) == 0
    assert not h.loose
