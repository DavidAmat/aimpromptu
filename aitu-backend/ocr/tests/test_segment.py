"""The segmenter on made-up pages: pentagramas, líneas, bar lines of each kind, stems, braces, an ossia, three and four
pentagramas, an open end, a page with no staff. Pages are drawn with OpenCV at 12 px per staff space (1 px = 1 pt)."""

from __future__ import annotations

import json

import cv2
import numpy as np
import pytest

from aitu_ocr.segment.model import PageSegments
from aitu_ocr.segment.page import segment_image
from aitu_ocr.segment.render import PageImage

S = 12  # staff space, px
T = 2  # line thickness
W, H = 1500, 1900
X0, X1 = 150, 1400  # staff ends


class Page:
    def __init__(self, w: int = W, h: int = H):
        self.img = np.full((h, w), 255, np.uint8)

    def staff(self, top: int, x0: int = X0, x1: int = X1, space: int = S) -> int:
        for k in range(5):
            y = top + k * space
            self.img[y:y + T, x0:x1] = 0
        return top

    def vline(self, x: int, y0: int, y1: int, w: int = T) -> None:
        self.img[y0:y1 + T, x:x + w] = 0

    def bar(self, x: int, tops: list[int], kind: str = "normal", joined: bool = True, space: int = S) -> None:
        """A bar line over pentagramas with these tops (through the gaps when ``joined``)."""
        strokes = {"normal": [(0, T)], "double": [(0, T), (6, T)], "final": [(0, T), (6, 6)],
                   "repeat-end": [(0, T), (6, 6)], "repeat-start": [(0, 6), (10, T)],
                   "repeat-both": [(0, T), (6, 6), (16, T)]}[kind]
        spans = [(tops[0], tops[-1] + 4 * space)] if joined else [(t, t + 4 * space) for t in tops]
        for dx, w in strokes:
            for y0, y1 in spans:
                self.vline(x + dx, y0, y1, w)
        right = x + strokes[-1][0] + strokes[-1][1]
        for t in tops:
            if kind in ("repeat-end", "repeat-both"):
                self.dots(x - 7, t, space)
            if kind in ("repeat-start", "repeat-both"):
                self.dots(right + 6, t, space)

    def dots(self, x: int, top: int, space: int = S) -> None:
        for c in (1.5, 2.5):
            cv2.circle(self.img, (x, int(top + c * space + 1)), 2, 0, -1)

    def note(self, x: int, y: float, up: bool = True, stem: float = 3.5 * S) -> None:
        cv2.ellipse(self.img, (x, int(y)), (7, 5), -20, 0, 360, 0, -1)
        if up:
            self.vline(x + 6, int(y - stem), int(y))
        else:
            self.vline(x - 7, int(y), int(y + stem))

    def clef(self, x: int, top: int) -> None:
        cv2.ellipse(self.img, (x + 14, top + 30), (13, 18), 0, 0, 360, 0, 3)
        self.vline(x + 14, top - 16, top + 64, 3)

    def sharp(self, x: int, y: int) -> None:
        self.vline(x, y - 15, y + 15)
        self.vline(x + 6, y - 17, y + 13)
        self.img[y - 6:y - 2, x - 3:x + 10] = 0
        self.img[y + 3:y + 7, x - 3:x + 10] = 0

    def brace(self, x: int, y0: int, y1: int) -> None:
        m = (y0 + y1) // 2
        pts = np.array([[x + 6, y0], [x, y0 + 15], [x + 2, m - 10], [x - 6, m], [x + 2, m + 10], [x, y1 - 15], [x + 6, y1]], np.int32)
        cv2.polylines(self.img, [pts], False, 0, 3)

    def segment(self) -> PageSegments:
        img = PageImage(self.img, 1.0, float(self.img.shape[1]), float(self.img.shape[0]), float(S), float(T), 1)
        seg, _ = segment_image(img, "test", 1)
        return seg


