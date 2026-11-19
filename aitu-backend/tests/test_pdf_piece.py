"""A piece made from a PDF (implementation 07, Phase 7): the upload, the page pictures, the reading job, what it
writes, the sheet kept as printed through the edits of the Sheet tab, the AI refused, the piano sound.

The readings are the golden pages of the reader (``tests/omr/golden/``, made-up music): most tests write a golden
reading into a PDF piece (``piece.write``), or give the job a reader that answers it, so they need no network.
The last test reads a made-up PDF with the networks on the CPU (skipped without ``AITU_OMR_MODELS``).
"""

from __future__ import annotations

import io
import json
import os
import time
import wave
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
import pymupdf
import pytest
from fastapi.testclient import TestClient

from aitu_backend.audio import store as audio_store
from aitu_backend.main import create_app
from aitu_backend.matrix.keys import LOWEST_MIDI
from aitu_backend.omr import app as omr_app
from aitu_backend.omr import reading as omr_reading
from aitu_backend.part_sheet import build, printed
from aitu_backend.part_sheet import store as sheet_store
from aitu_backend.pdf_piece import networks, piece, sound
from aitu_backend.pdf_piece import reading as pdf_reading
from aitu_backend.pieces import status
from aitu_backend.pmn import events_file
from aitu_backend.sheet.sheet import f1
from aitu_backend.sheet.sheet.data import carry_extras
from aitu_backend.sheet.sheet.frames import check, printed_columns
from aitu_backend.storage import bundle, paths
from aitu_backend.transcription import jobs, pipeline, split_cache

GOLDEN = Path(__file__).resolve().parent / "omr" / "golden"
IDS = sorted(p.name[: -len(".frames.f1")] for p in GOLDEN.glob("*.frames.f1"))
#: Two pages with what a print holds most: tuplets (19), small print in time and fast runs (28), decoration notes (9),
#: two voices (22), trills (25).
RICH = [
    "golden-09-graces-bars",
    "golden-19-tuplets-bars",
    "golden-22-two_voices-verovio",
    "golden-25-ties-verovio-trills",
    "golden-28-beams-bars-small",
]


def golden_reading(sid: str) -> Any:
    extras = json.loads((GOLDEN / f"{sid}.reading.json").read_text())
    return omr_reading.from_dict({"f1": (GOLDEN / f"{sid}.reading.f1").read_text(), **extras})


def golden_notes(sid: str) -> Any:
    return events_file.read_piece(GOLDEN / f"{sid}.notes.pmn").notes.live()


def golden_sheet(sid: str) -> Any:
    sheet = f1.read((GOLDEN / f"{sid}.frames.f1").read_text())
    sheet.printed = True
    return sheet


def a_pdf(pages: int = 3, ids: list[str] | None = None) -> bytes:
    """A made-up PDF: golden pages at 300 dpi (``ids``), or pages of text."""
    doc = pymupdf.open()
    for k in range(pages if ids is None else len(ids)):
        if ids is None:
            page = doc.new_page(width=595, height=842)
            page.insert_text((72, 72), f"Page {k + 1}")
        else:
            png = GOLDEN / f"{ids[k]}.png"
            pix = pymupdf.Pixmap(str(png))
            page = doc.new_page(width=pix.width * 72 / 300, height=pix.height * 72 / 300)
            page.insert_image(page.rect, filename=str(png))
    return doc.tobytes()


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setattr(paths, "backend_root", lambda: tmp_path)
    paths.ensure_database_tree()
    split_cache.forget()
    return TestClient(create_app())


def upload(client: TestClient, data: bytes | None = None, name: str = "Nocturne.pdf") -> dict:
    response = client.post(
        "/pdf/upload", files={"file": (name, io.BytesIO(data or a_pdf()), "application/pdf")}
    )
    assert response.status_code == 201, response.text
    return response.json()


def written(client: TestClient, sid: str = "golden-28-beams-bars-small") -> str:
    """A PDF piece holding the golden reading ``sid``, as the job writes it."""
    made = upload(client)
    piece.write(made["partId"], golden_reading(sid), pages=[1])
    return made["partId"]


def drawn(client: TestClient, part: str) -> dict:
    response = client.get(f"/sheet/{part}", params={"width": 120})
    assert response.status_code == 200, response.text
    return response.json()


