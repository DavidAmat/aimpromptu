"""Mutations of an annotation: a valid annotation that differs from the input (08 Phase 4, task 4.4, agent G3).

    from aitu_ocr.synth import mutate
    mutate.mutations(ann_text)            # the names of the mutations that apply to it
    text = mutate.mutate(ann_text, rng)   # one to a few of them, at random (`only=[name]` for one kind)

Every mutation works on the model (`aitu_ocr.annotation`) and keeps the rules of the format: signs as printed (a moved
head keeps its sign), heads from low to high, the counts of a grupo agree with its figures, `=` heads keep their twin, a
`~` keeps its head at the same height in the compás before. A result is kept only when `validate` finds no error and no
warning of a kind the input did not have. A clef in the context or a clef change keeps the places of the heads (the
picture keeps its shapes; the letters change). The output is `write(...)`: short counts, the order of the writer.
"""

from __future__ import annotations

import copy

from aitu_ocr.annotation import Annotation, Column, Head, Mark, Staff, Unit, parse, validate, write
from aitu_ocr.annotation.model import BEAMS, LETTERS
from aitu_ocr.annotation.normal import effective_counts, grupo_positions
from aitu_ocr.annotation.places import BOTTOM_LINE, place

MAX_PLACE, MIN_PLACE = 18, -10  # 5 ledger lines above and below (outside the línea)
INNER_MAX, INNER_MIN = 15, -7  # between two pentagramas: hanging under the 3rd ledger line at most (farther, the head
# reaches the other pentagrama and the check cannot place it)


def _limits(ann, staff: str) -> tuple[int, int]:
    names = ann.staff_names
    i = names.index(staff)
    return (MIN_PLACE if i == len(names) - 1 else INNER_MIN), (MAX_PLACE if i == 0 else INNER_MAX)
SIGNS = ["#", "b", "n", "x", "bb"]
KEYS = ["0"] + [f"{i}{s}" for s in "#b" for i in range(1, 8)]
KEY_WEIGHTS = [4] + [6 - min(i, 5) for i in range(1, 8)] * 2
FIGURE_OF = {1: 8, 2: 16, 3: 32, 4: 64}


# ------------------------------------------------------------------------------------------------------------ helpers


def _bottom(clef: str) -> int:
    letter, octave = BOTTOM_LINE[clef]
    return octave * 7 + LETTERS.index(letter)


def _set_step(h: Head, step: int) -> None:
    h.letter = LETTERS[step % 7]
    h.octave = step // 7


def _units(ann: Annotation):
    """(line index, column, part, unit index, unit) of every unit."""
    for li, x in enumerate(ann.lines):
        if isinstance(x, Column):
            for part, us in x.parts.items():
                for ui, u in enumerate(us):
                    yield li, x, part, ui, u


def _clefs_at(ann: Annotation) -> dict[int, dict[str, str]]:
    clefs = {s.name: s.clef for s in ann.staves}
    out = {}
    for i, x in enumerate(ann.lines):
        if isinstance(x, Mark) and x.kind == "clef" and x.value:
            clefs[x.staff] = x.value
        out[i] = dict(clefs)
    return out


def _first_col(ann: Annotation) -> int | None:
    return next((i for i, x in enumerate(ann.lines) if isinstance(x, Column)), None)


def _first_of_line(ann: Annotation) -> bool:
    fc = _first_col(ann)
    if fc is None:
        return False
    lead = {m.staff for m in ann.lines[:fc] if isinstance(m, Mark) and m.kind == "clef"}
    return lead == set(ann.staff_names)


def _place_of(h: Head, clef: str) -> int:
    return place(h, clef)


def _again_steps(col: Column, part: str) -> set[int]:
    return {h.step for u in col.parts.get(part, []) for h in u.heads if h.again}


def _tie_steps(ann: Annotation, part: str) -> set[int]:
    return {h.step for _, _, p, _, u in _units(ann) if p == part for h in u.heads if h.tie}


def _sort_heads(u) -> None:
    u.heads.sort(key=lambda h: h.step)


def _has_again(u) -> bool:
    return any(h.again for h in u.heads)


def _segments(ann: Annotation) -> list[list[int]]:
    """Line indices of the columns of each compás (split at bar marks)."""
    out, cur = [], []
    for i, x in enumerate(ann.lines):
        if isinstance(x, Mark) and x.kind == "bar":
            if cur:
                out.append(cur)
            cur = []
        elif isinstance(x, Column):
            cur.append(i)
    if cur:
        out.append(cur)
    return out


