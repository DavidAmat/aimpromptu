"""The splitter, the skeleton file and the file-name hint (09 task 3.4) on a drawn book of small synthetic signals: no PDF, no
corpus file, no segmentation."""

import json

import numpy as np

from aitu_backend.skeleton import skeleton_from_split
from aitu_backend.skeleton.model import Skeleton, parse_file_hint, derive_from_path
from aitu_backend.skeleton.signals import BookSignals, LineaSignal, PageSignals, TextBox
from aitu_backend.skeleton.split import (NullTextReader, TrainBook, fit_model, page_kinds, split_book, text_features,
                                         default_model)

W, H = 600.0, 800.0


def box(y0, h, region="gap", align="center", linea=1, near=None):
    return TextBox([200.0, y0, 400.0, y0 + h], h, h / 6.0, align, 12, 0.3, region, linea, near)


def linea(page, idx, start=False, first=False, bar="normal", x0=70.0, width=470.0, text=()):
    ln = LineaSignal(
        page, idx, first, 2, x0, x0 + width, 100.0 + 120 * idx, 0 if start else None, start, bar, False, 470.0,
        1.0, False, 8.0 if start else 3.0, 14.0 if start else 9.0, 1.9 if start else 1.0, 7.0 if start else 0.0,
        7.0 if start else 0.0, False, bool(start))
    ln.text = list(text)
    ln.text_n = len(ln.text)
    ln.text_max_h_ss = max([t.h_ss or 0 for t in ln.text], default=0.0)
    ln._bar = "final"
    return ln


def page(n, lineas=(), ink=0.1, status="ok", texts=()):
    ps = PageSignals("x__book", n, W, H, 6.0 if lineas else 0.0, status, len(lineas), no_staff=not lineas,
                     top_gap_ss=12.0 if lineas else None, bottom_gap_ss=10.0 if lineas else None, ink_frac=ink,
                     content=[70.0, 540.0])
    ps.lineas = list(lineas)
    ps.texts = list(texts)
    return ps


def drawn_book():
    """9 pages: 1 title, 2 blank, 3-4 music (one work A: lineas 3.1 first, then 3.2-4.4), 5 contents (short staves), 6-9 music:
    work B starts at 6.1, work C starts in the middle of page 8 (8.3)."""
    pages = [page(1, texts=[box(100, 70, "page")]), page(2, ink=0.0)]
    pages.append(page(3, [linea(3, 1, True, True, None, text=[box(40, 20, linea=1)]), linea(3, 2), linea(3, 3), linea(3, 4)]))
    pages.append(page(4, [linea(4, 1, first=True), linea(4, 2), linea(4, 3), linea(4, 4)]))
    short = [linea(5, i, width=250.0) for i in range(1, 4)]
    pages.append(page(5, short))
    pages.append(page(6, [linea(6, 1, True, True, "final", text=[box(40, 20)]), linea(6, 2), linea(6, 3), linea(6, 4)]))
    pages.append(page(7, [linea(7, 1, first=True), linea(7, 2), linea(7, 3), linea(7, 4)]))
    pages.append(page(8, [linea(8, 1, first=True), linea(8, 2), linea(8, 3, True, False, "final", text=[box(340, 20, linea=3)]),
                          linea(8, 4)]))
    pages.append(page(9, [linea(9, 1, first=True), linea(9, 2), linea(9, 3)]))
    for p in pages:
        for ln in p.lineas:
            if ln.first_on_page and not ln.time_sig:
                ln.gap_rel = 1.0
    typical = {"space": 6.0, "staff_width": 470.0, "staff_gap_ss": 9.0, "top_gap_ss": 12.0, "x0_even": 70.0, "x0_odd": 70.0}
    return BookSignals("x/book.pdf", "x__book", len(pages), typical, pages)


def test_page_kinds():
    k = page_kinds(drawn_book())
    assert k[1] == "title" and k[2] == "blank" and k[5] == "contents"
    assert all(k[p] == "music" for p in (3, 4, 6, 7, 8, 9))


