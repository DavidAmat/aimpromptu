"""Clutter: the things a real page holds that the format ignores (08 Phase 4, task 4.4, agent G3).

    from aitu_ocr.synth import clutter, make
    plan = clutter.plan(ann_text, rng, density=0.5)            # every kind, at random
    plan = clutter.plan(ann_text, rng, kinds={"fingering"})    # one kind alone
    s = make(ann_text, clutter=plan, ...)

`plan` returns `mei.Clutter` items placed where an engraver puts them, by the time grid of the converter (`mei._Builder`:
the onset of every column, which hand is silent when). Nothing of it is in truth: `make` labels it by class (rest, slur,
tie, dynamic, hairpin, staccato, accent, fingering, text, pedal, arpeggio, fermata, timesig, tuplet_bracket) and the truth
text is the same as without clutter. Rules that keep the truth right:

* a rest only where its pentagrama has no head and no note sounding, and never longer than the time to the next column;
* a tie only between two equal heads of one compás, and a slur never from a compás into the first head at the same height
  after the bar line (that arc would be the `~` of the format); slurs and ties that leave the crop go to the right only;
* a "3" or an "8" of text only as a number of compás, at the start of a compás above the upper pentagrama, never over a
  grupo (a "3" over a grupo is a tuplet number, an item of the format);
* fingering never on the heads: above or below, with a small offset towards the head.

`density` (0 to 1) scales how many kinds are used and how many things of each. The hints that `compose` writes as `@`
fields (`@stacc`, `@gancho`...) are not drawn here: `compose.extras(text)` gives them.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from aitu_ocr.annotation import Column, parse
from aitu_ocr.annotation.places import place

from .mei import WHOLE, Clutter, Unsupported, _Builder

KINDS = (
    "rests",
    "slurs",
    "ties",
    "dynamics",
    "hairpins",
    "articulations",
    "fingering",
    "text",
    "pedal",
    "arpeggio",
    "fermata",
    "timesig",
    "tuplet_bracket",
    "parens",
)
# how likely a kind is used when `plan` picks the kinds itself (times `density`, capped at 1)
WEIGHT = {
    "rests": 1.4,
    "slurs": 1.4,
    "ties": 0.8,
    "dynamics": 1.2,
    "hairpins": 0.8,
    "articulations": 1.2,
    "fingering": 1.4,
    "text": 0.8,
    "pedal": 0.8,
    "arpeggio": 0.6,
    "fermata": 0.3,
    "timesig": 0.3,
    "tuplet_bracket": 1.6,
    "parens": 0.6,
}
DYNAMICS = ["p", "pp", "ppp", "f", "ff", "fff", "mf", "mp", "sf", "sfz", "fz", "rf", "cresc.", "dim.", "decresc.",
            "p dolce", "sempre p", "più f"]
TEMPO = ["Allegro", "Andante sostenuto", "Lento", "Presto con fuoco", "Moderato", "Tempo I", "a tempo", "Poco più mosso",
         "Largo", "Allegro con brio", "Andantino", "Vivace", "Molto agitato", "Tempo di Valse", "Lento ma non troppo"]
WORDS = ["dolce", "legato", "con anima", "sotto voce", "rubato", "smorzando", "poco rit.", "rit.", "accel.", "espress.",
         "leggiero", "con forza", "sostenuto", "con fuoco", "molto legato", "simile", "sempre legato", "rallent.",
         "morendo", "calando", "poco a poco", "ossia", "con dolore", "a tempo", "tranquillo", "mezza voce", "con 8va"]
NUMBERS = ["3", "8", "10", "20", "30", "40", "50", "60", "70", "80", "90", "100", "101", "105", "108", "110", "120",
           "130", "200", "203", "38", "53", "83", "13", "18", "33", "88"]
OTHER_TEXT = ["Op. 10", "No. 3", "Op. 28 No. 20", "MM 100", "(1830)", "Coda", "Trio", "Fine", "D.C. al Fine", "Var. 10",
              "loco", "Ped. 8", "Do 3"]
METERS = [("2", "4"), ("3", "4"), ("4", "4"), ("6", "8"), ("3", "8"), ("2", "2"), ("12", "8"), ("9", "8"), ("common", ""),
          ("cut", "")]
ARTICS = ["stacc", "stacc", "stacc", "acc", "ten", "marc", "stacciss", "stacc acc", "ten stacc"]


def _ok_render_polyline() -> bool:
    """The tuplet bracket is an SVG polyline: drawn only when `render.patch` gives polylines a stroke (else it is a label
    with no ink, and the kind is left out)."""
    from . import render

    return "stroke" in render.patch('<svg><polyline points="0,0 1,1"/></svg>').split("<polyline", 1)[-1].split(">", 1)[0]


@dataclass
class _U:
    li: int  # index in ann.lines
    part: str
    ui: int
    unit: object
    seg: int  # target measure index
    t: int
    places: list[int]

    @property
    def line(self) -> int:  # the line of the truth text
        return self.li + 3

    @property
    def ref(self) -> str:
        return f"{{unit:{self.line}:{self.part}:{self.ui}}}"

    @property
    def grace(self) -> bool:
        return self.unit.size in ("gr", "gr/")


@dataclass
class _Col:
    li: int
    col: Column
    seg: int
    t: int
    t_next: int
    grace: bool
    first: bool  # first column of its measure
    units: list[_U] = field(default_factory=list)


class _Info:
    """The annotation with the time grid of the converter."""

    def __init__(self, ann):
        self.ann = ann
        b = self.b = _Builder(ann, None, None, None, None)
        b.build()
        self.names = b.names
        self.n = b.n
        self.has_left = b.left_m is not None
        self.has_right = b.right_m is not None
        self.first_of_line = b.first_of_line
        self.nseg = len(b.segments)
        self.cols: list[_Col] = []
        self.units: list[_U] = []
        for si, seg in enumerate(b.segments):
            mid = b.target_m[si].id
            cols = [(i, x) for i, x in seg["items"] if isinstance(x, Column)]
            for k, (i, col) in enumerate(cols):
                t = b.col_time[i]
                t_next = b.col_time[cols[k + 1][0]] if k + 1 < len(cols) else b.measure_end[mid]
                grace = all(u.size in ("gr", "gr/") for us in col.parts.values() for u in us)
                c = _Col(i, col, si, t, t_next, grace, k == 0)
                for part, us in col.parts.items():
                    clef = b.clef_at[i][part]
                    for ui, u in enumerate(us):
                        uu = _U(i, part, ui, u, si, t, [place(h, clef) for h in u.heads])
                        c.units.append(uu)
                        self.units.append(uu)
                self.cols.append(c)

    def sounding(self, si: int, staff: str, t0: int, t1: int) -> bool:
        """A note of `staff` sounds somewhere in [t0, t1) of measure `si`."""
        mid = self.b.target_m[si].id
        for ly in self.b.layers[mid][staff]:
            for e in ly.events:
                if e.dur > 0 and e.t < t1 and e.t + e.dur > t0:
                    return True
        return False

    def staff_units(self, staff: str, *, grace=False) -> list[_U]:
        return [u for u in self.units if u.part == staff and (grace or not u.grace)]

    def first_units(self) -> set[tuple[int, str]]:
        """(line index, staff) of the first column of each staff in each measure."""
        out, seen = set(), set()
        for u in self.units:
            if (u.seg, u.part) not in seen:
                seen.add((u.seg, u.part))
                out.add((u.li, u.part))
        return out


def _count(rng, n: int, p: float, at_least: int = 0) -> int:
    if n <= 0:
        return 0
    return max(min(at_least, n), int(rng.binomial(n, min(1.0, max(0.0, p)))))


def _pick(rng, items: list, k: int) -> list:
    if k <= 0 or not items:
        return []
    idx = rng.choice(len(items), size=min(k, len(items)), replace=False)
    return [items[i] for i in sorted(idx)]


def _place_attr(info: _Info, u: _U, rng) -> str:
    """Above for the upper pentagrama, below for the lower one (sometimes the other side)."""
    top = info.names.index(u.part) == 0
    above = top if rng.random() < 0.85 else not top
    return "above" if above else "below"


# ---------------------------------------------------------------------------------------------------------- the kinds


REST_VALUES = sorted(((WHOLE // f * (3 if d else 2) // 2, f, d) for f in (1, 2, 4, 8, 16, 32) for d in (0, 1)
                     if not (f == 1 and d)), reverse=True)


def _rest_figure(gap: int, rng) -> tuple[int, int] | None:
    """The longest rest (figure, dots) that fits in `gap` ticks (a dotted one only half of the time)."""
    for value, f, d in REST_VALUES:
        if value <= gap and (not d or rng.random() < 0.5):
            return f, d
    return None


def _gap(info: _Info, ci: int, staff: str) -> bool:
    """Column `ci` leaves `staff` silent: no head of it (also none of a cross-staff stem) and nothing of it sounding until
    the next column; not a grace column nor the column just before one."""
    c = info.cols[ci]
    if c.grace or (ci + 1 < len(info.cols) and info.cols[ci + 1].grace and info.cols[ci + 1].seg == c.seg):
        return False
    if staff in c.col.parts:
        return False
    if any(len(info.b.host_parts.get(info.b.unit_elem[(u.li, u.part, u.ui)], [])) > 1 for u in c.units):
        return False
    return not info.sounding(c.seg, staff, c.t, c.t_next)


def rests(info: _Info, rng, density: float) -> list[Clutter]:
    """Silencios in the gaps of a hand (between the units of a grupo too, when its pentagrama leaves a column empty) and
    at the end of a compás. A run of silent columns is filled with few, long rests (an engraver's choice: a hand that is
    silent for a negra gets one negra rest, not one rest per column)."""
    out = []
    runs = []  # (staff, [column indices]) of consecutive silent columns of one compás
    for staff in info.names:
        cur: list[int] = []
        for ci, c in enumerate(info.cols):
            marks = cur and any(not isinstance(x, Column) for x in info.ann.lines[info.cols[cur[-1]].li + 1:c.li])
            if cur and (info.cols[cur[-1]].seg != c.seg or not _gap(info, ci, staff) or marks):
                runs.append((staff, cur))
                cur = []
            if _gap(info, ci, staff):
                cur.append(ci)
        if cur:
            runs.append((staff, cur))
    for staff, run in _pick(rng, runs, _count(rng, len(runs), 0.35 + 0.6 * density, at_least=1)):
        end = info.cols[run[-1]].t_next
        cursor = info.cols[run[0]].t
        for ci in run:
            c = info.cols[ci]
            if c.t < cursor:
                continue
            fig = _rest_figure(end - c.t, rng)
            if not fig:
                continue
            f, dots = fig
            d = f' dots="{dots}"' if dots else ""
            out.append(Clutter("note", f'<rest dur="{f}"{d}/>', staff=staff, line=c.li + 3))
            cursor = c.t + (WHOLE // f) * (3 if dots else 2) // 2
    # at the end of a compás (a hand that stops before the bar line)
    for si in range(info.nseg):
        for staff in info.names:
            if rng.random() < 0.25 * density or (not out and si == info.nseg - 1 and staff == info.names[-1]):
                f = int(rng.choice([4, 8, 8, 16, 2]))
                out.append(Clutter("note", f'<rest dur="{f}"/>', staff=staff, line=None, measure=si))
    return out


def _slur_ok(info: _Info, a: _U, b: _U) -> bool:
    """Not an arc that the format would read as a `~`: from one compás into the first head at the same height after the
    bar line."""
    if b.seg != a.seg and (b.li, b.part) in info.first_units():
        steps = {h.step for h in a.unit.heads}
        if any(h.step in steps for h in b.unit.heads):
            return False
    return True


def slurs(info: _Info, rng, density: float) -> list[Clutter]:
    """Ligaduras over 2 to 8 units of one pentagrama; some leave the crop to the right or come from the left."""
    out = []
    for staff in info.names:
        us = info.staff_units(staff)
        if len(us) < 2:
            continue
        n = _count(rng, max(1, len(us) // 4), 0.35 + 0.5 * density, at_least=1 if staff == info.names[0] else 0)
        for _ in range(n):
            i = int(rng.integers(0, len(us) - 1))
            j = min(len(us) - 1, i + int(rng.integers(1, 8)))
            a, b = us[i], us[j]
            if a.li == b.li or not _slur_ok(info, a, b):
                continue
            curv = "" if rng.random() < 0.6 else f' curvedir="{rng.choice(["above", "below"])}"'
            out.append(Clutter("control", f'<slur startid="#{a.ref}" endid="#{b.ref}"{curv}/>', measure=a.seg))
        # a slur that leaves the crop to the right
        if info.has_right and rng.random() < 0.5 * density + 0.1:
            a = us[int(rng.integers(max(0, len(us) - 4), len(us)))]
            m = info.nseg - a.seg
            out.append(Clutter("control", f'<slur startid="#{a.ref}" tstamp2="{m}m+{1 + rng.integers(1, 3)}" '
                                          f'staff="{info.n[staff]}"/>', measure=a.seg))
        # a slur from the left neighbour into a unit that is not the first of its pentagrama
        if info.has_left and rng.random() < 0.4 * density:
            later = [u for u in us if (u.li, u.part) not in info.first_units() and u.seg == 0]
            if later:
                b = later[int(rng.integers(0, min(4, len(later))))]
                out.append(Clutter("control", f'<slur tstamp="1.5" staff="{info.n[staff]}" endid="#{b.ref}"/>',
                                   measure="left"))
    return out


def _head_ref(info: _Info, u: _U, hi: int) -> str:
    return info.b._head_id((u.li, u.part, u.ui), hi)


def ties(info: _Info, rng, density: float) -> list[Clutter]:
    """Ligaduras of prolongación between two equal heads of one compás (the next unit of the pentagrama that holds the
    same head); some leave the crop to the right."""
    out = []
    cands = []
    for staff in info.names:
        us = info.staff_units(staff)
        for a, b in zip(us, us[1:]):
            if a.seg != b.seg or a.li == b.li:
                continue
            for hi, h in enumerate(a.unit.heads):
                if h.again:
                    continue
                for hj, g in enumerate(b.unit.heads):
                    if not g.again and g.step == h.step:
                        cands.append((a, hi, b, hj))
    for a, hi, b, hj in _pick(rng, cands, _count(rng, len(cands), 0.3 + 0.6 * density, at_least=1)):
        out.append(Clutter("control", f'<tie startid="#{_head_ref(info, a, hi)}" endid="#{_head_ref(info, b, hj)}"/>',
                           measure=a.seg))
    if info.has_right and rng.random() < 0.3 + 0.3 * density:
        last = [u for u in info.units if u.seg == info.nseg - 1 and not u.grace]
        if last:
            u = last[-1]
            out.append(Clutter("control", f'<tie startid="#{_head_ref(info, u, 0)}" tstamp2="1m+1"/>', measure=u.seg))
    return out


def dynamics(info: _Info, rng, density: float) -> list[Clutter]:
    """p, f, mf, sf, "cresc." as text... under the upper pentagrama (between the staves) or under the lower one."""
    out = []
    us = [u for u in info.units if not u.grace]
    for u in _pick(rng, us, _count(rng, max(1, len(us) // 5), 0.3 + 0.5 * density, at_least=1)):
        top = info.names.index(u.part) == 0
        where = "below" if top or rng.random() < 0.7 else "above"
        txt = DYNAMICS[int(rng.integers(0, len(DYNAMICS)))]
        out.append(Clutter("control", f'<dynam staff="{info.n[u.part]}" place="{where}" startid="#{u.ref}">{txt}</dynam>',
                           measure=u.seg))
    return out


def hairpins(info: _Info, rng, density: float) -> list[Clutter]:
    """< and > over 2 to 6 units, under the upper pentagrama (or under the lower one)."""
    out = []
    for staff in info.names:
        us = info.staff_units(staff)
        if len(us) < 2 or rng.random() > 0.4 + 0.5 * density:
            continue
        i = int(rng.integers(0, len(us) - 1))
        j = min(len(us) - 1, i + int(rng.integers(1, 6)))
        if us[i].li == us[j].li:
            continue
        form = "cres" if rng.random() < 0.5 else "dim"
        where = "below" if staff == info.names[0] or rng.random() < 0.6 else "above"
        out.append(Clutter("control", f'<hairpin form="{form}" staff="{info.n[staff]}" place="{where}" '
                                      f'startid="#{us[i].ref}" endid="#{us[j].ref}"/>', measure=us[i].seg))
    return out


def articulations(info: _Info, rng, density: float) -> list[Clutter]:
    """Picados and accents on units, preferably on units with a puntillo (picado against puntillo)."""
    out = []
    us = [u for u in info.units if not u.grace and (u.li, u.part, u.ui) not in info.b.merged]
    dotted = [u for u in us if u.unit.dots]
    k = _count(rng, len(us), 0.15 + 0.4 * density, at_least=1)
    chosen = {(u.li, u.part, u.ui): u for u in _pick(rng, us, k)}
    for u in dotted:
        if rng.random() < 0.6:
            chosen[(u.li, u.part, u.ui)] = u
    for u in chosen.values():
        a = ARTICS[int(rng.integers(0, len(ARTICS)))]
        out.append(Clutter("attr", f'artic="{a}"', unit=(u.line, u.part, u.ui)))
    return out


def fingering(info: _Info, rng, density: float) -> list[Clutter]:
    """Numbers 1 to 5 above and below the heads, some close to the head (a small offset towards it), some for every
    head of a chord."""
    out = []
    us = [u for u in info.units if not u.grace]
    for u in _pick(rng, us, _count(rng, len(us), 0.2 + 0.5 * density, at_least=1)):
        where = _place_attr(info, u, rng)
        stem = info.b.side(u.li, u.part, u.unit)
        n = len(u.unit.heads) if (len(u.unit.heads) > 1 and rng.random() < 0.5) else 1
        digits = [str(int(d)) for d in rng.integers(1, 6, size=n)]
        extra = ""
        # close to the head: only on the side away from the stem, with a staff space left free
        if rng.random() < 0.5 and n == 1:
            if where == "above" and stem != "up":
                gap = 8 - max(u.places)
                if gap > 4:
                    extra = f' vo="{-(gap - 4)}"'
            elif where == "below" and stem != "dn":
                gap = min(u.places)
                if gap > 4:
                    extra = f' vo="{gap - 4}"'
        for d in digits:
            out.append(Clutter("control", f'<fing staff="{info.n[u.part]}" place="{where}" startid="#{u.ref}"{extra}>'
                                          f'{d}</fing>', measure=u.seg))
    return out


def text(info: _Info, rng, density: float) -> list[Clutter]:
    """Tempo words at the start, words with "o" in them, numbers with "0", numbers of compás ("3", "8" too) at the start
    of a compás above the upper pentagrama."""
    out = []
    top = info.n[info.names[0]]
    if rng.random() < 0.3 + 0.4 * density:
        w = TEMPO[int(rng.integers(0, len(TEMPO)))]
        out.append(Clutter("control", f'<dir staff="{top}" place="above" tstamp="1"><rend fontweight="bold">{w}</rend>'
                                      "</dir>", measure=0))
    for si in range(info.nseg):
        if rng.random() < 0.25 + 0.3 * density:
            num = NUMBERS[int(rng.integers(0, len(NUMBERS)))]
            out.append(Clutter("control", f'<dir staff="{top}" place="above" tstamp="0"><rend fontsize="small">{num}'
                                          "</rend></dir>", measure=si))
    us = [u for u in info.units if not u.grace]
    for u in _pick(rng, us, _count(rng, max(1, len(us) // 6), 0.3 + 0.5 * density, at_least=1)):
        pool = WORDS if rng.random() < 0.8 else OTHER_TEXT
        w = pool[int(rng.integers(0, len(pool)))]
        style = ' fontstyle="italic"' if rng.random() < 0.8 else ""
        where = "below" if u.part == info.names[0] else ("above" if rng.random() < 0.5 else "below")
        out.append(Clutter("control", f'<dir staff="{info.n[u.part]}" place="{where}" startid="#{u.ref}">'
                                      f"<rend{style}>{w}</rend></dir>", measure=u.seg))
    return out


def pedal(info: _Info, rng, density: float) -> list[Clutter]:
    """Ped. and * under the lowest pentagrama."""
    out = []
    staff = info.names[-1] if len(info.names) < 3 else info.names[1]
    us = info.staff_units(staff) or [u for u in info.units if not u.grace]
    if not us:
        return out
    i = 0
    while i < len(us):
        if rng.random() < 0.5 + 0.4 * density:
            u = us[i]
            out.append(Clutter("control", f'<pedal dir="down" staff="{info.n[staff]}" startid="#{u.ref}"/>',
                               measure=u.seg))
            j = i + int(rng.integers(1, 5))
            if j < len(us) and us[j].seg == u.seg and us[j].li != u.li:
                out.append(Clutter("control", f'<pedal dir="up" staff="{info.n[staff]}" startid="#{us[j].ref}"/>',
                                   measure=us[j].seg))
            i = j + 1
        else:
            i += int(rng.integers(2, 6))
    return out


def arpeggio(info: _Info, rng, density: float) -> list[Clutter]:
    """The wavy arpegio sign before chords (sometimes across the two pentagramas of one column)."""
    out = []
    chords = [u for u in info.units if len(u.unit.heads) > 1 and not u.grace
              and (u.li, u.part, u.ui) not in info.b.merged]
    for u in _pick(rng, chords, _count(rng, len(chords), 0.3 + 0.6 * density, at_least=1)):
        refs = [u]
        if rng.random() < 0.3:
            refs += [v for v in info.units if v.li == u.li and v.part != u.part and len(v.unit.heads) > 1
                     and (v.li, v.part, v.ui) not in info.b.merged][:1]
        plist = " ".join(f"#{v.ref}" for v in refs)
        arrow = ' arrow="true"' if rng.random() < 0.1 else ""
        out.append(Clutter("control", f'<arpeg plist="{plist}" startid="#{u.ref}"{arrow}/>', measure=u.seg))
    return out


def fermata(info: _Info, rng, density: float) -> list[Clutter]:
    """Calderones above the upper pentagrama, below the lower one."""
    out = []
    us = [u for u in info.units if not u.grace]
    for u in _pick(rng, us, _count(rng, max(1, len(us) // 8), 0.3 + 0.4 * density, at_least=1)):
        where = "above" if info.names.index(u.part) == 0 else "below"
        out.append(Clutter("control", f'<fermata staff="{info.n[u.part]}" place="{where}" startid="#{u.ref}"/>',
                           measure=u.seg))
    return out


def timesig(info: _Info, rng, density: float) -> list[Clutter]:
    """A time signature after a bar line (or after the clefs and the armadura at the start of a línea), in every
    pentagrama."""
    out = []
    # the meter changes the beats of the `tstamp2` that ends a wavy line at the end of a compás: none before a trzz
    trzz = [u.seg for u in info.units if u.unit.trill and u.unit.trill[0] == "trzz"]
    firsts = [c for c in info.cols if c.first and not c.grace and (c.seg > 0 or info.has_left or info.first_of_line)
              and not any(c.seg <= s for s in trzz)]
    for c in _pick(rng, firsts, max(1, _count(rng, len(firsts), 0.3 * density))):
        count, unit = METERS[int(rng.integers(0, len(METERS)))]
        xml = f'<meterSig sym="{count}"/>' if not unit else f'<meterSig count="{count}" unit="{unit}"/>'
        for staff in info.names:
            out.append(Clutter("note", xml, staff=staff, line=c.li + 3))
    return out


def tuplet_bracket(info: _Info, rng, density: float) -> list[Clutter]:
    """The bracket of a printed number (`t` tag) over a grupo, where the converter draws the number alone."""
    if not _ok_render_polyline():
        return []
    out = []
    groups: dict[int, list[_U]] = {}
    for u in info.units:
        if u.unit.number is not None:
            groups.setdefault(u.unit.number[0], []).append(u)
    for tid, us in groups.items():
        if rng.random() > 0.5 + 0.5 * density:
            continue
        staff, n = info.n[us[0].part], us[0].unit.number[1]
        out.append(Clutter("control", f'<tupletSpan startid="#{us[0].ref}" endid="#{us[-1].ref}" num="{n}" numbase="{n}" '
                                      f'staff="{staff}" num.visible="false" bracket.visible="true"/>', measure=us[0].seg))
    return out


def parens(info: _Info, rng, density: float) -> list[Clutter]:
    """Parentheses (or brackets) around printed signs (the sign stays an item of the format)."""
    out = []
    cands = [(u, hi) for u in info.units for hi, h in enumerate(u.unit.heads) if h.sign and not h.again]
    for u, hi in _pick(rng, cands, _count(rng, len(cands), 0.2 + 0.4 * density, at_least=1)):
        enc = "paren" if rng.random() < 0.85 else "brack"
        out.append(Clutter("attr", f'enclose="{enc}"', unit=(u.line, u.part, u.ui, hi)))
    return out


FUNCS = {
    "rests": rests,
    "slurs": slurs,
    "ties": ties,
    "dynamics": dynamics,
    "hairpins": hairpins,
    "articulations": articulations,
    "fingering": fingering,
    "text": text,
    "pedal": pedal,
    "arpeggio": arpeggio,
    "fermata": fermata,
    "timesig": timesig,
    "tuplet_bracket": tuplet_bracket,
    "parens": parens,
}


def plan(ann_text, rng, density: float = 0.5, kinds=None) -> list[Clutter]:
    """A random, musically placed set of clutter for `ann_text` (text or `Annotation`). `kinds`: the kinds to draw
    (each one is used); None: every kind may be used, each with a chance that grows with `density`. Returns [] when the
    converter refuses the annotation (then `make` refuses it too)."""
    ann = parse(ann_text) if isinstance(ann_text, str) else ann_text
    try:
        info = _Info(ann)
    except Unsupported:
        return []
    if kinds is not None:
        unknown = set(kinds) - set(KINDS)
        if unknown:
            raise ValueError(f"unknown clutter kinds: {sorted(unknown)}")
        use = [k for k in KINDS if k in kinds]
    else:
        use = [k for k in KINDS if rng.random() < min(1.0, density * WEIGHT[k])]
    out = []
    for k in use:
        out += FUNCS[k](info, rng, density)
    return out
