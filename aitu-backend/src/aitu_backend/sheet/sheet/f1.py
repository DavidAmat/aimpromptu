"""F1, frame lines: one line per onset time, both hands on the line, notes from low to high.

Two variants of the same writing:

* **bars**: ``bar`` lines carry the bar number, meter and key; each line starts with its position in
  the bar in beats (``1``, ``2+1/2`` = half a beat after beat 2);
* **frames**: no bars and no beats, as the piano matrix notation; each line starts with its 40 ms
  column (``f57``) and runs of empty columns are written ``[]x10`` (10 empty columns).

A note is ``<pitch>:<figure>`` (``C#4:16``, ``E4:8.`` dotted), or only the pitch when the figure is
not known (a matrix note). Notes of one hand that share everything but the pitch are written as one
chord, ``A2,C#3,E3:8``. Lower-case tags after a note describe it: ``b3`` beam group 3 (every note of a
beam carries the number of its group), ``t3`` triplet (``t5:4`` = 5 in the time of 4; ``(t3`` on the first note of each tuplet group, as
ABC's ``(3``), ``grace`` /
``grace/`` (slashed) grace note, ``arp`` rolled chord, ``tr`` trill, ``trem``, ``ferm``, ``mord``,
``turn``, ``8va`` / ``8vb`` (written an octave lower / higher than it sounds), ``orn`` (an onset played inside
the ornament of the note before it: kept for the matrix, not drawn). What a printed sheet holds (implementation
07, Phase 4, from the PDF reader of research plan 02b): ``trs`` short trill (the sign with no vertical stroke),
``tr#`` / ``trs#`` (also ``b``, ``n``, ``##``, ``bb``) the trill with the accidental printed above its sign,
``~>2+1/2`` the end of the trill's wavy line (bars view: a position in the note's bar, or ``<bar>:<position>`` in a
later bar; frames view: ``~>f63`` or ``~>f61.53``, a column with at most two decimals, so that the line ends
between the same two onsets as in the print), ``small`` a note of small print played in time (not a decoration
note: its head is drawn small). The user's marks of the new sheet
(implementation 03, Phase 7; never in an LLM prompt): ``fg3`` finger 3, ``fix`` the figure was set by the user,
``asgrace`` / ``nograce`` written as a grace note / as a normal note whatever the grace rule says, ``sp`` the
spelling (Sib4 for La#4) was set by the user (2026-10-30). ``clef=treble`` before the notes of a hand
changes the clef of that hand at this time. The frames header may carry the reference figure of the new sheet,
``F1 frames frameMs=40 quarterMs=500`` (one negra lasts 500 ms; implementation 03, Phase 2). Implementation 03, Phase 8
adds what the user writes about the whole new sheet (frames view only; never in an LLM prompt): ``spaceMs=`` (the
reference figure of the spacing, when Transpose figures renamed the figures) and ``lineSpace=`` (the space between
lines, in staff spaces) in the header; implementation 07, Phase 7 adds ``printed=1``, a sheet read from a printed
sheet (``Sheet.printed``: kept as printed). After the clefs line one line per title field and per lyrics piece::

    title "Superestrella"
    artist "Aitana"
    lyric f356 f373 "Me ve" size=1.6 lift=0.5

(the words as a JSON string, ``\n`` breaks a line; ``size`` and ``lift`` in staff spaces, left out at their
defaults). Phase 8A++ adds a block moved by hand and its style, also left out at their defaults:
``at=f412 dx=1.5 dy=-3 width=12 font=geist bold=1 italic=0`` (``data.Lyric``). Implementation 04-7 adds one line
per stretch whose clef the user set by hand (``Sheet.user_clefs``), ``clefset L f1998 f2033 treble``.

Implementation 08, Phase 2 adds what a sheet read "as printed" says (frames view; ``data.Note`` and ``data.Sheet``
hold the meanings; written only when set, so the text of an older sheet does not change): ``C4!`` a sign printed
before the head (review 2: drawn whatever the sign rules say, ``Note.sign_printed``), ``up`` / ``dn`` the stem
side, ``b3=2/1`` the beam group with the beam lines on the left and the right of the stem, ``stem2`` a second stem on
the head of the same pitch (not a head), ``after`` a grace note drawn after the note before it; a line
``f80 bar`` or ``f80 bar=double`` (also ``final``, ``repeat-start``, ``repeat-end``, ``repeat-both``), a bar line just
before column 80; and the pentagrama extra: the hand ``X:``, ``X=treble`` in the clefs line and a line
``extra X=above`` (``between``, ``below``; then ``,small`` and ``,hand=R`` or ``,hand=L`` when it is not the default of its
place) after the clefs line; review 3 adds a second pentagrama extra, the hand ``Y:``, ``Y=bass`` in the clefs line
and ``extra Y=below,small``. Example::

    F1 bars
    clefs: R=treble L=bass
    bar 1 meter=4/4 key=3#
    1        L: A2:16 b1
    1+1/4    L: C#3:16 b1
    2        L: A2,E3:8 b2  R: C#4:16 t3 b3
"""

