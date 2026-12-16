"""A PDF read in a child process on the right device (implementation 08, Phase 5; the cores of implementation 07,
decision 6).

The readings use a made-up PDF: two annotations of ``tests/data/pdf_piece/`` drawn by the app's engine, one page each.
The reader reads such a page back to its own annotation. They need the reader's weights (``AITU_OMR_MODELS``, its
``ocr08`` folder); without them they are skipped. Each reading takes about a minute on the CPU.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from aitu_backend.pdf_piece import networks, reading, worker

DATA = Path(__file__).parent / "data" / "pdf_piece"
TWO = ("02-grupos-concerto1-semicorcheas.ann", "05-alteraciones-ballade1-dobles-sostenidos.ann")


def _weights() -> bool:
    try:
        networks.check()
    except networks.NetworksError:
        return False
    return True


needs_files = pytest.mark.skipif(
    not _weights(), reason="the reader's weights (AITU_OMR_MODELS/ocr08)"
)


def drawn_pdf(tmp_path: Path, names=TWO) -> Path:
    """One page per annotation, drawn by the engine as the app draws a printed sheet."""
    import pymupdf

    from aitu_backend.ocr.core.second_pass import second_pass
    from aitu_backend.sheet.engrave.frames import Options, render_frames

    out = pymupdf.open()
    for name in names:
        sheet = second_pass([(DATA / name).read_text()]).sheet
        svg = render_frames(sheet, Options(width=900)).svg
        page = pymupdf.open(
            "pdf", pymupdf.open(stream=svg.encode(), filetype="svg").convert_to_pdf()
        )
        out.insert_pdf(page)
    path = tmp_path / "drawn.pdf"
    out.save(path)
    return path


def _few_cores() -> list[int]:
    """Four efficiency cores when the machine has them (the default's cores), else its first four."""
    available = sorted(os.sched_getaffinity(0))
    return [c for c in (16, 17, 18, 19) if c in available] or available[:4]


def test_the_cores_of_the_child() -> None:
    assert worker.cores_for([16, 17, 99], {0, 1, 16, 17}) == {16, 17}
    assert worker.cores_for([16, 17], {0, 1}) == {0, 1}  # a laptop without these cores


def test_the_device_chooses_the_child(monkeypatch: pytest.MonkeyPatch) -> None:
    runs: list[str] = []
    monkeypatch.setattr(reading.networks, "check", lambda: Path("/weights"))
    monkeypatch.setattr(
        reading, "_run", lambda path, pages, on, where, on_page, **_options: runs.append(on)
    )
    monkeypatch.setattr(reading.networks, "device", lambda: "cpu")
    reading.read_pdf("x.pdf", [1])
    monkeypatch.setattr(reading.networks, "device", lambda: "cuda")
    reading.read_pdf("x.pdf", [1])
    reading.read_pdf("x.pdf", [1], device="cpu")
    assert runs == ["cpu", "cuda", "cpu"]


def test_no_weights_says_what_to_do(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AITU_OCR_MODELS", raising=False)
    monkeypatch.delenv("AITU_OMR_MODELS", raising=False)
    with pytest.raises(networks.NetworksError, match="AITU_OMR_MODELS"):
        reading.read_pdf("x.pdf", [1])


@needs_files
def test_a_reading_runs_in_a_child_on_its_cores_and_reads_the_print(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    path = drawn_pdf(tmp_path)
    cores = _few_cores()
    monkeypatch.setenv("AITU_OMR_CPU_CORES", ",".join(map(str, cores)))
    monkeypatch.setenv("AITU_OMR_CPU_THREADS", "3")
    seen: list[tuple[int, int, int]] = []
    got = reading.read_pdf(path, [1, 2], device="cpu", on_page=lambda *p: seen.append(p))
    assert (got.device, got.cores, got.threads) == ("cpu", cores, 3)
    assert seen == [(1, 1, 2), (2, 2, 2)]
    assert [(ln.page, ln.linea, ln.error) for ln in got.lineas] == [(1, 1, None), (2, 1, None)]

    from aitu_backend.ocr.core.second_pass import second_pass
    from aitu_backend.ocr.reader import piece

    def notes(text: str) -> list[tuple[int, int, int]]:
        return [(s.midi, round(s.on_ms), s.hand) for s in second_pass([text]).sounding]

    for ln, name in zip(got.lineas, TWO):
        assert notes(ln.ann) == notes(
            (DATA / name).read_text()
        )  # the print read back, note for note
    assert len(piece(got.lineas).sounding) > 40


#: Where the lab keeps its data and its code: a reading in the app opens no file there (in the container they do not exist).
LAB_PLACES = ("/mnt/ssd2/aimpromptu/ocr", str(Path(__file__).resolve().parents[1] / "ocr"))


@needs_files
def test_a_reading_opens_no_file_of_the_lab(tmp_path: Path) -> None:
    import sys

    from aitu_backend.ocr.reader import Reader

    path = drawn_pdf(tmp_path, names=TWO[:1])
    opened: list[str] = []
    watching = [True]

    def hook(event: str, args: tuple) -> None:
        if watching[0] and event == "open" and isinstance(args[0], (str, os.PathLike)):
            opened.append(os.fspath(args[0]))

    sys.addaudithook(hook)  # it cannot be removed: ``watching`` turns it off
    try:
        lineas = Reader("cpu", 3).page(path, 1)
    finally:
        watching[0] = False
    assert [ln.error for ln in lineas] == [None]
    assert [p for p in opened if p.startswith(LAB_PLACES)] == []


@needs_files
def test_a_stopped_reading_kills_the_child(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    path = drawn_pdf(tmp_path)
    monkeypatch.setenv("AITU_OMR_CPU_CORES", ",".join(map(str, _few_cores())))
    monkeypatch.setenv("AITU_OMR_CPU_THREADS", "3")
    children = []
    real_popen = reading.subprocess.Popen

    def popen(*args, **kwargs):
        children.append(real_popen(*args, **kwargs))
        return children[-1]

    monkeypatch.setattr(reading.subprocess, "Popen", popen)

    def stop(page: int, done: int, total: int) -> None:
        raise KeyboardInterrupt("the user stopped it")

    with pytest.raises(KeyboardInterrupt):
        reading.read_pdf(path, [1, 2], device="cpu", on_page=stop)
    assert children and children[0].poll() is not None  # the child is gone
    assert not reading._cpu_lock.locked()


@needs_files
def test_a_failed_child_says_why(tmp_path: Path) -> None:
    with pytest.raises(reading.ReadingError, match="exit"):
        reading.read_pdf(tmp_path / "missing.pdf", [1], device="cpu")