def _next_id(ann: Annotation, attr: str) -> int:
    ids = [getattr(u, attr) if attr == "grupo" else (u.number[0] if u.number else None) for *_, u in _units(ann)]
    return max([i for i in ids if i is not None] + [0]) + 1


def _shared_heads(col: Column, part: str, u) -> set[int]:
    """Steps of the heads of `u` that a later unit of its part repeats with `=` (they must stay as they are)."""
    return {h.step for h in u.heads} & _again_steps(col, part)


# ---------------------------------------------------------------------------------------------------------- mutations


def shift_staff(ann: Annotation, rng) -> bool:
    """Every head of one pentagrama moved by the same number of places (often onto ledger lines)."""
    clefs = _clefs_at(ann)
    by_staff: dict[str, list[int]] = {}
    for li, _, part, _, u in _units(ann):
        for h in u.heads:
            by_staff.setdefault(part, []).append(_place_of(h, clefs[li][part]))
    if not by_staff:
        return False
    staff = list(by_staff)[int(rng.integers(0, len(by_staff)))]
    lo, hi = min(by_staff[staff]), max(by_staff[staff])
    lim_lo, lim_hi = _limits(ann, staff)
    n_min, n_max = lim_lo - lo, lim_hi - hi
    if n_min > n_max:
        return False
    if rng.random() < 0.6:  # towards the ledger lines
        n = int(rng.integers(max(n_min, 10 - hi), n_max + 1)) if rng.random() < 0.5 and max(n_min, 10 - hi) <= n_max \
            else int(rng.integers(n_min, min(n_max, -2 - lo) + 1)) if n_min <= min(n_max, -2 - lo) else 0
    else:
        n = int(rng.integers(max(n_min, -5), min(n_max, 5) + 1))
    if n == 0:
        n = 1 if n_max >= 1 else -1 if n_min <= -1 else 0
    if n == 0:
        return False
    for _, _, part, _, u in _units(ann):
        if part == staff:
            for h in u.heads:
                _set_step(h, h.step + n)
    return True


def nudge_heads(ann: Annotation, rng) -> bool:
    """One to three single heads moved a step up or down where the unit allows it."""
    clefs = _clefs_at(ann)
    cands = []
    for li, col, part, ui, u in _units(ann):
        if _has_again(u):
            continue
        ties = _tie_steps(ann, part)
        shared = _shared_heads(col, part, u)
        for hi, h in enumerate(u.heads):
            if h.tie or h.step in ties or h.step in shared:
                continue
            cands.append((li, part, u, h))
    if not cands:
        return False
    done = 0
    for k in rng.permutation(len(cands))[: int(rng.integers(1, 4))]:
        li, part, u, h = cands[k]
        d = 1 if rng.random() < 0.5 else -1
        new = h.step + d
        p = _place_of(h, clefs[li][part]) + d
        lim_lo, lim_hi = _limits(ann, part)
        if any(g.step == new for g in u.heads) or not lim_lo <= p <= lim_hi:
            continue
        _set_step(h, new)
        _sort_heads(u)
        done += 1
    return done > 0


def _reletter(ann: Annotation, staff: str, start: int, old: str, new: str, *, stop_at_clef=True) -> None:
    """Keep the places of the heads of `staff` from line `start` until its next clef mark, read now with `new`."""
    delta = _bottom(new) - _bottom(old)
    for i in range(start, len(ann.lines)):
        x = ann.lines[i]
        if isinstance(x, Mark):
            if stop_at_clef and x.kind == "clef" and x.staff == staff and i > start:
                return
            continue
        for u in x.parts.get(staff, []):
            for h in u.heads:
                _set_step(h, h.step + delta)


def context_clef(ann: Annotation, rng) -> bool:
    """Another clef at the left edge of one pentagrama (the context, and the clef printed at the start of a línea or
    before the first note); the heads keep their places."""
    fc = _first_col(ann)
    if fc is None:
        return False
    s = ann.staves[int(rng.integers(0, len(ann.staves)))]
    old = _clefs_at(ann)[fc][s.name]
    new = "bass" if old == "treble" else "treble"
    lead = [m for m in ann.lines[:fc] if isinstance(m, Mark) and m.kind == "clef" and m.staff == s.name]
    if lead:
        lead[-1].value = new
    if not lead or _first_of_line(ann):
        s.clef = new
    _reletter(ann, s.name, fc, old, new)
    return True