def by_ref(body: dict) -> dict[str, dict]:
    return {n["ref"]: n for n in body["notes"]}


def settle(job_id: str) -> Any:
    for _ in range(600):
        found = jobs.get(job_id)
        if found is not None and found.finished:
            return found
        time.sleep(0.05)
    raise AssertionError("the job did not end")


# ------------------------------------------------------------------ the reader's sheet and the app's rules


def test_the_golden_readings_give_their_golden_files() -> None:
    """The loader of these tests: a golden reading gives the golden ``frames.f1`` and ``notes.pmn``."""
    for sid in IDS:
        sheet, _ = omr_app.to_frames(golden_reading(sid))
        assert (
            f1.write(sheet, mode="frames").strip()
            == (GOLDEN / f"{sid}.frames.f1").read_text().strip()
        ), sid
        notes = omr_app.to_notes(golden_reading(sid)).notes
        assert np.allclose(notes.on_ms, golden_notes(sid).on_ms, atol=1e-3), sid


def test_the_print_columns_are_the_readers_columns() -> None:
    """``frames.printed_columns`` on ``notes.pmn`` puts every note at the column of the reader's sheet (30 of 30
    pages; the app's own rule, D-04, misses 85 of their 896 notes)."""
    for sid in IDS:
        notes = golden_notes(sid)
        sheet = golden_sheet(sid)
        at = Counter(zip(printed_columns(notes.on_ms).tolist(), (notes.key + LOWEST_MIDI).tolist()))
        assert at == Counter((n.frame, n.midi) for n in sheet.notes), sid


def test_a_printed_sheet_laid_again_on_its_notes_is_itself() -> None:
    for sid in IDS:
        sheet = golden_sheet(sid)
        again = build.reapply(golden_sheet(sid), golden_notes(sid))
        assert f1.write(again, mode="frames") == f1.write(sheet, mode="frames"), sid
        assert again.printed


def test_the_printed_mark_is_written_read_and_carried() -> None:
    sheet = golden_sheet(IDS[0])
    text = f1.write(sheet, mode="frames")
    assert text.splitlines()[0].endswith(" printed=1") and build.is_printed(text)
    assert f1.read(text).printed and not f1.read(text.replace(" printed=1", "")).printed
    assert carry_extras(sheet, f1.read(text.replace(" printed=1", ""))).printed
    assert not build.is_printed("# aitu-sheet {}\nF1 frames frameMs=40 quarterMs=500\n")


def test_hands_of_a_printed_sheet_find_every_note() -> None:
    for sid in RICH:
        notes = golden_notes(sid)
        hands = build.hands_of_sheet(golden_sheet(sid), notes)
        assert len(hands) == len(notes), sid


def test_a_note_new_to_a_printed_sheet_takes_the_rule_and_the_others_stay() -> None:
    sid = "golden-28-beams-bars-small"
    notes = golden_notes(sid)
    sheet = golden_sheet(sid)
    later = notes.copy()
    # one more note, a C2 in the left hand at 3 s (no note there)
    added = later.__class__.build(
        key=[*later.key.tolist(), 36 - LOWEST_MIDI],
        on_ms=[*later.on_ms.tolist(), 3000.0],
        len_ms=[*later.len_ms.tolist(), 500.0],
        hand=[*later.hand.tolist(), 2],
    )
    again = build.reapply(sheet, added)
    old = {(n.frame, n.midi, n.staff): n for n in sheet.notes}
    new = {(n.frame, n.midi, n.staff): n for n in again.notes}
    assert set(new) - set(old) == {(75, 36, 2)}
    for k, n in old.items():
        m = new[k]
        assert (m.figure, m.grace, m.beam is None, m.print_small, m.step, m.alter) == (
            n.figure,
            n.grace,
            n.beam is None,
            n.print_small,
            n.step,
            n.alter,
        ), k
    assert new[(75, 36, 2)].figure is not None
    assert not check(again)


# ------------------------------------------------------------------ the upload and the pages