from __future__ import annotations

import json
import re
from dataclasses import replace
from fractions import Fraction

from aitu_backend.sheet.sheet.common import (
    ORN_CODES,
    ORN_NAMES,
    key_text,
    parse_key,
    parse_spn,
    renumber_beams,
    spn,
)
from aitu_backend.sheet.sheet.data import (
    CLEF_CODES,
    CLEF_NAMES,
    EXTRA_PLACES,
    TITLE_FIELDS,
    Bar,
    ExtraStaff,
    LYRIC_FONTS,
    Lyric,
    Note,
    Sheet,
    meter_quarters,
    parse_pos,
    pos_text,
)

__all__ = ["write", "read", "with_titles"]

HAND = {1: "R", 2: "L", 3: "X", 4: "Y", 0: "?"}
STAFF = {"R": 1, "L": 2, "X": 3, "Y": 4, "?": 0}
_OTTAVA = {1: "8va", -1: "8vb", 2: "15ma", -2: "15mb"}
_OTTAVA_CODES = {v: k for k, v in _OTTAVA.items()}
_FIG = {0: "breve", -1: "long"}
_FIG_CODES = {v: k for k, v in _FIG.items()}


def _tuplet_tag(ratio: str) -> str:
    return "t3" if ratio == "3/2" else f"t{ratio.replace('/', ':')}"


_TRILL_ACC = {1: "#", -1: "b", 0: "n", 2: "##", -2: "bb"}
_TRILL_ACC_CODES = {v: k for k, v in _TRILL_ACC.items()}
_TRILL_TAG = re.compile(r"(trs|tr)(##|bb|#|b|n)")
_STEM = {1: "up", -1: "dn"}
_STEM_CODES = {v: k for k, v in _STEM.items()}
_BEAM_COUNTS = re.compile(r"b(\d+)=(\d+)/(\d+)")


def _col_text(column) -> str:
    """A column of a frames sheet as text: ``63``, ``61.53`` (at most two decimals, no trailing zeros)."""
    return f"{round(float(column), 2):.2f}".rstrip("0").rstrip(".")


def _note_text(
    pitches: list[str],
    n: Note,
    beam_no: dict[int, int],
    tstart: bool = False,
    end_text=None,
    printed_marks: bool = False,
) -> str:
    """``end_text``: the text of the end of a trill's wavy line (bars view: a position in the note's bar, or
    ``<bar label>:<position>`` in a later bar); None in the frames view, where the end is a column.
    ``printed_marks``: the frames view, which alone writes the stems and beam lines of a printed sheet (the bars view
    is not changed: the PDF reader of implementation 07 keeps research fields of its own on its notes, such as a
    ``stem`` index, which this view must not write)."""
    if not printed_marks:
        n = _without_printed_marks(n)
    head = ",".join(pitches)
    if n.figure is not None:
        head += ":" + _FIG.get(n.figure, str(n.figure)) + "." * n.dots
    tags = []
    if n.tuplet:
        tags.append(("(" if tstart else "") + _tuplet_tag(n.tuplet))
    if n.beam is not None:
        counts = f"={n.beam_counts[0]}/{n.beam_counts[1]}" if n.beam_counts is not None else ""
        tags.append(f"b{beam_no[n.beam]}{counts}")
    if n.stem is not None:
        tags.append(_STEM[n.stem])
    if n.stem2:
        tags.append("stem2")
    if n.grace:
        tags.append("grace/" if n.grace == "acc" else "grace")
    if n.grace_after:
        tags.append("after")
    if n.print_small:
        tags.append("small")
    tags += [
        ORN_NAMES.get(o, o)
        + (_TRILL_ACC[n.trill_acc] if o in ("trill", "shorttrill") and n.trill_acc is not None else "")
        for o in n.ornaments
    ]
    if n.trill_end is not None:
        tags.append("~>" + (end_text(n.trill_end) if end_text else f"f{_col_text(n.trill_end)}"))
    if n.covered:
        tags.append("orn")
    if n.ottava:
        tags.append(_OTTAVA[n.ottava])
    # The user's marks of the new sheet (implementation 03, Phase 7): never in an LLM prompt.
    if n.finger:
        tags.append(f"fg{n.finger}")
    if n.fixed:
        tags.append("fix")
    if n.grace_rule:
        tags.append("asgrace" if n.grace_rule == "on" else "nograce")
    if n.spelled:
        tags.append("sp")
    return " ".join([head] + tags)


