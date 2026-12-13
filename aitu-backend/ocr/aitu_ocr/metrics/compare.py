"""The comparison of a ground truth and a reading (format document, section 11; plan section 2.6).

Both annotations are compared in their `canonical` form; every index (column, unit, head, line of `lines`) refers to
`Comparison.truth` and `Comparison.read`, which hold those canonical forms. `line` is the source line of the text.

Choices where section 11 leaves the reading open:

- Heads match only inside a pair of aligned columns, by pentagrama and place (a head at the same place on another
  pentagrama is not a match). Equal heads in one column (a unison in two units) match one to one; when several
  pairings are possible, the one with the most equal fields (sign, figure, puntillos, size, `~`, stem side) wins.
  A head of a pentagrama that its context does not name has no place: it matches by its written name.
- Heads with `=` are not items: their stem joins the grupos of the head they name.
- The alignment maximises the matched heads, then the matched heads with equal fields. Two columns with no head in
  common are never paired. Among equal alignments the backtrack from the end prefers a pair, then leaving a truth
  column unpaired.
- The gap of a mark is the number of aligned pairs before it. A clef and an octava line count only the pairs that
  match a head of their pentagrama. A mark is paired with a mark of the same kind (and pentagrama): first the same
  value in the same gap (right), then the same gap with another value (wrong), then the same value in the nearest
  other gap (wrong, moved); the rest are missing or extra. A wrong item counts in the truth, not as extra.
- An octava line is one item: its start and its end in the crop. A trino is one item: kind, sign and the gap of its
  `zzend`; it is paired by the heads of its unit. A `zzend` with no wavy line before it (a line from before the crop)
  is an item of its own. A printed number is one item: `n` and the heads of the units it covers.
- The context line is given with the crop and is not an item (`context_differs` only reports it; the clef and the
  armadura of it separately, `context_clef_differs` and `context_key_differs`: critical for the sample).
- Severity (Phase 3.1, subphase 3.1.1; sections 6 and 16 of `08-implementation-subphase-3.1.1.md`): every difference is
  `critical` (the notes, the value of the figures, the signs, the clefs, the armadura, the bar lines: heads missing or
  extra, `figure`, `puntillos`, `sign`, a clef, an armadura, an octava line missing, extra or of another kind, a bar
  missing, extra or moved, the ctx) or `minor` (the rest: `puntillos`, `size`, `adorno`, `tremolo`, `column`, `stems`,
  grupo, a bar kind, an octava line moved, every trino and tuplet-number difference).
- The user's rules of 2026-12-13 (gate G7): a ligadura (`~`) is never a difference, not even a minor one, and it plays
  no part in the pairing; a puntillo is minor (a missing dot is not critical); a hollow head (figure 1 or 2) inside a
  grupo is written as a filled head of the grupo, so a hollow stem against the grupo's stem of the same head is no
  difference (`_hollow_in_grupo`). The strict
  structures (`HeadResult.read`/`fields`, `extra_heads`, the item `state`) are kept, so the strict numbers are the
  old ones; on top of them each head has `critical` and `minor` lists, each item a `severity`, and the new metrics
  count only the critical differences. A *column shift* (an unmatched truth head and an unmatched read head with the
  same pentagrama and place, the read head between the read columns aligned with the truth columns around it, one to
  one) is no missing plus extra head: the head has a partner (`HeadResult.shift`), with a minor `column` difference.
- A reading that does not parse is an empty reading (the context of the truth, no lines) with `unreadable` set.
"""

from __future__ import annotations

import bisect
from dataclasses import dataclass, field
from fractions import Fraction

from aitu_ocr.annotation import (
    AnnError,
    Annotation,
    Column,
    Mark,
    Unit,
    canonical,
    parse,
    placed_heads,
)
from aitu_ocr.annotation.model import OCTAVA_KINDS
from aitu_ocr.annotation.write import head_text

FIELDS = ("sign", "figure", "puntillos", "size", "grupo")  # no "tie": ligaduras are not compared
# A rest line (a column of silencios, review 3) is scored only when SCORE_RESTS is on. It is off while most truths
# were written before the rest line existed: a reading that writes one would count an extra item. Turn it on once
# the truths are read again.
SCORE_RESTS = False
ITEM_KINDS = ("bar", "clef", "key", "octava", "trino", "zzend", "number")
ADORNO = ("gr", "gr/")  # the sizes of a nota de adorno: it takes no time
CRITICAL, MINOR, NONE = "critical", "minor", "none"


@dataclass(frozen=True)
class HeadRef:
    """One head (never a `=` head) of one side."""

    column: int  # index in ann.columns
    staff: str
    unit: int  # index of the unit in its part
    head: int  # index of the head in its unit
    line: int | None  # source line of the column
    text: str  # "#F4"
    place: int | None


