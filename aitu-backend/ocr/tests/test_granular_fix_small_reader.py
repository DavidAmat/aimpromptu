"""3B.4.10 the reader switch ``ADORNO_OWN_COLUMN`` (``lab/granular/reader/read.py``): a nota de adorno that overlaps a head of another pentagrama keeps a column of its own,
after the note's column, when that note is slow (figure below ``ADORNO_OWN_FIGURE``). Off by default: the reading is the one of before. Small hand-built scenes (no image, no model)."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lab.granular.reader import read as R  # noqa: E402
from test_granular_reader_read import SB, lines  # noqa: E402


@pytest.fixture(autouse=True)
def _restore():
    old = (R.ADORNO_OWN_COLUMN, R.ADORNO_OWN_FIGURE)
    yield
    R.ADORNO_OWN_COLUMN, R.ADORNO_OWN_FIGURE = old


def grace_over(figure_of_note: int) -> SB:
    """a nota de adorno (treble, F5 sixteenth) on the vertical line of a note of the bass of the given figure"""
    sb = SB()
    g = sb.head(300, 8, small=True)
    sb.adorno("figura", [([g], True, 16)], slash=False)
    sb.fig([sb.head(300 + 2, 4, pent=1)], figure_of_note, up=True)
    sb.fig([sb.head(700, 8)], 4, up=True)  # the note the adorno ornaments, further right
    return sb


def test_switch_is_off_by_default():
    assert R.ADORNO_OWN_COLUMN is False


def test_off_the_adorno_joins_the_column_of_the_note():
    sb = grace_over(4)
    assert lines(sb) == ["U: F5:16 up gr L: D3:4 up", "U: F5:4 up"]


def test_on_a_slow_note_the_adorno_has_a_column_of_its_own_after_the_note():
    sb = grace_over(4)
    R.ADORNO_OWN_COLUMN = True
    assert lines(sb) == ["L: D3:4 up", "U: F5:16 up gr", "U: F5:4 up"]


def test_on_a_fast_note_the_column_stays_shared():
    sb = grace_over(16)
    off = lines(sb)
    R.ADORNO_OWN_COLUMN = True
    assert lines(sb) == off
    assert off[0] == "U: F5:16 up gr L: D3:16 up"


def test_the_figure_threshold_is_a_module_value():
    sb = grace_over(8)
    R.ADORNO_OWN_COLUMN = True
    assert lines(sb)[0] == "L: D3:8 up"
    R.ADORNO_OWN_FIGURE = 8
    assert lines(sb)[0] == "U: F5:16 up gr L: D3:8 up"


def test_switch_on_changes_nothing_without_an_adorno_over_another_pentagrama():
    sb = SB()
    sb.fig([sb.head(300, 4)], 4, up=True)
    sb.fig([sb.head(300, 4, pent=1)], 4, up=True)
    sb.fig([sb.head(600, 6)], 8, up=True)
    off = lines(sb)
    R.ADORNO_OWN_COLUMN = True
    assert lines(sb) == off


def test_a_slow_note_of_the_same_pentagrama_is_not_touched():
    sb = SB()
    g = sb.head(300 + 3, 8, small=True)
    sb.adorno("figura", [([g], True, 8)])
    sb.fig([sb.head(300, 4)], 4, up=True)
    off = lines(sb)
    R.ADORNO_OWN_COLUMN = True
    assert lines(sb) == off
