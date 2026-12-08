"""Layer 1 (3.1.4.5), the assembly: the detections of one crop -> its annotation (08-annotation-format.md). Pure: no image, no network.

Input (``Det``), all in crop pixels at 24 px per staff space, places on the pentagrama from ``layer1_staff`` (0 = bottom line):

- ``heads``: a notehead (x, y of its centre, pentagrama index in the ctx order, place, small, kind 0 filled / 1 hollow / 2 whole);
- ``stems``: a stem (x, y of its tip and of its base, up or not, the indices of its heads, beam counts left / right as the format counts
  them, number of ganchos);
- ``joins``: pairs of stem indices that one línea gruesa joins (consecutive stems of a grupo);
- ``signs`` (alteraciones: x, y, text ``# b n x bb``), ``dots`` (puntillos and picados: x, y), ``bars`` (x, kind), ``xr`` (the x range of the
  compases of the crop).

Rules (staff spaces ``SP`` = 24 px):

1. A sign belongs to the head to its right (0.3 to 4.2 spaces) whose height is the nearest (at most 0.9 spaces), one sign per head.
2. A dot is a puntillo of the head to its left (0.45 to 2.0 spaces from the head's centre, at most 0.75 spaces off its height); the dots at one
   head count one each.
3. A unit is the heads of one stem on one pentagrama (a stem across two pentagramas is a unit in each); the heads without a stem of one
   pentagrama and one vertical line are one unit (redondas of a chord). A head on two stems is written once unless both stems end on a
   grupo (then the second time with ``=``).
4. A grupo is a chain of joined stems; its units have the counts (left, right) of their stem, made consistent (joined = at least one
   línea, the first unit has no left count and the last no right count unless the stem is at the edge of the crop: the grupo goes on).
5. Figure: the grupo's (the larger count), else the ganchos (1 -> 8 ... 4 -> 64), else a hollow head 2, else 4; a head with no stem: a
   whole 1, a hollow 2, a filled 4.
6. Columns: units are on one vertical line when their x differ by less than half the width of the narrower head, or when they stand on
   neighbouring places of one pentagrama and the heads touch.
7. Size: small heads are ``gr`` (or ``sm`` when a column holds a normal unit, or the run of small columns is longer than 8).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from aitu_ocr.annotation import Annotation, Column, Head, Mark, Unit, parse
from aitu_ocr.annotation.model import BAR_KINDS, BEAMS, LETTERS
from aitu_ocr.annotation.places import BOTTOM_LINE

SP = 24.0
HW = 28.0  # width of a normal head (px)
HW_SMALL = 19.0
SIGN_DX = (0.6 * SP, 4.2 * SP)
SIGN_DY = 0.8 * SP
DOT_DX = (0.45 * SP, 2.0 * SP)
DOT_DY = 0.75 * SP
LONE_EDGE = 4.2 * SP  # a lone stem this close to the edge of the crop may be the end of a grupo that goes on outside
EDGE = 1.5 * SP  # a stem this close to the edge of the crop may belong to a grupo that goes on outside
MAX_RUN = 8
import os
GRUPO_SIZE = os.environ.get("AITU_L1_GSIZE", "1") == "1"  # the units of a grupo share one size (the majority)


@dataclass
class H:
    x: float
    y: float
    staff: int
    place: int
    small: bool = False
    kind: int = 0
    score: float = 1.0


@dataclass
class S:
    x: float
    tip: float
    base: float
    up: bool
    heads: list = field(default_factory=list)
    left: int = 0
    right: int = 0
    flags: int = 0
    pix_flags: int = -1
    edge_l: int = 0  # ungated pixel counts (a beam toward the edge of the crop)
    edge_r: int = 0
    net_flag: int = -1  # the net's gancho count at the tip (-1: no tip)


@dataclass
class Sg:
    x: float
    y: float
    text: str  # "#", "b", "n", "x", "bb"
    small: bool = False


@dataclass
class D:
    x: float
    y: float


@dataclass
class Det:
    heads: list = field(default_factory=list)
    stems: list = field(default_factory=list)
    joins: list = field(default_factory=list)
    signs: list = field(default_factory=list)
    dots: list = field(default_factory=list)
    clefs: list = field(default_factory=list)  # (pentagrama index, x, clef) printed inside the crop (the ink's, not the net's)
    digits: list = field(default_factory=list)  # printed tuplet digits (x, y): the net does not read their value
    bars: list = field(default_factory=list)  # (x, kind or None)
    xr: tuple = (0.0, 1e9)
    first: bool = False  # the crop starts with the first compás of its línea: clefs and armadura are marks


def head_name(place: int, clef: str) -> tuple[str, int]:
    letter, octave = BOTTOM_LINE[clef]
    step = octave * 7 + LETTERS.index(letter) + place
    return LETTERS[step % 7], step // 7


def _hw(h: H) -> float:
    return HW_SMALL if h.small else HW


# ------------------------------------------------------------------ signs and dots


SIGN_BIAS = {"b": 13.0, "bb": 8.0}  # the centre of a flat's box stands this many px above its head (measured on dev: median 13)


def attach_signs(det: Det) -> dict[int, str]:
    """head index -> sign text."""
    cand = []
    for si, s in enumerate(det.signs):
        bias = SIGN_BIAS.get(s.text, 0.0)
        for hi, h in enumerate(det.heads):
            dx, dy = h.x - s.x, abs(h.y - s.y - bias)
            if SIGN_DX[0] <= dx <= SIGN_DX[1] and dy <= SIGN_DY:
                cand.append((dy / SP + 0.12 * max(dx - 38.0, 0.0) / SP, si, hi))
    cand.sort()
    out, used = {}, set()
    for _, si, hi in cand:
        if si in used or hi in out:
            continue
        used.add(si)
        out[hi] = det.signs[si].text
    return out


def attach_dots(det: Det) -> dict[int, int]:
    """head index -> number of puntillos."""
    per: dict[int, list[float]] = {}
    for d in det.dots:
        best = None
        for hi, h in enumerate(det.heads):
            dx, dy = d.x - h.x, abs(d.y - h.y)
            if DOT_DX[0] <= dx <= DOT_DX[1] and dy <= DOT_DY:
                c = dx / SP + 1.5 * dy / SP
                if best is None or c < best[0]:
                    best = (c, hi)
        if best:
            per.setdefault(best[1], []).append(d.x)
    out = {}
    for hi, xs in per.items():
        xs.sort()
        n = 1
        for a, b in zip(xs, xs[1:]):
            if b - a > 5:
                n += 1
        out[hi] = min(n, 3)
    return out


# ------------------------------------------------------------------ grupos


def grupos(det: Det) -> list[list[int]]:
    """Chains of joined stems, each sorted by x."""
    parent = list(range(len(det.stems)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for a, b in det.joins:
        parent[find(a)] = find(b)
    comp: dict[int, list[int]] = {}
    for i in range(len(det.stems)):
        comp.setdefault(find(i), []).append(i)
    return [sorted(v, key=lambda i: det.stems[i].x) for v in comp.values() if len(v) > 1]


def stem_counts(det: Det) -> tuple[dict[int, tuple[int, int]], dict[int, int], list[list[int]]]:
    """stem index -> (left, right) for the stems of a grupo, stem index -> grupo number; the (cleaned) chains."""
    counts: dict[int, tuple[int, int]] = {}
    gid: dict[int, int] = {}
    chains = []
    x0, x1 = det.xr
    for chain in sorted(grupos(det), key=lambda c: det.stems[c[0]].x):
        n = len(chain)
        lr = [[det.stems[i].left, det.stems[i].right] for i in chain]
        for k in range(n):
            if k > 0 and lr[k][0] < 1:
                lr[k][0] = 1
            if k < n - 1 and lr[k][1] < 1:
                lr[k][1] = 1
        if not (det.stems[chain[0]].x - x0 < EDGE):
            lr[0][0] = 0
        if not (x1 - det.stems[chain[-1]].x < EDGE):
            lr[-1][1] = 0
        for k, i in enumerate(chain):
            if max(lr[k]) == 0:
                lr[k][1 if k < n - 1 else 0] = 1  # a stem of a grupo has at least one línea gruesa
            counts[i] = (lr[k][0], lr[k][1])
            gid[i] = len(chains) + 1
        chains.append(chain)
    # a lone stem with a línea gruesa toward the edge of the crop: the grupo goes on outside (a beam across the bar line)
    for i, s in enumerate(det.stems):
        if i in counts:
            continue
        l, r = s.left, s.right
        near_left = s.x - x0 < LONE_EDGE and l > 0 and r == 0
        near_right = x1 - s.x < LONE_EDGE and r > 0 and l == 0
        if near_left or near_right:
            counts[i] = (l, r)
            gid[i] = len(chains) + 1
            chains.append([i])
    return counts, gid, chains


def assign_numbers(det: Det, chains: list[list[int]]) -> dict[int, tuple[int, int]]:
    """stem index -> (number id, n): a tuplet digit stands over (stems up) or under (stems down) the grupo it covers, centred on it; its value is the
    number of stems covered (the net finds the digit, not what it says)."""
    out: dict[int, tuple[int, int]] = {}
    per: dict[int, list[Sg]] = {}
    for d in det.digits:
        best = None
        for ci, ch in enumerate(chains):
            if len(ch) < 2 or len(ch) > 30:
                continue
            xs = [det.stems[i].x for i in ch]
            if not (xs[0] - 14 <= d.x <= xs[-1] + 14):
                continue
            tips = [det.stems[i].tip for i in ch]
            ty = float(__import__("numpy").interp(d.x, xs, tips))
            up = det.stems[ch[0]].up
            dist = (ty - d.y) if up else (d.y - ty)
            if 0.4 * SP <= dist <= 5.0 * SP and (best is None or dist < best[0]):
                best = (dist, ci)
        if best:
            per.setdefault(best[1], []).append(d)
    nid = 0
    for ci in sorted(per):
        ch = chains[ci]
        ds = sorted(per[ci], key=lambda d: d.x)
        k = len(ds)
        size = len(ch)
        for j, d in enumerate(ds):
            a, b = (j * size) // k, ((j + 1) * size) // k
            blk = ch[a:b]
            if len(blk) < 2:
                continue
            nid += 1
            for i in blk:
                out[i] = (nid, 3 if len(blk) == 2 else len(blk))
    return out


def figure_of_stem(s: S, kind: int, counts: tuple[int, int] | None) -> int:
    if counts is not None:
        return 8 << (max(counts) - 1)
    n = max(s.flags, s.left, s.right)
    if n > 0:
        return min(8 << (n - 1), 64)
    return 2 if kind >= 1 else 4


# ------------------------------------------------------------------ the annotation


def assemble(det: Det, ctx: str, bars_kinds: bool = True) -> Annotation:
    given = parse(f"ann 1\n{ctx.strip()}\n")
    staves = given.staves
    names = [s.name for s in staves]
    small_staff = {s.name for s in staves if s.small}
    x0, x1 = det.xr
    signs = attach_signs(det)
    dots = attach_dots(det)
    counts, gid, chains = stem_counts(det)
    numbers = assign_numbers(det, chains) if det.digits else {}

    # which stems hold which head
    stems_of: dict[int, list[int]] = {}
    for si, s in enumerate(det.stems):
        for hi in s.heads:
            stems_of.setdefault(hi, []).append(si)

    units: list[dict] = []
    for si, s in enumerate(det.stems):
        by_staff: dict[int, list[int]] = {}
        for hi in s.heads:
            by_staff.setdefault(det.heads[hi].staff, []).append(hi)
        for staff, his in by_staff.items():
            units.append({"staff": staff, "heads": his, "stem": si, "up": s.up})
    # heads with no stem: one unit per pentagrama and vertical line
    free = [hi for hi in range(len(det.heads)) if hi not in stems_of]
    free.sort(key=lambda hi: det.heads[hi].x)
    groups: list[list[int]] = []
    for hi in free:
        h = det.heads[hi]
        for g in groups:
            if any(det.heads[j].staff == h.staff and abs(det.heads[j].x - h.x) < 0.5 * _hw(h) for j in g):
                g.append(hi)
                break
        else:
            groups.append([hi])
    for g in groups:
        by_staff: dict[int, list[int]] = {}
        for hi in g:
            by_staff.setdefault(det.heads[hi].staff, []).append(hi)
        for staff, his in by_staff.items():
            units.append({"staff": staff, "heads": his, "stem": None, "up": None})

    def unit_x(u):
        xs = sorted(det.heads[hi].x for hi in u["heads"])
        if u["up"] is True:
            return xs[0]
        if u["up"] is False:
            return xs[-1]
        return xs[len(xs) // 2]

    for u in units:
        u["x"] = unit_x(u)
    units = [u for u in units if x0 - 2 <= u["x"] <= x1 + 2]

    # a head on two stems: written once, in the unit of the grupo (or the first), or again with `=` when both stems end on a grupo
    holders: dict[int, list[dict]] = {}
    for u in units:
        for hi in u["heads"]:
            holders.setdefault(hi, []).append(u)
    for u in units:
        u["again"] = set()
        u["drop"] = set()
    for hi, hold in holders.items():
        if len(hold) < 2:
            continue
        hold.sort(key=lambda u: (u["up"] is not True, u["x"]))
        beamed = [u for u in hold if u["stem"] in gid]
        if len(beamed) >= 2:
            for u in beamed[1:]:
                u["again"].add(hi)
            for u in hold:
                if u not in beamed[:2]:
                    u["drop"].add(hi)
        else:
            keep = beamed[0] if beamed else hold[0]
            for u in hold:
                if u is not keep:
                    u["drop"].add(hi)

    seen: dict[int, set[int]] = {}
    out_units: list[tuple[dict, Unit]] = []
    clefs = {s.name: s.clef for s in staves}
    for u in sorted(units, key=lambda u: (u["x"], u["staff"])):
        staff_name = names[u["staff"]] if u["staff"] < len(names) else None
        if staff_name is None:
            continue
        clef = clefs[staff_name] if clefs[staff_name] in BOTTOM_LINE else "treble"
        heads = []
        for hi in sorted(u["heads"], key=lambda hi: det.heads[hi].place):
            if hi in u["drop"]:
                continue
            h = det.heads[hi]
            letter, octave = head_name(h.place, clef)
            again = hi in u["again"]
            hd = Head(letter, octave, None if again else signs.get(hi), again=again)
            hd._place = h.place
            hd._hi = hi
            heads.append(hd)
        if not heads:
            continue
        hs = [det.heads[hi] for hi in u["heads"]]
        kind = max(h.kind for h in hs)
        si = u["stem"]
        s = det.stems[si] if si is not None else None
        un = Unit(heads=heads, figure=1)
        if s is None:
            un.figure = 1 if kind == 2 else 2 if kind == 1 else 4
        else:
            un.figure = figure_of_stem(s, kind, counts.get(si))
            un.stem = "up" if s.up else "dn"
            if si in counts:
                un.grupo = gid[si]
                un.counts = counts[si]
            if si in numbers:
                un.number = numbers[si]
        un.dots = max([dots.get(hi, 0) for hi in u["heads"] if hi not in u["drop"]] or [0])
        u["small"] = sum(1 for h in hs if h.small) * 2 > len(hs) and staff_name not in small_staff
        out_units.append((u, un))

    # the units of one grupo have one size (small notes joined by their own líneas gruesas are a grupo of their own): the majority decides
    votes: dict[int, list[bool]] = {}
    for u, un in out_units:
        if un.grupo is not None:
            votes.setdefault(un.grupo, []).append(bool(u["small"]))
    for u, un in out_units:
        if GRUPO_SIZE and un.grupo is not None and len(votes[un.grupo]) > 1 and names[u["staff"]] not in small_staff:
            u["small"] = sum(votes[un.grupo]) * 2 > len(votes[un.grupo])

    # columns
    n = len(out_units)
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i in range(n):
        ui = out_units[i][0]
        for j in range(i + 1, n):
            uj = out_units[j][0]
            wi = HW_SMALL if ui.get("small") else HW
            wj = HW_SMALL if uj.get("small") else HW
            thr = max(0.5 * min(wi, wj), 11.0)
            dx = abs(ui["x"] - uj["x"])
            if dx > 1.4 * HW:
                continue
            same = dx < thr
            if not same and ui["staff"] == uj["staff"] and dx <= 1.2 * min(wi, wj) + 3:
                same = any(
                    abs(det.heads[a].place - det.heads[b].place) == 1 and abs(det.heads[a].x - det.heads[b].x) <= 1.25 * min(wi, wj)
                    for a in ui["heads"]
                    for b in uj["heads"]
                )
            if same and ui["staff"] == uj["staff"] and out_units[i][1].grupo is not None and out_units[i][1].grupo == out_units[j][1].grupo:
                same = False  # two stems of one grupo are never on one vertical line of a pentagrama
            if same and ui.get("small") != uj.get("small") and ui["staff"] == uj["staff"]:
                same = False  # a nota de adorno has a column of its own
            if same:
                parent[find(i)] = find(j)
    cols: dict[int, list[int]] = {}
    for i in range(n):
        cols.setdefault(find(i), []).append(i)
    col_list = sorted(cols.values(), key=lambda m: sum(out_units[i][0]["x"] for i in m) / len(m))

    # size tags
    small_col = [any(out_units[i][0].get("small") for i in m) for m in col_list]
    run: dict[int, int] = {}
    k = 0
    while k < len(col_list):
        if small_col[k]:
            j = k
            while j < len(col_list) and small_col[j]:
                j += 1
            for q in range(k, j):
                run[q] = j - k
            k = j
        else:
            k += 1
    for ci, m in enumerate(col_list):
        mixed = any(not out_units[i][0].get("small") and names[out_units[i][0]["staff"]] not in small_staff for i in m)
        for i in m:
            u, un = out_units[i]
            if u.get("small"):
                un.size = "sm" if run[ci] > MAX_RUN or mixed else "gr"

    # repairs the validator would refuse: two stems of one grupo on one vertical line of one pentagrama are two grupos; a grupo of one unit with
    # no counts is no grupo
    next_id = max([un.grupo or 0 for _, un in out_units] + [0]) + 1
    for m in col_list:
        seen_g: dict[tuple[int, int], Unit] = {}
        for i in sorted(m, key=lambda i: out_units[i][0]["x"]):
            u, un = out_units[i]
            if un.grupo is None:
                continue
            key = (un.grupo, u["staff"])
            if key in seen_g:
                un.grupo = next_id
                next_id += 1
                un.counts = (max(un.counts or (0, 0)), 0) if False else None
            else:
                seen_g[key] = un
    sizes_g: dict[int, int] = {}
    for _, un in out_units:
        if un.grupo is not None:
            sizes_g[un.grupo] = sizes_g.get(un.grupo, 0) + 1
    for _, un in out_units:
        if un.grupo is not None and sizes_g[un.grupo] == 1 and (un.counts is None or un.counts == (0, 0)):
            un.grupo, un.counts = None, None
        if un.grupo is not None and un.stem is None:
            un.stem = "up"
    items: list[tuple[float, int, object]] = []
    for ci, m in enumerate(col_list):
        parts: dict[str, list[Unit]] = {}
        for i in sorted(m, key=lambda i: (bool(out_units[i][0]["again"]), min(det.heads[hi].place for hi in out_units[i][0]["heads"]), out_units[i][0]["up"] is not True)):
            u, un = out_units[i]
            parts.setdefault(names[u["staff"]], []).append(un)
        xc = sum(out_units[i][0]["x"] for i in m) / len(m)
        for staff, us in parts.items():  # a `=` head needs its first head in a unit of a grupo of this part, and its own grupo
            for k, un in enumerate(us):
                if any(h.again for h in un.heads):
                    ok = un.grupo is not None
                    bad = [h for h in un.heads if h.again and not (ok and any(o.grupo is not None and any(g.name == h.name and not g.again for g in o.heads) for o in us[:k]))]
                    un.heads = [h for h in un.heads if h not in bad]
            parts[staff] = [un for un in us if un.heads]
        parts = {s_: v for s_, v in parts.items() if v}
        if not parts:
            continue
        colobj = Column(parts={s: parts[s] for s in names if s in parts})
        colobj.x = xc
        items.append((xc, 4, colobj))
    for bx, kind in det.bars:
        if x0 - 2 < bx:
            items.append((bx, 3, Mark("bar", None, kind if bars_kinds and kind in BAR_KINDS else None)))
    items.sort(key=lambda t: (t[0], t[1]))
    lines: list = []
    if det.first:
        for s in staves:
            if s.clef in BOTTOM_LINE:
                lines.append(Mark("clef", s.name, s.clef))
        if given.key not in ("0", 0, None):
            lines.append(Mark("key", None, given.key))
    cl_in = {s.name: s.clef for s in staves}
    for si, cx, cname in det.clefs:
        if si < len(names) and cname != cl_in[names[si]] and cname in BOTTOM_LINE:
            items.append((cx, 2, Mark("clef", names[si], cname)))
    items.sort(key=lambda t: (t[0], t[1]))
    lines += [it for _, _, it in items]
    if det.clefs:  # the heads after a clef are read with it: the same places, other letters
        cur = {s.name: s.clef for s in staves}
        for ln in lines:
            if isinstance(ln, Mark):
                if ln.kind == "clef" and ln.staff and ln.value in BOTTOM_LINE:
                    cur[ln.staff] = ln.value
                continue
            for staff, us in ln.parts.items():
                for un in us:
                    for hd in un.heads:
                        if hasattr(hd, "_place") and cur.get(staff) in BOTTOM_LINE:
                            hd.letter, hd.octave = head_name(hd._place, cur[staff])
    return Annotation(staves=staves, key=given.key, lines=lines)
