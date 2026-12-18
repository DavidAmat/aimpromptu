"""The opening of a work of the classical section (implementation 09, Phase 6b, section 8.1 of the notes): the first bars of
its right hand drawn small on one staff, and the same stretch played with both hands.

* :func:`version` is what ``WorkRow.opening`` holds: the size and the time of ``sheet.f1``, the design of this module and
  the user's sound setting, one ``stat`` a row; ``None`` when the part has no sheet. A new sheet or a new sound setting is
  a new version.
* :func:`stretch` cuts the stretch: it starts at the first note of the right hand and ends at a bar line, the most bars
  (at most :data:`MAX_BARS`) that fit in :data:`MAX_WIDTH` staff spaces, at least one; a first bar that is longer is cut
  after the last column that fits (never inside a beam or a tuplet). Only the notes of the right hand go in: the left hand
  is no part of the picture.
* :func:`svg_file` draws it with the engine of the app (``sheet/engrave/frames.py``, unchanged): the engine draws two
  staves, so the picture is made of the system it plans with the second staff, the brace and the joining line taken
  away, the bar lines cut at the staff and the box cut to the staff and its ink. No page furniture, a transparent
  background, 5 px a staff space.
* :func:`wav_file` plays the same stretch, both hands, with the sampled piano of ``aitu_backend/sound`` and the bar lines
  of the stretch: only the notes of the stretch are rendered, at most :data:`MAX_SECONDS` long, with a short fade (stereo,
  16 bits, 44.1 kHz).

Both are kept as files beside the temporary files of the part (``tmp/<user>/<part>/opening/``), named by the version, and
made again when the sheet changes. The module imports no OCR and no torch; the engine, the notes and the sound are
imported when a picture or a sound is made.
"""

from __future__ import annotations

import os
import re
import threading
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

from aitu_backend.storage import paths

if TYPE_CHECKING:  # pragma: no cover
    from aitu_backend.sheet.sheet.data import Note, Sheet

__all__ = [
    "DESIGN",
    "MAX_BARS",
    "MAX_SECONDS",
    "MAX_WIDTH",
    "PX_PER_SPACE",
    "Stretch",
    "stretch",
    "svg_file",
    "svg_of",
    "version",
    "version_of_path",
    "versions",
    "wav_file",
]

#: Changes when the cut or the drawing of this module changes, so that every picture is made again.
DESIGN = "1"
#: The most bars of an opening, and the staff width (staff spaces, clef and key signature included) they must fit in.
MAX_BARS = 4
MAX_WIDTH = 90.0
#: The staff size of every picture: 5 px a staff space.
PX_PER_SPACE = 5.0
#: The longest sound, and the fade at its end.
MAX_SECONDS = 8.0
FADE_SECONDS = 0.25
#: What the picture keeps beyond the ink: above and below, and at the two sides (staff spaces).
PAD_Y = 0.6
PAD_X = 0.3
FRAME_MS = 40.0

_lock = threading.Lock()


# ----------------------------------------------------------------------------------------------------------- versions


def version_of_path(sheet_path: Path) -> str | None:
    """``<design>.<size>.<time>`` of a ``sheet.f1`` (one ``stat``); ``None`` when there is no such file or it is empty."""
    try:
        stat = sheet_path.stat()
    except OSError:
        return None
    if stat.st_size <= 0:
        return None
    return f"{DESIGN}.{stat.st_size}.{stat.st_mtime_ns // 1_000_000}"


def _sound_version() -> str:
    """The part of every version that changes with the sound setting of the user of this request."""
    from aitu_backend.sound import render, store  # noqa: PLC0415

    return render.setting_version(store.setting_for_current_user())


def _versioned(found: str | None, sound_version: str) -> str | None:
    """``found`` with the sound setting's version at its end; ``None`` stays ``None``."""
    return None if found is None else f"{found}.{sound_version}"


def _sheet_path(layer_dir: Path, project_id: str, part_id: str) -> Path:
    return layer_dir / project_id / "parts" / part_id / "sheet.f1"


def version(owner: int, project_id: str, part_id: str | None, layer: str = "vault") -> str | None:
    """The opening version of one work (its project must be in ``layer``, the vault for a filed work)."""
    if not part_id:
        return None
    found = version_of_path(_sheet_path(paths.layer_dir(owner, layer), project_id, part_id))
    return _versioned(found, _sound_version()) if found is not None else None


def versions(items: list[tuple[int, str, str | None]]) -> dict[str, str | None]:
    """``{project id: version}`` for ``(owner, project id, first part id)`` of many works: one ``stat`` each."""
    roots: dict[int, Path] = {}
    out: dict[str, str | None] = {}
    sound_version = _sound_version()
    for owner, project_id, part_id in items:
        if not part_id:
            out[project_id] = None
            continue
        root = roots.get(owner)
        if root is None:
            root = roots[owner] = paths.layer_dir(owner, "vault")
        out[project_id] = _versioned(
            version_of_path(_sheet_path(root, project_id, part_id)), sound_version
        )
    return out