@dataclass
class HeadResult:
    """A head of the truth: matched (`read`) or missing; `fields` that differ (from FIELDS).

    The strict view is `read`, `fields` and `state`. The severity view: `shift` is the partner of a head that is
    unmatched strictly but has a column shift partner; `critical` lists the critical differences with the partner
    (`sign`, `figure`, `puntillos`, `adorno`: a size that makes or unmakes a nota de adorno), `minor` the minor ones
    (`tie`, `size` among sizes that take time, `column`, `stems`); `grupo` stays in `fields` only (it is counted once per unit,
    `Comparison.grupo_units`)."""

    truth: HeadRef
    read: HeadRef | None
    fields: list[str] = field(default_factory=list)
    shift: HeadRef | None = None
    critical: list[str] = field(default_factory=list)
    minor: list[str] = field(default_factory=list)

    @property
    def state(self) -> str:
        return "missing" if self.read is None else "wrong" if self.fields else "right"

    @property
    def partner(self) -> HeadRef | None:
        return self.read if self.read is not None else self.shift

    @property
    def severity(self) -> str:
        """`critical`: no partner or a critical field; `minor`: only minor fields; else `none`."""
        if self.partner is None or self.critical:
            return CRITICAL
        return MINOR if self.minor else NONE


@dataclass(frozen=True)
class ItemRef:
    """A mark item of one side."""

    kind: str  # one of ITEM_KINDS
    text: str  # "bar double", "clef L treble", "8va U start..end", "trzz# U E5 zzend", "t=3 on 3 units"
    staff: str | None
    lines: tuple[int | None, ...]  # source lines of its marks (and of the columns of its units)
    marks: tuple[int, ...]  # indices in ann.lines of its marks
    gaps: tuple[int, ...]  # for each of its marks: the number of columns before it
    units: tuple[
        tuple[int, str, int], ...
    ] = ()  # (column, staff, unit) of a trino or a printed number


@dataclass
class ItemResult:
    kind: str
    state: str  # "right", "wrong", "missing", "extra"
    truth: ItemRef | None
    read: ItemRef | None
    reason: str | None = None
    severity: str = NONE  # "none" for a right item, else "critical" or "minor"


@dataclass
class Comparison:
    truth: Annotation  # canonical
    read: Annotation  # canonical (empty when unreadable)
    pairs: list[tuple[int, int]]  # aligned (truth column, read column), in order
    heads: list[HeadResult]  # every head of the truth
    extra_heads: list[HeadRef]  # heads of the reading with no match
    items: list[ItemResult]  # every mark item: right, wrong, missing or extra
    # the matched heads of the reading, by (column, staff, unit, head)
    read_heads: dict[tuple[int, str, int, int], HeadResult] = field(default_factory=dict)
    unreadable: bool = False
    read_error: str | None = None
    context_differs: bool = False
    context_clef_differs: bool = False  # a clef of the ctx line differs: critical for the sample
    context_key_differs: bool = False  # the armadura of the ctx line differs: critical for the sample
    # the heads of the reading paired by a column shift, by (column, staff, unit, head)
    shift_heads: dict[tuple[int, str, int, int], HeadResult] = field(default_factory=dict)
    # the truth units (column, staff, unit) with a head whose grupo differs (counted once per unit, minor)
    grupo_units: list[tuple[int, str, int]] = field(default_factory=list)

    @property
    def heads_truth(self) -> int:
        return len(self.heads)

    @property
    def heads_extra(self) -> int:
        return len(self.extra_heads)

    @property
    def heads_right_place(self) -> int:
        return sum(1 for h in self.heads if h.read is not None)

    @property
    def heads_right(self) -> int:
        return sum(1 for h in self.heads if h.state == "right")

    @property
    def items_truth(self) -> int:
        return self.heads_truth + sum(1 for i in self.items if i.truth is not None)

    @property
    def items_extra(self) -> int:
        return self.heads_extra + sum(1 for i in self.items if i.state == "extra")

    @property
    def items_right(self) -> int:
        return self.heads_right + sum(1 for i in self.items if i.state == "right")

    # ---- the severity view (critical differences only)

    @property
    def extra_heads_critical(self) -> list[HeadRef]:
        """The extra heads that are not the partner of a column shift."""
        return [
            h
            for h in self.extra_heads
            if (h.column, h.staff, h.unit, h.head) not in self.shift_heads
        ]

    @property
    def heads_critical_extra(self) -> int:
        return len(self.extra_heads_critical)

    @property
    def heads_right_notas(self) -> int:
        """Truth heads with a partner (the same place, the same column or a column shift) and no critical field."""
        return sum(1 for h in self.heads if h.severity != CRITICAL)

    @property
    def items_critical_truth(self) -> int:
        """Truth items with no critical difference: the heads as in `heads_right_notas`, and the marks that are
        right or have a minor difference only."""
        return self.heads_right_notas + sum(
            1 for i in self.items if i.truth is not None and i.severity != CRITICAL
        )

    @property
    def items_critical_extra(self) -> int:
        return self.heads_critical_extra + sum(
            1 for i in self.items if i.state == "extra" and i.severity == CRITICAL
        )

    @property
    def n_critical(self) -> int:
        """The critical differences: a missing head, each critical field of a head, an extra head, a critical mark
        item (wrong, missing or extra), a clef or an armadura of the ctx line that differs."""
        n = sum(1 if h.partner is None else len(h.critical) for h in self.heads)
        n += self.heads_critical_extra
        n += sum(1 for i in self.items if i.severity == CRITICAL)
        n += int(self.context_clef_differs) + int(self.context_key_differs)
        return n

    @property
    def n_minor(self) -> int:
        """The minor differences: each minor field of a head (a column shift too), each unit with a grupo
        difference, each minor mark item."""
        n = sum(len(h.minor) for h in self.heads if h.partner is not None)
        n += len(self.grupo_units)
        n += sum(1 for i in self.items if i.severity == MINOR)
        return n