def test_a_decorated_title_page_whose_border_is_read_as_staves_is_a_title_not_music():
    # a title page with a printed border: one "staff" is found in the art (and hundreds of tiny boxes); two ordinary pages follow
    book = drawn_book()
    border = [box(10 + k, 4, "ink", "full") for k in range(300)]
    art = page(1, [linea(1, 1, width=150.0)], ink=0.06, texts=[box(100, 70, "page")] + border)
    art.top_gap_ss = 20.0  # not far down the page and a normal staff spacing: only the crowd of boxes and the big lettering tell
    book.pages[0] = art
    k = page_kinds(book)
    assert k[1] == "title"
    # a facsimile or a portrait is no title page: a page this inked is text
    portrait = page(2, [linea(2, 1, width=150.0)], ink=0.26, texts=[box(100, 90, "page")] + border)
    portrait.top_gap_ss = 20.0
    book.pages[1] = portrait
    assert page_kinds(book)[2] == "text"
    # a real last page of a piece (two staves, a few small boxes) stays music
    last = page(4, [linea(4, 1, first=True), linea(4, 2)], texts=[box(500, 8, "ink", linea=2)])
    book.pages[3] = last
    assert page_kinds(book)[4] == "music"


def test_starts_of_a_drawn_book_with_a_model_trained_on_it():
    book = drawn_book()
    works = {(3, 1), (6, 1), (8, 3)}
    # a model trained on this one drawn book learns its cues; the split finds the three starts and nothing else
    model = fit_model([TrainBook(book, works, set())])
    res = split_book(book, None, model)
    assert [s.pos for s in res.works()] == [(3, 1), (6, 1), (8, 3)]
    assert res.starts[0].signals[0] == "first_music"
    assert res.page_kinds[5] == "contents"
    sk = skeleton_from_split(res, "x/book.pdf", "x__book", 9)
    spans = [(w.start.page, w.start.linea, w.end.page, w.end.linea) for w in sk.works]
    # the contents page 5 is in no work; a work ends at the last música línea before the next start
    assert spans == [(3, 1, 4, 4), (6, 1, 8, 2), (8, 3, 9, 3)]
    assert all(w.printed.title is None for w in sk.works)


def test_skeleton_file_round_trip(tmp_path):
    book = drawn_book()
    model = fit_model([TrainBook(book, {(3, 1), (6, 1), (8, 3)}, set())])
    sk = skeleton_from_split(split_book(book, None, model), "Chopin/nocturne_op9_no2.pdf", "chopin__nocturne_op9_no2", 9, "abc",
                             parse_file_hint("Chopin/nocturne_op9_no2.pdf"), derive_from_path("Chopin/nocturne_op9_no2.pdf"))
    f = tmp_path / "s.json"
    sk.save(f)
    d = json.loads(f.read_text())
    assert d["version"] == "skel-1" and d["page_kinds"]["1"] == "title"
    assert d["file_hint"]["one_work"] is True and d["works"][0]["derived"]["composer"] == "Chopin"
    assert d["works"][0]["derived"]["composer_source"] == "folder"
    again = Skeleton.load(f)
    assert again.to_json() == d


def test_file_hint():
    h = parse_file_hint("Chopin/nocturnes/nocturne_op9_no2.pdf")
    assert (h.genre, h.opus, h.number, h.one_work) == ("nocturne", "9", "2", True)
    assert parse_file_hint("Chopin/archive/preludes.pdf").one_work is False
    assert parse_file_hint("Chopin/op28.pdf").one_work is False
    assert parse_file_hint("Brahms/works_1.pdf").one_work is False
    assert parse_file_hint("Chopin/archive/piano_concerto_2.pdf.pdf").genre == "concerto"
    assert parse_file_hint("Chopin/etudes/etude_b130_no2.pdf").one_work is True


