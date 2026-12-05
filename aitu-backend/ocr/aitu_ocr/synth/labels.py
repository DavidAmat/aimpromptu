"""Verovio's SVG -> the objects of a synthetic crop, each with its owner in the annotation (spec section 4).

Two steps:

* `Geometry(svg_text, font)`: every drawn primitive (glyph `<use>`, stroked line, filled path, polygon, ellipse, rect,
  text) with its box in page units (Verovio's units, 180 per staff space) and the chain of its enclosing groups (class and
  MEI id). Glyph boxes come from the font's bounding boxes in Verovio's data (`<font>.xml`, Leipzig for a glyph the font
  lacks). The tree can be edited (beam polygons) and written back (`Geometry.text()`).
* `build(doc, geo, crop)`: the label dict, in pixels of the crop: `staves` (the y of the five lines) and `objects`.

The beams: Verovio draws a continuous secondary línea gruesa as one polygon per gap between stems; touching pieces of one
level are merged into one object per línea gruesa piece. `set_beam_thickness` sets the thickness of every polygon (the
outer edge, away from the heads, stays). `fix_partials` mirrors a short línea gruesa about its stem when Verovio put it on
the other side than the annotation's counts (Verovio chooses the side of a partial beam by its own rule).
"""

from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

from . import classes as C
from .render import PX_PER_UNIT, UNITS_PER_SPACE, resource_path

SVG = "{http://www.w3.org/2000/svg}"
XLINK = "{http://www.w3.org/1999/xlink}href"
ET.register_namespace("", "http://www.w3.org/2000/svg")
ET.register_namespace("xlink", "http://www.w3.org/1999/xlink")


# ------------------------------------------------------------------ fonts


@cache
def font_boxes(font: str) -> dict[str, tuple[float, float, float, float]]:
    """code -> (x, y, w, h) in font units (250 per staff space, y up)."""
    path = Path(resource_path()) / f"{font}.xml"
    out = {}
    for m in re.finditer(r'<g c="([0-9A-F]+)" x="([-\d.]+)" y="([-\d.]+)" w="([-\d.]+)" h="([-\d.]+)"', path.read_text()):
        out[m.group(1)] = tuple(float(v) for v in m.groups()[1:])
    return out


def glyph_box(font: str, code: str):
    b = font_boxes(font).get(code)
    if b is None:
        b = font_boxes("Leipzig").get(code)
    return b


# ------------------------------------------------------------------ transforms and paths

Matrix = tuple[float, float, float, float, float, float]  # a b c d e f: x' = a x + c y + e, y' = b x + d y + f
IDENTITY: Matrix = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


def _mul(m: Matrix, n: Matrix) -> Matrix:
    a, b, c, d, e, f = m
    a2, b2, c2, d2, e2, f2 = n
    return (a * a2 + c * b2, b * a2 + d * b2, a * c2 + c * d2, b * c2 + d * d2, a * e2 + c * f2 + e, b * e2 + d * f2 + f)


def _apply(m: Matrix, x: float, y: float) -> tuple[float, float]:
    a, b, c, d, e, f = m
    return a * x + c * y + e, b * x + d * y + f


_TF = re.compile(r"(translate|scale|matrix|rotate)\s*\(([^)]*)\)")


def _transform(text: str | None) -> Matrix:
    m = IDENTITY
    if not text:
        return m
    for name, args in _TF.findall(text):
        v = [float(x) for x in re.split(r"[\s,]+", args.strip()) if x]
        if name == "translate":
            n = (1, 0, 0, 1, v[0], v[1] if len(v) > 1 else 0.0)
        elif name == "scale":
            n = (v[0], 0, 0, v[1] if len(v) > 1 else v[0], 0, 0)
        elif name == "matrix":
            n = tuple(v)
        else:
            r = math.radians(v[0])
            n = (math.cos(r), math.sin(r), -math.sin(r), math.cos(r), 0, 0)
            if len(v) == 3:
                n = _mul(_mul((1, 0, 0, 1, v[1], v[2]), n), (1, 0, 0, 1, -v[1], -v[2]))
        m = _mul(m, n)
    return m


_PATH_TOKEN = re.compile(r"[MmLlHhVvCcSsQqTtAaZz]|-?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")