#: The fields of a sheet read "as printed" (implementation 08, Phase 2), written in the frames view only.
_PRINTED_MARKS = {"stem": None, "beam_counts": None, "stem2": False, "grace_after": False}


def _without_printed_marks(n: Note) -> Note:
    if all(getattr(n, k) == v for k, v in _PRINTED_MARKS.items()):
        return n
    return replace(n, **_PRINTED_MARKS)


def _attrs(n: Note, starts: set[int], printed_marks: bool = False) -> tuple:
    marks = (n.stem, n.beam_counts, n.stem2, n.grace_after) if printed_marks else ()
    return (
        n.figure,
        n.dots,
        n.tuplet,
        n.beam,
        n.grace,
        n.gslot,
        n.ornaments,
        n.ottava,
        n.tgroup,
        n.covered,
        n.finger,
        n.fixed,
        n.grace_rule,
        n.spelled,
        id(n) in starts,
        n.trill_end,
        n.trill_acc,
        n.print_small,
    ) + marks


def _tuplet_starts(notes: list[Note], anchors: bool = False) -> set[int]:
    """ids of the notes of the first element of each tuplet group (they get ``(t3``). With ``anchors`` one time
    can have several lines (one per column): only the first line of the group's first time is marked, and the
    later lines of that time join the group it opens."""

    def where(n: Note) -> tuple:
        if n.time is None:
            return (n.frame,)
        return (n.time, n.frame if n.frame is not None else -1) if anchors else (n.time,)

    first: dict[int, tuple] = {}
    for n in notes:
        if n.tgroup is not None and (n.tgroup not in first or where(n) < first[n.tgroup][0]):
            first[n.tgroup] = (where(n), n.staff)
    return {id(n) for n in notes if n.tgroup is not None and (where(n), n.staff) == first[n.tgroup]}


def _hand_text(
    notes: list[Note],
    clef: str | None,
    beam_no: dict[int, int],
    starts: set[int],
    end_text=None,
    printed_marks: bool = False,
) -> str:
    parts = [f"clef={CLEF_NAMES.get(clef, clef)}"] if clef else []
    opened: set[int] = set()
    # graces first (in their order), then the main notes, low to high, the second stems (``stem2``) after the heads;
    # equal attributes -> one chord
    ordered = sorted(notes, key=lambda n: (0 if n.grace else 1, n.gslot, printed_marks and n.stem2, n.midi))
    group: list[Note] = []
    for n in ordered + [None]:
        if group and (n is None or _attrs(n, starts, printed_marks) != _attrs(group[0], starts, printed_marks)):
            first = id(group[0]) in starts and group[0].tgroup not in opened
            if first:
                opened.add(group[0].tgroup)
            parts.append(
                _note_text(
                    [spn(m.step, m.alter, m.octave) + ("!" if printed_marks and m.sign_printed else "") for m in group],
                    group[0],
                    beam_no,
                    first,
                    end_text,
                    printed_marks,
                )
            )
            group = []
        if n is not None:
            group.append(n)
    return " ".join(parts)


def _slices(sheet: Sheet, key) -> dict:
    out: dict = {}
    for n in sheet.notes:
        out.setdefault(key(n), {}).setdefault(n.staff, []).append(n)
    return out


def write(sheet: Sheet, *, mode: str = "bars", anchors: bool = False) -> str:
    """The sheet as F1 text. ``mode`` is ``"bars"`` (needs bars) or ``"frames"`` (needs frames).

    ``anchors`` (bars only, phase 6): each line also carries the 40 ms column of its notes after the position
    (``2+1/2 f57  L: ...``); notes of one time with different columns (grace notes) get one line each.
    """
    if mode == "bars":
        return _write_bars(sheet, anchors)
    if mode == "frames":
        return _write_frames(sheet)
    raise ValueError(mode)


def _line(
    lead: str,
    by_staff: dict[int, list[Note]],
    clefs: dict[int, str],
    beam_no,
    starts,
    end_text=None,
    printed_marks: bool = False,
) -> str:
    hands = []
    for staff in (2, 1, 3, 4, 0):  # left hand first, as in the prompt's example; the pentagramas extra after the hands
        if by_staff.get(staff) or clefs.get(staff):
            hands.append(
                f"{HAND[staff]}: "
                + _hand_text(
                    by_staff.get(staff, []), clefs.get(staff), beam_no, starts, end_text, printed_marks
                )
            )
    return f"{lead:<{14 if ' f' in lead else 8}} " + "  ".join(hands)


