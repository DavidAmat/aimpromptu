"""The context zone (``aitu_ocr.segment.context``) on made-up líneas: armaduras of 0 to 7 sharps and flats in treble and
bass clefs, with and without a time signature, a first note with its own alteración close to the armadura, the
armadura of the línea before deciding between the two hands, a línea of one pentagrama, and a clef cut by the edge of
a scan. Líneas are drawn with OpenCV at 12 px per staff space (lines 2 px)."""

from __future__ import annotations

import cv2
import numpy as np
import pytest

from aitu_ocr.segment import context as ctx
from aitu_ocr.segment.staffs import Pentagrama

S = 12  # staff space, px
T = 2  # line thickness, px
W, H = 900, 400
TOP_UP, TOP_LOW = 80, 230  # top lines of the two hands
X_START = 60  # the start of the lines (the system line)

# staff steps from the top line of each sign of an armadura (treble; bass clef two steps lower)
SHARPS = (0, 3, -1, 2, 5, 1, 4)
FLATS = (4, 1, 5, 2, 6, 3, 7)
PITCH = 1.25  # staff spaces from one sign to the next


class Linea:
    """A línea of one or two pentagramas, drawn left to right; ``x`` is the pen (px)."""

    def __init__(self, tops: tuple[int, ...] = (TOP_UP, TOP_LOW), x_start: int = X_START):
        self.img = np.full((H, W), 255, np.uint8)
        self.tops = tops
        self.x_start = x_start
        for top in tops:
            for k in range(5):
                self.img[top + k * S:top + k * S + T, max(0, x_start):W - 20] = 0
        if len(tops) > 1:  # the system line
            self.img[tops[0]:tops[-1] + 4 * S + T, max(0, x_start):max(0, x_start) + 3] = 0

    def y(self, top: int, step: float) -> int:
        """Row of a staff step (0 = top line, 1 = first space, ...) of the pentagrama at ``top``."""
        return int(round(top + step * S / 2 + T / 2))

    def treble(self, top: int, x: float) -> float:
        """A treble clef from x (px); returns its right end."""
        cx = int(x + 1.3 * S)
        cv2.line(self.img, (cx, int(top - 2.0 * S)), (cx, int(top + 5.6 * S)), 0, 3)
        cv2.ellipse(self.img, (cx, int(top + 2.7 * S)), (int(1.1 * S), int(1.1 * S)), 0, 0, 360, 0, 3)
        cv2.ellipse(self.img, (int(cx + 0.4 * S), int(top - 1.2 * S)), (int(0.5 * S), int(0.8 * S)), 0, 90, 270, 0, 3)
        cv2.circle(self.img, (int(cx - 0.5 * S), int(top + 5.4 * S)), int(0.35 * S), 0, -1)
        return x + 2.6 * S

    def bass(self, top: int, x: float) -> float:
        """A bass clef with its two dots; returns its right end."""
        cx = int(x + 1.0 * S)
        cv2.ellipse(self.img, (cx, int(top + 1.1 * S)), (int(0.9 * S), int(0.9 * S)), 0, 180, 400, 0, 3)
        cv2.line(self.img, (int(cx + 0.8 * S), int(top + 1.5 * S)), (int(x + 0.1 * S), int(top + 3.3 * S)), 0, 3)
        cv2.circle(self.img, (int(x + 0.35 * S), int(top + 1.0 * S)), int(0.3 * S), 0, -1)
        for dy in (0.5, 1.5):
            cv2.circle(self.img, (int(x + 2.4 * S), int(top + dy * S)), int(0.17 * S), 0, -1)
        return x + 2.6 * S

    def sharp(self, top: int, x: float, step: float) -> float:
        yc = self.y(top, step)
        for dx, dy in ((0.25, 0.1), (0.7, -0.1)):
            xx = int(x + dx * S)
            cv2.line(self.img, (xx, int(yc - 1.3 * S + dy * S)), (xx, int(yc + 1.3 * S + dy * S)), 0, 2)
        for dy in (-0.4, 0.4):
            cv2.line(self.img, (int(x), int(yc + dy * S + 0.15 * S)), (int(x + 0.95 * S), int(yc + dy * S - 0.15 * S)),
                     0, 3)
        return x + 0.95 * S

    def flat(self, top: int, x: float, step: float) -> float:
        yc = self.y(top, step)
        xs = int(x + 1)
        cv2.line(self.img, (xs, int(yc - 1.7 * S)), (xs, int(yc + 0.45 * S)), 0, 2)
        cv2.ellipse(self.img, (int(x + 0.38 * S), int(yc + 0.08 * S)), (int(0.34 * S), int(0.32 * S)), -30, 0, 360, 0,
                    3)
        return x + 0.75 * S

    def armadura(self, top: int, x: float, n: int, clef: str, gap: float = 0.8) -> float:
        """``n`` sharps (> 0) or flats (< 0) after x; returns the right end of the last."""
        shift = 2 if clef == "bass" else 0
        steps = SHARPS if n > 0 else FLATS
        end = x
        for k in range(abs(n)):
            xk = x + gap * S + k * PITCH * S
            end = (self.sharp if n > 0 else self.flat)(top, xk, steps[k] + shift)
        return end

    def time(self, top: int, x: float, sig: str = "34") -> float:
        """Two stacked digits (``sig`` = "34") or a common time C (``sig`` = "C"); returns the right end."""
        if sig == "C":
            cv2.ellipse(self.img, (int(x + 0.9 * S), int(top + 2.0 * S)), (int(0.8 * S), int(1.0 * S)), 0, 40, 320, 0,
                        4)
            return x + 1.7 * S
        scale = cv2.getFontScaleFromHeight(cv2.FONT_HERSHEY_SIMPLEX, int(1.9 * S), 3)
        w = 0
        for d, base in zip(sig, (2.0, 4.0)):
            (tw, _), _ = cv2.getTextSize(d, cv2.FONT_HERSHEY_SIMPLEX, scale, 3)
            cv2.putText(self.img, d, (int(x), int(top + base * S)), cv2.FONT_HERSHEY_SIMPLEX, scale, 0, 3)
            w = max(w, tw)
        return x + w

    def note(self, top: int, x: float, step: float) -> float:
        """A quarter note (head and stem up) whose head starts at x."""
        yc = self.y(top, step)
        cv2.ellipse(self.img, (int(x + 0.6 * S), yc), (int(0.6 * S), int(0.42 * S)), -20, 0, 360, 0, -1)
        cv2.line(self.img, (int(x + 1.15 * S), yc), (int(x + 1.15 * S), int(yc - 3.5 * S)), 0, 2)
        return x

    def pentagramas(self) -> list[Pentagrama]:
        out = []
        for top in self.tops:
            ys = np.array([[top + k * S + T / 2] * 2 for k in range(5)], float)
            out.append(Pentagrama(np.array([0.0, float(W)]), ys, float(max(0, self.x_start)), float(W - 20), float(S),
                                  float(T)))
        return out

    def analyse(self, prior: int | None = None) -> ctx.Context:
        ink_t = np.ascontiguousarray((self.img < 128).T)
        ps = self.pentagramas()
        return ctx.analyse(ink_t, ps, float(max(0, self.x_start)), ps, prior)


