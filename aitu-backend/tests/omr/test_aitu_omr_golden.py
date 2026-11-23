"""The golden pages of the PDF sheet reader (plan 02c, section 4.2).

Made-up music, drawn by the research's renderers (``experiments/02c-E01-package/golden.py``): every case of plan 02 section 6.4 (beams, tuplets,
decoration notes, octava lines, clefs, key signatures, ties, two voices) and trill signs and small print in time. Each page, read by the one reader
path with the networks on the CPU, must give exactly the stored reading: the reading's F1 bars text and its extras, the F1 frames text and
``notes.pmn``. The networks are not in git: ``AITU_OMR_MODELS`` names their folder (the three files of ``aitu_backend.omr/models.json``); without it the
test is skipped. About 2 to 6 s per page on 4 CPU threads.
"""

from __future__ import annotations

import copy
import json
import os
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent / "golden"
FOLDER = os.environ.get("AITU_OMR_MODELS")
IDS = [s["id"] for s in json.loads((HERE / "samples.json").read_text())] if (HERE / "samples.json").exists() else []

pytestmark = pytest.mark.skipif(not FOLDER, reason="AITU_OMR_MODELS (the folder of the reader's networks) is not set")


def expected(reading) -> dict[str, str]:
    """What a golden page keeps of its reading, by file name ending."""
    from aitu_backend.omr import app
    from aitu_backend.omr import reading as rd

    d = rd.to_dict(copy.deepcopy(reading))
    d.pop("boxes", None)
    small = sorted(rd._key_text(rd.note_key(n)) for n in reading.sheet.notes if getattr(n, "print_small", False))
    if small:  # small print in time: F1 has no mark for it until plan 02c, phase 4 (``Note.print_small``)
        d["print_small"] = small
    fs, _ = app.to_frames(copy.deepcopy(reading))
    pmn = app.pmn_body(app.to_notes(copy.deepcopy(reading)).notes)
    return {"reading.f1": d.pop("f1"), "reading.json": json.dumps(d, indent=1, sort_keys=True, ensure_ascii=False) + "\n",
            "frames.f1": app.frames_text(fs), "notes.pmn": json.dumps(pmn, indent=1) + "\n"}


@pytest.fixture(scope="module")
def nets():
    from aitu_backend.omr import models

    return models.load(FOLDER, device="cpu")


@pytest.mark.parametrize("sid", IDS)
def test_golden_page_reads_as_stored(nets, sid):
    from PIL import Image

    from aitu_backend.omr import assembly, reader

    gray = np.asarray(Image.open(HERE / f"{sid}.png").convert("L"))
    got = expected(assembly.reading_of(reader.read_image(gray, nets).systems))
    for ext, text in got.items():
        assert text == (HERE / f"{sid}.{ext}").read_text(), f"{sid}.{ext} differs"


def test_a_pdf_of_golden_pages_reads_page_by_page(nets, tmp_path):
    """``read_pdf``: two golden pages put in a PDF at 20 px per staff space are drawn again at that size and read in order."""
    import pymupdf

    from aitu_backend.omr import reader

    pdf = pymupdf.open()
    for sid in IDS[:2]:
        png = HERE / f"{sid}.png"
        w, h = pymupdf.Pixmap(str(png)).width, pymupdf.Pixmap(str(png)).height
        page = pdf.new_page(width=w * 72 / 300, height=h * 72 / 300)
        page.insert_image(page.rect, filename=str(png))
    path = tmp_path / "two.pdf"
    pdf.save(path)
    seen = []
    out = reader.read_pdf(path, [1, 2], nets, on_page=lambda p, done, total: seen.append((p.page, done, total)))
    assert [p.page for p in out.pages] == [1, 2] and seen == [(1, 1, 2), (2, 2, 2)]
    assert out.space > 0 and all(p.times.network > 0 for p in out.pages)
    assert out.reading.sheet.notes
    # the staff size computed once (when the PDF is uploaded) and given again: the same reading
    again = reader.read_pdf(path, [2], nets, space=out.space)
    assert again.space == out.space
    assert expected(again.reading)["frames.f1"] == expected(reader.read_pdf(path, [2], nets).reading)["frames.f1"]
    with pytest.raises(ValueError):
        reader.read_pdf(path, [1], nets, space=0.0)