# ---------------------------------------------------------------- one side


@dataclass
class _H:
    id: int
    ref: HeadRef
    unit: Unit
    sign: str | None
    tie: bool
    key: tuple[str, int | str]  # (staff, place)
    # (figure, puntillos) of every stem of the head: its own unit and the units that name it with `=` (section 5.4:
    # the two stems may be written in either order), sorted
    stems: list[tuple[str, int]] = field(default_factory=list)


class _Side:
    def __init__(self, ann: Annotation):
        self.ann = ann
        self.heads: list[_H] = []
        self.by_col: dict[int, list[_H]] = {}
        # the real heads of a unit (`=` resolved)
        self.unit_heads: dict[tuple[int, str, int], list[int]] = {}
        self.units: dict[tuple[int, str, int], Unit] = {}
        self.col_lines: dict[int, int | None] = {}
        placed = {(p.column, p.staff, p.unit_index, id(p.head)): p.place for p in placed_heads(ann)}
        for ci, col in enumerate(ann.columns):
            self.col_lines[ci] = col.line
            for staff, units in col.parts.items():
                for ui, unit in enumerate(units):
                    self.units[(ci, staff, ui)] = unit
                    real = self.unit_heads.setdefault((ci, staff, ui), [])
                    for hi, head in enumerate(unit.heads):
                        if head.again:
                            ref = self._referenced(ci, staff, ui, head)
                            if ref is not None:
                                real.append(ref)
                                self.heads[ref].stems.append((unit.figure, unit.dots))
                            continue
                        place = placed.get((ci, staff, ui, id(head)))
                        h = _H(
                            id=len(self.heads),
                            ref=HeadRef(ci, staff, ui, hi, col.line, head_text(head), place),
                            unit=unit,
                            sign=head.sign,
                            tie=head.tie,
                            # a pentagrama with no clef (not in the context): matched by the written name
                            key=(staff, place if place is not None else head.name),
                        )
                        h.stems.append((unit.figure, unit.dots))
                        self.heads.append(h)
                        self.by_col.setdefault(ci, []).append(h)
                        real.append(h.id)
        for h in self.heads:
            h.stems.sort(key=str)
        # grupos: id -> structure as (frozenset(real heads of a unit), stem, counts) per unit
        self.grupos: dict[int, list[tuple[frozenset[int], str | None, tuple[int, int] | None]]] = {}
        self.head_grupos: dict[int, set[int]] = {}
        for key, unit in self.units.items():
            if unit.grupo is None:
                continue
            heads = frozenset(self.unit_heads[key])
            self.grupos.setdefault(unit.grupo, []).append((heads, unit.stem, unit.counts))
            for hid in heads:
                self.head_grupos.setdefault(hid, set()).add(unit.grupo)

    def _referenced(self, ci: int, staff: str, ui: int, head) -> int | None:
        for h in self.by_col.get(ci, []):
            if h.ref.staff == staff and h.ref.unit < ui:
                other = self.units[(ci, staff, h.ref.unit)].heads[h.ref.head]
                if other.letter == head.letter and other.octave == head.octave:
                    return h.id
        return None

    def marks(self):
        """(index in lines, gap, mark) for every mark."""
        gap = 0
        for i, line in enumerate(self.ann.lines):
            if isinstance(line, Column):
                gap += 1
            else:
                yield i, gap, line


# ---------------------------------------------------------------- alignment


def _pair_heads(ts: list[_H], rs: list[_H]) -> tuple[list[tuple[int, int]], int, int]:
    """Heads of two columns matched by (staff, place): the pairs, their number, and the number with equal fields."""
    pairs: list[tuple[int, int]] = []
    equal = 0
    by_key: dict[tuple[str, int | str], tuple[list[_H], list[_H]]] = {}
    for h in ts:
        by_key.setdefault(h.key, ([], []))[0].append(h)
    for h in rs:
        if h.key in by_key:
            by_key[h.key][1].append(h)
    for t_list, r_list in by_key.values():
        if not r_list:
            continue
        cands = sorted(
            ((-_likeness(t, r), i, j) for i, t in enumerate(t_list) for j, r in enumerate(r_list)),
        )
        used_t: set[int] = set()
        used_r: set[int] = set()
        for neg, i, j in cands:
            if i in used_t or j in used_r:
                continue
            used_t.add(i)
            used_r.add(j)
            pairs.append((t_list[i].id, r_list[j].id))
            if -neg == 6:
                equal += 1
    return pairs, len(pairs), equal