def clef_change(ann: Annotation, rng) -> bool:
    """A clef change inserted before a column (inside a compás, inside a grupo) or before a bar line; the heads after it
    keep their places."""
    fc = _first_col(ann)
    if fc is None:
        return False
    clefs = _clefs_at(ann)
    staff = ann.staff_names[int(rng.integers(0, len(ann.staff_names)))]
    # places: before a later column that holds the pentagrama, or before a bar line
    spots = [i for i, x in enumerate(ann.lines) if i > fc and (isinstance(x, Column) and staff in x.parts
                                                               or isinstance(x, Mark) and x.kind == "bar")]
    spots = [i for i in spots if not (isinstance(ann.lines[i - 1], Mark) and ann.lines[i - 1].kind == "clef")]
    if not spots:
        return False
    i = spots[int(rng.integers(0, len(spots)))]
    old = clefs[i - 1][staff]
    new = "bass" if old == "treble" else "treble"
    # a `~` after it would no longer meet its head at the same height
    for x in ann.lines[i:]:
        if isinstance(x, Mark) and x.kind == "clef" and x.staff == staff:
            break
        if isinstance(x, Column) and any(h.tie for u in x.parts.get(staff, []) for h in u.heads):
            return False
    ann.lines.insert(i, Mark("clef", staff, new))
    _reletter(ann, staff, i, old, new)
    return True


def _pick_key(rng, other: str) -> str:
    w = [wt for k, wt in zip(KEYS, KEY_WEIGHTS) if k != other]
    ks = [k for k in KEYS if k != other]
    p = [x / sum(w) for x in w]
    return ks[int(rng.choice(len(ks), p=p))]


def context_key(ann: Annotation, rng) -> bool:
    """Another armadura in the context (and the armadura printed at the start of a línea)."""
    new = _pick_key(rng, ann.key)
    fc = _first_col(ann)
    if fc is None:
        return False
    if _first_of_line(ann):
        lead = [i for i, m in enumerate(ann.lines[:fc]) if isinstance(m, Mark) and m.kind == "key"]
        if lead:
            if new == "0":
                del ann.lines[lead[-1]]
            else:
                ann.lines[lead[-1]].value = new
        elif new != "0":
            ann.lines.insert(fc, Mark("key", None, new))
    ann.key = new
    return True


def key_mark(ann: Annotation, rng) -> bool:
    """An armadura change: after a bar line (often a double one), or inside a compás before a column."""
    fc = _first_col(ann)
    if fc is None:
        return False
    if not _first_of_line(ann) and rng.random() < 0.25 and not any(
            isinstance(x, Mark) and x.kind == "key" for x in ann.lines[:fc + 1]):
        # the change is printed at the start of the crop: the context keeps the old armadura and the crop starts with
        # the `key` mark (format section 7)
        new = _pick_key(rng, ann.key)
        ann.lines.insert(fc, Mark("key", None, new))
        return True
    bars = [i for i, x in enumerate(ann.lines) if isinstance(x, Mark) and x.kind == "bar" and i > fc
            and any(isinstance(y, Column) for y in ann.lines[i + 1:])]
    if bars and rng.random() < 0.8:
        i = bars[int(rng.integers(0, len(bars)))]
        at = i + 1
        if rng.random() < 0.5:
            ann.lines[i].value = "double"
    else:
        cols = [i for i, x in enumerate(ann.lines) if isinstance(x, Column) and i > fc
                and not all(u.size in ("gr", "gr/") for us in x.parts.values() for u in us)]
        if not cols:
            return False
        at = cols[int(rng.integers(0, len(cols)))]
    if any(isinstance(ann.lines[j], Mark) and ann.lines[j].kind == "key" for j in (at - 1, at) if j < len(ann.lines)):
        return False
    key = ann.key
    for x in ann.lines[:at]:
        if isinstance(x, Mark) and x.kind == "key":
            key = x.value
    new = _pick_key(rng, key)
    if new == "0" and not (isinstance(ann.lines[at - 1], Mark) and ann.lines[at - 1].kind == "bar"):
        return False  # inside a compás the converter draws no naturals for `key 0`
    ann.lines.insert(at, Mark("key", None, new))
    return True


