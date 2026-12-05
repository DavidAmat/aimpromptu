"""The composer: made-up crops that each show one subsection of the ontology (08 Phase 4, task 4.4, agent G3).

    from aitu_ocr.synth import compose, make
    text = compose.compose("grupos/sub-grupos", rng)      # one or two compases, "one casuística, few other notes"
    ex = compose.extras(text)                               # {"variants": ..., "clutter": [...]} the subject needs
    s = make(text, variants=ex["variants"], clutter=ex["clutter"] + clutter.plan(text, rng))

`SUBSECTIONS` holds the slugs (`<section>/<subsection>` of `dataset/ontology.yaml`) it knows. Each recipe draws at random
the clefs, the armadura, the register, the figures and which hand carries the subject; the other hand plays a few notes
(or rests). The music is built on a time grid (so the columns of the two hands meet where their onsets meet) and written
with `aitu_ocr.annotation.write`; every output passes `validate` with no error.

Some subjects are drawings that the format does not write, so the text carries a hint as an `@` field of the unit (the
validator and the metrics ignore `@` fields; `make` keeps them in `Sample.ann`): `@hollow` (a hollow head on a grupo,
drawn with `variants`), `@stacc` / `@acc` (a picado or an accent, drawn as clutter), `@gancho` (a second stem with a gancho
on a head of a grupo, drawn as clutter). The truth is right with or without them; `extras(text)` turns them into the
keywords of `make`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction as Fr

from aitu_ocr.annotation import Annotation, Column, Head, Mark, Staff, Unit, parse, validate, write
from aitu_ocr.annotation.model import LETTERS
from aitu_ocr.annotation.places import BOTTOM_LINE

from .mei import Clutter

EPS = Fr(1, 1024)
KEYS = ["0"] + [f"{i}{s}" for s in "#b" for i in range(1, 8)]
KEY_P = [8] + [6, 5, 4, 3, 2, 1, 1] * 2
OTHER_SIGN = {"#": "b", "b": "#", "n": "#", "x": "n", "bb": "n"}


def _bottom(clef: str) -> int:
    letter, octave = BOTTOM_LINE[clef]
    return octave * 7 + LETTERS.index(letter)


@dataclass
class N:
    """A unit by places (0 = bottom line of its pentagrama), turned into heads with the clef in force when written."""

    places: list[int]
    fig: int = 4
    dots: int = 0
    stem: str | None = None
    g: int | None = None
    counts: tuple[int, int] | None = None
    num: tuple[int, int] | None = None
    size: str | None = None
    trill: tuple[str, str | None] | None = None
    signs: dict[int, str] = field(default_factory=dict)  # index in places -> sign
    tie: set[int] = field(default_factory=set)
    again: set[int] = field(default_factory=set)
    extra: list[str] = field(default_factory=list)

    @property
    def length(self) -> Fr:
        d = Fr(1, self.fig)
        return d * (2 - Fr(1, 2 ** self.dots))


def _side(places: list[int]) -> str:
    return "dn" if (min(places) + max(places)) / 2 >= 4 else "up"


class Crop:
    """A crop under construction: events on a time grid, flushed into columns at each bar line."""

    def __init__(self, rng, *, clefs: tuple[str, ...] | None = None, key: str | None = None,
                 staves: tuple[str, ...] = ("U", "L"), small: tuple[str, ...] = ()):
        self.rng = rng
        if clefs is None:
            clefs = ("treble" if rng.random() < 0.88 else "bass", "bass" if rng.random() < 0.85 else "treble")
        self.staves = [Staff(n, c, n in small) for n, c in zip(staves, clefs)]
        if key is None:
            key = KEYS[int(rng.choice(len(KEYS), p=[p / sum(KEY_P) for p in KEY_P]))]
        self.key = key
        self.clef = {s.name: s.clef for s in self.staves}
        self.lines: list = []
        self.events: list = []  # (t, prio, seq, kind, staff, payload)
        self.seq = 0
        self.gid = 0
        self.tid = 0

    # ---------------------------------------------------------------- building
    def grupo(self) -> int:
        self.gid += 1
        return self.gid

    def number(self) -> int:
        self.tid += 1
        return self.tid

    def add(self, t, staff: str, n: N) -> N:
        self.seq += 1
        self.events.append((Fr(t), 1, self.seq, "unit", staff, n))
        return n

    def mark(self, t, kind: str, staff: str | None = None, value: str | None = None, after: bool = False) -> None:
        """A mark before the columns at time `t` (after them with `after`)."""
        self.seq += 1
        self.events.append((Fr(t), 2 if after else 0, self.seq, "mark", staff, Mark(kind, staff, value)))

    def lead(self) -> None:
        """The start of a línea: the clefs and the armadura as marks."""
        for s in self.staves:
            self.lines.append(Mark("clef", s.name, s.clef))
        if self.key != "0":
            self.lines.append(Mark("key", None, self.key))

    def bar(self, kind: str | None = None) -> None:
        self.flush()
        self.lines.append(Mark("bar", None, kind))

    def flush(self) -> None:
        order = {s.name: i for i, s in enumerate(self.staves)}
        evs = sorted(self.events, key=lambda e: (e[0], e[1], e[2]))
        self.events = []
        col_t = None
        col: Column | None = None
        for t, prio, _, kind, staff, p in evs:
            if kind == "mark":
                col = None
                if p.kind == "clef":
                    self.clef[staff] = p.value
                self.lines.append(p)
                continue
            if col is None or t != col_t:
                col = Column(parts={})
                col_t = t
                self.lines.append(col)
            col.parts.setdefault(staff, []).append(self._unit(staff, p))
            col.parts = dict(sorted(col.parts.items(), key=lambda kv: order[kv[0]]))

    def _unit(self, staff: str, n: N) -> Unit:
        b = _bottom(self.clef[staff])
        heads = []
        for i, p in enumerate(n.places):
            step = b + p
            heads.append(Head(LETTERS[step % 7], step // 7, n.signs.get(i), i in n.tie, i in n.again))
        order = sorted(range(len(heads)), key=lambda i: heads[i].step)
        heads = [heads[i] for i in order]
        stem = n.stem
        if n.g is not None and stem is None:
            stem = _side(n.places)
        if n.fig == 1:
            stem = None
        return Unit(heads=heads, figure=n.fig, dots=n.dots, stem=stem, grupo=n.g, counts=n.counts, number=n.num,
                    size=n.size, trill=n.trill, extra=list(n.extra))

    def annotation(self) -> Annotation:
        if self.events:
            self.flush()
        return Annotation(staves=self.staves, key=self.key, lines=self.lines)

    def text(self) -> str:
        return write(self.annotation())


# -------------------------------------------------------------------------------------------------- musical helpers

REG = {"U": (0, 10), "L": (-1, 8), "X": (0, 8)}


def walk(rng, n: int, lo: int, hi: int, start: int | None = None, leap: int = 3) -> list[int]:
    p = int(rng.integers(lo, hi + 1)) if start is None else start
    out = []
    for _ in range(n):
        out.append(p)
        p = p + int(rng.integers(-leap, leap + 1))
        p = lo + (lo - p) if p < lo else hi - (p - hi) if p > hi else p  # bounce off the ends of the range
        p = max(lo, min(hi, p))
    return out


def chord(rng, base: int, size: int | None = None) -> list[int]:
    size = size or int(rng.integers(2, 4))
    if size == 1:
        return [base]
    shapes = {2: [[0, 2], [0, 4], [0, 7], [0, 5], [0, 3]], 3: [[0, 2, 4], [0, 2, 5], [0, 3, 5], [0, 4, 7]],
              4: [[0, 2, 4, 7], [0, 3, 5, 7], [0, 2, 4, 6]]}
    sh = shapes[min(4, size)]
    return [base + d for d in sh[int(rng.integers(0, len(sh)))]]


def maybe_sign(rng, p: float = 0.1) -> dict[int, str]:
    if rng.random() < p:
        return {0: str(rng.choice(["#", "b", "n"]))}
    return {}


def beam(c: Crop, ns: list[N], stem: str | None = None) -> int:
    gid = c.grupo()
    side = stem or _side([p for n in ns for p in n.places])
    for n in ns:
        n.g = gid
        n.stem = side
    return gid


def run(c: Crop, staff: str, t, figs: list[int], *, places: list[int] | None = None, lo=None, hi=None,
        grouped=True, stem=None, size=None, sign_p=0.08) -> tuple[list[N], Fr]:
    """Notes of `figs` from `t` on `staff`; groups of corcheas or shorter under one grupo when `grouped`."""
    lo = REG[staff][0] if lo is None else lo
    hi = REG[staff][1] if hi is None else hi
    places = places or walk(c.rng, len(figs), lo, hi)
    t = Fr(t)
    out = []
    for f, p in zip(figs, places):
        n = N([p], fig=f, size=size, signs=maybe_sign(c.rng, sign_p))
        c.add(t, staff, n)
        t += n.length
        out.append(n)
    if grouped and len(out) > 1 and all(n.fig >= 8 for n in out):
        beam(c, out, stem)
    else:
        for n in out:
            n.stem = stem or _side(n.places)
    return out, t


def accomp(c: Crop, staff: str, t0, length, kind: str | None = None, size=None) -> None:
    """A few notes for the other hand: nothing, held chords, chords on the beats or a grupo of corcheas."""
    rng = c.rng
    kind = kind or str(rng.choice(["none", "held", "held", "beats", "beats", "eighths"]))
    lo, hi = REG[staff]
    t0, length = Fr(t0), Fr(length)
    if kind == "none":
        return
    if kind == "held":
        fig = 1 if length >= 1 and rng.random() < 0.3 else 2 if length >= Fr(1, 2) else 4
        t = t0
        while t < t0 + length - EPS:
            ps = chord(rng, int(rng.integers(lo, max(lo + 1, hi - 6))))
            c.add(t, staff, N(ps, fig=fig, stem=None if fig == 1 else _side(ps), size=size, signs=maybe_sign(rng, 0.1)))
            t += Fr(1, fig)
    elif kind == "beats":
        t = t0
        while t < t0 + length - EPS:
            ps = chord(rng, int(rng.integers(lo, max(lo + 1, hi - 5)))) if rng.random() < 0.6 else \
                [int(rng.integers(lo, hi))]
            c.add(t, staff, N(ps, fig=4, stem=_side(ps), size=size, signs=maybe_sign(rng, 0.1)))
            t += Fr(1, 4)
    else:
        t = t0
        while t + Fr(1, 2) <= t0 + length + EPS:
            run(c, staff, t, [8, 8, 8, 8], lo=lo, hi=hi - 2, size=size, sign_p=0.03)
            t += Fr(1, 2)


def fill(c: Crop, staff: str, t, end, lo=None, hi=None) -> None:
    """Negras (and a blanca) of `staff` from `t` to `end`."""
    t, end = Fr(t), Fr(end)
    lo = REG[staff][0] if lo is None else lo
    hi = REG[staff][1] if hi is None else hi
    while t + Fr(1, 4) <= end + EPS:
        fig = 2 if end - t >= Fr(1, 2) and c.rng.random() < 0.3 else 4
        p = int(c.rng.integers(lo, hi + 1))
        c.add(t, staff, N([p], fig=fig, stem=_side([p])))
        t += Fr(1, fig)


def hands(rng, p_upper: float = 0.7) -> tuple[str, str]:
    return ("U", "L") if rng.random() < p_upper else ("L", "U")


def grace_before(c: Crop, staff: str, t, places: list[int], *, slashed=None, signs=None) -> list[N]:
    """Notas de adorno just before time `t` (one: gr or gr/; several: a grupo of semicorcheas)."""
    t = Fr(t)
    out = []
    k = len(places)
    for i, p in enumerate(places):
        if k == 1:
            sl = slashed if slashed is not None else c.rng.random() < 0.6
            n = N([p], fig=8 if sl or c.rng.random() < 0.5 else 16, stem="up", size="gr/" if sl else "gr")
        else:
            n = N([p], fig=16 if c.rng.random() < 0.7 else 32, size="gr")
        if signs and i in signs:
            n.signs = {0: signs[i]}
        c.add(t - (k - i) * EPS, staff, n)
        out.append(n)
    if k > 1:
        fig = out[0].fig
        for n in out:
            n.fig = fig
        beam(c, out, "up")
    return out


def meter(rng) -> Fr:
    return [Fr(1), Fr(1), Fr(3, 4), Fr(3, 4), Fr(1, 2), Fr(6, 8)][int(rng.integers(0, 6))]


# ---------------------------------------------------------------------------------------------------------- recipes

R = {}


def recipe(slug: str):
    def deco(f):
        R[slug] = f
        return f

    return deco


def _plain_measure(c: Crop, main: str, other: str, m: Fr, body) -> None:
    """`body(t0)` writes the subject from t0 and returns its end; then the main hand is filled and the other hand
    accompanies."""
    end = body(Fr(0))
    fill(c, main, end, m)
    accomp(c, other, 0, max(m, end))


@recipe("grupos/sub-grupos")
def _sub_grupos(c: Crop):
    main, other = hands(c.rng)
    rng = c.rng
    kind = int(rng.integers(0, 4))

    def body(t):
        sizes, fig = [([3, 3], 16), ([4, 4], 16), ([2, 2, 2], 16), ([4, 4], 32)][kind]
        ns, end = run(c, main, t, [fig] * sum(sizes), grouped=True)
        n = len(ns)
        beams = {16: 2, 32: 3}[fig]
        joins = [beams] * (n - 1)
        k = 0
        for s in sizes[:-1]:
            k += s
            joins[k - 1] = int(rng.integers(1, beams))
        for i, nn in enumerate(ns):
            nn.counts = (joins[i - 1] if i else 0, joins[i] if i < n - 1 else 0)
        return end

    _plain_measure(c, main, other, Fr(3, 4) if kind != 2 else Fr(1, 2), body)
    c.bar()


@recipe("grupos/linea-gruesa-corta-de-una-nota")
def _short_beam(c: Crop):
    main, other = hands(c.rng)
    rng = c.rng

    def body(t):
        for _ in range(int(rng.integers(1, 3))):
            pat = int(rng.integers(0, 4))
            if pat == 0:  # corchea con puntillo + semicorchea (short on the left of the last)
                ns, t = run(c, main, t, [8, 16])
                ns[0].dots = 1
                t += Fr(1, 16)
            elif pat == 1:  # semicorchea + corchea con puntillo (short on the right of the first)
                ns, t = run(c, main, t, [16, 8])
                ns[1].dots = 1
                t += Fr(1, 16)
            elif pat == 2:  # corchea, semicorchea, corchea con puntillo: a short one in the middle, on one side
                ns, t = run(c, main, t, [8, 16, 8])
                side = rng.random() < 0.5
                ns[0].counts, ns[1].counts, ns[2].counts = (0, 1), ((2, 1) if side else (1, 2)), (1, 0)
            else:  # semicorchea, corchea, semicorchea (short on both ends)
                ns, t = run(c, main, t, [16, 8, 16])
        return t

    _plain_measure(c, main, other, Fr(1), body)
    c.bar()


@recipe("grupos/mixtos")
def _mixtos(c: Crop):
    main, other = hands(c.rng)
    pats = [[8, 16, 16], [16, 16, 8], [8, 8, 16, 16], [16, 16, 8, 8], [16, 32, 32, 16, 16], [8, 16, 16, 8],
            [32, 32, 16, 16, 16]]

    def body(t):
        for _ in range(int(c.rng.integers(1, 3))):
            _, t = run(c, main, t, pats[int(c.rng.integers(0, len(pats)))])
        return t

    _plain_measure(c, main, other, Fr(1), body)
    c.bar()


@recipe("grupos/fusas-y-semifusas")
def _fusas(c: Crop):
    main, other = hands(c.rng)

    def body(t):
        fig = 32 if c.rng.random() < 0.65 else 64
        for _ in range(int(c.rng.integers(1, 3))):
            _, t = run(c, main, t, [fig] * int(c.rng.choice([4, 8])))
        return t

    _plain_measure(c, main, other, Fr(1, 2), body)
    c.bar()


@recipe("grupos/grupo-entre-las-dos-manos")
def _entre_manos(c: Crop):
    """Upper units with stems down, lower ones with stems up, the líneas gruesas between the pentagramas. The grupo starts
    in the upper pentagrama (Verovio draws a grupo that starts in the lower one only in part): alternating U L U L, or
    U... then L... (a run going down)."""
    rng = c.rng
    fig = 8 if rng.random() < 0.6 else 16
    n = int(rng.choice([4, 4, 6, 8]))
    alternate = rng.random() < 0.5
    lo_place = walk(rng, n, 0, 6)
    hi_place = walk(rng, n, 0, 7)
    ns = []
    t = Fr(0)
    for i in range(n):
        staff = ("U" if i % 2 == 0 else "L") if alternate else ("U" if i < n // 2 else "L")
        nn = N([hi_place[i]], fig=fig, stem="dn") if staff == "U" else N([lo_place[i]], fig=fig, stem="up")
        c.add(t, staff, nn)
        ns.append(nn)
        t += nn.length
    gid = c.grupo()
    for nn in ns:
        nn.g = gid
    fill(c, "U", t, max(t, Fr(3, 4)))
    c.bar()


@recipe("grupos/grupo-que-cruza-el-compas")
def _cruza(c: Crop):
    main, other = hands(c.rng)
    rng = c.rng
    fig = 8 if rng.random() < 0.6 else 16
    k1, k2 = int(rng.integers(1, 3)), int(rng.integers(1, 3))
    fill(c, main, 0, Fr(1, 2))
    places = walk(rng, k1 + k2, *REG[main])
    gid = c.grupo()
    side = _side(places)
    t = Fr(1, 2)
    for i in range(k1):
        c.add(t, main, N([places[i]], fig=fig, g=gid, stem=side))
        t += Fr(1, fig)
    accomp(c, other, 0, Fr(1, 2) + k1 * Fr(1, fig), kind="held")
    c.bar()
    t = Fr(0)
    for i in range(k2):
        c.add(t, main, N([places[k1 + i]], fig=fig, g=gid, stem=side))
        t += Fr(1, fig)
    fill(c, main, t, Fr(1, 2))
    accomp(c, other, 0, Fr(1, 2), kind=str(rng.choice(["none", "held"])))
    c.bar()


@recipe("grupos/palos-arriba-y-abajo-en-el-mismo-grupo")
def _palos(c: Crop):
    """Low notes with stems up and high notes with stems down on one grupo, the líneas gruesas in the middle of the
    pentagrama (corcheas alternating low and high, or a low half and a high half; semicorcheas only by halves: Verovio
    puts an alternating grupo of semicorcheas on one side)."""
    main, other = hands(c.rng, 0.6)
    rng = c.rng
    fig = 8 if rng.random() < 0.6 else 16
    n = int(rng.choice([4, 4, 6]))
    alternate = fig == 8 and rng.random() < 0.6
    first_low = rng.random() < 0.6
    ns = []
    t = Fr(0)
    for i in range(n):
        low = (i % 2 == 0) if alternate else (i < n // 2)
        low = low if first_low else not low
        p = int(rng.integers(-3, 1)) if low else int(rng.integers(9, 12))
        nn = N([p], fig=fig, stem="up" if low else "dn")
        c.add(t, main, nn)
        ns.append(nn)
        t += nn.length
    gid = c.grupo()
    for nn in ns:
        nn.g = gid
    fill(c, main, t, max(t, Fr(3, 4)))
    accomp(c, other, 0, max(t, Fr(3, 4)), kind=str(rng.choice(["none", "held"])))
    c.bar()


@recipe("grupos/nota-en-grupo-superior-e-inferior")
def _dos_grupos(c: Crop):
    rng = c.rng
    main, other = hands(rng, 0.8)
    lo, hi = REG[main]
    n = 4 * int(rng.integers(1, 3))
    places = walk(rng, n, lo, hi - 3)
    g_low, g_up = c.grupo(), c.grupo()
    t = Fr(0)
    ups = []
    for i, p in enumerate(places):
        c.add(t, main, N([p], fig=16, g=g_low, stem="dn"))
        if i % 2 == 0:
            if rng.random() < 0.6:  # the same head, second stem up to the upper grupo
                ups.append(c.add(t, main, N([p], fig=8, g=g_up, stem="up", again={0})))
            else:  # the same head and a new one above it
                ups.append(c.add(t, main, N([p, p + int(rng.choice([2, 3, 4]))], fig=8, g=g_up, stem="up",
                                            again={0})))
        t += Fr(1, 16)
    accomp(c, other, 0, t, kind=str(rng.choice(["none", "held", "beats"])))
    c.bar()


@recipe("grupos/blancas-dentro-de-grupo")
def _blancas_grupo(c: Crop):
    main, other = hands(c.rng)

    def body(t):
        k = int(c.rng.choice([2, 2, 4]))
        ns, t2 = run(c, main, t, [8] * k)
        for nn in ns:
            nn.extra = ["hollow"]
        return t + Fr(1, 2) * (k // 2)

    _plain_measure(c, main, other, Fr(1), body)
    c.bar()


@recipe("grupos/gancho-y-grupo-en-la-misma-nota")
def _gancho(c: Crop):
    main, other = hands(c.rng, 0.8)

    def body(t):
        ns, t = run(c, main, t, [16] * 4, stem="dn" if main == "U" else "up")
        for k in (0, 2) if c.rng.random() < 0.5 else (0,):
            ns[k].extra = ["gancho"]
        ns2, t = run(c, main, t, [16] * 4, stem=ns[0].stem)
        if c.rng.random() < 0.5:
            ns2[0].extra = ["gancho"]
        return t

    _plain_measure(c, main, other, Fr(3, 4), body)
    c.bar()


@recipe("tresillos/tresillo-con-numero")
def _tresillo(c: Crop):
    main, other = hands(c.rng)

    def body(t):
        for _ in range(int(c.rng.integers(1, 3))):
            fig = 8 if c.rng.random() < 0.7 else 16
            ns, t = run(c, main, t, [fig] * 3)
            tid = c.number()
            for nn in ns:
                nn.num = (tid, 3)
        return t

    _plain_measure(c, main, other, Fr(1), body)
    c.bar()


@recipe("tresillos/grupo-de-x-con-numero")
def _grupo_x(c: Crop):
    main, other = hands(c.rng)

    def body(t):
        k = int(c.rng.choice([5, 6, 7, 9, 10, 11, 12]))
        fig = 16 if k <= 7 else 32 if c.rng.random() < 0.5 else 16
        ns, t = run(c, main, t, [fig] * k)
        tid = c.number()
        for nn in ns:
            nn.num = (tid, k)
        return t

    _plain_measure(c, main, other, Fr(1, 2), body)
    c.bar()


@recipe("tresillos/sin-numero-impreso")
def _sin_numero(c: Crop):
    main, other = hands(c.rng)

    def body(t):
        for _ in range(int(c.rng.integers(1, 4))):
            _, t = run(c, main, t, [8 if c.rng.random() < 0.7 else 16] * int(c.rng.choice([3, 3, 6])))
        return t

    _plain_measure(c, main, other, Fr(3, 4), body)
    c.bar()


@recipe("tresillos/numero-con-corchete")
def _corchete(c: Crop):
    main, other = hands(c.rng)

    def body(t):
        fig = int(c.rng.choice([4, 4, 2, 8]))
        ns, t = run(c, main, t, [fig] * 3, grouped=False)
        side = _side([p for n in ns for p in n.places])
        for nn in ns:
            # the format writes a printed number only over notes joined by líneas gruesas (section 6): the number and
            # bracket over these notes are drawn (`@bracket`, clutter) and not written
            nn.extra.append("bracket")
            nn.stem = side
        return t

    _plain_measure(c, main, other, Fr(1), body)
    c.bar()


@recipe("adorno/nota-de-adorno-suelta")
def _adorno(c: Crop):
    main, other = hands(c.rng, 0.75)

    def body(t):
        for _ in range(int(c.rng.integers(1, 3))):
            p = int(c.rng.integers(*REG[main]))
            grace_before(c, main, t, [p + int(c.rng.choice([-1, 1, 2]))])
            _, t = run(c, main, t, [int(c.rng.choice([4, 2, 8]))], places=[p], grouped=False)
        return t

    _plain_measure(c, main, other, Fr(3, 4), body)
    c.bar()


@recipe("adorno/grupo-de-notas-de-adorno")
def _adorno_grupo(c: Crop):
    main, other = hands(c.rng, 0.75)

    def body(t):
        p = int(c.rng.integers(*REG[main]))
        k = int(c.rng.integers(2, 6))
        grace_before(c, main, t, walk(c.rng, k, p - 3, p + 3, leap=2))
        _, t = run(c, main, t, [int(c.rng.choice([4, 2]))], places=[p], grouped=False)
        return t

    _plain_measure(c, main, other, Fr(3, 4), body)
    c.bar()


@recipe("adorno/notas-pequenas-de-orquesta")
def _orquesta(c: Crop):
    rng = c.rng
    m = Fr(1)
    for staff in ("U", "L"):
        if rng.random() < 0.8 or staff == "U":
            t = Fr(0)
            while t < m:
                fig = int(rng.choice([4, 4, 2, 8]))
                if fig == 8:
                    _, t = run(c, staff, t, [8, 8], size="sm")
                else:
                    ps = chord(rng, int(rng.integers(*REG[staff])), int(rng.integers(1, 3))) if rng.random() < 0.5 \
                        else [int(rng.integers(*REG[staff]))]
                    c.add(t, staff, N(ps, fig=fig, stem=_side(ps), size="sm"))
                    t += Fr(1, fig)
    c.bar()


@recipe("adorno/tamano-normal-frente-a-pequeno")
def _normal_pequeno(c: Crop):
    rng = c.rng
    main, other = hands(rng)
    _, t = run(c, main, 0, [4, 4, 8, 8, 4], grouped=False)
    t = Fr(0)
    while t < 1:
        fig = int(rng.choice([4, 8]))
        if fig == 8:
            _, t = run(c, other, t, [8, 8], size="sm")
        else:
            p = int(rng.integers(*REG[other]))
            c.add(t, other, N([p], fig=4, stem=_side([p]), size="sm"))
            t += Fr(1, 4)
    c.bar()


@recipe("adorno/alteraciones-pequenas")
def _alter_pequenas(c: Crop):
    main, other = hands(c.rng, 0.75)

    def body(t):
        p = int(c.rng.integers(*REG[main]))
        k = int(c.rng.integers(1, 4))
        signs = {i: str(c.rng.choice(["#", "b", "n", "#", "x"])) for i in range(k) if c.rng.random() < 0.8}
        signs = signs or {0: "#"}
        grace_before(c, main, t, walk(c.rng, k, p - 3, p + 3, leap=2), signs=signs)
        _, t = run(c, main, t, [4], places=[p], grouped=False)
        return t

    _plain_measure(c, main, other, Fr(3, 4), body)
    c.bar()


def _sign_recipe(sign: str):
    def f(c: Crop):
        main, other = hands(c.rng)
        rng = c.rng

        def body(t):
            ns, t = run(c, main, t, [int(rng.choice([4, 8, 8, 16]))] * int(rng.choice([2, 4])), sign_p=0)
            for nn in ns:
                if rng.random() < 0.6:
                    nn.signs = {0: sign}
            ns[0].signs = {0: sign}
            if rng.random() < 0.5:
                ps = chord(rng, int(rng.integers(REG[main][0], REG[main][1] - 4)))
                k = int(rng.integers(0, len(ps)))
                c.add(t, main, N(ps, fig=4, stem=_side(ps), signs={k: sign}))
                t += Fr(1, 4)
            return t

        _plain_measure(c, main, other, Fr(1), body)
        c.bar()

    return f


for _slug, _sg in (("sostenido", "#"), ("bemol", "b"), ("becuadro", "n"), ("doble-sostenido", "x"),
                   ("doble-bemol", "bb")):
    R[f"alteraciones/{_slug}"] = _sign_recipe(_sg)


@recipe("alteraciones/muchas-en-un-acorde")
def _muchas(c: Crop):
    main, other = hands(c.rng)
    rng = c.rng
    t = Fr(0)
    for _ in range(int(rng.integers(1, 3))):
        ps = chord(rng, int(rng.integers(REG[main][0] - 1, REG[main][1] - 5)), int(rng.integers(3, 5)))
        signs = {i: str(rng.choice(["#", "b", "n", "x", "#", "b"])) for i in range(len(ps)) if rng.random() < 0.85}
        for i in range(len(ps)):
            if len(signs) >= 3:
                break
            signs.setdefault(i, "#")
        c.add(t, main, N(ps, fig=int(rng.choice([4, 2])), stem=_side(ps), signs=signs))
        t += Fr(1, 2)
    accomp(c, other, 0, t)
    c.bar()


@recipe("alteraciones/alteracion-en-medio-de-un-grupo")
def _alter_grupo(c: Crop):
    main, other = hands(c.rng)

    def body(t):
        ns, t = run(c, main, t, [int(c.rng.choice([8, 16]))] * 4, sign_p=0)
        k = int(c.rng.integers(1, 3))
        ns[k].signs = {0: str(c.rng.choice(["#", "b", "n", "x", "bb"]))}
        if c.rng.random() < 0.4:
            ns[3].signs = {0: str(c.rng.choice(["#", "b", "n"]))}
        return t

    _plain_measure(c, main, other, Fr(3, 4), body)
    c.bar()


def _other_clef(c: Crop, staff: str) -> str:
    return "bass" if c.clef[staff] == "treble" else "treble"


@recipe("claves/cambio-antes-del-compas")
def _clave_antes(c: Crop):
    main, other = hands(c.rng, 0.5)
    m = Fr(3, 4)
    _, t = run(c, main, 0, [4, 8, 8, 4], grouped=c.rng.random() < 0.5)
    accomp(c, other, 0, m, kind="held")
    c.mark(m, "clef", main, _other_clef(c, main), after=True)
    c.bar()
    run(c, main, 0, [4, 4, 4], grouped=False)
    accomp(c, other, 0, m)
    c.bar()


@recipe("claves/en-medio-del-compas")
def _clave_medio(c: Crop):
    main, other = hands(c.rng, 0.5)
    _, t = run(c, main, 0, [8, 8, 8, 8])
    c.mark(t, "clef", main, _other_clef(c, main))
    _, t = run(c, main, t, [8, 8, 8, 8])
    accomp(c, other, 0, t)
    c.bar()


@recipe("claves/en-medio-de-un-grupo")
def _clave_grupo(c: Crop):
    main, other = hands(c.rng, 0.5)
    rng = c.rng
    fig = int(rng.choice([8, 16]))
    k = int(rng.choice([4, 6, 8]))
    cut = int(rng.integers(1, k))
    places = walk(rng, k, *REG[main])
    gid = c.grupo()
    side = _side(places)
    t = Fr(0)
    for i in range(k):
        if i == cut:
            c.mark(t, "clef", main, _other_clef(c, main))
        c.add(t, main, N([places[i]], fig=fig, g=gid, stem=side))
        t += Fr(1, fig)
    accomp(c, other, 0, t, kind=str(rng.choice(["none", "held"])))
    c.bar()


@recipe("claves/en-una-sola-mano")
def _clave_una(c: Crop):
    main, other = hands(c.rng, 0.5)
    _, t = run(c, main, 0, [4, 4])
    c.mark(t, "clef", main, _other_clef(c, main))
    _, t = run(c, main, t, [4, 4])
    run(c, other, 0, [8] * 8)
    c.bar()


@recipe("claves/dos-claves-iguales")
def _dos_iguales(c: Crop):
    cl = "treble" if c.rng.random() < 0.5 else "bass"
    c2 = Crop(c.rng, clefs=(cl, cl), key=c.key)
    c.__dict__.update(c2.__dict__)
    _plain_measure(c, "U", "L", Fr(1), lambda t: run(c, "U", t, [8, 8, 8, 8])[1])
    c.bar()


@recipe("armaduras/armadura-al-inicio-de-linea")
def _armadura_inicio(c: Crop):
    if c.key == "0":
        c.key = str(c.rng.choice(KEYS[1:]))
    c.lead()
    main, other = hands(c.rng)
    _plain_measure(c, main, other, Fr(3, 4), lambda t: run(c, main, t, [8, 8, 8, 8])[1])
    c.bar()


@recipe("armaduras/cambio-de-armadura")
def _armadura_cambio(c: Crop):
    main, other = hands(c.rng)
    if c.rng.random() < 0.3:
        # the change is printed at the start of the crop: the context keeps the old armadura and the first line is the
        # `key` mark (format section 7)
        c.mark(0, "key", None, str(c.rng.choice([k for k in KEYS if k != c.key])))
        _plain_measure(c, main, other, Fr(3, 4), lambda t: run(c, main, t, [8, 8, 4, 8, 8])[1])
        c.bar()
        return
    _plain_measure(c, main, other, Fr(1, 2), lambda t: run(c, main, t, [4, 8, 8])[1])
    c.bar(["double", "double", None][int(c.rng.integers(0, 3))])
    new = str(c.rng.choice([k for k in KEYS if k != c.key]))
    c.mark(0, "key", None, new)
    _plain_measure(c, main, other, Fr(1, 2), lambda t: run(c, main, t, [8, 8, 4])[1])
    c.bar()


@recipe("armaduras/armadura-frente-a-alteracion")
def _armadura_alter(c: Crop):
    main, other = hands(c.rng)
    _plain_measure(c, main, other, Fr(1, 2), lambda t: run(c, main, t, [4, 4])[1])
    c.bar("double")
    new = str(c.rng.choice([k for k in KEYS if k not in (c.key, "0")]))
    c.mark(0, "key", None, new)

    def body(t):
        ns, t = run(c, main, t, [8, 8, 4], sign_p=0)
        ns[0].signs = {0: str(c.rng.choice(["#", "b", "n"]))}
        return t

    _plain_measure(c, main, other, Fr(1, 2), body)
    c.bar()


def _trill_recipe(kind: str, sign_p: float, graces: bool = False):
    def f(c: Crop):
        main, other = hands(c.rng, 0.85)
        rng = c.rng
        t = Fr(0)
        if graces and rng.random() < 0.5:
            p0 = int(rng.integers(*REG[main]))
            grace_before(c, main, t, [p0 - 1, p0 + 1][: int(rng.integers(1, 3))])
        else:
            p0 = int(rng.integers(*REG[main]))
        sign = str(rng.choice(["#", "b", "n"])) if rng.random() < sign_p else None
        fig = {"tr": int(rng.choice([2, 4, 4])), "zz": int(rng.choice([4, 8, 4])), "trzz": int(rng.choice([2, 2, 1]))}[kind]
        n = c.add(t, main, N([p0], fig=fig, dots=int(rng.random() < 0.3 and fig > 1), stem=_side([p0]),
                             trill=(kind, sign)))
        t += n.length
        if kind == "trzz":
            accomp(c, other, 0, n.length, kind="eighths")
            c.mark(n.length - 4 * EPS, "zzend", main, after=True)  # after the other hand's columns, before graces
            if graces:
                grace_before(c, main, t, [p0 - 1, p0])
        elif graces:
            grace_before(c, main, t, [p0 - 1, p0])
            accomp(c, other, 0, n.length)
        else:
            accomp(c, other, 0, n.length)
        fill(c, main, t, max(t, Fr(3, 4)))
        accomp(c, other, n.length, max(Fr(0), Fr(3, 4) - n.length), kind=str(rng.choice(["none", "held"])))
        c.bar()

    return f


R["trinos/tr"] = _trill_recipe("tr", 0.2)
R["trinos/zigzag"] = _trill_recipe("zz", 0.2)
R["trinos/ambos"] = _trill_recipe("trzz", 0.2)


def _trill_any(f):
    def g(c: Crop):
        kind = str(c.rng.choice(["tr", "zz", "trzz"]))
        return _trill_recipe(kind, 1.0 if f == "sign" else 0.2, graces=f == "graces")(c)

    return g


R["trinos/alteracion-encima-del-trino"] = _trill_any("sign")
R["trinos/con-notas-de-adorno-antes-o-despues"] = _trill_any("graces")


@recipe("trinos/trino-dentro-de-un-grupo")
def _trino_grupo(c: Crop):
    main, other = hands(c.rng, 0.85)

    def body(t):
        ns, t = run(c, main, t, [8, 8, 8, 8])
        ns[int(c.rng.integers(0, 4))].trill = (str(c.rng.choice(["tr", "zz"])), None)
        return t

    _plain_measure(c, main, other, Fr(1, 2), body)
    c.bar()


def _octava_recipe(kind: str):
    def f(c: Crop):
        rng = c.rng
        staff = "L" if kind in ("8vb", "15mb") else "U"
        other = "U" if staff == "L" else "L"
        fig = int(rng.choice([8, 16]))
        k = 8 if fig == 16 else 4
        places = walk(rng, 2 * k, *REG[staff])
        t = Fr(0)
        a = int(rng.integers(0, k))
        b = int(rng.integers(max(a, k - 1), 2 * k))
        g1, g2 = c.grupo(), c.grupo()
        for i in range(2 * k):
            if i == a:
                c.mark(t, kind, staff, "start")
            c.add(t, staff, N([places[i]], fig=fig, g=g1 if i < k else g2))
            t += Fr(1, fig)
            if i == b:
                c.mark(t - EPS, kind, staff, "end", after=True)
        for i, gid in ((0, g1), (k, g2)):
            side = _side(places[i:i + k])
            for _, _, _, kd, _, n in c.events:
                if kd == "unit" and n.g == gid:
                    n.stem = side
        accomp(c, other, 0, t, kind=str(rng.choice(["none", "held", "beats"])))
        c.bar()

    return f


for _k in ("8va", "8vb", "15ma"):
    R[f"octavas/{_k}"] = _octava_recipe(_k)


@recipe("octavas/inicio-y-fin-exactos")
def _octava_exacta(c: Crop):
    _octava_recipe(str(c.rng.choice(["8va", "8va", "8vb", "15ma"])))(c)


def _ledger_recipe(where: str):
    def f(c: Crop):
        rng = c.rng
        if where == "many":  # 3 to 5 ledger lines outside the línea, 3 between the pentagramas
            staff = str(rng.choice(["U", "L"]))
            above = rng.random() < 0.5
            outside = (staff == "U") == above
            lines = int(rng.integers(3, 6)) if outside else 3
            target = 8 + 2 * lines if above else -2 * lines
        elif where == "left-up":
            staff, above = "L", True
            target = int(rng.integers(9, 15))
        else:
            staff, above = "U", False
            target = int(rng.integers(-6, 0))
        other = "U" if staff == "L" else "L"
        t = Fr(0)
        figs = [int(rng.choice([4, 8, 8, 16]))] * int(rng.choice([2, 4]))
        span = (target - 3, target) if above else (target, target + 3)
        lo_lim, hi_lim = (-10 if staff == "L" else -7), (18 if staff == "U" else 15)
        places = [max(lo_lim, min(hi_lim, p)) for p in walk(rng, len(figs), *span, leap=2)]
        places[int(rng.integers(0, len(places)))] = max(lo_lim, min(hi_lim, target))
        ns, t = run(c, staff, t, figs, places=places)
        if rng.random() < 0.4:
            ps = sorted({max(lo_lim, min(hi_lim, target)), max(lo_lim, min(hi_lim, target + (-2 if above else 2)))})
            c.add(t, staff, N(ps, fig=4, stem=_side(ps)))
            t += Fr(1, 4)
        fill(c, staff, t, max(t, Fr(3, 4)))
        accomp(c, other, 0, max(t, Fr(3, 4)), kind=str(rng.choice(["none", "held", "beats"])))
        c.bar()

    return f


R["lineas-adicionales/muchas-lineas-adicionales"] = _ledger_recipe("many")
R["lineas-adicionales/notas-colgando-de-la-mano-izquierda-hacia-arriba"] = _ledger_recipe("left-up")
R["lineas-adicionales/notas-colgando-de-la-mano-derecha-hacia-abajo"] = _ledger_recipe("right-down")


@recipe("lineas-adicionales/dos-notas-fundidas")
def _fundidas(c: Crop):
    rng = c.rng
    staff = str(rng.choice(["U", "L"]))
    above = rng.random() < 0.5
    base = int(rng.integers(10, 14)) if above else int(rng.integers(-6, -2))
    t = Fr(0)
    for _ in range(int(rng.integers(1, 3))):
        ps = [base, base + 1]
        c.add(t, staff, N(ps, fig=int(rng.choice([4, 2])), stem=_side(ps)))
        t += Fr(1, 2)
        base += int(rng.integers(-1, 2))
    accomp(c, "U" if staff == "L" else "L", 0, t, kind="held")
    c.bar()


@recipe("manos/una-mano-parada")
def _una_mano(c: Crop):
    main, _ = hands(c.rng, 0.5)
    m = Fr(1)
    t = Fr(0)
    while t < m:
        if c.rng.random() < 0.5:
            _, t = run(c, main, t, [8, 8])
        else:
            ps = chord(c.rng, int(c.rng.integers(*REG[main])), int(c.rng.integers(1, 4)))
            c.add(t, main, N(ps, fig=4, stem=_side(ps)))
            t += Fr(1, 4)
    c.bar()


@recipe("manos/cruce-de-manos")
def _cruce(c: Crop):
    rng = c.rng
    _, t = run(c, "U", 0, [8, 8, 8, 8], lo=-5, hi=1)
    run(c, "L", 0, [4, 4], lo=9, hi=14, grouped=False)
    c.bar()


@recipe("puntos/puntillo-frente-a-picado")
def _puntillo_picado(c: Crop):
    main, other = hands(c.rng)
    rng = c.rng
    t = Fr(0)
    while t < Fr(1):
        if rng.random() < 0.5:
            n = c.add(t, main, N([int(rng.integers(*REG[main]))], fig=int(rng.choice([4, 8])), dots=1))
            n.stem = _side(n.places)
            n.extra = ["stacc"] if rng.random() < 0.5 else []
            t += n.length
            if n.fig == 8:
                n2 = c.add(t, main, N([int(rng.integers(*REG[main]))], fig=16))
                beam(c, [n, n2])
                t += n2.length
        else:
            ns, t = run(c, main, t, [8, 8])
            for nn in ns:
                nn.extra = ["stacc"]
    accomp(c, other, 0, Fr(1))
    for _, _, _, kd, st, n in c.events:
        if kd == "unit" and st == other and rng.random() < 0.5:
            n.extra = ["stacc"]
    c.bar()


@recipe("puntos/picado")
def _picado(c: Crop):
    main, other = hands(c.rng)
    _, t = run(c, main, 0, [8] * 4)
    _, t = run(c, main, t, [4, 4], grouped=False)
    for _, _, _, kd, st, n in c.events:
        if kd == "unit" and st == main:
            n.extra = ["stacc"]
    accomp(c, other, 0, t)
    c.bar()


def _bar_recipe(kind: str | None):
    def f(c: Crop):
        main, other = hands(c.rng)
        k = int(c.rng.integers(2, 4)) if kind is None else int(c.rng.integers(1, 3))
        for i in range(k):
            if kind == "repeat-start" and i == 0 and c.rng.random() < 0.5:
                c.lead()
                c.lines.append(Mark("bar", None, "repeat-start"))
            m = Fr(1, 2)
            _plain_measure(c, main, other, m, lambda t: run(c, main, t, [int(c.rng.choice([4, 8, 8]))] * 2)[1])
            last = i == k - 1
            if kind is None:
                c.bar()
            elif kind == "repeat-start":
                c.bar("repeat-start" if i == 0 and not last else None if not last else "repeat-start")
            else:
                c.bar(kind if last else None)

    return f


R["compases/barra-de-compas"] = _bar_recipe(None)
R["compases/doble-barra"] = _bar_recipe("double")
R["compases/barra-final"] = _bar_recipe("final")


@recipe("compases/repeticion-con-puntos")
def _repeticion(c: Crop):
    _bar_recipe(str(c.rng.choice(["repeat-end", "repeat-start", "repeat-both"])))(c)


@recipe("figuras/redondas")
def _redondas(c: Crop):
    """A redonda beside a chord with a stem (its own unit, figure 1), and redondas alone."""
    main, other = hands(c.rng)
    rng = c.rng
    lo, hi = REG[main]
    ps = chord(rng, int(rng.integers(max(lo, 1), max(lo + 2, hi - 5))), int(rng.integers(2, 4)))
    # the redonda: on the pentagrama, not a second from a head of the chord
    choices = [p for p in range(0, 9) if all(abs(p - q) > 1 for q in ps)]
    if choices and rng.random() < 0.8:
        w = int(rng.choice(choices))
        c.add(0, main, N([w], fig=1))
        c.add(0, main, N(ps, fig=int(rng.choice([2, 4])), stem=_side(ps)))
        _, t = run(c, main, Fr(1, 2), [4, 4], grouped=False)
    else:
        c.add(0, main, N(ps, fig=1))
    accomp(c, other, 0, Fr(1), kind=str(rng.choice(["held", "beats", "none"])))
    c.bar()


@recipe("figuras/acordes-con-segundas")
def _segundas(c: Crop):
    main, other = hands(c.rng)
    rng = c.rng
    t = Fr(0)
    for _ in range(int(rng.integers(1, 3))):
        base = int(rng.integers(REG[main][0], REG[main][1] - 4))
        ps = sorted({base, base + 1} | ({base + int(rng.choice([3, 4, 5]))} if rng.random() < 0.6 else set()))
        fig = int(rng.choice([4, 2, 4]))
        c.add(t, main, N(ps, fig=fig, stem=_side(ps)))
        t += Fr(1, fig)
    fill(c, main, t, max(t, Fr(3, 4)))
    accomp(c, other, 0, max(t, Fr(3, 4)), kind=str(rng.choice(["held", "none"])))
    c.bar()


@recipe("figuras/dos-voces")
def _dos_voces(c: Crop):
    main, other = hands(c.rng)
    rng = c.rng
    lo, hi = REG[main]
    _, t = run(c, main, 0, [8, 8, 8, 8], lo=(lo + hi) // 2 + 1, hi=hi + 1, stem="up")
    t2 = Fr(0)
    while t2 < t:
        p = int(rng.integers(lo - 1, (lo + hi) // 2))
        c.add(t2, main, N([p], fig=4, stem="dn"))
        t2 += Fr(1, 4)
    accomp(c, other, 0, t, kind=str(rng.choice(["held", "none"])))
    c.bar()


@recipe("figuras/puntillo")
def _puntillo(c: Crop):
    main, other = hands(c.rng)
    rng = c.rng

    def body(t):
        for _ in range(int(rng.integers(1, 3))):
            ps = chord(rng, int(rng.integers(REG[main][0], REG[main][1] - 4)), int(rng.integers(1, 3)))
            fig = int(rng.choice([4, 2, 8]))
            n = c.add(t, main, N(ps, fig=fig, dots=1 if rng.random() < 0.85 else 2, stem=_side(ps)))
            t += n.length
        return t

    _plain_measure(c, main, other, Fr(1), body)
    c.bar()


@recipe("grupos/grupo-de-acordes")
def _grupo_acordes(c: Crop):
    main, other = hands(c.rng)
    rng = c.rng
    t = Fr(0)
    ns = []
    for _ in range(4):
        ps = chord(rng, int(rng.integers(REG[main][0], REG[main][1] - 4)), int(rng.integers(2, 4)))
        ns.append(c.add(t, main, N(ps, fig=8)))
        t += Fr(1, 8)
    beam(c, ns)
    accomp(c, other, 0, t)
    c.bar()


@recipe("grupos/grupo-largo")
def _grupo_largo(c: Crop):
    main, other = hands(c.rng)
    fig = int(c.rng.choice([8, 16]))
    _, t = run(c, main, 0, [fig] * (8 if fig == 8 else int(c.rng.choice([8, 12, 16]))))
    accomp(c, other, 0, t)
    c.bar()


@recipe("grupos/grupo-con-notas-de-adorno")
def _grupo_adorno(c: Crop):
    main, other = hands(c.rng)
    rng = c.rng
    places = walk(rng, 4, *REG[main])
    gid = c.grupo()
    side = _side(places)
    t = Fr(0)
    k = int(rng.integers(1, 4))
    for i, p in enumerate(places):
        if i == k:
            grace_before(c, main, t, [p + int(rng.choice([-1, 1]))])
        c.add(t, main, N([p], fig=8, g=gid, stem=side))
        t += Fr(1, 8)
    accomp(c, other, 0, t)
    c.bar()


@recipe("alteraciones/alteracion-que-dura-el-compas")
def _dura(c: Crop):
    main, other = hands(c.rng)
    rng = c.rng
    p = int(rng.integers(*REG[main]))
    s = str(rng.choice(["#", "b", "n"]))
    ps = walk(rng, 6, *REG[main])
    ps[0], ps[int(rng.integers(2, 6))] = p, p
    ns, t = run(c, main, 0, [8] * 6, places=ps, sign_p=0)
    ns[0].signs = {0: s}
    accomp(c, other, 0, t)
    c.bar()


@recipe("alteraciones/ligadura-con-alteracion")
def _ligadura(c: Crop):
    main, other = hands(c.rng)
    rng = c.rng
    p = int(rng.integers(*REG[main]))
    _, t = run(c, main, 0, [4, 4], grouped=False)
    c.add(t, main, N([p], fig=2, stem=_side([p]), signs={0: str(rng.choice(["#", "b", "n"]))}))
    accomp(c, other, 0, Fr(1))
    c.bar()
    c.add(0, main, N([p], fig=4, stem=_side([p]), tie={0}))
    run(c, main, Fr(1, 4), [8, 8], grouped=True)
    accomp(c, other, 0, Fr(1, 2))
    c.bar()


# ---------------------------------------------------------------------------------------------------------------- api

SUBSECTIONS = sorted(R)


@recipe("ruido/silencios")
def _silencios(c: Crop):
    """Columns of silencios (`rest 8`, format section 7): in a row of slots each is notes of one or both hands or a
    vertical line of silencios with no head. A silencio beside a note of the other hand is not written."""
    rng = c.rng
    main, other = hands(rng)
    t = Fr(0)
    rests = notes = 0
    slots = [Fr(1, 4), Fr(1, 8), Fr(1, 8), Fr(3, 16), Fr(1, 16), Fr(1, 4), Fr(1, 8), Fr(1, 2)]
    fig_of = {Fr(1, 4): "4", Fr(1, 8): "8", Fr(3, 16): "8.", Fr(1, 16): "16", Fr(1, 2): "2"}
    for k in range(int(rng.integers(4, 7))):
        d = slots[int(rng.integers(0, len(slots)))]
        want_rest = (k == 1 and not rests) or (rng.random() < 0.4 and k > 0) or (k == 3 and not rests)
        if want_rest and not (k + 1 == 1):
            c.mark(t, "rest", None, fig_of[d])
            rests += 1
        else:
            fig = {Fr(1, 4): 4, Fr(1, 8): 8, Fr(3, 16): 8, Fr(1, 16): 16, Fr(1, 2): 2}[d]
            who = [main, other] if rng.random() < 0.6 else [main]
            for staff in who:
                p = int(rng.integers(*REG[staff]))
                c.add(t, staff, N([p], fig=fig, dots=1 if d == Fr(3, 16) else 0, stem=_side([p])))
            notes += 1
        t += d
    if not rests:
        c.mark(t, "rest", None, "8")
        t += Fr(1, 8)
    if not notes:
        c.add(0, main, N([int(rng.integers(*REG[main]))], fig=4, stem="up"))
    c.bar()


@recipe("pentagramas-extra/linea-de-tres-pentagramas")
def _tres_pentagramas(c: Crop):
    """A línea of three pentagramas of one size (`ctx U=.. L=.. X=..`): all three played, a grupo across two of them."""
    rng = c.rng
    c.staves = [Staff(n, cl) for n, cl in zip(("U", "L", "X"), ("treble", "bass" if rng.random() < 0.6 else "treble", "bass"))]
    c.clef = {s.name: s.clef for s in c.staves}
    if rng.random() < 0.5:
        c.lead()
    t = Fr(0)
    for _ in range(int(rng.integers(2, 4))):
        for staff in ("U", "L", "X"):
            if rng.random() < 0.75:
                ps = chord(rng, int(rng.integers(*REG[staff])), int(rng.integers(1, 3))) if rng.random() < 0.4 \
                    else [int(rng.integers(*REG[staff]))]
                c.add(t, staff, N(ps, fig=4, stem=_side(ps), signs=maybe_sign(rng, 0.1)))
        t += Fr(1, 4)
    if rng.random() < 0.6:
        staff = str(rng.choice(["U", "L", "X"]))
        run(c, staff, t, [8, 8, 8, 8])
        for other in ("U", "L", "X"):
            if other != staff and rng.random() < 0.6:
                p = int(rng.integers(*REG[other]))
                c.add(t, other, N([p], fig=2, stem=_side([p])))
        t += Fr(1, 2)
    c.bar()


def compose(subsection: str, rng, *, tries: int = 20) -> str:
    """A made-up crop (one or two compases) that shows `subsection` (a slug of `SUBSECTIONS`). The text passes
    `validate` with no error."""
    if subsection not in R:
        raise ValueError(f"unknown subsection {subsection!r}; known: {', '.join(SUBSECTIONS)}")
    last = None
    for _ in range(tries):
        c = Crop(rng)
        R[subsection](c)
        ann = c.annotation()
        text = write(ann)
        errs = [p for p in validate(parse(text)) if p.level == "error"]
        if not errs:
            return text
        last = errs
    raise RuntimeError(f"{subsection}: no valid composition in {tries} tries: {last}")


def extras(ann_text) -> dict:
    """The keywords of `make` that draw the hints of a composed text: {"variants": {"hollow": {(line, part, unit)}},
    "clutter": [Clutter]} (`@hollow`, `@stacc`, `@acc`, `@gancho`). Lines are those of `write(parse(ann_text))`."""
    ann = parse(ann_text) if isinstance(ann_text, str) else ann_text
    hollow = set()
    out = []
    clefs = {s.name: s.clef for s in ann.staves}
    for li, x in enumerate(ann.lines):
        if isinstance(x, Mark):
            if x.kind == "clef":
                clefs[x.staff] = x.value
            continue
        for part, us in x.parts.items():
            for ui, u in enumerate(us):
                ex = set(u.extra)
                line = li + 3
                if "hollow" in ex and u.grupo is not None:
                    hollow.add((line, part, ui))
                art = [a for a in ("stacc", "acc") if a in ex]
                if art:
                    out.append(Clutter("attr", f'artic="{" ".join(art)}"', unit=(line, part, ui)))
                if "gancho" in ex and u.grupo is not None and u.stem:
                    h = u.heads[0]
                    stem = "down" if u.stem == "up" else "up"
                    out.append(Clutter("note", f'<note dur="8" stem.dir="{stem}" pname="{h.letter.lower()}" '
                                               f'oct="{h.octave}"/>', staff=part, line=line))
    # `@bracket`: the printed number and bracket over notes that are not joined by líneas gruesas (clutter): a tupletSpan
    # over each run of consecutive units of one pentagrama that carry the hint
    seg = 0
    runs: dict[str, list] = {}
    for li, x in enumerate(ann.lines):
        if isinstance(x, Mark):
            if x.kind == "bar":
                seg += 1
            continue
        for part, us in x.parts.items():
            for ui, u in enumerate(us):
                if "bracket" in u.extra:
                    runs.setdefault(part, []).append((seg, li + 3, ui))
                elif part in runs and runs[part] and runs[part][-1] is not None:
                    runs[part].append(None)
    names = [s.name for s in ann.staves]
    for part, items in runs.items():
        cur: list = []
        for it in items + [None]:
            if it is None:
                if len(cur) >= 2:
                    ref = lambda t: f"{{unit:{t[1]}:{part}:{t[2]}}}"
                    out.append(Clutter("control", f'<tupletSpan startid="#{ref(cur[0])}" endid="#{ref(cur[-1])}" num="{len(cur)}" '
                                                  f'numbase="{len(cur)}" staff="{names.index(part) + 1}"/>', measure=cur[0][0]))
                cur = []
            else:
                cur.append(it)
    return {"variants": {"hollow": hollow} if hollow else None, "clutter": out}
