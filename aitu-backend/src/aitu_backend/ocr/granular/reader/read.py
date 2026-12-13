# Copied from aitu-backend/ocr/lab/granular/reader/read.py by ocr/lab/export_app.py (lab commit f63f284e9400). Do not edit: change the lab and copy again.
"""The reader (3B.3.2): a scene (what the detectors found on a línea or a crop) -> the annotation (`.ann`) and the boxes of what it wrote.

Pure: no image, no network. The scene is the JSON of `lab/granular/scene/README.md` section 3; the rules are those of `reader/README.md` section 4
(the orchestrator's) on the format of `08-annotation-format.md`. Every distance is in staff spaces (the scene's `image.space`, 24 px).
`read(scene, ctx, lo, hi)` never raises: what it cannot place goes to `boxes["skipped"]` with the reason, and the annotation always passes
`aitu_backend.ocr.core.annotation.validate` without an error (a last repair pass fixes what a strange scene could break).

The rules, in order:

1. **Names.** The staffs of the scene that overlap x `lo`..`hi`, top to bottom, take the names of the ctx line in order (the small ones with the
   small ones). Heads, signs and the rest are those whose box centre is between `lo` and `hi`.
2. **Clefs and names of heads.** The clef of a pentagrama is the ctx one, changed by each `claves` item to the left of the head (inside the crop).
   The name of a head comes from its `place` and that clef, never from a computed pitch.
3. **Units.** One unit per grupo member, per figura, per adorno member (an `in_time` adorno is a normal grupo or figura), and per pentagrama of
   its heads (a stem across two pentagramas is one unit in each, glued to one column). A head in no owner is an orphan unit (hollow 1, else 4).
4. **Shared heads.** The same note printed twice (`same_note`: two heads at one place, side by side) is written once, in the unit of the grupo,
   else of the shorter figure; the dot of the dropped head is lost. A head in two grupo members is written in both (`=` in the second
   unit); a head in a grupo member and in anything else is written once, in the grupo; between two non-grupo owners, in the shorter figure.
5. **Signs.** An alteración with a `head` belongs to it (two signs on one head: the nearer stays, the other looks for another head). With no
   head it belongs to a head to its right, in its pentagrama, at the same place (or one off), the gap from its right edge to the head's left edge
   from `SIGN_GAP_SS` spaces; one sign per head, the nearest pairs first. The sign of a dropped same-note head goes to the kept head.
6. **Puntillos** of notes: a unit's dots are the largest `order` among the puntillos of its heads (a puntillo with no head goes to the head at its
   left on its height). A puntillo of a silencio is no dot of a note.
7. **Figure and tags.** Grupo member: the figure of max(left, right), `up` / `dn`, `b<id>` with its counts (the writer prints the short form when
   they equal it); a grupo with one stem in the crop and counts 0/0 is a figura. Figura: its figure (else its ganchos, else hollow 2 / filled 4),
   `up` / `dn` with a palo. Adorno: `gr`, or `gr/` with a slash, its figure, a `b<id>` of its own for a grupo. `sm`: the heads of the unit are small, the owner is
   no adorno and the pentagrama is not small. Numbers: `t<id>=<n>` on every unit of the grupo of a
   `numeros` item (only its stems when a bracket or the count `n` says the number covers part of the grupo); with no grupo, nothing. Trinos: `tr` / `zz` / `trzz` (+ the sign) on the unit of the trino's head.
8. **Columns** (format section 4, in this order; two units of one pentagrama are in one column only when directly linked): (a) heads a place apart
   that touch (units of opposite stems) -> one column; (b) heads of different units that overlap sideways by more than half of the narrower head -> one column (an adorno only
   with another pentagrama); (c) a nota colgando (a unit in no grupo between two stems of a grupo of its pentagrama, alone in its column) -> the
   nearer stem's column when its centre is within one head width; an adorno has a column of its own otherwise. Two members of one grupo never
   share a column. Units of one part: the lowest head first, then the stem up.
9. **Marks**, by x among the columns (clefs, the armadura, the rest, a bar at one x in that order): `bar` (kind; the bar at or left of `lo` is not
   written); `clef S kind` (claves right of `lo`, or left of every bar line of the scene: the first compás of a línea); `key` (one mark for the armaduras of all pentagramas at one x; a becuadros armadura next to a
   new one is the cancellation, ignored; alone it is `key 0`; armaduras with no bar or head between them are one; counts that differ: the larger
   wins, noted); `8va S start` before the first column of S
   whose centre is at or after the number's x0 (never inside a grupo of notas de adorno: before its first note), `8va S end` after the last column
   of S whose heads end at or before the line's x1 (each only when the scene says the crop has it, the number up to 2 spaces left of `lo`);
   `zzend S` after the last column that a trino's wave passes (not when the wave leaves the crop); `rest <figure>` for a vertical line of silencios
   with no head on it and not inside a grupo of its pentagrama (the shorter figure; `redonda-o-blanca` is `1` when it hangs from a line, `2` when it
   sits on one; a dot of the silencio adds `.`).
10. **crop_bounds** cuts the compases of a crop from a línea scene (at least half inside the crop's box); **ctx_of** gives the ctx line in force at x.

The output of `read` is `(Annotation, boxes)`; `boxes` is the `boxes.json` of README section 5 (`line` = index of the line in `write(ann, "short")`).
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field

from aitu_backend.ocr.core.annotation import Annotation, Column, Head, Mark, Unit, parse, validate, write
from aitu_backend.ocr.core.annotation.model import BAR_KINDS, BEAMS, FIGURES, LETTERS, OCTAVA_KINDS
from aitu_backend.ocr.core.annotation.places import BOTTOM_LINE

# ------------------------------------------------------------------------------------------------ constants (spaces unless said)

DEFAULT_SPACE = 24.0  # px per staff space when the scene does not say
TOUCH_SS = 0.25  # two heads a place apart "touch" when the gap between their boxes in x is at most this (printed seconds touch; the boxes of the ink stand a few px apart)
ADORNO_JOINS_OTHER = True  # a nota de adorno joins the column of a head of another pentagrama that it overlaps by more than half (format 4.4)
SECOND_DX_HEADS = 1.3  # ... and their centres are at most this many head widths apart (a diagonal, never two columns far apart)
ADORNO_OWN_COLUMN = False  # 3B.4.10 (off): a nota de adorno does not join the column of a slow normal note (figure below ADORNO_OWN_FIGURE) of another pentagrama: it keeps a column of its own
ADORNO_OWN_FIGURE = 16  # the figure from which a normal note of another pentagrama still shares the column of a nota de adorno that it overlaps (a quarter or an eighth does not)
COLUMNS_STEM = False  # 3B.4.17 (off): the columns from the stem side of each unit (reader/columns.py): a head moved across its stem by a second never places its unit
OVERLAP_HALF = 0.5  # share of the narrower head that two heads must overlap (more than) to stand on one vertical line (format 4.2)
COLGANDO_HEADS = 1.0  # a nota colgando goes to the nearer stem of the grupo when their centres are at most one head width apart (format 4.3)
SIGN_GAP_SS = (-0.3, 4.0)  # gap from a sign's right edge to the head's left edge (dense chords stagger their signs far to the left)
SIGN_DY_SS = 1.0  # a sign goes to a head whose height is within this of its own (box centre, a flat's raised by FLAT_RISE_SS)
SIGN_EST_BONUS_SS = 3.0  # a sign whose box the scene only estimated (`est`) keeps the head it gives: its height says nothing
SIGN_UNMATCHED_SS = 0.5  # a sign stays alone rather than take a head farther than SIGN_DY_SS plus this
FLAT_RISE_SS = 0.55  # the box of a flat stands this far above its head (median 13 px at 24 px per space, 3B.2)
SIGN_GIVEN_BONUS_SS = 0.35  # the head the scene gives for a sign wins ties against a head this much nearer in height
# 3B.4.13: switches of the sign assignment (every one is OFF by default: with all of them off `signs()` is scene-7's, byte for byte)
SIGN_OTHER_PENT = False  # a sign that found no head in its own pentagrama may take a head of the neighbouring one (heads on ledger lines between two staffs) ...
SIGN_OTHER_GAP_SS = 1.0  # ... when its gap to that head is at most this ...
SIGN_OTHER_DY_SS = 0.5  # ... and its height within this of it (tight: the sign touches the head)
SIGN_NO_BAR = False  # a sign never belongs to a head across a bar line of the scene
SIGN_BAR_TOL_SS = 0.1  # a bar counts as between the sign and the head when it stands this far inside both edges
SIGN_NOHEAD_FAR = False  # a sign with no `head` from the scene that stands farther than SIGN_NOHEAD_GAP_SS from the head needs a chain of signs (staggered chord) to the head's column: ...
SIGN_NOHEAD_GAP_SS = 2.0  # ... else it is a key signature left in the alteraciones, a fingering or an extra: it takes no head
SIGN_CHAIN_LINK_SS = 1.0  # the chain: each sign starts at most this far right of the last one's right edge (and the vertical distance is at most SIGN_CHAIN_DY_SS)
SIGN_CHAIN_DY_SS = 6.0
SIGN_CHAIN_END_SS = 1.2  # ... and the last one stands at most this far from the head
SIGN_TOUCH = False  # the head the sign touches (gap up to SIGN_TOUCH_GAP_SS, height within SIGN_TOUCH_DY_SS) wins over a farther head that the scene gave
SIGN_TOUCH_GAP_SS = 0.6
SIGN_TOUCH_DY_SS = 0.75
SIGN_OVERLAP = False  # a sign whose box overlaps a head's box (gap below SIGN_OVERLAP_MIN_SS) is not that head's: not even the head the scene gives
SIGN_OVERLAP_MIN_SS = -0.1
FLAT_BOWL = False  # the height of a flat is taken from the bottom of its box (the bowl), not from its centre plus FLAT_RISE_SS
FLAT_BOWL_SS = 0.7  # the bowl's centre stands this far above the bottom of the flat's box
SIGN_GAP_COST = False  # the horizontal gap weighs SIGN_GAP_W in the cost (the head the sign touches wins a second), the given head's too
SIGN_GAP_W = 0.1  # px of cost per px of gap (the original weighs 0.01, on the non-given heads only)
DOT_DX_SS = (-0.3, 3.0)  # a puntillo with no head: its centre this far right of the head's right edge ...
DOT_DY_SS = 0.75  # ... and this close to the height of the head's centre
SAME_NOTE_DX_HEADS = (0.5, 1.35)  # the same note printed twice: centres this many head widths apart (figuras/predict.py)
SAME_NOTE_DY_SS = 0.25  # ... and at one height
OCT_SLACK_SS = 0.25  # head centres this close left of an octava's x0 (or right of its x1) are under it (the number stands over its first note)
OCT_LO_SLACK_SS = 2.0  # an octava whose number starts this far left of `lo` still starts in the crop (the bar line of the segmenter is not exact)
FIRST_BAR_TOL_SS = 2.0  # `lo` is the first bar of the scene when no bar stands more than this far left of it
BAR_LO_TOL_SS = 0.1  # a bar this close right of `lo` is the left edge bar (not written)
BAR_REPEAT_START = False  # 3B.4.13 (asked by 3B.4.14): the left edge bar of a crop that starts the línea is written when it is a repeat start (repeat-start / repeat-both) printed after a clef or the armadura of the línea (format section 7)
BAR_HI_TOL_SS = 0.1  # a bar this close right of `hi` closes the last compás
REST_HEAD_OVERLAP = 0.5  # a silencio on the vertical line of a head: they overlap by more than this share of the narrower box
REST_SAME_LINE = 0.5  # two silencios on one vertical line: they overlap by more than this share of the narrower box
KEY_JOIN_SS = 2.0  # armaduras of one pentagrama closer than this (box to box) are one chain (a cancellation, then the new armadura)
KEY_SAME_X_SS = 4.0  # armaduras of two pentagramas whose left edges are this close (chained: each to the last one) are one armadura (the clefs differ in width)
IN_COMPAS = 0.5  # share of a compás inside the crop's box for it to be in the crop (as lab/ocrs/baseline07_ann.py)
SM_SHARE = 0.5  # a unit is `sm` when at least this share of its heads is small
MAX_FIGURE_BEAMS = 4
EPS_X = 1e-3  # a mark "before" / "after" a column stands this far from its x
SKIP_MAX = 200  # most records in boxes["skipped"]

SIGN_OF = {"sostenido": "#", "bemol": "b", "becuadro": "n", "doble-sostenido": "x", "doble-bemol": "bb"}
CLEF_OF = {"clave-de-sol": "treble", "clave-de-fa": "bass"}
FIGURE_OF_BEAMS = {1: 8, 2: 16, 3: 32, 4: 64}
FIGURE_OF_GANCHOS = {1: 8, 2: 16, 3: 32, 4: 64}
REST_FIGURE = {"negra": 4, "corchea": 8, "semicorchea": 16, "fusa-o-mas-corta": 32}
TRILL_OF = {"tr": "tr", "zigzag": "zz", "tr-zigzag": "trzz"}
RANK = {"clef": 0, "key": 1, "rest": 2, "bar": 3, "octava": 4, "column": 5}


# ------------------------------------------------------------------------------------------------ small helpers


def _f(v, default=0.0) -> float:
    try:
        x = float(v)
        return x if math.isfinite(x) else default
    except (TypeError, ValueError):
        return default


def _box(d, key="box"):
    b = d.get(key) if isinstance(d, dict) else None
    if not b or len(b) != 4:
        return None
    try:
        out = [float(v) for v in b]
    except (TypeError, ValueError):
        return None
    return out if all(math.isfinite(v) for v in out) else None


def _union(boxes):
    boxes = [b for b in boxes if b]
    if not boxes:
        return None
    return [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]


def _key_text(count: int, kind: str) -> str:
    if kind == "becuadros" or count <= 0:
        return "0"
    return f"{min(int(count), 7)}{'#' if kind == 'sostenidos' else 'b'}"


def head_name(place: int, clef: str) -> tuple[str, int]:
    """The letter and octave of a head at `place` (0 the bottom line) on a pentagrama with `clef`."""
    letter, octave = BOTTOM_LINE[clef if clef in BOTTOM_LINE else "treble"]
    step = octave * 7 + LETTERS.index(letter) + int(place)
    return LETTERS[step % 7], step // 7


def _given(ctx: str) -> Annotation:
    text = ctx.strip()
    if not text.startswith("ctx"):
        text = "ctx " + text
    return parse(f"ann 1\n{text}\n")


@dataclass
class _Staff:
    index: int
    name: str
    small: bool
    x0: float
    x1: float
    lines: list  # [[x, y0..y4], ...]

    def ys(self, x: float):
        """The y of the five lines (top to bottom) at x, linear between the samples."""
        pts = [p for p in self.lines if isinstance(p, (list, tuple)) and len(p) >= 6]
        if not pts:
            return None
        if x <= pts[0][0]:
            return [float(v) for v in pts[0][1:6]]
        for a, b in zip(pts, pts[1:]):
            if x <= b[0]:
                t = 0.0 if b[0] == a[0] else (x - a[0]) / (b[0] - a[0])
                return [float(a[i] + t * (b[i] - a[i])) for i in range(1, 6)]
        return [float(v) for v in pts[-1][1:6]]


@dataclass
class _H:
    id: str
    box: list
    pent: int
    staff: str
    place: int
    small: bool
    hollow: object
    est: bool
    clef: str = "treble"
    letter: str = "C"
    octave: int = 4
    sign: str | None = None
    extra: list = field(default_factory=list)  # boxes of a dropped same-note head

    @property
    def cx(self):
        return (self.box[0] + self.box[2]) / 2

    @property
    def cy(self):
        return (self.box[1] + self.box[3]) / 2

    @property
    def w(self):
        return max(self.box[2] - self.box[0], 1.0)

    @property
    def step(self):
        return self.octave * 7 + LETTERS.index(self.letter)


@dataclass
class _U:
    uid: int
    kind: str  # "grupo" | "figura" | "adorno" | "orphan"
    staff: str
    pent: int
    heads: list
    figure: int = 4
    up: bool | None = None
    counts: tuple | None = None
    gkey: tuple | None = None  # the grupo of the b tag: ("g", id) or ("a", id)
    member: tuple = ()  # (owner id, member index): the parts of one stem share it
    owner: str = ""
    grace: str | None = None  # "gr" | "gr/"
    same_note: bool = False
    dots: int = 0
    trill: tuple | None = None
    number: tuple | None = None
    size: str | None = None
    palo: list | None = None

    @property
    def cx(self):
        return sum(h.cx for h in self.heads) / len(self.heads)

    @property
    def hw(self):
        return sum(h.w for h in self.heads) / len(self.heads)


# ------------------------------------------------------------------------------------------------ armaduras (shared by read and ctx_of)


def _separators(scene: dict) -> list[float]:
    """The x of every bar line and head of the scene: two armaduras with none of these between them are one printed armadura."""
    xs = [_f(b.get("x"), math.nan) for b in scene.get("bars") or [] if b.get("kind") not in ("start", "none")]
    for h in scene.get("heads") or []:
        b = _box(h)
        if b is not None:
            xs.append((b[0] + b[2]) / 2)
    return sorted(x for x in xs if math.isfinite(x))


def _key_clusters(scene: dict, sp: float) -> list[dict]:
    """The armaduras of the scene as marks: [{"x", "x1", "value", "ids", "box", "counts"}], left to right.

    One chain per pentagrama (a becuadros armadura just left of a new one is the cancellation: only the new one counts; a becuadros
    armadura alone is `0`); the chains of all pentagramas whose left edges are close are one mark, the larger count wins."""
    items = []
    for i, a in enumerate(scene.get("armaduras") or []):
        b = _box(a)
        if b is None:
            continue
        kind = a.get("kind")
        if kind not in ("sostenidos", "bemoles", "becuadros"):
            continue
        items.append((i, a.get("pentagrama"), b, kind, int(_f(a.get("count"), 0))))
    chains = []
    by_pent = defaultdict(list)
    for it in items:
        by_pent[it[1]].append(it)
    for pent, lst in by_pent.items():
        lst.sort(key=lambda t: t[2][0])
        cur = [lst[0]]
        for it in lst[1:]:
            if it[2][0] - cur[-1][2][2] <= KEY_JOIN_SS * sp:
                cur.append(it)
            else:
                chains.append(cur)
                cur = [it]
        chains.append(cur)
    marks = []
    for ch in chains:
        real = [t for t in ch if t[3] != "becuadros"]
        last = real[-1] if real else None
        value = _key_text(last[4], last[3]) if last else "0"
        count = (last[4] if last and value != "0" else 0)
        marks.append({"x": min(t[2][0] for t in ch), "x1": max(t[2][2] for t in ch), "value": value, "count": count,
                      "ids": [t[0] for t in ch], "box": _union([t[2] for t in ch]), "pents": {ch[0][1]}})
    marks.sort(key=lambda m: m["x"])
    out = []
    for m in marks:
        if out and m["x"] - out[-1]["last_x"] <= KEY_SAME_X_SS * sp:
            o = out[-1]
            o["last_x"] = m["x"]
            if m["count"] != o["count"]:
                o["differs"] = True
            if m["count"] > o["count"]:
                o["value"], o["count"] = m["value"], m["count"]
            o["ids"] += m["ids"]
            o["box"] = _union([o["box"], m["box"]])
            o["x1"] = max(o["x1"], m["x1"])
            o["pents"] |= m["pents"]
        else:
            out.append(dict(m, differs=False, last_x=m["x"]))
    for o in out:
        o["x0"] = o["x"]
        o["x"] = (o["box"][0] + o["box"][2]) / 2  # the mark stands at the centre of its box (like a clef)
    seps = _separators(scene)
    merged: list[dict] = []
    for o in out:
        if merged and not any(merged[-1]["x"] < x < o["x"] for x in seps):  # no bar or head between: the same printed armadura
            m = merged[-1]
            if o["count"] != m["count"]:
                m["differs"] = True
            if o["count"] > m["count"]:
                m["value"], m["count"] = o["value"], o["count"]
            m["ids"] += o["ids"]
            m["box"] = _union([m["box"], o["box"]])
            m["x1"] = max(m["x1"], o["x1"])
            m["pents"] |= o["pents"]
            m["x"] = (m["box"][0] + m["box"][2]) / 2
        else:
            merged.append(o)
    return merged


def _staff_names(staffs: list[dict], names) -> dict[int, tuple[str, bool]]:
    """scene staff index -> (name, small). `names`: a list of "U", ("X", True), "X,small"; None: U L X for the normal staffs, X Y for small."""
    norm, small = [], []
    if names:
        for n in names:
            if isinstance(n, (tuple, list)):
                nm, sm = str(n[0]), bool(n[1])
            else:
                nm, sm = str(n).split(",")[0], str(n).endswith(",small")
            (small if sm else norm).append(nm)
    else:
        norm = ["U", "L", "X"]
        small = ["X", "Y"]
    out = {}
    ni = si = 0
    for s in sorted(staffs, key=lambda s: int(_f(s.get("index"), 0))):
        if s.get("small"):
            if si < len(small):
                out[int(s["index"])] = (small[si], True)
            si += 1
        else:
            if ni < len(norm):
                out[int(s["index"])] = (norm[ni], False)
            ni += 1
    return out


def ctx_of(scene: dict, x: float, names=None) -> str:
    """The ctx line in force at x of a línea scene: the clef of each pentagrama (the last `claves` item at or left of x; at the start of the línea
    the first one printed) and the armadura (the last one at or left of x; the first one when it is printed before the first head).
    A footnote staff (``extra == "footnote"``, added by 3B.4.1) is no pentagrama of the ctx: it gets no name, as with a given ctx (the reader skips it)."""
    staffs = [s for s in scene.get("staffs") or [] if s.get("extra") != "footnote"]
    mapping = _staff_names(staffs, names)
    heads_x = [(_box(h) or [0, 0, 0, 0]) for h in scene.get("heads") or []]
    first_head = min(((b[0] + b[2]) / 2 for b in heads_x), default=math.inf)
    claves = defaultdict(list)
    for c in scene.get("claves") or []:
        b = _box(c)
        if b is not None and c.get("kind") in CLEF_OF:
            claves[c.get("pentagrama")].append(((b[0] + b[2]) / 2, CLEF_OF[c["kind"]]))
    fields = []
    k = 0
    for idx in sorted(mapping):
        name, small = mapping[idx]
        lst = sorted(claves.get(idx, []))
        before = [c for cx, c in lst if cx <= x]
        if before:
            clef = before[-1]
        elif lst:
            clef = lst[0][1]
        else:
            clef = "treble" if k == 0 else "bass"
        k += 1
        fields.append(f"{name}={clef}{',small' if small else ''}")
    sp = _f((scene.get("image") or {}).get("space"), DEFAULT_SPACE) or DEFAULT_SPACE
    clusters = _key_clusters(scene, sp)
    before = [c for c in clusters if c["x"] <= x]
    if before:
        key = before[-1]["value"]
    elif clusters and clusters[0]["x"] < first_head:
        key = clusters[0]["value"]
    else:
        key = "0"
    return "ctx " + " ".join(fields + [f"key={key}"])


def crop_bounds(linea_scene: dict, crop_box) -> tuple[float, float]:
    """(lo, hi): the first and last bar of the compases of the línea that are at least half inside the crop's box (línea pixels)."""
    if isinstance(crop_box, dict):
        crop_box = crop_box.get("box")
    bx0, bx1 = float(crop_box[0]), float(crop_box[2])
    picked = []
    for c in linea_scene.get("compases") or []:
        a, b = _f(c.get("x0")), _f(c.get("x1"))
        if b > a and (min(b, bx1) - max(a, bx0)) / (b - a) >= IN_COMPAS:
            picked.append((a, b))
    if not picked:
        return bx0, bx1
    return min(a for a, _ in picked), max(b for _, b in picked)


