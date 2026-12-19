"""A piece made from a PDF (implementation 07, Phase 7; the reader of implementation 08, Phase 5): the upload, the page
pictures, the reading job, what it writes, the sheet kept as printed through the edits of the Sheet tab, the AI
refused, the piano sound.

The readings are annotations (``tests/data/pdf_piece/*.ann``, four small línea annotations of the dataset of
implementation 08: beams in two hands, graces, alteraciones, bars with a change of armadura). Most tests write them into
a PDF piece (``piece.write``, the second pass of the reader), or give the job a ``read_pdf`` that answers them, so they
need no weights. The last test reads a made-up PDF (the same annotations engraved) with the real reader on the CPU
(skipped without the weights).
"""

from __future__ import annotations

import io
import os
import time
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
import pymupdf
import pytest
import soundfile as sf
from fastapi.testclient import TestClient

from aitu_backend.audio import store as audio_store
from aitu_backend.main import create_app
from aitu_backend.matrix.keys import LOWEST_MIDI
from aitu_backend.ocr import reader as ocr_reader
from aitu_backend.ocr.core.second_pass import second_pass
from aitu_backend.ocr.reader import Linea
from aitu_backend.part_sheet import build, printed
from aitu_backend.part_sheet import store as sheet_store
from aitu_backend.pdf_piece import networks, piece, sound
from aitu_backend.pdf_piece import reading as pdf_reading
from aitu_backend.pieces import status
from aitu_backend.pmn import events_file
from aitu_backend.pmn.columns import decode_hands
from aitu_backend.sheet.engrave import frames as engrave
from aitu_backend.sheet.sheet import f1
from aitu_backend.sheet.sheet.data import carry_extras
from aitu_backend.sheet.sheet.frames import check, printed_columns
from aitu_backend.storage import bundle, paths
from aitu_backend.transcription import jobs, pipeline, split_cache

DATA = Path(__file__).resolve().parent / "data" / "pdf_piece"
#: The annotations (names shortened): beams in two hands (24 notes), graces (11), alteraciones (34), two bars with
#: a double bar and a change of armadura (49).
FILES = {
    "beams": "02-grupos-concerto1-semicorcheas",
    "graces": "04-adorno-concerto1-orquesta",
    "accidentals": "05-alteraciones-ballade1-dobles-sostenidos",
    "bars": "07-armaduras-nocturne-op62-cambio",
}
ANN = {key: (DATA / f"{name}.ann").read_text(encoding="utf-8") for key, name in FILES.items()}
EVERY = list(ANN)


def played(client: TestClient, part: str) -> Any:
    """``GET /audio/{part}/file`` once the piano sound is made: the answer is 202 while it is (a render runs in the
    background), then the file."""
    deadline = time.monotonic() + 20
    while True:
        response = client.get(f"/audio/{part}/file")
        if response.status_code != 202 or time.monotonic() > deadline:
            return response
        time.sleep(0.02)


def lineas_of(*keys: str) -> list[Linea]:
    """One línea per annotation, in order, all on page 1."""
    return [Linea(page=1, linea=i + 1, ann=ANN[key]) for i, key in enumerate(keys)]


def second(*keys: str) -> Any:
    """What the second pass makes of the annotations (``ocr.reader.piece``)."""
    return ocr_reader.piece(lineas_of(*keys))


def printed_sheet(*keys: str) -> Any:
    sheet = second(*keys).sheet
    sheet.printed = True
    return sheet


def tuples_of(result: Any) -> list[tuple]:
    """The notes of the second pass as ``(key, onset ms to 0.1, hand)``, sorted."""
    body = result.pmn
    hands = decode_hands(body["hand"]) if body["key"] else []
    return sorted(
        (int(k), round(float(on), 1), {1: "right", 2: "left"}.get(int(h)))
        for k, on, h in zip(body["key"], body["onMs"], hands)
    )


def stored_tuples(part: str) -> list[tuple]:
    """The notes of the stored ``notes.pmn`` as ``(key, onset ms to 0.1, hand)``, sorted."""
    return sorted(
        (e.midi_note - LOWEST_MIDI, round(e.start * 1000, 1), e.hand)
        for e in pipeline.load_note_events(part).events
        if not e.removed
    )


def stored_notes(part: str) -> Any:
    return events_file.notes_from_events(pipeline.load_note_events(part).events).live()


