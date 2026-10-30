"""The note toolbox's ST and T buttons (implementation 04-3, the user's request of 2026-10-30): the picked notes a
semitone or a tone up or down, in ``notes.pmn`` and on the sheet, as one step of undo."""

from __future__ import annotations

from fastapi.testclient import TestClient

from aitu_backend.transcription import pipeline
import test_part_sheet
from test_part_sheet import sheet
from test_sheet_edits import walk
from test_sheet_reading import notes_of

client = test_part_sheet.client
part = test_part_sheet.part


def keys_of(part_id: str) -> dict[int, tuple[int, str | None]]:
    stored = pipeline.load_note_events(part_id)
    assert stored is not None
    return {e.id: (e.midi_note, e.hand) for e in stored.events if not e.removed}


def test_picked_notes_move_by_tones_and_semitones_and_undo_puts_them_back(client: TestClient, part: str) -> None:
    before = sheet(client, part)
    was = notes_of(before)
    picked = sorted(was)[3:5]
    keys = keys_of(part)
    answer = client.post(f"/sheet/{part}/shift", json={"notes": picked, "semitones": 2})
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert body["moved"] == 2 and body["edited"] == "Move 2 notes a tone up"
    moved = [f"{r.split(':')[0]}:{int(r.split(':')[1]) + 2}" for r in picked]
    assert sorted(body["picked"]) == sorted(moved)
    now = notes_of(body)
    assert set(moved) <= set(now)
    # The same hands, and nothing else moved, in notes.pmn and on the sheet.
    assert all(now[r]["hand"] == was[p]["hand"] for r, p in zip(moved, picked))
    after = keys_of(part)
    changed = {i for i in keys if keys[i] != after[i]}
    assert len(changed) == 2 and all(after[i][0] == keys[i][0] + 2 and after[i][1] == keys[i][1] for i in changed)
    assert set(now) - set(moved) == set(was) - set(picked)
    # Pressed again, from the new refs: a semitone down.
    again = client.post(f"/sheet/{part}/shift", json={"notes": body["picked"], "semitones": -1}).json()
    assert again["edited"] == "Move 2 notes a semitone down"
    assert sorted(again["picked"]) == sorted(f"{r.split(':')[0]}:{int(r.split(':')[1]) + 1}" for r in picked)
    walk(client, part, "undo")
    back = walk(client, part, "undo")
    assert set(notes_of(back)) == set(was) and keys_of(part) == keys


def test_a_shift_that_would_leave_the_keyboard_is_refused(client: TestClient, part: str) -> None:
    was = notes_of(sheet(client, part))
    top = [max(was, key=lambda r: int(r.split(":")[1]))]
    for _ in range(6):  # up two octavas at a time, until the note would pass C8
        answer = client.post(f"/sheet/{part}/shift", json={"notes": top, "semitones": 24})
        if answer.status_code == 400:
            assert "88 keys" in answer.json()["detail"]
            break
        top = answer.json()["picked"]
    else:
        raise AssertionError("never refused")
    assert client.post(f"/sheet/{part}/shift", json={"notes": top, "semitones": 0}).status_code == 400
