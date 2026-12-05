"""The checks that prove a synthetic crop shows its annotation (spec `synth-spec.md` section 5, checks 1 to 5).

`check(ann, labels) -> list[Problem]` reads only the annotation (the truth as drawn) and the labels (pixels of the image).
Wherever it can, it measures on the geometry instead of trusting the converter's bookkeeping:

1. heads: every head object in truth stands on a pentagrama and a place computed from the staff lines of the labels and
   the ledger lines next to it (tolerance a quarter of a staff space), and these are the pentagrama and the place of one
   head of the annotation, one to one; its shape and size are those of its unit.
2. columns: the heads are grouped into columns by the overlap rule of the format alone (more than half the narrower head,
   or a second / unison printed side by side and touching): the sequence of columns, each a set of (pentagrama, place),
   must be the annotation's.
3. grupos: each unit on a grupo has a stem (found by geometry at its heads) on the side of its tag, whose tip ends on a
   beam; the beam pieces that touch the stem on its left and on its right are counted on the polygons and must be the
   counts of the annotation (short form resolved). A stem off a grupo touches no beam.
4. signs: accidentals left of their heads, puntillos right of them, flags at the stem tip with their count, clefs on their
   pentagrama between the right columns, armaduras, bar lines with their kind between the right columns, octava marks,
   trino signs (and the end of a wavy line), tuplet numbers over their units, the tie of a `~`. Every object in truth must
   be used by one of these items.
5. no clutter object in truth (the tie of a `~` and the silencios of a `rest` line are not clutter).

A failure is a `Problem(check, line, message)`; a sample with a problem is refused.
"""

from __future__ import annotations

from dataclasses import dataclass

from aitu_ocr.annotation import Annotation, Column, Mark, placed_heads, resolve
from aitu_ocr.annotation.model import BEAMS
from aitu_ocr.annotation.places import ledger_lines

from . import classes as C

ACCID_OF_SIGN = {"#": "accid_sharp", "b": "accid_flat", "n": "accid_natural", "x": "accid_dsharp", "bb": "accid_dflat"}
CLEF_CLS = {"treble": "clef_treble", "bass": "clef_bass", "alto": "clef_alto", "tenor": "clef_alto"}


@dataclass
class Problem:
    check: str  # "heads", "columns", "grupos", "signs", "extra", "clutter"
    line: int | None
    message: str

    def __str__(self) -> str:
        return f"{self.check} (line {self.line}): {self.message}" if self.line else f"{self.check}: {self.message}"


def _cx(b) -> float:
    return (b[0] + b[2]) / 2


def _cy(b) -> float:
    return (b[1] + b[3]) / 2


class _Ctx:
    def __init__(self, ann: Annotation, labels: dict):
        self.ann = ann
        self.labels = labels
        self.objs = labels["objects"]
        self.staves = {s["name"]: s for s in labels["staves"]}
        self.sp = {n: (s["lines"][4] - s["lines"][0]) / 4 for n, s in self.staves.items()}
        self.space = labels.get("px_per_space") or max(self.sp.values())
        self.problems: list[Problem] = []
        self.used: set[int] = set()  # indices of objects explained by an item

    def add(self, check: str, line, message: str) -> None:
        self.problems.append(Problem(check, line, message))

    def of(self, *classes, truth=True) -> list[int]:
        return [i for i, o in enumerate(self.objs) if o["cls"] in classes and (not truth or o["in_truth"])]


# ------------------------------------------------------------------ 1 heads


def _place(ctx: _Ctx, staff: str, y: float) -> float:
    s = ctx.staves[staff]
    return 2 * (s["lines"][4] - y) / ctx.sp[staff]


def _ledgers_between(ctx: _Ctx, hb, staff: str) -> int:
    s = ctx.staves[staff]
    top, bot = s["lines"][0], s["lines"][4]
    y = _cy(hb)
    sp = ctx.sp[staff]
    n = 0
    for i in ctx.of("ledger", truth=False):
        lb = ctx.objs[i]["box"]
        if lb[2] < hb[0] or lb[0] > hb[2]:
            continue
        ly = _cy(lb)
        if y < top and y - 0.3 * sp <= ly < top - 0.5 * sp or y > bot and bot + 0.5 * sp < ly <= y + 0.3 * sp:
            n += 1
    return n


def _geo_staff(ctx: _Ctx, hb) -> tuple[str | None, float | None]:
    """The pentagrama of a head by geometry: inside the lines, or the one whose ledger lines reach it."""
    y = _cy(hb)
    found = []
    for name, s in ctx.staves.items():
        sp = ctx.sp[name]
        p = _place(ctx, name, y)
        if s["lines"][0] - 0.75 * sp <= y <= s["lines"][4] + 0.75 * sp:
            found.append((0, name, p))
            continue
        need = ledger_lines(round(p))
        if need and _ledgers_between(ctx, hb, name) == need:
            found.append((1, name, p))
    if not found:
        return None, None
    found.sort()
    return found[0][1], found[0][2]


