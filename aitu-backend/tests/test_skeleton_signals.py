"""Signals of the work skeleton (implementation 09, 3.2) on a small PDF drawn here: no corpus file is needed."""

from __future__ import annotations

from pathlib import Path

import pymupdf
import pytest

from aitu_backend.skeleton import signals
from aitu_backend.skeleton.signals import BookSignals, PageSignals, book_signals, page_signals

SS = 5.0  # staff space, points


def _staff(page: pymupdf.Page, y: float, x0: float = 60.0, x1: float = 540.0) -> None:
    for k in range(5):
        page.draw_line((x0, y + k * SS), (x1, y + k * SS), width=0.6)


def _system(page: pymupdf.Page, y: float, last: str, x0: float = 60.0, x1: float = 540.0) -> None:
    """A grand-staff system with a bar line in the middle and at the end (``last``: normal or final)."""
    _staff(page, y, x0, x1)
    _staff(page, y + 10 * SS, x0, x1)
    xs = [x0, (x0 + x1) / 2, x1]
    for x in xs:
        page.draw_line((x, y), (x, y + 14 * SS), width=0.7)
    if last == "final":
        page.draw_line((x1 - 3.5, y), (x1 - 3.5, y + 14 * SS), width=0.7)
        page.draw_line((x1 + 0.5, y), (x1 + 0.5, y + 14 * SS), width=2.4)
    # a few note heads and stems so the page looks like music
    for i in range(6):
        cx = x0 + 40 + i * 35
        page.draw_circle((cx, y + 3 * SS), 2.0, fill=(0, 0, 0))
        page.draw_line((cx + 2, y + 3 * SS), (cx + 2, y - 2 * SS), width=0.7)


def _make_pdf(path: Path, pages: int = 6) -> None:
    doc = pymupdf.open()
    for n in range(pages):
        page = doc.new_page(width=595, height=842)
        page.insert_text((500, 40), str(n + 7), fontsize=11)  # page number, same place on every page
        if n == 0:
            page.insert_textbox(pymupdf.Rect(60, 60, 535, 115), "Nocturne in B", fontsize=26, align=1)  # big title
        _system(page, 150, "normal")
        _system(page, 300, "final")
        # a second work starts here: a big centered title in the gap, a final bar before
        page.insert_textbox(pymupdf.Rect(60, 430, 535, 470), "Second Piece", fontsize=22, align=1)
        _system(page, 520, "normal", x0=90.0)  # indented
        _system(page, 670, "normal")
        page.insert_text((250, 820), "Publisher 1999", fontsize=7)
        # the last system is short: it ends at x = 300
    doc.save(path)
    doc.close()


@pytest.fixture(scope="module")
def pdf(tmp_path_factory: pytest.TempPathFactory) -> Path:
    p = tmp_path_factory.mktemp("skeleton") / "drawn.pdf"
    _make_pdf(p)
    return p


def test_page_signals_lineas_and_bars(pdf: Path) -> None:
    ps = page_signals(pdf, 1)
    assert ps.status == "ok"
    assert [ln.linea for ln in ps.lineas] == [1, 2, 3, 4]
    assert ps.lineas[0].first_on_page and not ps.lineas[1].first_on_page
    assert ps.lineas[0].prev_bar is None
    assert ps.lineas[2].prev_bar == "final"  # the second system ends with a final bar
    assert ps.lineas[1].prev_bar != "final"
    assert ps.lineas[2].gap_ss > 1.5 * ps.lineas[1].gap_ss  # the blank space for the title above the third
    assert ps.lineas[2].indent_ss > 4  # it is indented 30 points = 6 staff spaces
    assert abs(ps.lineas[1].indent_ss) < 1
    assert all(ln.n_staffs == 2 and not ln.staffs_changed for ln in ps.lineas)
    assert ps.top_gap_ss and ps.top_gap_ss > 20


