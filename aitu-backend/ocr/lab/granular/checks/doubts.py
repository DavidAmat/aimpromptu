"""The doubts of an annotation (Phase 3B.3.3, README section 4): where the music does not add up.

``doubts(ann_text) -> list[dict]``: an annotation of a crop (or of a whole linea) in, a list of doubts out, each
``{"column", "pentagrama", "compas", "kind", "why", "fix", "sure"}`` (README sections 1, 2 and 4). Code only: no image, no model.
The time comes from ``lab.ocrs.layer1_check.analyse`` (the second pass of ``aitu_ocr``); the rest reads the annotation.

    PYTHONPATH=ocr:src python -m lab.granular.checks.doubts --split train

prints, per kind, on how many compases of the truths of the split it fires (every doubt on a truth is a false alarm).
Thresholds are the module constants below (tuned on granular train truths only: see the notes of 3B.3.3).
"""

from __future__ import annotations

import argparse
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Any

from aitu_ocr.annotation import Annotation, Column, parse_all, resolve, validate
from aitu_ocr.annotation.write import unit_text
from aitu_ocr.second_pass.walk import tuplet_ratio

ZERO = Fraction(0)

KINDS = (
    "annotation",
    "annotation-warning",
    "overlap",
    "overlap-any",
    "empty-staff",
    "hands-differ",
    "hands-over",
    "hands-one-change",
    "compas-length",
    "compas-odd",
    "compas-fix",
    "grupo-odd-one",
    "puntillo-odd-one",
    "bar-in-grupo",
    "grupo-grid",
    "grupo-beat",
    "number",
    "number-few",
    "number-missing",
    "same-head",
    "far-note",
    "clef-jump",
    "clef-order",
    "clef-range",
    "ledger-far",
    "chord-span",
    "hand-span",
    "chord-heads",
    "bar-last",
    "bar-empty",
    "sign-key",
    "sign-repeat",
    "natural-useless",
    "sign-key-few",
    "natural-useless-few",
    "octave-sign",
    "octave-place",
)
#: the kinds that fire on at most 2 % of the compases of the granular train truths (``measure.py`` of 2026-12-12, round 2)
KINDS_SURE: set[str] = {
    "annotation", "annotation-warning", "bar-empty", "bar-in-grupo", "bar-last", "chord-heads", "chord-span", "clef-order",
    "clef-range", "compas-length", "empty-staff", "far-note", "grupo-odd-one", "hand-span", "hands-over", "natural-useless-few",
    "number", "number-few", "octave-sign", "overlap", "puntillo-odd-one", "same-head", "sign-key-few",
}  # fmt: skip
#: the kinds whose fix is right 99 times in 100 or more on the planted train set (and at least 30 times): applied with no LLM
FIX_AUTO: set[str] = {"same-head"}

# ---- thresholds (tuned on the granular train truths; see the table in the notes of 3B.3.3)
FAR_STEPS = 11  # far-note: a head farther than this (diatonic steps) from the heads of both neighbour columns
JUMP_STEPS = 11  # clef-jump: the median pitch of a pentagrama moves by at least this much at one column and stays
JUMP_WINDOW = 3  # ... compared over this many columns before and after
CLEF_ORDER_MIN = 3  # clef-order: at least this many columns where both hands are, with U below L in more than half
CHORD_SPAN = 9  # chord-span: one unit whose heads span more than a tenth (9 steps from lowest to highest head)
HAND_SPAN = 13  # hand-span: the heads of one hand in one column (all its units) span more than this many steps
RANGE_U = 20  # clef-range: the median step of U read with a treble clef is below this (G2 is 18, C4 is 28)
RANGE_L = 38  # ... or of L read with a bass clef is above this (C6 is 42)
LEDGER_FAR = 3  # ledger-far: heads that need at least this many ledger lines ...
LEDGER_MIN = 2  # ... at least this many of them, and more than half of the heads of that pentagrama in the compas
CHORD_HEADS = 5  # chord-heads: more than this many heads in one hand of one column
LENGTH_MIN_COMPASES = 3  # compas-length: at least this many compases in the annotation
SIGN_KEY_FEW = 2  # sign-key-few: sign-key in a compas with at most this many printed signs in all
NATURAL_FEW = 1  # natural-useless-few: likewise
OCTAVE_NEIGHBOURS = 0  # octave-sign: how many of the two neighbour columns (before, after) must hold an octave pair
OCTAVE_PLACE_FAR = True  # octave-place: the run is at least 4 columns (an octave pair also 2 columns before or after)
OCTAVE_PLACE_DIFFS = (6, 8)  # octave-place: two heads this many steps apart in a run of octaves (an octave is 7)
ODD_MIN_STEMS = 3  # grupo-odd-one, puntillo-odd-one: a grupo of at least this many stems


def q(x: Fraction) -> str:
    """Negras: ``3``, ``3/2``."""
    return str(x) if x.denominator != 1 else str(x.numerator)


# ------------------------------------------------------------------ the context of an annotation


@dataclass
class Ctx:
    ann: Annotation
    col_compas: list[int]  # compas (number of bars before) of every column line
    col_line: list[int]  # source line of every column line
    line_col: dict[int, int]  # source line -> column index
    line_compas: dict[int, int]  # source line (columns and marks) -> compas
    col_key: list[int]  # the armadura in force at every column (+ sharps, - flats)
    col_clef: list[dict[str, str]]  # the clef of every pentagrama at every column
    n_bars: int
    first_of_line: bool  # clef or key marks before the first column: the first compas of a linea
    infos: list[dict] = field(default_factory=list)  # compases()
    text: str = ""
    walk: Any = None
    timeline: Any = None  # the Compas of layer1_check.analyse, or None when the second pass fails


def _key_value(text: str) -> int:
    if text in ("0", ""):
        return 0
    n = int(text[:-1])
    return n if text[-1] == "#" else -n


SHARPS = "FCGDAEB"
FLATS = "BEADGCF"
SIGN_ALTER = {"bb": -2, "b": -1, "n": 0, "#": 1, "x": 2}


def key_alter(key: int, letter: str) -> int:
    if key > 0:
        return 1 if letter in SHARPS[:key] else 0
    if key < 0:
        return -1 if letter in FLATS[: -key] else 0
    return 0


