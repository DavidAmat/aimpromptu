"""The text reader of the work skeleton (09 task 3.3): the engine lookup, the strip of a línea from the signals, and one crop of
rendered text read by Tesseract (skipped when no Tesseract is installed; in the lab set AITU_TESSEROCR_PATH and AITU_TESSDATA)."""

import pymupdf
import pytest

from aitu_backend.skeleton import text as T
from aitu_backend.skeleton.signals import LineaSignal, PageSignals
from aitu_backend.skeleton.split import BoxRef

needs_engine = pytest.mark.skipif(not T.tesseract_available("eng"), reason="no Tesseract engine or eng.traineddata here")


def one_page_pdf(path, lines):
    """A 400 x 300 pt page with the lines of text in a plain serif font; returns the path."""
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=300)
    y = 60
    for s, size in lines:
        page.insert_text((40, y), s, fontsize=size, fontname="tiro")
        y += size * 1.8
    doc.save(str(path))
    doc.close()
    return path


def test_missing_engine_is_a_clear_error(monkeypatch):
    monkeypatch.setattr(T, "_try_tesserocr", lambda: None)
    monkeypatch.setattr(T, "_tesseract_bin", lambda: None)
    assert not T.tesseract_available()
    rd = T.TesseractReader(pdf_path=lambda pid: "unused.pdf")
    with pytest.raises(T.TextEngineMissing, match="apt-get install"):
        rd.read([BoxRef("b", 1, 1, [0, 0, 10, 10], "gap")])


def test_missing_language_data_is_named(monkeypatch, tmp_path):
    monkeypatch.setattr(T, "_try_tesserocr", lambda: object())
    monkeypatch.setenv("AITU_TESSDATA", str(tmp_path))
    (tmp_path / "eng.traineddata").write_bytes(b"x")
    rd = T.TesseractReader(langs="eng+xyz", tessdata=str(tmp_path), pdf_path=lambda pid: "unused.pdf")
    with pytest.raises(T.TextEngineMissing, match="tesseract-ocr-xyz"):
        rd.read([BoxRef("b", 1, 1, [0, 0, 10, 10], "gap")])


def make_signals(first_on_page, staff_gap_ss=14.0, top=250.0):
    ln = LineaSignal(2, 3, first_on_page, 2, 40.0, 360.0, top, 0, True, "final", False, 320.0, 1.0, False, 8.0, staff_gap_ss, 1.9,
                     7.0, 7.0, False, True)
    ps = PageSignals("x__book", 2, 400.0, 300.0, 5.0, "ok", 1, lineas=[ln])
    return ps, ln


def test_strip_ref_is_the_band_between_the_staves():
    ps, ln = make_signals(False)  # staff 14 ss = 70 pt above: from y 180 to 250, trimmed 0.5 ss (2.5 pt) at both ends
    r = T.strip_ref(ps, ln)
    assert (r.pdf_id, r.page, r.linea, r.region) == ("x__book", 2, 3, "strip")
    assert r.box == pytest.approx([0.0, 182.5, 400.0, 247.5])
    ps, ln = make_signals(True, staff_gap_ss=50.0, top=250.0)  # the first línea of a page: from the page top, cut only at the bottom
    r = T.strip_ref(ps, ln)
    assert r.box[1] == pytest.approx(0.0) and r.box[3] == pytest.approx(247.5)
    ps, ln = make_signals(False, staff_gap_ss=1.0)  # a thin band is widened to 8 pt
    r = T.strip_ref(ps, ln)
    assert r.box[3] - r.box[1] == pytest.approx(8.0)


def test_ocr_result_text_drops_junk_lines():
    res = T.OcrResult(None, [T.OcrLine("Op. 29", (0, 0, 1, 1), 0.93), T.OcrLine("g", (0, 5, 1, 6), 0.9), T.OcrLine("ab12", (0, 9, 1, 10), 0.3),
                             T.OcrLine("Impromptu", (0, 12, 1, 13), 0.8)])
    assert res.text() == "Op. 29 / Impromptu"
    assert res.text(min_conf=0.0, min_alnum=1) == "Op. 29 / g / ab12 / Impromptu"


@needs_engine
def test_reads_a_rendered_heading(tmp_path):
    pdf = one_page_pdf(tmp_path / "p.pdf", [("Impromptu", 22), ("Op. 29 No. 1", 14), ("Allegro assai", 11)])
    rd = T.TesseractReader(langs="eng", threads=1, dpi=200, pdf_path=lambda pid: pdf)
    strip = BoxRef("x", 1, 1, [0, 20, 400, 200], "strip")
    res = rd.read_boxes([strip])[0]
    assert res.error == "" and res.seconds > 0
    got = res.text().lower()
    assert "impromptu" in got and "op. 29" in got.replace("op.29", "op. 29")
    assert all(0.0 <= ln.conf <= 1.0 and ln.box[0] < ln.box[2] for ln in res.lines)
    top = min(res.lines, key=lambda ln: ln.box[1])  # the box is in PDF points of the page: the first line is near y 45-60
    assert 30 < top.box[1] < 70 and 30 < top.box[0] < 60


@needs_engine
def test_the_adapter_follows_the_text_reader_protocol(tmp_path):
    pdf = one_page_pdf(tmp_path / "p.pdf", [("Thema", 20)])
    rd = T.TesseractReader(langs="eng", threads=1, pdf_path=lambda pid: pdf)
    out = rd.read([BoxRef("x", 1, 1, [20, 30, 380, 80], "gap"), BoxRef("x", 1, 1, [20, 200, 380, 280], "gap")])
    assert len(out) == 2 and "thema" in out[0].lower() and out[1] == ""
    assert rd.read([]) == []


@needs_engine
def test_a_missing_pdf_reads_as_no_text_with_an_error(tmp_path):
    rd = T.TesseractReader(langs="eng", threads=1, pdf_path=lambda pid: tmp_path / "none.pdf")
    res = rd.read_boxes([BoxRef("x", 1, 1, [0, 0, 100, 100], "gap")])[0]
    assert res.lines == [] and res.error


@needs_engine
def test_a_reader_that_lives_on_reads_a_file_as_it_is_now(tmp_path):
    """One reader for many books and many days: the same id may name another file, and a file may be replaced under its name."""
    pdf = one_page_pdf(tmp_path / "p.pdf", [("Thema", 22)])
    other = one_page_pdf(tmp_path / "q.pdf", [("Finale", 22)])
    rd = T.TesseractReader(langs="eng", threads=1, pdf_path=lambda pid: pdf)
    box = BoxRef("x", 1, 1, [20, 30, 380, 90], "gap")
    assert "thema" in rd.read([box])[0].lower()
    rd.set_path("x", other)  # the id now names the other file
    assert "finale" in rd.read([box])[0].lower()
    one_page_pdf(other, [("Coda", 22)])  # the file is replaced in place
    assert "coda" in rd.read([box])[0].lower()
    assert "thema" in rd.read([BoxRef("y", 1, 1, [20, 30, 380, 90], "gap")])[0].lower()  # another id: the library lookup again
