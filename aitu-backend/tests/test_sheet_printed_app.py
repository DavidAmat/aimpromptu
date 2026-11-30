"""A printed sheet through the edits of the Sheet tab (implementation 08, Phase 5, step 5.3-A): what Phase 2 added to
a sheet read from a PDF survives every edit, and the edit **Keep this staff**.

The sheet is made up (an F1 text, written into a PDF piece the way ``pdf_piece.piece.write`` does): a printed name
``F##4``, two heads with a second stem (``stem2``), bar lines, and a pentagrama extra (``staff=3``) below the left
hand in the second and third compases, with one head at the column and key of a note of the left hand.
"""

from __future__ import annotations

import io
import re
from dataclasses import replace
from pathlib import Path
from typing import Any

import pymupdf
import pytest
from fastapi.testclient import TestClient

from aitu_backend.main import create_app
from aitu_backend.part_sheet import build, edits, printed
from aitu_backend.part_sheet import store as sheet_store
from aitu_backend.pdf_piece import piece, sound
from aitu_backend.pmn import events_file
from aitu_backend.sheet.engrave import frames as engine
from aitu_backend.sheet.sheet import f1
from aitu_backend.sheet.sheet.common import spn
from aitu_backend.sheet.sheet.data import FRAME_MS
from aitu_backend.sheet.sheet.frames import check
from aitu_backend.storage import paths
from aitu_backend.transcription import pipeline, split_cache
from aitu_backend.transcription.engine import NoteEvent

TEXT = (
    "F1 frames frameMs=40 quarterMs=500 printed=1\n"
    "key=0 clefs: R=treble L=bass X=treble\n"
    "extra X=below,small\n"
    "f0       R: F##4:4  L: C3:4\n"
    "f12      R: E5:8 b1=0/1 up E5:16 b2=0/2 dn stem2  L: G2:4\n"
    "f15      R: C5:16 b2=2/2 dn\n"
    "f18      R: G5:8 b1=1/0 up G5:16 b2=2/2 dn stem2\n"
    "f21      R: D5:16 b2=2/0 dn\n"
    "f24 bar\n"
    "f24      R: E5:4  L: C3:8 b3  X: E4:8 b4\n"
    "f30      L: D3:8 b3  X: F4:8 b4\n"
    "f36      R: G5:4  L: E3:4  X: G4:4\n"
    "f48 bar\n"
    "f48      R: C5:2  L: F3:4  X: A4:4\n"
    "f60      L: G3:4  X: G3:4\n"
    "f72 bar\n"
    "f72      R: C5:4  L: C3:4\n"
    "f84      R: E5:4  L: G2:4\n"
    "f96 bar=final\n"
)
F_DOUBLE_SHARP = spn("F", 2, 4)
WIDTH = {"width": 120}


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setattr(paths, "backend_root", lambda: tmp_path)
    paths.ensure_database_tree()
    split_cache.forget()
    return TestClient(create_app())


def a_pdf() -> bytes:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((72, 72), "Page 1")
    return doc.tobytes()


def a_piece(client: TestClient, text: str = TEXT) -> str:
    """A PDF piece holding the sheet ``text`` and its notes (every head of the hands, at ``frame * 40`` ms, as long as
    its figure), stored as ``piece.write`` stores a reading."""
    response = client.post(
        "/pdf/upload", files={"file": ("Ossia.pdf", io.BytesIO(a_pdf()), "application/pdf")}
    )
    assert response.status_code == 201, response.text
    part = response.json()["partId"]
    sheet = f1.read(text)
    events = [
        NoteEvent(
            midi_note=n.midi,
            start=n.frame * FRAME_MS / 1000,
            end=n.frame * FRAME_MS / 1000 + 2.0 / n.figure,
            velocity=64,
            hand="right" if n.staff == 1 else "left",
        )
        for n in sheet.notes
        if n.staff in (1, 2) and not n.stem2
    ]
    events.sort(key=lambda event: (event.start, event.midi_note))
    with pipeline.piece_lock(part):
        before = events_file.read_header(pipeline.events_path(part))
        header = replace(
            before,
            engine=piece.ENGINE,
            notes_revision=1,
            hands_revision=before.hands_revision + 1,
            hands_notes_revision=1,
            lag_correction_ms=0.0,
        )
        pipeline.save_note_events(part, events, max(e.end for e in events) + 0.5, None, header=header)
        stored = pipeline.load_note_events(part)
        laid = printed.reapply(sheet, events_file.notes_from_events(stored.events))
        sheet_store.clear(part)
        edits.forget(part)
        sheet_store.save(
            part,
            f1.write(laid, mode="frames"),
            sheet_store.Record(
                source="algorithm",
                hands_revision=stored.header.hands_revision,
                quarter_ms=500.0,
                reference="pdf",
                printed=True,
            ),
        )
        build.forget(part)
    return part