def _context(ann: Annotation) -> Ctx:
    key = _key_value(ann.key)
    clefs = {s.name: s.clef for s in ann.staves}
    compas = 0
    col_compas, col_line, col_key, col_clef = [], [], [], []
    line_compas: dict[int, int] = {}
    line_col: dict[int, int] = {}
    first_of_line = False
    for line in ann.lines:
        if isinstance(line, Column):
            line_col[line.line or 0] = len(col_compas)
            line_compas[line.line or 0] = compas
            col_compas.append(compas)
            col_line.append(line.line or 0)
            col_key.append(key)
            col_clef.append(dict(clefs))
            continue
        line_compas[line.line or 0] = compas
        if line.kind == "bar":
            compas += 1
        elif line.kind == "clef" and line.staff is not None and line.value:
            clefs[line.staff] = line.value
            if not col_compas:
                first_of_line = True
        elif line.kind == "key" and line.value is not None:
            key = _key_value(line.value)
            if not col_compas:
                first_of_line = True
    return Ctx(ann, col_compas, col_line, line_col, line_compas, col_key, col_clef, compas, first_of_line)


def _timeline(ctx: Ctx) -> None:
    """Fill ``ctx.timeline`` (layer1_check.analyse), ``ctx.walk`` and ``ctx.infos``."""
    from lab.ocrs.layer1_check import analyse

    try:
        timeline, walk, _ = analyse(ctx.ann)
    except Exception:  # an odd annotation that the second pass cannot walk
        return
    ctx.timeline, ctx.walk = timeline, walk
    small = {s.name for s in ctx.ann.staves if s.small}
    for c in timeline:
        k = c.cols[0].compas
        notes: set[str] = set()
        for col in c.cols:
            for u in col.units:
                if not u.grace and u.staff not in small:
                    notes.add(u.staff)
        cis = [col.ci for col in c.cols if col.ci >= 0]
        ctx.infos.append(
            {
                "compas": k,
                "columns": (min(cis), max(cis)) if cis else None,
                "lines": c.lines,
                "closed": k < ctx.n_bars,
                "first": k == 0,
                "first_of_line": k == 0 and ctx.first_of_line,
                "start": c.start,
                "end": c.end,
                "length": c.length,
                "fill": {s: v for s, v in c.fill.items()},
                "notes": sorted(notes),
                "_c": c,
            }
        )


def compases(ann_text: str) -> list[dict]:
    """Per compas that has columns: ``compas`` (0-based), ``columns`` (first and last column index among the column lines,
    or None when only columns of silencios), ``lines`` (source lines), ``closed`` (a bar line ends it), ``first_of_line`` (clefs
    or armadura before its first column), ``start`` / ``end`` / ``length`` (negras), ``fill`` (pentagrama -> where its last note
    ends, from the start of the compas, negras) and ``notes`` (the pentagramas, not small, with a note in it)."""
    ctx = _parse(ann_text)
    if isinstance(ctx, list) or ctx is None:
        return []
    return [{k: v for k, v in i.items() if not k.startswith("_")} for i in ctx.infos]


def _parse(ann_text: str):
    ann, errors = parse_all(ann_text)
    if ann is None or errors:
        return [_doubt(None, None, None, "annotation", "the annotation does not parse: " + str(errors[0] if errors else "no context"))]
    ann = resolve(ann)
    ctx = _context(ann)
    ctx.text = ann_text
    _timeline(ctx)
    return ctx


def _doubt(column, pentagrama, compas, kind, why, fix=None) -> dict:
    return {"column": column, "pentagrama": pentagrama, "compas": compas, "kind": kind, "why": why, "fix": fix, "sure": False}


def _units(ctx: Ctx):
    """(ci, compas, staff, ui, unit) of every unit, in the written order."""
    for ci, col in enumerate(ctx.ann.columns):
        for staff, units in col.parts.items():
            for ui, unit in enumerate(units):
                yield ci, ctx.col_compas[ci], staff, ui, unit


def _hands(ctx: Ctx) -> list[str]:
    return [s.name for s in ctx.ann.staves if not s.small]


# ------------------------------------------------------------------ the checks of the validator and of layer1_check


def check_annotation(ctx: Ctx) -> list[dict]:
    out = []
    for p in validate(ctx.ann):
        ci = ctx.line_col.get(p.line or 0)
        k = ctx.line_compas.get(p.line or 0)
        if p.level == "error":
            out.append(_doubt(ci, None, k, "annotation", f"line {p.line}: {p.code}: {p.message}"))
        else:
            out.append(_doubt(ci, None, k, "annotation-warning", f"line {p.line}: {p.code}: {p.message}"))
    return out


def check_layer1(ctx: Ctx) -> list[dict]:
    """``overlap`` and ``empty-staff`` of layer1_check, mapped to the addresses of this module."""
    from lab.ocrs.layer1_check import rule_empty_staff, rule_overlap

    out = []
    if ctx.timeline is None:
        return out
    for s in rule_empty_staff(ctx.ann, ctx.timeline, ctx.walk, None):
        out.append(_doubt(None, None, None, "empty-staff", s.text))
    msg = lambda s, line: f"column {ctx.line_col.get(line)}: " + s.text.split("): ", 1)[1]  # noqa: E731
    odd: dict[int, bool] = {}
    for s in rule_overlap(ctx.ann, ctx.timeline, ctx.walk, None):
        line = s.lines[0]
        k = ctx.line_compas.get(line)
        m = re.search(r"\): (\w+) starts at", s.text)
        d = _doubt(ctx.line_col.get(line), m.group(1) if m else None, k, "overlap-any", msg(s, line))
        out.append(d)
        if k not in odd:  # a compas where the second pass only guesses the columns: a printed number (a tuplet against a plain
            # grupo of the other hand), a trino or small notes (notas de adorno, played in time)
            odd[k] = any(u.number is not None or u.trill is not None or u.size is not None for _, kk, _, _, u in _units(ctx) if kk == k)
        if not odd[k]:
            out.append(_doubt(d["column"], d["pentagrama"], k, "overlap", d["why"]))
    return out


# ------------------------------------------------------------------ the length of the compases


def _closed(ctx: Ctx) -> list[dict]:
    return [i for i in ctx.infos if i["closed"] and i["length"] > 0]


def _mode(values: list[Fraction]) -> Fraction | None:
    """The value that more than half of ``values`` share (at least 2 of them), else None."""
    if len(values) < 2:
        return None
    v, n = Counter(values).most_common(1)[0]
    return v if n >= 2 and n * 2 > len(values) else None


def check_compas_length(ctx: Ctx) -> list[dict]:
    """A closed compas twice as long as the mode of the others (a bar line lost) or half of it (one added)."""
    out = []
    if len(ctx.infos) < LENGTH_MIN_COMPASES:
        return out
    closed = _closed(ctx)
    for i in closed:
        others = [o["length"] for o in closed if o is not i]
        m = _mode(others)
        if m is None:
            continue
        ln = i["length"]
        if ln == 2 * m:
            out.append(
                _doubt(None, None, i["compas"], "compas-length", f"compas {i['compas']} lasts {q(ln)} negras, twice the {q(m)} of the other "
                       "compases: a bar line may be missing in it, or a figure is too long")
            )
        elif ln * 2 == m and not i["first_of_line"]:
            out.append(
                _doubt(None, None, i["compas"], "compas-length", f"compas {i['compas']} lasts {q(ln)} negras, half the {q(m)} of the other "
                       "compases: a bar line may be extra, or a note is missing or too short")
            )
    return out


