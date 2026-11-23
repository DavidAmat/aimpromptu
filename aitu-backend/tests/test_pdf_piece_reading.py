"""A PDF read on the right device: the child process of a reading on the CPU (implementation 07,
Phase 6, the user's decision 6).

The readings use two golden pages of ``tests/omr/golden`` (made-up music) put in a PDF, as
``tests/omr/test_aitu_omr_golden.py`` does; they need ``AITU_OMR_MODELS``.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from aitu_backend.pdf_piece import cpu_worker, reading

REAL = os.environ.get("AITU_OMR_MODELS")
GOLDEN = Path(__file__).parent / "omr" / "golden"
needs_files = pytest.mark.skipif(
    not REAL or not Path(REAL).is_dir(), reason="AITU_OMR_MODELS does not name the networks' folder"
)


def _two_pages(tmp_path: Path) -> Path:
    import pymupdf

    pdf = pymupdf.open()
    for sid in ("golden-06-beams-frames", "golden-19-tuplets-bars"):
        png = GOLDEN / f"{sid}.png"
        pix = pymupdf.Pixmap(str(png))
        page = pdf.new_page(width=pix.width * 72 / 300, height=pix.height * 72 / 300)
        page.insert_image(page.rect, filename=str(png))
    path = tmp_path / "two.pdf"
    pdf.save(path)
    return path


def _few_cores() -> list[int]:
    """Two efficiency cores when the machine has them (the default's cores), else its first two."""
    available = sorted(os.sched_getaffinity(0))
    return [c for c in (16, 17) if c in available] or available[:2]


def test_the_cores_of_the_child() -> None:
    assert cpu_worker.cores_for([16, 17, 99], {0, 1, 16, 17}) == {16, 17}
    assert cpu_worker.cores_for([16, 17], {0, 1}) == {0, 1}  # a laptop without these cores


def test_the_device_chooses_the_path(monkeypatch: pytest.MonkeyPatch) -> None:
    called: list[str] = []
    monkeypatch.setattr(reading, "read_on_cpu", lambda *a, **k: called.append("cpu"))
    monkeypatch.setattr(reading, "read_on_gpu", lambda *a, **k: called.append("cuda"))
    monkeypatch.setattr(reading.networks, "device", lambda: "cpu")
    reading.read_pdf("x.pdf", [1])
    monkeypatch.setattr(reading.networks, "device", lambda: "cuda")
    reading.read_pdf("x.pdf", [1])
    assert called == ["cpu", "cuda"]


@needs_files
def test_a_cpu_reading_runs_in_a_child_on_its_cores(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The child reads exactly as the backend's own process would, on the asked cores and threads."""
    from aitu_backend.omr import app, reader
    from aitu_backend.pdf_piece import networks

    path = _two_pages(tmp_path)
    cores = _few_cores()
    monkeypatch.setenv("AITU_OMR_CPU_CORES", ",".join(map(str, cores)))
    monkeypatch.setenv("AITU_OMR_CPU_THREADS", "2")
    seen: list[tuple[int, int, int]] = []
    got = reading.read_on_cpu(path, [1, 2], on_page=lambda *p: seen.append(p))
    assert (got.device, got.cores, got.threads) == ("cpu", cores, 2)
    assert seen == [(1, 1, 2), (2, 2, 2)]

    here = reader.read_pdf(path, [1, 2], networks.load("cpu"), device="cpu")
    assert app.frames_text(app.to_frames(got.reading)[0]) == app.frames_text(
        app.to_frames(here.reading)[0]
    )
    assert app.pmn_body(app.to_notes(got.reading).notes) == app.pmn_body(
        app.to_notes(here.reading).notes
    )


@needs_files
def test_a_stopped_reading_kills_the_child(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    path = _two_pages(tmp_path)
    monkeypatch.setenv("AITU_OMR_CPU_CORES", ",".join(map(str, _few_cores())))
    monkeypatch.setenv("AITU_OMR_CPU_THREADS", "2")
    children = []
    real_popen = reading.subprocess.Popen

    def popen(*args, **kwargs):
        children.append(real_popen(*args, **kwargs))
        return children[-1]

    monkeypatch.setattr(reading.subprocess, "Popen", popen)

    def stop(page: int, done: int, total: int) -> None:
        raise KeyboardInterrupt("the user stopped it")

    with pytest.raises(KeyboardInterrupt):
        reading.read_on_cpu(path, [1, 2], on_page=stop)
    assert children and children[0].poll() is not None  # the child is gone
    assert not reading._cpu_lock.locked()


@needs_files
def test_a_failed_child_says_why(tmp_path: Path) -> None:
    with pytest.raises(reading.ReadingError, match="exit"):
        reading.read_on_cpu(tmp_path / "missing.pdf", [1])