def drawn(client: TestClient, part: str) -> dict[str, Any]:
    response = client.get(f"/sheet/{part}", params=WIDTH)
    assert response.status_code == 200, response.text
    return response.json()


def post(client: TestClient, part: str, path: str, body: Any = None, status: int = 200) -> dict:
    response = client.post(f"/sheet/{part}/{path}", params=WIDTH, json=body)
    assert response.status_code == status, response.text
    return response.json()


def by_ref(body: dict) -> dict[str, dict]:
    return {n["ref"]: n for n in body["notes"]}


def stored_sheet(part: str):
    return f1.read(sheet_store.load(part).text)


def live(part: str) -> list[tuple[int, float, float, int]]:
    """The live notes of ``notes.pmn``: key, onset, length (ms) and hand."""
    notes = events_file.notes_from_events(pipeline.load_note_events(part).events).live()
    return sorted(
        (int(k), round(float(o), 1), round(float(n), 1), int(h))
        for k, o, n, h in zip(notes.key, notes.on_ms, notes.len_ms, notes.hand)
    )


def stems2(sheet) -> list[tuple[int, int, int, int | None, int | None]]:
    return sorted((n.frame, n.midi, n.staff, n.figure, n.stem) for n in sheet.notes if n.stem2)


def extra(sheet) -> list[tuple[int, int, str, int, int]]:
    return sorted((n.frame, n.midi, n.step, n.alter, n.figure) for n in sheet.notes if n.staff == 3)


def the_print_stays(part: str, *, but: set[tuple[int, int]] = frozenset()) -> None:
    """The name of every note of the stored sheet as in ``TEXT`` (but at ``but``), its second stems with their
    heads, its pentagrama extra, its bar lines."""
    sheet = stored_sheet(part)
    first = f1.read(TEXT)
    names = {(n.frame, n.midi, n.staff, n.stem2): (n.step, n.alter, n.octave) for n in sheet.notes}
    for n in first.notes:
        key = (n.frame, n.midi, n.staff, n.stem2)
        if (n.frame, n.midi) in but or key not in names:
            continue
        assert names[key] == (n.step, n.alter, n.octave), key
    heads = {(n.frame, n.midi, n.staff) for n in sheet.notes if not n.stem2}
    assert all((f, m, st) in heads for f, m, st, _, _ in stems2(sheet))
    assert sheet.bar_lines == first.bar_lines and sheet.extra_staff == first.extra_staff
    assert extra(sheet) == extra(first)
    assert check(sheet) == []


# ------------------------------------------------------------------ the sheet as the page gets it


def test_the_printed_sheet_laid_again_on_its_notes_is_itself(client: TestClient) -> None:
    part = a_piece(client)
    assert sheet_store.load(part).text == f1.write(f1.read(TEXT), mode="frames")
    again = build.reapply(stored_sheet(part), pipeline.starting_hands(part))
    assert f1.write(again, mode="frames") == sheet_store.load(part).text


def test_drawn_notes_and_the_extra_staff_of_the_answer(client: TestClient) -> None:
    part = a_piece(client)
    body = drawn(client, part)
    notes = by_ref(body)
    # a second stem is not a head: one entry per head
    assert len(body["notes"]) == len(notes) == 24
    assert all(n["staff"] in (1, 2, 3) for n in body["notes"])
    assert notes["12:76"]["figure"] == 8 and notes["18:79"]["figure"] == 8
    # the pentagrama extra: its own refs, the hand of the staff it is an alternative of
    assert notes["60:55:3"] == {
        "ref": "60:55:3",
        "hand": "left",
        "staff": 3,
        "pitch": "G3",
        "figure": 4,
        "beam": None,
        "grace": False,
        "fixed": False,
        "graceRule": None,
        "spelled": False,
        "finger": None,
        "ornaments": [],
        "ottava": 0,
        "end": None,
    }
    assert notes["60:55"]["staff"] == 2 and notes["60:55"]["end"] is not None
    assert notes["0:67"]["pitch"] == F_DOUBLE_SHARP
    assert body["extraStaff"] == {
        "hand": "left",
        "place": "below",
        "passages": [{"start": 24, "end": 71}],
    }
    refs = set(re.findall(r'data-note="([^"]+)"', body["svg"]))
    assert refs == set(notes)