def _write_bars(sheet: Sheet, anchors: bool = False) -> str:
    notes = sorted(sheet.notes, key=lambda n: (n.time, n.staff))
    beam_no = renumber_beams(
        sorted(sheet.notes, key=lambda n: (n.time, -n.staff, 0 if n.grace else 1, n.gslot, n.midi))
    )
    # a line is one time (and one column when anchored)
    slices = _slices(
        sheet,
        (
            (lambda n: (n.time, n.frame if n.frame is not None else -1))
            if anchors
            else (lambda n: (n.time, None))
        ),
    )
    starts = _tuplet_starts(sheet.notes, anchors)
    clef_at: dict[Fraction, dict[int, str]] = {}
    for t, staff, clef in sheet.clef_changes:
        clef_at.setdefault(t, {})[staff] = clef
    keys = sorted(
        set(slices) | {(t, None) for t in clef_at if not any(k[0] == t for k in slices)},
        key=lambda k: (k[0], -1 if k[1] is None else k[1]),
    )
    clef_line: dict[Fraction, tuple] = {}
    for k in keys:  # a clef change goes on the last line of its time (after the grace notes)
        if k[0] in clef_at:
            clef_line[k[0]] = k
    lines = [
        "F1 bars",
        f"clefs: R={CLEF_NAMES.get(sheet.clefs.get(1), sheet.clefs.get(1))} "
        f"L={CLEF_NAMES.get(sheet.clefs.get(2), sheet.clefs.get(2))}",
    ]
    bars = sheet.bars
    bi = -1
    meter = key = None
    ti = 0
    here: list[Bar] = []

    def end_text(t: Fraction) -> str:
        """The end of a wavy line: its position in the bar of the note, or ``<label>:<position>`` in another bar."""
        b = _bar_at(bars, t)
        return (
            pos_text(t - b.start, b.meter)
            if b is here[0]
            else f"{b.label}:{pos_text(t - b.start, b.meter)}"
        )

    for bi, bar in enumerate(bars):
        here[:] = [bar]
        head = [f"bar {bar.label}"]
        if bar.meter != meter:
            head.append(f"meter={bar.meter}")
            meter = bar.meter
        if bar.key != key:
            head.append(f"key={key_text(bar.key)}")
            key = bar.key
        if bar.dur != meter_quarters(bar.meter):
            head.append(f"len={bar.dur}")
        lines.append(" ".join(head))
        end = bar.start + bar.dur if bi + 1 < len(bars) else None
        while ti < len(keys) and (end is None or keys[ti][0] < end):
            k = keys[ti]
            t = k[0]
            lead = pos_text(t - bar.start, bar.meter)
            if anchors and k[1] is not None and k[1] >= 0:
                lead += f" f{k[1]}"
            clefs = clef_at.get(t, {}) if clef_line.get(t) == k else {}
            lines.append(_line(lead, slices.get(k, {}), clefs, beam_no, starts, end_text))
            ti += 1
    del notes
    return "\n".join(lines) + "\n"


def _bar_at(bars: list[Bar], t: Fraction) -> Bar:
    """The bar that holds time ``t``; a time at or past the end of the last bar is in the last bar."""
    for b in bars:
        if b.start <= t < b.start + b.dur:
            return b
    return bars[-1] if t >= bars[-1].start else bars[0]