def path_points(d: str) -> list[tuple[float, float]]:
    """The points of a path (end points and control points), absolute."""
    toks = _PATH_TOKEN.findall(d)
    pts: list[tuple[float, float]] = []
    x = y = 0.0
    sx = sy = 0.0
    cmd = None
    i = 0
    nargs = {"M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "S": 4, "Q": 4, "T": 2, "A": 7, "Z": 0}
    while i < len(toks):
        t = toks[i]
        if t.isalpha():
            cmd = t
            i += 1
            if cmd in "Zz":
                x, y = sx, sy
                continue
        if cmd is None:
            break
        n = nargs[cmd.upper()]
        v = [float(z) for z in toks[i:i + n]]
        i += n
        if len(v) < n:
            break
        rel = cmd.islower()
        U = cmd.upper()
        if U == "H":
            x = v[0] + (x if rel else 0)
            pts.append((x, y))
        elif U == "V":
            y = v[0] + (y if rel else 0)
            pts.append((x, y))
        elif U == "A":
            x, y = v[5] + (x if rel else 0), v[6] + (y if rel else 0)
            pts.append((x, y))
        else:
            for k in range(0, n, 2):
                px, py = v[k] + (x if rel else 0), v[k + 1] + (y if rel else 0)
                pts.append((px, py))
            x, y = pts[-1]
        if U == "M":
            sx, sy = x, y
            cmd = "l" if rel else "L"
    return pts


# ------------------------------------------------------------------ primitives


@dataclass
class Prim:
    kind: str  # "use", "line", "path", "poly", "ellipse", "rect", "text"
    box: tuple[float, float, float, float]  # page units
    chain: tuple[tuple[tuple[str, ...], str | None], ...]  # (classes, id) of the enclosing groups, nearest first
    code: str | None = None  # glyph code of a use
    pts: list[tuple[float, float]] | None = None  # polygon points, line end points
    width: float = 0.0  # stroke width of a line
    el: ET.Element | None = None
    m: Matrix = IDENTITY
    text: str = ""

    def find(self, cls: str) -> tuple[tuple[str, ...], str | None] | None:
        for c, i in self.chain:
            if cls in c:
                return c, i
        return None

    def owner_id(self, cls: str) -> str | None:
        f = self.find(cls)
        return f[1] if f else None

    @property
    def nearest(self) -> tuple[str, ...]:
        return self.chain[0][0] if self.chain else ()

    @property
    def cx(self) -> float:
        return (self.box[0] + self.box[2]) / 2

    @property
    def cy(self) -> float:
        return (self.box[1] + self.box[3]) / 2


def _box(points) -> tuple[float, float, float, float]:
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return min(xs), min(ys), max(xs), max(ys)


class Geometry:
    """Every primitive of Verovio's SVG with its box (page units) and its groups."""

    def __init__(self, text: str, font: str):
        self.font = font
        self.root = ET.fromstring(text)
        self.prims: list[Prim] = []
        self.measure_staves: dict[str, list[str]] = {}  # measure id -> staff group ids in order (n = index + 1)
        self.groups: dict[str, ET.Element] = {}
        self._walk(self.root, IDENTITY, ())
        self.space = UNITS_PER_SPACE
        lines = self.staff_lines()
        if lines:
            ys = next(iter(lines.values()))
            self.space = (ys[4] - ys[0]) / 4

    def text(self) -> str:
        return ET.tostring(self.root, encoding="unicode")

    def _walk(self, el: ET.Element, m: Matrix, chain) -> None:
        tag = el.tag.replace(SVG, "")
        if tag in ("defs", "style", "desc", "title"):
            return
        m = _mul(m, _transform(el.get("transform")))
        if tag == "g":
            cls = tuple((el.get("class") or "").split())
            gid = el.get("id")
            if gid:
                self.groups[gid] = el
            if "staff" in cls and chain:
                mid = next((i for c, i in chain if "measure" in c), None)
                if mid is not None:
                    self.measure_staves.setdefault(mid, []).append(gid)
            if cls or gid:
                chain = ((cls, gid),) + chain
            for ch in el:
                self._walk(ch, m, chain)
            return
        if tag == "svg":
            for ch in el:
                self._walk(ch, m, chain)
            return
        if tag == "use":
            href = el.get(XLINK) or el.get("href") or ""
            code = href[1:].split("-")[0]
            b = glyph_box(self.font, code)
            if b is None:
                return
            gx, gy, gw, gh = b
            corners = [_apply(m, x, -y) for x in (gx, gx + gw) for y in (gy, gy + gh)]
            self.prims.append(Prim("use", _box(corners), chain, code=code, el=el, m=m))
        elif tag == "path":
            pts = [_apply(m, x, y) for x, y in path_points(el.get("d") or "")]
            if not pts:
                return
            w = float(el.get("stroke-width") or 0) * abs(m[0])
            if len(pts) == 2 and w > 0:
                (x1, y1), (x2, y2) = pts
                if abs(x1 - x2) < 1e-6:
                    box = (x1 - w / 2, min(y1, y2), x1 + w / 2, max(y1, y2))
                elif abs(y1 - y2) < 1e-6:
                    box = (min(x1, x2), y1 - w / 2, max(x1, x2), y1 + w / 2)
                else:
                    x0_, y0_, x1_, y1_ = _box(pts)
                    box = (x0_ - w / 2, y0_ - w / 2, x1_ + w / 2, y1_ + w / 2)
                self.prims.append(Prim("line", box, chain, pts=pts, width=w, el=el, m=m))
            else:
                x0_, y0_, x1_, y1_ = _box(pts)
                self.prims.append(Prim("path", (x0_ - w / 2, y0_ - w / 2, x1_ + w / 2, y1_ + w / 2), chain, pts=pts,
                                       width=w, el=el, m=m))
        elif tag in ("polygon", "polyline"):
            v = [float(z) for z in re.split(r"[\s,]+", (el.get("points") or "").strip()) if z]
            pts = [_apply(m, v[k], v[k + 1]) for k in range(0, len(v) - 1, 2)]
            if pts:
                self.prims.append(Prim("poly", _box(pts), chain, pts=pts, el=el, m=m))
        elif tag == "ellipse" or tag == "circle":
            cx, cy = float(el.get("cx") or 0), float(el.get("cy") or 0)
            rx = float(el.get("rx") or el.get("r") or 0)
            ry = float(el.get("ry") or el.get("r") or 0)
            pts = [_apply(m, cx + dx, cy + dy) for dx in (-rx, rx) for dy in (-ry, ry)]
            self.prims.append(Prim("ellipse", _box(pts), chain, el=el, m=m))
        elif tag == "rect":
            x, y = float(el.get("x") or 0), float(el.get("y") or 0)
            w, h = float(el.get("width") or 0), float(el.get("height") or 0)
            if (el.get("fill") or "") == "transparent" or w <= 0 or h <= 0:
                return
            pts = [_apply(m, x + dx, y + dy) for dx in (0, w) for dy in (0, h)]
            self.prims.append(Prim("rect", _box(pts), chain, el=el, m=m))
        elif tag == "text":
            self._text(el, m, chain)

    def _text(self, el: ET.Element, m: Matrix, chain) -> None:
        x, y = float(el.get("x") or 0), float(el.get("y") or 0)
        content = "".join(el.itertext()).strip()
        if not content:
            return
        size = 0.0
        for sub in el.iter():
            fs = sub.get("font-size")
            if fs and fs.endswith("px"):
                size = max(size, float(fs[:-2]))
        if size <= 0:
            size = UNITS_PER_SPACE * 2
        sub = next((s for s in el.iter() if s.get("x")), el)
        x = float(sub.get("x") or x)
        y = float(sub.get("y") or y)
        w = 0.55 * size * len(content)
        pts = [_apply(m, x, y - 0.75 * size), _apply(m, x + w, y + 0.25 * size)]
        self.prims.append(Prim("text", _box(pts), chain, el=el, m=m, text=content))

    # -------------------------------------------------------------- queries

    def staff_n(self, prim: Prim) -> int | None:
        sid = prim.owner_id("staff")
        mid = prim.owner_id("measure")
        if sid is None or mid is None:
            return None
        staves = self.measure_staves.get(mid, [])
        return staves.index(sid) + 1 if sid in staves else None

    def staff_lines(self) -> dict[int, list[float]]:
        """staff n -> the y of its five lines (top to bottom)."""
        out: dict[int, list[float]] = {}
        for p in self.prims:
            if p.kind == "line" and p.nearest and "staff" in p.nearest and abs(p.pts[0][1] - p.pts[1][1]) < 1e-6:
                n = self.staff_n(p)
                if n is not None:
                    out.setdefault(n, [])
                    if not any(abs(y - p.pts[0][1]) < 1 for y in out[n]):
                        out[n].append(p.pts[0][1])
        return {n: sorted(v)[:5] for n, v in out.items() if len(v) >= 5}

    def staff_spans(self) -> dict[int, tuple[float, float]]:
        out: dict[int, list[float]] = {}
        for p in self.prims:
            if p.kind == "line" and p.nearest and "staff" in p.nearest and abs(p.pts[0][1] - p.pts[1][1]) < 1e-6:
                n = self.staff_n(p)
                if n is None:
                    continue
                s = out.setdefault(n, [p.box[0], p.box[2]])
                s[0], s[1] = min(s[0], p.box[0]), max(s[1], p.box[2])
        return {n: (v[0], v[1]) for n, v in out.items()}

    def measure_span(self, mid: str) -> tuple[float, float] | None:
        xs = [p.box[0] for p in self.prims if p.kind == "line" and p.nearest and "staff" in p.nearest
              and p.owner_id("measure") == mid]
        xe = [p.box[2] for p in self.prims if p.kind == "line" and p.nearest and "staff" in p.nearest
              and p.owner_id("measure") == mid]
        return (min(xs), max(xe)) if xs else None

    def barlines(self, mid: str) -> list[list[Prim]]:
        """The bar line groups of a measure, left to right (each a list of primitives)."""
        groups: dict[str, list[Prim]] = {}
        for p in self.prims:
            f = p.find("barLine")
            if f and p.owner_id("measure") == mid:
                groups.setdefault(f[1] or str(id(f)), []).append(p)
        return sorted(groups.values(), key=lambda ps: min(q.box[0] for q in ps))


# ------------------------------------------------------------------ beams


@dataclass
class Piece:
    """One línea gruesa piece: merged polygons of one level of one beamSpan."""

    beam_id: str
    pts: list[tuple[float, float]]  # tl, tr, br, bl
    polys: list[Prim]

    @property
    def x0(self) -> float:
        return self.pts[0][0]

    @property
    def x1(self) -> float:
        return self.pts[1][0]

    def y_at(self, x: float) -> tuple[float, float]:
        (xl, ytl), (xr, ytr), (_, ybr), (_, ybl) = self.pts
        t = 0.0 if xr == xl else (x - xl) / (xr - xl)
        return ytl + t * (ytr - ytl), ybl + t * (ybr - ybl)


def _quad(pts) -> list[tuple[float, float]]:
    """tl, tr, br, bl of a 4-point beam polygon."""
    s = sorted(pts, key=lambda p: p[0])
    left = sorted(s[:2], key=lambda p: p[1])
    right = sorted(s[2:], key=lambda p: p[1])
    return [left[0], right[0], right[1], left[1]]


def beam_pieces(geo: Geometry) -> list[Piece]:
    by_beam: dict[str, list[Prim]] = {}
    for p in geo.prims:
        if p.kind == "poly" and len(p.pts) >= 4:
            f = p.find("beamSpan") or p.find("beam")
            if f:
                by_beam.setdefault(f[1] or "?", []).append(p)
    out = []
    for bid, polys in by_beam.items():
        pieces = [Piece(bid, _quad(p.pts[:4]), [p]) for p in sorted(polys, key=lambda p: p.box[0])]
        merged: list[Piece] = []
        for pc in pieces:
            for mpc in merged:
                (xl, ytl), (xr, ytr), (_, ybr), (_, ybl) = mpc.pts
                (xl2, ytl2), (xr2, ytr2), (_, ybr2), (_, ybl2) = pc.pts
                if abs(xr - xl2) < 3 and abs(ytr - ytl2) < 4 and abs(ybr - ybl2) < 4:
                    mpc.pts = [(xl, ytl), (xr2, ytr2), (xr2, ybr2), (xl, ybl)]
                    mpc.polys.append(pc.polys[0])
                    break
            else:
                merged.append(pc)
        out.extend(merged)
    return out


@dataclass
class Stem:
    eid: str  # MEI id of the note or chord
    x: float
    y0: float  # top
    y1: float  # bottom
    width: float
    tip: tuple[float, float]
    dir: str  # "up" | "dn"
    prim: Prim


def stems(geo: Geometry, head_y: dict[str, list[float]]) -> list[Stem]:
    """Every stem with its element (note or chord) id; `head_y` gives the head centres of each element (the tip is
    the end away from them)."""
    out = []
    for p in geo.prims:
        if p.kind != "line" or not p.find("stem"):
            continue
        eid = p.owner_id("chord") or p.owner_id("note")
        (x1, y1), (x2, y2) = p.pts
        if abs(x1 - x2) > 1e-3:  # the slash of an acciaccatura (gr/), not a stem
            continue
        top, bot = min(y1, y2), max(y1, y2)
        hy = head_y.get(eid)
        if hy:
            mean = sum(hy) / len(hy)
            up = abs(top - mean) > abs(bot - mean)
        else:
            up = True
        tip = (x1, top) if up else (x1, bot)
        out.append(Stem(eid, x1, top, bot, p.width, tip, "up" if up else "dn", p))
    return out


def touches(piece: Piece, st: Stem, space: float) -> bool:
    tol = st.width / 2 + 0.05 * space
    if not (piece.x0 - tol <= st.x <= piece.x1 + tol):
        return False
    yt, yb = piece.y_at(min(max(st.x, piece.x0), piece.x1))
    return yb >= st.y0 - 0.1 * space and yt <= st.y1 + 0.1 * space


def sides(piece: Piece, st: Stem, space: float) -> tuple[bool, bool]:
    """Does the piece go to the left, to the right of the stem."""
    tol = 0.3 * space
    return piece.x0 < st.x - tol, piece.x1 > st.x + tol


def beam_counts(pieces: list[Piece], st: Stem, space: float) -> tuple[int, int]:
    left = right = 0
    for pc in pieces:
        if touches(pc, st, space):
            lft, rgt = sides(pc, st, space)
            left += lft
            right += rgt
    return left, right


def set_beam_thickness(geo: Geometry, thickness: float, stem_list: list[Stem]) -> None:
    """Every beam polygon gets `thickness` staff spaces; the edge away from the heads stays."""
    t = thickness * geo.space
    for pc in beam_pieces(geo):
        ups = [st.dir == "up" for st in stem_list if touches(pc, st, geo.space)]
        up = sum(ups) >= len(ups) / 2 if ups else True
        for poly in pc.polys:
            q = _quad(poly.pts[:4])
            (xl, ytl), (xr, ytr), (_, ybr), (_, ybl) = q
            if up:
                q = [(xl, ytl), (xr, ytr), (xr, ytr + t), (xl, ytl + t)]
            else:
                q = [(xl, ybl - t), (xr, ybr - t), (xr, ybr), (xl, ybl)]
            _set_poly(poly, q)


def _set_poly(poly: Prim, q: list[tuple[float, float]]) -> None:
    a, b, c, d, e, f = poly.m
    det = a * d - b * c
    inv = lambda x, y: ((d * (x - e) - c * (y - f)) / det, (-b * (x - e) + a * (y - f)) / det)
    local = [inv(x, y) for x, y in q]
    poly.el.set("points", " ".join(f"{x:.1f},{y:.1f}" for x, y in local))
    poly.pts = q
    poly.box = _box(q)


def fix_partials(geo: Geometry, expected: dict[str, tuple[int, int]], stem_list: list[Stem]) -> list[str]:
    """Mirror short líneas gruesas about their stem to the side the counts ask. Returns what was changed."""
    done = []
    space = geo.space
    pieces = beam_pieces(geo)
    by_id = {st.eid: st for st in stem_list}
    for eid, (el, er) in expected.items():
        st = by_id.get(eid)
        if st is None:
            continue
        mine = [pc for pc in pieces if touches(pc, st, space)]
        partial_l, partial_r = [], []
        jl = jr = 0
        for pc in mine:
            others = [s2 for s2 in stem_list if s2 is not st and touches(pc, s2, space)]
            lft, rgt = sides(pc, st, space)
            if others:
                jl += lft
                jr += rgt
            elif lft:
                partial_l.append(pc)
            elif rgt:
                partial_r.append(pc)
        want_l, want_r = el - jl, er - jr
        if want_l < 0 or want_r < 0 or want_l + want_r != len(partial_l) + len(partial_r):
            continue
        move = []
        if len(partial_r) > want_r:
            move = partial_r[: len(partial_r) - want_r]
        elif len(partial_l) > want_l:
            move = partial_l[: len(partial_l) - want_l]
        for pc in move:
            for poly in pc.polys:
                q = _quad(poly.pts[:4])
                (xl, ytl), (xr, ytr), (_, ybr), (_, ybl) = q
                slope = (ytr - ytl) / (xr - xl) if xr != xl else 0.0
                nxl, nxr = 2 * st.x - xr, 2 * st.x - xl
                q2 = [(nxl, ytl + slope * (nxl - xl)), (nxr, ytl + slope * (nxr - xl)),
                      (nxr, ybl + slope * (nxr - xl)), (nxl, ybl + slope * (nxl - xl))]
                _set_poly(poly, q2)
            done.append(f"short línea gruesa of {eid} mirrored")
        if move:
            pieces = beam_pieces(geo)
    return done


def fix_wavy(geo: Geometry, doc) -> list[str]:
    """End the wavy line of a `trzz` where the format puts it: past the right edge of the heads of the last column it
    covers (the column before `zzend`, or its own) and before the right edge of the heads of the next column. Verovio ends
    an extender at the left of its end element (and before grace notes). Wiggle glyphs are removed or added."""
    from aitu_ocr.annotation import Column

    parent = {c: p for p in geo.root.iter() for c in p}
    heads_x: dict[int, float] = {}  # truth line -> right edge of its heads
    for p in geo.prims:
        if p.kind == "use" and p.find("notehead"):
            o = doc.owners.get(p.owner_id("note")) or doc.owners.get(p.owner_id("chord") or "")
            if o:
                heads_x[o["line"]] = max(heads_x.get(o["line"], -1e9), p.box[2])
    col_lines = [i + 3 for i, x in enumerate(doc.truth.lines) if isinstance(x, Column)]
    bars = [i + 3 for i, x in enumerate(doc.truth.lines) if not isinstance(x, Column) and x.kind == "bar"]
    done = []
    groups: dict[str, list[Prim]] = {}
    for p in geo.prims:
        rid = p.owner_id("trill")
        if rid and p.kind == "use" and p.code not in ("E566",) and not p.code.startswith("E26"):
            groups.setdefault(rid, []).append(p)
    for rid, wig in groups.items():
        o = doc.owners.get(rid)
        if not o or len(wig) < 1:
            continue
        own = o["line"]
        last = own
        if "end_line" in o:
            last = max(c for c in col_lines if c < o["end_line"])
        nxt = next((c for c in col_lines if c > last), None)
        if nxt is not None and any(last < b < nxt for b in bars):
            nxt = None
        if last not in heads_x:
            continue
        xl = heads_x[last]
        target = xl + 0.4 * geo.space
        if nxt is not None and nxt in heads_x:
            target = min(target, (xl + heads_x[nxt]) / 2)
        wig.sort(key=lambda p: p.box[0])
        step = (wig[1].box[0] - wig[0].box[0]) if len(wig) > 1 else (wig[0].box[2] - wig[0].box[0])
        if step <= 0:
            continue
        low = xl + 0.25 * geo.space
        removed = 0
        while len(wig) > 1 and wig[-1].box[2] > target and wig[-1].box[2] - step >= low:
            q = wig.pop()
            parent[q.el].remove(q.el)
            geo.prims.remove(q)
            removed += 1
        added = 0
        while wig[-1].box[2] + step <= target + 1e-6 or wig[-1].box[2] < low:
            q = wig[-1]
            el = ET.Element(q.el.tag, dict(q.el.attrib))
            tr = el.get("transform", "")
            m = re.search(r"translate\(([-\d.]+),\s*([-\d.]+)\)", tr)
            if not m:
                break
            el.set("transform", tr.replace(m.group(0), f"translate({float(m.group(1)) + step / q.m[0] * q.m[0]:.1f}, {m.group(2)})"))
            par = parent[q.el]
            par.insert(list(par).index(q.el) + 1, el)
            parent[el] = par
            nb = (q.box[0] + step, q.box[1], q.box[2] + step, q.box[3])
            np_ = Prim("use", nb, q.chain, code=q.code, el=el, m=q.m)
            geo.prims.append(np_)
            wig.append(np_)
            added += 1
        if removed or added:
            done.append(f"wavy line of {rid}: {added - removed:+d} wiggles")
    return done


def align_whole_notes(geo: Geometry, doc) -> list[str]:
    """Verovio puts a redonda of its own layer beside the chord of its column; the format (and the print) has it in the
    same column. Move such a redonda onto the heads of its column, when it needs no ledger line and no head of its
    pentagrama is a second or less away (then side by side is the print's way too). Returns what was moved."""
    from aitu_ocr.annotation import Column

    heads: dict[str, list[Prim]] = {}
    for p in geo.prims:
        if p.kind == "use" and p.find("notehead"):
            eid = p.owner_id("chord") or p.owner_id("note")
            heads.setdefault(eid, []).append(p)
    lines = geo.staff_lines()
    done = []
    for eid, mine in heads.items():
        o = doc.owners.get(eid) or doc.owners.get(mine[0].owner_id("note"))
        if not o or eid.startswith(("x", "z")):
            continue
        col = doc.truth.lines[o["line"] - 3]
        if not isinstance(col, Column):
            continue
        if col.parts[o["part"]][o["unit"]].figure != 1:
            continue
        others = []
        for e2, ps in heads.items():
            o2 = doc.owners.get(e2) or doc.owners.get(ps[0].owner_id("note"))
            if e2 != eid and o2 and o2["line"] == o["line"]:
                others.extend(ps)
        if not others:
            continue
        n = geo.staff_n(mine[0])
        ys = lines.get(n)
        if ys is None or any(p.cy < ys[0] - 0.6 * geo.space or p.cy > ys[4] + 0.6 * geo.space for p in mine):
            continue
        same = [p for p in others if geo.staff_n(p) == n]
        if any(abs(p.cy - q.cy) <= 0.6 * geo.space for p in same for q in mine):
            continue
        ref = same or others
        dx = sum(p.cx for p in ref) / len(ref) - sum(p.cx for p in mine) / len(mine)
        if abs(dx) < 0.3 * geo.space:
            continue
        el = geo.groups.get(eid)
        if el is None:
            continue
        el.set("transform", f"translate({dx:.1f}, 0)")
        done.append(f"redonda {eid} moved {dx / geo.space:+.2f} spaces into its column")
    return done


# ------------------------------------------------------------------ the labels


@dataclass
class Crop:
    """The window of the page that becomes the image: page units -> image px."""

    x0: int  # image px of the left edge at `zoom`
    y0: int
    x1: int
    y1: int
    zoom: float  # image px per SVG px (the SVG px is a tenth of a unit)

    def pt(self, x: float, y: float) -> list[float]:
        k = PX_PER_UNIT * self.zoom
        return [round(x * k - self.x0, 2), round(y * k - self.y0, 2)]

    def box(self, b) -> list[float]:
        a = self.pt(b[0], b[1])
        c = self.pt(b[2], b[3])
        return [a[0], a[1], c[0], c[1]]

    @property
    def size(self) -> tuple[int, int]:
        return self.x1 - self.x0, self.y1 - self.y0


@dataclass
class _Obj:
    cls: str
    box: tuple[float, float, float, float]  # page units
    ann: dict | None
    in_truth: bool
    small: bool = False
    extra: dict = field(default_factory=dict)


def _union(boxes) -> tuple[float, float, float, float]:
    boxes = list(boxes)
    return min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)


