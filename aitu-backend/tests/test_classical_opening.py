"""The opening of a work of the classical section (implementation 09, Phase 6b, section 8.1 of the notes): the first bars of the
right hand on one staff, and the same stretch played; ``WorkRow.opening`` and the two routes.

The sheets are F1 texts written here (a printed sheet with bar lines, the notes of ``notes.pmn`` on the same columns)."""

from __future__ import annotations

import re
import wave
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from aitu_backend.library import classical, opening
from aitu_backend.sound import engine, render, setting
from aitu_backend.sheet.sheet import f1
from aitu_backend.storage import bundle, paths
from aitu_backend.transcription import pipeline
from aitu_backend.transcription.engine import NoteEvent
import sound_fakes
from test_classical import a_work, file_one, people  # noqa: F401 - `people` is a fixture

pytestmark = pytest.mark.real_login

HEAD = "F1 frames frameMs=40 quarterMs=500 printed=1\nkey=0 clefs: R=treble L=bass\n"
_STEPS = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


def midi(name: str) -> int:
    found = re.fullmatch(r"([A-G])([#b]?)(-?\d)", name)
    assert found is not None, name
    return 12 * (int(found.group(3)) + 1) + _STEPS[found.group(1)] + {"#": 1, "b": -1, "": 0}[found.group(2)]


class Piece:
    """A printed sheet written as F1 text, and the notes of ``notes.pmn`` that sound on the same columns."""

    def __init__(self) -> None:
        self.rows: dict[int, list[str]] = {}
        self.bars: list[tuple[int, str]] = []
        self.events: list[tuple[str, str, int, int]] = []  # hand, pitch, frame, frames long

    def note(self, hand: str, pitch: str, frame: int, figure: str = "4", length: int = 10, extra: str = "") -> "Piece":
        self.rows.setdefault(frame, []).append(f"{hand}: {pitch}:{figure}{(' ' + extra) if extra else ''}")
        self.events.append((hand, pitch, frame, length))
        return self

    def bar(self, frame: int, kind: str = "") -> "Piece":
        self.bars.append((frame, kind))
        return self

    def text(self) -> str:
        lines: list[tuple[int, int, str]] = [(f, 1, f"f{f}      " + "  ".join(sorted(parts, reverse=True))) for f, parts in self.rows.items()]
        lines += [(f, 0, f"f{f} bar" + (f"={kind}" if kind else "")) for f, kind in self.bars]
        return HEAD + "\n".join(line for _, _, line in sorted(lines)) + "\n"

    def note_events(self) -> list[NoteEvent]:
        return [
            NoteEvent(
                midi_note=midi(pitch),
                start=frame * 0.04,
                end=(frame + length) * 0.04,
                hand="right" if hand == "R" else "left",
            )
            for hand, pitch, frame, length in self.events
        ]