def test_text_boxes_title_page_number_and_footer(pdf: Path) -> None:
    ps = page_signals(pdf, 1)
    first = ps.lineas[0]
    big = [t for t in first.text if t.h_ss and t.h_ss > 2.5]
    assert big, "the title above the first línea is found"
    t = big[0]
    assert t.align == "center" and t.region in ("gap", "ink")
    assert abs((t.box[0] + t.box[2]) / 2 - 297.5) < 30 and 60 < t.box[1] < 120
    # the title of the second work sits in the gap above the third línea, not over the music
    third = [t for t in ps.lineas[2].text if t.h_ss and t.h_ss > 2.5]
    assert third and third[0].align == "center" and third[0].box[3] < ps.lineas[2].top
    # the page number is a small box in the top margin
    nums = [t for t in first.text if t.margin == "top" and t.box[0] > 450]
    assert nums and nums[0].h_ss < 2.5
    # the footer is under the last línea
    assert any(t.region == "below" and t.box[1] > 780 for t in ps.texts)
    assert ps.lineas[2].text_max_h_ss > ps.lineas[1].text_max_h_ss


def test_no_staff_page_gives_text_boxes(tmp_path: Path) -> None:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_textbox(pymupdf.Rect(60, 200, 535, 270), "SONATAS", fontsize=36, align=1)
    page.insert_textbox(pymupdf.Rect(60, 300, 535, 330), "for the Pianoforte", fontsize=16, align=1)
    doc.new_page(width=595, height=842)  # a blank page
    f = tmp_path / "title.pdf"
    doc.save(f)
    p1 = page_signals(f, 1, space_hint=5.0)
    assert p1.no_staff and p1.n_lineas == 0 and len(p1.texts) >= 2
    assert all(t.region == "page" for t in p1.texts)
    assert max(t.h for t in p1.texts) > 20
    p2 = page_signals(f, 2, space_hint=5.0)
    assert p2.no_staff and not p2.texts and p2.ink_frac < 0.001


def test_book_signals_chain_recurring_and_json(pdf: Path) -> None:
    book = book_signals(pdf, workers=1)
    assert isinstance(book, BookSignals) and len(book.pages) == 6
    p2 = book.page(2)
    # the first línea of page 2 follows the last línea of page 1 (a normal bar): chained by the book pass
    assert p2.lineas[0].prev_bar is not None and not p2.lineas[0].prev_open
    assert p2.lineas[0].prev_width_ratio is not None
    # the page number sits at the same place on every page: recurring; the big title of page 1 does not
    nums = [t for p in book.pages for ln in p.lineas for t in ln.text if t.margin == "top" and t.box[0] > 450]
    assert nums and all(t.recurring for t in nums)
    title = [t for t in book.page(1).lineas[0].text if t.h_ss and t.h_ss > 2.5][0]
    assert not title.recurring
    footer = [t for p in book.pages for t in p.texts if t.box[1] > 780]
    assert footer and all(t.recurring for t in footer)
    # JSON round trip
    again = BookSignals.from_json(book.to_json())
    assert again.to_json() == book.to_json()
    assert isinstance(PageSignals.from_json(book.page(1).to_json()), PageSignals)
    assert book.typical["staff_width"] > 300


def test_cached_segments_are_used(pdf: Path, tmp_path: Path) -> None:
    from aitu_backend.ocr.core.segment.page import segment_pdf_page

    path, pid = signals.resolve_pdf(pdf)
    seg, _, _ = segment_pdf_page(path, pid, 1)
    (tmp_path / "p0001.json").write_text(seg.dumps())
    a = page_signals(pdf, 1)
    b = page_signals(pdf, 1, seg=seg)  # no image given: the page is drawn again at the text scale
    assert [ln.prev_bar for ln in a.lineas] == [ln.prev_bar for ln in b.lineas]
    assert len(a.lineas[0].text) == len(b.lineas[0].text) > 0


def test_the_signals_do_not_depend_on_the_segment_cache(pdf: Path, tmp_path: Path) -> None:
    """The same PDF gives the same signals (so the same skeleton) whether its pages are segmented now or read from the cache."""
    seg_dir = tmp_path / "seg"
    seg_dir.mkdir()
    from aitu_backend.ocr.core.segment.page import segment_pdf_page

    path, pid = signals.resolve_pdf(pdf)
    for n in range(1, 7):
        seg, _, _ = segment_pdf_page(path, pid, n)
        (seg_dir / f"p{n:04d}.json").write_text(seg.dumps())
    live = book_signals(pdf, workers=1)
    cached = book_signals(pdf, workers=1, seg_dir=seg_dir)
    assert cached.timing["segments_from_cache"] == 6 and live.timing["segments_from_cache"] == 0
    a, b = live.to_json(), cached.to_json()
    for d in (a, b):
        d.pop("timing", None)
        for p in d["pages"]:
            p.pop("seconds", None)
    assert a == b
