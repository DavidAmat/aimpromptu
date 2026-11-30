"""The test set of the "render and compare" pilot (implementation 08): which vision model sees a difference between a
crop and the drawing of its annotation.

For each crop of a dataset, ``plant`` writes annotations with ONE planted error each (stored in ``plan.json``, so a
later run draws the same errors again); ``draw`` draws the right annotation and every planted one under the crop
(``drawing.pair``) and writes the blind set for the checkers (``cases.jsonl``, ``blind/pair-NNN.png``) and its key
(``answers.jsonl``, which checkers must not read).

Run from ``aitu-backend``::

    CUDA_VISIBLE_DEVICES= PYTHONPATH=ocr:src taskset -c 16-31 .venv/bin/python ocr/lab/vision_check_pilot.py plant \\
        --dataset ocr/dataset/examples --out /mnt/ssd2/aimpromptu/ocr/renders/vision-pilot [--per-crop 2]
    CUDA_VISIBLE_DEVICES= PYTHONPATH=ocr:src taskset -c 16-31 .venv/bin/python ocr/lab/vision_check_pilot.py draw \\
        --dataset ocr/dataset/examples --images /mnt/ssd2/aimpromptu/ocr/crops/phase2-examples \\
        --out /mnt/ssd2/aimpromptu/ocr/renders/vision-pilot

The kinds are given to the crops by a fixed rule (the kind used least so far, the scarcest kind first), and the
place of the error in the crop by a random generator seeded with the crop id and the kind: ``plant`` gives the
same ``plan.json`` on every run of the same dataset. Every planted text parses, validates with no error and does
not agree with its truth (``aitu_ocr.metrics.agree``).
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import random
import shutil
import sys
from collections.abc import Callable, Iterator
from pathlib import Path

from aitu_ocr.annotation import Annotation, Column, Head, Mark, Unit, parse, validate, write
from aitu_ocr.annotation.model import BEAMS, LETTERS, OCTAVA_KINDS
from aitu_ocr.annotation.normal import effective_counts, grupo_positions
from aitu_ocr.metrics import agree

STAFF = {
    "U": "mano derecha",
    "L": "mano izquierda",
    "X": "pentagrama extra",
    "Y": "segundo pentagrama extra",
}
NOTE = dict(zip(LETTERS, ("Do", "Re", "Mi", "Fa", "Sol", "La", "Si")))
SIGN = {
    "#": " sostenido",
    "b": " bemol",
    "n": " becuadro",
    "x": " doble sostenido",
    "bb": " doble bemol",
}
FIGURE = {
    1: "redonda",
    2: "blanca",
    4: "negra",
    8: "corchea",
    16: "semicorchea",
    32: "fusa",
    64: "semifusa",
}
CLEF = {
    "treble": "clave de sol",
    "bass": "clave de fa",
    "alto": "clave de do en 3a",
    "tenor": "clave de do en 4a",
}
SHUFFLE_SEED = "vision-check-pilot"

Mutation = tuple[Annotation, str]


# ---------------------------------------------------------------------------------------------------- descriptions


def ordinal(n: int) -> str:
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def head_name(h: Head) -> str:
    return f"{NOTE[h.letter]}{SIGN.get(h.sign or '', '')} {h.octave}"


def head_code(h: Head) -> str:
    return f"{h.sign or ''}{h.letter}{h.octave}"


def unit_desc(u: Unit) -> str:
    heads = [h for h in u.heads if not h.again]
    names = ", ".join(head_name(h) for h in heads)
    codes = ",".join(head_code(h) for h in heads)
    small = " small" if u.size in ("gr", "gr/") else ""
    kind = "chord" if len(heads) > 1 else "note"
    dots = " con puntillo" * u.dots
    return f"the{small} {FIGURE[u.figure]}{dots} {kind} {names} ({codes})"


def col_lines(ann: Annotation) -> list[int]:
    """The index in ``ann.lines`` of each column."""
    return [li for li, line in enumerate(ann.lines) if isinstance(line, Column)]


def several_compases(ann: Annotation) -> bool:
    seen_bar = False
    for line in ann.lines:
        if isinstance(line, Mark) and line.kind == "bar":
            seen_bar = True
        elif isinstance(line, Column) and seen_bar:
            return True
    return False


def where(ann: Annotation, li: int, staff: str) -> str:
    """'mano derecha, its 3rd column (the 1st of compás 2 of the crop)': the column at ``ann.lines[li]`` counted
    among the columns of ``staff`` (from the left of the crop, and in its compás when the crop has several).
    """
    n = m = 0
    compas = 1
    for line in ann.lines[: li + 1]:
        if isinstance(line, Mark) and line.kind == "bar":
            compas += 1
            m = 0
        elif isinstance(line, Column) and staff in line.parts:
            n += 1
            m += 1
    text = f"{STAFF.get(staff, staff)}, its {ordinal(n)} column"
    if several_compases(ann):
        text += f" (the {ordinal(m)} of compás {compas} of the crop)"
    return text


def staff_column(ann: Annotation, li: int, staff: str) -> int:
    """The number (1 = first) of the column ``ann.lines[li]`` among the columns of ``staff``."""
    return sum(
        1 for line in ann.lines[: li + 1] if isinstance(line, Column) and staff in line.parts
    )


def grupo_desc(ann: Annotation, gid: int) -> str:
    """'the grupo of the mano derecha from its 1st to its 6th column (6 notes)'."""
    positions = grupo_positions(ann)[gid]
    cl = col_lines(ann)
    staffs = []
    for p in positions:
        for s, _ in p.units:
            if s not in staffs:
                staffs.append(s)
    s0 = positions[0].units[0][0]
    s1 = positions[-1].units[0][0]
    first = staff_column(ann, cl[positions[0].column], s0)
    last = staff_column(ann, cl[positions[-1].column], s1)
    owner = " and the ".join(STAFF.get(s, s) for s in staffs)
    if s0 == s1:
        span = f"from its {ordinal(first)} to its {ordinal(last)} column"
    else:
        span = f"from the {ordinal(first)} column of the {STAFF.get(s0, s0)} to the {ordinal(last)} of the {STAFF.get(s1, s1)}"
    comp = ""
    if several_compases(ann):
        comp = f", compás {_compas(ann, cl[positions[0].column])}"
        c1 = _compas(ann, cl[positions[-1].column])
        if c1 != _compas(ann, cl[positions[0].column]):
            comp += f" to {c1}"
    return f"the grupo of the {owner} {span} ({len(positions)} notes{comp})"


def _compas(ann: Annotation, li: int) -> int:
    return 1 + sum(1 for line in ann.lines[:li] if isinstance(line, Mark) and line.kind == "bar")


# ---------------------------------------------------------------------------------------------------- helpers


def units(ann: Annotation) -> Iterator[tuple[int, str, int, Unit]]:
    """(line index, staff, unit index, unit) of every unit."""
    for li, line in enumerate(ann.lines):
        if isinstance(line, Column):
            for staff, us in line.parts.items():
                for ui, u in enumerate(us):
                    yield li, staff, ui, u


def from_step(step: int, sign: str | None = None) -> Head:
    return Head(letter=LETTERS[step % 7], octave=step // 7, sign=sign)


def part_steps(col: Column, staff: str) -> set[int]:
    return {h.step for u in col.parts[staff] for h in u.heads}


def has_again(ann: Annotation, li: int, staff: str, h: Head) -> bool:
    """Another unit of this part holds `=` on this head."""
    col = ann.lines[li]
    return any(g.again and g.step == h.step for u in col.parts[staff] for g in u.heads)


def shuffled(items: list, rng: random.Random) -> list:
    items = list(items)
    rng.shuffle(items)
    return items


def set_counts(
    ann: Annotation, gid: int, k: int, left: int | None = None, right: int | None = None
) -> None:
    """Write explicit counts on every unit of position ``k`` of grupo ``gid``, changing one side or both."""
    counts = effective_counts(ann)
    for _, u in grupo_positions(ann)[gid][k].units:
        lc, rc = counts[id(u)]
        u.counts = (lc if left is None else left, rc if right is None else right)


# ---------------------------------------------------------------------------------------------------- the kinds
# Each kind yields (mutated annotation, sentence) candidates, in the order of its generator `rng`.


def k_step(ann: Annotation, rng: random.Random, size: int = 1) -> Iterator[Mutation]:
    found = []
    for li, staff, ui, u in units(ann):
        for hi, h in enumerate(u.heads):
            if not (h.again or h.tie or has_again(ann, li, staff, h)):
                found.append((li, staff, ui, hi))
    for li, staff, ui, hi in shuffled(found, rng):
        for d in shuffled([size, -size], rng):
            a = copy.deepcopy(ann)
            col = a.lines[li]
            u = col.parts[staff][ui]
            h = u.heads[hi]
            new = h.step + d
            if new in part_steps(col, staff):
                continue
            nh = from_step(new, h.sign)
            u.heads[hi] = nh
            u.heads.sort(key=lambda x: x.step)
            how = "one step" if size == 1 else "a third"
            side = "up" if d > 0 else "down"
            orig = ann.lines[li].parts[staff][ui]
            what = (
                unit_desc(orig)
                if len(orig.heads) == 1
                else f"the {head_name(h)} ({head_code(h)}) of {unit_desc(orig)}"
            )
            yield a, f"{where(ann, li, staff)}: {what} is now a {head_name(nh)} ({head_code(nh)}), {how} {side}"


def k_third(ann: Annotation, rng: random.Random) -> Iterator[Mutation]:
    return k_step(ann, rng, size=2)


def k_head_removed(ann: Annotation, rng: random.Random) -> Iterator[Mutation]:
    found = []
    for li, staff, ui, u in units(ann):
        heads = [h for h in u.heads if not h.again]
        if len(heads) < 2:
            continue
        for hi, h in enumerate(u.heads):
            if not h.again and not has_again(ann, li, staff, h):
                found.append((li, staff, ui, hi))
    for li, staff, ui, hi in shuffled(found, rng):
        a = copy.deepcopy(ann)
        u = a.lines[li].parts[staff][ui]
        h = u.heads.pop(hi)
        yield a, (
            f"{where(ann, li, staff)}: the {head_name(h)} ({head_code(h)}) is removed from "
            f"{unit_desc(ann.lines[li].parts[staff][ui])}"
        )


def k_column_removed(ann: Annotation, rng: random.Random) -> Iterator[Mutation]:
    cl = col_lines(ann)
    if len(cl) < 2:
        return
    for li in shuffled(cl, rng):
        col = ann.lines[li]
        a = copy.deepcopy(ann)
        del a.lines[li]
        parts = [
            f"in the {where(ann, li, staff)}: " + " and ".join(unit_desc(u) for u in us)
            for staff, us in col.parts.items()
        ]
        yield a, f"a whole column is removed ({ordinal(cl.index(li) + 1)} column of the crop): " + "; ".join(
            parts
        )


def k_head_added(ann: Annotation, rng: random.Random) -> Iterator[Mutation]:
    staves = {s.name: s.clef for s in ann.staves}
    found = [
        (li, staff, ui)
        for li, staff, ui, u in units(ann)
        if not any(h.again for h in u.heads) and staff in staves
    ]
    for li, staff, ui in shuffled(found, rng):
        for side in shuffled([1, -1], rng):
            a = copy.deepcopy(ann)
            col = a.lines[li]
            u = col.parts[staff][ui]
            edge = max(h.step for h in u.heads) if side > 0 else min(h.step for h in u.heads)
            new = edge + 2 * side
            if new in part_steps(col, staff):
                continue
            nh = from_step(new)
            u.heads.append(nh)
            u.heads.sort(key=lambda x: x.step)
            pos = "above" if side > 0 else "below"
            yield a, (
                f"{where(ann, li, staff)}: an extra {head_name(nh)} ({head_code(nh)}) is added a third {pos} "
                f"{unit_desc(ann.lines[li].parts[staff][ui])}"
            )


def k_figure(ann: Annotation, rng: random.Random) -> Iterator[Mutation]:
    swap = {4: 2, 2: 4}
    found = [
        (li, staff, ui) for li, staff, ui, u in units(ann) if u.grupo is None and u.figure in swap
    ]
    for li, staff, ui in shuffled(found, rng):
        a = copy.deepcopy(ann)
        u = a.lines[li].parts[staff][ui]
        old = u.figure
        u.figure = swap[old]
        yield a, (
            f"{where(ann, li, staff)}: {unit_desc(ann.lines[li].parts[staff][ui])} is now a "
            f"{FIGURE[u.figure]} (it was a {FIGURE[old]})"
        )


def k_puntillo(ann: Annotation, rng: random.Random) -> Iterator[Mutation]:
    found = [
        (li, staff, ui) for li, staff, ui, u in units(ann) if not any(h.again for h in u.heads)
    ]
    for li, staff, ui in shuffled(found, rng):
        a = copy.deepcopy(ann)
        u = a.lines[li].parts[staff][ui]
        before = unit_desc(ann.lines[li].parts[staff][ui])
        if u.dots:
            u.dots -= 1
            yield a, f"{where(ann, li, staff)}: {before} loses its puntillo"
        else:
            u.dots = 1
            yield a, f"{where(ann, li, staff)}: {before} gets a puntillo"


def k_beam_counts(ann: Annotation, rng: random.Random) -> Iterator[Mutation]:
    """A sub-grupo break added or removed, or a short línea gruesa moved to the other side of its stem."""
    counts = effective_counts(ann)
    cl = col_lines(ann)
    found = []
    for gid, positions in grupo_positions(ann).items():
        n = [BEAMS.get(p.units[0][1].figure, 0) for p in positions]
        c = [counts[id(p.units[0][1])] for p in positions]
        for k in range(len(positions) - 1):
            joined = min(c[k][1], c[k + 1][0])
            # a break: one línea gruesa fewer across k|k+1, each side keeps its figure through its other side
            if joined >= 2 and c[k][0] >= n[k] and c[k + 1][1] >= n[k + 1]:
                found.append(("break", gid, k))
            # a break removed: the two sides can join one more línea gruesa
            if joined < min(n[k], n[k + 1]) and joined >= 1:
                found.append(("join", gid, k))
        for k in range(1, len(positions) - 1):
            lc, rc = c[k]
            if (
                lc != rc
                and min(lc, rc) >= 1
                and max(lc, rc) > max(c[k - 1][1] if lc > rc else 0, c[k + 1][0] if rc > lc else 0)
            ):
                found.append(("flip", gid, k))
    for what, gid, k in shuffled(found, rng):
        a = copy.deepcopy(ann)
        positions = grupo_positions(a)[gid]
        acounts = effective_counts(a)
        c = [acounts[id(p.units[0][1])] for p in positions]
        staff = positions[k].units[0][0]
        li = cl[positions[k].column]
        note = f"{ordinal(k + 1)} and {ordinal(k + 2)} notes"
        desc = grupo_desc(ann, gid)
        if what == "break":
            j = min(c[k][1], c[k + 1][0]) - 1
            set_counts(a, gid, k, right=j)
            set_counts(a, gid, k + 1, left=j)
            yield a, (
                f"{desc}: between its {note} only {j} línea{'s' if j > 1 else ''} gruesa{'s' if j > 1 else ''} "
                f"now join{'' if j > 1 else 's'} the stems (it was {j + 1}): the grupo is broken into sub-grupos there"
            )
        elif what == "join":
            n0 = BEAMS[positions[k].units[0][1].figure]
            n1 = BEAMS[positions[k + 1].units[0][1].figure]
            j = min(n0, n1)
            old = min(c[k][1], c[k + 1][0])
            set_counts(a, gid, k, right=max(c[k][1], j))
            set_counts(a, gid, k + 1, left=max(c[k + 1][0], j))
            yield a, (
                f"{desc}: between its {note} {j} líneas gruesas now join the stems (it was {old}): the break of "
                "the sub-grupos there is removed"
            )
        else:
            lc, rc = c[k]
            set_counts(a, gid, k, left=rc, right=lc)
            old_side, new_side = ("left", "right") if lc > rc else ("right", "left")
            yield a, (
                f"{desc}: the short línea gruesa of its {ordinal(k + 1)} note ({where(ann, li, staff)}) now points "
                f"to the {new_side} (it pointed to the {old_side})"
            )


def k_grupo_cut(ann: Annotation, rng: random.Random) -> Iterator[Mutation]:
    found = []
    for gid, positions in grupo_positions(ann).items():
        for k in range(2, len(positions) - 1):
            found.append((gid, k))
    found = shuffled(found, rng)
    # cuts near the middle of their grupo first
    found.sort(key=lambda gk: abs(gk[1] - len(grupo_positions(ann)[gk[0]]) / 2))
    new_id = 1 + max((u.grupo or 0) for _, _, _, u in units(ann))
    for gid, k in found:
        a = copy.deepcopy(ann)
        positions = grupo_positions(a)[gid]
        for p in positions[:k]:
            for _, u in p.units:
                if u.counts is not None and p is positions[k - 1]:
                    u.counts = (u.counts[0], 0)
        for p in positions[k:]:
            for _, u in p.units:
                u.grupo = new_id
                if u.counts is not None and p is positions[k]:
                    u.counts = (0, u.counts[1])
        yield a, f"{grupo_desc(ann, gid)} is cut in two: its first {k} notes and its last {len(positions) - k} notes are two grupos"


def k_stem_flip(ann: Annotation, rng: random.Random) -> Iterator[Mutation]:
    found = []
    for gid, positions in grupo_positions(ann).items():
        alone = all(len(ann.columns[p.column].parts[s]) == 1 for p in positions for s, _ in p.units)
        if alone:
            found.append(gid)
    for gid in shuffled(found, rng):
        a = copy.deepcopy(ann)
        sides = set()
        for p in grupo_positions(a)[gid]:
            for _, u in p.units:
                sides.add(u.stem)
                u.stem = {"up": "dn", "dn": "up"}.get(u.stem or "", u.stem)
        old = "/".join(sorted(s for s in sides if s))
        new = "/".join(sorted({"up": "dn", "dn": "up"}[s] for s in sides if s))
        word = {"up": "up", "dn": "down"}
        yield a, (
            f"{grupo_desc(ann, gid)}: every stem is flipped to the other side (stems {word.get(new, new)}, "
            f"línea gruesa {'below' if new == 'dn' else 'above'} the heads; it was {word.get(old, old)})"
        )


def k_out_of_grupo(ann: Annotation, rng: random.Random) -> Iterator[Mutation]:
    cl = col_lines(ann)
    found = []
    for gid, positions in grupo_positions(ann).items():
        if len(positions) < 3:
            continue
        for k, nb in ((0, 1), (len(positions) - 1, len(positions) - 2)):
            p = positions[k]
            if len(p.units) != 1 or p.units[0][1].figure not in (8, 16):
                continue
            if p.units[0][1].counts is not None or any(
                u.counts is not None for _, u in positions[nb].units
            ):
                continue
            if any(h.again for h in p.units[0][1].heads):
                continue
            found.append((gid, k))
    for gid, k in shuffled(found, rng):
        a = copy.deepcopy(ann)
        p = grupo_positions(a)[gid][k]
        staff, u = p.units[0]
        u.grupo = None
        u.counts = None
        li = cl[p.column]
        gancho = "a gancho" if u.figure == 8 else "two ganchos"
        first = "first" if k == 0 else "last"
        yield a, (
            f"{where(ann, li, staff)}: {unit_desc(u)}, the {first} note of {grupo_desc(ann, gid)}, is taken out of "
            f"it: it is now a single {FIGURE[u.figure]} with {gancho}"
        )


def k_grace(ann: Annotation, rng: random.Random) -> Iterator[Mutation]:
    found = []
    gr_grupos = set()
    for li, staff, ui, u in units(ann):
        if u.size in ("gr", "gr/"):
            if u.grupo is None:
                found.append(("normal", li, staff, ui))
            elif u.grupo not in gr_grupos:
                gr_grupos.add(u.grupo)
                found.append(("normal-grupo", li, staff, ui))
        elif (
            u.size is None
            and u.grupo is None
            and u.stem is not None
            and u.figure in (4, 8, 16)
            and len(ann.lines[li].parts) == 1
            and len(ann.lines[li].parts[staff]) == 1
        ):
            found.append(("grace", li, staff, ui))
    for what, li, staff, ui in shuffled(found, rng):
        a = copy.deepcopy(ann)
        u = a.lines[li].parts[staff][ui]
        before = unit_desc(ann.lines[li].parts[staff][ui])
        if what == "normal":
            u.size = None
            yield a, f"{where(ann, li, staff)}: {before}, a nota de adorno, is now a normal-sized note"
        elif what == "normal-grupo":
            gid = u.grupo
            for p in grupo_positions(a)[gid]:
                for _, v in p.units:
                    v.size = None
            yield a, (
                f"{grupo_desc(ann, gid)}: its notas de adorno (small notes) are now normal-sized notes"
            )
        else:
            u.size = "gr"
            yield a, f"{where(ann, li, staff)}: {before} is now a nota de adorno (a small note)"


def k_bar_removed(ann: Annotation, rng: random.Random) -> Iterator[Mutation]:
    found = []
    for li, line in enumerate(ann.lines):
        if isinstance(line, Mark) and line.kind == "bar":
            if any(isinstance(x, Column) for x in ann.lines[li + 1 :]):
                found.append(li)
    for li in shuffled(found, rng):
        a = copy.deepcopy(ann)
        del a.lines[li]
        compas = _compas(ann, li)
        kind = f" ({ann.lines[li].value})" if ann.lines[li].value else ""
        yield a, (
            f"the bar line{kind} between compás {compas} and compás {compas + 1} of the crop is removed "
            f"(the two compases are drawn as one)"
        )


def k_octava_moved(ann: Annotation, rng: random.Random) -> Iterator[Mutation]:
    found = []
    for li, line in enumerate(ann.lines):
        if isinstance(line, Mark) and line.kind in OCTAVA_KINDS and line.staff:
            found += [(li, +1), (li, -1)]
    for li, d in shuffled(found, rng):
        mark = ann.lines[li]
        staff = mark.staff
        # the next (or previous) column of that pentagrama, and no other octava mark of it in between
        j = li + d
        while 0 <= j < len(ann.lines):
            x = ann.lines[j]
            if isinstance(x, Mark) and x.kind in OCTAVA_KINDS and x.staff == staff:
                j = -1
                break
            if isinstance(x, Column) and staff in x.parts:
                break
            j += d
        if not 0 <= j < len(ann.lines):
            continue
        a = copy.deepcopy(ann)
        m = a.lines.pop(li)
        if d > 0:
            a.lines.insert(j, m)  # after the column (that moved to j - 1)
        else:
            a.lines.insert(j, m)  # before the column
        new_li = a.lines.index(m)
        # the column the line now starts at or ends after
        if mark.value == "start":
            old_c = next(
                k
                for k in range(li, len(ann.lines))
                if isinstance(ann.lines[k], Column) and staff in ann.lines[k].parts
            )
            new_c = next(
                k
                for k in range(new_li, len(a.lines))
                if isinstance(a.lines[k], Column) and staff in a.lines[k].parts
            )
            text = (
                f"{STAFF.get(staff, staff)}: the {mark.kind} line now starts one column {'later' if d > 0 else 'earlier'}, at its "
                f"{ordinal(staff_column(a, new_c, staff))} column (it started at its {ordinal(staff_column(ann, old_c, staff))})"
            )
        else:
            old_c = max(
                k
                for k in range(li)
                if isinstance(ann.lines[k], Column) and staff in ann.lines[k].parts
            )
            new_c = max(
                k
                for k in range(new_li)
                if isinstance(a.lines[k], Column) and staff in a.lines[k].parts
            )
            text = (
                f"{STAFF.get(staff, staff)}: the {mark.kind} line now ends one column {'later' if d > 0 else 'earlier'}, after its "
                f"{ordinal(staff_column(a, new_c, staff))} column (it ended after its {ordinal(staff_column(ann, old_c, staff))})"
            )
        yield a, text


def k_clef_removed(ann: Annotation, rng: random.Random) -> Iterator[Mutation]:
    clefs = {s.name: s.clef for s in ann.staves}
    found = []
    for li, line in enumerate(ann.lines):
        if isinstance(line, Mark) and line.kind == "clef" and line.staff:
            if line.value != clefs.get(line.staff) and any(
                isinstance(x, Column) and line.staff in x.parts for x in ann.lines[li + 1 :]
            ):
                found.append((li, clefs.get(line.staff)))
            clefs[line.staff] = line.value
    for li, before in shuffled(found, rng):
        mark = ann.lines[li]
        a = copy.deepcopy(ann)
        del a.lines[li]
        nxt = next(
            k
            for k in range(li, len(ann.lines))
            if isinstance(ann.lines[k], Column) and mark.staff in ann.lines[k].parts
        )
        yield a, (
            f"{STAFF.get(mark.staff, mark.staff)}: the change to {CLEF.get(mark.value, mark.value)} before its "
            f"{ordinal(staff_column(ann, nxt, mark.staff))} column is removed; the notes after it keep their names, so "
            f"the drawing reads them in {CLEF.get(before, before)} and they stand at other places on the pentagrama "
            "(far below or above it)"
        )


KINDS: dict[str, Callable[[Annotation, random.Random], Iterator[Mutation]]] = {
    "head-step": k_step,
    "head-third": k_third,
    "chord-head-removed": k_head_removed,
    "column-removed": k_column_removed,
    "chord-head-added": k_head_added,
    "figure": k_figure,
    "puntillo": k_puntillo,
    "beam-counts": k_beam_counts,
    "grupo-cut": k_grupo_cut,
    "stem-flip": k_stem_flip,
    "out-of-grupo": k_out_of_grupo,
    "grace": k_grace,
    "bar-removed": k_bar_removed,
    "octava-moved": k_octava_moved,
    "clef-removed": k_clef_removed,
}


# ---------------------------------------------------------------------------------------------------- plant


def errors(text: str) -> list[str]:
    try:
        ann = parse(text)
    except Exception as exc:
        return [f"parse: {exc}"]
    return [str(p) for p in validate(ann) if p.level == "error"]


def first_valid(crop_id: str, truth: str, kind: str) -> tuple[str, str] | None:
    """The first candidate of ``kind`` (in the order of its seeded generator) that validates and does not agree."""
    ann = parse(truth)
    rng = random.Random(f"{crop_id}|{kind}")
    for mutated, sentence in KINDS[kind](ann, rng):
        text = write(mutated)
        if text == write(ann) or errors(text) or agree(truth, text):
            continue
        return text, sentence
    return None


def plant_cases(
    crops: list[tuple[str, str]], per_crop: int = 2, kinds: list[str] | None = None
) -> list[dict]:
    """The planted cases of ``crops`` [(crop id, truth text)], ``per_crop`` each (fewer when a crop allows fewer
    kinds). Each round gives every crop, in order, the kind it allows that was used least so far; ties go to the
    kind that the fewest crops allow, then to the order of ``KINDS``."""
    kinds = kinds or list(KINDS)
    options: dict[str, dict[str, tuple[str, str]]] = {}
    for cid, truth in crops:
        options[cid] = {}
        for kind in kinds:
            found = first_valid(cid, truth, kind)
            if found:
                options[cid][kind] = found
    allowed = {k: sum(k in options[c] for c, _ in crops) for k in kinds}
    used = {k: 0 for k in kinds}
    picked: dict[str, list[str]] = {cid: [] for cid, _ in crops}
    for _ in range(per_crop):
        for cid, _ in crops:
            free = [k for k in options[cid] if k not in picked[cid]]
            if not free:
                continue
            kind = min(free, key=lambda k: (used[k], allowed[k], kinds.index(k)))
            picked[cid].append(kind)
            used[kind] += 1
    cases = []
    for cid, _ in crops:
        for i, kind in enumerate(picked[cid], 1):
            text, sentence = options[cid][kind]
            cases.append(
                {
                    "id": f"{cid}__m{i}",
                    "crop": cid,
                    "kind": kind,
                    "sentence": sentence,
                    "text": text,
                }
            )
    return cases


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def dataset_truths(dataset: Path) -> list[tuple[str, str]]:
    out = []
    for crop in sorted(read_jsonl(dataset / "crops.jsonl"), key=lambda c: c["id"]):
        ann = dataset / "ann" / f"{crop['id']}.ann"
        if ann.exists():
            out.append((crop["id"], ann.read_text(encoding="utf-8")))
    return out


def sha(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]


def cmd_plant(args: argparse.Namespace) -> int:
    crops = dataset_truths(args.dataset)
    cases = plant_cases(crops, args.per_crop)
    plan = {
        "dataset": str(args.dataset),
        "per_crop": args.per_crop,
        "truths": {cid: sha(text) for cid, text in crops},
        "cases": cases,
    }
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "plan.json").write_text(
        json.dumps(plan, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    per_kind: dict[str, int] = {}
    for c in cases:
        per_kind[c["kind"]] = per_kind.get(c["kind"], 0) + 1
    short = [cid for cid, _ in crops if sum(c["crop"] == cid for c in cases) < args.per_crop]
    print(f"{len(crops)} crops, {len(cases)} planted cases -> {args.out / 'plan.json'}")
    for k in KINDS:
        print(f"  {k:20} {per_kind.get(k, 0)}")
    if short:
        print(f"crops with fewer than {args.per_crop} cases: {short}")
    return 0


# ---------------------------------------------------------------------------------------------------- draw


def cmd_draw(args: argparse.Namespace) -> int:
    from aitu_ocr.drawing import draw, pair

    out: Path = args.out
    plan = json.loads((out / "plan.json").read_text(encoding="utf-8"))
    crops = {c["id"]: c for c in read_jsonl(args.dataset / "crops.jsonl")}
    truths = dict(dataset_truths(args.dataset))
    for d in ("pairs", "blind"):
        shutil.rmtree(out / d, ignore_errors=True)
        (out / d).mkdir(parents=True)
    changed = [cid for cid, h in plan["truths"].items() if cid in truths and sha(truths[cid]) != h]
    if changed:
        print(f"warning: the truth changed since plant for {changed}: run plant again")
    rows: list[dict] = []  # {"pair": path, "crop": id, "answer": "ok" | case}
    skipped: list[str] = []
    ok_svg: dict[str, str] = {}
    for cid in sorted(plan["truths"]):
        image = args.images / crops[cid]["image"]
        d = draw(truths[cid])
        if d.error or not image.exists():
            skipped.append(f"{cid}__ok: {d.error or 'no image'}")
            continue
        ok_svg[cid] = d.svg
        path = out / "pairs" / f"{cid}__ok.pair.png"
        path.write_bytes(pair(image, d.svg))
        rows.append({"pair": path, "crop": cid, "answer": "ok"})
    for case in plan["cases"]:
        cid = case["crop"]
        if cid not in ok_svg:
            skipped.append(f"{case['id']}: the right annotation did not draw")
            continue
        d = draw(case["text"])
        if d.error:
            skipped.append(f"{case['id']}: {d.error}")
            continue
        if d.svg == ok_svg[cid]:
            skipped.append(f"{case['id']}: drawn the same as the right annotation ({case['kind']})")
            continue
        path = out / "pairs" / f"{case['id']}.pair.png"
        path.write_bytes(pair(args.images / crops[cid]["image"], d.svg))
        rows.append({"pair": path, "crop": cid, "answer": case})
    random.Random(SHUFFLE_SEED).shuffle(rows)
    with (
        open(out / "cases.jsonl", "w", encoding="utf-8") as fc,
        open(out / "answers.jsonl", "w", encoding="utf-8") as fa,
    ):
        for i, row in enumerate(rows, 1):
            nid = f"pair-{i:03d}"
            blind = out / "blind" / f"{nid}.png"
            shutil.copyfile(row["pair"], blind)
            fc.write(
                json.dumps(
                    {"id": nid, "image": str(blind), "crop": row["crop"]}, ensure_ascii=False
                )
                + "\n"
            )
            ans = row["answer"]
            if ans == "ok":
                a = {"id": nid, "crop": row["crop"], "answer": "ok"}
            else:
                a = {
                    "id": nid,
                    "crop": row["crop"],
                    "answer": ans["id"],
                    "kind": ans["kind"],
                    "sentence": ans["sentence"],
                }
            a["pair"] = str(row["pair"])
            fa.write(json.dumps(a, ensure_ascii=False) + "\n")
    n_ok = sum(r["answer"] == "ok" for r in rows)
    print(
        f"{len(rows)} pairs ({n_ok} right, {len(rows) - n_ok} planted) -> {out / 'cases.jsonl'}, {out / 'answers.jsonl'}"
    )
    for s in skipped:
        print(f"skipped {s}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plant", help="write plan.json: the planted errors")
    p.add_argument("--dataset", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--per-crop", type=int, default=2)
    d = sub.add_parser(
        "draw", help="draw the pairs of plan.json, write cases.jsonl and answers.jsonl"
    )
    d.add_argument("--dataset", type=Path, required=True)
    d.add_argument("--images", type=Path, required=True)
    d.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    return cmd_plant(args) if args.cmd == "plant" else cmd_draw(args)


if __name__ == "__main__":
    sys.exit(main())