def _write_frames(sheet: Sheet) -> str:
    beam_no = renumber_beams(
        sorted(sheet.notes, key=lambda n: (n.frame, -n.staff, 0 if n.grace else 1, n.gslot, n.midi))
    )
    slices = _slices(sheet, lambda n: n.frame)
    starts = _tuplet_starts(sheet.notes)
    clef_at: dict[int, dict[int, str]] = {}
    for f, staff, clef in sheet.clef_changes:
        clef_at.setdefault(f, {})[staff] = clef
    key_at = dict(sheet.key_changes)
    bars_at: dict[int, list[str]] = {}
    for f, kind in sheet.bar_lines:
        bars_at.setdefault(f, []).append(kind)
    frames = sorted(set(slices) | set(clef_at) | set(key_at) | set(bars_at))
    head = "F1 frames frameMs=40"
    if sheet.quarter_ms is not None:
        head += f" quarterMs={round(sheet.quarter_ms, 1):g}"
    if sheet.space_ms is not None:
        head += f" spaceMs={round(sheet.space_ms, 1):g}"
    if sheet.line_space is not None:
        head += f" lineSpace={round(sheet.line_space, 2):g}"
    if sheet.printed:
        head += " printed=1"
    clefs = (
        f"key={key_text(sheet.key or 0)} clefs: R={CLEF_NAMES.get(sheet.clefs.get(1), sheet.clefs.get(1))} "
        f"L={CLEF_NAMES.get(sheet.clefs.get(2), sheet.clefs.get(2))}"
    )
    if 3 in sheet.clefs:  # the pentagrama extra (implementation 08, Phase 2)
        clefs += f" X={CLEF_NAMES.get(sheet.clefs[3], sheet.clefs[3])}"
    if 4 in sheet.clefs:  # the second pentagrama extra (review 3 of implementation 08)
        clefs += f" Y={CLEF_NAMES.get(sheet.clefs[4], sheet.clefs[4])}"
    lines = [head, clefs]
    lines += _extras_lines(sheet)
    prev = -1
    for f in frames:
        if f - prev - 1 > 0:
            lines.append(f"[]x{f - prev - 1}")
        for kind in bars_at.get(f, []):  # a bar line stands before its column
            lines.append(f"f{f} bar" if kind == "normal" else f"f{f} bar={kind}")
        if f in key_at:
            lines.append(f"f{f} key={key_text(key_at[f])}")
        if slices.get(f) or clef_at.get(f):
            lines.append(
                _line(f"f{f}", slices.get(f, {}), clef_at.get(f, {}), beam_no, starts, printed_marks=True)
            )
        prev = f
    return "\n".join(lines) + "\n"


def with_titles(text: str, titles: dict[str, str]) -> str:
    """A frames ``text`` with ``titles`` in place of its own title lines (the rest untouched, byte for byte): the
    title lines follow the key and clefs line (:func:`_extras_lines`). A text without that line comes back as it is."""
    lines = text.split("\n")
    at = next((i for i, ln in enumerate(lines[:3]) if "clefs:" in ln), None)
    if at is None:
        return text
    kept = [ln for ln in lines[at + 1 :] if ln.strip().split(" ", 1)[0] not in TITLE_FIELDS]
    new = [f"{name} {json.dumps(titles[name], ensure_ascii=False)}" for name in TITLE_FIELDS if titles.get(name)]
    return "\n".join(lines[: at + 1] + new + kept)


def _extras_lines(sheet: Sheet) -> list[str]:
    """The title lines and the lyrics pieces of a frames sheet (implementation 03, Phase 8)."""
    out = [
        f"{name} {json.dumps(sheet.titles[name], ensure_ascii=False)}"
        for name in TITLE_FIELDS
        if sheet.titles.get(name)
    ]
    if sheet.extra_staff is not None:  # after the title lines, so that ``with_titles`` keeps the order
        out.append(_extra_text(sheet.extra_staff))
    if sheet.extra_staff2 is not None:
        out.append(_extra_text(sheet.extra_staff2, "Y"))
    for lyric in sorted(sheet.lyrics, key=lambda one: (one.start, one.end)):
        line = f"lyric f{lyric.start} f{lyric.end} {json.dumps(lyric.text, ensure_ascii=False)}"
        if lyric.size is not None:
            line += f" size={round(lyric.size, 2):g}"
        if lyric.lift:
            line += f" lift={round(lyric.lift, 2):g}"
        if lyric.dy is not None:
            line += f" at=f{lyric.at if lyric.at is not None else lyric.start}"
            line += f" dx={round(lyric.dx, 2):g} dy={round(lyric.dy, 2):g}"
        if lyric.width is not None:
            line += f" width={round(lyric.width, 2):g}"
        if lyric.font != "lora":
            line += f" font={lyric.font}"
        if lyric.bold:
            line += " bold=1"
        if not lyric.italic:
            line += " italic=0"
        out.append(line)
    for start, end, staff, clef in sorted(sheet.user_clefs):
        out.append(f"clefset {HAND[staff]} f{start} f{end} {CLEF_NAMES.get(clef, clef)}")
    return out


def _extra_text(extra: ExtraStaff, name: str = "X") -> str:
    """``extra X=above``, ``extra X=below,small,hand=R``: the pentagrama extra (``hand`` only when it is not the
    default of its place); ``extra Y=below,small``: the second one."""
    text = f"extra {name}={extra.place}"
    if extra.small:
        text += ",small"
    if extra.hand != ExtraStaff(place=extra.place).hand:
        text += f",hand={HAND.get(extra.hand, extra.hand)}"
    return text