def plain(bars: int = 6, *, right_from: int = 0, per_bar: int = 4, figure: str = "4") -> Piece:
    """``bars`` bars of 50 frames; the left hand plays one note a bar from the start, the right hand ``per_bar`` notes a bar
    from bar ``right_from`` on. A bar line before each bar but the first."""
    piece = Piece()
    for b in range(bars):
        base = b * 50
        if b:
            piece.bar(base)
        piece.note("L", "C3", base, "2", 40)
        if b >= right_from:
            for i in range(per_bar):
                piece.note("R", ["E5", "G5", "C5", "D5"][i % 4], base + i * 50 // per_bar, figure, 8)
    return piece


def stretch_of(piece: Piece) -> opening.Stretch:
    found = opening.stretch(f1.read(piece.text()))
    assert found is not None
    return found


def staff_lines(svg: str) -> list[float]:
    """The y of every horizontal line as long as the staff (the staff lines, and no ledger line)."""
    out = []
    for x1, y1, x2, y2 in re.findall(r'<line x1="([-\d.]+)" y1="([-\d.]+)" x2="([-\d.]+)" y2="([-\d.]+)"', svg):
        if abs(float(y1) - float(y2)) < 1e-6 and float(x2) - float(x1) > 10:
            out.append(float(y1))
    return sorted(out)


def view(svg: str) -> tuple[float, float]:
    found = re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', svg)
    assert found is not None
    return float(found.group(1)), float(found.group(2))


# ------------------------------------------------------------------------------------------------------- the picture


def test_one_staff_with_its_clef_and_key_and_nothing_of_the_page() -> None:
    piece = plain()
    piece.text()
    text = piece.text().replace("key=0", "key=3b")
    cut = opening.stretch(f1.read(text))
    assert cut is not None
    svg, width, height = opening.svg_of(cut.sheet)
    assert len(staff_lines(svg)) == 5  # one staff
    assert "gClef" in svg and "accidentalFlat" in svg  # its clef and key signature
    assert "fClef" not in svg and "brace" not in svg and "<rect" not in svg and "<text" not in svg
    assert 'class="frame-' not in svg and "frame-line" not in svg  # no frame marks
    assert 'fill="#fff"' not in svg  # a transparent background
    w, h = view(svg)
    assert (round(w, 1), round(h, 1)) == (round(width, 1), round(height, 1))
    size = re.search(r'<svg[^>]* width="([\d.]+)" height="([\d.]+)"', svg)
    assert size is not None
    assert (float(size.group(1)), float(size.group(2))) == pytest.approx((w * 5, h * 5), abs=0.05)  # 5 px a staff space
    assert height < 14  # tight: the staff, its ink and a little air


def test_the_picture_holds_the_right_hand_only() -> None:
    cut = stretch_of(plain())
    assert {n.staff for n in cut.sheet.notes} == {1}
    assert all(cut.start <= n.frame < cut.end for n in cut.sheet.notes)


def test_it_starts_where_the_right_hand_begins_and_there_is_no_empty_space_before_it() -> None:
    late = plain(8, right_from=2)  # the left hand plays alone for two bars
    early = Piece()
    for hand, pitch, frame, length in late.events:
        if hand == "R":
            early.note("R", pitch, frame - 100, "4", length)
    for frame, kind in late.bars:
        if frame > 100:
            early.bar(frame - 100, kind)
    cut = stretch_of(late)
    assert cut.start == 100 and cut.sheet.bar_lines[0][0] > 100
    # the same music from the start of the piece draws the same picture: nothing is left of the two bars before
    assert opening.svg_of(cut.sheet)[0] == opening.svg_of(stretch_of(early).sheet)[0]


def test_it_ends_at_a_bar_line_after_at_most_four_bars() -> None:
    cut = stretch_of(plain(10))
    assert (cut.bars, cut.at_bar) == (4, True)
    assert cut.end == 200 and cut.sheet.bar_lines[-1] == (200, "normal")
    assert [f for f, _ in cut.sheet.bar_lines] == [50, 100, 150, 200]
    assert cut.width <= opening.MAX_WIDTH
    # a piece of three bars: the three
    assert stretch_of(plain(3)).bars == 3
    # a rest bar for the right hand ends the opening
    rests = plain(6)
    rests.events = [e for e in rests.events if not (e[0] == "R" and e[2] >= 100)]
    rests.rows = {f: [p for p in parts if not (p.startswith("R") and f >= 100)] for f, parts in rests.rows.items()}
    assert stretch_of(rests).bars == 2


def test_the_most_bars_that_fit_in_ninety_staff_spaces() -> None:
    dense = plain(10, per_bar=12, figure="16")
    cut = stretch_of(dense)
    assert 1 <= cut.bars < 4 and cut.at_bar and cut.width <= opening.MAX_WIDTH
    # one more bar would not fit
    from aitu_backend.library.opening import _plan_width, _right_hand_sheet

    sheet = f1.read(dense.text())
    longer = _right_hand_sheet(sheet, cut.start, 50 * (cut.bars + 1), [])
    assert _plan_width(longer) > opening.MAX_WIDTH


def test_a_first_bar_that_is_too_long_is_cut_after_its_last_note_that_fits_and_never_inside_a_beam() -> None:
    piece = Piece()
    for group in range(14):  # 14 beamed groups of four semicorcheas in one bar of 280 frames
        for i in range(4):
            beam = f"b{group + 1}={'0' if i == 0 else '2'}/{'2' if i < 3 else '0'}"
            piece.note("R", ["C5", "E5", "G5", "E5"][i], group * 20 + i * 5, "16", 4, beam + " up")
    piece.bar(280)
    piece.bar(560)
    cut = stretch_of(piece)
    assert cut.at_bar is False and cut.bars == 1
    assert cut.width <= opening.MAX_WIDTH and cut.sheet.bar_lines == []
    kept = {n.beam for n in cut.sheet.notes}
    assert 3 <= len(kept) < 14
    for group in kept:  # every group that is drawn is drawn whole
        assert sum(1 for n in cut.sheet.notes if n.beam == group) == 4
    # and it is the widest cut: one more group would not fit
    assert cut.end == len(kept) * 20


def test_a_pickup_is_the_first_bar() -> None:
    piece = Piece()
    piece.note("R", "G4", 0, "4")  # one beat before the first bar line
    piece.bar(25)
    for b in range(5):
        for i in range(2):
            piece.note("R", "C5", 25 + b * 50 + i * 25, "4")
        piece.bar(75 + b * 50)
    cut = stretch_of(piece)
    assert cut.start == 0 and cut.bars == 4 and cut.at_bar
    assert [f for f, _ in cut.sheet.bar_lines] == [25, 75, 125, 175]
    assert cut.sheet.notes[0].step == "G" and cut.sheet.notes[0].frame == 0


def test_the_closing_bar_line_keeps_its_kind_but_a_repeat_start_is_a_plain_line() -> None:
    piece = plain(6).bar(200, "final")
    assert stretch_of(piece).sheet.bar_lines[-1] == (200, "final")
    other = plain(6)
    other.bars = [(f, "repeat-start" if f == 200 else k) for f, k in other.bars]
    assert stretch_of(other).sheet.bar_lines[-1] == (200, "normal")


def test_high_ledger_notes_ottava_and_low_notes_stay_inside_the_picture() -> None:
    piece = Piece()
    piece.note("R", "C4", 0, "4").note("R", "C8", 12, "4").note("R", "G3", 25, "4")
    piece.note("R", "A6", 37, "4", 10, "8va")
    piece.bar(50)
    piece.note("R", "B2", 50, "4").note("R", "C7", 62, "4", 10, "8va")
    piece.bar(100)
    cut = stretch_of(piece)
    svg, width, height = opening.svg_of(cut.sheet)
    ys = [float(y) for y in re.findall(r'translate\([-\d.]+,([-\d.]+)\)', svg)]
    assert ys and min(ys) > 0 and max(ys) < height  # every glyph is inside the box
    for x1, y1, x2, y2 in re.findall(r'<line x1="([-\d.]+)" y1="([-\d.]+)" x2="([-\d.]+)" y2="([-\d.]+)"', svg):
        assert -0.01 <= float(y1) <= height + 0.01 and -0.01 <= float(y2) <= height + 0.01
        assert -0.01 <= float(x1) <= width + 0.01 and -0.01 <= float(x2) <= width + 0.01
    # the box is taller than the staff alone (the ledger lines), but not by the lower staff
    assert height > 10 and height < 30
    # the bar lines stop at the staff
    bars = [float(y2) for x1, y1, x2, y2 in re.findall(r'<line x1="([-\d.]+)" y1="([-\d.]+)" x2="([-\d.]+)" y2="([-\d.]+)"', svg)
            if x1 == x2 and float(y2) - float(y1) > 3.0]
    top_staff = staff_lines(svg)[0]
    assert bars and all(abs((y2 - top_staff) - 4.0) < 0.3 or y2 - top_staff <= 4.3 for y2 in bars)


def test_a_sheet_with_no_bar_lines_ends_with_one_line_and_a_left_hand_alone_has_no_opening() -> None:
    piece = Piece()
    for i in range(30):
        piece.note("R", "C5", i * 12, "4")
    cut = stretch_of(piece)
    assert cut.at_bar and len(cut.sheet.bar_lines) == 1
    left = Piece().note("L", "C3", 0, "2")
    assert opening.stretch(f1.read(left.text())) is None


# ------------------------------------------------------------------------------------------------------ the routes


def give(owner: int, project_id: str, piece: Piece) -> None:
    """The sheet and the notes of a project: written where the part keeps them."""
    pipeline.save_note_events(project_id, piece.note_events(), 12.0, "x")
    paths.part_frames_path(project_id).write_text(piece.text(), encoding="utf-8")


def work_with_sheet(owner: int, piece: Piece | None = None) -> str:
    project = file_one(owner, a_work("NOCTURNE", "Op. 9", "No. 2"))
    give(owner, project, piece or plain(8))
    return project


def listed(client: TestClient, project: str) -> dict:
    return next(w for w in client.get("/classical/works").json()["works"] if w["projectId"] == project)


def test_a_work_with_no_sheet_has_no_opening(people: dict) -> None:
    master, client = people["master"]
    bare = file_one(master, a_work("NOCTURNE", "Op. 9", "No. 2"))
    assert listed(client, bare)["opening"] is None
    for kind in ("svg", "wav"):
        assert client.get(f"/classical/works/{bare}/opening.{kind}").status_code == 404
    assert client.get("/classical/works/no-such/opening.svg").status_code == 404
    # a project that is no work
    plain_project = bundle.create_project(owner_id=master, title="plain").id
    assert client.get(f"/classical/works/{plain_project}/opening.svg").status_code == 404
    # a sheet of a hand that plays nothing, and a sheet that cannot be read
    left = file_one(master, a_work("NOCTURNE", "Op. 10"))
    give(master, left, Piece().note("L", "C3", 0, "2"))
    assert client.get(f"/classical/works/{left}/opening.svg").status_code == 404
    broken = file_one(master, a_work("NOCTURNE", "Op. 11"))
    paths.part_frames_path(broken).write_text("this is no sheet\n", encoding="utf-8")
    assert client.get(f"/classical/works/{broken}/opening.svg").status_code == 404


def test_the_row_carries_a_version_that_costs_one_stat_and_the_routes_answer_for_it(people: dict) -> None:
    master, client = people["master"]
    project = work_with_sheet(master)
    found = listed(client, project)["opening"]
    assert found and found.startswith(opening.DESIGN + ".")
    sheet = paths.part_frames_path(project)
    stat = sheet.stat()
    # the version of the sheet and, at its end, the version of the sound setting (8 hex characters)
    assert found == f"{opening.DESIGN}.{stat.st_size}.{stat.st_mtime_ns // 1_000_000}.{render.setting_version(setting.DEFAULT)}"
    assert opening.versions([(master, project, project)]) == {project: found}
    assert opening.version(master, project, project) == found
    picture = client.get(f"/classical/works/{project}/opening.svg", params={"v": found})
    assert picture.status_code == 200 and picture.headers["content-type"].startswith("image/svg+xml")
    assert picture.headers["cache-control"] == "private, max-age=31536000, immutable"
    assert picture.text.startswith("<svg") and len(staff_lines(picture.text)) == 5
    stale = client.get(f"/classical/works/{project}/opening.svg", params={"v": "old"})
    assert stale.status_code == 200 and stale.headers["cache-control"] == "private, no-cache"
    assert client.get(f"/classical/works/{project}/opening.svg").headers["cache-control"] == "private, no-cache"
    sounded = client.get(f"/classical/works/{project}/opening.wav", params={"v": found})
    assert sounded.status_code == 200 and sounded.headers["content-type"] == "audio/wav"
    assert sounded.headers["cache-control"] == "private, max-age=31536000, immutable"
    # the save of the details gives the same row
    assert client.patch(f"/classical/works/{project}", json={}).json()["opening"] == found


def test_another_user_gets_404_for_both(people: dict) -> None:
    master, boss = people["master"]
    _, anna = people["anna"]
    project = work_with_sheet(master)
    for kind in ("svg", "wav"):
        assert anna.get(f"/classical/works/{project}/opening.{kind}").status_code == 404
        assert boss.get(f"/classical/works/{project}/opening.{kind}").status_code == 200
    assert anna.get("/classical/works").json()["works"] == []


def test_the_picture_is_made_again_when_the_sheet_changes(people: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    master, client = people["master"]
    project = work_with_sheet(master)
    made: list[int] = []
    real = opening.svg_of
    monkeypatch.setattr(opening, "svg_of", lambda sub: (made.append(1), real(sub))[1])
    first = listed(client, project)["opening"]
    before = client.get(f"/classical/works/{project}/opening.svg", params={"v": first}).text
    again = client.get(f"/classical/works/{project}/opening.svg", params={"v": first}).text
    assert again == before and len(made) == 1  # the second time it is the file
    folder = paths.tmp_dir() / str(master) / project / "opening"
    assert [p.name for p in folder.glob("*.svg")] == [f"opening-{first}.svg"]
    # the notes of the right hand change: another sheet, another version, another picture, and the old file is gone
    give(master, project, plain(8, per_bar=2, figure="2"))
    now = listed(client, project)["opening"]
    assert now != first
    after = client.get(f"/classical/works/{project}/opening.svg", params={"v": now}).text
    assert after != before and len(made) == 2
    assert [p.name for p in folder.glob("*.svg")] == [f"opening-{now}.svg"]


def wav_info(raw: bytes, tmp_path: Path) -> tuple[int, int, int, list[int]]:
    path = tmp_path / "opening.wav"
    path.write_bytes(raw)
    with wave.open(str(path)) as handle:
        frames = handle.readframes(handle.getnframes())
        samples = list(memoryview(frames).cast("h"))
        return handle.getframerate(), handle.getnchannels(), handle.getsampwidth(), samples


def test_the_sound_is_the_stretch_with_both_hands_and_a_fade(people: dict, tmp_path: Path) -> None:
    master, client = people["master"]
    piece = plain(10)  # four bars of 50 frames: 8 s of the music would be 10 s, the opening is 200 frames = 8 s
    project = work_with_sheet(master, piece)
    answer = client.get(f"/classical/works/{project}/opening.wav")
    assert answer.status_code == 200
    rate, channels, width, samples = wav_info(answer.content, tmp_path)
    # the sampled piano: stereo, 16 bits, 44.1 kHz
    assert (rate, channels, width) == (engine.SAMPLE_RATE, 2, 2)
    # only the notes of the stretch were rendered: four bars, a left note and four right notes each
    assert [call["notes"] for call in sound_fakes.calls] == [4 * 5]
    # the bar lines inside the stretch lift the pedal (50 frames = 2 s apart); the one that closes it does not
    assert sound_fakes.calls[0]["bar_ms"] == [2000.0, 4000.0, 6000.0]
    # 4 bars of 50 frames = 8 s; the sound is at most MAX_SECONDS long
    assert len(samples) == int(opening.MAX_SECONDS * rate) * 2
    assert max(abs(s) for s in samples[: rate * 2]) > 1000  # it sounds from the start
    tail = samples[-int(0.02 * rate) * 2 :]
    assert max(abs(s) for s in tail) < 50  # and fades out


def test_the_length_of_a_short_stretch_is_its_music_and_a_tail(people: dict, tmp_path: Path) -> None:
    master, client = people["master"]
    piece = plain(2)  # two bars; the second has no bar line after it: the stretch closes after its last note
    project = work_with_sheet(master, piece)
    end = stretch_of(piece).end
    assert end == 50 + 37 + 1
    rate, _, _, samples = wav_info(client.get(f"/classical/works/{project}/opening.wav").content, tmp_path)
    assert len(samples) == int((end * 0.04 + 0.4) * rate) * 2


def test_the_sound_starts_at_the_first_note_of_the_right_hand(people: dict) -> None:
    master, client = people["master"]
    project = work_with_sheet(master, plain(8, right_from=2))  # two bars of the left hand alone first
    assert client.get(f"/classical/works/{project}/opening.wav").status_code == 200
    seen = [sound_fakes.calls[0]["on_ms"]]
    assert seen[0][0] == pytest.approx(0.0, abs=1.0)  # the first note of the stretch is at 0
    assert seen[0][-1] < 4 * 50 * 40  # inside four bars
    assert len(seen[0]) == 4 * 5


def test_another_sound_setting_is_another_version_and_another_file(
    people: dict, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The ``?v=`` of the row changes with the user's sound setting, and the sound is made again with it."""
    from aitu_backend.sound import store

    master, client = people["master"]
    project = work_with_sheet(master, plain(10))
    first = listed(client, project)["opening"]
    assert client.get(f"/classical/works/{project}/opening.wav", params={"v": first}).status_code == 200
    brighter = setting.SoundSetting(eq_db=(0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 6.0))
    monkeypatch.setattr(store, "setting_for_current_user", lambda: brighter)
    now = listed(client, project)["opening"]
    assert now != first and now.split(".")[:3] == first.split(".")[:3]
    assert client.get(f"/classical/works/{project}/opening.wav", params={"v": now}).status_code == 200
    assert [call["setting"] for call in sound_fakes.calls] == [setting.DEFAULT, brighter]
    # the file of the older setting is gone: one opening sound is kept
    folder = paths.tmp_dir() / str(master) / project / "opening"
    assert len(list(folder.glob("opening-*.wav"))) == 1


def test_the_classical_rules_still_see_the_row(people: dict) -> None:
    master, client = people["master"]
    project = work_with_sheet(master)
    row = listed(client, project)
    assert row["title"] == classical.display_title(a_work("NOCTURNE", "Op. 9", "No. 2")) and row["partId"] == project
