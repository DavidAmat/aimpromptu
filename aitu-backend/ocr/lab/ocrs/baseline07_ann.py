"""A page record of the 07 reader (``baseline07_page``) -> the annotation of one crop (08-annotation-format.md). Pure: no network, no PDF.

1. **The crop on the reader's page.** The crop's box is in pixels of the page drawn at ``crop.dpi``; the record's pixels are
   ``pt_px`` per PDF point, so one factor ``pt_px * 72 / dpi`` maps one onto the other.
2. **The pentagramas.** The reader's pentagramas whose middle stands inside the box, from top to bottom, take the names of the
   context line in order (small ones with small ones). The system is the reader's system that holds them.
3. **The compases.** The reader's bar lines cut its system into compases; a compás is in the crop when at least half of it is inside
   the box (the box has a margin, so a piece of the compás before or after is left out). Only heads and marks between the first and
   the last bar line of those compases are written; the bar line at the left edge is not.
4. **Columns.** Units (the reader's chords: the heads of one stem in one pentagrama, or a head with no stem) stand on one vertical line
   when their heads stand within :data:`ALIGNED_SS` staff spaces, or within :data:`SAME_X_SS` (:data:`SAME_TIME_X_SS` from the first unit
   of the column: two voices a second apart) when the reader gave them the same time. The x of a unit is that of the heads on the usual side
   of its stem.
5. **Heads** are named from the reader's **place** on the pentagrama with the clef in force *in the annotation* (the context line, then the
   ``clef`` marks written), never from the reader's pitch: a reader that believes another clef keeps its heads where it saw them.

Where a translation needs a guess, the guess is the kindest to the reader (each one says so where it is made).
"""

from __future__ import annotations

from aitu_ocr.annotation import Annotation, Column, Head, Mark, Unit, parse, write
from aitu_ocr.annotation.model import BEAMS, FIGURES, LETTERS
from aitu_ocr.annotation.places import BOTTOM_LINE

SIGN = {1: "#", -1: "b", 0: "n", 2: "x", -2: "bb"}
ALIGNED_SS = 0.3  # heads this close in x are on one vertical line (heads printed on one line stand 0.1 apart on the reader's pages) ...
SAME_X_SS = 0.6  # ... and this close when the reader gave them one time, or one of them is small (a staggered print of a run against a tuplet stands 0.4 apart)
SAME_TIME_X_SS = 1.6  # and this close when the reader gave them one time (heads of two voices a second apart stand side by side)
IN_COMPAS = 0.5  # share of a compás inside the box for the compás to be in the crop
OCTAVA_BEFORE_SS = 0.5  # the reader counts a head under an octava line from this far left of its number ...
OCTAVA_AFTER_SS = 1.2  # ... to this far past the end of a line with no hook (``assembly.octava_of``)
NO_CLOSING_BAR_SS = 2.0  # a system whose last bar line stands this far before its end has an open last compás


def head_name(place: int, clef: str) -> tuple[str, int]:
    """The letter and octave of a head at ``place`` (0 the bottom line) on a pentagrama with ``clef``."""
    letter, octave = BOTTOM_LINE[clef]
    step = octave * 7 + LETTERS.index(letter) + place
    return LETTERS[step % 7], step // 7


def key_text(k: int) -> str:
    return "0" if k == 0 else f"{k}#" if k > 0 else f"{-k}b"


def figure_of(f: int | None) -> int:
    """The reader's figure as a figure of the format (a breve as a redonda, 128 as 64; unknown as a negra)."""
    if f in FIGURES:
        return f
    if f is None:
        return 4
    return 1 if f < 1 else 64