def signs(ann: Annotation, rng) -> bool:
    """Printed signs added, removed or changed on one to four heads (all five kinds)."""
    heads = [h for *_, u in _units(ann) for h in u.heads if not h.again]
    if not heads:
        return False
    for k in rng.permutation(len(heads))[: int(rng.integers(1, 5))]:
        h = heads[k]
        if h.sign is None or rng.random() < 0.5:
            h.sign = SIGNS[int(rng.choice(5, p=[0.3, 0.3, 0.25, 0.08, 0.07]))] if h.sign is None else \
                [s for s in SIGNS if s != h.sign][int(rng.integers(0, 4))]
        else:
            h.sign = None
    return True


def _figure_ok_units(ann: Annotation):
    for li, col, part, ui, u in _units(ann):
        if u.grupo is None and not _has_again(u) and not _shared_heads(col, part, u):
            yield li, col, part, ui, u


def figures(ann: Annotation, rng) -> bool:
    """The figure of one to three units outside grupos changed (redonda to semifusa)."""
    us = list(_figure_ok_units(ann))
    if not us:
        return False
    done = 0
    for k in rng.permutation(len(us))[: int(rng.integers(1, 4))]:
        *_, u = us[k]
        if u.size in ("gr", "gr/"):
            choices = [8, 16, 32]
        else:
            choices = [1, 2, 4, 8, 16, 32, 64]
        choices = [f for f in choices if f != u.figure]
        p = [{1: 1, 2: 2, 4: 3, 8: 3, 16: 2, 32: 1, 64: 0.5}[f] for f in choices]
        f = choices[int(rng.choice(len(choices), p=[x / sum(p) for x in p]))]
        u.figure = f
        if f == 1:
            u.stem = None
        done += 1
    return done > 0


def dots(ann: Annotation, rng) -> bool:
    """Puntillos added to or removed from one to three units."""
    us = [x for x in _units(ann) if x[4].size not in ("gr", "gr/") and not _has_again(x[4])
          and not _shared_heads(x[1], x[2], x[4])]
    if not us:
        return False
    for k in rng.permutation(len(us))[: int(rng.integers(1, 4))]:
        u = us[k][4]
        if u.dots:
            u.dots = 0 if rng.random() < 0.7 else u.dots - 1
        else:
            u.dots = 1 if rng.random() < 0.9 else 2
    return True


def _recount(positions, figures_n: list[int], joins: list[int], stubs: dict[int, str], first_left: int,
             last_right: int) -> None:
    """Explicit counts for the stems of one grupo from the joins between them (and the stub side of a stem whose
    líneas gruesas are not all joined)."""
    n = len(positions)
    for k, pos in enumerate(positions):
        left = joins[k - 1] if k > 0 else first_left
        right = joins[k] if k < n - 1 else last_right
        need = figures_n[k]
        if max(left, right) < need:
            side = stubs.get(k) or ("right" if k == 0 else "left" if k == n - 1 else "left")
            if side == "left":
                left = need
            else:
                right = need
        for _, u in pos.units:
            u.counts = (left, right)


def _grupo_state(ann: Annotation, gid: int):
    positions = grupo_positions(ann)[gid]
    counts = effective_counts(ann)
    cs = [counts[id(p.units[0][1])] for p in positions]
    joins = [min(cs[k][1], cs[k + 1][0]) for k in range(len(cs) - 1)]
    return positions, cs, joins