def _heads(ctx: _Ctx) -> dict[tuple, int]:
    """Check 1. Returns (line, part, unit, head) -> object index of the heads that passed."""
    ann = ctx.ann
    expected = {}
    for ph in placed_heads(ann):
        if ph.head.again:
            continue
        expected[(ph.line, ph.staff, ph.unit_index, ph.unit.heads.index(ph.head))] = ph
    got: dict[tuple, int] = {}
    for i in ctx.of(*C.HEADS):
        o = ctx.objs[i]
        a = o["ann"]
        if not a or "head" not in a:
            ctx.add("heads", None, f"a head in truth with no head of the annotation at {o['c']}")
            continue
        key = (a["line"], a["part"], a["unit"], a["head"])
        if key in got:
            ctx.add("heads", a["line"], f"two heads drawn for {key}")
            continue
        got[key] = i
    ok = {}
    for key, ph in expected.items():
        i = got.pop(key, None)
        if i is None:
            ctx.add("heads", ph.line, f"the head {ph.head.name} of {ph.staff} is not drawn")
            continue
        o = ctx.objs[i]
        staff, p = _geo_staff(ctx, o["box"])
        if staff != ph.staff:
            ctx.add("heads", ph.line, f"the head {ph.head.name} is drawn on pentagrama {staff}, not {ph.staff}")
            continue
        if abs(p - ph.place) > 0.5:
            ctx.add("heads", ph.line, f"the head {ph.head.name} of {ph.staff} is at place {p:.2f}, not {ph.place}")
            continue
        u = ph.unit
        shape = "head_whole" if u.figure == 1 else "head_hollow" if u.figure == 2 and u.grupo is None else "head_filled"
        if o["cls"] != shape and not (o["cls"] == "head_hollow" and u.grupo is not None):
            ctx.add("heads", ph.line, f"the head {ph.head.name} is {o['cls']}, its figure {u.figure} asks {shape}")
        small = bool(u.size) or ctx.staves[ph.staff]["small"]
        if bool(o["small"]) != small:
            ctx.add("heads", ph.line, f"the head {ph.head.name} small={o['small']}, the annotation says {small}")
        ok[key] = i
        ctx.used.add(i)
    for key, i in got.items():
        ctx.add("heads", key[0], f"a head drawn for {key} that the annotation does not have")
    return ok


# ------------------------------------------------------------------ 2 columns


def _columns(ctx: _Ctx) -> list[list[int]]:
    """Check 2. Returns the geometric columns (object indices), left to right."""
    heads = ctx.of(*C.HEADS)
    info = []
    for i in heads:
        b = ctx.objs[i]["box"]
        staff, p = _geo_staff(ctx, b)
        info.append((i, b, staff, round(p) if p is not None else None, _head_stems(ctx, b)))
    # union of every pair that the rule puts in one column, then the columns from left to right
    parent = list(range(len(info)))

    def root(k):
        while parent[k] != k:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k

    for a in range(len(info)):
        for b in range(a + 1, len(info)):
            if _same_column(ctx, info[a], info[b]):
                parent[root(a)] = root(b)
    groups: dict[int, list[tuple]] = {}
    for k, h in enumerate(info):
        groups.setdefault(root(k), []).append(h)
    cols = sorted(groups.values(), key=lambda col: sum(_cx(t[1]) for t in col) / len(col))
    # a head on no staff has (None, None): it sorts first and never equals an annotated head, so the column fails
    geo = [sorted(((t[2], t[3]) for t in col), key=lambda sp_: (sp_[0] is not None, sp_[0] or "", sp_[1] or 0.0))
           for col in cols]
    want = []
    by_col: dict[int, list] = {}
    for ph in placed_heads(ctx.ann):
        if ph.head.again:
            continue
        by_col.setdefault(ph.column, []).append((ph.staff, ph.place))
    for ci in range(len(ctx.ann.columns)):
        want.append(sorted(by_col.get(ci, [])))
    lines = [c.line for c in ctx.ann.columns]
    if geo != want:
        for k in range(max(len(geo), len(want))):
            g = geo[k] if k < len(geo) else None
            w = want[k] if k < len(want) else None
            if g != w:
                line = lines[k] if k < len(lines) else None
                ctx.add("columns", line, f"column {k + 1}: drawn {g}, annotated {w}")
                break
    # neighbouring columns overlap by half or less (by construction of the grouping); left to right order holds
    return [[t[0] for t in col] for col in cols]


def _head_stems(ctx: _Ctx, hb) -> list[tuple[int, str]]:
    """The stems at a head: (object index, "up" | "dn"), by geometry."""
    out = []
    sp = ctx.space
    for s in ctx.of("stem", truth=False):
        sb = ctx.objs[s]["box"]
        sx = _cx(sb)
        if not (hb[0] - 0.2 * sp <= sx <= hb[2] + 0.2 * sp):
            continue
        cy = _cy(hb)
        if not (sb[1] - 0.6 * sp <= cy <= sb[3] + 0.6 * sp):
            continue
        d = "up" if sb[1] < cy - 0.6 * sp else "dn"
        edge = hb[2] if d == "up" else hb[0]  # a head's own stem: up on its right, down on its left
        if abs(sx - edge) <= 0.15 * sp:
            out.append((s, d))
    return out


