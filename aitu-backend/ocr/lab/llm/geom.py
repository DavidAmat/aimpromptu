"""The geometry text of a crop: what the programmatic OCR found, as coordinates a text model can reason over.

``geometry_text(row) -> str`` for a crop row of `dataset/samples/crops.jsonl`. Coordinates are PIXELS OF THE CLEAN CROP AT 1x (origin top-left, x right,
y down); the staff space is `row["px_per_space"]` (24 px). Sources:

* the segmenter's línea JSON (`dataset/segments/<pdf>/pNNNN.json`): the five lines of every pentagrama at the left and right edge of the crop
  (the scan is a little slanted: a line is a slanted segment), the bar line glyphs and their kinds;
* the 07 page record through `lab.mixed.hints.findings` (e00c): heads (x, y, place), units (stem side, figure, dots, beam id, beam counts,
  tuplet number, grace / small), the sign of a head. Ids are those of the hint image: `h<k>` heads, `b<k>` beam groups, `s<k>` signs, `B<k>` bar lines;
* the pitch of each head: the e00c annotation (`.ann`, with accidentals) paired to the record's units as `lab.mixed.hints2.pair_units` does;
* the dense network D2 (`/mnt/ssd2/aimpromptu/ocr/models/e05b/D2/last.pt`, run by `lab.llm.geom_dets`): stems (tip, base, beams left|right, flags),
  beam shapes, signs (box), puntillos, digits. Only detections above a precision threshold are listed; no confidence number is written. Where
  the two sources disagree the object is marked `unsure`. D2 only: the heads it finds that the record lacks (`e<k>`).

Derived (not measured): the ledger lines (from the head's staff step, x +- 1 staff space around the head), the head boxes (a fixed size per kind).
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw

from lab.llm import trials as T

DETS_DIR = Path("/mnt/ssd2/aimpromptu/ocr/runs/phase31/trials/dets-d2")
E00C_ANN = T.E00C_DEV
THR_HEAD, THR_HEAD_EXTRA = 0.5, 0.6  # D2 heads that confirm a record head / D2-only heads that are listed
THR_STEM, THR_SIGN, THR_DOT, THR_DIGIT, THR_BEAM = 0.6, 0.5, 0.5, 0.6, 0.6
HEAD_W, HEAD_H = 1.3, 1.0  # a normal head box in staff spaces (as the hint image); small heads 0.75 of it
SMALL = 0.75
LETTERS = "CDEFGAB"


# ------------------------------------------------------------------------------------------------ data classes


@dataclass
class Staff:
    name: str
    yl: list[float]  # the five lines at x = 0 (top first)
    yr: list[float]  # at x = W
    W: int

    @property
    def space(self) -> float:
        return (self.yl[4] - self.yl[0] + self.yr[4] - self.yr[0]) / 8

    def line_y(self, i: int, x: float) -> float:
        return self.yl[i] + (self.yr[i] - self.yl[i]) * x / self.W

    def step_y(self, step: float, x: float) -> float:
        """y of the staff position `step` (0 = top line, 8 = bottom line, one per line or space) at x."""
        return self.line_y(0, x) + step * (self.line_y(4, x) - self.line_y(0, x)) / 8


@dataclass
class Head:
    k: int
    staff: str
    x: float
    y: float
    place: int
    step: int
    hollow: bool
    size: str  # "normal" | "small" | "grace"
    dots: int
    pitch: str
    unit: dict | None = None
    d2: dict | None = None
    unsure: list[str] = field(default_factory=list)
    sign: int | None = None  # the record's sign
    stem_up: bool | None = None
    extra: bool = False  # a D2-only head

    @property
    def small(self) -> bool:
        return self.size != "normal"


@dataclass
class Geo:
    cid: str
    W: int
    H: int
    sp: float
    staves: list[Staff]
    bars: list[dict]
    heads: list[Head]
    ledgers: list[dict]
    stems: list[dict]
    beams: list[dict]
    signs: list[dict]
    dots: list[dict]
    digits: list[dict]
    clutter: list[dict]


# ------------------------------------------------------------------------------------------------ inputs


def load_dets(cid: str, dets_dir: Path = DETS_DIR) -> dict:
    p = dets_dir / f"{cid}.json"
    if not p.is_file():
        from lab.llm.geom_dets import run

        run([cid], dets_dir)
    return json.loads(p.read_text())


def staff_lines(row: dict, W: int, H: int, names: list[str]) -> list[Staff]:
    """The five lines of each pentagrama of the crop at its left and right edge, in crop px (as `trials.geometry`, per line)."""
    seg = json.loads((T.SEGMENTS / row["pdf_id"] / f"p{row['page']:04d}.json").read_text())
    linea = next(l for l in seg["lineas"] if l["index"] == row["linea"])
    bx0, by0, bx1, by1 = row["box_pt"]
    sy = H / (by1 - by0)
    pents = linea["pentagramas"]
    if len(pents) != len(names):
        names = [f"S{i + 1}" for i in range(len(pents))]
    out = []
    for p, name in zip(pents, names):
        xl, xr = p["x"]
        ys = {}
        for tag, xp in (("l", bx0), ("r", bx1)):
            t = min(max((xp - xl) / (xr - xl), 0.0), 1.0)
            ys[tag] = [(p["y_left"][i] + (p["y_right"][i] - p["y_left"][i]) * t - by0) * sy for i in range(5)]
        out.append(Staff(name, ys["l"], ys["r"], W))
    return out


def bar_lines(row: dict, W: int, H: int, staves: list[Staff]) -> list[dict]:
    """Bar line glyphs of the crop: the left edge of its first compás (B0, if inside the crop) and the right edge of every compás (B1, B2, ...)."""
    seg = json.loads((T.SEGMENTS / row["pdf_id"] / f"p{row['page']:04d}.json").read_text())
    linea = next(l for l in seg["lineas"] if l["index"] == row["linea"])
    comps = [c for c in linea["compases"] if c["index"] in row["compases"]]
    bx0, by0, bx1, by1 = row["box_pt"]
    sx = W / (bx1 - bx0)
    out = []
    for k, edge in enumerate([comps[0]["left"]] + [c["right"] for c in comps]):
        x = (edge["x"] - bx0) * sx
        if not 0 <= x <= W:
            continue
        x0, x1 = (edge.get("x0", edge["x"]) - bx0) * sx, (edge.get("x1", edge["x"]) - bx0) * sx
        top = min(s.step_y(0, x) for s in staves)
        bot = max(s.step_y(8, x) for s in staves)
        out.append(dict(id=f"B{k}", x=x, w=max(x1 - x0, 1.0), top=top, bot=bot, kind=edge.get("kind", "?")))
    return out


def pitch_names(units, staff_of, ann_text: str, clefs: dict[str, str]):
    """record unit id -> {id(head dict): pitch string}: the pitch of every head as the e00c annotation writes it (with its accidental), paired as hints2 does."""
    from aitu_ocr.annotation import parse
    from lab.mixed.hints2 import pair_units
    from lab.ocrs import baseline07_ann

    ann = parse(ann_text) if ann_text.strip().startswith("ann 1") else None
    paired = pair_units(units, staff_of, ann) if ann else {}
    out: dict[int, str] = {}
    for u in units:
        a = paired.get(id(u))
        hs = sorted(u["heads"], key=lambda h: h["place"])
        if a is not None and len(a.heads) == len(hs):
            ah = sorted(a.heads, key=lambda h: h.octave * 7 + LETTERS.index(h.letter))
            for h, q in zip(hs, ah):
                out[id(h)] = (q.sign or "") + q.letter + str(q.octave)
        else:
            clef = clefs.get(staff_of[u["pentagrama"]], "treble")
            for h in hs:
                l, o = baseline07_ann.head_name(h["place"], clef)
                out[id(h)] = f"{l}{o}?"  # "?" = from the place and the clef alone, no accidental known
    return out


# ------------------------------------------------------------------------------------------------ build


def _d(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def build(row: dict, ann_text: str | None = None, dets: dict | None = None) -> Geo:
    from aitu_ocr.annotation import parse
    from lab.mixed import hints as H

    cid = row["id"]
    ann_text = ann_text if ann_text is not None else T.ann_text_of(cid, E00C_ANN)
    dets = dets if dets is not None else load_dets(cid)
    with Image.open(T.IMAGES / row["image"]) as im:
        W, Ht = im.size
    sp = float(row["px_per_space"])
    record, region, units = H.findings(row)
    given = parse(f"ann 1\n{row['ctx'].strip()}\n")
    names = [s.name for s in given.staves]
    clefs = {s.name: s.clef for s in given.staves}
    staves = staff_lines(row, W, Ht, names)
    by_name = {s.name: s for s in staves}
    bars = bar_lines(row, W, Ht, staves)
    geo = Geo(cid, W, Ht, sp, staves, bars, [], [], [], [], [], [], [], [])
    if region is None:
        return geo
    f = region["f"]
    bx, by = row["box"][0], row["box"][1]
    X = lambda x: x / f - bx  # noqa: E731  record px -> crop px
    Y = lambda y: y / f - by  # noqa: E731
    staff_of = region["staff_of"]
    pitches = pitch_names(units, staff_of, ann_text, clefs)

    # ---- heads (numbered as the hint image: units left to right, a chord bottom to top)
    d2h = [d for d in dets["heads"] if d["score"] >= THR_HEAD]
    used = set()
    k = 0
    for u in units:
        name = staff_of[u["pentagrama"]]
        st = by_name.get(name)
        for h in u["heads"]:
            k += 1
            x, y = X(h["x"]), Y(h["y"])
            size = "grace" if u["grace"] else "small" if u["small"] else "normal"
            hollow = (u["figure"] or 4) <= 2
            step = 8 - h["place"]
            pitch = pitches.get(id(h), "?")
            hd = Head(k, name, x, y, h["place"], step, hollow, size, int(u["dots"] or 0), pitch, u, None, [], h.get("sign"), u["up"] if u["stem"] is not None else None)
            near = [(i, d) for i, d in enumerate(d2h) if _d(d["c"], (x, y)) < 0.8 * sp and i not in used]
            if near:
                i, d = min(near, key=lambda t: _d(t[1]["c"], (x, y)))
                used.add(i)
                hd.d2 = d
                if d["small"] != hd.small:
                    hd.unsure.append("size: D2 says " + ("small" if d["small"] else "normal"))
            else:
                hd.unsure.append("D2 sees no head here")
            if st is not None:
                gy = st.step_y(step, x)
                if abs(gy - y) > 0.45 * sp:
                    hd.unsure.append(f"y {y:.0f} is not on step {step} (y {gy:.0f})")
            geo.heads.append(hd)
    # D2-only heads
    for i, d in enumerate(dets["heads"]):
        if d["score"] < THR_HEAD_EXTRA or i in used or d not in d2h:
            continue
        x, y = d["c"]
        st = min(staves, key=lambda s: abs(s.step_y(4, x) - y)) if staves else None
        if st is None:
            continue
        step = round((y - st.step_y(0, x)) / (st.step_y(8, x) - st.step_y(0, x)) * 8)
        k += 1
        hd = Head(k, st.name, x, y, 8 - step, step, d["cls"] == "head_hollow" or d["cls"] == "head_whole", "small" if d["small"] else "normal", 0, "?", None, d,
                  ["D2 only: e00c has no head here"], None, None, True)
        geo.heads.append(hd)
    # ---- ledger lines
    ledg: dict[tuple[str, int], list[list[float]]] = {}
    for hd in geo.heads:
        st = by_name.get(hd.staff)
        if st is None:
            continue
        if hd.step < -1:
            ys = range(-2, hd.step - 1, -2)
        elif hd.step > 9:
            ys = range(10, hd.step + 1, 2)
        else:
            continue
        half = (0.95 if not hd.small else 0.7) * sp
        for s in ys:
            ledg.setdefault((hd.staff, s), []).append([hd.x - half, hd.x + half])
    for (name, s), segs in sorted(ledg.items(), key=lambda t: (t[0][0], t[0][1])):
        st = by_name[name]
        segs.sort()
        merged = [segs[0]]
        for a, b in segs[1:]:
            if a <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], b)
            else:
                merged.append([a, b])
        for a, b in merged:
            geo.ledgers.append(dict(staff=name, step=s, x0=a, x1=b, y0=st.step_y(s, a), y1=st.step_y(s, b)))

    # ---- stems (D2) and beams
    _stems_beams(geo, dets, units, sp)
    _signs_dots_digits(geo, dets, units, sp)
    _clutter(geo, dets, sp)
    return geo


def _head_of_stem(geo: Geo, xc: float, base: float, tip: float, sp: float):
    """The record head(s) a D2 stem belongs to: heads of one unit whose x is within 1 staff space of the stem on the right side and whose y is inside the stem's extent."""
    lo, hi = min(base, tip) - 0.6 * sp, max(base, tip) + 0.6 * sp
    best = None
    for hd in geo.heads:
        if hd.extra or not (lo <= hd.y <= hi):
            continue
        dx = xc - hd.x
        if not (0.15 * sp <= abs(dx) <= 1.0 * sp):
            continue
        up_stem = tip < base
        if (dx > 0) != up_stem and abs(dx) > 0.35 * sp:  # an up stem is at the right of its head, a down stem at the left
            continue
        # the head at the base end of the stem
        score = abs(hd.y - base) + 3 * abs(abs(dx) - 0.6 * sp)
        if best is None or score < best[0]:
            best = (score, hd)
    return best[1] if best else None