def test_an_upload_makes_a_pdf_project_with_no_notes(client: TestClient) -> None:
    made = upload(client, a_pdf(3), name="Chopin Nocturne.pdf")
    assert made["pages"] == 3 and made["title"] == "Chopin Nocturne"
    part = made["partId"]
    assert audio_store.read_metadata(part).source.value == "pdf"
    assert paths.pdf_source_path(part).is_file()
    info = client.get(f"/pdf/{part}").json()
    assert (
        info["pages"] == 3 and info["fileName"] == "Chopin Nocturne.pdf" and info["jobId"] is None
    )
    now = status.piece_status(part)
    assert now.scratch and now.resume == "source" and now.step("source").state == "ready"
    assert not now.step("sheet").enabled
    rows = client.get("/projects").json()
    assert any(row["id"] == made["projectId"] for row in rows)


def test_a_page_picture(client: TestClient) -> None:
    part = upload(client)["partId"]
    response = client.get(f"/pdf/{part}/pages/2.png", params={"width": 200})
    assert response.status_code == 200 and response.headers["content-type"] == "image/png"
    assert pymupdf.Pixmap(response.content).width == 200
    assert client.get(f"/pdf/{part}/pages/4.png").status_code == 404


@pytest.mark.parametrize(
    ("data", "name", "words"),
    [
        (b"not a pdf at all", "a.pdf", "not a PDF"),
        (b"%PDF-1.7\n broken", "a.pdf", "not a PDF that can be read"),
        (None, "song.mp3", "not a PDF file"),
    ],
)
def test_an_upload_that_is_not_a_pdf_is_refused(
    client: TestClient, data: bytes | None, name: str, words: str
) -> None:
    response = client.post(
        "/pdf/upload", files={"file": (name, io.BytesIO(data or a_pdf(1)), "application/pdf")}
    )
    assert response.status_code == 422 and words in response.json()["detail"]
    assert not list(paths.tmp_dir().glob(".upload-*"))


