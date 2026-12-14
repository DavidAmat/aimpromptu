# Copied from aitu-backend/ocr/aitu_ocr/second_pass/build.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""The walk with its times -> the app's sheet "as printed", the sounding notes and the body of `notes.pmn`."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import numpy as np

from aitu_backend.pmn.columns import encode_hands
from aitu_backend.pmn.notes import Notes
from aitu_backend.sheet.sheet.common import renumber_beams
from aitu_backend.sheet.sheet.data import ExtraStaff, Note, Sheet
from aitu_backend.sheet.sheet.frames import printed_columns
from aitu_backend.sheet.sheet.pitch import pitch_to_midi

from .model import INFO, WARNING, HeadKey, Problem, Sounding
from .walk import STAFF_NO, Walk

TRILL_ORNAMENT = {"tr": "trill", "trzz": "trill", "zz": "shorttrill"}
TRILL_ACC = {"#": 1, "b": -1, "n": 0, "x": 2, "bb": -2}
TEXT_HAND_ORDER = {2: 0, 1: 1, 3: 2, 4: 3}  # the order of the hands in a line of F1 text


def frames_of(walk: Walk, end_ms: float) -> int:
    """`ColRec.frame` of every column (one 40 ms column per distinct onset, `printed_columns`); returns the frame
    of the end of the passage (where the next compás would start)."""
    ms = np.array([c.ms for c in walk.cols] + [end_ms], dtype=float)
    frames = printed_columns(ms)
    for c, f in zip(walk.cols, frames[:-1]):
        c.frame = int(f)
    return int(frames[-1])


def build_sheet(
    walk: Walk, end_frame: int, quarter_ms: float, problems: list[Problem]
) -> tuple[Sheet, dict[HeadKey, Note]]:
    cols = walk.cols

    def frame_at(index: int) -> int:
        return cols[index].frame if index < len(cols) else end_frame

    # a grupo with one stem in the whole passage goes on outside it: the sheet cannot hold a group of one note
    for gid, stems in walk.grupo_positions.items():
        if len(stems) == 1:
            u = stems[0][0]
            problems.append(
                Problem(
                    "grupo-cut",
                    INFO,
                    u.ai,
                    u.col.line,
                    "a grupo of one stem here goes on outside the passage: drawn with no grupo",
                )
            )
            for v in stems[0]:
                v.beam, v.counts = None, None
    # the wavy lines: between the last column they cover and the next one
    for u, after in walk.wavy_ends:
        if after < 0:
            continue
        a, b = frame_at(after), frame_at(after + 1)
        u.trill_end = round((a + b) / 2, 2)
    note_of: dict[HeadKey, Note] = {}
    notes: list[Note] = []
    by_rec: dict[int, Note] = {}
    stem2_len: dict[int, float] = {}
    slots: dict[tuple, dict[int, int]] = (
        {}
    )  # the order of the grace units of one column and hand (F1 numbers them)
    for r in walk.heads:
        u = r.unit
        unit = u.unit
        staff = STAFF_NO[u.staff]
        head = r.of.head if r.of is not None else r.head
        trill = unit.trill
        n = Note(
            time=None,
            staff=staff,
            step=head.letter,
            alter=r.alter,
            octave=head.octave + r.ottava,
            figure=unit.figure,
            dots=unit.dots,
            tuplet=u.tuplet,
            beam=u.beam,
            tgroup=u.tgroup,
            grace=("acc" if unit.size == "gr/" else "unacc") if u.grace else None,
            gslot=_slot(slots, u) if u.grace else 0,
            ornaments=(TRILL_ORNAMENT[trill[0]],) if trill is not None else (),
            ottava=r.ottava,
            frame=u.col.frame,
            on_ms=u.col.ms,
            len_ms=u.len_ms if u.grace else float(u.dur) * quarter_ms,
            trill_end=u.trill_end,
            trill_acc=TRILL_ACC[trill[1]] if trill is not None and trill[1] is not None else None,
            print_small=unit.size == "sm",
            stem={"up": 1, "dn": -1}.get(unit.stem) if unit.stem else None,
            beam_counts=u.counts if u.beam is not None else None,
            stem2=r.of is not None,
            grace_after=u.grace and u.grace_after,
            sign_printed=_sign_printed(r),
        )
        notes.append(n)
        note_of[r.key] = n
        by_rec[id(r)] = n
        if r.of is not None:
            stem2_len[id(r.of)] = max(stem2_len.get(id(r.of), 0.0), n.len_ms)
    for r in walk.heads:  # a head with a second stem sounds as long as its longer stem
        if id(r) in stem2_len:
            n = by_rec[id(r)]
            n.len_ms = max(n.len_ms, stem2_len[id(r)])
    sheet = Sheet(
        notes=notes,
        clefs=dict(walk.header_clefs),
        clef_changes=_real_changes(
            {(frame_at(i), s): c for i, s, c in walk.clef_changes}, walk.header_clefs
        ),
        key=walk.header_key,
        key_changes=[
            (f, k)
            for f, _, k in _real_changes(
                {(frame_at(i), 0): k for i, k in walk.key_changes}, {0: walk.header_key}
            )
        ],
        quarter_ms=quarter_ms,
        printed=True,
        bar_lines=sorted(((frame_at(i), kind) for i, kind in walk.bars), key=lambda x: x[0]),
        extra_staff=walk.extra,
        # the pentagrama Y (review 3): with a pentagrama X only (the validator names a second pentagrama extra Y)
        extra_staff2=walk.extra2 if walk.extra is not None else None,
        rests=[(c.frame, float(c.rest) * quarter_ms) for c in cols if c.rest is not None],
    )
    if 3 not in {n.staff for n in notes} and walk.extra is None:
        sheet.clefs.pop(3, None)
    if sheet.extra_staff2 is None:
        sheet.clefs.pop(4, None)
    sheet.sort()
    _canonical_numbers(sheet)
    return sheet, note_of


