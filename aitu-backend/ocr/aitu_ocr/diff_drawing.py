"""The diff drawing of plan section 2.6: the drawing of the READING with what is wrong in red.

Two severities (the severity table of `aitu_ocr.metrics.compare`): CRITICAL (red `#d00`: it changes what is played)
and MINOR (orange `#e80`: only the drawing).

- a head of the reading with no partner in the truth (`wrong-place`), or with a critical field (sign, figure,
  puntillos, nota de adorno or not: `wrong-fields`): a red outline, its inside black when filled;
- a head with only minor fields (a puntillo, a size that takes time, a column shift: `minor`; a ligadura is never a
  difference): an orange outline;
- a unit with a wrong figure (`stem_wrong`, critical): its stem, flag and líneas gruesas in red (`wrong-grupo`),
  its second stems (``stem2``) too; a unit with only a grupo difference (`minor`) is not coloured (gate G7);
- a head of the truth that the reading missed (`missing`): drawn in red, head and stem, from its truth note (the
  second pass of the truth: its name, octave, octava line, figure, puntillos, stem side, size), with no grupo, no
  printed number and no trino, in the frame of the reading column it is aligned with, or in a new frame between the
  two reading columns it falls between (one frame per truth column). The reading keeps its columns, their order and
  their times: a new frame splits the time between its two reading columns, so the engine shares that gap; only when
  no free 40 ms frame is left between them does everything after move later by whole frames (a little more room);
- nothing else is coloured: every wrong, missing or extra mark is listed in words by the runner, with its severity;
- an unreadable reading: the truth, every head `missing`.

`draw(comparison, crop=None, width=None) -> str | None` (the SVG; None when nothing can be drawn) never raises;
`drawing_error()` gives the error of the last `draw` (None when it drew). `diff(comparison) -> Drawing` gives both.
`layout=` (3B.4.6; off by default): the reading's `<crop>.layout.json`: the reading is drawn at the original's relative x
(`aitu_ocr.drawing.places_of`; a missing head, with no x of its own, stands between its neighbours).
"""

from __future__ import annotations

from dataclasses import replace

from aitu_ocr.drawing import Drawing, places_of, render
from aitu_ocr.metrics import Comparison, diff_marks
from aitu_ocr.second_pass import second_pass

#: The look of the three classes (E2's engine: `render_frames(colors=...)`).
RED = "#d00"
ORANGE = "#e80"
COLORS = {
    "wrong-place": {"fill": "#000", "stroke": RED, "stroke-width": 0.16},
    "wrong-fields": {"fill": "#000", "stroke": RED, "stroke-width": 0.16},
    "minor": {"fill": "#000", "stroke": ORANGE, "stroke-width": 0.16},
    "missing": {"fill": RED},
    "wrong-grupo": {"fill": RED},
    "minor-grupo": {"fill": ORANGE},
}
#: Where a missing note goes after the last column of the reading, when no bar line closes it: this many frames on.
AFTER_END = 13

_last_error: str | None = None


def drawing_error() -> str | None:
    """The error of the last `draw` (None when it drew)."""
    return _last_error


def draw(comparison: Comparison, crop=None, *, width: float | None = None, layout: dict | None = None) -> str | None:
    """The diff drawing of one crop as the text of one SVG element, or None when nothing can be drawn (the reason:
    `drawing_error()`). `crop` is not needed: the drawing takes the natural width of its content."""
    global _last_error
    d = diff(comparison, width=width, layout=layout)
    _last_error = d.error
    return d.svg or None