def _same_column(ctx: _Ctx, a, b) -> bool:
    """The rule of format section 4: more than half the narrower head of overlap; or a second (or unison) printed side
    by side and touching, either on one stem or on two stems of opposite sides (two voices)."""
    _, ba, sa, pa, sta = a
    _, bb, sb, pb, stb = b
    wa, wb = ba[2] - ba[0], bb[2] - bb[0]
    overlap = min(ba[2], bb[2]) - max(ba[0], bb[0])
    if overlap > 0.5 * min(wa, wb):
        return True
    if sa == sb and sa is not None and pa is not None and pb is not None and abs(pa - pb) <= 1:
        gap = max(ba[0], bb[0]) - min(ba[2], bb[2])
        if gap > 0.15 * ctx.space:
            return False
        # two heads with their own stems on the same side are two columns (two grace notes in a row); a head moved
        # beside its stem has no own stem (a chord), two voices have stems on opposite sides
        ia = {s for s, _ in sta}
        ib = {s for s, _ in stb}
        if ia & ib or not ia or not ib:
            return True
        return not ({d for _, d in sta} & {d for _, d in stb})
    return False


# ------------------------------------------------------------------ 3 grupos and stems


def _stem_for(ctx: _Ctx, head_idx: list[int], stems: list[int], side: str | None = None) -> int | None:
    """The stem that holds these heads: at their left or right edge, its span reaching each of them."""
    boxes = [ctx.objs[i]["box"] for i in head_idx]
    x0 = min(b[0] for b in boxes)
    x1 = max(b[2] for b in boxes)
    ys = [_cy(b) for b in boxes]
    best = None
    for s in stems:
        sb = ctx.objs[s]["box"]
        sx = _cx(sb)
        if not (x0 - 0.2 * ctx.space <= sx <= x1 + 0.2 * ctx.space):
            continue
        # the stem reaches the middle of the heads at both ends (a quarter space of slack)
        if sb[1] > min(ys) + 0.6 * ctx.space or sb[3] < max(ys) - 0.6 * ctx.space:
            continue
        near = min(abs(sx - x0), abs(sx - x1))
        if side is not None:  # two stems at one head (`=`): the one on the unit's side first
            sdir = "up" if _cy(sb) < sum(ys) / len(ys) else "dn"
            near += 0 if sdir == side else 10 * ctx.space
        if best is None or near < best[0]:
            best = (near, s)
    return best[1] if best else None


def _piece_y(poly, x: float) -> tuple[float, float]:
    xs = sorted(poly, key=lambda p: p[0])
    left = sorted(xs[:2], key=lambda p: p[1])
    right = sorted(xs[2:], key=lambda p: p[1])
    (xl, ytl), (_, ybl) = left
    (xr, ytr), (_, ybr) = right
    t = 0.0 if xr == xl else (min(max(x, xl), xr) - xl) / (xr - xl)
    return ytl + t * (ytr - ytl), ybl + t * (ybr - ybl)


def _touching_beams(ctx: _Ctx, s: int) -> list[tuple[int, bool, bool]]:
    sb = ctx.objs[s]["box"]
    sx = _cx(sb)
    w = sb[2] - sb[0]
    out = []
    for b in ctx.of("beam", truth=False):
        poly = ctx.objs[b].get("poly")
        if not poly or len(poly) < 4:
            continue
        xs = [p[0] for p in poly]
        bx0, bx1 = min(xs), max(xs)
        tol = w / 2 + 0.05 * ctx.space
        if not (bx0 - tol <= sx <= bx1 + tol):
            continue
        yt, yb = _piece_y(poly, sx)
        if yb < sb[1] - 0.1 * ctx.space or yt > sb[3] + 0.1 * ctx.space:
            continue
        side = 0.3 * ctx.space
        out.append((b, bx0 < sx - side, bx1 > sx + side))
    return out