def regroup(ann: Annotation, rng) -> bool:
    """The units of a grupo regrouped: sub-grupos (3 + 3, 2 + 2 + 2, 4 + 4), a short línea gruesa on one note, or the
    grupo cut in two."""
    gids = list(grupo_positions(ann))
    if not gids:
        return False
    gid = gids[int(rng.integers(0, len(gids)))]
    positions, cs, joins = _grupo_state(ann, gid)
    n = len(positions)
    figs = [BEAMS[p.units[0][1].figure] for p in positions]
    first_left, last_right = cs[0][0], cs[-1][1]
    op = rng.choice(["sub", "short", "cut"])
    if op == "sub":
        if n < 4 or min(figs) < 2:
            return False
        size = int(rng.choice([2, 3, 4]))
        if n <= size:
            return False
        new = list(joins)
        for k in range(size - 1, n - 1, size):
            new[k] = int(rng.integers(1, min(figs[k], figs[k + 1])))
        if new == joins:
            return False
        _recount(positions, figs, new, {}, first_left, last_right)
        return True
    if op == "short":
        k = int(rng.integers(0, n))
        if figs[k] >= 4:
            return False
        figs = list(figs)
        figs[k] += 1  # the joins stay: the new línea gruesa is a short one
        side = "right" if k == 0 else "left" if k == n - 1 else str(rng.choice(["left", "right"]))
        for _, u in positions[k].units:
            u.figure = FIGURE_OF[figs[k]]
        _recount(positions, figs, list(joins), {k: side}, first_left, last_right)
        return True
    # cut
    if n < 2:
        return False
    k = int(rng.integers(1, n))
    left_part, right_part = positions[:k], positions[k:]
    new_id = _next_id(ann, "grupo")
    if (len(left_part) == 1 and first_left > 0) or (len(right_part) == 1 and last_right > 0):
        return False
    for part_pos, fl, lr, gid_new in ((left_part, first_left, 0, gid), (right_part, 0, last_right, new_id)):
        idx = [positions.index(p) for p in part_pos]
        if len(part_pos) == 1:
            for _, u in part_pos[0].units:
                u.grupo = None
                u.counts = None
            continue
        pj = [joins[i] for i in idx[:-1]]
        pf = [figs[i] for i in idx]
        for p in part_pos:
            for _, u in p.units:
                u.grupo = gid_new
        _recount(part_pos, pf, pj, {}, fl, lr)
    return True


def flip_stems(ann: Annotation, rng) -> bool:
    """The stem side of every unit of one grupo flipped (only where the grupo is the only unit of its part)."""
    cands = []
    for gid, positions in grupo_positions(ann).items():
        ok = True
        for p in positions:
            col = ann.columns[p.column]
            for staff, u in p.units:
                if len(col.parts[staff]) != 1 or _has_again(u):
                    ok = False
        if ok:
            cands.append(positions)
    if not cands:
        return False
    for p in cands[int(rng.integers(0, len(cands)))]:
        for _, u in p.units:
            u.stem = "dn" if u.stem == "up" else "up"
    return True


def small(ann: Annotation, rng) -> bool:
    """`gr` and `gr/` switched on a nota de adorno, or `sm` put on (taken off) every unit of one pentagrama in one
    compás (whole grupos)."""
    graces = [u for *_, u in _units(ann) if u.size in ("gr", "gr/") and u.grupo is None]
    if graces and rng.random() < 0.5:
        u = graces[int(rng.integers(0, len(graces)))]
        u.size = "gr/" if u.size == "gr" else "gr"
        return True
    segs = _segments(ann)
    if not segs:
        return False
    seg = segs[int(rng.integers(0, len(segs)))]
    staff = ann.staff_names[int(rng.integers(0, len(ann.staff_names)))]
    chosen = [u for li in seg for u in ann.lines[li].parts.get(staff, []) if u.size not in ("gr", "gr/")]
    if not chosen:
        return False
    gids = {u.grupo for u in chosen if u.grupo is not None}
    for gid in gids:
        for p in grupo_positions(ann)[gid]:
            for _, u in p.units:
                if u not in chosen:
                    chosen.append(u)
    if any(u.size in ("gr", "gr/") for u in chosen):
        return False
    on = not all(u.size == "sm" for u in chosen)
    for u in chosen:
        u.size = "sm" if on else None
    return True


