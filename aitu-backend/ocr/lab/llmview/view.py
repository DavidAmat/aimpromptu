"""The LLM view of an annotation (`view 1`, subphase 3.1.3, spec section 2.1 of `08-implementation-subphase-3.1.3.md`).

The LLM writes a reduced `.ann`; this module turns it into a valid `.ann` and back.

* `to_view(ann_text)`: the reduced text of a full `.ann`. Dropped: `ann 1`, the ctx line, `up`/`dn`, counts equal to the short
  form (or to the short beam on the LEFT where the short form is invalid), `sm`, `t<id>=<n>`, trino tags, `zzend`, `rest`,
  `@` fields and the kind of a bar line. Kept: columns, heads (with `~` and `=`), figures, puntillos, `b<id>`, counts that
  differ from the short form, `gr`/`gr/`, `clef`, `key`, octava marks, plain `bar`.
* `from_view(view_text, ctx, geo=None, bar_kinds=None)`: a valid `.ann`, with `ann 1` and the GIVEN ctx on top. The code adds
  `up`/`dn` to every unit of a grupo (the stem of the geometry when `geo` is given; else one side per grupo from the mean place
  of its heads against the middle line: on it or above -> `dn`, below -> `up`), explicit counts where the short form is invalid
  (`b<id>=<n>/<c>`: the short beam on the left), `sm` on units whose geometry head is small, and the bar kinds given.
  Raises `ViewError` (with the messages of the parser and the validator) when the result is not valid.
"""

from __future__ import annotations

import re

from aitu_ocr.annotation import (
    Annotation,
    Mark,
    parse,
    parse_all,
    place,
    validate,
    write,
)
from aitu_ocr.annotation.model import BAR_KINDS, BEAMS
from aitu_ocr.annotation.normal import effective_counts, grupo_positions, short_counts
from aitu_ocr.annotation.places import BOTTOM_LINE

MIDDLE = 4  # the place of the middle line (0 is the bottom line)


class ViewError(ValueError):
    """The view does not make a valid annotation. `messages`: one string per problem, with the line of the view."""

    def __init__(self, messages: list[str]):
        self.messages = list(messages)
        super().__init__("\n".join(self.messages))


# ------------------------------------------------------------------------------------------------ to_view


def _left_fix(short: tuple[int, int], n: int) -> tuple[int, int] | None:
    """What `from_view` writes for a middle unit whose short form is invalid: the short beam on the left."""
    if max(short) < n:
        return (n, short[1])
    return None


def to_view(ann_text: str) -> str:
    """The reduced text of the annotation `ann_text` (no `ann 1`, no ctx line)."""
    ann = parse(ann_text)
    resolved = effective_counts(ann)
    for positions in grupo_positions(ann).values():
        shorts = short_counts(positions)
        single = len(positions) == 1
        for k, (pos, short) in enumerate(zip(positions, shorts)):
            for _, unit in pos.units:
                counts = resolved[id(unit)]
                n = BEAMS.get(unit.figure, 0)
                droppable = counts == short and not single
                if not single and 0 < k < len(positions) - 1 and counts == _left_fix(short, n):
                    droppable = True
                unit.counts = None if droppable else counts
    lines = []
    for line in ann.lines:
        if isinstance(line, Mark):
            if line.kind in ("zzend", "rest"):
                continue
            line.extra = []
            if line.kind == "bar":
                line.value = None
        else:
            for units in line.parts.values():
                for unit in units:
                    unit.stem = None
                    unit.number = None
                    unit.trill = None
                    unit.extra = []
                    if unit.size == "sm":
                        unit.size = None
        lines.append(line)
    ann.lines = lines
    return "\n".join(write(ann, counts="keep").splitlines()[2:]) + ("\n" if lines else "")


# ------------------------------------------------------------------------------------------------ from_view

_FENCE = re.compile(r"^`{3,}")
_HEADER = re.compile(r"^(?:ann\s+\d+\s*$|ctx(?:\s|$))")
_PITCH = re.compile(r"[A-G]\d")


def _clean(view_text: str) -> list[str]:
    """The lines of the view with fences and the answer's own header blanked (so the line numbers stay)."""
    out = []
    for raw in view_text.splitlines():
        s = raw.strip()
        out.append("" if _FENCE.match(s) or _HEADER.match(s) else s)
    return out


def _ctx_line(ctx: str) -> str:
    ctx = ctx.strip()
    return ctx if ctx == "ctx" or ctx.startswith("ctx ") else "ctx " + ctx


def _msg(line: int | None, text: str) -> str:
    return f"line {line - 2}: {text}" if line is not None and line > 2 else text


def _mean_side(ann: Annotation) -> dict[int, str]:
    """grupo id -> `dn` when the mean place of its heads is on the middle line or above it, else `up`."""
    clefs = {s.name: s.clef for s in ann.staves}
    places: dict[int, list[int]] = {}
    for line in ann.lines:
        if isinstance(line, Mark):
            if line.kind == "clef" and line.staff is not None and line.value is not None:
                clefs[line.staff] = line.value
            continue
        for staff, units in line.parts.items():
            clef = clefs.get(staff)
            for unit in units:
                if unit.grupo is None or clef not in BOTTOM_LINE:
                    continue
                for head in unit.heads:
                    places.setdefault(unit.grupo, []).append(place(head, clef))
    return {g: ("dn" if sum(p) / len(p) >= MIDDLE else "up") for g, p in places.items() if p}