def _stems_beams(geo: Geo, dets: dict, units, sp: float) -> None:
    stems = []
    for t in dets["stems"]:
        if t["score"] < THR_STEM or "stem" not in t:
            continue
        base = t["stem"][1]
        tx, ty = t["tip"]
        xc = tx  # a stem is vertical: the tip x is finer than the x of the mask component (8 px cells)
        if abs(ty - base) < 1.5 * sp:  # shorter than a stem: a bar line piece or a stray mark
            continue
        hd = _head_of_stem(geo, xc, base, ty, sp)
        if hd is None:
            continue  # no head at its foot: a bar line, a tie, a clef line
        up = ty < base
        st = dict(x=xc, tx=tx, ty=ty, base=base, up=up, left=t["left"], right=t["right"], flag=t["flag"], unit=hd.unit, head=hd)
        stems.append(st)
    # one stem per unit: keep the longest
    best: dict[int, dict] = {}
    for st in stems:
        key = id(st["unit"])
        if key not in best or abs(st["ty"] - st["base"]) > abs(best[key]["ty"] - best[key]["base"]):
            best[key] = st
    stems = sorted(best.values(), key=lambda s: s["x"])
    for i, st in enumerate(stems, 1):
        st["id"] = f"t{i}"
        u = st["unit"]
        heads = [h for h in geo.heads if h.unit is u]
        st["heads"] = [h.k for h in heads]
        st["unsure"] = []
        if u["up"] is not None and u["up"] != st["up"]:
            st["unsure"].append(f"e00c says stem {'up' if u['up'] else 'down'}")
        for h in heads:
            if h.stem_up is None:
                continue
    geo.stems = stems
    # units with a stem in e00c and no D2 stem: say it on their heads
    have = {id(s["unit"]) for s in stems}
    for h in geo.heads:
        if h.unit is not None and h.unit["stem"] is not None and id(h.unit) not in have and h.d2 is not None:
            h.unsure.append("e00c has a stem, D2 sees none")

    # beams: D2 shapes, each with the stems whose tip touches it
    polys = []
    for b in dets["beams"]:
        if b["score"] < THR_BEAM or len(b["poly"]) < 3:
            continue
        polys.append(np.array(b["poly"], np.float32))
    beam_name: dict[int, str] = {}
    for u in units:
        if u.get("beam") is not None and u["beam"] not in beam_name:
            beam_name[u["beam"]] = f"b{len(beam_name) + 1}"
    used_stems = set()
    out = []
    for poly in polys:
        members = []
        for st in geo.stems:
            if st["left"] + st["right"] == 0:
                continue
            if cv2.pointPolygonTest(poly.reshape(-1, 1, 2), (float(st["tx"]), float(st["ty"])), True) > -0.8 * sp:
                members.append(st)
        if len(members) < 2:
            continue
        members.sort(key=lambda s: s["x"])
        # all members one side of the heads (a stem up and a stem down are never in one beam)
        ups = [s["up"] for s in members]
        if len(set(ups)) > 1:
            maj = max(set(ups), key=ups.count)
            members = [s for s in members if s["up"] == maj]
            if len(members) < 2:
                continue
        ids = sorted({u["beam"] for s in members for u in [s["unit"]] if u.get("beam") is not None})
        name = "+".join(beam_name[i] for i in ids) if ids else None
        first, last = members[0], members[-1]
        x1, y1, x2, y2 = first["tx"], first["ty"], last["tx"], last["ty"]
        slope = (y2 - y1) / (x2 - x1) if x2 > x1 else 0.0
        # the shape may run beyond the outer stems D2 found (a stem it missed): extend the line to the ends of the shape, not further than 3 staff spaces
        pxmin, pxmax = float(poly[:, 0].min()), float(poly[:, 0].max())
        if pxmin < x1 - 0.5 * sp:
            x1, y1 = max(pxmin + 0.15 * sp, x1 - 3 * sp), y1 + slope * (max(pxmin + 0.15 * sp, x1 - 3 * sp) - x1)
        if pxmax > x2 + 0.5 * sp:
            nx = min(pxmax - 0.15 * sp, x2 + 3 * sp)
            x2, y2 = nx, y2 + slope * (nx - x2)
        counts = [max(s["left"], s["right"]) for s in members]
        # the record's counts per stem: levels (left, right) of the unit
        rec = []
        for s in members:
            l = s["unit"].get("levels")
            rec.append(max(l) if l else None)
        unsure = []
        if name is None:
            unsure.append("D2 only: e00c has no beam group here")
        elif any(r is not None and r != c for r, c in zip(rec, counts)):
            unsure.append("e00c counts " + ",".join("?" if r is None else str(r) for r in rec))
        out.append(dict(name=name, x1=x1, y1=y1, x2=x2, y2=y2, slope=slope, stems=[s["id"] for s in members], counts=counts, unsure=unsure, poly=poly))
        used_stems |= {s["id"] for s in members}
    out.sort(key=lambda b: b["x1"])
    anon = 0
    for b in out:
        if b["name"] is None:
            anon += 1
            b["name"] = f"e{anon}b"
    geo.beams = out
    # e00c beam groups that no D2 shape confirms
    seen = {n for b in out for n in b["name"].split("+")}
    for bid, nm in beam_name.items():
        if nm not in seen:
            hs = [h.k for h in geo.heads if h.unit is not None and h.unit.get("beam") == bid]
            geo.beams.append(dict(name=nm, x1=None, y1=None, x2=None, y2=None, slope=None, stems=[], counts=[], heads=sorted(set(hs)), unsure=["e00c group, D2 sees no beam"], poly=None))