def a_pdf(pages: int = 3) -> bytes:
    """A made-up PDF of pages of text."""
    doc = pymupdf.open()
    for k in range(pages):
        page = doc.new_page(width=595, height=842)
        page.insert_text((72, 72), f"Page {k + 1}")
    return doc.tobytes()


def engraved_pdf(*keys: str) -> bytes:
    """A PDF with one page per annotation: its sheet (second pass) engraved by the app's engraver."""
    out = pymupdf.open()
    for key in keys:
        svg = engrave.render_frames(second(key).sheet, engrave.Options(width=900)).svg
        one = pymupdf.open(stream=svg.encode(), filetype="svg")
        out.insert_pdf(pymupdf.open("pdf", one.convert_to_pdf()))
    return out.tobytes()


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


def written(client: TestClient, *keys: str) -> str:
    """A PDF piece holding the annotations ``keys`` (default: the bars), as the job writes them."""
    made = upload(client)
    piece.write(made["partId"], lineas_of(*(keys or ("bars",))), pages=[1])
    return made["partId"]


def drawn(client: TestClient, part: str) -> dict:
    response = client.get(f"/sheet/{part}", params={"width": 120})
    assert response.status_code == 200, response.text
    return response.json()


def by_ref(body: dict) -> dict[str, dict]:
    return {n["ref"]: n for n in body["notes"]}


def settle(job_id: str) -> Any:
    for _ in range(6000):
        found = jobs.get(job_id)
        if found is not None and found.finished:
            return found
        time.sleep(0.05)
    raise AssertionError("the job did not end")


# ------------------------------------------------------------------ the annotations and the app's rules


def test_the_annotations_give_a_sheet_with_no_error() -> None:
    """The fixtures: each gives notes and a sheet whose problems are never of level error."""
    for key in EVERY:
        result = second(key)
        assert [p for p in result.problems if p.level == "error"] == [], key
        assert len(result.pmn["key"]) > 5 and result.sheet.notes, key
        assert not check(result.sheet), key


def test_the_piece_has_the_notes_and_the_sheet_of_the_second_pass(client: TestClient) -> None:
    """``piece.write`` stores the second pass's notes (keys, onsets, hands) and its sheet laid on them."""
    for keys in ([k] for k in EVERY):
        part = upload(client)["partId"]
        piece.write(part, lineas_of(*keys), pages=[1])
        result = second(*keys)
        assert stored_tuples(part) == tuples_of(result), keys
        kept = sheet_store.load(part)
        sheet = result.sheet
        sheet.printed = True
        again = printed.reapply(sheet, stored_notes(part))
        assert kept.text.strip() == f1.write(again, mode="frames").strip(), keys
        assert kept.record.printed and build.is_printed(kept.text)


def test_the_print_columns_are_the_second_passes_columns(client: TestClient) -> None:
    """``frames.printed_columns`` on ``notes.pmn`` puts every note at the column of the second pass's sheet."""
    for key in EVERY:
        part = upload(client)["partId"]
        piece.write(part, lineas_of(key), pages=[1])
        notes = stored_notes(part)
        sheet = f1.read(sheet_store.load(part).text)
        at = Counter(zip(printed_columns(notes.on_ms).tolist(), (notes.key + LOWEST_MIDI).tolist()))
        assert at == Counter((n.frame, n.midi) for n in sheet.notes), key


def test_a_printed_sheet_laid_again_on_its_notes_is_itself(client: TestClient) -> None:
    for key in EVERY:
        part = written(client, key)
        text = sheet_store.load(part).text
        sheet = f1.read(text)
        assert sheet.printed
        again = build.reapply(f1.read(text), stored_notes(part))
        assert f1.write(again, mode="frames") == f1.write(sheet, mode="frames"), key
        assert again.printed


def test_the_printed_mark_is_written_read_and_carried() -> None:
    sheet = printed_sheet("beams")
    text = f1.write(sheet, mode="frames")
    assert text.splitlines()[0].endswith(" printed=1") and build.is_printed(text)
    assert f1.read(text).printed and not f1.read(text.replace(" printed=1", "")).printed
    assert carry_extras(sheet, f1.read(text.replace(" printed=1", ""))).printed
    assert not build.is_printed("# aitu-sheet {}\nF1 frames frameMs=40 quarterMs=500\n")


def test_hands_of_a_printed_sheet_find_every_note(client: TestClient) -> None:
    for key in EVERY:
        part = written(client, key)
        notes = stored_notes(part)
        hands = build.hands_of_sheet(f1.read(sheet_store.load(part).text), notes)
        assert len(hands) == len(notes), key


