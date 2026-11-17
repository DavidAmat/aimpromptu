"""The held-out passage H016 (plan 02b, final measure; the user, 2026-11-16): a run of small corcheas on its own beam, under a held note, with two or
more of its notes, and a third of them, on the vertical lines of the other hand, is music played in time, even when the bar adds up without it. Its
notes take the times of those lines and share the time between them; the big notes keep their times. A run that meets one line by chance stays
decoration notes (synthetic test7-00269). Small drawn fixtures in the style of ``test_omr_small``."""

from fractions import Fraction as F

from aitu_backend.omr import rhythm
from aitu_backend.omr.assembly import Chord
from test_omr_assembly import SP, head


def bar_with_run(left: str, run: bool = True):
    """3/4: the right hand plays a negra at beat 1 and a blanca at beat 2; the left hand two negras at x 100 and 300, then beat 3 as ``left``: "negra"
    (one negra at x 500) or "semis" (four semicorcheas on one beam, 44 px apart from x 500). With ``run``, 8 small corcheas on one beam of their own
    in the right hand, 22 px apart from x 500."""
    heads = [head(100, 0, 0), head(300, 0, -4, kind="half"), head(100, 1, 4), head(300, 1, 4)]
    chords = [Chord([0], 1, 100.0, 0, True, bar=0), Chord([1], 1, 300.0, 1, True, bar=0),
              Chord([2], 2, 100.0, 2, False, bar=0), Chord([3], 2, 300.0, 3, False, bar=0)]
    chords[1].figure = 2
    chords[1].hollow = 2
    xs = [500.0] if left == "negra" else [500.0 + 44 * k for k in range(4)]
    for x in xs:
        heads.append(head(x, 1, 4))
        chords.append(Chord([len(heads) - 1], 2, x, len(chords), False, bar=0))
        if left == "semis":
            chords[-1].figure, chords[-1].level, chords[-1].beam = 16, 2, 3
    small = []
    for k in range(8 if run else 0):
        h = head(500 + 22 * k, 0, 1 + k % 3, small=True, width=0.8)
        h.size = 0.8
        heads.append(h)
        c = Chord([len(heads) - 1], 1, h.x, len(chords), True, level=1, figure=8, small=True, beam=7, bar=0)
        chords.append(c)
        small.append(c)
    return heads, chords, small


def solve(heads, chords):
    return rhythm.solve(chords, [], heads, [], SP, F(3), [], 1300.0, fixed=True)


def test_h016_a_run_on_the_lines_of_the_other_hand_is_played_in_time():
    heads, chords, run = bar_with_run("semis")
    solve(heads, chords)
    assert all(c.run and not c.grace for c in run)  # in time; it keeps its size (``assembly`` writes ``Note.print_small``)
    assert [c.time for c in run] == [2 + F(k, 8) for k in range(8)]  # on the semicorcheas at 2, 2 1/4, 2 1/2, 2 3/4; the others between them


def test_small_notes_never_move_the_big_notes():
    heads, chords, _ = bar_with_run("semis")
    solve(heads, chords)
    with_run = [(c.x, c.hand, c.time) for c in chords if not c.small]
    heads, chords, _ = bar_with_run("semis", run=False)
    solve(heads, chords)
    assert with_run == [(c.x, c.hand, c.time) for c in chords]


def test_a_run_on_one_line_by_chance_stays_decoration_notes():
    heads, chords, run = bar_with_run("negra")
    solve(heads, chords)
    assert not any(c.run for c in run)