def grand_staff(p: Page, top: int, bars: list[int], kinds: dict[int, str] | None = None, joined: bool = True,
                start_line: bool = True, end: str | None = "normal", gap: int = 8 * S, brace: bool = True,
                notes: bool = True) -> tuple[int, int]:
    """Two pentagramas with clef, armadura, notes and bar lines at ``bars`` (x); ``end``: the bar line at the right end."""
    u = p.staff(top)
    lo = p.staff(top + 4 * S + gap)
    if start_line:
        p.vline(X0, u, lo + 4 * S)
    if brace:
        p.brace(X0 - 14, u, lo + 4 * S)
    for t in (u, lo):
        p.clef(X0 + 8, t)
        p.sharp(X0 + 46, t + int(0.5 * S))
    edges = [X0 + 70] + bars + [X1]
    for a, b in zip(edges, edges[1:]):
        if notes:
            for x in range(a + 35, b - 35, 45):
                p.note(x, u + 2 * S + (x % 3) * S / 2, up=x % 2 == 0)
                p.note(x + 10, lo + 3 * S, up=False)
    for x in bars:
        p.bar(x, [u, lo], (kinds or {}).get(x, "normal"), joined)
    if end:
        p.bar(X1 - (8 if end in ("final", "repeat-end") else 1), [u, lo], end, joined)
    return u, lo


def test_three_lineas_and_compases():
    p = Page()
    for k in range(3):
        grand_staff(p, 150 + k * 500, [500, 800, 1100], end="final" if k == 2 else "normal")
    seg = p.segment()
    assert seg.status == "ok"
    assert [ln.index for ln in seg.lineas] == [1, 2, 3]
    for ln in seg.lineas:
        assert [p_.role for p_ in ln.pentagramas] == ["upper", "lower"]
        assert len(ln.compases) == 4, [(c.box[0], c.box[2]) for c in ln.compases]
        assert ln.compases[0].left.kind == "start"
        assert abs(ln.compases[1].box[0] - 501) < 3
        assert not ln.compases[-1].cont_next
    assert seg.lineas[2].compases[-1].right.kind == "final"
    # context zone: after the clef and the sharp, before the first notes
    cx = seg.lineas[0].context
    assert X0 + 50 <= cx[2] <= X0 + 100


def test_bar_kinds():
    p = Page()
    bars = [400, 640, 880, 1120]
    kinds = {400: "double", 640: "repeat-start", 880: "repeat-end", 1120: "repeat-both"}
    grand_staff(p, 300, bars, kinds, end="final")
    seg = p.segment()
    ln = seg.lineas[0]
    assert [c.right.kind for c in ln.compases] == ["double", "repeat-start", "repeat-end", "repeat-both", "final"]


def test_bars_in_each_pentagrama_alone():
    p = Page()
    grand_staff(p, 300, [500, 900], joined=False, end="normal")
    seg = p.segment()
    assert len(seg.lineas) == 1
    assert len(seg.lineas[0].compases) == 3
    assert not seg.lineas[0].compases[1].left.joined


def test_stems_are_not_bar_lines():
    p = Page()
    u, lo = grand_staff(p, 300, [800], end="normal", notes=False)
    # stems as long as the pentagrama, with a head at one end, in both hands at the same x
    for x in (400, 600, 1000, 1200):
        p.note(x, u + 4 * S + 6, up=True, stem=4 * S + 6)
        p.note(x - 13, lo - 6, up=False, stem=4 * S + 6)
    seg = p.segment()
    assert len(seg.lineas[0].compases) == 2


def test_open_end_continues():
    p = Page()
    grand_staff(p, 200, [600, 1000], end=None)
    grand_staff(p, 800, [600, 1000], end="normal")
    seg = p.segment()
    a, b = seg.lineas
    assert a.compases[-1].cont_next and a.compases[-1].right.kind == "none"
    assert b.compases[0].cont_prev


def test_third_pentagrama_below():
    p = Page()
    for k in range(2):
        u, lo = grand_staff(p, 150 + k * 800, [600, 1000], start_line=False, end=None)
        third = p.staff(lo + 4 * S + 6 * S)
        p.vline(X0, u, third + 4 * S)  # the system line through the three
        for x in (600, 1000, X1 - 1):
            p.bar(x, [u, lo, third], "normal", True)
    seg = p.segment()
    assert len(seg.lineas) == 2
    for ln in seg.lineas:
        assert [q.role for q in ln.pentagramas] == ["upper", "lower", "extra"]
        assert ln.pentagramas[2].extra == "third"
        assert len(ln.compases) == 3