def unit_x(u: dict) -> float:
    """The x of the heads on the usual side of the stem: left of a stem up, right of a stem down (a second puts one head on the other side)."""
    xs = sorted(h["x"] for h in u["heads"])
    if u.get("stem") is not None and u.get("up") is True:
        return xs[0]
    if u.get("stem") is not None and u.get("up") is False:
        return xs[-1]
    return xs[len(xs) // 2]


# ------------------------------------------------------------------ where the crop stands on the reader's page


def crop_region(record: dict, box: list[int], dpi: int, ctx_staves: list[tuple[str, bool]]) -> dict | None:
    """The part of the reader's page that the crop shows: ``{"system", "staff_of": {pentagrama: name}, "lo", "hi", "bars", "f"}``;
    None when no pentagrama of the reader stands in the box. ``ctx_staves``: (name, small) from top to bottom."""
    f = record["pt_px"] * 72.0 / dpi
    x0, y0, x1, y1 = (v * f for v in box)
    pents = record["pentagramas"]
    inside = [i for i, p in enumerate(pents) if y0 <= (p["top"] + p["bottom"]) / 2 <= y1]
    if not inside:
        return None
    systems = record["systems"]
    best = max(range(len(systems)), key=lambda k: len(set(systems[k]["staffs"]) & set(inside)), default=None)
    if best is None or not set(systems[best]["staffs"]) & set(inside):
        return None
    s = systems[best]
    inside.sort(key=lambda i: pents[i]["top"])
    staff_of: dict[int, str] = {}
    for small in (False, True):
        names = [n for n, sm in ctx_staves if sm == small]
        mine = [i for i in inside if pents[i]["small"] == small]
        staff_of.update(zip(mine, names))
    sp = record["space"]
    bounds = [(s["x0"], False)] + [(b, True) for b in s["bars"] if s["x0"] + sp < b]
    if bounds[-1][0] < s["x1"] - NO_CLOSING_BAR_SS * sp:
        bounds.append((s["x1"], False))
    picked = []
    for (a, _), (b, _) in zip(bounds, bounds[1:]):
        if b > a and (min(b, x1) - max(a, x0)) / (b - a) >= IN_COMPAS:
            picked.append((a, b))
    if picked:
        lo, hi = picked[0][0], picked[-1][1]
    else:  # no compás is half inside (the reader found no bar line where the crop has one): the box itself
        lo, hi = x0, x1
    bars = [b for b, real in bounds if real and lo < b <= hi + 0.5]
    return {"system": best, "staff_of": staff_of, "lo": lo, "hi": hi, "bars": bars, "f": f}


# ------------------------------------------------------------------ grupos on the whole page


def page_counts(record: dict, use_levels: bool = True) -> dict[int, tuple[int, int]]:
    """id(unit) -> the líneas gruesas on the left and right of its stem, for every unit of a grupo of the page.

    The counts are those of the short form on the **whole** grupo of the page (so a grupo that the crop cuts keeps its counts at the cut),
    replaced by the counts the reader measured at the stem tip (``levels``) when they agree with the figure (the larger count is the
    figure's). A grupo of one stem keeps only measured counts that agree with its figure; else it is no grupo (its figure has the flags)."""
    groups: dict[int, list[dict]] = {}
    for u in record["units"]:
        if u.get("beam") is not None:
            groups.setdefault(u["beam"], []).append(u)
    out: dict[int, tuple[int, int]] = {}
    for units in groups.values():
        stems: dict = {}
        for u in sorted(units, key=unit_x):
            stems.setdefault(u["stem"] if u["stem"] is not None else id(u), []).append(u)
        order = list(stems.values())
        n = [BEAMS.get(figure_of(us[0]["figure"]), 0) for us in order]
        for i, us in enumerate(order):
            if len(order) == 1:
                short = None
            elif i == 0:
                short = (0, n[0])
            elif i == len(order) - 1:
                short = (n[i], 0)
            else:
                short = (min(n[i], n[i - 1]), min(n[i], n[i + 1]))
                if max(short) < n[i]:  # a short línea gruesa in the middle: toward a dotted neighbour on the left, else to the right
                    short = (n[i], short[1]) if order[i - 1][0]["dots"] else (short[0], n[i])
            lv = us[0].get("levels")
            measured = tuple(lv) if use_levels and lv is not None and max(lv) == n[i] and n[i] > 0 else None
            if len(order) == 1 and not (lv is not None and n[i] > 0 and max(lv) == n[i]):
                continue
            counts = measured or short
            for u in us:
                out[id(u)] = counts
    return out


# ------------------------------------------------------------------ the annotation


def annotate(record: dict, crop, use_levels: bool = True) -> Annotation | None:
    """The annotation of ``crop`` (a ``Crop``, or anything with ``box``, ``dpi`` and ``ctx``) from the page record. None when the reader
    has no pentagrama in the box."""
    given = parse(f"ann 1\n{crop.ctx.strip()}\n")
    region = crop_region(record, crop.box, crop.dpi, [(s.name, s.small) for s in given.staves])
    if region is None:
        return None
    sp = record["space"]
    lo, hi, staff_of = region["lo"], region["hi"], region["staff_of"]
    system = record["systems"][region["system"]]
    inside = lambda x: lo < x < hi  # noqa: E731
    units = [u for u in record["units"] if u["system"] == region["system"] and u["pentagrama"] in staff_of and inside(unit_x(u))]
    counts = page_counts(record, use_levels)

    # columns: (x, [units])
    columns: list[tuple[float, list[dict]]] = []
    for u in sorted(units, key=unit_x):
        x = unit_x(u)
        if columns:
            cx, cus = columns[-1]
            timed = not u["grace"] and any(v["time"] == u["time"] and not v["grace"] for v in cus)
            # a small head (sm) stands on the line of a big one by its edge, so its middle stands up to half a space off
            loose = timed or u["small"] or cus[-1]["small"]
            near = x - cus[-1]["_x"] <= (SAME_X_SS if loose else ALIGNED_SS) * sp
            same_time = timed and x - cx <= SAME_TIME_X_SS * sp
            if near or same_time:
                u["_x"] = x
                cus.append(u)
                continue
        u["_x"] = x
        columns.append((x, [u]))

    # marks: (x, rank, Mark); the rank orders marks at one x (clefs, then the armadura, then the rest)
    marks: list[tuple[float, float, Mark]] = []
    for b in region["bars"]:
        marks.append((b, 3, Mark("bar")))  # the kind of a bar line is never known: the reader keeps one x per bar line
    for pent, x, clef in system["clefs"]:
        if pent in staff_of and inside(x):
            marks.append((x, 0, Mark("clef", staff_of[pent], clef)))
    if system["key"] and system["key_x"] is not None and inside(system["key_x"]):
        marks.append((system["key_x"], 1, Mark("key", None, key_text(system["key"]))))
    for x, k in system["key_changes"]:
        if inside(x):
            marks.append((x, 3.5, Mark("key", None, key_text(k))))  # a change printed after the bar line where it starts
    for o in record["octavas"]:
        if o["pentagrama"] not in staff_of:
            continue
        kind = ("8v" if o["octaves"] == 1 else "15m") + ("a" if o["above"] else "b")
        if o["start"] and inside(o["x0"] - OCTAVA_BEFORE_SS * sp):
            marks.append((o["x0"] - OCTAVA_BEFORE_SS * sp, 2, Mark(kind, staff_of[o["pentagrama"]], "start")))
        end_x = o["x1"] + (0.0 if o.get("hook") else OCTAVA_AFTER_SS * sp)
        if o["end"] and inside(end_x):
            marks.append((end_x, 2, Mark(kind, staff_of[o["pentagrama"]], "end")))

    trill_of: dict[int, dict] = {}  # reader head -> its trill sign
    for g in record["trills"]:
        for h in g["heads"]:
            trill_of[h] = g
    col_xs = [x for x, _ in columns]
    for g in record["trills"]:
        mine = [u for _, cus in columns for u in cus if any(h["head"] in g["heads"] for h in u["heads"])]
        if not mine or g["x1"] is None or g["goes_on"] or not inside(g["x1"]):
            continue
        u = mine[0]
        after = [x for x in col_xs if u["_x"] < x <= g["x1"]]
        if after:  # the wavy line goes on past the next column: its end is a mark
            marks.append((g["x1"], 2, Mark("zzend", staff_of[u["pentagrama"]])))

    grupo_ids: dict[int, int] = {}
    number_ids: dict[int, int] = {}
    order = [s.name for s in given.staves]
    clefs = {s.name: s.clef for s in given.staves}
    items = [(x, 4, c) for x, c in columns] + list(marks)
    items.sort(key=lambda t: (t[0], t[1]))
    lines: list = []
    for _, _, item in items:
        if isinstance(item, Mark):
            if item.kind == "clef":
                clefs[item.staff] = item.value
            lines.append(item)
            continue
        parts: dict[str, list[Unit]] = {}
        # One reader head on two stems (two chords): `=` only when both stems end on a grupo (section 5.4); else the head is written once, in
        # the unit of the grupo, or in the first unit. The order of the units says which one holds the head itself: the unit with the lowest
        # head, then the stem up (the way of the examples of the dataset; the other order would move the head's figure to the other stem).
        ordered = sorted(item, key=lambda u: (min(h["place"] for h in u["heads"]), u["up"] is not True))
        holders: dict[tuple[int, int], list[dict]] = {}
        for u in ordered:
            for h in u["heads"]:
                holders.setdefault((u["pentagrama"], h["head"]), []).append(u)
        seen: dict[str, set[int]] = {}
        for u in ordered:
            staff = staff_of[u["pentagrama"]]
            clef = clefs[staff] if clefs[staff] in BOTTOM_LINE else "treble"
            heads = []
            for h in u["heads"]:
                hold = holders[(u["pentagrama"], h["head"])]
                if len(hold) > 1:
                    beamed = [v for v in hold if id(v) in counts]
                    if beamed and id(u) not in counts or not beamed and u is not hold[0]:
                        continue  # a plain stem (or a gancho) on a head of a grupo: the head is written once
                letter, octave = head_name(h["place"], clef)
                again = h["head"] in seen.setdefault(staff, set())
                seen[staff].add(h["head"])
                heads.append(Head(letter, octave, None if again else SIGN.get(h["sign"]), again=again))
            if not heads:
                continue
            heads.sort(key=lambda h: h.step)
            unit = Unit(heads=heads, figure=figure_of(u["figure"]), dots=min(int(u["dots"] or 0), 3))
            if u["stem"] is not None and u["up"] is not None and unit.figure > 1:
                unit.stem = "up" if u["up"] else "dn"
            if id(u) in counts:
                unit.grupo = grupo_ids.setdefault(u["beam"], len(grupo_ids) + 1)
                unit.counts = counts[id(u)]
            if u["number"]:
                unit.number = (number_ids.setdefault(u["tgroup"], len(number_ids) + 1), u["number"])
            if u["grace"]:
                unit.size = "gr/" if u["grace"] == "acc" else "gr"
            elif u["small"]:
                unit.size = "sm"
            if u["trill"]:
                kind, alter = u["trill"]
                sign = next((trill_of[h["head"]] for h in u["heads"] if h["head"] in trill_of), None)
                tag = "zz" if kind == "short" else "trzz" if sign is not None and sign["x1"] is not None else "tr"
                unit.trill = (tag, SIGN.get(alter) if alter is not None else None)
            parts.setdefault(staff, []).append(unit)
        lines.append(Column(parts={s: parts[s] for s in order if s in parts}))
    for _, cus in columns:
        for u in cus:
            u.pop("_x", None)
    return Annotation(staves=given.staves, key=given.key, lines=lines)


def annotation_text(record: dict, crop, use_levels: bool = True) -> str | None:
    ann = annotate(record, crop, use_levels)
    return None if ann is None else write(ann, counts="short")