def _col_x(col) -> float:
    """Where a column stands in the left to right order: the mean x of its heads."""
    return sum(h.cx for u in col for h in u.heads) / sum(len(u.heads) for u in col)


def _grace_order(cols: list) -> list:
    """A column of notas de adorno that stands on the vertical line of a normal head of its own pentagrama (a grupo of small notes that closes a
    trino, or leans on a note) is ordered against that column by the left edges of the heads: the small note that starts right of the normal
    head comes after it, one that starts left of it comes before (the centres of a small and a normal head are not comparable)."""
    def adorno_only(c):
        return all(u.kind == "adorno" for u in c)

    def edge(c, staff, adorno):
        hs = [h for u in c if u.staff == staff and (u.kind == "adorno") == adorno for h in u.heads]
        return (min(h.box[0] for h in hs), max(h.box[2] for h in hs)) if hs else None

    cols = list(cols)
    for _ in range(len(cols)):
        moved = False
        for k in range(len(cols) - 1):
            a, b = cols[k], cols[k + 1]
            if adorno_only(a) == adorno_only(b):
                continue
            g, n = (a, b) if adorno_only(a) else (b, a)
            for staff in {u.staff for u in g}:
                eg, en = edge(g, staff, True), edge(n, staff, False)
                if eg is None or en is None or min(eg[1], en[1]) <= max(eg[0], en[0]):
                    continue  # no overlap in x: the centres decide
                grace_first = eg[0] < en[0]
                if (g is a) != grace_first:
                    cols[k], cols[k + 1] = b, a
                    moved = True
                break
        if not moved:
            break
    return cols