def test_small_ossia_above():
    p = Page()
    u, lo = grand_staff(p, 400, [700, 1100], end="normal")
    p.staff(u - 7 * S, 720, 1080, space=8)  # a small pentagrama over one compás
    seg = p.segment()
    assert len(seg.lineas) == 1
    ln = seg.lineas[0]
    roles = [(q.role, q.extra, q.small) for q in ln.pentagramas]
    assert roles[0] == ("extra", "ossia", True)
    assert [r[0] for r in roles[1:]] == ["upper", "lower"]
    assert len(ln.compases) == 3


def test_two_pianos_give_two_lineas_of_one_system():
    p = Page()
    tops = [200, 200 + 4 * S + 6 * S]
    tops += [tops[1] + 4 * S + 9 * S, tops[1] + 4 * S + 9 * S + 4 * S + 6 * S]
    for t in tops:
        p.staff(t)
    p.vline(X0, tops[0], tops[3] + 4 * S)
    p.brace(X0 - 14, tops[0], tops[1] + 4 * S)
    p.brace(X0 - 14, tops[2], tops[3] + 4 * S)
    for x in (600, 1000, X1 - 1):
        p.bar(x, tops[:2], "normal", True)
        p.bar(x, tops[2:], "normal", True)
    seg = p.segment()
    assert len(seg.lineas) == 2
    assert seg.lineas[0].system == seg.lineas[1].system == 1
    assert all([q.role for q in ln.pentagramas] == ["upper", "lower"] for ln in seg.lineas)


def test_page_without_staff():
    p = Page()
    cv2.putText(p.img, "SONATA", (300, 400), cv2.FONT_HERSHEY_SIMPLEX, 4, 0, 8)
    cv2.putText(p.img, "for the piano", (400, 600), cv2.FONT_HERSHEY_SIMPLEX, 2, 0, 3)
    seg = p.segment()
    assert seg.status == "no-staff"
    assert seg.lineas == []


def test_json_is_compact_and_round_trips():
    p = Page()
    grand_staff(p, 300, [700], end="final")
    seg = p.segment()
    seg.number((10, 40), True)
    text = seg.dumps()
    assert "\n" not in text and ": " not in text
    d = json.loads(text)
    assert d["lineas"][0]["number"] == 11 and d["lineas"][0]["compases"][0]["number"] == 41
    assert d["lineas"][0]["compases"][0]["cont_prev"] is True
    for v in d["lineas"][0]["box"]:
        assert round(v, 1) == v
    back = PageSegments.from_json(d)
    assert back.dumps() == text
    assert back.after() == (11, 42)


@pytest.mark.parametrize("angle", [0.6])
def test_slanted_page(angle):
    p = Page()
    for k in range(2):
        grand_staff(p, 250 + k * 700, [550, 950], end="normal")
    m = cv2.getRotationMatrix2D((W / 2, H / 2), angle, 1.0)
    p.img = cv2.warpAffine(p.img, m, (W, H), borderValue=255)
    seg = p.segment()
    assert len(seg.lineas) == 2
    assert all(len(ln.compases) == 3 for ln in seg.lineas)


# ---------------------------------------------------------------- fix round 1 (task 1.4): one test per fixed kind


def test_hair_thin_grey_bar_lines():
    """Old prints draw bar lines thinner than a pixel of the analysis image: grey, not black (Liszt, Rhapsodies II)."""
    p = Page()
    u, lo = grand_staff(p, 300, [], end="normal")
    for x in (500, 800, 1100):
        p.img[u:lo + 4 * S + T, x] = np.minimum(p.img[u:lo + 4 * S + T, x], 175)
    seg = p.segment()
    assert len(seg.lineas[0].compases) == 4


def test_end_bar_after_faint_line_ends():
    """The lines fade before the end bar line (broken scan): the línea is closed, not open."""
    p = Page()
    u, lo = grand_staff(p, 300, [600, 1000], end=None)
    for t in (u, lo):  # the last 3 staff spaces of each line grey and broken, then a black end bar line
        for k in range(5):
            y = t + k * S
            p.img[y:y + T, X1 - 3 * S:X1] = 255
            p.img[y:y + T, X1 - 3 * S:X1:3] = 185
            p.img[y:y + T, X1 - 3 * S + 1:X1:3] = 185
    p.bar(X1 - 1, [u, lo], "normal", True)
    seg = p.segment()
    ln = seg.lineas[0]
    assert ln.compases[-1].right.kind == "normal" and not ln.compases[-1].cont_next
    assert abs(ln.box[2] - X1) < 1.5 * S