def _unit_changes(unit) -> list[Fraction]:
    """The new lengths (negras) of a unit when its figure is doubled or halved or one puntillo is added or removed."""
    from aitu_ocr.second_pass.walk import duration

    d = duration(unit)
    base = Fraction(4, unit.figure) * (2 - Fraction(1, 2**unit.dots))
    scale = d / base
    out = []
    for fig in (unit.figure * 2, unit.figure // 2):
        if 1 <= fig <= 64 and fig * unit.figure != 0:
            out.append(Fraction(4, fig) * (2 - Fraction(1, 2**unit.dots)) * scale)
    for dots in (unit.dots + 1, unit.dots - 1):
        if 0 <= dots <= 2:
            out.append(Fraction(4, unit.figure) * (2 - Fraction(1, 2**dots)) * scale)
    return out


def hands_features(ctx: Ctx, i: dict) -> dict | None:
    """For a compas closed on its right with two or more hands that have notes: the hands, their fills and whether one change
    of one unit (a figure x2 or /2, one puntillo more or less) of one hand would make them end together."""
    hands = [s for s in i["notes"] if s in i["fill"]]
    if len(hands) < 2:
        return None
    fills = {s: i["fill"][s] for s in hands}
    hi, lo = max(fills.values()), min(fills.values())
    short = [s for s in hands if fills[s] == lo][0]
    long_ = [s for s in hands if fills[s] == hi][0]
    one = None
    if hi != lo:
        for col in i["_c"].cols:
            for u in col.units:
                if u.grace or u.staff not in (short, long_) or u.dur == 0:
                    continue
                if u.end - i["start"] != i["fill"][u.staff]:  # only the unit that ends its hand sets where the hand ends
                    continue
                for new in _unit_changes(u.unit):
                    delta = new - u.dur
                    if u.staff == short and lo + delta == hi or u.staff == long_ and hi + delta == lo:
                        one = (u.staff, col.ci, unit_text(u.unit), new)
                        break
                if one:
                    break
            if one:
                break
    return {"hands": hands, "fills": fills, "hi": hi, "lo": lo, "short": short, "long": long_, "one": one}


def check_hands(ctx: Ctx) -> list[dict]:
    out = []
    closed = _closed(ctx)
    typical = _mode([o["length"] for o in closed]) if len(closed) >= LENGTH_MIN_COMPASES else None
    for i in ctx.infos:
        if not i["closed"]:
            continue
        f = hands_features(ctx, i)
        if f is None or f["hi"] == f["lo"]:
            continue
        k = i["compas"]
        txt = ", ".join(f"{s} {q(v)}" for s, v in f["fills"].items())
        out.append(
            _doubt(None, None, k, "hands-differ", f"compas {k}: the hands end at different times ({txt} negras); a hand may rest, or "
                   f"a figure, a puntillo or a column is wrong")
        )
        if typical is not None and f["hi"] > typical:
            out.append(
                _doubt(None, f["long"], k, "hands-over", f"compas {k}: {f['long']} adds up to {q(f['hi'])} negras, more than the usual "
                       f"{q(typical)} of the compases, and {f['short']} to {q(f['lo'])}")
            )
        if f["one"] is not None:
            st, ci, ut, new = f["one"]
            out.append(
                _doubt(ci, st, k, "hands-one-change", f"compas {k}: the hands end at {q(f['lo'])} ({f['short']}) and {q(f['hi'])} "
                       f"({f['long']}) negras; `{ut}` of {st} lasting {q(new)} instead would make them equal")
            )
    return out


# ------------------------------------------------------------------ an odd compas and the one edit that repairs it

#: the lengths (negras) of a compas that a metre gives: 3/8, 2/4, 5/8, 3/4, 4/4, 9/8, 5/4, 6/4 and 12/8 (and the double ones)
PLAUSIBLE = frozenset(Fraction(x) for x in ("3/2", "2", "5/2", "3", "4", "9/2", "5", "6"))
FIX_MAX_UNITS = 40  # the search tries at most this many units of a compas


def _unit_edits(ci: int, staff: str, ui: int, unit) -> list[dict]:
    a = {"column": ci, "pentagrama": staff, "unit": ui}
    out = []
    for fig in (unit.figure * 2, unit.figure // 2):
        if 1 <= fig <= 64 and fig != unit.figure:
            out.append({"op": "figure", **a, "to": fig})
    for dots in (unit.dots + 1, unit.dots - 1):
        if 0 <= dots <= 2:
            out.append({"op": "dots", **a, "to": dots})
    return out


def _repairs(ctx: Ctx, info: dict) -> list[tuple[dict, str]]:
    """The single edits (figure x2 or /2, one puntillo more or less) of one unit (not a nota de adorno or small) of the compas
    after which the compas lasts a plausible length and every pentagrama with notes ends where the others do. (edit, pentagrama)."""
    from lab.granular.checks.edits import EditError, apply

    k = info["compas"]
    works = []
    n = 0
    for col in info["_c"].cols:
        if col.ci < 0:
            continue
        for u in col.units:
            if u.grace or u.unit.size is not None or u.dur == 0:
                continue
            n += 1
            if n > FIX_MAX_UNITS:
                return works
            for e in _unit_edits(col.ci, u.staff, u.ui, u.unit):
                try:
                    new = apply(ctx.text, [e])
                except EditError:
                    continue
                nctx = _parse(new)
                if isinstance(nctx, list):
                    continue
                after = [x for x in nctx.infos if x["compas"] == k]
                if len(after) != 1:
                    continue
                a = after[0]
                hands = [h for h in a["notes"] if h in a["fill"]]
                if a["length"] in PLAUSIBLE and len({a["fill"][h] for h in hands}) == 1:
                    works.append((e, u.staff))
    return works


def check_compas_odd(ctx: Ctx) -> list[dict]:
    """``compas-odd``: a closed compas (not the first of a linea) whose longest hand lasts a length that no metre gives
    (``PLAUSIBLE``). ``compas-fix``: the hands end at different times and exactly one single edit of one unit makes the compas
    plausible with the hands together (its `why` says which; no fix: right 15 times in 100 on the planted set). ``compas-odd`` carries
    the edit as its fix when it is the only one among the units of the longest hand and it is a puntillo."""
    out = []
    for i in ctx.infos:
        if not i["closed"] or i["first_of_line"] or i["length"] <= 0:
            continue
        k = i["compas"]
        odd = i["length"] not in PLAUSIBLE
        f = hands_features(ctx, i)
        differ = f is not None and f["hi"] != f["lo"]
        if not odd and not differ:
            continue
        works = _repairs(ctx, i)
        if odd:
            longest = [h for h, v in i["fill"].items() if v == max(i["fill"].values())]
            mine = [e for e, st in works if st in longest]
            # a fix only for a puntillo: figure edits of the same kind are right 1 time in 2 on the planted set (a bar line added
            # also makes two odd halves that one edit "repairs"), puntillos 3 in 4
            fix = [mine[0]] if len(mine) == 1 and mine[0]["op"] == "dots" else None
            out.append(
                _doubt(None, None, k, "compas-odd", f"compas {k} lasts {q(i['length'])} negras, a length that no metre gives"
                       + (f" ({', '.join(f'{s} {q(v)}' for s, v in i['fill'].items())})" if len(i["fill"]) > 1 else "")
                       + "; a figure or puntillo is wrong, a column is missing or extra, or a bar line is wrong", fix)
            )
        if differ and len(works) == 1:
            e = works[0][0]
            out.append(
                _doubt(e["column"], works[0][1], k, "compas-fix", f"compas {k}: the hands end at {q(f['lo'])} ({f['short']}) and "
                       f"{q(f['hi'])} ({f['long']}) negras; one change of one figure or puntillo (column {e['column']}, {works[0][1]}) "
                       "makes the compas plausible with the hands together", None)
            )
    return out


def check_grupo_odd_one(ctx: Ctx) -> list[dict]:
    """``grupo-odd-one``: a grupo of 3 stems or more with no printed number and no puntillo whose stems all have one figure but
    one, which stands in the middle (not the first or last): its figure is probably wrong (a gancho or a linea gruesa missed or added).
    The fix sets its figure (on every unit of that stem) to the figure of the others."""
    out = []
    if ctx.walk is None:
        return out
    for gid, stems in _stems(ctx):
        if len(stems) < ODD_MIN_STEMS:
            continue
        units = [u for st in stems for u in st]
        if any(u.unit.dots for u in units):
            continue
        figs = [st[0].unit.figure for st in stems]
        common, n = Counter(figs).most_common(1)[0]
        if n != len(figs) - 1:
            continue
        j = next(i for i, f in enumerate(figs) if f != common)
        if j in (0, len(figs) - 1):
            continue
        stem = stems[j]
        col = stem[0].col
        fix = [{"op": "figure", "column": u.col.ci, "pentagrama": u.staff, "unit": u.ui, "to": common} for u in stem]
        if not _fix_applies(ctx, fix):
            fix = None
        out.append(
            _doubt(col.ci, stem[0].staff, col.compas, "grupo-odd-one", f"in the grupo of {len(stems)} units from column "
                   f"{stems[0][0].col.ci} the unit at column {col.ci} is a {figs[j]} and all the others a {common}; its figure may be wrong", fix)
        )
    return out


def check_puntillo_odd_one(ctx: Ctx) -> list[dict]:
    """``puntillo-odd-one``: a grupo of 3 stems or more with no printed number, all of one figure, where the puntillos of all
    stems but one agree (all with the same number of puntillos) and one stem differs: a puntillo added or missed. The fix sets its
    puntillos (on every unit of that stem) to the others'."""
    out = []
    if ctx.walk is None:
        return out
    for gid, stems in _stems(ctx):
        if len(stems) < ODD_MIN_STEMS or len({st[0].unit.figure for st in stems}) != 1:
            continue
        dots = [st[0].unit.dots for st in stems]
        common, n = Counter(dots).most_common(1)[0]
        if n != len(dots) - 1:
            continue
        j = next(i for i, d in enumerate(dots) if d != common)
        stem = stems[j]
        col = stem[0].col
        fix = [{"op": "dots", "column": u.col.ci, "pentagrama": u.staff, "unit": u.ui, "to": common} for u in stem]
        if not _fix_applies(ctx, fix):
            fix = None
        out.append(
            _doubt(col.ci, stem[0].staff, col.compas, "puntillo-odd-one", f"in the grupo of {len(stems)} units from column "
                   f"{stems[0][0].col.ci} the unit at column {col.ci} has {dots[j]} puntillos and all the others {common}; a puntillo "
                   "may be added or missed", fix)
        )
    return out


def check_bar_in_grupo(ctx: Ctx) -> list[dict]:
    """``bar-in-grupo``: a bar line between two units of one grupo (the grupo keeps its id across it). It happens in print (a beam
    across the bar line) but rarely; a bar line added in the middle of a compas does it. The fix removes that bar line."""
    out = []
    ci = -1
    last: set[int] = set()
    pending: tuple[set[int], int, int] | None = None  # (grupos before the bar, compas it closes, index of the bar in ann.lines)
    k = 0
    for li, line in enumerate(ctx.ann.lines):
        if isinstance(line, Column):
            ci += 1
            ids = {u.grupo for us in line.parts.values() for u in us if u.grupo is not None}
            if pending is not None and ids & pending[0]:
                out.append(
                    _doubt(None, None, pending[1], "bar-in-grupo", f"the bar line that closes compas {pending[1]} stands between two units of "
                           f"one grupo (before column {ci}); a bar line may be extra, or the grupo is wrong",
                           [{"op": "remove-mark", "line": pending[2]}])
                )
            pending = None
            last = ids
        elif line.kind == "bar":
            if last:
                pending = (last, k, li)
            k += 1
    for d in out:
        if d["fix"] is not None and not _fix_applies(ctx, d["fix"]):
            d["fix"] = None
    return out


# ------------------------------------------------------------------ grupos and printed numbers


def _stems(ctx: Ctx):
    """(beam id, stems) of the grupos of the second pass that lie wholly inside the annotation, with no printed number."""
    if ctx.walk is None:
        return
    for gid, stems in ctx.walk.grupo_positions.items():
        units = [u for s in stems for u in s]
        if any(u.tuplet for u in units) or any(u.unit.number is not None for u in units):
            continue
        if any(u.grace for u in units) or any(u.col.t is None for s in stems for u in s):
            continue
        first, last = stems[0][0], stems[-1][0]
        if (first.unit.counts or (0, 0))[0] > 0 or (last.unit.counts or (0, 0))[1] > 0:
            continue  # the grupo goes on outside the annotation
        yield gid, stems


def check_grupos(ctx: Ctx) -> list[dict]:
    out = []
    for gid, stems in _stems(ctx):
        total = sum((s[0].dur for s in stems), ZERO)
        col = stems[0][0].col
        ci, k = (col.ci if col.ci >= 0 else None), col.compas
        staff = stems[0][0].staff
        if (total * 2).denominator != 1:
            out.append(
                _doubt(ci, staff, k, "grupo-grid", f"the grupo from column {ci} adds up to {q(total)} negras, not a whole number of corcheas; "
                       "check its figures and puntillos")
            )
        if total.denominator != 1:
            out.append(
                _doubt(ci, staff, k, "grupo-beat", f"the grupo from column {ci} adds up to {q(total)} negras, not a whole beat; "
                       "check its figures and puntillos")
            )
    return out


def _tag_groups(ctx: Ctx) -> dict[int, list[tuple[int, int, str, Any]]]:
    g: dict[int, list] = defaultdict(list)
    for ci, k, staff, ui, unit in _units(ctx):
        if unit.number is not None:
            g[unit.number[0]].append((ci, k, staff, unit))
    return g


def check_numbers(ctx: Ctx) -> list[dict]:
    """``number``: more units under a printed n than n; ``number-few``: fewer, with no puntillo to explain it (a silencio
    that is not written may); ``number-missing``: a grupo with no number whose hand ends at the time of the other only if
    it carried one."""
    out = []
    for nid, items in _tag_groups(ctx).items():
        n = items[0][3].number[1]
        cols = sorted({ci for ci, *_ in items})
        cnt = len(cols)
        ci0, k0, staff0 = items[0][0], items[0][1], items[0][2]
        dotted = any(u.dots for *_, u in items)
        if cnt > n:
            out.append(
                _doubt(cols[0], staff0, k0, "number", f"the number {n} (t{nid}) is printed over {cnt} columns of units, more than {n}; "
                       "check the number or the figures (fingering digits are not numbers)")
            )
        elif cnt < n and not dotted:
            out.append(
                _doubt(cols[0], staff0, k0, "number-few", f"the number {n} (t{nid}) is printed over {cnt} columns of units, fewer than "
                       f"{n}; a silencio or a missing note may explain it, or it is fingering")
            )
    # a grupo with no number that fills the time of the other hand only as a tuplet
    for i in ctx.infos:
        if not i["closed"]:
            continue
        f = hands_features(ctx, i)
        if f is None or f["hi"] == f["lo"]:
            continue
        for gid, stems in _stems(ctx):
            first = stems[0][0]
            if first.col.compas != i["compas"] or len(stems) < 3 or len({s[0].unit.figure for s in stems}) != 1:
                continue
            c = len(stems)
            n, m = tuplet_ratio(c)
            delta = (Fraction(m, n) - 1) * sum((s[0].dur for s in stems), ZERO)
            st = first.staff
            if st in f["fills"] and f["fills"][st] + delta == max(f["fills"][s] for s in f["fills"] if s != st):
                out.append(
                    _doubt(first.col.ci, st, i["compas"], "number-missing", f"the grupo of {c} units from column {first.col.ci} has no printed "
                           f"number; with a {c} the hands of compas {i['compas']} would end together")
                )
    return out


# ------------------------------------------------------------------ heads: same head twice, chords, far notes, clefs


def _key_of(h) -> tuple[str, int]:
    return (h.letter, h.octave)


def check_same_head(ctx: Ctx) -> list[dict]:
    out = []
    for ci, col in enumerate(ctx.ann.columns):
        for staff, units in col.parts.items():
            occ: dict[tuple[str, int], list[tuple[int, int, Any]]] = defaultdict(list)
            again = {_key_of(h) for u in units for h in u.heads if h.again}
            for ui, u in enumerate(units):
                for hi, h in enumerate(u.heads):
                    if not h.again:
                        occ[_key_of(h)].append((ui, hi, h))
            for key, found in occ.items():
                if len(found) < 2:
                    continue
                name = f"{key[0]}{key[1]}"
                in_unit = len({ui for ui, _, _ in found}) < len(found)
                fix = _same_head_fix(ctx, ci, staff, units, found, key in again, in_unit)
                if fix is not None and not _fix_applies(ctx, fix):
                    fix = None
                where = "in one unit" if len({ui for ui, _, _ in found}) == 1 else f"in {len({ui for ui, _, _ in found})} units"
                out.append(
                    _doubt(ci, staff, ctx.col_compas[ci], "same-head", f"column {ci}, {staff}: the head {name} is written {len(found)} times "
                           f"{where} of that column (a head is written once; two stems of one head are `=`)", fix)
                )
    return out


def _fix_applies(ctx: Ctx, fix: list[dict]) -> bool:
    """The fix applies with ``edits.apply`` (no EditError: a result that does not parse or that the validator refuses is one)."""
    from lab.granular.checks.edits import EditError, apply

    try:
        apply(ctx.text, fix)
    except EditError:
        return False
    return True


def _alter_at(ctx: Ctx, ci: int, staff: str, letter: str, octave: int) -> int:
    """The alteration a head has before column ``ci`` counts its own sign: the last printed sign of that note on that pentagrama
    earlier in the compas, else the armadura."""
    k = ctx.col_compas[ci]
    alt = None
    for cj in range(ci):
        if ctx.col_compas[cj] != k:
            continue
        for u in ctx.ann.columns[cj].parts.get(staff, ()):
            for h in u.heads:
                if not h.again and h.sign is not None and (h.letter, h.octave) == (letter, octave):
                    alt = SIGN_ALTER[h.sign]
    return alt if alt is not None else key_alter(ctx.col_key[ci], letter)


def _same_head_fix(ctx: Ctx, ci, staff, units, found, has_again: bool, in_unit: bool) -> list[dict] | None:
    """The edits that fold a head written twice (README section 2), or None (abstain) when the fold is ambiguous:

    - a printed # or b (not a becuadro) on one copy against a plain copy that sounds otherwise: two notes, a wrong place, not a copy;
    - one copy has a printed sign and the other none: the unsigned one goes (a copy does not print the sign again);
    - a redonda (figure 1) holds one copy and the figures differ (the format keeps the shorter figure, a reader error may be the
      other way round);
    - both stems on grupos (different ones): the later copies become `=` (op `again`);
    - else the fold of ``lab.llmview.dedupe``: the copy on a grupo stays; with no grupo the shorter figure stays.
    A `~` or a trino that would be lost, or two edits on one unit, also abstain."""
    if has_again:
        return None
    effective = {
        (SIGN_ALTER[h.sign]) if h.sign is not None else _alter_at(ctx, ci, staff, h.letter, h.octave) for _, _, h in found
    }
    if len(effective) > 1 and any(h.sign not in (None, "n") for _, _, h in found):
        return None  # `#F` against `F` with no sharp in the armadura: two different notes, a wrong place and not a copy
    signed = [t for t in found if t[2].sign is not None]
    if len({t[2].sign for t in signed}) > 1:
        return None
    sign = signed[0][2].sign if signed else None
    if in_unit:
        by_unit = defaultdict(list)
        for ui, hi, h in found:
            by_unit[ui].append((hi, h))
        if len(by_unit) != 1:
            return None
        ui = next(iter(by_unit))
        extra = by_unit[ui][1:]
        if any(h.tie or (h.sign and sign is None) for _, h in extra):
            return None
        return [{"op": "remove-head", "column": ci, "pentagrama": staff, "unit": ui, "head": hi} for hi, _ in extra]
    grupo = [t for t in found if units[t[0]].grupo is not None]
    keep = None
    if signed and len(signed) < len(found):
        keep = signed[0]
    elif len(grupo) >= 2:
        ids = [units[t[0]].grupo for t in grupo]
        if len(set(ids)) != len(ids) or len(grupo) != len(found) or any(t[2].sign or t[2].tie for t in grupo[1:]):
            return None
        return [{"op": "again", "column": ci, "pentagrama": staff, "unit": ui, "head": hi} for ui, hi, _ in grupo[1:]]
    elif grupo:
        keep = grupo[0]
    else:
        if len({units[t[0]].figure for t in found}) > 1 and any(units[t[0]].figure == 1 for t in found):
            return None
        keep = min(found, key=lambda t: (-units[t[0]].figure, t[0]))
    gone = [t for t in found if t is not keep]
    edits = []
    seen_units = {keep[0]}
    for ui, hi, h in gone:
        if ui in seen_units:
            return None
        seen_units.add(ui)
        if h.tie and not keep[2].tie:
            return None
        if len(units[ui].heads) == 1 and units[ui].trill and not units[keep[0]].trill:
            return None
        edits.append({"op": "remove-head", "column": ci, "pentagrama": staff, "unit": ui, "head": hi})
    if sign is not None and keep[2].sign is None:
        edits.append({"op": "sign", "column": ci, "pentagrama": staff, "unit": keep[0], "head": keep[1], "to": sign})
    return edits


def _parts(ctx: Ctx, staff: str):
    """(ci, heads of the part, all steps) for each column that has this pentagrama, the `=` heads left out."""
    for ci, col in enumerate(ctx.ann.columns):
        units = col.parts.get(staff)
        if not units:
            continue
        heads = [h for u in units for h in u.heads if not h.again]
        if heads:
            yield ci, heads


ALTER_SIGN = {-2: "bb", -1: "b", 0: "n", 1: "#", 2: "x"}


def _positions(units) -> list[tuple[int, int, Any]]:
    """(unit index, head index, head) of every head of a part that is not an `=` one."""
    return [(ui, hi, h) for ui, u in enumerate(units) for hi, h in enumerate(u.heads) if not h.again]


def _octave_pairs(heads, diffs=(7, 14)) -> list[tuple[Any, Any]]:
    """The pairs (low, high) of heads of one part with the same letter whose steps are 7 or 14 apart."""
    out = []
    for i, (_, _, a) in enumerate(heads):
        for _, _, b in heads[i + 1 :]:
            lo, hi = (a, b) if a.step <= b.step else (b, a)
            if lo.letter == hi.letter and hi.step - lo.step in diffs:
                out.append((lo, hi))
    return out


def check_octaves(ctx: Ctx) -> list[dict]:
    """``octave-sign``: in a run of parallel octaves (a neighbour column of the pentagrama also has an octave pair) two heads with the
    same letter 7 or 14 steps apart in one column that sound with different alteraciones (the printed sign, else the last sign of that
    letter and octave earlier in the compas, else the armadura).
    ``octave-place``: in a run of octave pairs (both neighbour columns have one) a column where two heads of one letter's line
    are 6 or 8 steps apart: one head is a step off. Neither kind proposes a fix (measured: 16 % and 5 % right)."""
    out = []
    for st in ctx.ann.staff_names:
        seq = []  # (ci, units, positions)
        for ci, col in enumerate(ctx.ann.columns):
            units = col.parts.get(st)
            pos = _positions(units) if units else []
            if pos:
                seq.append((ci, units, pos))
        has = [bool(_octave_pairs(pos)) for _, _, pos in seq]
        for j, (ci, units, pos) in enumerate(seq):
            near = [has[j - 1] if j > 0 else False, has[j + 1] if j + 1 < len(seq) else False]
            k = ctx.col_compas[ci]
            # ---- octave-sign
            if sum(near) >= OCTAVE_NEIGHBOURS:
                for lo, hi in _octave_pairs(pos):
                    alt = {}
                    for name, h in (("lo", lo), ("hi", hi)):
                        alt[name] = SIGN_ALTER[h.sign] if h.sign is not None else _alter_at(ctx, ci, st, h.letter, h.octave)
                    if alt["lo"] == alt["hi"]:
                        continue
                    fix = None  # adding the sign to the other head is right 16 times in 100 on the planted set (the sign may be the added one)
                    out.append(
                        _doubt(ci, st, k, "octave-sign", f"column {ci}, {st}: in a run of octaves {lo.name} sounds {alt['lo']:+d} and {hi.name} "
                               f"{alt['hi']:+d} (alteración, 0 natural): the printed signs of the two heads of a pair should agree", fix)
                    )
            # ---- octave-place
            if all(near) and (not OCTAVE_PLACE_FAR or (j > 1 and has[j - 2]) or (j + 2 < len(seq) and has[j + 2])):
                pe, ne = seq[j - 1][2], seq[j + 1][2]
                for i, (ui_a, hi_a, a) in enumerate(pos):
                    for ui_b, hi_b, b in pos[i + 1 :]:
                        lo, hi = (a, b) if a.step <= b.step else (b, a)
                        if lo.letter != hi.letter and hi.step - lo.step in OCTAVE_PLACE_DIFFS and _line_of(pe, ne, lo, hi):
                            fix = None  # moving the head that breaks its line: right 5 times in 100 (the truth has such pairs too)
                            out.append(
                                _doubt(ci, st, k, "octave-place", f"column {ci}, {st}: in a run of octaves {lo.name} and {hi.name} are "
                                       f"{hi.step - lo.step} steps apart; one of them is a step off", fix)
                            )
    return out


def _line_of(prev, nxt, lo, hi) -> bool:
    """The two heads continue octave pairs of the columns before and after (a pair there with each head within 2 steps of them)."""
    ok = lambda hs: any(  # noqa: E731
        abs(b.step - a.step) == 7 and abs(a.step - lo.step) <= 7 and abs(b.step - hi.step) <= 7 for _, _, a in hs for _, _, b in hs if b.step > a.step
    )
    return ok(prev) and ok(nxt)


LETTERS_S = "CDEFGAB"


def check_far(ctx: Ctx) -> list[dict]:
    out = []
    for st in ctx.ann.staff_names:
        seq = list(_parts(ctx, st))
        for j in range(1, len(seq) - 1):
            (ci0, a), (ci, b), (ci2, c) = seq[j - 1], seq[j], seq[j + 1]
            sa, sc = [h.step for h in a], [h.step for h in c]
            for h in b:
                dp = min(abs(h.step - x) for x in sa)
                dn = min(abs(h.step - x) for x in sc)
                if min(dp, dn) > FAR_STEPS:
                    out.append(
                        _doubt(ci, st, ctx.col_compas[ci], "far-note", f"column {ci}, {st}: {h.name} is {dp} steps from the heads of the "
                               f"column before and {dn} from those of the column after; a wrong octave or letter, or an extra head")
                    )
                    break
    return out


def _median(xs: list[int]) -> float:
    xs = sorted(xs)
    n = len(xs)
    return float(xs[n // 2]) if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2


def check_clefs(ctx: Ctx) -> list[dict]:
    out = []
    for st in ctx.ann.staff_names:
        seq = [(ci, _median([h.step for h in hs])) for ci, hs in _parts(ctx, st)]
        j = JUMP_WINDOW
        skip_to = -1
        for p in range(j, len(seq) - j + 1):
            if p <= skip_to:
                continue
            before = _median([m for _, m in seq[p - j : p]])
            after = _median([m for _, m in seq[p : p + j]])
            if abs(after - before) >= JUMP_STEPS:
                ci = seq[p][0]
                out.append(
                    _doubt(ci, st, ctx.col_compas[ci], "clef-jump", f"column {ci}, {st}: the pitch moves {after - before:+.0f} steps "
                           f"(median of {j} columns before {before:.0f} -> after {after:.0f}) and stays there; a clef (change) lost or wrong, "
                           "or every head after it read with the wrong clef")
                )
                skip_to = p + j - 1
    if "U" in ctx.ann.staff_names and "L" in ctx.ann.staff_names:
        by_compas: dict[int, list[int]] = defaultdict(list)
        for ci, col in enumerate(ctx.ann.columns):
            u, l = col.parts.get("U"), col.parts.get("L")
            if u and l:
                hu = [h.step for x in u for h in x.heads if not h.again]
                hl = [h.step for x in l for h in x.heads if not h.again]
                if hu and hl:
                    by_compas[ctx.col_compas[ci]].append(1 if _median(hu) < _median(hl) else 0)
        for k, flags in sorted(by_compas.items()):
            if len(flags) >= CLEF_ORDER_MIN and sum(flags) * 2 > len(flags):
                out.append(
                    _doubt(None, "U", k, "clef-order", f"compas {k}: in {sum(flags)} of {len(flags)} columns with both hands the heads of U "
                           "are below those of L; a clef of U or L is wrong")
                )
    return out


def check_clef_range(ctx: Ctx) -> list[dict]:
    """``clef-range``: in a compas, at least 2 heads of U read with a treble clef whose median is below ``RANGE_U``, or of L read with
    a bass clef whose median is above ``RANGE_L``: the pentagrama is read with the wrong clef (every head 12 steps off)."""
    out = []
    for st, clef, bad in (("U", "treble", lambda m: m < RANGE_U), ("L", "bass", lambda m: m > RANGE_L)):
        by: dict[int, list[int]] = defaultdict(list)
        for ci, hs in _parts(ctx, st):
            if ctx.col_clef[ci].get(st) == clef:
                by[ctx.col_compas[ci]] += [h.step for h in hs]
        for k, steps in sorted(by.items()):
            if len(steps) >= 2 and bad(_median(steps)):
                out.append(
                    _doubt(None, st, k, "clef-range", f"compas {k}: the heads of {st} (read with a {clef} clef) have a median pitch step of "
                           f"{_median(steps):.0f} ({'below' if st == 'U' else 'above'} the usual range of the clef); the clef is probably wrong")
                )
    return out


def check_chords(ctx: Ctx) -> list[dict]:
    out = []
    for ci, col in enumerate(ctx.ann.columns):
        k = ctx.col_compas[ci]
        for staff, units in col.parts.items():
            heads = [h for u in units for h in u.heads if not h.again]
            if not heads:
                continue
            for u in units:
                st = [h.step for h in u.heads if not h.again]
                if st and max(st) - min(st) > CHORD_SPAN:
                    out.append(
                        _doubt(ci, staff, k, "chord-span", f"column {ci}, {staff}: the unit `{unit_text(u)}` spans {max(st)
                               - min(st)} steps (more than a tenth, 9); a head is on the wrong octave, or belongs to the other hand")
                    )
                    break
            st = [h.step for h in heads]
            if max(st) - min(st) > HAND_SPAN:
                out.append(
                    _doubt(ci, staff, k, "hand-span", f"column {ci}, {staff}: the heads of this hand span {max(st) - min(st)} steps: "
                           f"`{' '.join(unit_text(u) for u in units)}`; a head is on the wrong octave, or belongs to the other hand")
                )
            if len(heads) > CHORD_HEADS:
                out.append(
                    _doubt(ci, staff, k, "chord-heads", f"column {ci}, {staff}: {len(heads)} heads in one hand (more than {CHORD_HEADS}); "
                           "a head may be written twice or belong to the other hand")
                )
    return out


def check_ledger(ctx: Ctx) -> list[dict]:
    """``ledger-far``: most heads of a pentagrama in a compas need many ledger lines: the clef (or the octave) is wrong."""
    from aitu_ocr.annotation import placed_heads
    from aitu_ocr.annotation.places import ledger_lines

    per: dict[tuple[str, int], list[tuple[int, int]]] = defaultdict(list)
    for ph in placed_heads(ctx.ann):
        if ph.head.again or ph.place is None:
            continue
        per[(ph.staff, ctx.col_compas[ph.column])].append((ph.column, ledger_lines(ph.place)))
    out = []
    for (staff, k), ls in sorted(per.items(), key=lambda t: t[0][1]):
        far = [c for c, n in ls if n >= LEDGER_FAR]
        if len(far) >= LEDGER_MIN and len(far) * 2 > len(ls):
            out.append(
                _doubt(None, staff, k, "ledger-far", f"compas {k}, {staff}: {len(far)} of {len(ls)} heads need {LEDGER_FAR} or more ledger "
                       "lines; the clef of that pentagrama (or a clef change) is probably wrong")
            )
    return out


def check_bars(ctx: Ctx) -> list[dict]:
    """``bar-last``: columns after the last bar line (the last compas of a crop is closed by its bar line); ``bar-empty``: two
    bar lines with no column between them."""
    out = []
    since = 0  # columns and columns of silencios since the last bar line
    prev_bar = False
    ci = -1
    k = 0
    for line in ctx.ann.lines:
        if isinstance(line, Column):
            ci += 1
            since += 1
            prev_bar = False
        elif line.kind == "rest":
            since += 1
            prev_bar = False
        elif line.kind == "bar":
            if prev_bar and since == 0:
                out.append(_doubt(None, None, k, "bar-empty", f"compas {k - 1} has no column between its two bar lines (line {line.line}): "
                                  "a bar line is extra, or the column of the compas is missing"))
            since = 0
            prev_bar = True
            k += 1
    if since:
        out.append(_doubt(None, None, k, "bar-last", f"compas {k} has {since} column lines and no bar line after them: the bar line that "
                          "closes the crop may be missing"))
    return out


# ------------------------------------------------------------------ signs


def _signs(ctx: Ctx) -> list[dict]:
    out = []
    state: dict[tuple[str, str, int], int] = {}  # (staff, letter, octave) -> the alteration of the last printed sign of the compas
    letters: dict[str, set[int]] = defaultdict(set)  # letter -> alterations printed so far in the compas (any pentagrama)
    prev_letters: dict[str, set[int]] = defaultdict(set)  # ... in the compas before
    cur = -1
    for ci, col in enumerate(ctx.ann.columns):
        k = ctx.col_compas[ci]
        if k != cur:
            prev_letters = letters if k == cur + 1 else defaultdict(set)
            state, letters, cur = {}, defaultdict(set), k
        key = ctx.col_key[ci]
        for staff, units in col.parts.items():
            for u in units:
                for h in u.heads:
                    if h.again or h.sign is None:
                        continue
                    alt = SIGN_ALTER[h.sign]
                    ka = key_alter(key, h.letter)
                    earlier = state.get((staff, h.letter, h.octave))
                    courtesy = any(a != alt for a in prev_letters.get(h.letter, ()))
                    if earlier is not None and earlier == alt:
                        out.append(
                            _doubt(ci, staff, k, "sign-repeat", f"column {ci}, {staff}: the sign of {h.sign}{h.name} repeats the one printed "
                                   "earlier on the same note in this compas")
                        )
                    elif earlier is None and h.sign != "n" and alt == ka and not letters.get(h.letter) and not courtesy:
                        out.append(
                            _doubt(ci, staff, k, "sign-key", f"column {ci}, {staff}: {h.sign}{h.name} only repeats the armadura "
                                   f"({key:+d} in sharps) and no other {h.letter} came before in the compas")
                        )
                    elif h.sign == "n" and (earlier if earlier is not None else ka) == 0 and not courtesy:
                        out.append(
                            _doubt(ci, staff, k, "natural-useless", f"column {ci}, {staff}: the becuadro of {h.name} is useless: the "
                                   "armadura and the compas leave that letter natural")
                        )
        # the signs of this column count for the next ones
        for staff, units in col.parts.items():
            for u in units:
                for h in u.heads:
                    if not h.again and h.sign is not None:
                        state[(staff, h.letter, h.octave)] = SIGN_ALTER[h.sign]
                        letters[h.letter].add(SIGN_ALTER[h.sign])
    return out


def check_signs(ctx: Ctx) -> list[dict]:
    """The three sign kinds, and ``sign-key-few`` / ``natural-useless-few``: the same doubts in a compas with only a few printed
    signs in all (a reader that adds a sign of the armadura or a useless becuadro in a plain compas; in a chromatic compas courtesy
    signs are common, and the plain kinds fire on 7 to 16 % of the truth compases, these on about 1 %)."""
    out = _signs(ctx)
    n: Counter = Counter()
    for _, k, _, _, u in _units(ctx):
        n[k] += sum(1 for h in u.heads if h.sign is not None and not h.again)
    for d in list(out):
        if d["kind"] == "sign-key" and n[d["compas"]] <= SIGN_KEY_FEW:
            out.append({**d, "kind": "sign-key-few"})
        elif d["kind"] == "natural-useless" and n[d["compas"]] <= NATURAL_FEW:
            out.append({**d, "kind": "natural-useless-few"})
    return out


# ------------------------------------------------------------------ the entry point

CHECKS = (
    check_annotation,
    check_layer1,
    check_compas_length,
    check_compas_odd,
    check_grupo_odd_one,
    check_puntillo_odd_one,
    check_bar_in_grupo,
    check_hands,
    check_grupos,
    check_numbers,
    check_same_head,
    check_far,
    check_octaves,
    check_clefs,
    check_clef_range,
    check_chords,
    check_ledger,
    check_bars,
    check_signs,
)


def doubts(ann_text: str, strict: bool = False) -> list[dict]:
    """Every doubt of an annotation (see the module docstring), sorted by compas, column and kind. An annotation that does not
    parse gives one `annotation` doubt and nothing else. A check that raises is skipped (``strict``: it is raised, for the tests
    and the measure)."""
    ctx = _parse(ann_text)
    if isinstance(ctx, list):
        for d in ctx:
            d["sure"] = d["kind"] in KINDS_SURE
        return ctx
    out: list[dict] = []
    for check in CHECKS:
        try:
            out.extend(check(ctx))
        except Exception:
            if strict:
                raise
    for d in out:
        d["sure"] = d["kind"] in KINDS_SURE
    out.sort(key=lambda d: (-1 if d["compas"] is None else d["compas"], -1 if d["column"] is None else d["column"], d["kind"]))
    return out


# ------------------------------------------------------------------ the measure on the truths


def measure(split: str, examples: int = 3, only: set[str] | None = None) -> dict:
    """Per kind: the (crop, compas) pairs where it fires on the truths of ``split`` and the total of compases."""
    from lab.granular.checks import data

    fires: dict[str, dict[tuple[str, int | None], str]] = defaultdict(dict)
    total = 0
    crops = data.crops(split)
    for crop in crops:
        text = data.truth(crop)
        infos = compases(text)
        total += len(infos)
        for d in doubts(text, strict=True):
            if only and d["kind"] not in only:
                continue
            fires[d["kind"]].setdefault((crop, d["compas"]), d["why"])
    return {"fires": fires, "compases": total, "crops": len(crops)}


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="the false alarms of the doubts on the truths of a split")
    ap.add_argument("--split", default="train", choices=("train", "val"))
    ap.add_argument("--examples", type=int, default=3)
    ap.add_argument("--kinds", nargs="*")
    a = ap.parse_args(argv)
    r = measure(a.split, a.examples, set(a.kinds) if a.kinds else None)
    n = r["compases"]
    print(f"split {a.split}: {r['crops']} crops, {n} compases (a doubt without a compas counts as one fire of its crop)")
    print(f"{'kind':20s} {'fires':>6s} {'share':>7s}")
    for kind in KINDS:
        f = r["fires"].get(kind, {})
        print(f"{kind:20s} {len(f):6d} {100 * len(f) / max(n, 1):6.1f}%")
    for kind in KINDS:
        f = r["fires"].get(kind, {})
        if not f:
            continue
        print(f"\n{kind}:")
        for (crop, k), why in list(f.items())[: a.examples]:
            print(f"  {crop} compas {k}: {why}")


if __name__ == "__main__":
    main(sys.argv[1:])
