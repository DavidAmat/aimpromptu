# Copied from aitu-backend/ocr/aitu_ocr/second_pass/__init__.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""The second pass of implementation 08: annotations of consecutive crops -> the notes that sound, the app's sheet
"as printed" (F1 frames, ``printed=1``) and the body of ``notes.pmn``. See README.md in this folder.
"""

from __future__ import annotations

from aitu_backend.sheet.sheet import f1, frames

from aitu_backend.ocr.core.annotation import AnnError, Annotation, parse, resolve, validate

from .build import build_sheet, frames_of, pmn_of, sounding_of
from .model import ERROR, HeadKey, Problem, Result, Sounding
from .timing import onsets, place_graces
from .walk import Walk, duration, tuplet_ratio

__all__ = ["HeadKey", "Problem", "Result", "Sounding", "duration", "second_pass", "tuplet_ratio"]


def second_pass(annotations: list[Annotation | str], *, quarter_ms: float = 500.0) -> Result:
    """The annotations of consecutive crops, in reading order -> `Result`. Never raises on a valid annotation: what
    goes wrong is in `Result.problems`."""
    problems: list[Problem] = []
    anns: list[tuple[int, Annotation]] = []
    for ai, a in enumerate(annotations):
        if isinstance(a, str):
            try:
                a = parse(a)
            except AnnError as exc:
                problems.append(Problem("parse", ERROR, ai, exc.line, f"left out: {exc}"))
                continue
        for p in validate(a):
            problems.append(Problem("annotation", p.level, ai, p.line, f"{p.code}: {p.message}"))
        anns.append((ai, resolve(a)))
    walk = Walk(problems)
    walk.run(anns)
    ends = onsets(walk.cols, walk.compases, walk.grupo_positions, problems)
    end_ms = place_graces(walk.cols, ends, quarter_ms)
    end_frame = frames_of(walk, end_ms)
    sheet, note_of = build_sheet(walk, end_frame, quarter_ms, problems)
    text = f1.write(sheet, mode="frames")
    for message in frames.check(sheet):
        problems.append(Problem("check", ERROR, None, None, message))
    sounding = sounding_of(walk, note_of)
    pmn = pmn_of(sounding, problems, walk.extra)
    return Result(
        sheet=sheet, f1_text=text, sounding=sounding, pmn=pmn, problems=problems, note_of=note_of
    )
