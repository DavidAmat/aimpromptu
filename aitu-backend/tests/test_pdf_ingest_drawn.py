"""The ingest job on a PDF that is DRAWN here and goes through the real segmenter and the real skeleton decoder (implementation 09,
Phase 5): two pages of staves, a heading, a final bar in the middle of a page and a second heading below it. The reader is the fake
one of ``pdf_ingest_fakes`` (no weights), so the test shows the join: segments -> skeleton -> pages -> two pieces that split the
page the second work starts on.
"""

from __future__ import annotations

import os
import random
from pathlib import Path

import pymupdf
import pytest

from aitu_backend.db.users import ensure_master_user
from aitu_backend.pdf_ingest import job as ingest
from aitu_backend.pdf_ingest import state
from aitu_backend.pdf_piece import piece, reading
from aitu_backend.skeleton.text import tesseract_available
from aitu_backend.storage import paths

from test_pdf_ingest import READER, TESTS, part_of, projects

SS = 5.0  # staff space, points


def _system(page: pymupdf.Page, y0: float, final: bool = False, bars: int = 4) -> None:
    x0, x1 = 60.0, 535.0
    for top in (0.0, 11 * SS):
        for k in range(5):
            page.draw_line((x0, y0 + top + k * SS), (x1, y0 + top + k * SS), width=0.6)
    page.draw_line((x0, y0), (x0, y0 + 15 * SS), width=1.0)
    width = (x1 - x0) / bars
    rnd = random.Random(int(y0))
    for b in range(1, bars + 1):
        x = x0 + b * width
        if b == bars and final:  # the final bar: a thin and a thick line
            page.draw_line((x - 3, y0), (x - 3, y0 + 15 * SS), width=0.8)
            page.draw_line((x, y0), (x, y0 + 15 * SS), width=2.4)
        else:
            page.draw_line((x, y0), (x, y0 + 15 * SS), width=0.8)
        for n in range(4):
            nx = x0 + (b - 1) * width + 12 + n * (width - 20) / 4
            for top in (0.0, 11 * SS):
                ny = y0 + top + rnd.randint(0, 8) * SS / 2
                page.draw_oval(pymupdf.Rect(nx - 3.2, ny - 2.4, nx + 3.2, ny + 2.4), fill=(0, 0, 0))
                page.draw_line((nx + 3, ny), (nx + 3, ny - 17), width=0.7)


def drawn_book(path: Path) -> None:
    doc = pymupdf.open()
    first = doc.new_page(width=595, height=842)
    first.insert_text((200, 70), "NOCTURNE", fontsize=28)
    first.insert_text((250, 100), "Op. 9  No. 1", fontsize=14)
    for y in (140, 260, 380, 500, 620):
        _system(first, y)
    second = doc.new_page(width=595, height=842)
    for y in (60, 180):
        _system(second, y)
    _system(second, 300, final=True)  # the first work ends here, in the middle of the page
    second.insert_text((200, 430), "MAZURKA", fontsize=28)  # and a second heading starts below it
    second.insert_text((250, 455), "Op. 7  No. 2", fontsize=14)
    for y in (490, 610):
        _system(second, y)
    _system(second, 730, final=True)
    doc.save(path)


needs_tesseract = pytest.mark.skipif(
    not tesseract_available(),
    reason="Tesseract (tesserocr and its language data: AITU_TESSEROCR_PATH, AITU_TESSDATA) for the headings",
)