def test_name_that_names_one_work_is_a_strong_prior():
    book = drawn_book()
    model = fit_model([TrainBook(book, {(3, 1), (6, 1), (8, 3)}, set())], l2=60.0)  # a soft model: the prior can show
    free = split_book(book, None, model)
    hinted = split_book(book, None, model, hint=parse_file_hint("Chopin/nocturne_op9_no2.pdf"))
    assert len(free.works()) == 3
    assert hinted.works()[0].pos == (3, 1)  # the first música línea is always a work start
    for pos in ((6, 1), (8, 3)):  # the name's prior lowers the score of every other work start by ~4 logits
        assert hinted.scores[pos][0] < free.scores[pos][0] - 0.1


def test_text_hook_is_called_on_the_likely_starts_only():
    book = drawn_book()
    model = fit_model([TrainBook(book, {(3, 1), (6, 1), (8, 3)}, set(), reader=NullTextReader())], with_text=True)
    seen = []

    class Spy:
        def read(self, boxes):
            seen.extend((b.page, b.linea, b.region) for b in boxes)
            return ["Var. II" for _ in boxes]

    res = split_book(book, Spy(), model)
    assert seen and all(0 < b[0] <= 9 for b in seen)
    assert len({(p, l) for p, l, _ in seen}) < sum(len(p.lineas) for p in book.pages)  # not every línea is read
    assert res.starts[0].type == "work"
    assert not any(s.type == "work" and s.pos == (5, 1) for s in res.starts)  # the contents page is not music


def test_text_features_tell_parts_from_works():
    f = dict(zip(__import__("aitu_backend.skeleton.split", fromlist=["TEXT_NAMES"]).TEXT_NAMES, text_features("Var. II / Poco più mosso")))
    assert f["t_partlike"] == 1 and f["t_opus"] == 0
    g = dict(zip(__import__("aitu_backend.skeleton.split", fromlist=["TEXT_NAMES"]).TEXT_NAMES, text_features("NOCTURNE / Op. 9 No. 2")))
    assert g["t_opus"] == 1 and g["t_partlike"] == 0 and g["t_multi"] == 1
    assert not any(text_features(""))


def test_shipped_weights_load():
    m = default_model()
    assert m.dec is not None and set(m.th) == {"layout"} and 0 <= m.low < 0.5
    assert m.dec.info.get("norm") and "bias" in m.dec.work and "bias" in m.dec.part
    X = np.zeros((2, len(m.layout["work"].w)))
    assert m.layout["work"].prob(X).shape == (2,)


# ---------------------------------------------------------------------------------------------------------------------
# the context of the splitter (task 3.4 part 2): the form of the open work, sequences, the real text through strips

from aitu_backend.skeleton import build_skeleton
from aitu_backend.skeleton.text import OcrLine, OcrResult


class StripStub:
    """A reader with the interface of the Tesseract one: ``read_boxes`` answers with the lines drawn for a línea (by its strip), and
    nothing for the page boxes."""

    min_conf, min_alnum = 0.5, 2

    def __init__(self, lines):
        self.lines = lines  # {(page, linea): [text, ...]}

    def read_boxes(self, boxes):
        out = []
        for b in boxes:
            texts = self.lines.get((b.page, b.linea), []) if b.region == "strip" else []
            out.append(OcrResult(b, [OcrLine(t, (150.0, 20.0 + 25 * i, 450.0, 40.0 + 25 * i), 0.95) for i, t in enumerate(texts)]))
        return out

    def read(self, boxes):
        return [r.text() for r in self.read_boxes(boxes)]


def context_book():
    """The drawn book with three starts at the same layout: a sonata, a movement printed like a start, a new work."""
    return drawn_book()


def test_the_split_reads_the_strips_and_keeps_their_lines():
    book = context_book()
    sonata = StripStub({(3, 1): ["Sonate", "Op. 5"], (6, 1): ["Andante"], (8, 3): ["Scherzo", "Op. 4"]})
    model = fit_model([TrainBook(book, {(3, 1), (8, 3)}, {(6, 1)}, sonata)], with_text=True)
    res = split_book(book, sonata, model)
    assert res.starts[0].pos == (3, 1) and res.starts[0].type == "work" and res.starts[0].signals[0] == "first_music"
    assert res.lines[(3, 1)][0]["text"] == "Sonate" and res.lines[(3, 1)][0]["page"] == 3  # the OCR lines are kept for the fields
    assert (3, 1) in res.short and res.page_kinds[5] == "contents"  # the strips of the shortlist were read; the contents page is no music
    assert all(0.0 <= s.p <= 1.0 for s in res.starts)
    assert set(res.scores) == {(p.page, ln.linea) for p in book.pages if res.page_kinds[p.page] == "music" for ln in p.lineas}