def _rule_sides(ann: Annotation) -> dict[int, str]:
    """One side per grupo. A grupo with a unit that holds `=` heads (the second stem of a head) takes the side opposite of the
    grupo of the unit that wrote the head first, when that side is known."""
    sides = _mean_side(ann)
    out = dict(sides)
    for col in ann.columns:
        for units in col.parts.values():
            for ui, unit in enumerate(units):
                if unit.grupo is None or not any(h.again for h in unit.heads):
                    continue
                partner = None
                for h in unit.heads:
                    if not h.again:
                        continue
                    for other in units[:ui]:
                        if other.grupo is not None and other.grupo != unit.grupo and any(
                            not g.again and g.letter == h.letter and g.octave == h.octave for g in other.heads
                        ):
                            partner = other
                if partner is not None and sides.get(partner.grupo) in ("up", "dn"):
                    out[unit.grupo] = "up" if sides[partner.grupo] == "dn" else "dn"
    return out


def _geo_matches(ann: Annotation, geo) -> dict[int, object]:
    """id(unit) -> the geometry head that the unit's first matching head is: same pentagrama, same letter and octave (the sign of the
    geometry's pitch is dropped); units go left to right and each geometry head is used once, the leftmost free one first."""
    free: dict[str, list] = {}
    for h in sorted(geo.heads, key=lambda h: h.x):
        free.setdefault(h.staff, []).append(h)
    last_x: dict[str, float] = {}
    out: dict[int, object] = {}
    slack = 0.5 * geo.sp
    for col in ann.columns:
        for staff, units in col.parts.items():
            pool = free.get(staff, [])
            for unit in units:
                names = {f"{h.letter}{h.octave}" for h in unit.heads}
                cands = [g for g in pool if (m := _PITCH.search(g.pitch)) and m.group(0) in names]
                if not cands:
                    continue
                ahead = [g for g in cands if g.x >= last_x.get(staff, -1e9) - slack]
                pick = (ahead or cands)[0]
                pool.remove(pick)
                last_x[staff] = pick.x
                out[id(unit)] = pick
    return out


def _geo_side(geo, head) -> str | None:
    for st in geo.stems:
        if head.k in st["heads"]:
            return "up" if st["up"] else "dn"
    if head.stem_up is not None:
        return "up" if head.stem_up else "dn"
    return None


def from_view(view_text: str, ctx: str, geo=None, bar_kinds: list[str | None] | None = None) -> str:
    """The full `.ann` text of a view. `ctx`: the given context line (`ctx U=treble L=bass key=3b`, the word `ctx` optional).

    `geo`: a `lab.llm.geom.Geo` (only `heads`, `stems`, `sp` are read); `bar_kinds`: the kind of the i-th `bar` of the view (None or
    `single` leaves it plain). Raises `ViewError` when the text does not parse or the validator finds an error.
    """
    body = _clean(view_text)
    text = "ann 1\n" + _ctx_line(ctx) + "\n" + "\n".join(body) + "\n"
    ann, errors = parse_all(text)
    if errors or ann is None:
        raise ViewError(
            [
                _msg(e.line, f"`{e.token}`: {e.message}" if e.token is not None else e.message)
                for e in errors
            ]
        )

    # stems
    rule = _rule_sides(ann)
    matches = _geo_matches(ann, geo) if geo is not None else {}
    small = {s.name for s in ann.staves if s.small}
    for col in ann.columns:
        for staff, units in col.parts.items():
            for unit in units:
                hd = matches.get(id(unit))
                if unit.grupo is not None and unit.stem is None:
                    side = _geo_side(geo, hd) if hd is not None else None
                    unit.stem = side or rule.get(unit.grupo)
                if hd is not None and hd.size == "small" and unit.size is None and staff not in small:
                    unit.size = "sm"
    # one stem across two pentagramas: the same side in every unit of the stem
    positions = grupo_positions(ann)
    for pos_list in positions.values():
        for pos in pos_list:
            sides = [u.stem for _, u in pos.units if u.stem is not None]
            if sides:
                for _, u in pos.units:
                    u.stem = sides[0]
    # counts where the short form is invalid: the short beam on the left
    for pos_list in positions.values():
        shorts = short_counts(pos_list)
        for k, (pos, short) in enumerate(zip(pos_list, shorts)):
            if not 0 < k < len(pos_list) - 1:
                continue
            for _, unit in pos.units:
                n = BEAMS.get(unit.figure, 0)
                if unit.counts is None and n and (fix := _left_fix(short, n)) is not None:
                    unit.counts = fix
    # bar kinds
    if bar_kinds:
        bars = [m for m in ann.lines if isinstance(m, Mark) and m.kind == "bar"]
        for mark, kind in zip(bars, bar_kinds):
            if mark.value is None and kind in BAR_KINDS:
                mark.value = kind

    problems = [p for p in validate(ann) if p.level == "error"]
    if problems:
        raise ViewError([_msg(p.line, f"{p.code}: {p.message}") for p in problems])
    return write(ann, counts="short")


def view_of(ann_text: str, ctx: str | None = None) -> tuple[str, str]:
    """(the view, the ctx line) of a `.ann`: a convenience for the round trip."""
    ann = parse(ann_text)
    line = write(Annotation(ann.staves, ann.key, []), counts="keep").splitlines()[1]
    return to_view(ann_text), ctx or line


__all__ = ["ViewError", "from_view", "to_view", "view_of"]