def _clutter_cls(prim: Prim) -> str | None:
    for c, _ in prim.chain:
        for name, cls in (("rest", "rest"), ("mRest", "rest"), ("slur", "slur"), ("tie", "tie"), ("dynam", "dynamic"),
                          ("hairpin", "hairpin"), ("fing", "fingering"), ("pedal", "pedal"), ("arpeg", "arpeggio"),
                          ("fermata", "fermata"), ("meterSig", "timesig"), ("tupletBracket", "tuplet_bracket"),
                          ("grpSym", "brace"), ("dir", "text"), ("tempo", "text"), ("reh", "text"),
                          ("harm", "text"), ("verse", "text"), ("artic", None)):
            if name in c:
                if name == "artic":
                    return "staccato" if prim.code in ("E4A2", "E4A3", "E4A6", "E4A7") else "accent"
                return cls
    return None


def build(doc, geo: Geometry, crop: Crop, *, stem_list: list[Stem] | None = None) -> dict:
    """The labels (without the header fields of `make`): {"staves": [...], "objects": [...]}."""
    space = geo.space
    names = doc.staves
    owners = doc.owners
    measures = {mi.id: mi for mi in doc.measures}
    target = {mi.id for mi in doc.measures if mi.role == "target"}
    objs: list[_Obj] = []
    used: set[int] = set()

    def own(eid: str | None) -> dict | None:
        if eid is None or eid.startswith(("x", "z")):
            return None
        return owners.get(eid)

    def ghost(eid: str | None) -> dict | None:
        """The unit that a clutter note drawn exactly on its head (`@gancho`) belongs to."""
        o = doc.ghosts.get(eid) if eid else None
        return {k: o[k] for k in ("line", "part", "unit")} if o else None

    def unit_of(o: dict | None) -> dict | None:
        return {k: o[k] for k in ("line", "part", "unit")} if o else None

    staff_small = {i + 1 for i, n in enumerate(names) if n in doc.small_staves}

    # heads
    head_y: dict[str, list[float]] = {}
    heads: list[_Obj] = []
    for p in geo.prims:
        if p.kind != "use" or not p.find("notehead"):
            continue
        used.add(id(p))
        nid = p.owner_id("note")
        cls = C.HEAD_GLYPHS.get(p.code)
        if cls is None:
            continue
        unit_eid = p.owner_id("chord") or nid
        head_y.setdefault(unit_eid, []).append(p.cy)
        if nid in doc.ghosts:  # a second head on the true one: one head only
            continue
        o = own(nid)
        small = (unit_eid in doc.small) or (geo.staff_n(p) in staff_small)
        ob = _Obj(cls, p.box, o, o is not None, small, {"id": nid})
        if nid in doc.again:
            ob.extra["again"] = True
        heads.append(ob)
    # an `=` head drawn on its first head is not a new head
    for ob in heads:
        if ob.extra.get("again"):
            twin = [h for h in heads if h is not ob and not h.extra.get("again") and _iou(h.box, ob.box) > 0.6]
            if twin:
                ob.extra["drop"] = True
    objs.extend(h for h in heads if not h.extra.get("drop"))

    stem_list = stem_list if stem_list is not None else stems(geo, head_y)
    slashes: dict[str, Prim] = {}
    for p in geo.prims:
        if p.kind == "line" and p.find("stem") and abs(p.pts[0][0] - p.pts[1][0]) > 1e-3:
            slashes[p.owner_id("chord") or p.owner_id("note")] = p
            used.add(id(p))
    for st in stem_list:
        used.add(id(st.prim))
        o = own(st.eid)
        ob = _Obj("stem", st.prim.box, unit_of(o) or ghost(st.eid), o is not None,
                  st.eid in doc.small or geo.staff_n(st.prim) in staff_small,
                  {"tip": st.tip, "dir": st.dir, "id": st.eid})
        if st.eid in doc.ghosts:
            ob.extra["ignored"] = True
        if st.eid in doc.also:
            ob.extra["also"] = doc.also[st.eid]
        if st.eid in slashes:
            ob.extra["slash"] = slashes[st.eid].box
        objs.append(ob)

    # beams
    for pc in beam_pieces(geo):
        for poly in pc.polys:
            used.add(id(poly))
        info = doc.beams.get(pc.beam_id)
        touched = [st for st in stem_list if touches(pc, st, space)]
        units = [unit_of(own(st.eid)) for st in touched if own(st.eid)]
        in_truth = bool(units)
        level = 0
        if touched:
            st = touched[0]
            others = [p2 for p2 in beam_pieces_cache(geo) if p2 is not pc and touches(p2, st, space)]
            tipy = st.tip[1]
            mine = abs(sum(pc.y_at(st.x)) / 2 - tipy)
            level = sum(1 for p2 in others if abs(sum(p2.y_at(st.x)) / 2 - tipy) < mine - 1)
        objs.append(_Obj("beam", _box(pc.pts), units[0] if units else None, in_truth,
                         any(st.eid in doc.small for st in touched) or (touched and geo.staff_n(touched[0].prim) in staff_small),
                         {"poly": pc.pts, "grupo": info["grupo"] if info else None, "level": level, "units": units}))

    # the rest, group by group
    groups: dict[str, list[Prim]] = {}
    rest_groups: dict[str, list[Prim]] = {}
    for p in geo.prims:
        if id(p) in used:
            continue
        rid = p.owner_id("rest")
        if rid in owners:  # a silencio of a column of silencios (`rest` line): in truth, dots and all
            rest_groups.setdefault(rid, []).append(p)
            continue
        key = None
        for c, gid in p.chain:
            if any(k in c for k in ("flag", "accid", "dots", "ledgerLines", "clef", "keySig", "barLine", "octave",
                                    "trill", "mordent", "tupletNum", "tupletBracket", "tie", "grpSym")):
                key = (c, gid if gid else f"anon{id(p.chain)}")
                break
        if key is None:
            cl = _clutter_cls(p)
            if cl is not None:
                objs.append(_Obj(cl, p.box, None, False, False, {}))
            elif p.kind == "line" and p.nearest and "system" in p.nearest:
                objs.append(_Obj("barline", p.box, None, False, False, {"kind": "system"}))
            continue
        groups.setdefault(key[1] + "|" + " ".join(key[0]), []).append(p)

    for rid, ps in rest_groups.items():
        n = geo.staff_n(ps[0]) or _staff_of_y(geo, ps[0])
        objs.append(_Obj("rest", _union(p.box for p in ps), owners[rid], True, n in staff_small,
                         {"role": "column", "staff": names[n - 1] if n and n <= len(names) else None}))

    for gkey, ps in groups.items():
        gid, cls_text = gkey.split("|", 1)
        cl = cls_text.split()
        p0 = ps[0]
        nid = p0.owner_id("note")
        unit_eid = p0.owner_id("chord") or nid
        mid = p0.owner_id("measure")
        n = geo.staff_n(p0)
        small = unit_eid in doc.small if unit_eid else False
        small = small or n in staff_small
        if "flag" in cl:
            o = own(unit_eid)
            for p in ps:
                extra = {"count": C.FLAG_GLYPHS.get(p.code, 0), "id": unit_eid}
                if unit_eid in doc.ghosts:
                    extra["ignored"] = True
                objs.append(_Obj("flag", p.box, unit_of(o) or ghost(unit_eid), o is not None, small, extra))
        elif "accid" in cl:
            o = own(nid)
            for p in ps:
                c = C.ACCID_GLYPHS.get(p.code)
                if c:
                    objs.append(_Obj(c, p.box, o, o is not None, small, {"role": "note", "id": nid}))
                elif p.code in C.PAREN_GLYPHS:  # clutter: parentheses or brackets around the sign, never in truth
                    objs.append(_Obj("paren", p.box, None, False, small, {}))
        elif "dots" in cl:
            o_unit = own(unit_eid)
            for p in ps:
                # the head of this dot: of the note, or the nearest head of the chord
                ho = own(nid) if nid else None
                if ho is None and o_unit is not None:
                    cands = [h for h in heads if h.ann and unit_of(h.ann) == unit_of(o_unit)]
                    if cands:
                        best = min(cands, key=lambda h: abs((h.box[1] + h.box[3]) / 2 - p.cy))
                        ho = best.ann
                objs.append(_Obj("dot", p.box, ho, (ho or o_unit) is not None, small, {"id": unit_eid}))
        elif "ledgerLines" in cl:
            for p in ps:
                y = p.pts[0][1]
                cands = [h for h in heads if h.box[2] > p.box[0] and h.box[0] < p.box[2]]
                if "above" in cl:
                    cands = [h for h in cands if (h.box[1] + h.box[3]) / 2 <= y + 0.6 * space]
                else:
                    cands = [h for h in cands if (h.box[1] + h.box[3]) / 2 >= y - 0.6 * space]
                best = min(cands, key=lambda h: abs((h.box[1] + h.box[3]) / 2 - y), default=None)
                o = best.ann if best else None
                objs.append(_Obj("ledger", p.box, o, o is not None, best.small if best else False, {}))
        elif "clef" in cl:
            for p in ps:
                c = C.CLEF_GLYPHS.get(p.code)
                if not c:
                    continue
                change = p.code in C.CLEF_CHANGE_GLYPHS
                o = own(gid) if gid in owners else None
                if o is None and mid in target and doc.first_of_line and mid == _first_target(doc):
                    line = doc.start_marks.get((n, "clef"))
                    o = {"line": line} if line else None
                objs.append(_Obj(c, p.box, o, o is not None, n in staff_small, {"change": change}))
        elif "keySig" in cl:
            o = None
            kid = p0.owner_id("keySig")
            if kid in owners:
                o = owners[kid]
            elif mid in doc.measure_keys:
                o = {"line": doc.measure_keys[mid]}
            elif mid in target and doc.first_of_line and mid == _first_target(doc):
                line = doc.start_marks.get((n, "keySig"))
                o = {"line": line} if line else None
            for p in ps:
                c = C.ACCID_GLYPHS.get(p.code)
                if c:
                    objs.append(_Obj(c, p.box, o, o is not None, n in staff_small, {"role": "key", "staff": n}))
        elif "barLine" in cl:
            mi = measures.get(mid)
            span = geo.measure_span(mid)
            for sn in sorted({geo.staff_n(p) or _staff_of_y(geo, p) for p in ps}):
                mine = [p for p in ps if (geo.staff_n(p) or _staff_of_y(geo, p)) == sn]
                box = _union(p.box for p in mine)
                at_left = span is not None and (box[0] + box[2]) / 2 < (span[0] + span[1]) / 2
                line = None
                kind = None
                if mi is not None:
                    if at_left:
                        line, kind = mi.left_bar_line, mi.left
                    else:
                        line, kind = mi.bar_line, mi.right
                o = {"line": line} if line else None
                objs.append(_Obj("barline", box, o, o is not None, sn in staff_small, {"kind": _bar_kind(kind), "staff": sn}))
        elif "octave" in cl:
            oid = p0.owner_id("octave")
            o = {"line": owners[oid]["line"]} if oid in owners else None
            uses = [p for p in ps if p.kind == "use"]
            lines_ = [p for p in ps if p.kind != "use"]
            if uses:
                objs.append(_Obj("octava_text", _union(p.box for p in uses), o, o is not None, False,
                                 {"text": "".join(p.code for p in uses)}))
            if lines_:
                objs.append(_Obj("octava_line", _union(p.box for p in lines_), o, o is not None, False, {}))
        elif "trill" in cl or "mordent" in cl:
            rid = p0.owner_id("trill") or p0.owner_id("mordent")
            o = owners.get(rid)
            o = unit_of(o) if o else None
            tr = [p for p in ps if p.kind == "use" and p.code == C.TRILL_GLYPH]
            acc = [p for p in ps if p.kind == "use" and p.code in C.ACCID_GLYPHS]
            wav = [p for p in ps if p not in tr and p not in acc]
            for p in tr:
                objs.append(_Obj("trill_tr", p.box, o, o is not None, False, {}))
            if wav:
                objs.append(_Obj("trill_wavy", _union(p.box for p in wav), o, o is not None, False,
                                 {"zigzag": "mordent" in cl}))
            for p in acc:
                objs.append(_Obj(C.ACCID_GLYPHS[p.code], p.box, o, o is not None, True, {"role": "trill"}))
        elif "tupletNum" in cl:
            tid = p0.owner_id("tupletSpan") or p0.owner_id("tuplet")
            info = doc.tuplets.get(tid)
            digits = "".join(C.TUPLET_DIGITS.get(p.code, "") for p in sorted(ps, key=lambda p: p.box[0]))
            o = {"line": info["line"]} if info else None
            objs.append(_Obj("tuplet_num", _union(p.box for p in ps), o, o is not None, False,
                             {"n": int(digits) if digits else None,
                              "units": [unit_of(own(e)) for e in info["units"]] if info else []}))
        elif "tupletBracket" in cl:
            objs.append(_Obj("tuplet_bracket", _union(p.box for p in ps), None, False, False, {}))
        elif "tie" in cl:
            tid = p0.owner_id("tie")
            o = doc.ties.get(tid)
            objs.append(_Obj("tie", _union(p.box for p in ps), o, o is not None, False,
                             {"role": "in"} if o else {}))
        elif "grpSym" in cl:
            objs.append(_Obj("brace", _union(p.box for p in ps), None, False, False, {}))

    # to pixels, clipped to the crop
    w, h = crop.size
    out_objs = []
    for ob in objs:
        b = crop.box(ob.box)
        if b[2] < 0 or b[0] > w or b[3] < 0 or b[1] > h:
            continue
        cb = [max(0.0, b[0]), max(0.0, b[1]), min(float(w), b[2]), min(float(h), b[3])]
        d = {"cls": ob.cls, "box": [round(v, 2) for v in cb], "c": [round((cb[0] + cb[2]) / 2, 2), round((cb[1] + cb[3]) / 2, 2)],
             "small": bool(ob.small), "ann": ob.ann, "in_truth": bool(ob.in_truth)}
        if cb != b:
            d["clipped"] = True
        for k, v in ob.extra.items():
            if k in ("drop",):
                continue
            if k == "tip":
                d["tip"] = crop.pt(*v)
            elif k == "slash":
                d["slash"] = crop.box(v)
            elif k == "poly":
                d["poly"] = [crop.pt(*q) for q in v]
            else:
                d[k] = v
        out_objs.append(d)
    staves = []
    lines = geo.staff_lines()
    spans = geo.staff_spans()
    for n, ys in sorted(lines.items()):
        name = names[n - 1] if n - 1 < len(names) else f"S{n}"
        x0, x1 = spans[n]
        p0 = crop.pt(x0, ys[0])
        p1 = crop.pt(x1, ys[0])
        staves.append({"name": name, "small": name in doc.small_staves,
                       "lines": [crop.pt(x0, y)[1] for y in ys],
                       "x0": max(0.0, p0[0]), "x1": min(float(w), p1[0]), "in_truth": True})
    return {"staves": staves, "objects": out_objs}


_PIECES_CACHE: dict[int, list[Piece]] = {}


def beam_pieces_cache(geo: Geometry) -> list[Piece]:
    key = id(geo)
    if key not in _PIECES_CACHE:
        _PIECES_CACHE.clear()
        _PIECES_CACHE[key] = beam_pieces(geo)
    return _PIECES_CACHE[key]


def _first_target(doc) -> str:
    return next(mi.id for mi in doc.measures if mi.role == "target")


def _bar_kind(kind: str | None) -> str:
    return {"single": "normal", None: "normal", "dbl": "double", "end": "final", "rptstart": "repeat-start",
            "rptend": "repeat-end", "rptboth": "repeat-both", "invis": "none"}.get(kind, kind)


def _staff_of_y(geo: Geometry, p: Prim) -> int | None:
    lines = geo.staff_lines()
    best = None
    for n, ys in lines.items():
        if ys[0] - geo.space <= p.cy <= ys[4] + geo.space:
            best = n
    return best


def _iou(a, b) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0