def _grupos(ctx: _Ctx, ok_heads: dict[tuple, int]) -> None:
    ann = resolve(ctx.ann)
    stems = ctx.of("stem")
    claimed: set[int] = set()
    # the units of one stem: the units of one grupo in one column are one stem (cross-staff)
    for ci, col in enumerate(ann.columns):
        line = col.line
        grouped: dict = {}
        for part, units in col.parts.items():
            for ui, u in enumerate(units):
                key = ("g", u.grupo) if u.grupo is not None else ("u", part, ui)
                grouped.setdefault(key, []).append((part, ui, u))
        for key, members in grouped.items():
            u0 = members[0][2]
            heads = []
            for part, ui, u in members:
                for hi, h in enumerate(u.heads):
                    i = ok_heads.get((line, part, ui, hi))
                    if i is not None:
                        heads.append(i)
                    elif h.again:
                        # the head of an `=` is the head written before in the part
                        for hj, h2 in _again_source(col, part, h):
                            j = ok_heads.get((line, part, hj, h2))
                            if j is not None:
                                heads.append(j)
            if u0.figure == 1:
                continue
            if not heads:
                continue
            cands = [s for s in stems if s not in claimed]
            s = _stem_for(ctx, heads, cands, u0.stem)
            if s is None:
                ctx.add("grupos" if u0.grupo is not None else "signs", line, f"no stem at the unit {_unit_name(u0)}")
                continue
            claimed.add(s)
            ctx.used.add(s)
            st = ctx.objs[s]
            if u0.size == "gr" and st.get("slash"):
                ctx.add("signs", line, f"{_unit_name(u0)} gr: its stem is crossed")
            if u0.size == "gr/" and u0.grupo is None and not st.get("slash"):
                ctx.add("signs", line, f"{_unit_name(u0)} gr/: its stem is not crossed")
            sdir = "up" if _cy(st["box"]) < sum(_cy(ctx.objs[i]["box"]) for i in heads) / len(heads) else "dn"
            touching = _touching_beams(ctx, s)
            if u0.grupo is None:
                if touching:
                    ctx.add("grupos", line, f"the unit {_unit_name(u0)} is on no grupo but its stem touches a beam")
                _flag(ctx, s, sdir, u0, line)
                continue
            if u0.stem and sdir != u0.stem:
                ctx.add("grupos", line, f"the stem of {_unit_name(u0)} goes {sdir}, the annotation says {u0.stem}")
            tip_y = st["box"][1] if sdir == "up" else st["box"][3]
            sx = _cx(st["box"])
            on_beam = False
            for b, _, _ in touching:
                yt, yb = _piece_y(ctx.objs[b]["poly"], sx)
                if yt - 0.15 * ctx.space <= tip_y <= yb + 0.15 * ctx.space:
                    on_beam = True
            if not on_beam:
                ctx.add("grupos", line, f"the stem of {_unit_name(u0)} does not end on a beam")
            left = sum(1 for _, lft, _ in touching if lft)
            right = sum(1 for _, _, rgt in touching if rgt)
            if (left, right) != tuple(u0.counts):
                ctx.add("grupos", line, f"{_unit_name(u0)} of grupo {u0.grupo}: drawn {left}/{right}, "
                                        f"annotated {u0.counts[0]}/{u0.counts[1]}")
            for b, _, _ in touching:
                ctx.used.add(b)
            ctx.used.update(_flags_at(ctx, s))  # there should be none; counted by _flag on off-grupo units
            if _flags_at(ctx, s):
                ctx.add("grupos", line, f"a flag on the stem of {_unit_name(u0)} of grupo {u0.grupo}")


def _again_source(col: Column, part: str, head):
    for ui, u in enumerate(col.parts[part]):
        for hi, h in enumerate(u.heads):
            if not h.again and h.step == head.step:
                yield ui, hi


def _flags_at(ctx: _Ctx, s: int) -> list[int]:
    sb = ctx.objs[s]["box"]
    out = []
    for f in ctx.of("flag"):
        fb = ctx.objs[f]["box"]
        if fb[0] <= sb[2] + 0.2 * ctx.space and fb[2] >= sb[0] - 0.2 * ctx.space and fb[1] <= sb[3] and fb[3] >= sb[1]:
            out.append(f)
    return out


def _flag(ctx: _Ctx, s: int, sdir: str, u, line) -> None:
    n = BEAMS.get(u.figure, 0)
    flags = _flags_at(ctx, s)
    count = sum(ctx.objs[f].get("count", 0) for f in flags)
    if count != n:
        ctx.add("signs", line, f"{_unit_name(u)}: {count} ganchos drawn, {n} annotated")
    ctx.used.update(flags)


def _unit_name(u) -> str:
    return ",".join(h.name for h in u.heads) + f":{u.figure}"


# ------------------------------------------------------------------ 4 signs and marks