def _signs_dots_digits(geo: Geo, dets: dict, units, sp: float) -> None:
    from lab.mixed.hints import SIGN_NAME

    kind_of = {"sharp": 1, "flat": -1, "natural": 0, "dsharp": 2, "dflat": -2, "doublesharp": 2, "doubleflat": -2}
    # signs: D2 boxes, each owned by the nearest head to its right
    signs = [s for s in dets["signs"] if s["score"] >= THR_SIGN]
    signs.sort(key=lambda s: s["c"][0])
    claimed: dict[int, dict] = {}
    items = []
    for s in signs:
        cx, cy = s["c"]
        cand = [((h.x - cx) + 2 * abs(h.y - cy), h) for h in geo.heads
                if not h.extra and -0.1 * sp < h.x - cx < 3.2 * sp and abs(h.y - cy) < 1.6 * sp]
        owner = min(cand, key=lambda t: t[0])[1] if cand else None
        kind = s["cls"][6:]
        x0, y0, x1, y1 = s["box"]
        it = dict(kind=kind, c=(cx, cy), box=(x0, y0, x1, y1), head=owner.k if owner else None, small=s["small"], unsure=[])
        if owner is not None:
            rs = owner.sign
            k = kind_of.get(kind)
            if rs is None:
                it["unsure"].append("e00c has no sign on this head")
            elif k != rs:
                it["unsure"].append(f"e00c says {SIGN_NAME.get(rs, rs)}")
            claimed[owner.k] = it
        else:
            continue  # a key signature or a stray mark: no head to its right
        items.append(it)
    # record signs D2 does not see: said on the head
    for h in geo.heads:
        if h.sign is not None and h.k not in claimed and not h.extra:
            h.unsure.append(f"e00c sign {SIGN_NAME.get(h.sign, h.sign)} before it, D2 sees none")
    sid = 0
    for it in items:
        sid += 1
        it["id"] = f"s{sid}"
    geo.signs = items
    # dots
    for d in dets["dots"]:
        if d["score"] < THR_DOT:
            continue
        x, y = d["c"]
        cand = [(abs(y - h.y) + (x - h.x), h) for h in geo.heads if not h.extra and 0.5 * sp < x - h.x < 2.2 * sp and abs(y - h.y) < 0.9 * sp]
        owner = min(cand, key=lambda t: t[0])[1] if cand else None
        geo.dots.append(dict(c=(x, y), head=owner.k if owner else None))
    by_head: dict[int, int] = {}
    for d in geo.dots:
        if d["head"] is not None:
            by_head[d["head"]] = by_head.get(d["head"], 0) + 1
    for h in geo.heads:
        if h.extra or h.d2 is None:
            continue
        n = by_head.get(h.k, 0)
        if n != h.dots and not (h.dots == 2 and n >= 1) :
            h.unsure.append(f"dots: e00c {h.dots}, D2 sees {n}")
    # digits: tuplet candidates only above/below a beam group; other digits (fingering) listed when sure
    for d in dets["digits"]:
        if d["score"] < THR_DIGIT:
            continue
        cx, cy = d["c"]
        x0, y0, x1, y1 = d["box"]
        near_beam = None
        for b in geo.beams:
            if b["x1"] is None:
                continue
            ys = b["y1"] + b["slope"] * (cx - b["x1"])
            if b["x1"] - 1.2 * sp <= cx <= b["x2"] + 1.2 * sp and abs(cy - ys) < 3.2 * sp:
                near_beam = b
                break
        value = None
        if d["cls"] == "tuplet_num" and near_beam is not None:
            for h in geo.heads:
                if h.unit is not None and h.unit.get("number") and h.unit.get("beam") is not None and near_beam["name"] and f"b" in near_beam["name"]:
                    pass
        if d["cls"] != "tuplet_num" or near_beam is None:
            continue  # the fingering class of D2 is not reliable (it fires on heads and clefs): not listed
        geo.digits.append(dict(c=(cx, cy), box=(x0, y0, x1, y1), cls=d["cls"], beam=near_beam["name"], value=value))
    # the record's tuplet numbers: the value of the digit above the group
    for b in geo.beams:
        if b["x1"] is None or not b["name"]:
            continue
        ids = b["name"].split("+")
        nums = {h.unit["number"] for h in geo.heads if h.unit is not None and h.unit.get("number") and h.unit.get("beam") is not None}
        for dg in geo.digits:
            if dg["beam"] == b["name"] and dg["cls"] == "tuplet_num" and len(nums) == 1:
                dg["value"] = next(iter(nums))