def test_an_upload_larger_than_the_limit_is_refused(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(piece, "MAX_BYTES", 1000)
    response = client.post(
        "/pdf/upload", files={"file": ("big.pdf", io.BytesIO(a_pdf(3)), "application/pdf")}
    )
    assert response.status_code == 422 and "larger than" in response.json()["detail"]


def test_the_pages_a_user_chooses() -> None:
    assert piece.pages_of("1-3, 5", 8) == [1, 2, 3, 5]
    assert piece.pages_of([4, 2, 2], 8) == [2, 4]
    for bad in ("", "0", "3-1", "9", "a"):
        with pytest.raises(ValueError):
            piece.pages_of(bad, 8)


def test_a_piece_not_made_from_a_pdf_has_no_pdf(client: TestClient) -> None:
    uuid = audio_store.create("Song", audio_store.AudioSource.UPLOAD, "wav").uuid
    assert client.get(f"/pdf/{uuid}").status_code == 404


# ------------------------------------------------------------------ the job


def fake_reader(
    monkeypatch: pytest.MonkeyPatch, sid: str, *, stop_after: int | None = None
) -> list[tuple]:
    """The job's reader answers the golden reading ``sid`` after calling ``on_page`` for each page; with
    ``stop_after`` the user presses Stop during that page."""
    seen: list[tuple] = []

    def read_pdf(path, pages, *, space=None, on_page=None):
        for k, page in enumerate(pages, 1):
            seen.append((page, k, len(pages)))
            if stop_after is not None and k == stop_after:
                for part in list(piece._stops):
                    piece.stop(part)
            if on_page is not None:
                on_page(page, k, len(pages))
        return pdf_reading.PdfReading(golden_reading(sid), "cpu", 0.5, [16], 4)

    monkeypatch.setattr(pdf_reading, "read_pdf", read_pdf)
    monkeypatch.setattr(networks, "check", lambda: {})
    monkeypatch.setattr(networks, "device", lambda: "cpu")
    return seen


def test_the_job_reads_the_pages_and_writes_the_piece(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    sid = "golden-28-beams-bars-small"
    seen = fake_reader(monkeypatch, sid)
    made = upload(client, a_pdf(4))
    part = made["partId"]
    response = client.post(f"/pdf/{part}/read", json={"pages": "2-3"})
    assert response.status_code == 202, response.text
    assert response.json()["pages"] == [2, 3] and response.json()["device"] == "cpu"
    done = settle(response.json()["jobId"])
    assert done.status == "done", done.error
    assert seen == [(2, 1, 2), (3, 2, 2)]
    stages = [payload.get("stage") for _, payload in done.frames if isinstance(payload, dict)]
    assert {"measure", "read", "write"} <= set(stages)
    assert done.summary["notes"] == len(golden_notes(sid)) and done.summary["problems"] == 0

    # notes.pmn: the reader's notes, its hands saved as a whole
    stored = pipeline.load_note_events(part)
    assert stored.header.engine == piece.ENGINE
    assert stored.header.hands_notes_revision == stored.header.notes_revision == 1
    live = events_file.notes_from_events(stored.events).live()
    ours = golden_notes(sid)
    assert len(live) == len(ours) and np.allclose(
        np.sort(live.on_ms), np.sort(ours.on_ms), atol=0.051
    )
    assert (live.hand != 0).all()

    # sheet.f1: the reader's frames text, marked printed, for the notes' handsRevision
    kept = sheet_store.load(part)
    assert kept.record.printed and kept.record.decided
    assert kept.record.hands_revision == stored.header.hands_revision
    assert kept.text.strip() == f1.write(golden_sheet(sid), mode="frames").strip()

    # the page: only the Sheet step, drawn as printed, the AI not offered
    now = status.piece_status(part)
    assert now.scratch and now.resume == "sheet"
    body = drawn(client, part)
    assert body["printed"] is True and body["stale"] is False
    assert body["llm"]["canRun"] is False and body["llm"]["available"] is False
    assert len(body["notes"]) == len(golden_sheet(sid).notes)
    assert all(n["end"] is not None for n in body["notes"])
    info = client.get(f"/pdf/{part}").json()
    assert info["read"]["pages"] == [2, 3] and info["read"]["notes"] == len(ours)


def test_a_second_reading_replaces_the_first(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_reader(monkeypatch, "golden-19-tuplets-bars")
    part = upload(client)["partId"]
    assert (
        settle(client.post(f"/pdf/{part}/read", json={"pages": [1]}).json()["jobId"]).status
        == "done"
    )
    fake_reader(monkeypatch, "golden-09-graces-bars")
    assert (
        settle(client.post(f"/pdf/{part}/read", json={"pages": [2]}).json()["jobId"]).status
        == "done"
    )
    stored = pipeline.load_note_events(part)
    assert stored.header.notes_revision == 2
    assert len(events_file.notes_from_events(stored.events).live()) == len(
        golden_notes("golden-09-graces-bars")
    )
    assert (
        sheet_store.load(part).text.strip()
        == f1.write(golden_sheet("golden-09-graces-bars"), mode="frames").strip()
    )


def test_a_stopped_reading_writes_nothing(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_reader(monkeypatch, "golden-19-tuplets-bars", stop_after=1)
    part = upload(client)["partId"]
    done = settle(client.post(f"/pdf/{part}/read", json={"pages": "1-3"}).json()["jobId"])
    assert done.status == "error" and "stopped" in done.error
    assert not pipeline.has_events(part) and sheet_store.load(part) is None
    assert client.post(f"/pdf/{part}/read/stop").json() == {"stopped": False}


def test_a_page_the_reader_fails_on_is_named_in_plain_words(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Phase 8: the reader fails on a page with no staves (a fault of the reader, for the research); the job says
    which page, in the user's words, and writes nothing."""

    def read_pdf(path, pages, *, space=None, on_page=None):
        on_page(pages[0], 1, len(pages))
        raise TypeError("can't convert np.ndarray of type numpy.object_")

    monkeypatch.setattr(pdf_reading, "read_pdf", read_pdf)
    monkeypatch.setattr(networks, "check", lambda: {})
    monkeypatch.setattr(networks, "device", lambda: "cpu")
    part = upload(client)["partId"]
    done = settle(client.post(f"/pdf/{part}/read", json={"pages": "2-3"}).json()["jobId"])
    assert done.status == "error"
    assert done.error.startswith("Page 3 could not be read.") and "numpy" not in done.error
    assert not pipeline.has_events(part) and sheet_store.load(part) is None


def test_a_reading_with_no_networks_says_what_to_do(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("AITU_OMR_MODELS", raising=False)
    part = upload(client)["partId"]
    response = client.post(f"/pdf/{part}/read", json={"pages": [1]})
    assert response.status_code == 503 and "AITU_OMR_MODELS" in response.json()["detail"]
    assert client.post(f"/pdf/{part}/read", json={"pages": [9]}).status_code == 400


# ------------------------------------------------------------------ the Sheet tab: kept as printed


def unchanged_but(
    before: dict, after: dict, refs: set[str], fields=("figure", "grace", "beam", "pitch", "hand")
) -> None:
    """Every note of ``before`` but ``refs`` is drawn as before (the beam groups may be numbered again)."""
    a, b = by_ref(before), by_ref(after)
    for ref, n in a.items():
        if ref in refs:
            continue
        m = b[ref]
        for name in fields:
            if name == "beam":
                assert (n["beam"] is None) == (m["beam"] is None), (ref, name)
            else:
                assert n[name] == m[name], (ref, name)


def test_a_figure_edit_changes_that_note_only_and_undo_gives_the_print_back(
    client: TestClient,
) -> None:
    part = written(client, "golden-19-tuplets-bars")
    before = drawn(client, part)
    text = sheet_store.load(part).text
    one = (
        next(n for n in before["notes"] if n["figure"] == 8 and n["beam"] is None)
        if any(n["figure"] == 8 and n["beam"] is None for n in before["notes"])
        else before["notes"][0]
    )
    figure = 2 if one["figure"] != 2 else 4
    response = client.post(
        f"/sheet/{part}/reading",
        params={"width": 120},
        json={"action": "figure", "notes": [one["ref"]], "value": figure},
    )
    assert response.status_code == 200, response.text
    after = response.json()
    assert by_ref(after)[one["ref"]]["figure"] == figure
    unchanged_but(before, after, {one["ref"]}, fields=("grace", "pitch", "hand"))
    changed = [
        r
        for r, n in by_ref(before).items()
        if r != one["ref"] and n["figure"] != by_ref(after)[r]["figure"]
    ]
    assert changed == []
    assert after["printed"] is True and sheet_store.load(part).record.printed
    back = client.post(f"/sheet/{part}/undo", params={"width": 120}).json()
    assert [n["figure"] for n in back["notes"]] == [n["figure"] for n in before["notes"]]
    assert sheet_store.load(part).text == text


def test_a_hand_move_keeps_the_rest_of_the_print(client: TestClient) -> None:
    part = written(client, "golden-28-beams-bars-small")
    before = drawn(client, part)
    one = next(n for n in before["notes"] if n["hand"] == "right" and n["beam"] is not None)
    response = client.post(
        f"/sheet/{part}/hands", params={"width": 120}, json={"notes": [one["ref"]], "hand": "left"}
    )
    assert response.status_code == 200, response.text
    after = response.json()
    assert response.json()["moved"] == 1 and by_ref(after)[one["ref"]]["hand"] == "left"
    unchanged_but(before, after, {one["ref"]}, fields=("figure", "grace", "pitch"))
    stored = pipeline.load_note_events(part)
    hands = Counter(e.hand for e in stored.events if not e.removed)
    assert hands["left"] == sum(1 for n in after["notes"] if n["hand"] == "left")


def test_a_note_taken_off_and_a_note_added_keep_the_rest_of_the_print(client: TestClient) -> None:
    part = written(client, "golden-09-graces-bars")
    before = drawn(client, part)
    gone = before["notes"][3]["ref"]
    response = client.post(f"/sheet/{part}/remove", params={"width": 120}, json={"notes": [gone]})
    assert response.status_code == 200, response.text
    after = response.json()
    assert gone not in by_ref(after) and len(after["notes"]) == len(before["notes"]) - 1
    unchanged_but({"notes": [n for n in before["notes"] if n["ref"] != gone]}, after, set())
    last = max(int(n["ref"].split(":")[0]) for n in after["notes"])
    response = client.post(
        f"/sheet/{part}/add",
        params={"width": 120},
        json={"frame": last + 25, "midi": 40, "hand": "left"},
    )
    assert response.status_code == 200, response.text
    added = response.json()
    assert f"{last + 25}:40" in by_ref(added)
    unchanged_but(after, added, set())


def marks(part: str, start: int = 0, end: int | None = None) -> Counter:
    """What the print decided for the notes of the stored sheet in ``[start, end)``, as a multiset."""
    sheet = f1.read(sheet_store.load(part).text)
    return Counter(
        (n.figure, n.grace, n.print_small, n.ornaments, n.trill_acc, n.staff)
        for n in sheet.notes
        if n.frame >= start and (end is None or n.frame < end)
    )


@pytest.mark.parametrize("sid", ["golden-28-beams-bars-small", "golden-25-ties-verovio-trills"])
def test_transposing_the_notes_keeps_the_print(client: TestClient, sid: str) -> None:
    part = written(client, sid)
    before = marks(part)
    response = client.post(f"/sheet/{part}/transpose", params={"width": 120}, json={"semitones": 2})
    assert response.status_code == 200, response.text
    assert marks(part) == before
    assert f1.read(sheet_store.load(part).text).printed


def test_taking_a_stretch_out_keeps_the_print_around_it(client: TestClient) -> None:
    part = written(client, "golden-19-tuplets-bars")
    sheet = f1.read(sheet_store.load(part).text)
    frames = sorted({n.frame for n in sheet.notes})
    cut, stop = frames[len(frames) // 3], frames[len(frames) // 2]
    before, after = marks(part, 0, cut), marks(part, stop)
    response = client.post(
        f"/sheet/{part}/take-out", params={"width": 120}, json={"start": cut, "end": stop}
    )
    assert response.status_code == 200, response.text
    assert marks(part, 0, cut) == before
    assert marks(part, cut) == after


def test_an_armadura_change_keeps_the_figures_and_respells(client: TestClient) -> None:
    part = written(client, "golden-14-alterations-verovio")
    before = marks(part)
    response = client.post(
        f"/sheet/{part}/reading",
        params={"width": 120},
        json={"action": "key", "start": 0, "end": 10_000, "value": 4},
    )
    assert response.status_code == 200, response.text
    assert marks(part) == before
    sheet = f1.read(sheet_store.load(part).text)
    assert sheet.key == 4 or (sheet.key_changes and sheet.key_changes[0][1] == 4)


def test_a_passage_pasted_into_a_pdf_piece_keeps_the_print(client: TestClient) -> None:
    """A copy of its own first bar pasted at its end: the print stays on the notes that were there, and the piece
    still plays its piano sound."""
    part = written(client, "golden-19-tuplets-bars")
    before = marks(part)
    end_ms = max(e.end for e in pipeline.load_note_events(part).events) * 1000
    response = client.post(
        f"/sheet/{part}/paste",
        params={"width": 120},
        json={"source": {"part": part, "fromMs": 0, "toMs": 1000}, "atMs": round(end_ms + 500)},
    )
    assert response.status_code == 200, response.text
    sheet = f1.read(sheet_store.load(part).text)
    assert sheet.printed
    last = round((end_ms + 500) / 40)
    assert marks(part, 0, last) == before
    assert any(n.frame >= last for n in sheet.notes)
    assert not bundle.read_timeline(part).audio and status.piece_status(part).scratch
    assert client.get(f"/audio/{part}/file").headers["content-type"] == "audio/wav"
    assert len(list(paths.pdf_dir(part).glob("sound-*.wav"))) == 1


def test_the_ai_does_not_write_a_printed_sheet(client: TestClient) -> None:
    part = written(client)
    for path, body in (
        ("llm", None),
        ("llm/stretch", {"start": 0, "end": 10, "instruction": "simpler"}),
        ("llm/level", {"start": 0, "end": 10}),
        ("llm/level-copy", {}),
        ("llm/style", {"start": 0, "end": 10, "passages": [[20, 30]]}),
        ("llm/runs/r1/continue", None),
        ("llm/runs/r1/batches/0/again", {"words": "again"}),
    ):
        response = client.post(f"/sheet/{part}/{path}", json=body)
        assert response.status_code == 409 and "PDF" in response.json()["detail"], (
            path,
            response.text,
        )


# ------------------------------------------------------------------ the sound


def test_the_piano_sound_of_the_notes() -> None:
    notes = golden_notes("golden-28-beams-bars-small")
    samples = sound.synthesize(notes)
    end = float(np.max(notes.on_ms + notes.len_ms)) / 1000
    assert abs(len(samples) / sound.RATE - (end + sound.RELEASE_S + sound.TAIL_S)) < 0.01
    first = int(float(np.min(notes.on_ms)) / 1000 * sound.RATE)
    assert np.abs(samples[: max(first - 10, 0)]).max(initial=0) == 0
    assert 0.2 * 32767 < np.abs(samples).max() <= 0.9 * 32767 + 1
    assert (
        sound.tone(21).shape == sound.tone(108).shape
        and abs(float(np.abs(sound.tone(60)).max()) - 1) < 1e-6
    )


def test_a_pdf_piece_plays_its_piano_sound(client: TestClient) -> None:
    part = upload(client)["partId"]
    assert client.get(f"/audio/{part}/file").status_code == 404
    piece.write(part, golden_reading("golden-19-tuplets-bars"), pages=[1])
    response = client.get(f"/audio/{part}/file")
    assert response.status_code == 200 and response.headers["content-type"] == "audio/wav"
    with wave.open(io.BytesIO(response.content)) as handle:
        assert handle.getframerate() == sound.RATE and handle.getnchannels() == 1
        seconds = handle.getnframes() / sound.RATE
    notes = golden_notes("golden-19-tuplets-bars")
    assert seconds > float(np.max(notes.on_ms + notes.len_ms)) / 1000
    first = sorted(paths.pdf_dir(part).glob("sound-*.wav"))
    # a note taken off: the sound is made again, the old one removed
    ref = drawn(client, part)["notes"][0]["ref"]
    client.post(f"/sheet/{part}/remove", params={"width": 120}, json={"notes": [ref]})
    assert client.get(f"/audio/{part}/file").status_code == 200
    now = sorted(paths.pdf_dir(part).glob("sound-*.wav"))
    assert len(now) == 1 and now != first


def test_the_sheet_answer_names_the_sound_of_the_notes(client: TestClient) -> None:
    """Phase 8: ``soundKey`` changes with the notes (the Sheet tab loads the sound again), not with a figure
    edit; it names the WAV served; a piece not read yet, or one with a recording, has none."""
    part = written(client, "golden-19-tuplets-bars")
    before = drawn(client, part)
    assert before["soundKey"] == sound.key(part) and before["soundKey"]
    one = before["notes"][0]
    response = client.post(
        f"/sheet/{part}/reading",
        params={"width": 120},
        json={"action": "figure", "notes": [one["ref"]], "value": 2 if one["figure"] != 2 else 4},
    )
    assert response.status_code == 200, response.text
    assert response.json()["soundKey"] == before["soundKey"]
    response = client.post(
        f"/sheet/{part}/remove", params={"width": 120}, json={"notes": [one["ref"]]}
    )
    assert response.status_code == 200, response.text
    after = response.json()
    assert after["soundKey"] and after["soundKey"] != before["soundKey"]
    assert client.get(f"/audio/{part}/file").status_code == 200
    assert [p.name for p in paths.pdf_dir(part).glob("sound-*.wav")] == [
        f"sound-{after['soundKey']}.wav"
    ]
    assert sound.key(upload(client)["partId"]) is None
    song = audio_store.create("Song", audio_store.AudioSource.UPLOAD, "wav").uuid
    assert not sound.plays(song) and sound.key(song) is None


# ------------------------------------------------------------------ with the networks


@pytest.mark.skipif(
    not os.environ.get("AITU_OMR_MODELS"), reason="the reader's networks (AITU_OMR_MODELS)"
)
def test_a_made_up_pdf_read_on_the_cpu_from_upload_to_sheet(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The whole route with the real reader, on the CPU in its child process: two golden pages in a PDF."""
    monkeypatch.setenv("AITU_DEVICE", "cpu")
    ids = ["golden-04-beams-bars", "golden-09-graces-bars"]
    part = upload(client, a_pdf(ids=ids), name="Made up.pdf")["partId"]
    response = client.post(f"/pdf/{part}/read", json={"pages": "1-2"})
    assert response.status_code == 202 and response.json()["device"] == "cpu"
    done = settle(response.json()["jobId"])
    assert done.status == "done", done.error
    assert (
        done.summary["device"] == "cpu"
        and done.summary["notes"] > 20
        and done.summary["problems"] == 0
    )
    kept = sheet_store.load(part)
    assert kept.record.printed and build.is_printed(kept.text)
    body = drawn(client, part)
    assert body["printed"] and len(body["notes"]) > 20
    # the drawing of the sheet laid again equals the stored one: kept as printed
    stored = pipeline.load_note_events(part)
    again = printed.reapply(f1.read(kept.text), events_file.notes_from_events(stored.events))
    assert f1.write(again, mode="frames").strip() == kept.text.strip()
    assert client.get(f"/audio/{part}/file").status_code == 200