def _read_extra(line: str) -> tuple[str, ExtraStaff]:
    """An ``extra`` line: the name of the pentagrama (``X``, or ``Y`` the second one) and what it is."""
    words = line.split()
    if len(words) != 2 or words[1][:2] not in ("X=", "Y="):
        raise F1Error("an extra line is: extra X|Y=above|between|below[,small][,hand=R|L]")
    place, *flags = words[1][2:].split(",")
    if place not in EXTRA_PLACES:
        raise F1Error(f"unknown place of the pentagrama extra {place!r}")
    extra = ExtraStaff(place=place)
    for flag in flags:
        if flag == "small":
            extra.small = True
        elif flag in ("hand=R", "hand=L"):
            extra.hand = STAFF[flag[5:]]
        else:
            raise F1Error(f"unknown field of the pentagrama extra {flag!r}")
    return words[1][0], extra


# ------------------------------------------------------------------ reading

_LYRIC = re.compile(r'^lyric f(\d+) f(\d+) ("(?:[^"\\]|\\.)*")((?: [a-z]+=\S+)*)$')

_HAND_SPLIT = re.compile(r"(?:(?<=\s)|^)([LRXY?]):")
_POS = re.compile(r"^\d+(\+\d+/\d+)?$")


class F1Error(ValueError):
    pass


def read(text: str) -> Sheet:
    """Parse F1 text (either variant) into a sheet. Raises ``F1Error`` with the line on bad input."""
    lines = [ln.rstrip() for ln in text.splitlines()]
    lines = [ln for ln in lines if ln.strip() and not ln.lstrip().startswith("#")]
    if not lines or not lines[0].startswith("F1"):
        raise F1Error("the text must start with 'F1 bars' or 'F1 frames'")
    mode = "frames" if "frames" in lines[0] else "bars"
    sheet = Sheet(notes=[])
    for word in lines[0].split()[2:]:
        name, _, value = word.partition("=")
        if name == "quarterMs":
            sheet.quarter_ms = float(value)
        elif name == "spaceMs":
            sheet.space_ms = float(value)
        elif name == "lineSpace":
            sheet.line_space = float(value)
        elif name == "printed":
            sheet.printed = value == "1"
    bar: Bar | None = None
    meter: str | None = None
    key: int | None = None
    grace_slots: dict[tuple, int] = {}
    starts: dict[int, int] = {}  # id(note) -> token number, for the notes of a "(t3" token
    ends: list[tuple[Note, Bar]] = []  # bars view: the notes whose trill end is still text, and their bar
    for no, ln in enumerate(lines[1:], start=2):
        s = ln.strip()
        try:
            if s.startswith("clefs:") or (s.startswith("key=") and "clefs:" in s):
                if s.startswith("key="):
                    sheet.key = parse_key(s.split()[0][4:])
                for part in s.split("clefs:")[1].split():
                    hand, _, name = part.partition("=")
                    sheet.clefs[STAFF[hand]] = CLEF_CODES.get(name, name)
                continue
            if s.startswith("[]x"):
                int(s[3:])
                continue
            word = s.split(" ", 1)[0]
            if word in TITLE_FIELDS:
                sheet.titles[word] = json.loads(s[len(word) :].strip())
                continue
            if word == "lyric":
                sheet.lyrics.append(_read_lyric(s))
                continue
            if word == "clefset":
                sheet.user_clefs.append(_read_clefset(s))
                continue
            if word == "extra":
                name, extra = _read_extra(s)
                if name == "Y":
                    sheet.extra_staff2 = extra
                else:
                    sheet.extra_staff = extra
                continue
            if s.startswith("bar "):
                words = s.split()
                label = words[1]
                length = None
                for w in words[2:]:
                    k, _, v = w.partition("=")
                    if k == "meter":
                        meter = v
                    elif k == "key":
                        key = parse_key(v)
                    elif k == "len":
                        length = Fraction(v)
                    else:
                        raise F1Error(f"unknown bar field {w!r}")
                if meter is None or key is None:
                    raise F1Error("the first bar needs meter= and key=")
                start = bar.start + bar.dur if bar else Fraction(0)
                bar = Bar(
                    label=label,
                    start=start,
                    dur=length if length is not None else meter_quarters(meter),
                    meter=meter,
                    key=key,
                )
                sheet.bars.append(bar)
                continue
            lead, _, rest = s.partition(" ")
            if mode == "frames":
                if not re.fullmatch(r"f\d+", lead):
                    raise F1Error(f"a frames line starts with f<column>, not {lead!r}")
                time, frame = None, int(lead[1:])
                if rest.strip().startswith("key="):
                    sheet.key_changes.append((frame, parse_key(rest.strip()[4:])))
                    continue
                bar_line = re.fullmatch(r"bar(?:=(\S+))?", rest.strip())
                if bar_line:  # a bar line before this column (implementation 08, Phase 2)
                    sheet.bar_lines.append((frame, bar_line[1] or "normal"))
                    continue
            else:
                if bar is None:
                    raise F1Error("a note line before the first bar line")
                if not _POS.match(lead):
                    raise F1Error(f"bad position {lead!r}")
                time, frame = bar.start + parse_pos(lead, bar.meter), None
                anchor, _, after = rest.strip().partition(" ")
                if re.fullmatch(r"f\d+", anchor):  # frame anchor (phase 6)
                    frame, rest = int(anchor[1:]), after
            _read_hands(rest, time, frame, sheet, grace_slots, starts, ends)
        except F1Error as exc:
            raise F1Error(f"line {no}: {exc} :: {ln}") from None
        except (ValueError, KeyError, IndexError) as exc:
            raise F1Error(f"line {no}: {exc} :: {ln}") from None
    _tuplet_groups(sheet.notes, starts)
    for n, end_bar in ends:  # every bar is known now: an end may be in a later bar
        try:
            n.trill_end = _bar_end(n.trill_end, end_bar, sheet.bars)
        except F1Error as exc:
            raise F1Error(f"bar {end_bar.label}: {exc}") from None
    return sheet.sort()