def chord_head(ann: Annotation, rng) -> bool:
    """A head added to a unit (a third, a fifth, an octave, or a second beside a head), or one head removed from a
    chord."""
    clefs = _clefs_at(ann)
    us = [x for x in _units(ann) if not _has_again(x[4]) and not _shared_heads(x[1], x[2], x[4])]
    if not us:
        return False
    li, col, part, ui, u = us[int(rng.integers(0, len(us)))]
    ties = _tie_steps(ann, part)
    removable = [h for h in u.heads if not h.tie and h.step not in ties]
    if len(u.heads) >= 2 and removable and rng.random() < 0.35:
        u.heads.remove(removable[int(rng.integers(0, len(removable)))])
        return True
    clef = clefs[li][part]
    steps = {h.step for h in u.heads}
    top, bot = max(steps), min(steps)
    d = int(rng.choice([1, 2, 2, 3, 4, 4, 5, 7]))
    new = top + d if rng.random() < 0.6 else bot - d
    p = new - _bottom(clef)
    lim_lo, lim_hi = _limits(ann, part)
    if new in steps or not lim_lo <= p <= lim_hi:
        return False
    h = Head(LETTERS[new % 7], new // 7)
    if rng.random() < 0.25:
        h.sign = SIGNS[int(rng.integers(0, 3))]
    u.heads.append(h)
    _sort_heads(u)
    return True


def barlines(ann: Annotation, rng) -> bool:
    """The kind of one or more bar lines changed (normal, double, final, the repeat kinds)."""
    fc = _first_col(ann)
    bars = [i for i, x in enumerate(ann.lines) if isinstance(x, Mark) and x.kind == "bar"]
    if not bars or fc is None:
        return False
    changed = False
    last = bars[-1]
    for i in bars:
        if not (rng.random() < 0.6 or i == bars[int(rng.integers(0, len(bars)))]):
            continue
        if i < fc:
            kinds = [None, "double", "repeat-start"]
        elif i == last and not any(isinstance(x, Column) for x in ann.lines[i:]):
            kinds = [None, "double", "final", "repeat-end", "repeat-end", "final"]
        else:
            kinds = [None, None, "double", "repeat-end", "repeat-start", "repeat-both"]
        v = kinds[int(rng.integers(0, len(kinds)))]
        if v != ann.lines[i].value:
            ann.lines[i].value = v
            changed = True
    return changed


def octava(ann: Annotation, rng) -> bool:
    """An octava line added on a pentagrama that has none (start and end, or only one of them), or the octava marks of a
    pentagrama removed."""
    with_oct = {m.staff for m in ann.lines if isinstance(m, Mark) and m.kind in ("8va", "8vb", "15ma", "15mb")}
    if with_oct and rng.random() < 0.4:
        staff = sorted(with_oct)[int(rng.integers(0, len(with_oct)))]
        ann.lines = [x for x in ann.lines if not (isinstance(x, Mark) and x.kind in ("8va", "8vb", "15ma", "15mb")
                                                  and x.staff == staff)]
        return True
    free = [s for s in ann.staff_names if s not in with_oct]
    if not free:
        return False
    staff = free[int(rng.integers(0, len(free)))]
    cols = [i for i, x in enumerate(ann.lines) if isinstance(x, Column) and staff in x.parts]
    if not cols:
        return False
    top = staff == ann.staff_names[0]
    r = rng.random()
    kind = ("8va" if r < 0.7 else "15ma") if top else ("8vb" if r < 0.6 else "15mb" if r < 0.75 else "8va")
    a = int(rng.integers(0, len(cols)))
    b = int(rng.integers(a, len(cols)))
    mode = rng.choice(["both", "both", "both", "start", "end"])
    if mode == "end" and _first_of_line(ann):
        mode = "both"
    if mode in ("both", "end"):
        ann.lines.insert(cols[b] + 1, Mark(kind, staff, "end"))
    if mode in ("both", "start"):
        ann.lines.insert(cols[a], Mark(kind, staff, "start"))
    return True


def trill(ann: Annotation, rng) -> bool:
    """A trino tag added (tr, zz, trzz, with a sign above sometimes; a `zzend` where the wavy line covers later columns
    of its compás) or removed."""
    units = list(_units(ann))
    with_tr = [x for x in units if x[4].trill]
    if with_tr and rng.random() < 0.4:
        li, col, part, ui, u = with_tr[int(rng.integers(0, len(with_tr)))]
        kind = u.trill[0]
        u.trill = None
        if kind in ("zz", "trzz"):
            for j in range(li + 1, len(ann.lines)):
                x = ann.lines[j]
                if isinstance(x, Column) and any(v.trill and v.trill[0] in ("zz", "trzz") for v in x.parts.get(part, [])):
                    break
                if isinstance(x, Mark) and x.kind == "zzend" and x.staff == part:
                    del ann.lines[j]
                    break
        return True
    cands = [x for x in units if not x[4].trill and x[4].size not in ("gr", "gr/")]
    if not cands:
        return False
    li, col, part, ui, u = cands[int(rng.integers(0, len(cands)))]
    # one open wavy line per pentagrama: none while another trino of that pentagrama is in this compás
    seg = next(s for s in _segments(ann) if li in s)
    if any(v.trill for j in seg for v in ann.lines[j].parts.get(part, [])):
        return False
    later = [j for j in seg if j > li]
    # a wavy line on the last column of a compás is not drawn by the converter (its end is the bar line): tr or zz there
    kind = str(rng.choice(["tr", "tr", "zz", "trzz", "trzz"] if later else ["tr", "zz"]))
    sign = SIGNS[int(rng.integers(0, 3))] if rng.random() < 0.3 else None
    u.trill = (kind, sign)
    if kind == "trzz":
        j = later[int(rng.integers(0, len(later)))]
        ann.lines.insert(j + 1, Mark("zzend", part, None))
    return True


def tuplet(ann: Annotation, rng) -> bool:
    """A printed number added over a grupo (its count of stems), or removed. Never over notes with no línea gruesa."""
    numbered = {u.number[0] for *_, u in _units(ann) if u.number}
    if numbered and rng.random() < 0.4:
        nid = sorted(numbered)[int(rng.integers(0, len(numbered)))]
        for *_, u in _units(ann):
            if u.number and u.number[0] == nid:
                u.number = None
        return True
    nid = _next_id(ann, "number")
    grupos = [ps for ps in grupo_positions(ann).values()
              if len(ps) >= 3 and not any(u.number for p in ps for _, u in p.units)]
    if grupos and rng.random() < 0.75:
        ps = grupos[int(rng.integers(0, len(grupos)))]
        n = len(ps)
        for p in ps:
            for _, u in p.units:
                u.number = (nid, n)
        return True
    # a printed number is written only over notes joined by líneas gruesas (format section 6): never over three
    # negras or corcheas with a gancho
    return False


REST_FIGURES = ["4", "8", "8", "8", "16", "16", "8.", "4.", "2", "32"]


def _grupos_of(x) -> set[int]:
    if not isinstance(x, Column):
        return set()
    return {u.grupo for us in x.parts.values() for u in us if u.grupo is not None and u.size not in ("gr", "gr/")}


def rest_column(ann: Annotation, rng) -> bool:
    """A column of silencios (`rest 8`, format section 7) added between two columns (never inside a grupo, never beside a
    nota de adorno or a `~`), or one removed or given another figure."""
    rests = [i for i, x in enumerate(ann.lines) if isinstance(x, Mark) and x.kind == "rest"]
    if rests and rng.random() < 0.35:
        i = rests[int(rng.integers(0, len(rests)))]
        if rng.random() < 0.5:
            del ann.lines[i]
        else:
            ann.lines[i].value = REST_FIGURES[int(rng.integers(0, len(REST_FIGURES)))]
        return True
    fc = _first_col(ann)
    if fc is None or any(u.trill and u.trill[0] != "tr" for *_, u in _units(ann)):
        return False
    lines = ann.lines
    spots = []
    for j in range(fc, len(lines) + 1):
        before = lines[j - 1] if j > 0 else None
        after = lines[j] if j < len(lines) else None
        if isinstance(before, Column) and any(u.size in ("gr", "gr/") for us in before.parts.values() for u in us):
            continue
        if isinstance(after, Column):
            if any(u.size in ("gr", "gr/") or any(h.tie for h in u.heads) for us in after.parts.values() for u in us):
                continue
        elif not (isinstance(after, Mark) and after.kind == "bar"):
            continue
        if _grupos_of(before) & _grupos_of(after):
            continue
        # a grupo that leaves a column and comes back after a silencio is a silencio inside a grupo
        open_ = set().union(*[_grupos_of(x) for x in lines[:j]]) & set().union(*[_grupos_of(x) for x in lines[j:]])
        if open_:
            continue
        if isinstance(before, Mark) and before.kind == "rest" or isinstance(after, Mark) and after.kind == "rest":
            continue
        spots.append(j)
    if not spots:
        return False
    j = spots[int(rng.integers(0, len(spots)))]
    lines.insert(j, Mark("rest", None, REST_FIGURES[int(rng.integers(0, len(REST_FIGURES)))]))
    return True


def third_staff(ann: Annotation, rng) -> bool:
    """A línea of three pentagramas of one size (`ctx U=.. L=.. X=..`, format section 3): a third pentagrama `X` with a
    few single notes in columns that exist. Only on a crop of two normal pentagramas."""
    if [s.name for s in ann.staves] != ["U", "L"] or any(s.small for s in ann.staves):
        return False
    cols = [i for i, x in enumerate(ann.lines) if isinstance(x, Column)
            and not any(u.size in ("gr", "gr/") for us in x.parts.values() for u in us)]
    if len(cols) < 2:
        return False
    clef = "bass" if rng.random() < 0.8 else "treble"
    if _first_of_line(ann):  # the start of a línea shows the clef of every pentagrama
        last = max(i for i, m in enumerate(ann.lines[:cols[0]]) if isinstance(m, Mark) and m.kind == "clef")
        ann.lines.insert(last + 1, Mark("clef", "X", clef))
        cols = [i + 1 for i in cols]
    ann.staves.append(Staff("X", clef, False))
    for i in rng.choice(cols, size=min(len(cols), int(rng.integers(2, 5))), replace=False):
        col = ann.lines[int(i)]
        fig = max(u.figure for us in col.parts.values() for u in us)
        fig = min(fig, 8)
        step = _bottom(clef) + int(rng.integers(0, 9))
        h = Head("C", 0)
        _set_step(h, step)
        col.parts["X"] = [Unit(heads=[h], figure=max(fig, 4), stem="dn" if step - _bottom(clef) >= 4 else "up")]
    return True


MUTATIONS = {
    "shift_staff": shift_staff,
    "nudge_heads": nudge_heads,
    "context_clef": context_clef,
    "clef_change": clef_change,
    "context_key": context_key,
    "key_mark": key_mark,
    "signs": signs,
    "figures": figures,
    "dots": dots,
    "regroup": regroup,
    "flip_stems": flip_stems,
    "small": small,
    "chord_head": chord_head,
    "barlines": barlines,
    "octava": octava,
    "trill": trill,
    "tuplet": tuplet,
    "rest_column": rest_column,
    "third_staff": third_staff,
}
WEIGHT = {"shift_staff": 3, "nudge_heads": 2, "context_clef": 1, "clef_change": 1.5, "context_key": 1.5, "key_mark": 1,
          "signs": 3, "figures": 1.5, "dots": 1.5, "regroup": 2, "flip_stems": 1, "small": 1, "chord_head": 2,
          "barlines": 1, "octava": 1.5, "trill": 1.5, "tuplet": 1.5,
          "rest_column": 1.2, "third_staff": 0.8}


# -------------------------------------------------------------------------------------------------------------- api


def _codes(ann: Annotation) -> tuple[bool, set[str]]:
    probs = validate(ann)
    return any(p.level == "error" for p in probs), {p.code for p in probs if p.level == "warning"}


def _try(ann: Annotation, name: str, rng, warn_ok: set[str]) -> Annotation | None:
    trial = copy.deepcopy(ann)
    try:
        if not MUTATIONS[name](trial, rng):
            return None
    except (ValueError, IndexError, KeyError, StopIteration):
        return None
    err, warns = _codes(trial)
    if err or not warns <= warn_ok:
        return None
    text = write(trial)
    try:
        back = parse(text)  # the writer's text must read back
    except Exception:
        return None
    if write(back) == write(ann):
        return None
    return back


def mutations(ann_text) -> list[str]:
    """The names of the mutations that give a valid, different annotation for `ann_text` (tried with a few seeds)."""
    import numpy as np

    ann = parse(ann_text) if isinstance(ann_text, str) else ann_text
    _, warns = _codes(ann)
    out = []
    for name in MUTATIONS:
        for seed in range(8):
            if _try(ann, name, np.random.default_rng(seed), warns) is not None:
                out.append(name)
                break
    return out


def mutate(ann_text, rng, strength: float = 1.0, only=None) -> str:
    """A valid annotation that differs from `ann_text`: 1 + Poisson(0.7 * strength) mutations (at most 4), chosen by
    weight among those that apply. `only`: the names to choose from. Raises ValueError when none applies."""
    ann = parse(ann_text) if isinstance(ann_text, str) else ann_text
    _, warns = _codes(ann)
    names = list(only) if only else list(MUTATIONS)
    for n in names:
        if n not in MUTATIONS:
            raise ValueError(f"unknown mutation {n}")
    want = min(4, 1 + int(rng.poisson(0.7 * strength)))
    cur = ann
    applied = 0
    for _ in range(12 * want):
        w = [WEIGHT[n] for n in names]
        name = names[int(rng.choice(len(names), p=[x / sum(w) for x in w]))]
        nxt = _try(cur, name, rng, warns)
        if nxt is not None:
            cur = nxt
            applied += 1
            if applied >= want:
                break
    if applied == 0:
        raise ValueError("no mutation applies to this annotation")
    return write(cur)