def _signs(ctx: _Ctx, ok_heads: dict[tuple, int], cols: list[list[int]]) -> None:
    ann = ctx.ann
    sp = ctx.space
    # accidentals
    accs = [i for i in ctx.of(*C.ACCIDS) if ctx.objs[i].get("role") == "note"]
    free = set(accs)
    units_by_line = {}
    for col in ann.columns:
        units_by_line[col.line] = col
    for (line, part, ui, hi), i in sorted(ok_heads.items(), key=lambda kv: kv[0]):
        h = units_by_line[line].parts[part][ui].heads[hi]
        hb = ctx.objs[i]["box"]
        if h.sign:
            want = ACCID_OF_SIGN[h.sign]
            cands = [a for a in free if ctx.objs[a]["cls"] == want
                     and ctx.objs[a]["box"][2] <= hb[0] + 0.25 * sp and hb[0] - ctx.objs[a]["box"][2] <= 7 * sp
                     and ctx.objs[a]["box"][1] - 0.25 * sp <= _cy(hb) <= ctx.objs[a]["box"][3] + 0.25 * sp]
            if not cands:
                ctx.add("signs", line, f"no {want} before {h.name}")
                continue
            a = min(cands, key=lambda a: abs(_cy(ctx.objs[a]["box"]) - _cy(hb)) + 0.2 * (hb[0] - ctx.objs[a]["box"][2]))
            free.discard(a)
            ctx.used.add(a)
    for a in free:
        o = ctx.objs[a]
        ctx.add("signs", (o["ann"] or {}).get("line"), f"an accidental {o['cls']} in truth that no head has")
    # puntillos: each dot goes to the nearest head on its left (by height), then each unit counts its dots
    dot_of: dict[tuple, list[int]] = {}
    for d in ctx.of("dot"):
        db = ctx.objs[d]["box"]
        best = None
        for key, i in ok_heads.items():
            hb = ctx.objs[i]["box"]
            if not (hb[2] - 0.2 * sp <= db[0] <= hb[2] + 3.5 * sp):
                continue
            dy = abs(_cy(db) - _cy(hb))
            if dy > 0.75 * sp:
                continue
            score = (db[0] - hb[2]) + 0.5 * dy
            if best is None or score < best[0]:
                best = (score, key)
        if best is None:
            ctx.add("signs", (ctx.objs[d]["ann"] or {}).get("line"), "a dot in truth that no head has")
            continue
        dot_of.setdefault(best[1][:3], []).append(d)
        ctx.used.add(d)
    for col in ann.columns:
        for part, units in col.parts.items():
            for ui, u in enumerate(units):
                if not any((col.line, part, ui, hi) in ok_heads for hi in range(len(u.heads))):
                    continue
                mine = dot_of.get((col.line, part, ui), [])
                xs = sorted(_cx(ctx.objs[d]["box"]) for d in mine)
                distinct = []
                for x in xs:
                    if not distinct or x - distinct[-1] > 0.3 * sp:
                        distinct.append(x)
                if len(distinct) != u.dots:
                    ctx.add("signs", col.line, f"{_unit_name(u)}: {len(distinct)} puntillos drawn, {u.dots} annotated")
    # ledger lines: each one in truth must be one that a head needs
    for li in ctx.of("ledger"):
        lb = ctx.objs[li]["box"]
        need = False
        for i in ok_heads.values():
            hb = ctx.objs[i]["box"]
            if hb[2] < lb[0] or hb[0] > lb[2]:
                continue
            staff, p = _geo_staff(ctx, hb)
            if staff is None:
                continue
            s = ctx.staves[staff]
            ly = _cy(lb)
            if (ly < s["lines"][0] and _cy(hb) <= ly + 0.6 * ctx.sp[staff]) or (
                    ly > s["lines"][4] and _cy(hb) >= ly - 0.6 * ctx.sp[staff]):
                need = True
                break
        if need:
            ctx.used.add(li)
        else:
            ctx.add("signs", (ctx.objs[li]["ann"] or {}).get("line"), "a ledger line that no head needs")
    _marks(ctx, ok_heads, cols)
    _trills(ctx, ok_heads, cols)
    _tuplets(ctx, ok_heads)
    _ties(ctx, ok_heads)


def _col_x(ctx: _Ctx, ok_heads, line: int, staff: str | None = None) -> tuple[float, float] | None:
    boxes = [ctx.objs[i]["box"] for k, i in ok_heads.items() if k[0] == line and (staff is None or k[1] == staff)]
    if not boxes:
        return None
    return min(b[0] for b in boxes), max(b[2] for b in boxes)


def _neighbour_cols(ann: Annotation, li: int, staff: str | None):
    """The column lines before and after ann.lines[li] (holding notes of `staff` when given)."""
    before = after = None
    for j, x in enumerate(ann.lines):
        if isinstance(x, Column) and (staff is None or staff in x.parts):
            if j < li:
                before = x.line
            elif j > li and after is None:
                after = x.line
    return before, after


def _between(ctx, ok_heads, ann, li, staff, box, what, line) -> None:
    before, after = _neighbour_cols(ann, li, staff)
    cx = _cx(box)
    if before is not None:
        bx = _col_x(ctx, ok_heads, before, staff)
        if bx and cx < (bx[0] + bx[1]) / 2:
            ctx.add("signs", line, f"{what} is left of the column of line {before}")
    if after is not None:
        ax = _col_x(ctx, ok_heads, after, staff)
        if ax and cx > (ax[0] + ax[1]) / 2:
            ctx.add("signs", line, f"{what} is right of the column of line {after}")


def _staff_of_box(ctx: _Ctx, b) -> str | None:
    best = None
    for name, s in ctx.staves.items():
        ov = min(b[3], s["lines"][4]) - max(b[1], s["lines"][0])
        if ov > 0 and (best is None or ov > best[0]):
            best = (ov, name)
    return best[1] if best else None