def diff(c: Comparison, *, width: float | None = None, layout: dict | None = None) -> Drawing:
    """The diff drawing and its problems (those of the second pass of the reading). Never raises."""
    try:
        truth = second_pass([c.truth])
        if c.unreadable:
            sheet = truth.sheet
            for n in sheet.notes:
                n.mark = None if n.stem2 else "missing"
                n.stem_mark = "missing"
            out = render(sheet, width=width, colors=COLORS)
            out.problems = truth.problems + out.problems
            return out
        read = second_pass([c.read])
        sheet, note_of = read.sheet, read.note_of
        marks = diff_marks(c)
        coloured = False
        for h in marks.heads:
            mark = (
                "wrong-place"
                if h.state == "wrong-place"
                else None
                if h.severity == "none"
                else "wrong-fields"
                if h.severity == "critical"
                else "minor"
            )
            if mark is not None:
                note_of[(0, h.ref.column, h.ref.staff, h.ref.unit, h.ref.head)].mark = mark
                coloured = True
        # only a critical unit (a wrong figure) colours its stem and líneas gruesas; a grupo difference alone is not
        # coloured (the user, gate G7: beams drawn right must not look wrong); it stays in the list of rows
        unit_mark = {
            (u.column, u.staff, u.unit): "wrong-grupo"
            for u in marks.units
            if u.stem_wrong and u.severity == "critical"
        }
        for key, n in note_of.items():
            if key[1:4] in unit_mark:
                n.stem_mark = unit_mark[key[1:4]]
                coloured = True
        if marks.missing:
            _add_missing(sheet, note_of, truth, marks.missing)
            coloured = True
        places = None
        if layout is not None:
            try:
                places = places_of([c.read], note_of, sheet, layout)
            except Exception:  # a layout that does not fit: drawn as before
                places = None
        out = render(sheet, width=width, colors=COLORS if coloured else None, places=places)
        out.problems = read.problems + out.problems
        return out
    except Exception as exc:  # never raise: the runner shows the error
        return Drawing(error=f"{type(exc).__name__}: {exc}")


def _add_missing(sheet, note_of, truth, missing) -> None:
    """Add the missing heads of the truth to the reading's sheet (see the module docstring)."""
    col_note = (
        {}
    )  # reading column -> one of its notes (its frame is the column's, also after a shift)
    for key, n in note_of.items():
        col_note.setdefault(key[1], n)

    def frame_of(ci: int | None) -> int | None:
        return None if ci is None else col_note[ci].frame

    def missing_note(m, frame: int):
        t = truth.note_of[(0, m.truth.column, m.staff, m.truth.unit, m.truth.head)]
        return replace(
            t,
            frame=frame,
            on_ms=frame * 40.0,
            beam=None,
            beam_counts=None,
            tuplet=None,
            tgroup=None,
            ornaments=(),
            trill_end=None,
            trill_acc=None,
            mark="missing",
            stem_mark="missing",
        )

    if any(m.staff == "X" for m in missing) and sheet.extra_staff is None:
        sheet.extra_staff = truth.sheet.extra_staff
        if 3 in truth.sheet.clefs:
            sheet.clefs[3] = truth.sheet.clefs[3]
    gaps: dict[tuple, list[int]] = {}
    for m in missing:
        if m.read_column is None:
            gaps.setdefault(m.between, [])
            if m.truth.column not in gaps[m.between]:
                gaps[m.between].append(m.truth.column)
    placed: dict[int, int] = {}  # truth column -> its new frame
    # right to left: a shift moves only what stands after the gap, the gaps on its left keep their frames
    order = sorted(gaps, key=lambda g: (-1 if g[1] is None else 0, -(frame_of(g[1]) or 0)))
    for a, b in order:
        cols = sorted(gaps[(a, b)])
        fa = frame_of(a) if a is not None else -1
        if b is not None:
            fb = frame_of(b)
        else:
            later = [f for f, _ in sheet.bar_lines if f > fa]
            fb = min(later) if later else fa + AFTER_END
        need = len(cols) - (fb - fa - 1)
        if need > 0:
            _shift(sheet, fb, need)
            fb += need
        prev = fa
        for i, tc in enumerate(cols):
            f = max(prev + 1, fa + round((i + 1) * (fb - fa) / (len(cols) + 1)))
            placed[tc] = f
            prev = f
    for m in missing:
        frame = frame_of(m.read_column) if m.read_column is not None else placed[m.truth.column]
        sheet.notes.append(missing_note(m, frame))
    sheet.sort()


def _shift(sheet, start: int, by: int) -> None:
    """Move everything at or after the frame `start` later by `by` frames."""
    for n in sheet.notes:
        if n.frame is not None and n.frame >= start:
            n.frame += by
            n.on_ms = (n.on_ms or 0.0) + by * 40.0
        if n.trill_end is not None and n.trill_end >= start:
            n.trill_end += by
    sheet.bar_lines = [(f + by if f >= start else f, k) for f, k in sheet.bar_lines]
    sheet.key_changes = [(f + by if f >= start else f, k) for f, k in sheet.key_changes]
    sheet.clef_changes = [(f + by if f >= start else f, s, c) for f, s, c in sheet.clef_changes]
