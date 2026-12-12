"""Planted errors for the musical checks (README section 3): a truth with one error of a reader's kind, and the edits that undo it.

    cd aitu-backend && CUDA_VISIBLE_DEVICES= OMP_NUM_THREADS=3 PYTHONPATH=ocr:src taskset -c 26-28 .venv/bin/python -m lab.granular.checks.plant \
        --split train|val [--seed 20261212]

`plant(ann_text, kind, rng)` draws a variant of the kind (by its weight), then sites at random, and returns the first one whose planted text
(made by `edits.apply`, so it parses and has no new validator error) has no new validator warning either, differs from the truth in
`canonical`, and is turned back into the truth by its own `fix` (same `canonical`): nothing is returned for a site that fails any of the three.
None when no site of the kind works.

Choices where the README was not exact:

- `record` addresses are those of the truth, except for what exists only in the planted text (the head or unit added by `extra-note`, the
  bar added by `bar`): those are planted-text addresses; `compas` is the truth's compas (for `bar`: the compas that is cut or joined);
  `line` is set for marks only; for a `clave` of the ctx `column` and `line` are null and `compas` is 0;
- the fix of a lost clef change is the mark added back plus a `place` edit for every head read under the wrong clef (a `clef` edit needs a
  clef mark in the text it is applied to); a lost mark that is followed by other marks in its gap is put back by removing those and adding
  all of them again in order (`add-mark` goes after the marks already there);
- nothing is planted on a part that has an `=` head (a unit lost or moved there would break the `=` rules), and no `=` head is a site.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from collections import Counter
from typing import Callable, Iterator, NamedTuple

from aitu_ocr.annotation import Annotation, Column, Head, Mark, Unit, canonical, parse, placed_heads, validate
from aitu_ocr.annotation.model import LETTERS
from aitu_ocr.annotation.places import PlacedHead
from aitu_ocr.annotation.write import head_text, unit_text

from .edits import EditError, apply, column_text, insert_index, mark_text, rename_for_clef

KINDS = ("figure", "place", "alteracion", "clave", "puntillo", "lost-note", "extra-note", "bar")
# Weights of the kinds of a mixed set: the critical-error ranking of 3.1.3 adapted to a detector reader (the orchestrator documents it).
FREQ = {
    "extra-note": 0.22,
    "figure": 0.20,
    "clave": 0.15,
    "place": 0.15,
    "alteracion": 0.12,
    "lost-note": 0.08,
    "puntillo": 0.04,
    "bar": 0.04,
}
DEFAULT_SEED = 20261212
MAX_VARIANT_TRIES = 25  # sites tried per variant
MAX_TRIES = 80  # sites tried per call
LEDGER_SHARE = 0.6  # place errors on a head on a ledger line


class Cand(NamedTuple):
    variant: str
    edits: list[dict]
    fix: list[dict]
    column: int | None
    pentagrama: str | None
    unit: int | None
    head: int | None
    line: int | None
    compas: int | None
    before: str
    after: str


class Info:
    """What the builders ask of the truth."""

    def __init__(self, ann: Annotation):
        self.ann = ann
        self.lines = ann.lines
        self.cols = ann.columns
        self.col_line = [i for i, x in enumerate(ann.lines) if isinstance(x, Column)]
        bars = 0
        self.bars_before: list[int] = []  # per line index: the `bar` marks before it
        for x in ann.lines:
            self.bars_before.append(bars)
            if isinstance(x, Mark) and x.kind == "bar":
                bars += 1
        self.placed: list[PlacedHead] = placed_heads(ann)
        self.again_parts = {
            (ci, s)
            for ci, c in enumerate(self.cols)
            for s, us in c.parts.items()
            if any(h.again for u in us for h in u.heads)
        }

    def compas_col(self, ci: int) -> int:
        return self.bars_before[self.col_line[ci]]

    def n_cols_before(self, line: int) -> int:
        return sum(1 for x in self.lines[:line] if isinstance(x, Column))

    def gap(self, line: int) -> tuple[int, int]:
        """The first and last line of the run of marks that holds `line` (a mark)."""
        a = b = line
        while a > 0 and isinstance(self.lines[a - 1], Mark):
            a -= 1
        while b + 1 < len(self.lines) and isinstance(self.lines[b + 1], Mark):
            b += 1
        return a, b

    def small(self, unit: Unit) -> bool:
        return unit.size in ("gr", "gr/")

    def ok_part(self, ci: int, staff: str) -> bool:
        return (ci, staff) not in self.again_parts


def _wshuffle(rng: random.Random, items: list, weights: list[float]) -> list:
    """The items in a random order, the heavier first more often (weighted sampling without replacement)."""
    keyed = [(rng.random() ** (1.0 / max(w, 1e-9)), i) for i, w in enumerate(weights)]
    keyed.sort(reverse=True)
    return [items[i] for _, i in keyed]


def _variants(rng: random.Random, weights: dict[str, float]) -> list[str]:
    names = list(weights)
    return _wshuffle(rng, names, [weights[n] for n in names])


def _addr(ph: PlacedHead) -> dict:
    return {"column": ph.column, "pentagrama": ph.staff, "unit": ph.unit_index, "head": _index(ph.unit.heads, ph.head)}


def _index(items: list, obj) -> int:
    return next(i for i, x in enumerate(items) if x is obj)


def _unit_sites(info: Info) -> list[tuple[int, str, int, Unit]]:
    return [
        (ci, s, ui, u)
        for ci, c in enumerate(info.cols)
        for s, us in c.parts.items()
        for ui, u in enumerate(us)
    ]


# ---------------------------------------------------------------------------------------------------------------- builders


def _place(info: Info, rng: random.Random) -> Iterator[Cand]:
    deltas = {"up-1": 1, "down-1": -1, "up-2": 2, "down-2": -2}
    for variant in _variants(rng, {"up-1": 0.36, "down-1": 0.36, "up-2": 0.14, "down-2": 0.14}):
        d = deltas[variant]
        pool = [ph for ph in info.placed if not ph.head.again and ph.place is not None and info.ok_part(ph.column, ph.staff)]
        ledger = [ph for ph in pool if ph.place < 0 or ph.place > 8]
        if ledger and rng.random() < LEDGER_SHARE:
            pool = ledger
        rng.shuffle(pool)
        for ph in pool[:MAX_VARIANT_TRIES]:
            step = ph.head.step + d
            if not 0 <= step <= 69:
                continue
            old, new = ph.head.name, f"{LETTERS[step % 7]}{step // 7}"
            a = _addr(ph)
            yield Cand(variant, [{"op": "place", **a, "to": new}], [{"op": "place", **a, "to": old}],
                       ph.column, ph.staff, ph.unit_index, a["head"], None, info.compas_col(ph.column), old, new)


def _alteracion(info: Info, rng: random.Random) -> Iterator[Cand]:
    plain = [ph for ph in info.placed if not ph.head.again and info.ok_part(ph.column, ph.staff)]
    signed_compas: dict[int, Counter] = {}
    for ph in plain:
        if ph.head.sign in ("#", "b", "n"):
            signed_compas.setdefault(info.compas_col(ph.column), Counter())[ph.head.sign] += 1

    def cand(variant: str, ph: PlacedHead, edits: list[dict], fix: list[dict], before: str, after: str) -> Cand:
        a = _addr(ph)
        return Cand(variant, edits, fix, ph.column, ph.staff, ph.unit_index, a["head"], None, info.compas_col(ph.column), before, after)

    def sign_edit(ph: PlacedHead, to: str | None, head: int | None = None) -> dict:
        a = _addr(ph)
        if head is not None:
            a["head"] = head
        return {"op": "sign", **a, "to": to}

    for variant in _variants(rng, {"missed": 0.35, "added": 0.30, "other-kind": 0.20, "next-head": 0.15}):
        pool = list(plain)
        if variant == "missed":
            sites = [ph for ph in pool if ph.head.sign]
            rng.shuffle(sites)
            for ph in sites[:MAX_VARIANT_TRIES]:
                yield cand(variant, ph, [sign_edit(ph, None)], [sign_edit(ph, ph.head.sign)], ph.head.sign, "")
        elif variant == "added":
            sites = [ph for ph in pool if not ph.head.sign]
            sites = _wshuffle(rng, sites, [4.0 if info.compas_col(ph.column) in signed_compas else 1.0 for ph in sites])
            for ph in sites[:MAX_VARIANT_TRIES]:
                seen = signed_compas.get(info.compas_col(ph.column))
                if seen and rng.random() < 0.7:
                    new = seen.most_common(1)[0][0]
                else:
                    new = rng.choices(["#", "b", "n"], [0.4, 0.4, 0.2])[0]
                yield cand(variant, ph, [sign_edit(ph, new)], [sign_edit(ph, None)], "", new)
        elif variant == "other-kind":
            sites = [ph for ph in pool if ph.head.sign in ("#", "b", "n")]
            rng.shuffle(sites)
            for ph in sites[:MAX_VARIANT_TRIES]:
                s = ph.head.sign
                new = "n" if s in ("#", "b") else rng.choice(["#", "b"])
                yield cand(variant, ph, [sign_edit(ph, new)], [sign_edit(ph, s)], s, new)
        else:  # next-head: the sign printed before one head is written on the next head of its chord
            sites = []
            for ph in pool:
                heads = ph.unit.heads
                j = _index(heads, ph.head)
                if ph.head.sign and j + 1 < len(heads) and not heads[j + 1].sign and not heads[j + 1].again:
                    sites.append((ph, j))
            rng.shuffle(sites)
            for ph, j in sites[:MAX_VARIANT_TRIES]:
                s = ph.head.sign
                yield cand(variant, ph, [sign_edit(ph, None, j), sign_edit(ph, s, j + 1)],
                           [sign_edit(ph, s, j), sign_edit(ph, None, j + 1)], f"{s}{ph.head.name}", f"{s}{ph.unit.heads[j + 1].name}")


def _clef_before(info: Info, staff: str, line: int) -> str:
    """The clef in force on `staff` just before the line `line`."""
    clef = next(s.clef for s in info.ann.staves if s.name == staff)
    for x in info.lines[:line]:
        if isinstance(x, Mark) and x.kind == "clef" and x.staff == staff:
            clef = x.value
    return clef


def _heads_after(info: Info, staff: str, line: int) -> list[tuple[int, int, int, Head]]:
    """(column, unit, head index, head) of every head of `staff` after the line `line` until its next clef mark."""
    out = []
    ci = info.n_cols_before(line + 1) if line >= 0 else 0
    for x in info.lines[line + 1 :]:
        if isinstance(x, Mark):
            if x.kind == "clef" and x.staff == staff:
                break
            continue
        for ui, u in enumerate(x.parts.get(staff, [])):
            for hi, h in enumerate(u.heads):
                out.append((ci, ui, hi, h))
        ci += 1
    return out


def _restore_marks(info: Info, line: int) -> tuple[list[dict], int]:
    """The edits (on the text without the mark at `line`) that put it back with the marks after it in its gap; and `before`."""
    _, b = info.gap(line)
    before = info.n_cols_before(line)
    fix = [{"op": "remove-mark", "line": j - 1} for j in range(line + 1, b + 1)]
    fix += [{"op": "add-mark", "before": before, "text": mark_text(info.lines[j])} for j in range(line, b + 1)]
    return fix, before


def _clave(info: Info, rng: random.Random) -> Iterator[Cand]:
    ann = info.ann
    for variant in _variants(rng, {"ctx": 0.30, "mark": 0.30, "lost": 0.40}):
        if variant in ("ctx", "mark"):
            sites = []
            if variant == "ctx":
                sites = [(s.name, "ctx", -1, s.clef) for s in ann.staves if not s.small]
            else:
                sites = [(x.staff, i, i, x.value) for i, x in enumerate(info.lines) if isinstance(x, Mark) and x.kind == "clef"]
            rng.shuffle(sites)
            for staff, at, line, old in sites[:MAX_VARIANT_TRIES]:
                if not _heads_after(info, staff, line):
                    continue
                if old in ("treble", "bass"):
                    others = ["bass" if old == "treble" else "treble", "alto", "tenor"]
                    new = rng.choices(others, [0.7, 0.15, 0.15])[0]
                else:
                    new = rng.choices(["treble", "bass", "alto" if old == "tenor" else "tenor"], [0.4, 0.4, 0.2])[0]
                col = info.n_cols_before(line + 1) if line >= 0 else None
                yield Cand(variant, [{"op": "clef", "pentagrama": staff, "at": at, "to": new}],
                           [{"op": "clef", "pentagrama": staff, "at": at, "to": old}],
                           col, staff, None, None, line if line >= 0 else None, info.bars_before[line] if line >= 0 else 0, old, new)
        else:
            sites = [(i, x) for i, x in enumerate(info.lines) if isinstance(x, Mark) and x.kind == "clef"]
            rng.shuffle(sites)
            for i, x in sites[:MAX_VARIANT_TRIES]:
                staff = x.staff
                heads = _heads_after(info, staff, i)
                if not heads:
                    continue
                old = _clef_before(info, staff, i)
                fix, before = _restore_marks(info, i)
                edits = [{"op": "remove-mark", "line": i}]
                try:  # the heads after the mark read with the clef before it (their places stay)
                    for ci, ui, hi, h in heads:
                        letter, octave = rename_for_clef(h, x.value, old)
                        edits.append({"op": "place", "column": ci, "pentagrama": staff, "unit": ui, "head": hi, "to": f"{letter}{octave}"})
                        fix.append({"op": "place", "column": ci, "pentagrama": staff, "unit": ui, "head": hi, "to": h.name})
                except EditError:
                    continue
                yield Cand("lost", edits, fix, before, staff, None, None, i, info.bars_before[i], f"clef {staff} {x.value}", "")


def _puntillo(info: Info, rng: random.Random) -> Iterator[Cand]:
    for variant in _variants(rng, {"missed": 0.5, "added": 0.5}):
        sites = [(ci, s, ui, u) for ci, s, ui, u in _unit_sites(info) if not info.small(u) and info.ok_part(ci, s)]
        sites = [t for t in sites if (t[3].dots > 0 if variant == "missed" else t[3].dots < 2)]
        if variant == "added":
            zero = [t for t in sites if t[3].dots == 0]
            if zero and rng.random() < 0.9:
                sites = zero
        rng.shuffle(sites)
        for ci, s, ui, u in sites[:MAX_VARIANT_TRIES]:
            new = u.dots - 1 if variant == "missed" else u.dots + 1
            yield Cand(variant, [{"op": "dots", "column": ci, "pentagrama": s, "unit": ui, "to": new}],
                       [{"op": "dots", "column": ci, "pentagrama": s, "unit": ui, "to": u.dots}],
                       ci, s, ui, None, None, info.compas_col(ci), str(u.dots), str(new))


def _figure(info: Info, rng: random.Random) -> Iterator[Cand]:
    moves = {
        "blanca-negra": {2: 4, 4: 2},
        "gancho-added": {4: 8, 8: 16, 16: 32},
        "gancho-missed": {8: 4, 16: 8, 32: 16},
        "linea-added": {8: 16, 16: 32, 32: 64},
        "linea-missed": {16: 8, 32: 16, 64: 32},
    }
    for variant in _variants(rng, {k: 0.2 for k in moves}):
        grupo = variant.startswith("linea")
        sites = [
            (ci, s, ui, u)
            for ci, s, ui, u in _unit_sites(info)
            if not info.small(u) and info.ok_part(ci, s) and (u.grupo is not None) == grupo and u.figure in moves[variant]
        ]
        rng.shuffle(sites)
        for ci, s, ui, u in sites[:MAX_VARIANT_TRIES]:
            new = moves[variant][u.figure]
            yield Cand(variant, [{"op": "figure", "column": ci, "pentagrama": s, "unit": ui, "to": new}],
                       [{"op": "figure", "column": ci, "pentagrama": s, "unit": ui, "to": u.figure}],
                       ci, s, ui, None, None, info.compas_col(ci), str(u.figure), str(new))


def _lost_note(info: Info, rng: random.Random) -> Iterator[Cand]:
    for variant in _variants(rng, {"head": 0.4, "unit": 0.6}):
        sites = [(ci, s, ui, u) for ci, s, ui, u in _unit_sites(info) if info.ok_part(ci, s)]
        if variant == "head":
            sites = [t for t in sites if len(t[3].heads) >= 2]
        rng.shuffle(sites)
        for ci, s, ui, u in sites[:MAX_VARIANT_TRIES]:
            col = info.cols[ci]
            if variant == "head":
                hi = rng.randrange(len(u.heads))
                a = {"column": ci, "pentagrama": s, "unit": ui}
                yield Cand("head", [{"op": "remove-head", **a, "head": hi}], [{"op": "add-head", **a, "head": head_text(u.heads[hi])}],
                           ci, s, ui, hi, None, info.compas_col(ci), head_text(u.heads[hi]), "")
                continue
            edits = [{"op": "remove-head", "column": ci, "pentagrama": s, "unit": ui, "head": hi} for hi in range(len(u.heads))]
            text = unit_text(u, u.counts)
            alone = sum(len(us) for us in col.parts.values()) == 1
            if not alone:
                fix = [{"op": "add-unit", "column": ci, "pentagrama": s, "unit": text}]
                yield Cand("unit", edits, fix, ci, s, ui, None, None, info.compas_col(ci), text, "")
                continue
            line = info.col_line[ci]
            end = line
            while end + 1 < len(info.lines) and isinstance(info.lines[end + 1], Mark):
                end += 1
            fix = [{"op": "remove-mark", "line": j - 1} for j in range(line + 1, end + 1)]
            fix.append({"op": "add-column", "before": ci, "text": column_text(col)})
            fix += [{"op": "add-mark", "before": ci, "text": mark_text(info.lines[j])} for j in range(line + 1, end + 1)]
            yield Cand("column", edits, fix, ci, s, ui, None, None, info.compas_col(ci), column_text(col), "")


def _extra_note(info: Info, rng: random.Random) -> Iterator[Cand]:
    for variant in _variants(rng, {"chord": 0.40, "twice": 0.35, "new-column": 0.25}):
        if variant == "chord":
            sites = [(ci, s, ui, u) for ci, s, ui, u in _unit_sites(info) if info.ok_part(ci, s) and not info.small(u)]
            rng.shuffle(sites)
            for ci, s, ui, u in sites[:MAX_VARIANT_TRIES]:
                base = rng.choice([h for h in u.heads if not h.again] or u.heads)
                d = rng.choices([2, -2, 1, -1, 4, -4], [0.3, 0.3, 0.12, 0.12, 0.08, 0.08])[0]
                step = base.step + d
                if not 0 <= step <= 69:
                    continue
                new = Head(LETTERS[step % 7], step // 7)
                hi = insert_index(u.heads, new)
                a = {"column": ci, "pentagrama": s, "unit": ui}
                yield Cand("chord", [{"op": "add-head", **a, "head": new.name}], [{"op": "remove-head", **a, "head": hi}],
                           ci, s, ui, hi, None, info.compas_col(ci), "", new.name)
        elif variant == "twice":
            sites = [(ci, s, ui, u) for ci, s, ui, u in _unit_sites(info) if info.ok_part(ci, s) and not info.small(u)]
            rng.shuffle(sites)
            for ci, s, ui, u in sites[:MAX_VARIANT_TRIES]:
                h = rng.choice(u.heads)
                stem = "dn" if u.stem == "up" else "up"
                fig = rng.choice([4, 8]) if u.grupo is not None else u.figure
                if fig == 1:
                    fig = 2
                text = f"{h.name}:{fig} {stem}"
                n = len(info.cols[ci].parts[s])
                yield Cand("twice", [{"op": "add-unit", "column": ci, "pentagrama": s, "unit": text}],
                           [{"op": "remove-head", "column": ci, "pentagrama": s, "unit": n, "head": 0}],
                           ci, s, n, 0, None, info.compas_col(ci), h.name, text)
        else:  # new-column: a note of its own column, copied from a neighbour column
            ks = list(range(len(info.cols)))
            rng.shuffle(ks)
            for k in ks[:MAX_VARIANT_TRIES]:
                src = info.cols[k - 1] if k >= 1 else info.cols[k]
                staff = rng.choice(list(src.parts))
                u = rng.choice(src.parts[staff])
                h = rng.choice(u.heads)
                if info.small(u):
                    continue
                fig = 2 if u.figure == 1 else u.figure
                text = f"{h.name}:{fig}" + (f" {u.stem}" if u.stem and fig != 1 else "")
                yield Cand("new-column", [{"op": "add-column", "before": k, "text": f"{staff}: {text}"}],
                           [{"op": "remove-head", "column": k, "pentagrama": staff, "unit": 0, "head": 0}],
                           k, staff, 0, 0, None, info.compas_col(k), "", f"{staff}: {text}")


def _bar(info: Info, rng: random.Random) -> Iterator[Cand]:
    for variant in _variants(rng, {"lost": 0.5, "added": 0.5}):
        if variant == "lost":
            sites = [i for i, x in enumerate(info.lines) if isinstance(x, Mark) and x.kind == "bar" and i < len(info.lines) - 1]
            rng.shuffle(sites)
            for i in sites[:MAX_VARIANT_TRIES]:
                fix, _ = _restore_marks(info, i)
                yield Cand("lost", [{"op": "remove-mark", "line": i}], fix,
                           None, None, None, None, i, info.bars_before[i], mark_text(info.lines[i]), "")
        else:
            sites = []
            for k in range(1, len(info.cols)):
                a, b = info.col_line[k - 1], info.col_line[k]
                if not any(isinstance(x, Mark) and x.kind == "bar" for x in info.lines[a + 1 : b]):
                    sites.append(k)
            rng.shuffle(sites)
            for k in sites[:MAX_VARIANT_TRIES]:
                line = info.col_line[k]
                yield Cand("added", [{"op": "add-mark", "before": k, "text": "bar"}], [{"op": "remove-mark", "line": line}],
                           None, None, None, None, line, info.compas_col(k), "", "bar")


_BUILDERS: dict[str, Callable[[Info, random.Random], Iterator[Cand]]] = {
    "figure": _figure,
    "place": _place,
    "alteracion": _alteracion,
    "clave": _clave,
    "puntillo": _puntillo,
    "lost-note": _lost_note,
    "extra-note": _extra_note,
    "bar": _bar,
}


# ---------------------------------------------------------------------------------------------------------------- plant


def _problems(ann: Annotation) -> Counter:
    return Counter((p.level, p.code) for p in validate(ann))


def plant(ann_text: str, kind: str, rng: random.Random) -> tuple[str, dict] | None:
    """One error of `kind` in `ann_text`: (the planted text, its record), or None when no site works."""
    if kind not in _BUILDERS:
        raise ValueError(f"the kind is one of {KINDS}, not {kind!r}")
    ann = parse(ann_text)
    info = Info(ann)
    base = _problems(ann)
    norm = canonical(ann)
    tries = 0
    for c in _BUILDERS[kind](info, rng):
        tries += 1
        if tries > MAX_TRIES:
            break
        try:
            planted = apply(ann_text, c.edits)
            new = parse(planted)
        except EditError:
            continue
        if _problems(new) - base:
            continue
        cn = canonical(new)
        if cn == norm:
            continue
        try:
            back = canonical(parse(apply(planted, c.fix)))
        except EditError:
            continue
        if back != norm:
            continue
        record = {
            "kind": kind,
            "variant": c.variant,
            "column": c.column,
            "pentagrama": c.pentagrama,
            "unit": c.unit,
            "head": c.head,
            "line": c.line,
            "compas": c.compas,
            "before": c.before,
            "after": c.after,
            "fix": c.fix,
        }
        return planted, record
    return None


def plant_mixed(ann_text: str, rng: random.Random) -> tuple[str, dict] | None:
    """One error of a kind drawn by `FREQ` (the next kind by weight when the drawn one has no site)."""
    for kind in _wshuffle(rng, list(FREQ), [FREQ[k] for k in FREQ]):
        out = plant(ann_text, kind, rng)
        if out is not None:
            return out
    return None


# ---------------------------------------------------------------------------------------------------------------- CLI


def main(argv: list[str] | None = None) -> int:
    from .data import OUT_DIR, crops, truth

    ap = argparse.ArgumentParser(prog="python -m lab.granular.checks.plant", description=__doc__.split("\n")[0])
    ap.add_argument("--split", required=True, choices=["train", "val"])
    ap.add_argument("--seed", type=int, default=DEFAULT_SEED)
    args = ap.parse_args(argv)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    per_kind: Counter = Counter()
    per_variant: Counter = Counter()
    no_site: Counter = Counter()
    mixed_kind: Counter = Counter()
    mixed_variant: Counter = Counter()
    mixed_none = 0
    names = crops(args.split)
    with open(OUT_DIR / f"planted-{args.split}.jsonl", "w", encoding="utf-8") as f, open(
        OUT_DIR / f"planted-mixed-{args.split}.jsonl", "w", encoding="utf-8"
    ) as g:
        for crop in names:
            text = truth(crop)
            written = apply(text, [])  # the truth through the writer path of the planted text: a diff shows only the error lines
            for kind in KINDS:
                out = plant(text, kind, random.Random(f"{args.seed}:{args.split}:{crop}:{kind}"))
                if out is None:
                    no_site[kind] += 1
                    continue
                planted, rec = out
                per_kind[kind] += 1
                per_variant[(kind, rec["variant"])] += 1
                f.write(json.dumps({"crop": crop, "split": args.split, "kind": kind, "truth": text, "truth_written": written, "planted": planted, "record": rec}) + "\n")
            out = plant_mixed(text, random.Random(f"{args.seed}:{args.split}:{crop}:mixed"))
            if out is None:
                mixed_none += 1
                continue
            planted, rec = out
            mixed_kind[rec["kind"]] += 1
            mixed_variant[(rec["kind"], rec["variant"])] += 1
            g.write(json.dumps({"crop": crop, "split": args.split, "kind": rec["kind"], "truth": text, "truth_written": written, "planted": planted, "record": rec}) + "\n")
    print(f"{args.split}: {len(names)} crops, seed {args.seed}")
    print("planted (crop x kind):")
    for kind in KINDS:
        variants = ", ".join(f"{v}={n}" for (k, v), n in sorted(per_variant.items()) if k == kind)
        print(f"  {kind}: {per_kind[kind]} ({variants}); no site: {no_site[kind]}")
    print(f"(crop, kind) with no site: {sum(no_site.values())}")
    print("mixed:")
    for kind in KINDS:
        variants = ", ".join(f"{v}={n}" for (k, v), n in sorted(mixed_variant.items()) if k == kind)
        print(f"  {kind}: {mixed_kind[kind]} ({variants})")
    print(f"mixed: crops with no error: {mixed_none}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