def test_a_sheet_without_an_extra_staff_answers_none(client: TestClient) -> None:
    plain = "\n".join(
        line for line in TEXT.splitlines() if not line.startswith("extra") and "X:" not in line
    ).replace(" X=treble", "") + "\n"
    part = a_piece(client, plain)
    assert drawn(client, part)["extraStaff"] is None


def test_passages_follow_the_compases() -> None:
    sheet = f1.read(TEXT)
    assert printed.passages(sheet) == [(24, 71)]
    # no bar lines: the whole sheet is one compás
    assert printed.passages(replace(sheet, bar_lines=[])) == [(0, 84)]
    # two runs of compases, one compás between them
    lone = [n for n in sheet.notes if not (n.staff == 3 and n.frame >= 48)]
    lone.append(replace(next(n for n in sheet.notes if n.staff == 3), frame=84))
    assert printed.passages(replace(sheet, notes=lone)) == [(24, 47), (72, 95)]  # up to the final bar line


# ------------------------------------------------------------------ the edits keep the print


def test_a_figure_edit_of_a_head_with_a_second_stem(client: TestClient) -> None:
    part = a_piece(client)
    text = sheet_store.load(part).text
    body = post(client, part, "reading", {"action": "figure", "notes": ["12:76"], "value": 4})
    sheet = stored_sheet(part)
    head = next(n for n in sheet.notes if (n.frame, n.midi) == (12, 76) and not n.stem2)
    assert head.figure == 4 and head.fixed
    # the second stem keeps its own figure, beam group and stem
    assert stems2(sheet) == [(12, 76, 1, 16, -1), (18, 79, 1, 16, -1)]
    assert by_ref(body)["12:76"]["figure"] == 4
    the_print_stays(part)
    post(client, part, "undo")
    assert sheet_store.load(part).text == text
    post(client, part, "redo")
    assert stored_sheet(part).notes == sheet.notes


def test_a_hand_move_takes_the_hand_note_not_the_extra_one(client: TestClient) -> None:
    part = a_piece(client)
    text = sheet_store.load(part).text
    body = post(client, part, "hands", {"notes": ["60:55"], "hand": "right"})
    assert body["moved"] == 1
    notes = by_ref(body)
    assert notes["60:55"]["hand"] == "right" and notes["60:55:3"]["staff"] == 3
    sheet = stored_sheet(part)
    assert any((n.frame, n.midi, n.staff) == (60, 55, 1) for n in sheet.notes)
    the_print_stays(part)
    # a move of the head with a second stem: the second stem goes with it
    post(client, part, "hands", {"notes": ["18:79"], "hand": "left"})
    sheet = stored_sheet(part)
    assert (18, 79, 2, 16, -1) in stems2(sheet)
    assert not any(n.beam_counts and n.beam is None for n in sheet.notes)
    assert check(sheet) == []
    post(client, part, "undo")
    post(client, part, "undo")
    assert sheet_store.load(part).text == text


def test_a_head_taken_off_takes_its_second_stem(client: TestClient) -> None:
    part = a_piece(client)
    text = sheet_store.load(part).text
    body = post(client, part, "remove", {"notes": ["12:76"]})
    assert body["moved"] == 1 and "12:76" not in by_ref(body)
    sheet = stored_sheet(part)
    assert stems2(sheet) == [(18, 79, 1, 16, -1)]
    the_print_stays(part, but={(12, 76)})
    # a staff-3 ref names no note of a hand: nothing is taken off
    body = post(client, part, "remove", {"notes": ["60:55:3"]})
    assert body["moved"] == 0 and "60:55" in by_ref(body) and "60:55:3" in by_ref(body)
    post(client, part, "undo")
    assert sheet_store.load(part).text == text