def _draw(n: int, sig: str | None = None, first_acc: bool = False,
          clefs: tuple[str, ...] = ("treble", "bass")) -> tuple[Linea, float, float]:
    """A línea with armadura ``n`` in both hands (aligned), maybe a time signature and a first note. Returns the línea,
    the right end of the context (px) and the left end of the first thing after it (px)."""
    ln = Linea(tops=(TOP_UP, TOP_LOW)[:len(clefs)])
    ends = [getattr(ln, c)(top, X_START + 0.8 * S) for c, top in zip(clefs, ln.tops)]
    x = max(ends)
    last = max(ln.armadura(top, x, n, c) for c, top in zip(clefs, ln.tops)) if n else x
    if sig:
        last = max(ln.time(top, last + 0.9 * S, sig) for top in ln.tops)
    first = last + 1.6 * S
    for c, top in zip(clefs, ln.tops):
        xn = first
        if first_acc:  # the accidental of the first note, at the next place of the armadura, close to its head
            shift = 2 if c == "bass" else 0
            k = abs(n)
            step = (SHARPS if n >= 0 else FLATS)[k] + shift
            xn = (ln.sharp if n >= 0 else ln.flat)(top, first, step) + 0.12 * S
            ln.note(top, xn, step)
        else:
            ln.note(top, xn, 4 + (2 if c == "bass" else 0))
    return ln, last, first


@pytest.mark.parametrize("n", [0, 1, 2, 3, 4, 5, 6, 7, -1, -2, -3, -4, -5, -6, -7])
@pytest.mark.parametrize("sig", [None, "34"])
def test_armadura_both_hands(n: int, sig: str | None) -> None:
    ln, last, first = _draw(n, sig)
    c = ln.analyse()
    assert c.found and c.clefs == ["treble", "bass"]
    assert c.key == n
    assert c.time == (sig is not None)
    assert last <= c.end <= first, (last, c.end, first)