# ------------------------------------------------------------------------------------------------ the reader


class _Reader:
    def __init__(self, scene: dict, ctx: str, lo: float, hi: float):
        self.scene = scene
        self.given = _given(ctx)
        self.lo, self.hi = float(lo), float(hi)
        img = scene.get("image") or {}
        self.sp = _f(img.get("space"), DEFAULT_SPACE) or DEFAULT_SPACE
        self.crop = img.get("crop") or img.get("id") or ""
        self.skipped: list[dict] = []
        self.notes: list[dict] = []
        self.heads: dict[str, _H] = {}
        self.units: list[_U] = []
        self.alias: dict[str, str] = {}
        self.lost: set[str] = set()
        self.head_units: dict[str, list[_U]] = defaultdict(list)

    # -------------------------------------------------------------------------- bookkeeping

    def skip(self, what: str, id_, why: str, box=None):
        if len(self.skipped) < SKIP_MAX:
            self.skipped.append({"what": what, "id": id_, "why": why, "box": box})

    def mark_inside(self, x: float) -> bool:
        """A clef or an armadura belongs to the crop when it stands right of `lo` (the bar at the left edge closes the compás before), or left
        of it when `lo` is the first bar line of the scene (the crop starts the línea: the segmenter's first bar may stand after the clef).
        A crop in the middle of a línea scene has bars left of `lo`: the clefs and the armadura of the línea start are not its."""
        return (self.lo < x <= self.hi + 1e-6) or (x <= self.lo and self.lo <= self.first_bar + FIRST_BAR_TOL_SS * self.sp)

    def inside(self, x: float) -> bool:
        return self.lo - 1e-6 <= x <= self.hi + 1e-6

    # -------------------------------------------------------------------------- 1. staffs, names, clefs

    def staffs(self):
        raw = [s for s in self.scene.get("staffs") or [] if isinstance(s, dict) and "index" in s]
        over = []
        for s in raw:
            x0, x1 = _f(s.get("x0"), -math.inf), _f(s.get("x1"), math.inf)
            if x1 >= self.lo and x0 <= self.hi:
                over.append(s)
        mapping = _staff_names(over, [(s.name, s.small) for s in self.given.staves])
        self.staff_by_pent: dict[int, _Staff] = {}
        for s in over:
            i = int(s["index"])
            if i in mapping:
                nm, sm = mapping[i]
                self.staff_by_pent[i] = _Staff(i, nm, sm, _f(s.get("x0"), -math.inf), _f(s.get("x1"), math.inf), s.get("lines") or [])
            else:
                self.skip("staff", i, "no name left in the ctx line")
        bars = [_f(b.get("x"), math.nan) for b in self.scene.get("bars") or []]
        bars = [x for x in bars if math.isfinite(x)]
        self.first_bar = min(bars, default=math.inf)
        self.order = [s.name for s in self.given.staves]
        self.clef0 = {s.name: s.clef for s in self.given.staves}
        # clef changes inside the crop, in x order
        self.clef_marks: dict[str, list] = defaultdict(list)
        self.clef_items = []
        for i, c in enumerate(self.scene.get("claves") or []):
            b = _box(c)
            st = self.staff_by_pent.get(c.get("pentagrama"))
            if b is None or st is None:
                continue
            if c.get("kind") not in CLEF_OF:
                self.skip("clave", c.get("id", i), f"unknown clef kind {c.get('kind')!r}", b)
                continue
            cx = (b[0] + b[2]) / 2
            if not self.mark_inside(cx):
                continue
            self.clef_marks[st.name].append((cx, CLEF_OF[c["kind"]]))
            self.clef_items.append((cx, st.name, CLEF_OF[c["kind"]], i, b))
        for v in self.clef_marks.values():
            v.sort()

    def clef_at(self, name: str, x: float) -> str:
        clef = self.clef0.get(name, "treble")
        for cx, k in self.clef_marks.get(name, []):
            if cx <= x:
                clef = k
        return clef if clef in BOTTOM_LINE else "treble"

    # -------------------------------------------------------------------------- 2. heads, units

    def read_heads(self):
        for i, h in enumerate(self.scene.get("heads") or []):
            b = _box(h)
            st = self.staff_by_pent.get(h.get("pentagrama"))
            hid = str(h.get("id", f"h{i}"))
            if b is None or st is None:
                if b is not None and h.get("pentagrama") not in self.staff_by_pent and self.inside((b[0] + b[2]) / 2):
                    self.skip("head", hid, "pentagrama not in the crop's ctx", b)
                continue
            if not self.inside((b[0] + b[2]) / 2):
                continue
            hh = _H(hid, b, int(h["pentagrama"]), st.name, int(round(_f(h.get("place"), 0))), bool(h.get("small")), h.get("hollow"),
                    bool(h.get("est")))
            hh.clef = self.clef_at(st.name, hh.cx)
            hh.letter, hh.octave = head_name(hh.place, hh.clef)
            self.heads[hid] = hh

    def _parts(self, ids) -> dict[str, list[_H]]:
        out: dict[str, list[_H]] = {}
        for i in ids or []:
            h = self.heads.get(str(i))
            if h is not None:
                out.setdefault(h.staff, []).append(h)
        return out

    def _new(self, kind, staff_heads, **kw) -> list[_U]:
        made = []
        for staff, hs in staff_heads.items():
            hs = sorted({h.id: h for h in hs}.values(), key=lambda h: h.place)
            u = _U(len(self.units), kind, staff, hs[0].pent, hs, **kw)
            self.units.append(u)
            made.append(u)
        return made

    def _stem(self, up, palo, heads) -> bool | None:
        if isinstance(up, bool):
            return up
        if palo is not None and heads:
            return (palo[0] + palo[2]) / 2 > sum(h.cx for h in heads) / len(heads)
        return None

    def build_units(self):
        for g in self.scene.get("grupos") or []:
            gid = str(g.get("id"))
            for mi, m in enumerate(g.get("members") or []):
                parts = self._parts(m.get("heads"))
                if not parts:
                    continue
                left, right = int(_f(m.get("left"), 0)), int(_f(m.get("right"), 0))
                for u in self._new("grupo", parts, gkey=("g", gid), member=(gid, mi), owner=gid,
                                   counts=(left, right) if max(left, right) > 0 else None):
                    u.figure = int(_f(m.get("figure"), 8))
                    u.palo = _box(m, "palo")
                    u.up = self._stem(m.get("up"), u.palo, u.heads)
        for f in self.scene.get("figuras") or []:
            fid = str(f.get("id"))
            parts = self._parts(f.get("heads"))
            if not parts:
                continue
            for u in self._new("figura", parts, member=(fid, 0), owner=fid):
                u.palo = _box(f, "palo")
                u.up = self._stem(f.get("up"), u.palo, u.heads)
                u.same_note = bool(f.get("same_note"))
                fig = int(_f(f.get("figure"), 0))
                if fig not in FIGURES:
                    gan = int(_f(f.get("ganchos"), 0))
                    fig = FIGURE_OF_GANCHOS.get(gan) or (2 if all(h.hollow for h in u.heads) and u.palo else 4)
                u.figure = fig
        for a in self.scene.get("adornos") or []:
            aid = str(a.get("id"))
            in_time = bool(a.get("in_time"))
            is_grupo = a.get("kind") == "grupo"
            for mi, m in enumerate(a.get("members") or []):
                parts = self._parts(m.get("heads"))
                if not parts:
                    continue
                slash = bool(a.get("slash") or m.get("slash"))
                left, right = int(_f(m.get("left"), 0)), int(_f(m.get("right"), 0))
                kind = ("grupo" if is_grupo else "figura") if in_time else "adorno"
                for u in self._new(kind, parts, member=(aid, mi), owner=aid,
                                   gkey=("a", aid) if is_grupo else None,
                                   counts=(left, right) if max(left, right) > 0 and is_grupo else None,
                                   grace=None if in_time else ("gr/" if slash else "gr")):
                    u.palo = _box(m, "palo")
                    u.up = self._stem(m.get("up"), u.palo, u.heads)
                    fig = int(_f(m.get("figure"), 0))
                    if fig not in FIGURES:
                        fig = FIGURE_OF_GANCHOS.get(int(_f(m.get("ganchos"), 0))) or 8
                    u.figure = fig
        used = {h.id for u in self.units for h in u.heads}
        orphans = [h for h in self.heads.values() if h.id not in used]
        for h in sorted(orphans, key=lambda h: (h.cx, h.place)):
            u = _U(len(self.units), "orphan", h.staff, h.pent, [h], figure=1 if h.hollow else 4, member=(h.id, 0), owner=h.id)
            self.units.append(u)

    # -------------------------------------------------------------------------- 3. shared heads

    def same_notes(self):
        """The same note printed twice (`same_note`): one head is dropped, the other keeps the unit of the grupo, else of the shorter figure."""
        sp = self.sp
        flagged = [u for u in self.units if u.same_note]
        done: set[str] = set()
        for u in flagged:
            for h in list(u.heads):
                if h.id in done:
                    continue
                for v in self.units:
                    if v is u or v.pent != u.pent or v.kind == "adorno" or u.kind == "adorno":
                        continue
                    for g in v.heads:
                        if g.id in done or g.id == h.id or g.place != h.place:
                            continue
                        dx = abs(g.cx - h.cx) / max(h.w, g.w)
                        if not (SAME_NOTE_DX_HEADS[0] <= dx <= SAME_NOTE_DX_HEADS[1]) or abs(g.cy - h.cy) > SAME_NOTE_DY_SS * sp:
                            continue
                        rank = lambda x: (x.kind == "grupo", x.figure)  # noqa: E731
                        keep, drop, kh, dh = (u, v, h, g) if rank(u) >= rank(v) else (v, u, g, h)
                        drop.heads = [x for x in drop.heads if x.id != dh.id]
                        kh.extra.append(dh.box)
                        self.alias[dh.id] = kh.id
                        self.lost.add(dh.id)
                        done.update((dh.id, kh.id))
                        break
                    else:
                        continue
                    break
        self.units = [u for u in self.units if u.heads]

    def shared_heads(self):
        by_head: dict[str, list[_U]] = defaultdict(list)
        for u in self.units:
            for h in u.heads:
                by_head[h.id].append(u)
        for hid, us in by_head.items():
            if len(us) < 2:
                continue
            grupos = [u for u in us if u.kind == "grupo"]
            if len(grupos) >= 2:
                keep = grupos
            elif len(grupos) == 1:
                keep = grupos
            else:
                normal = [u for u in us if u.kind != "adorno"] or us
                keep = [max(normal, key=lambda u: u.figure)]
            for u in us:
                if u not in keep:
                    u.heads = [h for h in u.heads if h.id != hid]
        self.units = [u for u in self.units if u.heads]
        for u in self.units:
            for h in u.heads:
                self.head_units[h.id].append(u)

    # -------------------------------------------------------------------------- 4. signs, dots, trills, numbers

    def resolve(self, hid):
        return self.alias.get(hid, hid) if hid is not None else None

    def signs(self):
        """One sign per head, by pixels: every sign (with a `head` or not) is matched to the heads of its pentagrama to its right whose height is
        within `SIGN_DY_SS` of its own (a flat's box stands higher than its head), the nearest pairs first. The `head` the scene gives is a candidate
        with a bonus: in a dense chord with staggered signs the scene's nearest head is often the neighbour of the right one."""
        sp = self.sp
        alive = {h.id: h for u in self.units for h in u.heads}
        recs = []
        for i, a in enumerate(self.scene.get("alteraciones") or []):
            b = _box(a)
            st = self.staff_by_pent.get(a.get("pentagrama"))
            text = SIGN_OF.get(a.get("kind"))
            if b is None or st is None or not self.inside((b[0] + b[2]) / 2):
                continue
            if text is None:
                self.skip("alteracion", a.get("id", i), f"unknown kind {a.get('kind')!r}", b)
                continue
            given = self.resolve(str(a["head"])) if a.get("head") is not None else None
            if a.get("head") is not None and given not in alive and str(a.get("head")) not in self.heads:
                self.skip("alteracion", a.get("id", i), "its head is outside the crop", b)
                continue
            recs.append((i, a, b, text, given))
        cands = []
        bars = [_f(x.get("x"), math.nan) for x in self.scene.get("bars") or []] if SIGN_NO_BAR else []
        bars = [x for x in bars if math.isfinite(x)]

        def across_bar(b, h) -> bool:
            return bool(bars) and any(b[2] - SIGN_BAR_TOL_SS * sp <= x <= h.box[0] + SIGN_BAR_TOL_SS * sp for x in bars)

        def chained(ri, b, h) -> bool:
            """a chain of signs of its pentagrama (each starting at most SIGN_CHAIN_LINK_SS right of the last one's right edge) reaches the head's column"""
            pent = recs[ri][1].get("pentagrama")
            front, seen = [ri], {ri}
            while front:
                cur = front.pop()
                cb = recs[cur][2]
                if h.box[0] - cb[2] <= SIGN_CHAIN_END_SS * sp and cur != ri:
                    return True
                for rj, (_, a2, b2, _, _) in enumerate(recs):
                    if rj in seen or a2.get("pentagrama") != pent or b2[2] > h.box[0] + 0.3 * sp:
                        continue
                    if cb[0] - 0.3 * sp <= b2[0] and b2[0] - cb[2] <= SIGN_CHAIN_LINK_SS * sp and abs((b2[1] + b2[3] - cb[1] - cb[3]) / 2) <= SIGN_CHAIN_DY_SS * sp:
                        seen.add(rj)
                        front.append(rj)
            return False

        for ri, (i, a, b, text, given) in enumerate(recs):
            if FLAT_BOWL and text in ("b", "bb"):
                scy = b[3] - FLAT_BOWL_SS * sp
            else:
                scy = (b[1] + b[3]) / 2 + (FLAT_RISE_SS * sp if text in ("b", "bb") else 0.0)
            nown = len(cands)
            pairs = []
            for h in alive.values():
                if h.pent != a.get("pentagrama"):
                    continue
                dy = abs(h.cy - scy)
                gap = h.box[0] - b[2]
                if SIGN_NO_BAR and across_bar(b, h):
                    continue
                if SIGN_OVERLAP and gap < SIGN_OVERLAP_MIN_SS * sp:
                    continue
                if SIGN_NOHEAD_FAR and a.get("head") is None and gap > SIGN_NOHEAD_GAP_SS * sp and not chained(ri, b, h):
                    continue
                pairs.append((h, dy, gap))
            touch = SIGN_TOUCH and any(SIGN_GAP_SS[0] * sp <= gap <= SIGN_TOUCH_GAP_SS * sp and dy <= SIGN_TOUCH_DY_SS * sp for _, dy, gap in pairs)
            for h, dy, gap in pairs:
                if h.id == given:
                    if touch and gap > SIGN_TOUCH_GAP_SS * sp:
                        continue
                    cands.append((dy - (SIGN_EST_BONUS_SS if a.get("est") else SIGN_GIVEN_BONUS_SS) * sp + (SIGN_GAP_W * abs(gap) if SIGN_GAP_COST else 0.0), ri, h.id))
                elif SIGN_GAP_SS[0] * sp <= gap <= SIGN_GAP_SS[1] * sp and dy <= SIGN_DY_SS * sp:
                    cands.append((dy + (SIGN_GAP_W if SIGN_GAP_COST else 0.01) * abs(gap), ri, h.id))
            if SIGN_OTHER_PENT and len(cands) == nown:
                for h in alive.values():
                    if abs(h.pent - a.get("pentagrama")) != 1:
                        continue
                    dy = abs(h.cy - scy)
                    gap = h.box[0] - b[2]
                    if SIGN_NO_BAR and across_bar(b, h):
                        continue
                    if SIGN_GAP_SS[0] * sp <= gap <= SIGN_OTHER_GAP_SS * sp and dy <= SIGN_OTHER_DY_SS * sp:
                        cands.append((dy + 0.01 * abs(gap), ri, h.id))
        # the cheapest one-to-one matching (a sign may stay alone at the cost of `unmatched`)
        used: set[int] = set()
        if cands:
            import numpy as np  # noqa: PLC0415
            from scipy.optimize import linear_sum_assignment  # noqa: PLC0415

            hids = sorted({c[2] for c in cands})
            col = {h: k for k, h in enumerate(hids)}
            unmatched = (SIGN_DY_SS + SIGN_UNMATCHED_SS) * sp
            cost = np.full((len(recs), len(hids) + len(recs)), 1e6)
            for ri in range(len(recs)):
                cost[ri, len(hids) + ri] = unmatched  # its own "no head" column
            for c, ri, hid in cands:
                cost[ri, col[hid]] = min(cost[ri, col[hid]], c + SIGN_GIVEN_BONUS_SS * sp + 1.0)  # >= 1: never below the lone cost's order
            rows, cols = linear_sum_assignment(cost)
            for ri, ck in zip(rows, cols):
                if ck < len(hids) and cost[ri, ck] < 1e5:
                    alive[hids[ck]].sign = recs[ri][3]
                    used.add(ri)
        for ri, (i, a, b, text, given) in enumerate(recs):
            if ri not in used:
                self.skip("alteracion", a.get("id", i), "no head to attach it to", b)

    def dots(self):
        sp = self.sp
        alive = {h.id: h for u in self.units for h in u.heads}
        for i, p in enumerate(self.scene.get("puntillos") or []):
            if p.get("of") == "silencio" or p.get("silencio") is not None:
                continue
            b = _box(p)
            if b is None or not self.inside((b[0] + b[2]) / 2):
                continue
            order = max(1, min(int(_f(p.get("order"), 1)), 3))
            hid = str(p["head"]) if p.get("head") is not None else None
            if hid in self.lost:
                continue  # the dot of the longer one of the same note is dropped
            hid = self.resolve(hid)
            if hid not in alive:
                best = None
                cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
                for h in alive.values():
                    if h.pent != p.get("pentagrama"):
                        continue
                    dx = cx - h.box[2]
                    if DOT_DX_SS[0] * sp <= dx <= DOT_DX_SS[1] * sp and abs(cy - h.cy) <= DOT_DY_SS * sp and (best is None or dx < best[0]):
                        best = (dx, h.id)
                if best is None:
                    self.skip("puntillo", i, "no head at its left", b)
                    continue
                hid = best[1]
            for u in self.head_units.get(hid, []):
                u.dots = max(u.dots, order)

    def trinos(self):
        alive = {h.id: h for u in self.units for h in u.heads}
        self.trino_unit: dict[int, _U] = {}
        for i, t in enumerate(self.scene.get("trinos") or []):
            b = _box(t)
            kind = TRILL_OF.get(t.get("kind"))
            if b is None or not self.inside(b[0] + 0.5 * min(b[2] - b[0], self.sp)):  # its start: the wave may leave the crop
                continue
            if kind is None:
                self.skip("trino", i, f"unknown kind {t.get('kind')!r}", b)
                continue
            hid = self.resolve(str(t["head"])) if t.get("head") is not None else None
            if hid not in alive:
                cx = (b[0] + b[2]) / 2
                cs = [h for h in alive.values() if h.pent == t.get("pentagrama")]
                if not cs:
                    self.skip("trino", i, "no head for it", b)
                    continue
                hid = min(cs, key=lambda h: (abs(h.cx - cx), -h.place)).id
            us = [u for u in self.head_units.get(hid, [])]
            if not us:
                self.skip("trino", i, "its head is in no unit", b)
                continue
            u = us[0]
            if u.trill is not None:
                self.skip("trino", i, "the unit already has a trino", b)
                continue
            alt = SIGN_OF.get((t.get("alteracion") or {}).get("kind")) if isinstance(t.get("alteracion"), dict) else None
            u.trill = (kind, alt)
            self.trino_unit[i] = u

    def numbers(self):
        """`t<id>=<n>` on the units of the grupo under a printed number: the units that hold its `heads` (contract), else the stems of its
        `members`, else all of them unless the number covers only some of its stems (a bracket says which; else the window of `n` stems centred on it)."""
        by_grupo: dict[str, dict[tuple, list[_U]]] = defaultdict(lambda: defaultdict(list))
        for u in self.units:
            if u.gkey and u.gkey[0] == "g":
                by_grupo[u.gkey[1]][u.member].append(u)
        nid = 0
        items = sorted(enumerate(self.scene.get("numeros") or []), key=lambda t: (_box(t[1]) or [0])[0])
        for i, n in items:
            gid = n.get("grupo")
            b = _box(n)
            value = int(_f(n.get("n"), 0))
            heads = [self.resolve(str(h)) for h in n.get("heads") or []]
            if heads:  # the contract says which heads it covers: the units that hold them (of a grupo)
                us = [u for h in dict.fromkeys(heads) for u in self.head_units.get(h, []) if u.gkey and u.gkey[0] == "g" and u.number is None]
                if us and value > 0:
                    nid += 1
                    for u in {id(u): u for u in us}.values():
                        u.number = (nid, value)
                continue
            if gid is None:
                continue  # the format writes numbers only on grupos
            stems = by_grupo.get(str(gid))
            if not stems:
                continue
            if value <= 0:
                self.skip("numero", i, "no value", b)
                continue
            if n.get("members"):  # indexes of its stems in the grupo
                want = {int(m) for m in n["members"] if isinstance(m, (int, float))}
                us = [u for key, group in stems.items() if key[1] in want for u in group if u.number is None]
                if us:
                    nid += 1
                    for u in us:
                        u.number = (nid, value)
                    continue
            free = sorted((us for us in stems.values() if all(u.number is None for u in us)), key=lambda us: us[0].cx)
            if not free:
                self.skip("numero", i, "the grupo already has a number", b)
                continue
            chosen = free
            br = _box(n, "bracket")
            span = br or b
            if br is not None:
                inside = [us for us in free if span[0] - self.sp <= us[0].cx <= span[2] + self.sp]
                chosen = inside or free
            elif len(free) > value and b is not None:
                mid = (b[0] + b[2]) / 2
                best = min(range(len(free) - value + 1), key=lambda k: abs(sum(u[0].cx for u in free[k:k + value]) / value - mid))
                chosen = free[best:best + value]
            nid += 1
            for us in chosen:
                for u in us:
                    u.number = (nid, value)

    # -------------------------------------------------------------------------- 5. figure, counts, tags

    def finish_units(self):
        by_g: dict[tuple, list[_U]] = defaultdict(list)
        for u in self.units:
            if u.gkey:
                by_g[u.gkey].append(u)
        for gk, us in by_g.items():
            stems = {u.member for u in us}
            if len(stems) == 1 and all(u.counts is None or u.counts == (0, 0) for u in us):
                for u in us:  # one stem and no counts: no grupo in the crop, only ganchos
                    u.gkey, u.counts = None, None
                    if u.figure not in BEAMS:
                        u.figure = 8
        for u in self.units:
            if u.gkey:
                if u.counts is not None and max(u.counts) > 0:
                    n = min(max(u.counts), MAX_FIGURE_BEAMS)
                    u.counts = (min(u.counts[0], n), min(u.counts[1], n))
                    u.figure = FIGURE_OF_BEAMS[n]
                else:
                    u.counts = None
                    if u.figure not in BEAMS:
                        u.figure = 8
                if u.up is None:
                    u.up = True
            elif u.kind == "adorno" and u.up is None and u.figure >= 2:
                u.up = None
            if u.figure == 1:
                u.up = None
        # size
        small_staff = {s.name for s in self.staff_by_pent.values() if s.small}
        for u in self.units:
            if u.grace:
                u.size = u.grace
            elif u.staff in small_staff:
                u.size = None
            else:
                u.size = "sm" if sum(h.small for h in u.heads) / len(u.heads) >= SM_SHARE else None

    # -------------------------------------------------------------------------- 6. columns

    def columns(self) -> list[list[_U]]:
        if COLUMNS_STEM:
            from . import columns as _C
            return _C.columns(self)
        sp = self.sp
        us = self.units
        n = len(us)
        parent = list(range(n))

        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        members: dict[int, list[int]] = {i: [i] for i in range(n)}
        direct: list[set[int]] = [set() for _ in range(n)]

        def link(i, j):
            direct[i].add(j)
            direct[j].add(i)

        def linked(i, j):
            if j in direct[i]:
                return True
            return any(us[c].pent != us[i].pent for c in direct[i] & direct[j])

        def can_merge(a, b):
            for i in members[a]:
                for j in members[b]:
                    ui, uj = us[i], us[j]
                    if ui.gkey and ui.gkey == uj.gkey and ui.member != uj.member:
                        return False
                    if ui.pent == uj.pent and not linked(i, j):
                        return False
            return True

        def union(i, j, force=False):
            a, b = find(i), find(j)
            if a == b:
                return
            if not force and not can_merge(a, b):
                return
            parent[b] = a
            members[a] += members.pop(b)

        # forced: the parts of one stem, and the units that share a head
        by_member: dict[tuple, list[int]] = defaultdict(list)
        by_head: dict[str, list[int]] = defaultdict(list)
        for i, u in enumerate(us):
            if u.member:
                by_member[u.member].append(i)
            for h in u.heads:
                by_head[h.id].append(i)
        for grp in list(by_member.values()) + list(by_head.values()):
            for j in grp[1:]:
                link(grp[0], j)
                union(grp[0], j, force=True)

        # candidate links
        seconds, overlaps = [], []
        own_pairs: list[tuple[int, int]] = []  # (nota de adorno, slow normal note of another pentagrama) kept apart by ADORNO_OWN_COLUMN
        for i in range(n):
            for j in range(i + 1, n):
                ui, uj = us[i], us[j]
                if ui.gkey and ui.gkey == uj.gkey and ui.member != uj.member:
                    continue
                same_pent = ui.pent == uj.pent
                if same_pent and (ui.kind == "adorno") != (uj.kind == "adorno"):
                    continue  # a nota de adorno has a column of its own next to a normal note of its pentagrama (two adornos may share one)
                best_ov = 0.0
                second = False
                for a in ui.heads:
                    for b in uj.heads:
                        for ab in [a.box] + a.extra:
                            for bb in [b.box] + b.extra:
                                ov = min(ab[2], bb[2]) - max(ab[0], bb[0])
                                narrow = max(min(ab[2] - ab[0], bb[2] - bb[0]), 1.0)
                                best_ov = max(best_ov, ov / narrow)
                        if same_pent and abs(a.place - b.place) == 1 and (ui.up is None or uj.up is None or ui.up != uj.up):
                            gap = max(a.box[0], b.box[0]) - min(a.box[2], b.box[2])
                            if gap <= TOUCH_SS * sp and abs(a.cx - b.cx) <= SECOND_DX_HEADS * max(a.w, b.w):
                                second = True
                if second:
                    seconds.append((i, j))
                    link(i, j)
                if ADORNO_OWN_COLUMN and best_ov > OVERLAP_HALF and (ui.kind == "adorno") != (uj.kind == "adorno") and (uj if ui.kind == "adorno" else ui).figure < ADORNO_OWN_FIGURE:
                    own_pairs.append((i, j) if ui.kind == "adorno" else (j, i))
                    best_ov = 0.0
                if best_ov > OVERLAP_HALF and (ADORNO_JOINS_OTHER or not (ui.kind == "adorno" or uj.kind == "adorno")):
                    overlaps.append((-best_ov, i, j))
                    link(i, j)
        for i, j in seconds:
            union(i, j)
        for _, i, j in sorted(overlaps):
            union(i, j)

        # nota colgando
        stems_of: dict[tuple, list[int]] = defaultdict(list)
        for i, u in enumerate(us):
            if u.kind == "grupo" and u.gkey:
                stems_of[(u.gkey, u.pent)].append(i)
        for i, u in enumerate(us):
            if u.kind not in ("figura", "orphan") or len(members[find(i)]) > 1:
                continue
            best = None
            for (gk, pent), idxs in stems_of.items():
                if pent != u.pent:
                    continue
                idxs = sorted(idxs, key=lambda k: us[k].cx)
                for a, b in zip(idxs, idxs[1:]):
                    if us[a].cx < u.cx < us[b].cx:
                        for k in (a, b):
                            d = abs(u.cx - us[k].cx)
                            if best is None or d < best[0]:
                                best = (d, k)
            if best is not None and best[0] <= COLGANDO_HEADS * u.hw:
                link(i, best[1])
                union(i, best[1])

        cols = [[us[i] for i in sorted(m)] for m in members.values()]
        cols.sort(key=_col_x)
        cols = _grace_order(cols)
        if own_pairs:
            cols = self._own_after(cols, us, own_pairs)
        return cols

    @staticmethod
    def _own_after(cols: list, us: list, pairs: list) -> list:
        """ADORNO_OWN_COLUMN: the column of a nota de adorno that was kept apart from the slow note of the other pentagrama stands after that note's column
        (the truths write the note first, then the adorno in a column of its own)."""
        cols = list(cols)
        for g, nn in pairs:
            ig = next((k for k, c in enumerate(cols) if any(u is us[g] for u in c)), None)
            inn = next((k for k, c in enumerate(cols) if any(u is us[nn] for u in c)), None)
            if ig is None or inn is None or ig >= inn or any(u.kind != "adorno" for u in cols[ig]):
                continue
            cols.insert(inn, cols.pop(ig))  # the adorno column moves to just after the note's column (the pop shifts it one left)
        return cols

    # -------------------------------------------------------------------------- 7. marks

    def bar_marks(self):
        sp = self.sp
        out = []
        ys = [s.ys((self.lo + self.hi) / 2) for s in self.staff_by_pent.values()]
        ys = [y for y in ys if y]
        top, bottom = (min(y[0] for y in ys), max(y[4] for y in ys)) if ys else (0.0, 0.0)
        for i, b in enumerate(self.scene.get("bars") or []):
            x = _f(b.get("x"), math.nan)
            if not math.isfinite(x) or x > self.hi + BAR_HI_TOL_SS * sp:
                continue
            if x <= self.lo + BAR_LO_TOL_SS * sp and not (BAR_REPEAT_START and self.repeat_start(b, x)):
                continue
            kind = b.get("kind")
            if kind in (None, "normal"):
                value = None
            elif kind in BAR_KINDS:
                value = kind
            else:
                continue  # "start" and "none" are no bar line of the print
            out.append((x, RANK["bar"], Mark("bar", None, value), {"kind": "bar", "id": i, "box": [x - 2, top, x + 2, bottom], "est": bool(b.get("est"))}))
        return out

    def repeat_start(self, b, x: float) -> bool:
        """the bar at `lo` of a crop that starts the línea (`lo` is the scene's first bar) is a repeat start printed after a clef or an armadura of the línea"""
        if b.get("kind") not in ("repeat-start", "repeat-both") or abs(x - self.lo) > BAR_LO_TOL_SS * self.sp + 1e-6:
            return False
        if self.lo > self.first_bar + FIRST_BAR_TOL_SS * self.sp:
            return False
        left = [_box(c) for c in self.scene.get("claves") or []] + [_box(a) for a in self.scene.get("armaduras") or []]
        return any(bb is not None and bb[2] <= x + 1e-6 for bb in left)

    def clef_key_marks(self):
        out = []
        for cx, name, kind, i, b in self.clef_items:
            out.append((cx, RANK["clef"], Mark("clef", name, kind), {"kind": "clef", "id": i, "box": b, "est": bool(self.scene["claves"][i].get("est"))}))
        self.key_out = []
        for m in _key_clusters(self.scene, self.sp):
            if not self.mark_inside(m["x"]):
                continue
            if m["differs"]:
                self.notes.append({"what": "key", "why": "the armaduras of the pentagramas have different counts: the larger one is written", "box": m["box"]})
            out.append((m["x"], RANK["key"], Mark("key", None, m["value"]), {"kind": "key", "id": m["ids"][0], "box": m["box"],
                                                                         "est": any(bool((self.scene["armaduras"][k]).get("est")) for k in m["ids"])}))
        return out

    def rest_marks(self):
        sp = self.sp
        staffs = self.staff_by_pent
        sil = []
        for i, s in enumerate(self.scene.get("silencios") or []):
            b = _box(s)
            st = staffs.get(s.get("pentagrama"))
            if b is None or st is None or not self.inside((b[0] + b[2]) / 2):
                continue
            kind = s.get("kind")
            if kind == "redonda-o-blanca":
                ys = st.ys((b[0] + b[2]) / 2)
                fig = 1
                if ys:
                    fig = 1 if abs(b[1] - ys[1]) <= abs(b[3] - ys[2]) else 2
            elif kind in REST_FIGURE:
                fig = REST_FIGURE[kind]
            else:
                continue  # a slur piece or no kind: no silencio
            dots = 1 if s.get("puntillo") else 0
            sid = s.get("id")
            for p in self.scene.get("puntillos") or []:
                if p.get("silencio") is not None and p.get("silencio") == sid and sid is not None:
                    dots = max(dots, int(_f(p.get("order"), 1)))
            sil.append({"i": i, "box": b, "pent": s.get("pentagrama"), "fig": fig, "dots": min(dots, 3), "est": bool(s.get("est"))})
        grupos = []
        for g in self.scene.get("grupos") or []:
            gb = _box(g)
            ps = {self.heads[str(h)].pent for m in g.get("members") or [] for h in m.get("heads") or [] if str(h) in self.heads}
            if gb is not None:
                grupos.append((gb, ps))
        head_boxes = [h.box for h in self.heads.values()]
        sil.sort(key=lambda s: (s["box"][0] + s["box"][2]) / 2)
        lines: list[list[dict]] = []
        for s in sil:
            for ln in lines:
                if any(self._overlap(s["box"], o["box"]) > REST_SAME_LINE for o in ln):
                    ln.append(s)
                    break
            else:
                lines.append([s])
        out = []
        for ln in lines:
            if any(self._overlap(s["box"], hb) > REST_HEAD_OVERLAP for s in ln for hb in head_boxes):
                continue
            free = [s for s in ln if not any(gb[0] < (s["box"][0] + s["box"][2]) / 2 < gb[2] and s["pent"] in ps for gb, ps in grupos)]
            if not free:
                continue
            best = max(free, key=lambda s: (s["fig"], s["dots"]))
            x = sum((s["box"][0] + s["box"][2]) / 2 for s in ln) / len(ln)
            value = f"{best['fig']}{'.' * best['dots']}"
            out.append((x, RANK["rest"], Mark("rest", None, value), {"kind": "rest", "id": best["i"], "box": _union([s["box"] for s in ln]),
                                                                    "est": any(s["est"] for s in ln)}))
        return out

    @staticmethod
    def _overlap(a, b) -> float:
        narrow = max(min(a[2] - a[0], b[2] - b[0]), 1.0)
        return (min(a[2], b[2]) - max(a[0], b[0])) / narrow

    # -------------------------------------------------------------------------- 8. assemble

    def assemble(self) -> tuple[Annotation, dict]:
        cols = self.columns()
        col_x = [_col_x(c) for c in cols]
        for k in range(1, len(col_x)):  # the order of `_grace_order` stands: x never goes back
            col_x[k] = max(col_x[k], col_x[k - 1] + EPS_X)
        items: list[tuple] = []  # (x, rank, payload kind, payload, extra)
        marks = self.bar_marks() + self.clef_key_marks() + self.rest_marks()
        # courtesy armadura: a key after the last column and the last bar is never written
        last_col = max(col_x, default=-math.inf)
        last_bar = max((m[0] for m in marks if m[2].kind == "bar"), default=-math.inf)
        marks = [m for m in marks if not (m[2].kind == "key" and m[0] > last_col and m[0] > last_bar)]

        # columns -> lines
        staff_idx = {name: k for k, name in enumerate(self.order)}
        grupo_id: dict[tuple, int] = {}
        built: list[tuple[Column, list]] = []
        unit_pos: dict[int, tuple[int, str, int]] = {}  # uid -> (column index, staff, unit index)
        for ci, c in enumerate(cols):
            parts: dict[str, list[_U]] = defaultdict(list)
            for u in c:
                parts[u.staff].append(u)
            col = Column(parts={})
            info = []
            for staff in sorted(parts, key=lambda s: staff_idx.get(s, 99)):
                units = sorted(parts[staff], key=lambda u: (min(h.place for h in u.heads), 0 if u.up else 1, u.cx))
                seen: set[str] = set()
                out_units = []
                for ui, u in enumerate(units):
                    heads = []
                    hinfo = []
                    for h in sorted(u.heads, key=lambda h: (h.step, h.cx)):
                        again = h.id in seen
                        seen.add(h.id)
                        heads.append(Head(h.letter, h.octave, None if again else h.sign, again=again))
                        hinfo.append((h, again))
                    # a head twice at one height in a unit is written once
                    uniq, uniq_info, seen_step = [], [], set()
                    for hd, hi in zip(heads, hinfo):
                        k = (hd.step, hd.again)
                        if k in seen_step:
                            continue
                        seen_step.add(k)
                        uniq.append(hd)
                        uniq_info.append(hi)
                    unit = Unit(heads=uniq, figure=u.figure, dots=u.dots, stem=("up" if u.up else "dn") if (u.up is not None and u.figure > 1) else None,
                                size=u.size)
                    if u.gkey:
                        unit.grupo = grupo_id.setdefault(u.gkey, len(grupo_id) + 1)
                        unit.counts = u.counts
                    if u.number:
                        unit.number = u.number
                    if u.trill:
                        unit.trill = u.trill
                    out_units.append(unit)
                    info.append((staff, ui, uniq_info))
                    unit_pos[u.uid] = (ci, staff, ui)
                col.parts[staff] = out_units
            built.append((col, info))
            items.append((col_x[ci], RANK["column"], "column", ci, None))
        for x, rank, mark, meta in marks:
            items.append((x, rank, "mark", mark, meta))

        # octavas and zzend need the columns
        staff_cols: dict[str, list[tuple[int, float, float]]] = defaultdict(list)
        for ci, c in enumerate(cols):
            for staff in {u.staff for u in c}:
                hs = [h for u in c if u.staff == staff for h in u.heads]
                staff_cols[staff].append((ci, sum(h.cx for h in hs) / len(hs), max(h.box[2] for h in hs)))
        slack = OCT_SLACK_SS * self.sp
        for i, o in enumerate(self.scene.get("octavas") or []):
            st = self.staff_by_pent.get(o.get("pentagrama"))
            kind = o.get("kind")
            if st is None or kind not in OCTAVA_KINDS:
                continue
            x0, x1 = _f(o.get("x0"), math.nan), _f(o.get("x1"), math.nan)
            if not (math.isfinite(x0) and math.isfinite(x1)) or x1 < self.lo or x0 > self.hi:
                continue
            box = _union([_box(o, "numero"), _box(o, "linea")]) or [x0, 0.0, x1, 0.0]
            cs = staff_cols.get(st.name, [])
            first = next((c for c in cs if c[1] >= x0 - slack), None)
            if first is not None:  # an octava never starts inside a grupo of notas de adorno: it starts before the first of them
                for u in cols[first[0]]:
                    if u.staff == st.name and u.kind == "adorno" and u.gkey:
                        early = [c for c in cs if c[0] < first[0] and any(v.gkey == u.gkey and v.staff == st.name for v in cols[c[0]])]
                        if early:
                            first = early[0]
            last = [c for c in cs if c[2] <= x1 + slack]
            last = last[-1] if last else None
            if o.get("has_start") and x0 > self.lo - OCT_LO_SLACK_SS * self.sp:
                if first is None or (last is not None and first[0] > last[0]):
                    self.skip("octava", i, "no column of its pentagrama under it", box)
                else:
                    items.append((col_x[first[0]] - EPS_X, RANK["octava"], "mark", Mark(kind, st.name, "start"),
                                  {"kind": kind, "id": i, "box": box, "est": bool(o.get("est"))}))
            if o.get("has_end") and x1 <= self.hi + slack:
                if last is None or (first is not None and o.get("has_start") and last[0] < first[0]):
                    self.skip("octava", i, "no column of its pentagrama under it", box)
                else:
                    items.append((col_x[last[0]] + EPS_X, RANK["octava"], "mark", Mark(kind, st.name, "end"),
                                  {"kind": kind, "id": i, "box": box, "est": bool(o.get("est"))}))
        for ti, u in self.trino_unit.items():
            t = self.scene["trinos"][ti]
            if u.trill is None or u.trill[0] == "tr":
                continue
            wave = _box(t, "wave")
            if wave is None or wave[2] > self.hi + 1e-6:
                continue
            ci = unit_pos[u.uid][0]
            last = None
            for cj in range(ci + 1, len(cols)):
                if wave[2] > max(h.box[2] for v in cols[cj] for h in v.heads):
                    last = cj
                else:
                    break
            if last is not None:
                items.append((col_x[last] + EPS_X, RANK["octava"], "mark", Mark("zzend", u.staff),
                              {"kind": "zzend", "id": ti, "box": wave, "est": bool(t.get("est"))}))

        items.sort(key=lambda t: (t[0], t[1]))
        ann = Annotation(staves=self.given.staves, key=self.given.key, lines=[])
        boxes = {"crop": self.crop, "heads": [], "marks": [], "skipped": self.skipped, "notes": self.notes}
        for x, rank, what, payload, meta in items:
            line_no = len(ann.lines)
            if what == "column":
                col, info = built[payload]
                col.line = line_no + 3
                ann.lines.append(col)
                for staff, ui, uniq_info in info:
                    for hi, (h, again) in enumerate(uniq_info):
                        boxes["heads"].append({"line": line_no + 2, "part": staff, "unit": ui, "head": hi, "name": h.letter + str(h.octave),
                                               "id": h.id, "box": h.box, "est": h.est, "again": again})
            else:
                payload.line = line_no + 3
                ann.lines.append(payload)
                boxes["marks"].append({"line": line_no + 2, "kind": meta["kind"], "id": meta["id"], "box": meta["box"], "est": meta["est"]})
        return ann, boxes