def test_courtesy_armadura_after_the_last_bar_is_no_compas():
    p = Page()
    u, lo = grand_staff(p, 300, [600, 1000, X1 - 90], end=None)
    for t in (u, lo):
        p.img[t - 3 * S:t + 8 * S, X1 - 86:X1] = 255  # no note after the last bar line: lines and the armadura only
        p.staff(t, X1 - 86, X1)
        for dx in (20, 34, 48):
            p.sharp(X1 - 90 + dx, t + int(1.5 * S))
    seg = p.segment()
    ln = seg.lineas[0]
    assert len(ln.compases) == 3  # bars at 600, 1000 and X1 - 90; the sharps after it are no compás
    assert not ln.compases[-1].cont_next
    assert abs(ln.compases[-1].right.x - (X1 - 89)) < 4


def test_footnote_staff_under_the_last_system_is_left_out():
    p = Page()
    grand_staff(p, 300, [700], end="normal")
    grand_staff(p, 800, [700], end="normal")
    p.staff(1500, 300, 600, space=8)  # a small example at the foot of the page, joined to nothing
    p.note(400, 1500 + 16, up=True, stem=28)
    seg = p.segment()
    assert len(seg.lineas) == 2
    assert all(len(ln.pentagramas) == 2 for ln in seg.lineas)


def test_text_lines_are_no_pentagrama():
    p = Page()
    for k in range(12):  # lines of words, 12 px apart (the staff space of the test pages)
        y = 300 + k * S
        for x in range(200, 800, 70):
            cv2.putText(p.img, "word", (x, y), cv2.FONT_HERSHEY_SIMPLEX, 0.35, 0, 1)
    seg = p.segment()
    assert seg.status == "no-staff"


def test_context_fields_and_the_linea_before(monkeypatch):
    """Each línea has key, clefs (one per pentagrama) and time_sig; the armadura of a línea is given to the next."""
    from aitu_ocr.segment import context as context_mod
    seen, real = [], context_mod.analyse

    def spy(ink_t, mains, x_start, others=(), prior=None, light_t=None):
        seen.append(prior)
        return real(ink_t, mains, x_start, others, prior, light_t)

    monkeypatch.setattr(context_mod, "analyse", spy)
    p = Page()
    for top in (200, 600, 1000):
        grand_staff(p, top, [700])
    d = json.loads(p.segment().dumps())
    assert len(d["lineas"]) == 3 and seen[0] is None
    for ln, prior_next in zip(d["lineas"], seen[1:]):
        assert ln["key"] is None or isinstance(ln["key"], int)
        assert len(ln["clefs"]) == len(ln["pentagramas"])
        assert all(c is None or isinstance(c, str) for c in ln["clefs"])
        assert isinstance(ln["time_sig"], bool)
        if ln["key"] is not None:
            assert prior_next == ln["key"]


def test_context_error_keeps_the_compases(monkeypatch):
    from aitu_ocr.segment import context as context_mod

    def boom(*a, **k):
        raise ValueError("test")

    monkeypatch.setattr(context_mod, "analyse", boom)
    p = Page()
    grand_staff(p, 300, [700])
    ln = json.loads(p.segment().dumps())["lineas"][0]
    assert ln["flags"] == ["context-error: ValueError"]
    assert ln["key"] is None and ln["clefs"] == [None, None] and ln["time_sig"] is False
    assert len(ln["compases"]) == 2


# ---------------------------------------------------------------- fix round 3 (seg-4): one test per fixed kind


def test_skewed_scan_finds_every_pentagrama():
    """A scan turned by 3 degrees (Peters Schumann): the bands are summed along the skew, every pentagrama is found."""
    p = Page()
    for k in range(2):
        grand_staff(p, 250 + k * 700, [550, 950], end="normal")
    m = cv2.getRotationMatrix2D((W / 2, H / 2), 3.0, 1.0)
    p.img = cv2.warpAffine(p.img, m, (W, H), borderValue=255)
    seg = p.segment()
    assert len(seg.lineas) == 2
    assert all(len(ln.pentagramas) == 2 and len(ln.compases) == 3 for ln in seg.lineas)