@pytest.mark.parametrize("semitones", [1, 2, -1, -2])
def test_a_shift_moves_the_head_and_its_second_stem_only(client: TestClient, semitones: int) -> None:
    part = a_piece(client)
    text, notes = sheet_store.load(part).text, live(part)
    body = post(client, part, "shift", {"notes": ["18:79"], "semitones": semitones})
    assert body["moved"] == 1 and body["picked"] == [f"18:{79 + semitones}"]
    sheet = stored_sheet(part)
    assert (18, 79 + semitones, 1, 16, -1) in stems2(sheet)
    moved = next(n for n in sheet.notes if (n.frame, n.midi) == (18, 79 + semitones) and not n.stem2)
    second = next(n for n in sheet.notes if (n.frame, n.midi) == (18, 79 + semitones) and n.stem2)
    assert (second.step, second.alter, second.octave) == (moved.step, moved.alter, moved.octave)
    the_print_stays(part, but={(18, 79), (18, 79 + semitones)})
    post(client, part, "undo")
    assert sheet_store.load(part).text == text and live(part) == notes
    post(client, part, "redo")
    assert stems2(stored_sheet(part)) == stems2(sheet)


def test_the_printed_double_sharp_moved_takes_the_rule(client: TestClient) -> None:
    part = a_piece(client)
    body = post(client, part, "shift", {"notes": ["0:67"], "semitones": 2})
    assert by_ref(body)["0:69"]["pitch"] == "A4"
    the_print_stays(part, but={(0, 67), (0, 69)})
    post(client, part, "undo")
    assert by_ref(drawn(client, part))["0:67"]["pitch"] == F_DOUBLE_SHARP


def test_another_name_on_a_printed_natural_note_stays_through_the_next_edit(client: TestClient) -> None:
    part = a_piece(client)
    post(client, part, "reading", {"action": "alter", "notes": ["84:76"], "value": -1})
    assert by_ref(drawn(client, part))["84:76"]["pitch"] == spn("F", -1, 5)
    post(client, part, "reading", {"action": "figure", "notes": ["72:72"], "value": 2})
    notes = by_ref(drawn(client, part))
    assert notes["84:76"]["pitch"] == spn("F", -1, 5) and notes["84:76"]["spelled"]
    assert notes["0:67"]["pitch"] == F_DOUBLE_SHARP
    # back to the spelling of the key: the rule names it again
    post(client, part, "reading", {"action": "alter", "notes": ["84:76"], "value": None})
    assert by_ref(drawn(client, part))["84:76"]["pitch"] == "E5"
    assert by_ref(drawn(client, part))["0:67"]["pitch"] == F_DOUBLE_SHARP


def test_an_armadura_change_keeps_the_printed_names(client: TestClient) -> None:
    part = a_piece(client)
    post(client, part, "reading", {"action": "key", "start": 0, "end": 10_000, "value": 2})
    assert by_ref(drawn(client, part))["0:67"]["pitch"] == F_DOUBLE_SHARP
    the_print_stays(part)


def test_a_note_added_takes_the_rule_and_the_print_stays(client: TestClient) -> None:
    part = a_piece(client)
    body = post(client, part, "add", {"frame": 90, "midi": 66, "hand": "right"})
    assert "90:66" in by_ref(body)
    the_print_stays(part)


def test_a_staff_3_note_is_not_a_pick_of_the_note_edits(client: TestClient) -> None:
    part = a_piece(client)
    response = client.post(
        f"/sheet/{part}/reading", params=WIDTH, json={"action": "figure", "notes": ["24:64:3"], "value": 2}
    )
    assert response.status_code == 400
    response = client.post(f"/sheet/{part}/shift", params=WIDTH, json={"notes": ["24:64:3"], "semitones": 1})
    assert response.status_code == 400
    the_print_stays(part)


# ------------------------------------------------------------------ Keep this staff