def _sign_printed(r) -> bool:
    """The print has a sign before this head (review 2, render-colisiones): the drawing shows it, a courtesy sign
    too (``Note.sign_printed``). A second stem (``=``) is not a head."""
    return r.of is None and r.head.sign is not None


def _real_changes(at: dict[tuple[int, int], object], first: dict[int, object]) -> list:
    """The changes (the last one written at a column wins) that change something, as (frame, staff, value), in the
    order of the F1 text. Keys of `at` are (frame, staff)."""
    now = dict(first)
    out = []
    for (f, s), v in sorted(at.items(), key=lambda x: (x[0][0], TEXT_HAND_ORDER.get(x[0][1], 0))):
        if now.get(s) != v:
            out.append((f, s, v))
            now[s] = v
    return out


def _slot(slots: dict[tuple, dict[int, int]], u) -> int:
    here = slots.setdefault((u.col.index, u.staff), {})
    return here.setdefault(id(u), len(here))


def _text_order(n: Note) -> tuple:
    return (n.frame, TEXT_HAND_ORDER.get(n.staff, 3), 0 if n.grace else 1, n.gslot, n.stem2, n.midi)


def _canonical_numbers(sheet: Sheet) -> None:
    """Beam and tuplet group numbers as `f1.read` gives them back from `f1.write` (so the text reads back equal)."""
    beams = renumber_beams(
        sorted(sheet.notes, key=lambda n: (n.frame, -n.staff, 0 if n.grace else 1, n.gslot, n.midi))
    )
    groups: dict[int, int] = {}
    for n in sorted(sheet.notes, key=_text_order):
        if n.tgroup is not None and n.tgroup not in groups:
            groups[n.tgroup] = len(groups) + 1
    for n in sheet.notes:
        if n.beam is not None:
            n.beam = beams[n.beam]
        if n.tgroup is not None:
            n.tgroup = groups[n.tgroup]


def sounding_of(walk: Walk, note_of: dict[HeadKey, Note]) -> list[Sounding]:
    out = []
    for r in walk.heads:
        if r.of is not None:
            continue
        n = note_of[r.key]
        out.append(Sounding(n.midi, float(n.on_ms), float(n.len_ms), n.staff, r.key))
    out.sort(key=lambda s: (s.on_ms, s.midi, s.hand))
    return out


def played_extra(extra: ExtraStaff | None) -> bool:
    """The pentagrama X is the third pentagrama of the piano (format section 3: `U`, `L`, `X` of one size, from top
    to bottom), so its notes are played; else it is an ossia or an orchestra part (small, or not below L)."""
    return extra is not None and not extra.small and extra.place == "below"


def pmn_of(
    sounding: list[Sounding], problems: list[Problem], extra_staff: ExtraStaff | None = None
) -> dict[str, Any]:
    """The body of `notes.pmn` (07's `pmn_body`): the notes of the pentagramas U and L, and of X when it is the third
    pentagrama of the piano (`played_extra`; with the hand of `ExtraStaff.hand`, the mano izquierda below L); two
    heads of one hand, key and onset are one note (the longer)."""
    third = played_extra(extra_staff)
    best: dict[tuple, Sounding] = {}
    extra = 0
    for s in sounding:
        if s.hand == 3 and third:
            s = replace(s, hand=extra_staff.hand or 2)
        if s.hand not in (1, 2):
            extra += 1
            continue
        if not 21 <= s.midi <= 108:
            problems.append(
                Problem(
                    "out-of-range",
                    WARNING,
                    s.head[0],
                    None,
                    f"midi {s.midi} is outside the piano: left out of notes.pmn",
                )
            )
            continue
        k = (s.hand, s.midi, round(s.on_ms, 6))
        if k not in best or s.len_ms > best[k].len_ms:
            best[k] = s
    if extra:
        problems.append(
            Problem(
                "extra-not-in-pmn",
                INFO,
                None,
                None,
                f"{extra} heads of the pentagrama extra are in the sheet and not in notes.pmn (an ossia would sound twice)",
            )
        )
    kept = sorted(best.values(), key=lambda s: (s.on_ms, s.midi))
    notes = Notes.build(
        key=[s.midi - 21 for s in kept],
        on_ms=[s.on_ms for s in kept],
        len_ms=[max(s.len_ms, 1.0) for s in kept],
        hand=[s.hand for s in kept],
    )
    return pmn_body(notes)


def pmn_body(notes: Notes, *, title: str = "") -> dict[str, Any]:
    """The body of a ``notes.pmn`` file (version 2; a copy of 07's ``omr.app.pmn_body``)."""
    end = float(np.max(notes.on_ms + notes.len_ms)) if len(notes) else 0.0

    def ms(v: float) -> float | int:
        r = round(float(v), 3)
        return int(r) if r.is_integer() else r

    return {
        "format": "aimpromptu-pmn",
        "version": 2,
        "lowestMidi": 21,
        "keys": 88,
        "frameMs": 10,
        "timeUnit": "ms",
        "durationMs": ms(end),
        "title": title or None,
        "id": notes.id.tolist(),
        "key": notes.key.tolist(),
        "onMs": [ms(v) for v in notes.on_ms],
        "lenMs": [ms(v) for v in notes.len_ms],
        "velocity": notes.velocity.tolist(),
        "hand": encode_hands(notes.hand),
        "removed": [],
        "handGuessed": [],
    }


__all__ = ["build_sheet", "frames_of", "pitch_to_midi", "pmn_of", "sounding_of"]