def test_hatching_of_a_title_page_is_no_pentagrama():
    """Engraved hatching: even parallel lines, broken, going on over and under any five of them."""
    p = Page()
    rng = np.random.default_rng(1)
    for k in range(30):
        y = 300 + k * S
        for x in range(300, 900, 9):
            if rng.random() < 0.55:
                p.img[y:y + T, x:x + 6] = 0
    for x in (420, 610, 780):  # a few strokes across (the frame)
        p.vline(x, 300, 300 + 29 * S)
    seg = p.segment()
    assert len(seg.lineas) <= 1  # the inner ones are rejected (the first or last five lines of a band can remain)


def test_cut_left_edge_has_no_system_line():
    """A scan cut at the left: the lines start at the edge of the image, a clef stands near it; no system line is
    printed (kind none), and the box starts where the lines start."""
    p = Page()
    u = p.staff(300, 0, X1)
    lo = p.staff(300 + 12 * S, 0, X1)
    for t in (u, lo):
        p.clef(6, t)
        for x in range(150, 1350, 90):
            p.note(x, t + 2 * S, up=True)
    for x in (500, 900):
        p.bar(x, [u, lo])
    p.bar(X1 - 1, [u, lo])
    seg = p.segment()
    ln = seg.lineas[0]
    assert ln.compases[0].left.kind == "none"
    assert ln.box[0] < 6


def test_index_in_two_columns_is_read_column_by_column():
    p = Page()
    for col, (x0, x1) in enumerate(((80, 620), (860, 1420))):
        for k in range(2):
            u = p.staff(300 + k * 500, x0, x1)
            lo = p.staff(300 + k * 500 + 8 * S, x0, x1)
            p.vline(x0, u, lo + 4 * S)
            for x in (x0 + 250, x0 + 450):
                p.bar(x, [u, lo])  # no bar line at the end: an incipit
    seg = p.segment()
    assert len(seg.lineas) == 4
    assert [round(ln.box[0]) for ln in seg.lineas][:2] == [80, 80]
    assert seg.lineas[0].box[1] < seg.lineas[1].box[1]
    assert not any(c.cont_prev or c.cont_next for ln in seg.lineas for c in ln.compases)


def test_long_courtesy_change_after_a_double_bar_is_no_compas():
    """After a double bar line near the end, naturals and a new armadura (more than 10 staff spaces) to the end of the
    lines: no compás, no cont_next."""
    p = Page()
    xd = X1 - 170
    u, lo = grand_staff(p, 300, [600, xd], {xd: "double"}, end=None)
    for t in (u, lo):
        p.img[t - 3 * S:t + 8 * S, xd + 10:X1] = 255
        p.staff(t, xd + 8, X1)
        for k in range(8):
            p.sharp(xd + 24 + 17 * k, t + int((1 + (k % 3)) * S))
    seg = p.segment()
    ln = seg.lineas[0]
    assert ln.compases[-1].right.kind == "double" and not ln.compases[-1].cont_next
    assert len(ln.compases) == 2  # start to 600, 600 to the double bar


def test_bar_line_faint_in_one_hand():
    """A bar line printed through the lower hand and the gap, faint (missing) in the upper hand."""
    p = Page()
    u, lo = grand_staff(p, 300, [600, 1000], end="normal")
    p.vline(800, u + 4 * S + 2, lo + 4 * S)  # from just under the upper hand through the gap and the lower hand
    seg = p.segment()
    assert any(abs(c.right.x - 801) < 4 for c in seg.lineas[0].compases)


def test_lone_short_staff_under_the_systems_is_a_footnote():
    p = Page()
    grand_staff(p, 300, [700], end="normal")
    grand_staff(p, 800, [700], end="normal")
    p.staff(1500, 300, 700)  # normal size, a third of the width, joined to nothing: a music example in a footnote
    p.note(400, 1500 + 2 * S, up=True)
    seg = p.segment()
    assert len(seg.lineas) == 2