def _likeness(t: _H, r: _H) -> int:
    return sum(
        (
            t.sign == r.sign,
            sorted(f for f, _ in t.stems) == sorted(f for f, _ in r.stems),
            sorted(d for _, d in t.stems) == sorted(d for _, d in r.stems),
            t.unit.size == r.unit.size,
            True,  # (the ligadura: not compared; kept so a full match still scores 6)
            t.unit.stem == r.unit.stem,
        )
    )


def _align(T: _Side, R: _Side) -> tuple[list[tuple[int, int]], dict[int, int]]:
    n, m = len(T.ann.columns), len(R.ann.columns)
    score: dict[tuple[int, int], tuple[int, int, list[tuple[int, int]]]] = {}
    for i in range(n):
        for j in range(m):
            pairs, a, b = _pair_heads(T.by_col.get(i, []), R.by_col.get(j, []))
            if a:
                score[(i, j)] = (a, b, pairs)
    best = [[(0, 0)] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            cand = [best[i - 1][j], best[i][j - 1]]
            s = score.get((i - 1, j - 1))
            if s:
                p = best[i - 1][j - 1]
                cand.append((p[0] + s[0], p[1] + s[1]))
            best[i][j] = max(cand)
    cols: list[tuple[int, int]] = []
    heads: dict[int, int] = {}
    i, j = n, m
    while i > 0 and j > 0:
        s = score.get((i - 1, j - 1))
        if s and best[i][j] == (best[i - 1][j - 1][0] + s[0], best[i - 1][j - 1][1] + s[1]):
            cols.append((i - 1, j - 1))
            heads.update(dict(s[2]))
            i, j = i - 1, j - 1
        elif best[i][j] == best[i - 1][j]:
            i -= 1
        else:
            j -= 1
    cols.reverse()
    return cols, heads


# ---------------------------------------------------------------- compare


def _as_annotation(x: Annotation | str) -> Annotation:
    return parse(x) if isinstance(x, str) else x


def compare(truth: Annotation | str, read: Annotation | str) -> Comparison:
    """Compare a ground truth and a reading. A truth that does not parse raises `AnnError`."""
    t_ann = canonical(_as_annotation(truth))
    unreadable, error = False, None
    try:
        r_ann = canonical(_as_annotation(read))
    except AnnError as exc:
        unreadable, error = True, str(exc)
        r_ann = Annotation(staves=list(t_ann.staves), key=t_ann.key, lines=[])
    T, R = _Side(t_ann), _Side(r_ann)
    cols, hmap = _align(T, R)
    back = {r: t for t, r in hmap.items()}

    # grupos of the truth that are wholly right, and their grupo in the reading
    r_struct = {frozenset(units_): gid for gid, units_ in R.grupos.items()}
    gmap: dict[int, int] = {}
    for gid, units_ in T.grupos.items():
        if all(h in hmap for u in units_ for h in u[0]):
            mapped = frozenset((frozenset(hmap[h] for h in u[0]), u[1], u[2]) for u in units_)
            if mapped in r_struct:
                gmap[gid] = r_struct[mapped]

    shifts = _column_shifts(T, R, cols, hmap)
    ext = dict(hmap)
    ext.update(shifts)
    results: list[HeadResult] = []
    read_heads: dict[tuple[int, str, int, int], HeadResult] = {}
    shift_heads: dict[tuple[int, str, int, int], HeadResult] = {}
    grupo_units: list[tuple[int, str, int]] = []
    for h in T.heads:
        rid = hmap.get(h.id)
        if rid is None:
            sid = shifts.get(h.id)
            if sid is None:
                results.append(HeadResult(h.ref, None))
                continue
            r = R.heads[sid]
            critical, minor = _head_kinds(h, r)
            res = HeadResult(h.ref, None, [], r.ref, critical, minor + ["column"])
            results.append(res)
            shift_heads[(r.ref.column, r.ref.staff, r.ref.unit, r.ref.head)] = res
            continue
        r = R.heads[rid]
        diff = []
        if h.sign != r.sign:
            diff.append("sign")
        fig, dots = _stem_diff(h, r)
        tremolo = _is_tremolo(T, R, h, r, hmap)
        hollow = not tremolo and _hollow_in_grupo(T, R, h, r, hmap)
        if fig and hollow:
            fig = False
        if fig:
            diff.append("figure")
        if dots:
            diff.append("puntillos")
        if h.unit.size != r.unit.size:
            diff.append("size")
        tg = T.head_grupos.get(h.id, set())
        if any(g not in gmap for g in tg) or {gmap[g] for g in tg} != R.head_grupos.get(rid, set()):
            diff.append("grupo")
            unit_key = (h.ref.column, h.ref.staff, h.ref.unit)
            if unit_key not in grupo_units:
                grupo_units.append(unit_key)
        critical, minor = _head_kinds(h, r, tremolo, hollow)
        res = HeadResult(h.ref, r.ref, diff, None, critical, minor)
        results.append(res)
        read_heads[(r.ref.column, r.ref.staff, r.ref.unit, r.ref.head)] = res
    extra = [h.ref for h in R.heads if h.id not in back]

    items = _compare_items(T, R, cols, hmap, ext)
    return Comparison(
        truth=t_ann,
        read=r_ann,
        pairs=cols,
        heads=results,
        extra_heads=extra,
        items=items,
        read_heads=read_heads,
        unreadable=unreadable,
        read_error=error,
        context_differs=not unreadable and (t_ann.staves != r_ann.staves or t_ann.key != r_ann.key),
        context_clef_differs=not unreadable and t_ann.staves != r_ann.staves,
        context_key_differs=not unreadable and t_ann.key != r_ann.key,
        shift_heads=shift_heads,
        grupo_units=grupo_units,
    )


def _length(stem: tuple[int, int]) -> Fraction:
    """The duration of a figure with its puntillos, in whole notes: 1/figure * (2 - 1/2^dots)."""
    return Fraction(1, stem[0]) * (2 - Fraction(1, 2 ** stem[1]))


def _longest(stems: list[tuple[int, int]]) -> tuple[int, int]:
    return max(stems, key=_length)


def _stem_diff(t: _H, r: _H) -> tuple[bool, bool]:
    """The STRICT view: whether the figure and the puntillos of two paired heads differ. A head in two grupos has two
    stems (its unit and the unit that names it with `=`, in either order): the multiset of (figure, puntillos) over all
    its stems is compared, not the first unit alone. The severity view (`_head_kinds`) compares the LONGEST stem."""
    if t.stems == r.stems:
        return False, False
    fig = sorted(f for f, _ in t.stems) != sorted(f for f, _ in r.stems)  # a stem more or less is a figure too
    dots = len(t.stems) == len(r.stems) and sorted(d for _, d in t.stems) != sorted(
        d for _, d in r.stems
    )
    # same figures and puntillos as multisets but paired differently (8 with a dot and 16 without, or the reverse)
    return fig or not dots, dots


def _is_tremolo(T: _Side, R: _Side, th: _H, rh: _H, hmap: dict[int, int]) -> bool:
    """The units of two paired heads hold the same heads, one hollow with no grupo and the other in a grupo of 3 or more
    beams."""
    tk = (th.ref.column, th.ref.staff, th.ref.unit)
    rk = (rh.ref.column, rh.ref.staff, rh.ref.unit)
    tu, ru = T.units[tk], R.units[rk]

    def hollow(u) -> bool:
        return u.figure in (1, 2) and u.grupo is None

    def beamed(u) -> bool:
        return u.grupo is not None and u.figure >= 32

    if not ((hollow(tu) and beamed(ru)) or (beamed(tu) and hollow(ru))):
        return False
    heads = T.unit_heads[tk]
    return all(h in hmap for h in heads) and {hmap[h] for h in heads} == set(R.unit_heads[rk])


def _hollow_in_grupo(T: _Side, R: _Side, th: _H, rh: _H, hmap: dict[int, int]) -> bool:
    """The user's rule (gate G7, 2026-12-13): a hollow head (figure 1 or 2) inside a grupo of corcheas or shorter is
    written as a filled head of the grupo. True when the two heads differ only that way: once the hollow stems of a head
    that is in a grupo on either side are dropped, the stems are equal; or both units are in a grupo and one of them is
    hollow. A hollow unit with no grupo against a grupo is not this case (a blanca read as a grupo stays a figure, or a
    `tremolo`)."""
    def grouped(side: _Side, h: _H) -> bool:
        return bool(side.head_grupos.get(h.id))

    def keep(stems: list[tuple[int, int]]) -> list[tuple[int, int]]:
        return sorted((f, d) for f, d in stems if f not in (1, 2))

    if (grouped(T, th) or grouped(R, rh)) and keep(th.stems) and keep(th.stems) == keep(rh.stems):
        return True
    tu = T.units[(th.ref.column, th.ref.staff, th.ref.unit)]
    ru = R.units[(rh.ref.column, rh.ref.staff, rh.ref.unit)]
    if tu.grupo is None or ru.grupo is None:
        return False
    return (tu.figure in (1, 2)) != (ru.figure in (1, 2))


def _size_adorno(a: str | None, b: str | None) -> bool:
    """A size change that makes or unmakes a nota de adorno (it takes no time): critical."""
    return (a in ADORNO) != (b in ADORNO)


def _head_kinds(t: _H, r: _H, tremolo: bool = False, hollow: bool = False) -> tuple[list[str], list[str]]:
    """The critical and the minor differences of two paired heads (`grupo` apart: it is counted per unit).

    `tremolo`: the two units hold the same heads, one hollow (figure 1 or 2) with no grupo and the other in a grupo of
    3 or more beams (figure 32 or more): a tremolo printed ambiguously, its figure difference is the minor `tremolo`.
    `hollow`: a hollow head inside a grupo against the grupo's filled head (`_hollow_in_grupo`): no figure difference.
    A puntillo difference is minor and a ligadura is not compared (the user's rules, gate G7)."""
    critical: list[str] = []
    minor: list[str] = []
    if t.sign != r.sign:
        critical.append("sign")
    if len(t.stems) == 1 and len(r.stems) == 1:
        fig, dots = _stem_diff(t, r)
        if fig and hollow:
            fig = False
        if fig and tremolo:
            minor.append("tremolo")
        elif fig:
            critical.append("figure")
        if dots:
            minor.append("puntillos")
    elif t.stems != r.stems and not hollow:
        # a key is struck once and held for its LONGEST stem: the sounding duration decides
        tl, rl = _longest(t.stems), _longest(r.stems)
        if _length(tl) != _length(rl):
            if tl[0] != rl[0]:
                critical.append("figure")
            if tl[1] != rl[1]:
                minor.append("puntillos")
            if not critical and tl[1] == rl[1]:  # (cannot happen: two lengths differ only by figure or puntillos)
                critical.append("figure")
        else:
            minor.append("stems")  # a second stem lost, added or changed under an equal longest duration
    if t.unit.size != r.unit.size:
        # a nota de adorno against a normal or small head is minor too (the user: not to be picky); named apart
        minor.append("adorno" if _size_adorno(t.unit.size, r.unit.size) else "size")
    if t.unit.size in ADORNO and r.unit.size in ADORNO and ("figure" in critical or "puntillos" in minor):
        # two notas de adorno: they take no time, so their figure or puntillos is only the drawing
        critical = [c for c in critical if c != "figure"]
        minor = [m for m in minor if m != "puntillos"] + ["adorno-figure"]
    return critical, minor


def _column_shifts(
    T: _Side, R: _Side, cols: list[tuple[int, int]], hmap: dict[int, int]
) -> dict[int, int]:
    """Pairs (truth head id -> read head id) of an unmatched truth head and an unmatched read head with the same
    pentagrama and place, the read column between the read columns aligned with the truth columns before and after
    the truth head's column (both ends included, the column aligned with its own column excluded): the notes keep
    their order, only the column differs. One to one; the nearest read column first, then the likeness."""
    matched_r = set(hmap.values())
    un_t = [h.id for h in T.heads if h.id not in hmap]
    un_r = [h.id for h in R.heads if h.id not in matched_r]
    if not un_t or not un_r:
        return {}
    aligned = dict(cols)
    shift: dict[int, int] = {}
    used_r: set[int] = set()
    for t in un_t:
        th = T.heads[t]
        tc = th.ref.column
        before = [r for tt, r in cols if tt < tc]
        after = [r for tt, r in cols if tt > tc]
        lo = before[-1] if before else -1
        hi = after[0] if after else 10**9
        base = aligned.get(tc, lo if before else hi if after else 0)
        best = None
        for r in un_r:
            rh = R.heads[r]
            if r in used_r or rh.key != th.key or rh.ref.staff != th.ref.staff:
                continue
            rc = rh.ref.column
            if not (lo <= rc <= hi) or rc == aligned.get(tc):
                continue
            cost = (abs(rc - base), -_likeness(th, rh), rc)
            if best is None or cost < best[0]:
                best = (cost, r)
        if best is not None:
            shift[t] = best[1]
            used_r.add(best[1])
    return shift


# ---------------------------------------------------------------- mark items


class _Gaps:
    """The gap of a mark as the number of aligned pairs before it (all pairs, or those of one pentagrama)."""

    def __init__(self, T: _Side, R: _Side, cols: list[tuple[int, int]], hmap: dict[int, int]):
        self.all = ([t for t, _ in cols], [r for _, r in cols])
        self.staff: dict[str, tuple[list[int], list[int]]] = {}
        for t, r in cols:
            staffs = {T.heads[h].ref.staff for h in hmap if T.heads[h].ref.column == t}
            for s in staffs:
                pt, pr = self.staff.setdefault(s, ([], []))
                pt.append(t)
                pr.append(r)

    def k(self, side: int, gap: int, staff: str | None = None) -> int:
        cols = self.all[side] if staff is None else self.staff.get(staff, ([], []))[side]
        return bisect.bisect_left(cols, gap)


@dataclass
class _Item:
    ref: ItemRef
    kind: str  # pairing group: "bar", "key", "rest", "clef U", "octava U", "zzend U"
    value: tuple
    k: tuple  # the gap(s) as numbers of pairs


def _simple_items(S: _Side, side: int, gaps: _Gaps) -> list[_Item]:
    out: list[_Item] = []
    octava_open: dict[str, list] = {}
    octavas: list[list] = []  # [kind, staff, start (index, gap, line) | None, end | None]
    for idx, gap, mark in S.marks():
        if mark.kind in ("bar", "key") or (mark.kind == "rest" and SCORE_RESTS):
            text = mark.kind + (f" {mark.value}" if mark.value else "")
            ref = ItemRef(mark.kind, text, None, (mark.line,), (idx,), (gap,))
            out.append(_Item(ref, mark.kind, (mark.value,), (gaps.k(side, gap),)))
        elif mark.kind == "clef":
            ref = ItemRef(
                "clef", f"clef {mark.staff} {mark.value}", mark.staff, (mark.line,), (idx,), (gap,)
            )
            out.append(
                _Item(ref, f"clef {mark.staff}", (mark.value,), (gaps.k(side, gap, mark.staff),))
            )
        elif mark.kind in OCTAVA_KINDS and mark.staff is not None:
            here = (idx, gap, mark.line)
            if mark.value == "start":
                new: list = [mark.kind, mark.staff, here, None]
                octavas.append(new)
                octava_open[mark.staff] = new
            else:
                opened = octava_open.pop(mark.staff, None)
                if opened is None:
                    octavas.append([mark.kind, mark.staff, None, here])
                else:
                    opened[3] = here
    for kind, staff, start, end in octavas:
        parts = [p for p in (start, end) if p is not None]
        text = f"{kind} {staff} " + ("start..end" if start and end else "start" if start else "end")
        ref = ItemRef(
            "octava",
            text,
            staff,
            tuple(p[2] for p in parts),
            tuple(p[0] for p in parts),
            tuple(p[1] for p in parts),
        )
        k = tuple(None if p is None else gaps.k(side, p[1], staff) for p in (start, end))
        out.append(_Item(ref, f"octava {staff}", (kind,), k))
    return out


def _pair_simple(t_items: list[_Item], r_items: list[_Item]) -> list[ItemResult]:
    out: list[ItemResult] = []
    used_r: set[int] = set()
    open_t = list(range(len(t_items)))

    def run(test, reason, moved: bool = False) -> None:
        nonlocal open_t
        rest = []
        for i in open_t:
            t = t_items[i]
            best = None
            for j, r in enumerate(r_items):
                if j in used_r or r.kind != t.kind or not test(t, r):
                    continue
                dist = sum(abs((a or 0) - (b or 0)) for a, b in zip(t.k, r.k))
                if best is None or dist < best[0]:
                    best = (dist, j)
            if best is None:
                rest.append(i)
                continue
            used_r.add(best[1])
            r = r_items[best[1]]
            out.append(
                ItemResult(
                    t.ref.kind,
                    "right" if reason is None else "wrong",
                    t.ref,
                    r.ref,
                    reason and reason(t, r),
                    NONE if reason is None else _simple_severity(t.ref.kind, moved, t, r),
                )
            )
        open_t = rest

    run(lambda t, r: t.value == r.value and t.k == r.k, None)
    run(lambda t, r: t.k == r.k, lambda t, r: f"`{r.ref.text}` instead of `{t.ref.text}`")
    run(
        lambda t, r: t.value == r.value
        and t.ref.kind == "octava"
        and (t.k[0] == r.k[0] or t.k[1] == r.k[1]),
        lambda t, r: "the start moved" if t.k[0] != r.k[0] else "the end moved",
        moved=True,
    )
    run(lambda t, r: t.value == r.value, lambda t, r: "moved to another gap", moved=True)
    for i in open_t:
        kind = t_items[i].ref.kind
        out.append(ItemResult(kind, "missing", t_items[i].ref, None, None, _lost_severity(kind)))
    for j, r in enumerate(r_items):
        if j not in used_r:
            out.append(ItemResult(r.ref.kind, "extra", None, r.ref, None, _lost_severity(r.ref.kind)))
    return out


def _simple_severity(kind: str, moved: bool, t: _Item, r: _Item) -> str:
    """The severity of a wrong simple item. A bar of another kind in the same gap (double, final, repeat) is minor:
    the notes are the same; a bar moved to another gap is critical. An octava line with its start or end moved is
    minor (the user: the length of the line is not an error); another kind of octava line, and every wrong clef or
    armadura, is critical."""
    if kind == "bar":
        return CRITICAL if moved else MINOR
    if kind == "octava":
        # a line with its start or end in another gap: minor; one that lacks its start or its end on one side is a
        # line missing (or extra) in part: critical
        return MINOR if moved and None not in t.k and None not in r.k else CRITICAL
    return CRITICAL


def _lost_severity(kind: str) -> str:
    """A missing or extra item is critical (a bar, a clef, an armadura, an octava line), except a trino, a printed
    number and a `zzend` with no wavy line (ornaments, fingering, how long a line is drawn): minor."""
    return MINOR if kind in ("zzend", "trino", "number") else CRITICAL


@dataclass
class _Trill:
    ref: ItemRef
    unit: tuple[int, str, int]
    kind: str
    sign: str | None
    zz: int | None  # the gap of its zzend as a number of pairs


@dataclass
class _RawTrill:
    unit: tuple[int, str, int]
    trill: tuple[str, str | None]
    line: int | None
    zz: tuple[int, int, int | None] | None = None  # (index in lines, gap, source line) of its zzend


def _trills(S: _Side, side: int, gaps: _Gaps) -> tuple[list[_Trill], list[_Item]]:
    trills: list[_Trill] = []
    orphans: list[_Item] = []
    open_: dict[str, _RawTrill] = {}
    raw: list[_RawTrill] = []
    ci = -1
    for idx, line in enumerate(S.ann.lines):
        if isinstance(line, Column):
            ci += 1
            for staff, units in line.parts.items():
                for ui, unit in enumerate(units):
                    if unit.trill is None:
                        continue
                    rec = _RawTrill((ci, staff, ui), unit.trill, line.line)
                    raw.append(rec)
                    if unit.trill[0] in ("zz", "trzz"):
                        open_[staff] = rec
            continue
        if line.kind != "zzend" or line.staff is None:
            continue
        gap = ci + 1
        open_rec = open_.pop(line.staff, None)
        if open_rec is None:
            ref = ItemRef("zzend", f"zzend {line.staff}", line.staff, (line.line,), (idx,), (gap,))
            orphans.append(_Item(ref, f"zzend {line.staff}", (), (gaps.k(side, gap),)))
        else:
            open_rec.zz = (idx, gap, line.line)
    for r in raw:
        staff = r.unit[1]
        kind, sign = r.trill
        heads = ",".join(S.heads[h].ref.text for h in S.unit_heads[r.unit])
        zz = r.zz
        text = f"{kind}{sign or ''} {staff} {heads}" + (" zzend" if zz else "")
        ref = ItemRef(
            "trino",
            text,
            staff,
            (r.line,) + ((zz[2],) if zz else ()),
            (zz[0],) if zz else (),
            (zz[1],) if zz else (),
            (r.unit,),
        )
        trills.append(_Trill(ref, r.unit, kind, sign, gaps.k(side, zz[1]) if zz else None))
    return trills, orphans


def _pair_by_heads(
    t_heads: list[set[int]], r_heads: list[set[int]], hmap: dict[int, int]
) -> list[int | None]:
    """For each truth thing, the reading thing (index) with the largest overlap of matched heads, one to one."""
    out: list[int | None] = []
    used: set[int] = set()
    for hs in t_heads:
        mapped = {hmap[h] for h in hs if h in hmap}
        best = None
        for j, rs in enumerate(r_heads):
            if j in used:
                continue
            n = len(mapped & rs)
            if n and (best is None or n > best[0]):
                best = (n, j)
        out.append(None if best is None else best[1])
        if best is not None:
            used.add(best[1])
    return out


def _numbers(S: _Side) -> list[tuple[ItemRef, int, set[int]]]:
    by_id: dict[int, list] = {}
    for key, unit in S.units.items():
        if unit.number is None:
            continue
        rec = by_id.setdefault(unit.number[0], [unit.number[1], set(), [], []])
        rec[1].update(S.unit_heads[key])
        rec[2].append(key)
        rec[3].append(S.col_lines[key[0]])
    out = []
    for n, heads, units, lines in by_id.values():
        ref = ItemRef(
            "number", f"t={n} on {len(units)} units", None, tuple(lines), (), (), tuple(units)
        )
        out.append((ref, n, heads))
    return out


def _compare_items(
    T: _Side,
    R: _Side,
    cols: list[tuple[int, int]],
    hmap: dict[int, int],
    ext: dict[int, int] | None = None,
) -> list[ItemResult]:
    """`ext`: `hmap` plus the column shift partners (the severity of a number that covers other units)."""
    ext = hmap if ext is None else ext
    gaps = _Gaps(T, R, cols, hmap)
    t_trills, t_orphans = _trills(T, 0, gaps)
    r_trills, r_orphans = _trills(R, 1, gaps)
    items = _pair_simple(
        _simple_items(T, 0, gaps) + t_orphans, _simple_items(R, 1, gaps) + r_orphans
    )

    pick = _pair_by_heads(
        [set(T.unit_heads[t.unit]) for t in t_trills],
        [set(R.unit_heads[r.unit]) for r in r_trills],
        hmap,
    )
    used = set()
    for t, j in zip(t_trills, pick):
        if j is None:
            items.append(ItemResult("trino", "missing", t.ref, None, None, MINOR))
            continue
        used.add(j)
        r = r_trills[j]
        why = []
        if t.kind != r.kind:
            why.append(f"`{r.kind}` instead of `{t.kind}`")
        if t.sign != r.sign:
            why.append(f"the sign `{r.sign or ''}` instead of `{t.sign or ''}`")
        if t.zz != r.zz:
            why.append(
                "the zzend is in another gap"
                if t.zz is not None and r.zz is not None
                else "the zzend differs"
            )
        # every trino difference is minor (the user's priorities: an ornament is not a note, a figure or a sign)
        sev = MINOR if why else NONE
        items.append(
            ItemResult(
                "trino", "wrong" if why else "right", t.ref, r.ref, "; ".join(why) or None, sev
            )
        )
    items.extend(
        ItemResult("trino", "extra", None, r.ref, None, MINOR)
        for j, r in enumerate(r_trills)
        if j not in used
    )

    t_nums, r_nums = _numbers(T), _numbers(R)
    pick = _pair_by_heads([x[2] for x in t_nums], [x[2] for x in r_nums], hmap)
    used = set()
    for (ref, n, heads), j in zip(t_nums, pick):
        if j is None:
            items.append(ItemResult("number", "missing", ref, None, None, MINOR))
            continue
        used.add(j)
        rref, rn, rheads = r_nums[j]
        why = []
        if n != rn:
            why.append(f"the number {rn} instead of {n}")
        if not all(h in hmap for h in heads) or {hmap[h] for h in heads} != rheads:
            why.append("it covers other units")
        sev = MINOR if why else NONE  # every tuplet-number difference is minor (the figure value is in `figure`)
        items.append(
            ItemResult(
                "number", "wrong" if why else "right", ref, rref, "; ".join(why) or None, sev
            )
        )
    items.extend(
        ItemResult("number", "extra", None, r[0], None, MINOR)
        for j, r in enumerate(r_nums)
        if j not in used
    )
    return items