def test_a_note_new_to_a_printed_sheet_takes_the_rule_and_the_others_stay(
    client: TestClient,
) -> None:
    part = written(client, "beams")
    notes = stored_notes(part)
    sheet = f1.read(sheet_store.load(part).text)
    sheet.printed = True
    # one more note, a C2 in the left hand, a second after the last note started (no note there)
    at = round((float(np.max(notes.on_ms)) + 1000) / 40)
    added = notes.__class__.build(
        key=[*notes.key.tolist(), 36 - LOWEST_MIDI],
        on_ms=[*notes.on_ms.tolist(), at * 40.0],
        len_ms=[*notes.len_ms.tolist(), 500.0],
        hand=[*notes.hand.tolist(), 2],
    )
    again = build.reapply(sheet, added)
    old = {(n.frame, n.midi, n.staff): n for n in sheet.notes}
    new = {(n.frame, n.midi, n.staff): n for n in again.notes}
    assert set(new) - set(old) == {(at, 36, 2)}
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
    assert new[(at, 36, 2)].figure is not None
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
    monkeypatch: pytest.MonkeyPatch,
    keys: tuple[str, ...] | list[Linea],
    *,
    stop_after: int | None = None,
) -> list[tuple]:
    """The job's ``read_pdf`` answers the annotations ``keys`` (or the given líneas) after calling ``on_page`` for
    each page; with ``stop_after`` the user presses Stop during that page."""
    seen: list[tuple] = []
    lineas = lineas_of(*keys) if keys and isinstance(keys[0], str) else list(keys)

    def read_pdf(path, pages, *, device=None, on_page=None):
        for k, page in enumerate(pages, 1):
            seen.append((page, k, len(pages)))
            if stop_after is not None and k == stop_after:
                for part in list(piece._stops):
                    piece.stop(part)
            if on_page is not None:
                on_page(page, k, len(pages))
        return pdf_reading.PdfReading(lineas, "cpu", 0.5, [16], 4)

    monkeypatch.setattr(pdf_reading, "read_pdf", read_pdf)
    monkeypatch.setattr(networks, "check", lambda: Path("/nowhere/omr/ocr08"))
    monkeypatch.setattr(networks, "device", lambda: "cpu")
    return seen


def read(client: TestClient, part: str, pages: Any) -> Any:
    response = client.post(f"/pdf/{part}/read", json={"pages": pages})
    assert response.status_code == 202, response.text
    return settle(response.json()["jobId"])