# ------------------------------------------------------------------------------------------------------------- the cut


@dataclass
class Stretch:
    """The opening of a sheet: the sheet of the right hand alone (``sheet``), the frames ``[start, end)`` it covers (``end``
    is the frame of the bar line that closes it, or of the first column left out), how many bars, and the staff width it
    takes."""

    sheet: "Sheet"
    start: int
    end: int
    bars: int
    at_bar: bool
    width: float


def _frame(note: "Note") -> int:
    return int(note.frame or 0)


def _groups(notes: list["Note"]) -> list[tuple[int, int]]:
    """The frames ``(first, last)`` of every beam group and tuplet group: a cut inside one would leave half a group."""
    spans: dict[tuple[str, int], list[int]] = {}
    for note in notes:
        if note.stem2:
            continue
        for kind, group in (("b", note.beam), ("t", note.tgroup)):
            if group is not None:
                span = spans.setdefault((kind, group), [_frame(note), _frame(note)])
                span[0], span[1] = min(span[0], _frame(note)), max(span[1], _frame(note))
    return [(a, b) for a, b in spans.values() if b > a]


def _right_hand_sheet(sheet: "Sheet", start: int, end: int, bars: list[tuple[int, str]]) -> "Sheet":
    """The sheet of the right hand from frame ``start`` to ``end`` (exclusive): its notes, the clef and the key in force,
    the bar lines inside and the one that closes it. Nothing of the page: no titles, no lyrics, no extra staff."""
    notes = [n for n in sheet.notes if n.staff == 1 and start <= _frame(n) < end]
    return replace(
        sheet,
        notes=notes,
        bars=[],
        clefs={1: sheet.clefs.get(1, "G2")},
        clef_changes=[c for c in sheet.clef_changes if c[1] == 1 and int(c[0]) < end],
        key_changes=[k for k in sheet.key_changes if k[0] < end],
        titles={},
        lyrics=[],
        user_clefs=[],
        bar_lines=bars,
        extra_staff=None,
        extra_staff2=None,
        rests=[],
        line_space=None,
    )


def _plan_width(sub: "Sheet") -> float:
    from aitu_backend.sheet.engrave import frames  # noqa: PLC0415 - the engine is loaded when a picture is made

    lay = frames.plan(sub, frames.Options(width=2000.0, frame_numbers=False))
    return float(frames.draw(lay).systems[0].width)


def _bar_frames(sheet: "Sheet", first: int) -> list[tuple[int, str]]:
    """The bar lines after the first note up to the first bar that holds no note of the right hand, and the frame of the
    last note: ``[(frame, kind)]`` in order. A sheet with no bar lines (made from audio) gets one every four quarters."""
    lines = sorted((f, k) for f, k in sheet.bar_lines if f > first)
    if not lines:
        quarter = sheet.quarter_ms or 500.0
        step = max(1, round(4 * quarter / FRAME_MS))
        lines = [(first + step * i, "normal") for i in range(1, MAX_BARS + 1)]
    return [(f, k) for f, k in lines]


def stretch(sheet: "Sheet") -> Stretch | None:
    """The opening of a sheet (module doc); ``None`` when the right hand plays nothing."""
    right = [n for n in sheet.notes if n.staff == 1 and not n.covered]
    if not right:
        return None
    first = min(_frame(n) for n in right)
    frames_of = sorted({_frame(n) for n in right})
    lines = _bar_frames(sheet, first)
    # the bars: each ends at a bar line; a bar with no note of the right hand ends the opening (a rest bar)
    ends: list[tuple[int, str]] = []
    previous = first
    rest_bar = False
    for frame, kind in lines:
        if not any(previous <= f < frame for f in frames_of):
            rest_bar = True
            break
        ends.append((frame, kind))
        previous = frame
        if len(ends) == MAX_BARS:
            break
    if len(ends) < MAX_BARS and not rest_bar and frames_of[-1] >= previous:
        # the last bar of the sheet has no bar line after it (or no bar line at all): it closes after its last note
        ends.append((frames_of[-1] + 1, "normal"))
    # a sheet with no bar lines (made from audio) draws only the closing one
    inner = [(f, k) for f, k in ends[:-1]] if sheet.bar_lines else []

    def candidate(count: int) -> tuple["Sheet", float]:
        end, kind = ends[count - 1]
        close = "normal" if kind in ("repeat-start",) else kind
        sub = _right_hand_sheet(sheet, first, end, [*inner[: count - 1], (end, close)])
        return sub, _plan_width(sub)

    for count in range(len(ends), 0, -1):
        sub, width = candidate(count)
        if width <= MAX_WIDTH:
            return Stretch(sub, first, ends[count - 1][0], count, True, width)
    # the first bar is longer than the picture: cut after the last column that fits, outside a beam or a tuplet
    spans = _groups(right)
    cuts = [f for f in frames_of[1:] if not any(a < f <= b for a, b in spans)]
    end_of_bar = ends[0][0]
    cuts = [f for f in cuts if f < end_of_bar]
    if not cuts:
        cuts = frames_of[1:2] or [end_of_bar]
    lo, hi, best = 0, len(cuts) - 1, 0
    while lo <= hi:  # the widest cut that fits (the width grows with the cut)
        mid = (lo + hi) // 2
        if _plan_width(_right_hand_sheet(sheet, first, cuts[mid], [])) <= MAX_WIDTH:
            best, lo = mid, mid + 1
        else:
            hi = mid - 1
    end = cuts[best]
    sub = _right_hand_sheet(sheet, first, end, [])
    return Stretch(sub, first, end, 1, False, _plan_width(sub))