def test_skeleton_file_with_printed_fields_evidence_and_review(tmp_path):
    book = context_book()
    reader = StripStub({(3, 1): ["A Madame Comtesse", "NOCTURNE", "Op. 9", "No. 2", "Andante"], (6, 1): ["BALLADE", "Op. 23"],
                        (8, 3): ["MAZURKA", "Op. 7 No. 1"]})
    model = fit_model([TrainBook(book, {(3, 1), (6, 1), (8, 3)}, set(), reader)], with_text=True)
    res = split_book(book, reader, model)
    hint = parse_file_hint("Chopin/nocturnes/nocturne_op9_no2.pdf")
    sk = skeleton_from_split(res, "Chopin/nocturnes/nocturne_op9_no2.pdf", "chopin__nocturnes__nocturne_op9_no2", 9, "abc", hint,
                             derive_from_path("Chopin/nocturnes/nocturne_op9_no2.pdf"), {"total": 0.1}, book=book, reader=reader,
                             folder="Chopin/nocturnes")
    w = sk.works[0]
    assert (w.printed.title, w.printed.opus, w.printed.number) == ("NOCTURNE", "Op. 9", "No. 2")
    assert w.printed.other == ["A Madame Comtesse"]  # the tempo word at the staff is not printed heading
    fields = {e.field: e for e in w.evidence}
    assert fields["opus"].page == 3 and len(fields["opus"].box) == 4 and fields["opus"].source == "ocr" and fields["opus"].text == "Op. 9"
    assert w.derived["composer"] == "Chopin" and w.derived["genre"] == "Nocturnes"
    # a one-work file name with three works: all marked for review; the other opus disagrees with the name
    assert all(x.review for x in sk.works)
    assert "disagrees_with_file_name" in sk.works[1].signals
    f = tmp_path / "s.json"
    sk.save(f)
    d = json.loads(f.read_text())
    assert d["version"] == "skel-1" and Skeleton.load(f).to_json() == d
    assert all(e["box"] and e["page"] for x in d["works"] for e in x["evidence"])


def test_build_skeleton_end_to_end_with_the_ocr_stubbed(tmp_path, monkeypatch):
    from aitu_backend.skeleton import signals

    book = drawn_book()
    pdf = tmp_path / "ballade_op23.pdf"
    pdf.write_bytes(b"%PDF-1.4 stub")
    monkeypatch.setattr(signals, "resolve_pdf", lambda p: (str(pdf), "x__book"))
    monkeypatch.setattr(signals, "book_signals", lambda path, workers=4, seg_dir=None: book)
    reader = StripStub({(3, 1): ["BALLADE", "Op. 23"]})
    sk = build_skeleton(pdf, None, 2, reader, fit_model([TrainBook(book, {(3, 1), (6, 1), (8, 3)}, set(), reader)], with_text=True))
    assert sk.version == "skel-1" and sk.pages == len(book.pages) and sk.sha1
    assert set(sk.timing_s) >= {"segment", "signals", "ocr", "split", "fields", "total"}
    assert sk.works[0].printed.title == "BALLADE" and sk.works[0].printed.opus == "Op. 23"
    assert sk.file_hint.one_work is True
    assert all(w.review for w in sk.works) or len(sk.works) == 1  # a one-work name and several works: for review
    assert sk.works[0].derived["genre"] == "Ballades"
    out = tmp_path / "sk.json"
    sk.save(out)
    assert Skeleton.load(out).works[0].printed.opus == "Op. 23"