def _marks(ctx: _Ctx, ok_heads, cols) -> None:
    ann = ctx.ann
    by_line: dict[int, list[int]] = {}
    for i, o in enumerate(ctx.objs):
        if o["in_truth"] and o["ann"] and "part" not in o["ann"]:
            by_line.setdefault(o["ann"]["line"], []).append(i)
    clef_objs = set(ctx.of(*C.CLEFS))
    bar_objs = set(ctx.of("barline"))
    key_objs = {i for i in ctx.of(*C.ACCIDS) if ctx.objs[i].get("role") == "key"}
    octava_objs = set(ctx.of("octava_text", "octava_line"))
    octava_done: set[int] = set()
    for li, x in enumerate(ann.lines):
        if not isinstance(x, Mark):
            continue
        line = x.line
        mine = by_line.get(line, [])
        if x.kind == "bar":
            bars = [i for i in mine if i in bar_objs]
            if len(bars) < len(ctx.staves):
                ctx.add("signs", line, f"bar line drawn on {len(bars)} pentagramas of {len(ctx.staves)}")
            want = x.value or "normal"
            for i in bars:
                if ctx.objs[i].get("kind") != want:
                    ctx.add("signs", line, f"bar line of kind {ctx.objs[i].get('kind')}, annotated {want}")
                _between(ctx, ok_heads, ann, li, None, ctx.objs[i]["box"], "the bar line", line)
                ctx.used.add(i)
        elif x.kind == "clef":
            cl = [i for i in mine if i in clef_objs and _staff_of_box(ctx, ctx.objs[i]["box"]) == x.staff]
            if len(cl) != 1:
                ctx.add("signs", line, f"{len(cl)} clefs drawn on {x.staff} for `clef {x.staff} {x.value}`")
                continue
            o = ctx.objs[cl[0]]
            if o["cls"] != CLEF_CLS[x.value]:
                ctx.add("signs", line, f"clef drawn {o['cls']}, annotated {x.value}")
            _between(ctx, ok_heads, ann, li, x.staff, o["box"], "the clef", line)
            ctx.used.add(cl[0])
        elif x.kind == "key":
            ks = [i for i in mine if i in key_objs]
            n = 0 if x.value == "0" else int(x.value[:-1])
            want = "accid_sharp" if x.value.endswith("#") else "accid_flat"
            for name in ctx.staves:
                on = [i for i in ks if _staff_of_box(ctx, ctx.objs[i]["box"]) == name]
                if n == 0:
                    if not on or any(ctx.objs[i]["cls"] != "accid_natural" for i in on):
                        ctx.add("signs", line, f"`key 0` on {name}: drawn {[ctx.objs[i]['cls'] for i in on]}")
                elif len(on) != n or any(ctx.objs[i]["cls"] != want for i in on):
                    ctx.add("signs", line, f"armadura {x.value} on {name}: drawn {[ctx.objs[i]['cls'] for i in on]}")
                for i in on:
                    _between(ctx, ok_heads, ann, li, None, ctx.objs[i]["box"], "the armadura", line)
            ctx.used.update(ks)
        elif x.kind in ("8va", "8vb", "15ma", "15mb"):
            ob = [i for i in mine if i in octava_objs]
            start_line = line
            if x.value == "end":
                # the objects carry the line of the start mark when the crop shows it
                st = [y for y in ann.lines[:li] if isinstance(y, Mark) and y.kind == x.kind and y.staff == x.staff
                      and y.value == "start"]
                if st:
                    start_line = st[-1].line
                    ob = [i for i in by_line.get(start_line, []) if i in octava_objs]
            if start_line in octava_done:
                pass
            octava_done.add(start_line)
            texts = [i for i in ob if ctx.objs[i]["cls"] == "octava_text"]
            lines_ = [i for i in ob if ctx.objs[i]["cls"] == "octava_line"]
            if x.value == "start" and not texts:
                ctx.add("signs", line, f"{x.kind} start: no octava number drawn")
            if not lines_:
                ctx.add("signs", line, f"{x.kind} {x.value}: no octava line drawn")
            s = ctx.staves[x.staff]
            above = x.kind in ("8va", "15ma")
            for i in ob:
                b = ctx.objs[i]["box"]
                if above and b[3] > s["lines"][2] or not above and b[1] < s["lines"][2]:
                    ctx.add("signs", line, f"{x.kind} drawn on the wrong side of {x.staff}")
            if lines_ and x.value == "end":
                lb = ctx.objs[lines_[0]]["box"]
                before, after = _neighbour_cols(ann, li, x.staff)
                bx = _col_x(ctx, ok_heads, before, x.staff) if before else None
                ax = _col_x(ctx, ok_heads, after, x.staff) if after else None
                if bx and lb[2] < bx[0]:
                    ctx.add("signs", line, "the octava line ends before its last column")
                if ax and lb[2] > ax[1] + 0.5 * ctx.space:
                    ctx.add("signs", line, "the octava line goes past the column after its end")
            ctx.used.update(ob)
        elif x.kind == "zzend":
            pass  # with the trills
        elif x.kind == "rest":
            _rest_column(ctx, ok_heads, li, x, mine)