# ------------------------------------------------------------------------------------------------------------ the picture


_RECT = '<rect width="100%" height="100%" fill="#fff"/>'


def svg_of(sub: "Sheet") -> tuple[str, float, float]:
    """The SVG of a right-hand sheet on one staff: ``(svg, width, height)`` in staff spaces."""
    from aitu_backend.sheet.engrave import frames  # noqa: PLC0415
    from aitu_backend.sheet.engrave import layout as L  # noqa: PLC0415
    from aitu_backend.sheet.engrave.svg import to_svg  # noqa: PLC0415

    lay = frames.plan(sub, frames.Options(width=2000.0, frame_numbers=False))
    eng = frames.draw(lay)
    system = eng.systems[0]
    kept = []
    for prim in system.prims:
        if prim.staff == 2 or prim.kind in ("b", "z") and prim.staff == 0:
            continue  # the lower staff, its clef and key, the brace
        if prim.staff == 0 and prim.kind == "l":
            x1, y1, x2, y2, w, dash = prim.data
            if abs(x1 - x2) < 1e-6 and x1 < 1.0 and not dash:
                continue  # the line that joins the staves at the start of the system
            if abs(x1 - x2) < 1e-6:  # a bar line goes through both staves: it ends at the staff
                prim = replace(prim, data=(x1, min(y1, 4.0), x2, min(y2, 4.0), w, dash))
        if prim.staff == 0 and L._prim_yrange(prim)[0] > 4.3:  # noqa: SLF001 - the dots of a repeat sign on the lower staff
            continue
        kept.append(prim)
    ys = [0.0, 4.0]
    for prim in kept:
        low, high = L._prim_yrange(prim)  # noqa: SLF001 - the engine's own measure of a primitive's ink
        ys += [low, high]
    top, bottom = min(ys) - PAD_Y, max(ys) + PAD_Y
    system.prims = kept
    system.ymin, system.ymax = top, bottom
    system.top = -top
    eng.margin = PAD_X
    eng.width = system.width + L.BAR_W + 2 * PAD_X
    eng.height = bottom - top
    svg = to_svg(eng, px_per_space=PX_PER_SPACE, note_ids=False)
    return svg.replace(_RECT, "", 1), eng.width, eng.height


# ------------------------------------------------------------------------------------------------------------ the files


def _folder(owner: int, part_id: str) -> Path:
    return paths.tmp_dir() / str(owner) / part_id / "opening"


def _kept(folder: Path, path: Path, pattern: str) -> None:
    for old in folder.glob(pattern):
        if old != path:
            old.unlink(missing_ok=True)


def _sheet_text(owner: int, project_id: str, part_id: str) -> tuple[str, str]:
    """``(version, text of sheet.f1)``; ``FileNotFoundError`` when there is no sheet."""
    path = _sheet_path(paths.layer_dir(owner, "vault"), project_id, part_id)
    found = _versioned(version_of_path(path), _sound_version())
    if found is None:
        raise FileNotFoundError(f"The part {part_id} has no sheet")
    return found, path.read_text(encoding="utf-8")


def _read(text: str) -> "Sheet":
    from aitu_backend.sheet.sheet import f1  # noqa: PLC0415

    return f1.read(text)