@pytest.fixture
def real(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    paths.ensure_database_tree()
    ensure_master_user()
    monkeypatch.setattr(reading, "READER", READER)
    monkeypatch.setattr(reading.networks, "check", lambda: Path("/weights"))
    monkeypatch.setattr(
        reading.networks, "readers_that_fit", lambda *a, **k: 64
    )  # not this machine's load
    monkeypatch.setattr("aitu_backend.pdf_piece.room.processes", lambda *a, **k: 8)
    monkeypatch.setattr("aitu_backend.pdf_piece.room.over", lambda now: None)
    monkeypatch.setenv("PYTHONPATH", TESTS)
    monkeypatch.setenv(
        "AITU_OMR_CPU_CORES", ",".join(map(str, sorted(os.sched_getaffinity(0))[-4:]))
    )
    monkeypatch.setenv("AITU_OMR_CPU_WORKERS", "2")
    monkeypatch.setenv("AITU_OMR_CPU_THREADS", "1")
    monkeypatch.delenv("FAKE_LLM_MODE", raising=False)
    pdf = tmp_path / "drawn.pdf"
    drawn_book(pdf)
    return pdf


def run(pdf: Path, **options) -> str:
    return ingest.create(
        pdf,
        library_path="Test/drawn.pdf",
        device="cpu",
        processes=2,
        skeleton_workers=2,
        title_prefix="09 trial ",
        llm_reader="pdf_ingest_fakes:llm",
        **options,
    )


@needs_tesseract
def test_a_drawn_book_goes_through_the_real_segmenter_and_the_real_skeleton(real: Path) -> None:
    """Real segmenter, real signals and Tesseract, the LLM stage with a fake model that answers the two headings: the work that starts
    in the middle of page 2 gets the pages and the líneas below its heading, the first work the ones above it.
    """
    job_id = run(real, structure="llm")
    assert ingest.run_job(job_id) == "done"
    job = state.JobDir(job_id)
    pages = job.read_pages()
    assert [len(pages[p]["lineas"]) for p in (1, 2)] == [
        5,
        6,
    ]  # the real segmenter found every staff system
    sk = state.read_json(job.skeleton_file)
    assert sk["splitter"] == "llm"
    assert [
        (w["start"]["page"], w["start"]["linea"], w["end"]["page"], w["end"]["linea"])
        for w in sk["works"]
    ] == [(1, 1, 2, 3), (2, 4, 2, 6)]
    assert [w["printed"]["title"] for w in sk["works"]] == ["NOCTURNE", "MAZURKA"]
    assert sk["pdf"] == "Test/drawn.pdf"  # the library path, not the job's copy
    assert len(projects()) == 2
    one, two = piece.info(part_of(job_id, 1)), piece.info(part_of(job_id, 2))
    assert (one["pages"], two["pages"]) == (2, 1)
    assert (
        one["read"]["lineas"] == 8 and two["read"]["lineas"] == 3
    )  # every línea in exactly one piece
    assert two["book"]["bookPages"] == [2, 2] and two["book"]["span"]["start"] == {
        "page": 1,
        "linea": 4,
    }


@needs_tesseract
def test_the_llm_failing_on_a_drawn_book_keeps_the_decoders_skeleton(
    real: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_LLM_MODE", "fail")
    job_id = run(real, structure="llm")
    assert ingest.run_job(job_id) == "done"
    rep = ingest.report(job_id)
    assert rep["splitter"] == "decoder" and "could not be asked" in rep["llm_failure"]
    assert len(rep["works"]) >= 1 and rep["works"][0]["notes"] > 0


@needs_tesseract
def test_the_decoder_stage_with_a_library_path_gives_the_same_json_as_the_real_path(
    tmp_path: Path,
) -> None:
    """``decoder_stage(rel=...)`` on a copy reads composer, genre and file name from ``rel``; without ``rel`` nothing changes."""
    from aitu_backend.skeleton import decoder_stage
    from aitu_backend.ocr.core.pdfs import PARTITURAS

    pdf = tmp_path / "copy.pdf"
    drawn_book(pdf)
    plain = decoder_stage(pdf).skeleton.to_json()
    again = decoder_stage(pdf, rel=None).skeleton.to_json()
    for sk in (plain, again):
        sk.pop("timing_s")
    assert plain == again and plain["pdf"] == str(pdf)
    named = decoder_stage(pdf, rel="Chopin/nocturnes/nocturne_op9_no1.pdf").skeleton
    assert (
        named.pdf == "Chopin/nocturnes/nocturne_op9_no1.pdf"
        and named.file_hint.genre == "nocturne"
        and named.file_hint.opus == "9"
    )
    assert named.works[0].derived["composer"] == "Chopin"
    _ = PARTITURAS