# ------------------------------------------------------------------------------------------------ repair and the entry point


def _repair(ann: Annotation, boxes: dict) -> None:
    """Fix what a strange scene could break (an error of the validator), by dropping the least: never raises."""
    for _ in range(4):
        errs = [p for p in validate(ann) if p.level == "error"]
        if not errs:
            return
        for p in errs:
            idx = (p.line - 3) if p.line is not None else None
            line = ann.lines[idx] if idx is not None and 0 <= idx < len(ann.lines) else None
            if line is None:
                continue
            if isinstance(line, Mark):
                if p.code in ("bad-value", "unknown-staff", "octava-twice", "octava-kind", "octava-end-twice"):
                    line.kind = "__drop__"
                continue
            for staff in list(line.parts):
                for u in line.parts[staff]:
                    if p.code == "grupo-stem" and u.stem is None:
                        u.stem = "up"
                    elif p.code in ("grupo-single", "grupo-counts", "grupo-figure", "grupo-column", "grupo-short-middle") and u.grupo is not None:
                        u.grupo, u.counts = None, None
                        if u.figure not in FIGURES:
                            u.figure = 4
                    elif p.code in ("again-no-grupo", "again-no-head"):
                        u.heads = [h for h in u.heads if not h.again]
                    elif p.code == "bad-value":
                        if u.figure not in FIGURES:
                            u.figure = 4
                        if u.stem not in (None, "up", "dn"):
                            u.stem = None
                        if u.size not in (None, "gr", "gr/", "sm"):
                            u.size = None
                        u.heads = [h for h in u.heads if h.letter in LETTERS and isinstance(h.octave, int) and 0 <= h.octave <= 9]
                    elif p.code == "unknown-staff":
                        line.parts.pop(staff, None)
                line.parts[staff] = [u for u in line.parts.get(staff, []) if u.heads] if staff in line.parts else []
                if staff in line.parts and not line.parts[staff]:
                    del line.parts[staff]
        ann.lines = [x for x in ann.lines if not (isinstance(x, Mark) and x.kind == "__drop__") and not (isinstance(x, Column) and not x.parts)]
        for i, x in enumerate(ann.lines):
            x.line = i + 3
    left = [p for p in validate(ann) if p.level == "error"]
    if left:
        boxes["notes"].append({"what": "validator", "why": "; ".join(str(p) for p in left[:5])})