def svg_file(owner: int, project_id: str, part_id: str) -> tuple[str, Path]:
    """``(version, path)`` of the picture of a work, made when there is none for the sheet it has now. Raises
    ``FileNotFoundError`` for a part with no sheet, or whose right hand plays nothing."""
    found, text = _sheet_text(owner, project_id, part_id)
    folder = _folder(owner, part_id)
    path = folder / f"opening-{found}.svg"
    with _lock:
        if path.is_file():
            return found, path
    cut = stretch(_read(text))
    if cut is None:
        raise FileNotFoundError(f"The right hand of {part_id} plays nothing")
    svg, _, _ = svg_of(cut.sheet)
    with _lock:
        folder.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
        tmp.write_text(svg, encoding="utf-8")
        tmp.replace(path)
        _kept(folder, path, "opening-*.svg")
    return found, path


# ------------------------------------------------------------------------------------------------------------- the sound


def sound_of(
    events: list[Any],
    start_ms: float,
    end_ms: float,
    bar_frames: list[int] | None = None,
    sound: Any = None,
) -> Any:
    """The audio (float32, shape ``(n, 2)``, :data:`RATE` Hz) of the notes of ``events`` (``NoteEvent``) that start in
    ``[start_ms, end_ms)``, from ``start_ms`` on, at most :data:`MAX_SECONDS` long, with a fade at its end. Only these
    notes are rendered. ``bar_frames`` are the columns of the bar lines of the sheet (the pedal is lifted at those inside
    the stretch); ``sound`` is the sound setting (the current user's when ``None``)."""
    import numpy as np  # noqa: PLC0415

    from aitu_backend.pmn import events_file  # noqa: PLC0415
    from aitu_backend.sound import engine, render, store  # noqa: PLC0415

    rate = engine.SAMPLE_RATE
    # the onsets of a printed sheet are on the 40 ms columns: a note of a column starts within half a column of it
    half = FRAME_MS / 2
    chosen = [e for e in events if not e.removed and start_ms - half <= e.start * 1000.0 < end_ms - half]
    if not chosen:
        return np.zeros((int(0.5 * rate), 2), dtype=np.float32)
    first = min(e.start for e in chosen)  # the sound starts with its first note
    seconds = min(MAX_SECONDS, end_ms / 1000.0 - first + 0.4)
    inside = [
        e.model_copy(update={"start": e.start - first, "end": e.end - first})
        for e in chosen
        if e.start - first < seconds
    ]
    bar_ms = sorted({frame * FRAME_MS - first * 1000.0 for frame in bar_frames or []})
    bar_ms = [time for time in bar_ms if 0.0 < time < seconds * 1000.0]
    audio, sample_rate = render.render(
        events_file.notes_from_events(inside), bar_ms, sound or store.setting_for_current_user()
    )
    count = int(seconds * sample_rate)
    audio = audio[:count] if len(audio) >= count else np.pad(audio, ((0, count - len(audio)), (0, 0)))
    fade = min(int(FADE_SECONDS * sample_rate), count)
    if fade:
        ramp = (0.5 + 0.5 * np.cos(np.linspace(0.0, np.pi, fade))).astype(np.float32)
        audio = audio.copy()
        audio[count - fade :] *= ramp[:, None]
    return audio


def wav_file(owner: int, project_id: str, part_id: str) -> tuple[str, Path]:
    """``(version, path)`` of the sound of a work's opening, made when there is none for its sheet, its notes and the
    sound setting now. The version holds the setting's, so another setting is another file."""
    from aitu_backend.sound import engine, render, store  # noqa: PLC0415
    from aitu_backend.transcription import pipeline  # noqa: PLC0415

    found, text = _sheet_text(owner, project_id, part_id)
    try:
        notes_stat = pipeline.events_path(part_id).stat()
    except Exception as exc:  # noqa: BLE001 - no notes (or no such part): no sound
        raise FileNotFoundError(f"The part {part_id} has no notes") from exc
    stamp = f"{notes_stat.st_size}-{notes_stat.st_mtime_ns // 1_000_000}"
    folder = _folder(owner, part_id)
    path = folder / f"opening-{found}-{re.sub(r'[^0-9-]', '', stamp)}{render.FORMAT_SUFFIX}"
    with _lock:
        if path.is_file():
            return found, path
    sheet = _read(text)
    cut = stretch(sheet)
    stored = pipeline.load_note_events(part_id)
    if cut is None or stored is None:
        raise FileNotFoundError(f"The right hand of {part_id} plays nothing")
    chosen = store.setting_for_current_user()  # taken here: the render may run on the background worker
    frames = [frame for frame, _kind in sheet.bar_lines if cut.start < frame < cut.end]
    # the render waits its turn in the line of the process (one piano render at a time), and writes the file whole
    render.make_now(
        path,
        lambda: (
            sound_of(stored.events, cut.start * FRAME_MS, cut.end * FRAME_MS, frames, chosen),
            engine.SAMPLE_RATE,
        ),
    )
    with _lock:
        _kept(folder, path, f"opening-*{render.FORMAT_SUFFIX}")
    return found, path