def test_heading_lines_lose_the_tempo_word_noise_and_page_numbers():
    from aitu_backend.skeleton.assemble import clean_lines

    def ln(text, conf=0.95, y=20.0, h=10.0):
        return {"text": text, "box": [150.0, y, 450.0, y + h], "conf": conf, "page": 3}

    lines = [ln("12"), ln("NOCTURNE"), ln("Op. 9 No. 2"), ln("Allegro. d = 116"), ln("Nicht schnell."), ln("aS"), ln("Au", 0.9),
             ln("ssivo", 0.6), ln("2.")]
    kept = [x["text"] for x in clean_lines(lines, space=5.0, width=600.0)]
    assert kept == ["NOCTURNE", "Op. 9 No. 2", "2."]  # page number, metronome, German tempo, noise out; a piece number "2." stays
    big = [ln("LARGO", y=20.0, h=20.0)]
    assert [x["text"] for x in clean_lines(big, space=5.0, width=600.0)] == ["LARGO"]  # a tempo word printed as a title stays
    assert clean_lines([ln("LARGO", h=9.0)], space=5.0, width=600.0) == []


# ---------------------------------------------------------------------------------------------------------------------
# one reader, two books (task 3.7: a reader reused across PDFs must give the same skeleton as a fresh one)


def heading_pdf(path, headings):
    """The 9 pages of ``drawn_book`` as a PDF (600 x 800 pt), with a heading printed in the strip above each of the three starts."""
    import pymupdf

    doc = pymupdf.open()
    for n in range(1, 10):
        page = doc.new_page(width=W, height=H)
        for (pg, y), lines in headings.items():
            if pg == n:
                for k, s in enumerate(lines):
                    page.insert_text((190, y + 24 * k), s, fontsize=18 if k == 0 else 13, fontname="tiro")
    doc.save(str(path))
    doc.close()
    return path


def test_a_reader_reused_across_two_books_gives_the_same_skeleton_as_a_fresh_one(tmp_path):
    from aitu_backend.skeleton import text as T
    from aitu_backend.skeleton.model import parse_file_hint

    if not T.tesseract_available("eng"):
        import pytest

        pytest.skip("no Tesseract engine here")
    a = heading_pdf(tmp_path / "a.pdf", {(3, 170): ["SONATE", "Op. 5"], (6, 170): ["BALLADE", "Op. 23"], (8, 410): ["MAZURKA", "Op. 7 No. 1"]})
    b = heading_pdf(tmp_path / "b.pdf", {(3, 170): ["NOCTURNE", "Op. 9 No. 2"], (6, 170): ["IMPROMPTU", "Op. 29"], (8, 410): ["POLONAISE", "Op. 40"]})
    book = drawn_book()
    train = StripStub({(3, 1): ["SONATE", "Op. 5"], (6, 1): ["BALLADE", "Op. 23"], (8, 3): ["MAZURKA", "Op. 7"]})
    model = fit_model([TrainBook(book, {(3, 1), (6, 1), (8, 3)}, set(), train)], with_text=True)

    def run(reader, pdf):
        reader.set_path("x__book", pdf)  # the same id names another file now (a reader that lives across books and edits)
        res = split_book(book, reader, model)
        sk = skeleton_from_split(res, "x/book.pdf", "x__book", 9, "abc", parse_file_hint("x/book.pdf"), {}, {}, book=book, reader=reader)
        return ([(s.pos, s.type) for s in res.starts], res.texts, [(w.printed.title, w.printed.opus, w.printed.number) for w in sk.works],
                {k: [(x["text"], x["conf"], x["box"]) for x in v] for k, v in res.lines.items()})

    for threads in (1, 2):  # one process, and the pool of spawned worker processes
        fresh = T.TesseractReader(langs="eng", threads=threads, dpi=200)
        want = run(fresh, b)
        fresh.close()
        reused = T.TesseractReader(langs="eng", threads=threads, dpi=200)
        first = run(reused, a)
        assert first[1] != want[1]  # the other book reads other text
        assert run(reused, b) == want  # the second book through a reader that read the first: the same starts, texts, lines and fields
        assert run(reused, b) == want  # and again
        reused.close()
        assert "NOCTURNE" in want[1][(3, 1)] and want[2][0][1] == "Op. 9"