def test_keep_the_extra_staff(client: TestClient) -> None:
    part = a_piece(client)
    text, notes = sheet_store.load(part).text, live(part)
    key = sound.key(part)
    body = post(client, part, "main-staff", {"notes": ["30:65:3"]})
    assert body["edited"] == "Keep the lower staff of the left hand"
    assert body["history"]["undo"] == body["edited"]
    assert body["extraStaff"] is None and all(n["staff"] in (1, 2) for n in body["notes"])
    sheet = stored_sheet(part)
    assert sheet.extra_staff is None and 3 not in sheet.clefs
    assert not any(n.staff == 3 for n in sheet.notes)
    left = sorted(
        (n.frame, n.step, n.alter, n.octave, n.figure, n.beam is not None)
        for n in sheet.notes
        if n.staff == 2 and 24 <= n.frame <= 71
    )
    assert left == [
        (24, "E", 0, 4, 8, True),
        (30, "F", 0, 4, 8, True),
        (36, "G", 0, 4, 4, False),
        (48, "A", 0, 4, 4, False),
        (60, "G", 0, 3, 4, False),
    ]
    # the treble clef of the extra staff over the passage, the bass clef again after it
    assert (24, 2, "G2") in sheet.clef_changes and (72, 2, "F4") in sheet.clef_changes
    # notes.pmn: the left hand's notes of the passage went, the extra's sound now in the left hand
    now = live(part)
    assert len(now) == len(notes)
    left_keys = sorted(k + 21 for k, o, _, h in now if h == 2 and 24 * 40 <= o < 72 * 40)
    assert left_keys == [55, 64, 65, 67, 69]
    assert sound.key(part) != key
    assert check(sheet) == []
    the_names = by_ref(drawn(client, part))
    assert the_names["0:67"]["pitch"] == F_DOUBLE_SHARP and "30:65" in the_names
    after = sheet_store.load(part).text
    post(client, part, "undo")
    assert sheet_store.load(part).text == text and live(part) == notes
    assert sound.key(part) == key
    assert drawn(client, part)["extraStaff"]["passages"] == [{"start": 24, "end": 71}]
    post(client, part, "redo")
    assert sheet_store.load(part).text == after and live(part) == now


def test_keep_the_hands_own_staff(client: TestClient) -> None:
    part = a_piece(client)
    text, notes = sheet_store.load(part).text, live(part)
    body = post(client, part, "main-staff", {"notes": ["36:52"]})
    assert body["edited"] == "Keep the upper staff of the left hand"
    assert body["extraStaff"] is None and "60:55" in by_ref(body)
    sheet = stored_sheet(part)
    assert sheet.extra_staff is None and not any(n.staff == 3 for n in sheet.notes)
    assert live(part) == notes
    assert check(sheet) == []
    after = sheet_store.load(part).text
    post(client, part, "undo")
    assert sheet_store.load(part).text == text and live(part) == notes
    post(client, part, "redo")
    assert sheet_store.load(part).text == after


def test_keep_this_staff_refused(client: TestClient) -> None:
    part = a_piece(client)
    # a note outside the passage, a note of the other hand, a ref of no note, two staves at once
    for refs in (["0:48"], ["24:76"], ["24:99:3"], ["24:64:3", "36:52"], []):
        response = client.post(f"/sheet/{part}/main-staff", params=WIDTH, json={"notes": refs})
        assert response.status_code == 409, (refs, response.text)
        assert response.json()["detail"]
    assert sheet_store.load(part).text == f1.write(f1.read(TEXT), mode="frames")
    # a sheet not read from a print
    other = a_piece(client)
    kept = sheet_store.load(other)
    kept.record.printed = False
    sheet_store.save(other, kept.text.replace(" printed=1", ""), kept.record)
    build.forget(other)
    response = client.post(f"/sheet/{other}/main-staff", params=WIDTH, json={"notes": ["24:64:3"]})
    assert response.status_code == 409 and "PDF" in response.json()["detail"]


# ------------------------------------------------------------------ the cursor


def test_the_cursor_rows_keep_their_time_with_grupo_pads_and_the_extra_staff() -> None:
    """Every drawn column keeps ``ms = frame * 40`` on a line with the pentagrama extra, bar lines and grupos whose
    pads add room (``GROUP_PAD``, ``SUBGROUP_PAD``): no row is added for the room."""
    sheet = f1.read(TEXT)
    for width in (40.0, 120.0):
        rendered = engine.render_frames(sheet, engine.Options(width=width))
        rows = rendered.columns
        assert [r["frame"] for r in rows] == sorted({n.frame for n in sheet.notes})
        assert all(r["ms"] == pytest.approx(r["frame"] * FRAME_MS) for r in rows)
        assert any("extra_top" in s for s in rendered.systems)
        for a, b in zip(rows, rows[1:]):
            assert b["ms"] > a["ms"]
            if a["system"] == b["system"]:
                assert b["x"] > a["x"]
    # the grupos of the right hand and of the pentagrama extra do add room (to the gap after a column)
    lay = engine.plan(sheet, engine.Options(width=120.0))
    assert engine._group_pads(lay.columns, lay.beams)