def _clutter(geo: Geo, dets: dict, sp: float) -> None:
    for c in dets["clutter"]:
        if c["score"] < 0.8 or len(c["poly"]) < 3:
            continue
        pts = np.array(c["poly"])
        x0, y0 = pts.min(0)
        x1, y1 = pts.max(0)
        if (x1 - x0) * (y1 - y0) < 1.5 * sp * sp:
            continue
        first = min((h.x for h in geo.heads), default=0)
        if x1 < first - 1.5 * sp:
            continue  # the clef / brace / key signature at the left end: the hint text has them
        geo.clutter.append(dict(box=(float(x0), float(y0), float(x1), float(y1))))


# ------------------------------------------------------------------------------------------------ text


def _i(v) -> int:
    return int(round(v))


def geometry_text(row: dict, ann_text: str | None = None, dets: dict | None = None) -> str:
    return render(build(row, ann_text, dets))


def render(g: Geo) -> str:
    sp = g.sp
    L = [f"GEOMETRY of the crop, in pixels of the CLEAN CROP at 1x ({g.W} wide, {g.H} high; origin top-left, x to the right, y downward). "
         f"Staff space {_i(sp)} px. step: 0 top line, 1 space below, 2 second line ... 8 bottom line; negative above, 9+ below."]
    L.append("STAVES (y of the 5 lines at x=0 | at x=%d):" % g.W)
    for s in g.staves:
        L.append(f"{s.name}: " + " ".join(str(_i(v)) for v in s.yl) + " | " + " ".join(str(_i(v)) for v in s.yr))
    if g.bars:
        L.append("BARS (id x top-bottom kind):")
        for b in g.bars:
            L.append(f"{b['id']} {_i(b['x'])} {_i(b['top'])}-{_i(b['bot'])} {b['kind']}")
    if g.heads:
        from collections import Counter

        cnt = Counter(r for h in g.heads for r in h.unsure if not h.extra)
        common = {r for r, n in cnt.items() if n >= 4}
        L.append(f"HEADS (id staff x,y step pitch; flags: hollow, small|grace, L<n> = ledger lines, dot<n>; none = filled, normal size; box {_i(HEAD_W * sp)}x{_i(HEAD_H * sp)} around x,y, small {_i(HEAD_W * SMALL * sp)}x{_i(HEAD_H * SMALL * sp)}):")
        for h in g.heads:
            led = 0 if -1 <= h.step <= 9 else (-h.step // 2 if h.step < 0 else (h.step - 8) // 2)
            bits = [f"h{h.k}" if not h.extra else f"e{h.k}", h.staff, f"{_i(h.x)},{_i(h.y)}", f"s{h.step}", h.pitch]
            if h.hollow:
                bits.append("hollow")
            if h.size != "normal":
                bits.append(h.size)
            if led:
                bits.append(f"L{led}")
            if h.dots:
                bits.append(f"dot{h.dots}")
            s = " ".join(bits)
            un = [r for r in h.unsure if r not in common]
            if un:
                s += " unsure(" + "; ".join(un) + ")"
            L.append(s)
        for r in sorted(common):
            L.append(f"NOTE: {cnt[r]} heads above have this, not repeated: unsure({r})")
    if g.ledgers:
        L.append("LEDGERS (staff step x0-x1 y0|y1):")
        for l in g.ledgers:
            L.append(f"{l['staff']} {l['step']} {_i(l['x0'])}-{_i(l['x1'])} {_i(l['y0'])}|{_i(l['y1'])}")
    if g.stems:
        L.append("STEMS (id x y-top..y-bottom side heads beams-left|right, flags):")
        for t in g.stems:
            top, bot = sorted([t["ty"], t["base"]])
            s = f"{t['id']} {_i(t['x'])} {_i(top)}..{_i(bot)} {'up' if t['up'] else 'down'} " + " ".join(f"h{k}" for k in t["heads"])
            if t["left"] or t["right"]:
                s += f" beams {t['left']}|{t['right']}"
            if t["flag"]:
                s += f" flags{t['flag']}"
            if t["unsure"]:
                s += " unsure(" + "; ".join(t["unsure"]) + ")"
            L.append(s)
    if g.beams:
        L.append("BEAMS (id: outer edge from x1,y1 to x2,y2, slope = dy/dx, stems, number of beams at each stem):")
        for b in g.beams:
            if b["x1"] is None:
                s = f"{b['name']}: heads " + " ".join(f"h{k}" for k in b["heads"])
            else:
                d = "falling" if b["slope"] > 0.02 else "rising" if b["slope"] < -0.02 else "level"
                s = (f"{b['name']}: {_i(b['x1'])},{_i(b['y1'])} to {_i(b['x2'])},{_i(b['y2'])} slope {b['slope']:+.2f} ({d} to the right) stems "
                     + " ".join(b["stems"]) + " beams " + ",".join(str(c) for c in b["counts"]))
            if b["unsure"]:
                s += " unsure(" + "; ".join(b["unsure"]) + ")"
            L.append(s)
    if g.signs:
        L.append("SIGNS (id kind center box-wxh head):")
        for s in g.signs:
            x0, y0, x1, y1 = s["box"]
            t = f"{s['id']} {s['kind']}{' small' if s['small'] else ''} {_i(s['c'][0])},{_i(s['c'][1])} {_i(x1 - x0)}x{_i(y1 - y0)} " + (f"before h{s['head']}" if s["head"] else "")
            if s["unsure"]:
                t += " unsure(" + "; ".join(s["unsure"]) + ")"
            L.append(t.rstrip())
    if g.dots:
        L.append("DOTS (center, head): " + "; ".join(f"{_i(d['c'][0])},{_i(d['c'][1])} h{d['head']}" if d["head"] else f"{_i(d['c'][0])},{_i(d['c'][1])} unsure(no head)" for d in g.dots))
    if g.digits:
        L.append("DIGITS (center box kind):")
        for d in g.digits:
            x0, y0, x1, y1 = d["box"]
            kind = (f"tuplet? over {d['beam']}" + (f" = {d['value']}" if d["value"] else "")) if d["cls"] == "tuplet_num" and d["beam"] else "fingering or other digit, not a note"
            L.append(f"{_i(d['c'][0])},{_i(d['c'][1])} {_i(x1 - x0)}x{_i(y1 - y0)} {kind}")
    if g.clutter:
        L.append("OTHER MARKS, not notes (rest, text, pedal, bar number; boxes x0,y0-x1,y1): " + "; ".join(f"{_i(c['box'][0])},{_i(c['box'][1])}-{_i(c['box'][2])},{_i(c['box'][3])}" for c in g.clutter))
    return "\n".join(L) + "\n"


# ------------------------------------------------------------------------------------------------ debug drawing


def draw_debug(row: dict, g: Geo, zoom: int = 3) -> Image.Image:
    """The geometry drawn back on the clean crop (zoomed): to check by eye that every line, head and beam sits on the print. Not given to a model."""
    from lab.mixed.hints import _font

    im = Image.open(T.IMAGES / row["image"]).convert("RGB")
    im = im.resize((im.width * zoom, im.height * zoom), Image.LANCZOS)
    dr = ImageDraw.Draw(im, "RGBA")
    z = zoom
    font = _font(9 + 2 * z)
    sp = g.sp
    for s in g.staves:
        for i in range(5):
            dr.line([(0, s.line_y(i, 0) * z), (g.W * z, s.line_y(i, g.W) * z)], fill=(0, 170, 200, 170), width=1)
    for b in g.bars:
        dr.line([(b["x"] * z, b["top"] * z), (b["x"] * z, b["bot"] * z)], fill=(130, 130, 130, 200), width=1)
        dr.text((b["x"] * z + 2, b["top"] * z - 14), b["id"], fill=(90, 90, 90, 255), font=font)
    for l in g.ledgers:
        dr.line([(l["x0"] * z, l["y0"] * z), (l["x1"] * z, l["y1"] * z)], fill=(0, 170, 200, 220), width=1)
    for h in g.heads:
        w, hh = HEAD_W * sp * (SMALL if h.small else 1), HEAD_H * sp * (SMALL if h.small else 1)
        col = (255, 120, 0, 255) if h.unsure else ((0, 150, 60, 255) if h.hollow else (0, 90, 255, 255))
        dr.rectangle([(h.x - w / 2) * z, (h.y - hh / 2) * z, (h.x + w / 2) * z, (h.y + hh / 2) * z], outline=col, width=1)
        dr.text(((h.x - w / 2) * z, (h.y - hh / 2) * z - 12 - 2 * z * (h.k % 2)), ("e" if h.extra else "h") + str(h.k), fill=col, font=font)
    for t in g.stems:
        dr.line([(t["x"] * z, t["base"] * z), (t["tx"] * z, t["ty"] * z)], fill=(220, 0, 0, 200), width=1)
        dr.text((t["x"] * z + 2, min(t["base"], t["ty"]) * z - 14), t["id"], fill=(220, 0, 0, 255), font=font)
    for b in g.beams:
        if b["x1"] is None:
            continue
        dr.line([(b["x1"] * z, b["y1"] * z), (b["x2"] * z, b["y2"] * z)], fill=(200, 0, 200, 220), width=2)
        dr.text((b["x1"] * z, b["y1"] * z - 16), b["name"], fill=(200, 0, 200, 255), font=font)
    for s in g.signs:
        x0, y0, x1, y1 = s["box"]
        dr.rectangle([x0 * z, y0 * z, x1 * z, y1 * z], outline=(240, 140, 0, 255), width=1)
        dr.text((x0 * z, y1 * z), s["id"], fill=(200, 100, 0, 255), font=font)
    for d in g.dots:
        dr.ellipse([d["c"][0] * z - 4, d["c"][1] * z - 4, d["c"][0] * z + 4, d["c"][1] * z + 4], outline=(0, 160, 170, 255), width=2)
    for d in g.digits:
        x0, y0, x1, y1 = d["box"]
        dr.rectangle([x0 * z, y0 * z, x1 * z, y1 * z], outline=(0, 160, 60, 255) if d["cls"] == "tuplet_num" else (120, 120, 120, 255), width=1)
    for c in g.clutter:
        x0, y0, x1, y1 = c["box"]
        dr.rectangle([x0 * z, y0 * z, x1 * z, y1 * z], outline=(150, 60, 200, 160), width=1)
    return im


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description="print the geometry text of crops; --draw DIR writes the debug drawings")
    ap.add_argument("crops", nargs="*")
    ap.add_argument("--draw", type=Path)
    ap.add_argument("--zoom", type=int, default=3)
    ap.add_argument("--all", action="store_true", help="the 20 crops of trials/crops20.txt")
    a = ap.parse_args()
    cids = T.read_crops() if a.all else a.crops
    for cid in cids:
        row = T.crop_row(cid)
        g = build(row)
        txt = render(g)
        print(f"=== {cid} ({len(txt)} chars)\n{txt}")
        if a.draw:
            a.draw.mkdir(parents=True, exist_ok=True)
            draw_debug(row, g, a.zoom).save(a.draw / f"{cid}.png")