def _rest_column(ctx: _Ctx, ok_heads, li: int, mark: Mark, mine: list[int]) -> None:
    """A column of silencios (`rest 8`, format section 7): at least one silencio in truth on a pentagrama, between the
    column before and the column after it, on the vertical line of no head of any pentagrama and of no other silencio
    that is clutter."""
    line = mark.line
    rests = [i for i in mine if ctx.objs[i]["cls"] == "rest" and ctx.objs[i].get("role") == "column"]
    if not rests:
        ctx.add("signs", line, f"`rest {mark.value}`: no silencio drawn")
        return
    before, after = _neighbour_cols(ctx.ann, li, None)
    heads = [ctx.objs[i]["box"] for i in ctx.of(*C.HEADS, truth=False)]
    fig = mark.value.rstrip(".")
    for i in rests:
        b = ctx.objs[i]["box"]
        if _staff_of_box(ctx, b) is None:
            ctx.add("signs", line, f"`rest {mark.value}`: a silencio is on no pentagrama")
        _between(ctx, ok_heads, ctx.ann, li, None, b, "the silencio", line)
        if any(min(b[2], h[2]) - max(b[0], h[0]) > 0 for h in heads):
            ctx.add("signs", line, f"`rest {mark.value}`: a silencio on the vertical line of a head")
        for j in ctx.of("rest", truth=False):
            o = ctx.objs[j]
            if not o["in_truth"] and min(b[2], o["box"][2]) - max(b[0], o["box"][0]) > 0 and _staff_of_box(ctx, o["box"]) == _staff_of_box(ctx, b):
                ctx.add("signs", line, f"`rest {mark.value}`: a clutter silencio over the same place")
        ctx.used.add(i)


def _trills(ctx: _Ctx, ok_heads, cols) -> None:
    ann = ctx.ann
    sp = ctx.space
    trs = set(ctx.of("trill_tr"))
    wav = set(ctx.of("trill_wavy"))
    accs = {i for i in ctx.of(*C.ACCIDS) if ctx.objs[i].get("role") == "trill"}
    lines = ann.lines
    for li, x in enumerate(lines):
        if not isinstance(x, Column):
            continue
        for part, units in x.parts.items():
            for ui, u in enumerate(units):
                if not u.trill:
                    continue
                kind, sign = u.trill
                line = x.line
                cx = _col_x(ctx, ok_heads, line, part)
                if cx is None:
                    continue
                mid = (cx[0] + cx[1]) / 2

                def near(i):
                    b = ctx.objs[i]["box"]
                    return b[0] - 1.5 * sp <= mid <= b[2] + 1.5 * sp and ctx.objs[i]["ann"] and \
                        ctx.objs[i]["ann"].get("line") == line and ctx.objs[i]["ann"].get("part") == part

                t = [i for i in trs if near(i)]
                w = [i for i in wav if near(i)]
                a = [i for i in accs if near(i)]
                if kind in ("tr", "trzz") and len(t) != 1:
                    ctx.add("signs", line, f"{kind}: {len(t)} `tr` signs drawn")
                if kind == "zz" and (len(w) != 1 or not ctx.objs[w[0]].get("zigzag")):
                    ctx.add("signs", line, "zz: no zigzag drawn")
                if kind == "trzz" and len(w) != 1:
                    ctx.add("signs", line, "trzz: no wavy line drawn")
                if kind == "tr" and w:
                    ctx.add("signs", line, "tr: a wavy line is drawn")
                if sign:
                    want = ACCID_OF_SIGN[sign]
                    if len(a) != 1 or ctx.objs[a[0]]["cls"] != want:
                        ctx.add("signs", line, f"{kind}{sign}: the sign above the trino is {[ctx.objs[i]['cls'] for i in a]}")
                elif a:
                    ctx.add("signs", line, f"{kind}: a sign drawn above the trino")
                if kind == "trzz" and w:
                    _wavy_end(ctx, ok_heads, li, part, ctx.objs[w[0]]["box"], line)
                ctx.used.update(t + w + a)


def _wavy_end(ctx: _Ctx, ok_heads, li: int, part: str, wb, line) -> None:
    """The right end of a wavy line passes the right edge of the heads of the last column it covers (the one before
    `zzend`, or its own) and not those of the next column."""
    lines = ctx.ann.lines
    end_mark = None
    for j in range(li + 1, len(lines)):
        x = lines[j]
        if isinstance(x, Mark) and x.kind == "zzend" and x.staff == part:
            end_mark = j
            break
        if isinstance(x, Column) and any(u.trill and u.trill[0] == "trzz" for u in x.parts.get(part, [])):
            break
        if isinstance(x, Mark) and x.kind == "bar":
            break
    last = li
    if end_mark is not None:
        last = max(j for j in range(li, end_mark) if isinstance(lines[j], Column))
    nxt = next((j for j in range(last + 1, len(lines)) if isinstance(lines[j], Column)), None)
    lx = _col_x(ctx, ok_heads, lines[last].line)
    if lx and end_mark is not None and wb[2] < lx[1]:
        ctx.add("signs", line, f"the wavy line ends before the column of line {lines[last].line}")
    if nxt is not None and not any(isinstance(lines[j], Mark) and lines[j].kind == "bar" for j in range(last, nxt)):
        nx = _col_x(ctx, ok_heads, lines[nxt].line)
        if nx and wb[2] > nx[1]:
            ctx.add("signs", line, f"the wavy line passes the column of line {lines[nxt].line}")