def _frame_end(text: str) -> int | float:
    """``f63`` -> 63, ``f61.53`` -> 61.53: the column where a wavy line ends in the frames view."""
    if not re.fullmatch(r"f\d+(\.\d{1,2})?", text):
        raise F1Error(f"a frames trill end is ~>f<column> (at most two decimals), not {text!r}")
    return float(text[1:]) if "." in text else int(text[1:])


def _bar_end(text: str, bar: Bar, bars: list[Bar]) -> Fraction:
    """``2+1/2`` (in the note's bar) or ``<label>:2+1/2`` (in bar ``label``) -> quarters from the start."""
    label, _, pos = text.rpartition(":")
    if label:
        found = [b for b in bars if b.label == label]
        if not found:
            raise F1Error(f"trill end in an unknown bar {label!r}")
        bar = found[0]
    if not _POS.match(pos):
        raise F1Error(f"bad trill end {text!r}")
    return bar.start + parse_pos(pos, bar.meter)


_CLEFSET = re.compile(r"^clefset ([LR]) f(\d+) f(\d+) (\w+)$")


def _read_clefset(line: str) -> tuple[int, int, int, str]:
    match = _CLEFSET.match(line)
    if match is None or int(match[3]) <= int(match[2]):
        raise F1Error("a clefset line is: clefset L|R f<start> f<end> treble|bass, the end after the start")
    return int(match[2]), int(match[3]), STAFF[match[1]], CLEF_CODES.get(match[4], match[4])


def _read_lyric(line: str) -> Lyric:
    match = _LYRIC.match(line)
    if match is None:
        raise F1Error('a lyric line is: lyric f<start> f<end> "words" [size=..] [lift=..]')
    lyric = Lyric(start=int(match[1]), end=int(match[2]), text=json.loads(match[3]))
    for field in match[4].split():
        name, _, value = field.partition("=")
        if name == "size":
            lyric.size = float(value)
        elif name == "lift":
            lyric.lift = float(value)
        elif name == "at" and value.startswith("f"):
            lyric.at = int(value[1:])
        elif name == "dx":
            lyric.dx = float(value)
        elif name == "dy":
            lyric.dy = float(value)
        elif name == "width":
            lyric.width = float(value)
        elif name == "font" and value in LYRIC_FONTS:
            lyric.font = value
        elif name == "bold":
            lyric.bold = value == "1"
        elif name == "italic":
            lyric.italic = value != "0"
        else:
            raise F1Error(f"unknown lyric field {field!r}")
    if lyric.end <= lyric.start:
        raise F1Error("a lyric ends after it starts")
    return lyric