def test_the_job_reads_the_pages_and_writes_the_piece(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    keys = ("beams", "bars")
    seen = fake_reader(monkeypatch, keys)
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
    result = second(*keys)
    assert done.summary["notes"] == len(result.pmn["key"]) and done.summary["problems"] == 0

    # notes.pmn: the second pass's notes, its hands saved as a whole
    stored = pipeline.load_note_events(part)
    assert stored.header.engine == piece.ENGINE
    assert stored.header.hands_notes_revision == stored.header.notes_revision == 1
    assert stored_tuples(part) == tuples_of(result)
    assert (stored_notes(part).hand != 0).all()

    # sheet.f1: the second pass's sheet laid on the stored notes, marked printed, for the notes' handsRevision
    kept = sheet_store.load(part)
    assert kept.record.printed and kept.record.decided
    assert kept.record.hands_revision == stored.header.hands_revision
    sheet = result.sheet
    sheet.printed = True
    expected = printed.reapply(sheet, stored_notes(part))
    assert kept.text.strip() == f1.write(expected, mode="frames").strip()

    # the page: only the Sheet step, drawn as printed, the AI not offered
    now = status.piece_status(part)
    assert now.scratch and now.resume == "sheet"
    body = drawn(client, part)
    assert body["printed"] is True and body["stale"] is False
    assert body["llm"]["canRun"] is False and body["llm"]["available"] is False
    assert len(body["notes"]) == len(sheet.notes)
    assert all(n["end"] is not None for n in body["notes"])
    info = client.get(f"/pdf/{part}").json()
    assert info["read"]["pages"] == [2, 3] and info["read"]["notes"] == len(result.pmn["key"])
    assert info["read"]["lineas"] == 2 and info["read"]["failed_lineas"] == 0


def test_a_second_reading_replaces_the_first(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_reader(monkeypatch, ("bars",))
    part = upload(client)["partId"]
    assert read(client, part, [1]).status == "done"
    fake_reader(monkeypatch, ("graces",))
    assert read(client, part, [2]).status == "done"
    stored = pipeline.load_note_events(part)
    assert stored.header.notes_revision == 2
    assert stored_tuples(part) == tuples_of(second("graces"))
    expected = printed.reapply(printed_sheet("graces"), stored_notes(part))
    assert (
        sheet_store.load(part).text.strip() == f1.write(expected, mode="frames").strip()
    )


def test_a_stopped_reading_writes_nothing(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_reader(monkeypatch, ("bars",), stop_after=1)
    part = upload(client)["partId"]
    done = read(client, part, "1-3")
    assert done.status == "error" and "stopped" in done.error
    assert not pipeline.has_events(part) and sheet_store.load(part) is None
    assert client.post(f"/pdf/{part}/read/stop").json() == {"stopped": False}


def test_a_page_the_reader_fails_on_is_named_in_plain_words(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The reading fails on a page (a fault of the reader, for the research); the job says which page, in the
    user's words, and writes nothing."""

    def read_pdf(path, pages, *, device=None, on_page=None):
        on_page(pages[0], 1, len(pages))
        raise TypeError("can't convert np.ndarray of type numpy.object_")

    monkeypatch.setattr(pdf_reading, "read_pdf", read_pdf)
    monkeypatch.setattr(networks, "check", lambda: Path("/nowhere/omr/ocr08"))
    monkeypatch.setattr(networks, "device", lambda: "cpu")
    part = upload(client)["partId"]
    done = read(client, part, "2-3")
    assert done.status == "error"
    assert done.error.startswith("Page 3 could not be read.") and "numpy" not in done.error
    assert not pipeline.has_events(part) and sheet_store.load(part) is None


def test_a_reading_whose_lineas_all_failed_names_the_page(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    failed = [
        Linea(page=2, linea=1, ann=None, error="Traceback: the detector broke"),
        Linea(page=3, linea=1, ann=None, error="Traceback: the detector broke"),
    ]
    fake_reader(monkeypatch, failed)
    part = upload(client)["partId"]
    done = read(client, part, "2-3")
    assert done.status == "error"
    assert done.error.startswith("Page 2 could not be read.") and "Traceback" not in done.error
    assert not pipeline.has_events(part) and sheet_store.load(part) is None


def test_a_reading_with_no_lineas_says_there_was_no_music(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_reader(monkeypatch, [])
    part = upload(client)["partId"]
    done = read(client, part, [1])
    assert done.status == "error" and done.error.startswith("No music was found")
    assert not pipeline.has_events(part) and sheet_store.load(part) is None


def test_a_failed_linea_among_good_ones_is_left_out_and_counted(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    lineas = [
        *lineas_of("beams"),
        Linea(page=1, linea=2, ann=None, error="Traceback: the detector broke"),
    ]
    fake_reader(monkeypatch, lineas)
    part = upload(client)["partId"]
    done = read(client, part, [1])
    assert done.status == "done", done.error
    assert stored_tuples(part) == tuples_of(second("beams"))
    info = client.get(f"/pdf/{part}").json()["read"]
    assert info["lineas"] == 1 and info["failed_lineas"] == 1
    assert info["changes"]["lineas-not-read"] == 1
    # the same through ``piece.write``
    other = upload(client)["partId"]
    out = piece.write(other, lineas, pages=[1])
    assert out.failed_lineas == 1 and out.lineas == 1 and out.notes == len(second("beams").pmn["key"])


def test_a_reading_with_no_networks_says_what_to_do(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("AITU_OMR_MODELS", raising=False)
    monkeypatch.delenv("AITU_OCR_MODELS", raising=False)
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
    part = written(client, "bars")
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
    part = written(client, "beams")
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
    part = written(client, "graces")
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


@pytest.mark.parametrize("key", ["beams", "graces"])
def test_transposing_the_notes_keeps_the_print(client: TestClient, key: str) -> None:
    part = written(client, key)
    before = marks(part)
    response = client.post(f"/sheet/{part}/transpose", params={"width": 120}, json={"semitones": 2})
    assert response.status_code == 200, response.text
    assert marks(part) == before
    assert f1.read(sheet_store.load(part).text).printed


def test_taking_a_stretch_out_keeps_the_print_around_it(client: TestClient) -> None:
    part = written(client, "bars")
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
    part = written(client, "accidentals")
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
    part = written(client, "bars")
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
    assert played(client, part).headers["content-type"] == "audio/flac"
    # the sound of the new notes is made; the one of the old notes may stay (at most 4 files are kept)
    names = [p.name for p in paths.pdf_dir(part).glob("sound-*.flac")]
    assert f"sound-{sound.key(part)}.flac" in names and len(names) <= 4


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


def test_a_pdf_piece_plays_its_piano_sound(client: TestClient) -> None:
    part = upload(client)["partId"]
    assert client.get(f"/audio/{part}/file").status_code == 404
    piece.write(part, lineas_of("bars"), pages=[1])
    response = played(client, part)
    assert response.status_code == 200 and response.headers["content-type"] == sound.MEDIA_TYPE
    assert response.headers["content-type"] == "audio/flac" and response.content[:4] == b"fLaC"
    info = sf.info(io.BytesIO(response.content))
    # the sampled piano: stereo, 16 bits, 44.1 kHz, FLAC
    assert (info.samplerate, info.channels, info.subtype, info.format) == (
        44_100,
        2,
        "PCM_16",
        "FLAC",
    )
    seconds = info.frames / info.samplerate
    notes = stored_notes(part)
    assert seconds > float(np.max(notes.on_ms + notes.len_ms)) / 1000
    first = sorted(paths.pdf_dir(part).glob("sound-*.flac"))
    assert [p.name for p in first] == [f"sound-{sound.key(part)}.flac"]
    # a note taken off: the sound is made again; the older one stays (a folder keeps at most 4)
    ref = drawn(client, part)["notes"][0]["ref"]
    client.post(f"/sheet/{part}/remove", params={"width": 120}, json={"notes": [ref]})
    assert played(client, part).status_code == 200
    now = sorted(paths.pdf_dir(part).glob("sound-*.flac"))
    assert first[0] in now and len(now) == 2
    assert f"sound-{sound.key(part)}.flac" in [p.name for p in now]


def test_the_sheet_answer_names_the_sound_of_the_notes(client: TestClient) -> None:
    """``soundKey`` changes with the notes (the Sheet tab loads the sound again), not with a figure edit; it names
    the WAV served; a piece not read yet, or one with a recording, has none."""
    part = written(client, "bars")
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
    assert played(client, part).status_code == 200
    names = [p.name for p in paths.pdf_dir(part).glob("sound-*.flac")]
    assert f"sound-{after['soundKey']}.flac" in names and len(names) <= 4
    # ... and says that the sound is made, in the answer
    assert {after["soundState"], before["soundState"]} <= {"ready", "preparing"}
    assert drawn(client, part)["soundState"] == "ready"
    assert sound.key(upload(client)["partId"]) is None
    song = audio_store.create("Song", audio_store.AudioSource.UPLOAD, "wav").uuid
    assert not sound.plays(song) and sound.key(song) is None


# ------------------------------------------------------------------ with the networks


def _weights_pass() -> bool:
    try:
        networks.check()
    except networks.NetworksError:
        return False
    return True


@pytest.mark.skipif(not _weights_pass(), reason="the reader's weights (AITU_OMR_MODELS) do not check")
def test_a_made_up_pdf_read_on_the_cpu_from_upload_to_sheet(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The whole route with the real reader, on the CPU in its child process: two annotations engraved by the
    app's engraver, one per page of a PDF, read back (about 2 minutes)."""
    monkeypatch.setenv("AITU_DEVICE", "cpu")
    monkeypatch.setattr(networks, "device", lambda: "cpu")

    keys = ("beams", "bars")
    part = upload(client, engraved_pdf(*keys), name="Made up.pdf")["partId"]
    assert client.get(f"/pdf/{part}").json()["pages"] == 2
    response = client.post(f"/pdf/{part}/read", json={"pages": "1-2"})
    assert response.status_code == 202 and response.json()["device"] == "cpu"
    done = settle(response.json()["jobId"])
    assert done.status == "done", done.error
    assert done.summary["device"] == "cpu" and done.summary["problems"] == 0
    info = client.get(f"/pdf/{part}").json()["read"]
    assert info["failed_lineas"] == 0 and info["lineas"] >= 2
    result = second(*keys)
    assert stored_tuples(part) == tuples_of(result)
    kept = sheet_store.load(part)
    assert kept.record.printed and build.is_printed(kept.text)
    body = drawn(client, part)
    assert body["printed"] and len(body["notes"]) == len(result.sheet.notes)
    assert played(client, part).status_code == 200
