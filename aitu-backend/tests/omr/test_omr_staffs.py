"""Pentagrama lines (plan 02, phase 6): small drawn pages with known lines, and one rendered synthetic sample."""

from __future__ import annotations

import numpy as np
import pytest

from aitu_backend.omr import staffs

S = 20  # staff space of the drawn pages, px
T = 3  # line thickness, px


def page(h: int = 700, w: int = 1400) -> np.ndarray:
    return np.full((h, w), 255, dtype=np.uint8)


def lines(g: np.ndarray, top: float, x0: int = 60, x1: int = 1340, gap: float = S, tilt: float = 0.0) -> list[float]:
    """Draw five lines; returns their y at x0."""
    xs = np.arange(x0, x1)
    for k in range(5):
        y = top + k * gap + tilt * (xs - x0)
        for t in range(T):
            g[np.round(y).astype(int) + t - T // 2, xs] = 0
    return [top + k * gap + 0.5 for k in range(5)]


def head(g: np.ndarray, x: int, y: float) -> None:
    yy, xx = np.mgrid[0:g.shape[0], 0:g.shape[1]]
    g[((xx - x) / (0.65 * S)) ** 2 + ((yy - y) / (0.5 * S)) ** 2 <= 1] = 0


def ledger(g: np.ndarray, x: int, y: float) -> None:
    g[int(y) - 1:int(y) + 2, x - 20:x + 20] = 0


def system(g: np.ndarray, top: float, **kw) -> list[list[float]]:
    a = lines(g, top, **kw)
    b = lines(g, top + 8 * S + 4 * S, **kw)  # 8 staff spaces between the two pentagramas
    g[int(top):int(top + 16 * S), kw.get("x0", 60):kw.get("x0", 60) + 2] = 0  # the barline that joins them
    return [a, b]


def test_sizes_are_measured() -> None:
    g = page()
    system(g, 100)
    r = staffs.find_staffs(g)
    assert r.space == pytest.approx(S, abs=0.5)
    assert r.thickness == pytest.approx(T, abs=0.6)


def test_two_pentagramas_are_one_system() -> None:
    g = page()
    want = system(g, 100)
    r = staffs.find_staffs(g)
    assert [len(y.staffs) for y in r.systems] == [2]
    for p, ys in zip(r.pentagramas, want):
        for k in range(5):
            assert p.y(k, 700) == pytest.approx(ys[k], abs=0.4)


def test_nothing_is_found_on_a_blank_page() -> None:
    r = staffs.find_staffs(page())
    assert r.pentagramas == [] and r.flags


def test_lines_follow_a_tilt() -> None:
    g = page(900)
    want = system(g, 150, tilt=0.012)  # 0.7 degrees: 15 px over the page
    r = staffs.find_staffs(g)
    p = r.pentagramas[0]
    assert p.y(0, 60) == pytest.approx(want[0][0], abs=0.8)
    assert p.y(0, 1300) == pytest.approx(want[0][0] + 0.012 * 1240, abs=0.8)


def test_a_line_under_a_beam_is_predicted() -> None:
    g = page()
    want = system(g, 100)
    g[int(want[0][1]) - 6:int(want[0][1]) + 6, 400:800] = 0  # a thick beam over the second line
    r = staffs.find_staffs(g)
    assert r.pentagramas[0].y(1, 600) == pytest.approx(want[0][1], abs=0.8)


def test_ledger_lines_do_not_replace_the_pentagrama() -> None:
    """Variations p. 9: three ledger lines over a long run, with thick beams over the lower lines."""
    g = page(800)
    want = system(g, 200)
    top = want[0]
    g[int(top[2]) - 4:int(top[4]) + 5, 300:1100] = 0  # beams hide the three lower lines of the run
    for x in range(300, 1100, 30):
        for n in (1, 2, 3):
            g[int(top[0] - n * S) - 1:int(top[0] - n * S) + 2, x - 12:x + 12] = 0
    r = staffs.find_staffs(g)
    assert r.pentagramas[0].y(0, 700) == pytest.approx(top[0], abs=1.5)
    assert len(r.pentagramas) == 2


def test_a_short_pentagrama_with_a_blank_gap_is_split() -> None:
    g = page()
    lines(g, 100, x0=60, x1=600)
    lines(g, 100, x0=800, x1=1340)
    r = staffs.find_staffs(g)
    assert len(r.pentagramas) == 2
    assert r.pentagramas[0].x1 < 620 and r.pentagramas[1].x0 > 780


def test_broken_lines_stay_one_pentagrama() -> None:
    """Mazurkas p. 15: faint lines become dashes on a 1-bit scan, with notes over them."""
    g = page()
    system(g, 100)
    for x in range(900, 1340, 16):
        g[:, x:x + 10] = 255
    for x in range(900, 1340, 60):
        head(g, x, 160)
    r = staffs.find_staffs(g)
    assert [len(y.staffs) for y in r.systems] == [2]


def test_a_small_pentagrama_is_marked_and_stays_out_of_the_systems() -> None:
    g = page(900)
    want = system(g, 300)
    lines(g, 120, x0=300, x1=900, gap=14.7)
    r = staffs.find_staffs(g)
    small = [p for p in r.pentagramas if p.small]
    assert len(small) == 1 and small[0].space == pytest.approx(14.7, abs=0.5)
    assert sorted(len(y.staffs) for y in r.systems) == [1, 2]
    assert r.pentagramas[1].y(0, 700) == pytest.approx(want[0][0], abs=0.8)


def test_removal_keeps_a_head_on_a_line_and_clears_the_rest() -> None:
    g = page()
    want = system(g, 100)
    head(g, 500, want[0][2])
    r = staffs.find_staffs(g)
    clean = r.no_lines
    assert clean[int(want[0][2]), 500] < 128  # the head stays
    assert clean[int(want[0][2]), 800] > 200  # the line is gone
    assert (clean[int(want[0][2]) - 12:int(want[0][2]) + 12, 480:520] < 128).sum() > 200


def test_a_sharp_bar_that_crosses_a_line_stays() -> None:
    g = page()
    want = system(g, 100)
    y = int(want[0][2])
    for i, x in enumerate(range(500, 530)):  # a thick slanted stroke over the line
        g[y - 4 - i // 6:y + 5 - i // 6, x] = 0
    r = staffs.find_staffs(g)
    assert (r.no_lines[y - 8:y + 6, 500:530] < 128).mean() > 0.3


def test_ledger_lines_are_found_and_counted() -> None:
    g = page(900)
    want = system(g, 300)
    top = want[0][0]
    for n in (1, 2):
        ledger(g, 500, top - n * S)
    head(g, 500, top - 2 * S)
    r = staffs.find_staffs(g)
    above = sorted(x.number for x in r.ledgers if x.staff == 0 and x.number < 0)
    assert above == [-2, -1]
    assert (r.no_ledgers[int(top - S) - 1:int(top - S) + 2, 482:488] < 128).sum() == 0  # the stub is cleared


def test_steps_count_the_ledger_lines_when_they_are_wider() -> None:
    """P013: ledger lines 1.2 gaps apart. The third one is step 14; the grid alone says 15."""
    g = page(900)
    want = system(g, 150)
    bottom = want[0][4]
    ys = [bottom + 1.2 * S * n for n in (1, 2, 3)]
    for y in ys:
        ledger(g, 500, y)
    head(g, 500, ys[2])
    r = staffs.find_staffs(g)
    assert round(r.pentagramas[0].step(500, ys[2])) == 15
    assert round(r.step(0, 500, ys[2])) == 14


def test_a_ladder_of_ledger_lines_is_not_a_pentagrama() -> None:
    g = page(h=900)
    system(g, 400)
    for x in range(500, 800, 50):  # short ledger lines every staff space, up to a head on top of each stack
        for n in range(1, 16):
            ledger(g, x, 400 - n * S)
        head(g, x, 400 - 15 * S)
    r = staffs.find_staffs(g)
    assert len(r.pentagramas) == 2


def test_a_stack_of_ledger_lines_can_pass_the_middle() -> None:
    g = page()
    system(g, 100)
    bottom_top = 100 + 12 * S
    for n in range(1, 6):  # five of the seven lines that fit between the pentagramas: past the middle
        ledger(g, 700, bottom_top - n * S)
    head(g, 700, bottom_top - 5 * S)
    r = staffs.find_staffs(g)
    assert sorted(y.number for y in r.ledgers if y.staff == 1) == [-5, -4, -3, -2, -1]


def test_a_line_just_past_the_last_head_is_not_a_ledger_line() -> None:
    g = page()
    system(g, 200)
    ledger(g, 700, 200 - S)
    head(g, 700, 200 - S)
    ledger(g, 700, 200 - 2 * S)  # a piece of a slur one gap further out, with the head on its inner side
    r = staffs.find_staffs(g)
    assert [y.number for y in r.ledgers] == [-1]


def test_a_ragged_beam_is_not_a_long_ledger_line() -> None:
    g = page()
    system(g, 200)
    y = 200 - S
    g[y - 5:y + 4, 500:800] = 0  # a beam whose thickness in a scan sits on the limit: thin in some columns, tall in others
    g[y - 8:y - 5, 500:800:2] = 0
    r = staffs.find_staffs(g)
    assert not r.ledgers


def test_a_long_straight_line_with_one_head_is_not_a_ledger_line() -> None:
    g = page()
    system(g, 200)
    y = 200 - S
    g[y - 1:y + 2, 500:800] = 0  # the arm of a hairpin
    head(g, 790, y)
    r = staffs.find_staffs(g)
    assert not r.ledgers


def test_touching_ledger_lines_under_a_run_of_heads_are_kept() -> None:
    g = page()
    system(g, 200)
    y = 200 - S
    g[y - 1:y + 2, 500:680] = 0
    for x in range(515, 680, 30):
        head(g, x, y)
    r = staffs.find_staffs(g)
    assert [L.number for L in r.ledgers] == [-1]


def test_steps_on_the_lines_and_spaces() -> None:
    g = page()
    want = system(g, 100)
    p = staffs.find_staffs(g).pentagramas[0]
    assert p.step(700, want[0][0]) == pytest.approx(0, abs=0.1)
    assert p.step(700, want[0][4]) == pytest.approx(8, abs=0.1)
    assert p.step(700, (want[0][1] + want[0][2]) / 2) == pytest.approx(3, abs=0.1)
    assert p.step(700, want[0][0] - S) == pytest.approx(-2, abs=0.1)


def test_a_head_past_the_last_ledger_line_is_in_the_next_space():
    g = page()
    lines(g, 100)
    ps = staffs.find_staffs(g, images=False)
    ps.ledgers = [staffs.Ledger(0, -1, 300, 340, 78.0), staffs.Ledger(0, -2, 300, 340, 57.0)]
    assert ps.stack(0, 320, -1) == 2
    assert ps.head_step(0, 320, 57.0 - 15) == -5  # measured 1.5 steps out: there is no next line, so it is the next space
    assert ps.head_step(0, 320, 57.0) == -4
    assert ps.head_step(0, 320, 57.0 - 40) == -8  # far past: a line was not found, the measure stands