def _read_hands(
    rest: str, time, frame, sheet: Sheet, grace_slots: dict, starts: dict, ends: list
) -> None:
    parts = _HAND_SPLIT.split(rest.strip())
    if parts[0].strip():
        raise F1Error(f"text before the first hand: {parts[0].strip()!r}")
    for hand, body in zip(parts[1::2], parts[2::2]):
        staff = STAFF[hand]
        current: list[Note] = []
        for tok in body.split():
            if tok.startswith("clef="):
                name = tok[5:]
                sheet.clef_changes.append(
                    (time if time is not None else frame, staff, CLEF_CODES.get(name, name))
                )
                continue
            if tok[0] in "ABCDEFG":
                head, _, fig = tok.partition(":")
                figure, dots = None, 0
                if fig:
                    dots = len(fig) - len(fig.rstrip("."))
                    fig = fig.rstrip(".")
                    figure = _FIG_CODES[fig] if fig in _FIG_CODES else int(fig)
                current = []
                for p in head.split(","):
                    step, alter, octave = parse_spn(p)
                    n = Note(
                        sign_printed=p.endswith("!"),
                        time=time,
                        staff=staff,
                        step=step,
                        alter=alter,
                        octave=octave,
                        figure=figure,
                        dots=dots,
                        frame=frame,
                        hand_known=staff != 0,
                    )
                    current.append(n)
                    sheet.notes.append(n)
                continue
            if not current:
                raise F1Error(f"tag {tok!r} before any note")
            if tok.startswith("(t"):
                tok = tok[1:]
                number = len(set(starts.values()))
                for n in current:
                    starts[id(n)] = number
            if tok.startswith("~>"):  # the end of a trill's wavy line: resolved when every bar is known
                if not tok[2:]:
                    raise F1Error("'~>' needs the end of the line")
                for n in current:
                    n.trill_end = tok[2:] if time is not None else _frame_end(tok[2:])
                    if time is not None:
                        ends.append((n, sheet.bars[-1]))
                continue
            for n in current:
                _apply_tag(n, tok)
            if tok in ("grace", "grace/"):
                k = (time, staff) if time is not None else (frame, staff)
                slot = grace_slots.get(k, -1) + 1
                grace_slots[k] = slot
                for n in current:
                    n.gslot = slot


def _tuplet_groups(notes: list[Note], starts: dict[int, int]) -> None:
    """Tuplet groups from the ``(t3`` marks, in text order: a mark opens a group (one per token); a
    later tuplet note joins the open group of its beam (or of its hand and ratio when unbeamed)."""
    open_: dict[tuple, int] = {}
    token_group: dict[int, int] = {}
    counter = 0
    for n in notes:  # text order
        if not n.tuplet or n.grace:
            continue
        hand_key = ("hand", n.staff, n.tuplet)
        keys = [("beam", n.beam), hand_key] if n.beam is not None else [hand_key]
        if id(n) in starts:
            tok = starts[id(n)]
            if tok not in token_group:
                counter += 1
                token_group[tok] = counter
            n.tgroup = token_group[tok]
        else:
            found = next((open_[k] for k in keys if k in open_), None)
            if found is None:  # a tuplet note without an opening mark: a group of its own
                counter += 1
                found = counter
            n.tgroup = found
        for k in keys:
            open_[k] = n.tgroup


def _apply_tag(n: Note, tok: str) -> None:
    if re.fullmatch(r"b\d+", tok):
        n.beam = int(tok[1:])
    elif _BEAM_COUNTS.fullmatch(tok):  # b3=2/1: the group and the beam lines on the left and the right of the stem
        m = _BEAM_COUNTS.fullmatch(tok)
        n.beam, n.beam_counts = int(m[1]), (int(m[2]), int(m[3]))
    elif tok in _STEM_CODES:
        n.stem = _STEM_CODES[tok]
    elif tok == "stem2":
        n.stem2 = True
    elif tok == "after":
        n.grace_after = True
    elif tok == "t3":
        n.tuplet = "3/2"
    elif re.fullmatch(r"t\d+:\d+", tok):
        n.tuplet = tok[1:].replace(":", "/")
    elif tok in ("grace", "grace/"):
        n.grace = "acc" if tok == "grace/" else "unacc"
    elif tok in ORN_CODES:
        n.ornaments = tuple(sorted(n.ornaments + (ORN_CODES[tok],)))
    elif _TRILL_TAG.fullmatch(tok):  # tr# trb trn trs# ...: the sign and the accidental printed above it
        m = _TRILL_TAG.fullmatch(tok)
        n.ornaments = tuple(sorted(n.ornaments + (ORN_CODES[m.group(1)],)))
        n.trill_acc = _TRILL_ACC_CODES[m.group(2)]
    elif tok in _OTTAVA_CODES:
        n.ottava = _OTTAVA_CODES[tok]
    elif tok == "orn":
        n.covered = True
    elif tok == "small":
        n.print_small = True
    elif re.fullmatch(r"fg[1-5]", tok):
        n.finger = int(tok[2:])
    elif tok == "fix":
        n.fixed = True
    elif tok in ("asgrace", "nograce"):
        n.grace_rule = "on" if tok == "asgrace" else "off"
    elif tok == "sp":
        n.spelled = True
    else:
        raise F1Error(f"unknown tag {tok!r}")