def _tuplets(ctx: _Ctx, ok_heads) -> None:
    ann = ctx.ann
    nums = set(ctx.of("tuplet_num"))
    groups: dict[int, list] = {}
    for col in ann.columns:
        for part, units in col.parts.items():
            for ui, u in enumerate(units):
                if u.number is not None:
                    groups.setdefault(u.number[0], []).append((col.line, part, ui, u))
    for tid, members in groups.items():
        n = members[0][3].number[1]
        line = members[0][0]
        xs = [_col_x(ctx, ok_heads, m[0], m[1]) for m in members]
        xs = [x for x in xs if x]
        if not xs:
            continue
        x0, x1 = min(x[0] for x in xs), max(x[1] for x in xs)
        cands = [i for i in nums if ctx.objs[i].get("n") == n and x0 - ctx.space <= _cx(ctx.objs[i]["box"]) <= x1 + ctx.space]
        if not cands:
            ctx.add("signs", line, f"no number {n} over its units")
            continue
        i = cands[0]
        nums.discard(i)
        ctx.used.add(i)


def _ties(ctx: _Ctx, ok_heads) -> None:
    ties = [i for i in ctx.of("tie") if ctx.objs[i].get("role") == "in"]
    free = set(ties)
    sp = ctx.space
    for (line, part, ui, hi), i in ok_heads.items():
        col = next(c for c in ctx.ann.columns if c.line == line)
        h = col.parts[part][ui].heads[hi]
        if not h.tie:
            continue
        hb = ctx.objs[i]["box"]
        cands = [t for t in free if hb[0] - 1.5 * sp <= ctx.objs[t]["box"][2] <= hb[2] + 0.3 * sp
                 and ctx.objs[t]["box"][1] - 1.5 * sp <= _cy(hb) <= ctx.objs[t]["box"][3] + 1.5 * sp]
        if not cands:
            ctx.add("signs", line, f"no tie comes into ~{h.name}")
            continue
        t = min(cands, key=lambda t: abs(_cy(ctx.objs[t]["box"]) - _cy(hb)))
        free.discard(t)
        ctx.used.add(t)


def _ignored(ctx: _Ctx, ok_heads) -> None:
    """Objects with `ignored: true` are real ink of a true unit that the format does not write: today only the second
    stem with a gancho on a head of a grupo (`@gancho`). The case is accepted exactly: a `stem` or `flag`, not in truth,
    owned by a unit of a grupo, the stem at the opposite side of the unit's own stem, touching one of its heads; a flag
    on such a stem. Anything else with `ignored` is a problem."""
    cols = {c.line: c for c in ctx.ann.columns}
    stems = []
    for i, o in enumerate(ctx.objs):
        if not o.get("ignored"):
            continue
        a = o["ann"] or {}
        col = cols.get(a.get("line"))
        u = None
        if col is not None and a.get("part") in col.parts and a.get("unit", 10**6) < len(col.parts[a["part"]]):
            u = col.parts[a["part"]][a["unit"]]
        line = a.get("line")
        if o["in_truth"] or o["cls"] not in ("stem", "flag") or u is None or u.grupo is None or not u.stem:
            ctx.add("extra", line, f"an ignored {o['cls']} that is not the second stem or the gancho of a head of a grupo")
            continue
        if o["cls"] == "stem":
            heads = [ok_heads[(line, a["part"], a["unit"], hi)] for hi in range(len(u.heads))
                     if (line, a["part"], a["unit"], hi) in ok_heads]
            own = [s for hi in heads for s, d in _head_stems(ctx, ctx.objs[hi]["box"]) if s == i]
            if not own or o.get("dir") == u.stem:
                ctx.add("extra", line, f"the ignored stem is not an opposite stem at a head of {_unit_name(u)}")
            else:
                stems.append((i, a))
        else:
            stems.append((i, a))
    good_stems = [ctx.objs[i] for i, _ in stems if ctx.objs[i]["cls"] == "stem"]
    for i, a in stems:
        if ctx.objs[i]["cls"] != "flag":
            continue
        fb = ctx.objs[i]["box"]
        if not any(st["ann"] == a and fb[0] <= st["box"][2] + 0.2 * ctx.space and fb[2] >= st["box"][0] - 0.2 * ctx.space
                   for st in good_stems):
            ctx.add("extra", a.get("line"), "an ignored flag with no ignored stem of its unit")


# ------------------------------------------------------------------ the whole


def check(ann: Annotation, labels: dict) -> list[Problem]:
    ctx = _Ctx(ann, labels)
    ok_heads = _heads(ctx)
    cols = _columns(ctx)
    _grupos(ctx, ok_heads)
    _signs(ctx, ok_heads, cols)
    _ignored(ctx, ok_heads)
    for i, o in enumerate(ctx.objs):
        if not o["in_truth"]:
            continue
        if C.is_clutter(o["cls"]) and not (o["cls"] == "tie" and o.get("role") == "in") \
                and not (o["cls"] == "rest" and o.get("role") == "column"):
            ctx.add("clutter", None, f"a {o['cls']} object in truth")
        elif i not in ctx.used:
            ctx.add("extra", (o["ann"] or {}).get("line"), f"a {o['cls']} in truth that no item explains at {o['c']}")
    return ctx.problems