@pytest.mark.parametrize("n", [3, -4])
def test_common_time(n: int) -> None:
    ln, last, first = _draw(n, "C")
    c = ln.analyse()
    assert c.key == n and c.time
    assert last <= c.end <= first


@pytest.mark.parametrize("n", [0, 1, 2, -1, -2, -3])
def test_first_note_alteracion_is_not_armadura(n: int) -> None:
    """The first note of each hand has its own sharp or flat at the next place of the armadura, close to its head."""
    ln, _, first = _draw(n, first_acc=True)
    c = ln.analyse()
    assert c.key == n
    assert c.end <= first, (c.end, first)


def test_prior_decides_between_hands() -> None:
    """One hand shows three flats, the other two (the third is not printed): the línea before decides."""
    ln = Linea()
    x = max(ln.treble(TOP_UP, X_START + 0.8 * S), ln.bass(TOP_LOW, X_START + 0.8 * S))
    ln.armadura(TOP_UP, x, -3, "treble")
    ln.armadura(TOP_LOW, x, -2, "bass")
    ln.note(TOP_UP, x + 6 * S, 4)
    ln.note(TOP_LOW, x + 6 * S, 6)
    assert ln.analyse().key == -2
    assert ln.analyse(prior=-3).key == -3


def test_context_end_uses_the_linea_before() -> None:
    """``context_end`` keeps the armadura of the línea before on the same page (calls top to bottom)."""
    ctx.reset()
    ln = Linea()
    x = max(ln.treble(TOP_UP, X_START + 0.8 * S), ln.bass(TOP_LOW, X_START + 0.8 * S))
    last = max(ln.armadura(TOP_UP, x, 4, "treble"), ln.armadura(TOP_LOW, x, 4, "bass"))
    ink_t = np.ascontiguousarray((ln.img < 128).T)
    ps = ln.pentagramas()
    end = ctx.context_end(ink_t, ps, float(X_START), ps)
    assert end >= last
    assert ctx._prior(ink_t) == 4
    assert ctx._prior(np.zeros((3, 3), bool)) is None  # another page starts with no prior


def test_single_pentagrama() -> None:
    ln, last, first = _draw(-3, "34", clefs=("treble",))
    c = ln.analyse()
    assert c.key == -3 and c.time
    assert last <= c.end <= first


def test_clef_cut_by_the_scan_edge() -> None:
    """The scan cut the left part of the clef: the zone still holds what is left of it and the armadura."""
    ln = Linea(x_start=0)
    x = max(ln.treble(TOP_UP, -1.0 * S), ln.bass(TOP_LOW, -1.2 * S))
    last = max(ln.armadura(TOP_UP, x, 2, "treble"), ln.armadura(TOP_LOW, x, 2, "bass"))
    ln.note(TOP_UP, last + 1.6 * S, 4)
    ln.note(TOP_LOW, last + 1.6 * S, 6)
    c = ln.analyse()
    assert c.found
    assert c.key == 2
    assert last <= c.end <= last + 1.6 * S


def test_no_clef_gives_a_small_zone() -> None:
    ln = Linea()
    c = ln.analyse()
    assert not c.found
    assert c.end == pytest.approx(X_START + ctx.FALLBACK_SS * S)


def test_prior_reads_a_broken_last_sign() -> None:
    """The last flat of each hand lost its stem (a faint print): the línea before (3 flats) gives the count, and the
    zone holds the broken flat."""
    ln = Linea()
    x = max(ln.treble(TOP_UP, X_START + 0.8 * S), ln.bass(TOP_LOW, X_START + 0.8 * S))
    ends = []
    for top, clef in ((TOP_UP, "treble"), (TOP_LOW, "bass")):
        shift = 2 if clef == "bass" else 0
        ln.armadura(top, x, -2, clef)
        x3 = x + 0.8 * S + 2 * PITCH * S
        yc = ln.y(top, FLATS[2] + shift)
        cv2.ellipse(ln.img, (int(x3 + 0.38 * S), int(yc + 0.08 * S)), (int(0.34 * S), int(0.32 * S)), -30, 0, 360, 0, 3)
        ends.append(x3 + 0.75 * S)
        ln.note(top, x3 + 2.6 * S, 4 + shift)
    c = ln.analyse(prior=-3)
    assert c.key == -3
    assert c.end >= max(ends) - 2