def _empty(ctx: str, scene: dict, why: str) -> tuple[Annotation, dict]:
    try:
        given = _given(ctx)
    except Exception:
        given = parse("ann 1\nctx U=treble L=bass key=0\n")
    img = (scene or {}).get("image") or {} if isinstance(scene, dict) else {}
    return Annotation(staves=given.staves, key=given.key, lines=[]), {
        "crop": img.get("crop") or img.get("id") or "", "heads": [], "marks": [], "skipped": [], "notes": [], "error": why}


def read(scene: dict, ctx: str, lo: float, hi: float) -> tuple[Annotation, dict]:
    """The annotation of the music between x `lo` and `hi` of the scene's image, and its `boxes` dict (README section 5).

    `ctx`: the context line (`ctx U=treble L=bass key=3b`), given. Never raises: a scene that breaks a rule gives what could be read and the
    reason in `boxes["skipped"]` (or `boxes["error"]` when nothing could)."""
    try:
        r = _Reader(scene, ctx, lo, hi)
    except Exception as exc:  # the ctx line itself is wrong
        return _empty(ctx, scene, f"ctx: {exc!r}")
    try:
        r.staffs()
        r.read_heads()
        r.build_units()
        r.same_notes()
        r.shared_heads()
        r.signs()
        r.dots()
        r.trinos()
        r.numbers()
        r.finish_units()
        ann, boxes = r.assemble()
    except Exception as exc:  # a strange scene: never raise
        import traceback

        return _empty(ctx, scene, f"{exc!r}: {traceback.format_exc(limit=3)}")
    old = list(ann.lines)
    try:
        _repair(ann, boxes)
    except Exception as exc:
        boxes["notes"].append({"what": "repair", "why": repr(exc)})
    if len(old) != len(ann.lines):  # the repair dropped lines: the line indices follow the new text
        new_at = {id(x): i for i, x in enumerate(ann.lines)}
        for key in ("heads", "marks"):
            kept = []
            for e in boxes[key]:
                i = new_at.get(id(old[e["line"] - 2]))
                if i is not None:
                    e["line"] = i + 2
                    kept.append(e)
            boxes[key] = kept
    # the line indices must follow the text as written
    text = write(ann, counts="short")
    boxes["text"] = text
    return ann, boxes

