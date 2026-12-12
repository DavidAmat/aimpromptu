"""The perfect scene of a pasajes crop: what perfect detectors would give (Phase 3B.3.2, reader README section 3).

Made from the truth `.ann` plus the real boxes that the matchers of `granular/match/` found, the staff lines and bars of
`granular/ocr/<crop>.json`; a box that no record has is estimated and flagged `"est": true`. A reader that is right gives
the truth back from this scene, so a difference is a fault of the reader.

    cd aitu-backend && PYTHONPATH=ocr taskset -c 23-25 .venv/bin/python -m lab.granular.reader.perfect --split val [--crops a,b]

The scene follows `lab/granular/scene/README.md` section 3 (image.kind "crop"). It holds only what a detector gives: no
column index, no b-id, no truth line number outside the top-level `"perfect"` block (provenance: the reader ignores it).
Lists are sorted by x, as a detector would give them, never in the order of the truth.

What the match keys count (checked on all train and val records): `c<col>` the index of the column in `ann.columns` (0-based,
marks do not count), `u<unit>` the index of the unit in its pentagrama's part, `h<head>` the index of the head in the unit as
written (lowest first, `=` heads included), `b<id>` the b-id of the file, `t<id>` the t-id of the file, `m<N>` the 1-based
line of the `.ann` file (`Mark.line`), `ctx` the clef or armadura printed at the start of the crop (the first such mark).
"""

from __future__ import annotations

import argparse
import csv
import functools
import json
import math
import re
import sys
import traceback
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from aitu_ocr.annotation import Column, parse, placed_heads
from aitu_ocr.annotation.model import BEAMS, LETTERS
from aitu_ocr.annotation.normal import effective_counts
from aitu_ocr.annotation.places import BOTTOM_LINE

from . import scene as S

OCR_ROOT = Path(__file__).resolve().parents[3]
DATA = Path("/mnt/ssd2/aimpromptu/ocr/granular")
MATCH = DATA / "match"
OCRDIR = DATA / "ocr"
OUT = DATA / "reader" / "perfect"
CROPS = OCR_ROOT / "dataset" / "samples" / "crops.jsonl"
CROP_IMAGES = Path("/mnt/ssd2/aimpromptu/ocr/crops/dataset")
ANN = OCR_ROOT / "dataset" / "samples" / "ann"
SPLITS = OCR_ROOT / "dataset" / "granular" / "splits.csv"
ALLOWED = ("val", "train")
VERSION = "perfect-1"

SP = 24.0  # pixels per staff space
HEAD_W, HEAD_H = 30.0, 24.0
SMALL_W, SMALL_H = 20.0, 16.0
STEM_W = 4.0
SIGN_SIZE = {"#": (26.0, 58.0), "n": (20.0, 58.0), "b": (20.0, 48.0), "x": (26.0, 26.0), "bb": (34.0, 48.0)}
SIGN_KIND = {"#": "sostenido", "b": "bemol", "n": "becuadro", "x": "doble-sostenido", "bb": "doble-bemol"}
DOT = 19.2  # a real puntillo box is 19.2 px square
DOT_GAP = 20.0  # from the right edge of the head to the left edge of its dot
NEAR_DX = 90.0  # px: the largest distance when heads of a record are paired by position
SILENCIO_SIZE = {"redonda-o-blanca": (29, 13), "negra": (22, 65), "corchea": (23, 50), "semicorchea": (37, 76), "fusa-o-mas-corta": (40, 90)}
FIGURE_KIND = {1: "redonda-o-blanca", 2: "redonda-o-blanca", 4: "negra", 8: "corchea", 16: "semicorchea", 32: "fusa-o-mas-corta", 64: "fusa-o-mas-corta"}
TRILL_KIND = {"tr": "tr", "zz": "zigzag", "trzz": "tr-zigzag"}

KEY_RE = re.compile(r"^(?P<cat>[\w-]+):(?P<st>\w+):(?:c(?P<ci>\d+)u(?P<ui>\d+)(?:h(?P<hi>\d+))?|b(?P<b>\d+)|t(?P<t>\d+)|m(?P<m>\d+)|(?P<o>\d+(?:va|vb|ma|mb)-\d+-pack)|ctx)(?::(?P<tail>[\w-]+))?$")


# ------------------------------------------------------------------ data access


@functools.lru_cache(maxsize=1)
def _crops() -> dict:
    return {r["id"]: r for r in map(json.loads, CROPS.read_text().splitlines()) if r}


@functools.lru_cache(maxsize=1)
def _splits() -> dict:
    return {r["group"]: r["split"] for r in csv.DictReader(open(SPLITS))}


def split_of(crop_id: str) -> str | None:
    """The granular split of a crop (`group_of(pdf, page)` of `lab/granular/tiles.py` in `dataset/granular/splits.csv`)."""
    from lab.granular.tiles import group_of

    row = _crops().get(crop_id)
    if row is None:
        return None
    return _splits().get(group_of(row["pdf"], row["page"]))


def crops_of(split: str) -> list[str]:
    """The crops of `split` that have a match record (val 190, train 642)."""
    from lab.granular.tiles import group_of

    sp = _splits()
    out = []
    for r in _crops().values():
        if sp.get(group_of(r["pdf"], r["page"])) == split and (MATCH / "units" / f"{r['id']}.json").exists():
            out.append(r["id"])
    return out


@functools.lru_cache(maxsize=1)
def _failures() -> dict:
    out: dict[str, dict[str, list]] = defaultdict(lambda: {"units": [], "marks": []})
    for kind in ("units", "marks"):
        path = MATCH / f"failures-{kind}.jsonl"
        for line in path.read_text().splitlines():
            if line.strip():
                r = json.loads(line)
                out[r["crop"]][kind].append(r)
    return out


@functools.lru_cache(maxsize=1)
def _silencio_labels() -> dict:
    out: dict[str, list] = defaultdict(list)
    for line in (MATCH / "silencio-labels.jsonl").read_text().splitlines():
        if line.strip():
            r = json.loads(line)
            out[r["crop"]].append(r)
    return out


# ------------------------------------------------------------------ small geometry


def _clamp_box(b, W, H):
    x0, y0, x1, y1 = b
    x0, x1 = max(0.0, min(W, x0)), max(0.0, min(W, x1))
    y0, y1 = max(0.0, min(H, y0)), max(0.0, min(H, y1))
    return [round(x0, 1), round(y0, 1), round(max(x0, x1), 1), round(max(y0, y1), 1)]


def _cx(b):
    return (b[0] + b[2]) / 2.0


def _cy(b):
    return (b[1] + b[3]) / 2.0


def _union(boxes):
    boxes = [b for b in boxes if b]
    return [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]


def _median(v):
    v = sorted(v)
    n = len(v)
    return v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2.0


def _align(xa, xb, skip=NEAR_DX):
    """Monotone pairing of two sorted position lists (None = unknown) minimising the distance; skips cost `skip`."""
    n, m = len(xa), len(xb)
    INF = 1e18
    dp = [[INF] * (m + 1) for _ in range(n + 1)]
    back = [[None] * (m + 1) for _ in range(n + 1)]
    dp[0][0] = 0.0
    for i in range(n + 1):
        for j in range(m + 1):
            if dp[i][j] >= INF:
                continue
            c = dp[i][j]
            if i < n and c + skip < dp[i + 1][j]:
                dp[i + 1][j], back[i + 1][j] = c + skip, (i, j, False)
            if j < m and c + skip < dp[i][j + 1]:
                dp[i][j + 1], back[i][j + 1] = c + skip, (i, j, False)
            if i < n and j < m:
                d = 25.0 if xa[i] is None else abs(xa[i] - xb[j])
                if c + d < dp[i + 1][j + 1]:
                    dp[i + 1][j + 1], back[i + 1][j + 1] = c + d, (i, j, True)
    pairs = []
    i, j = n, m
    while (i, j) != (0, 0):
        pi, pj, matched = back[i][j]
        if matched:
            pairs.append((pi, pj))
        i, j = pi, pj
    return pairs[::-1]


# ------------------------------------------------------------------ the truth


@dataclass
class TH:
    """One head of the truth (also a `=` head: `orig` is then the head written first)."""

    ci: int
    staff: str
    ui: int
    hi: int
    head: object
    place: int
    name: str
    unit: "TU"
    box: list | None = None
    src: str | None = None
    orig: "TH | None" = None
    id: str | None = None

    @property
    def est(self) -> bool:
        return self.box is None or self.src == "est"


@dataclass
class TU:
    ci: int
    staff: str
    pent: int
    ui: int
    unit: object
    line: int  # 1-based line of the .ann file
    heads: list = field(default_factory=list)

    @property
    def key(self):
        return (self.ci, self.staff, self.ui)

    @property
    def adorno(self) -> bool:
        return self.unit.size in ("gr", "gr/")


class Truth:
    def __init__(self, ann):
        self.ann = ann
        self.names = ann.staff_names
        self.small = {s.name: s.small for s in ann.staves}
        place = {id(p.head): p.place for p in placed_heads(ann)}
        self.units: list[TU] = []
        self.by_key: dict[tuple, TU] = {}
        self.columns = ann.columns
        ci = -1
        for line in ann.lines:
            if not isinstance(line, Column):
                continue
            ci += 1
            for staff, units in line.parts.items():
                for ui, unit in enumerate(units):
                    tu = TU(ci, staff, self.names.index(staff), ui, unit, line.line or 0)
                    for hi, h in enumerate(unit.heads):
                        tu.heads.append(TH(ci, staff, ui, hi, h, place[id(h)], h.name, tu))
                    self.units.append(tu)
                    self.by_key[tu.key] = tu
        # `=` heads: the head of the same name written earlier in the same part of the same column
        for tu in self.units:
            for th in tu.heads:
                if th.head.again:
                    for ui2 in range(tu.ui):
                        other = self.by_key.get((tu.ci, tu.staff, ui2))
                        found = [t for t in other.heads if t.name == th.name and not t.head.again] if other else []
                        if found:
                            th.orig = found[0]
                            break
        self.heads = [th for tu in self.units for th in tu.heads]
        self.ncols = len(self.columns)
        self.counts = effective_counts(ann)

    def unit_of(self, ci, staff, ui):
        return self.by_key.get((ci, staff, ui))


# ------------------------------------------------------------------ the records


def _parse_key(key):
    m = KEY_RE.match(key)
    return m.groupdict() if m else None


class Records:
    """The match records of one crop (full ones, then the partial ones of the failures), by kind of key."""

    def __init__(self, crop):
        self.crop = crop
        self.units = json.loads((MATCH / "units" / f"{crop}.json").read_text())
        mp = MATCH / "marks" / f"{crop}.json"
        self.marks = json.loads(mp.read_text()) if mp.exists() else []
        f = _failures().get(crop, {"units": [], "marks": []})
        self.fail_units = f["units"]
        self.fail_marks = f["marks"]
        self.labels = _silencio_labels().get(crop, [])
        for r in self.units + self.marks + self.fail_units:
            r["_k"] = _parse_key(r["key"])


# ------------------------------------------------------------------ the builder


class Builder:
    def __init__(self, crop_id: str):
        self.crop = crop_id
        row = _crops()[crop_id]
        self.row = row
        self.ann = parse((ANN / f"{crop_id}.ann").read_text())
        self.T = Truth(self.ann)
        self.ocr = json.loads((OCRDIR / f"{crop_id}.json").read_text())
        self.R = Records(crop_id)
        self.W, self.H = int(self.ocr["W"]), int(self.ocr["H"])
        self.lo, self.hi = float(self.ocr["xr"][0]), float(self.ocr["xr"][1])
        self.est = Counter()  # estimated boxes by kind
        self.est_log: list[str] = []
        self.octava_fixed = 0
        self.mark_refs: list = []  # (1-based file line of a truth mark, kind, scene list, item or gap)
        self.octava_unfixed = 0
        self.notes: list[str] = []
        self.scene: dict = {}
        self.prov: dict = {"heads": {}}
        # filled while building
        self.unit_palo: dict[tuple, tuple] = {}  # unit key -> (box, up)
        self.unit_gancho: dict[tuple, list] = {}
        self.unit_dots: dict[tuple, list] = defaultdict(list)  # unit key -> puntillo boxes (record)
        self.group_palos: dict[int, list] = {}  # b-id -> [(box, up)] sorted by x
        self.alt_box: dict[tuple, tuple] = {}  # (ci, staff, ui, hi) -> (box, kind, small)
        self.ctx_staff_index = {n: i for i, n in enumerate(self.T.names)}

    # ---- staffs
    def build_staffs(self):
        staffs = []
        for i, st in enumerate(self.ocr["staffs"]):
            name = self.T.names[i]
            lines = st["lines"]  # five [x0, y0, x1, y1]
            xa, xb = min(l[0] for l in lines), max(l[2] for l in lines)
            xs = []
            x = xa
            while x < xb:
                xs.append(x)
                x += 32.0
            xs.append(xb)
            rows = []
            for x in xs:
                row = [round(x, 1)]
                for l in lines:
                    t = 0.0 if l[2] == l[0] else (x - l[0]) / (l[2] - l[0])
                    row.append(round(l[1] + t * (l[3] - l[1]), 1))
                rows.append(row)
            small = self.T.small.get(name, False)
            role = "upper" if name == "U" else "lower" if name == "L" else "extra"
            extra = None
            if small:
                extra = "ossia"
            staffs.append({"index": i, "role": role, "extra": extra, "small": small, "x0": round(xa, 1), "x1": round(xb, 1), "lines": rows})
        if len(staffs) == 1:
            staffs[0]["role"] = "single"
        self.staffs = staffs
        self.scene["staffs"] = staffs

    def place_y(self, pent, x, place):
        return S.place_y(self.scene, pent, x, place)

    def space(self, pent, x):
        return S.staff_space(self.scene, pent, x)

    # ---- boxes of heads
    def assign_boxes(self):
        T, R = self.T, self.R
        recs = [(r, False) for r in R.units] + [(r, True) for r in R.fail_units]
        # pass A: records keyed by column and unit
        for r, failure in recs:
            k = r["_k"]
            if not k or k["ci"] is None or k["hi"] is not None:
                continue
            tu = T.unit_of(int(k["ci"]), k["st"], int(k["ui"]))
            if tu is None:
                continue
            for p in r["parts"]:
                if p["label"] == "cabeza":
                    for th in tu.heads:
                        if th.box is None and th.name == p.get("name") and not th.head.again:
                            th.box, th.src = list(p["box"]), "failure" if failure else "unit"
                            break
            cat = r["categoria"]
            if cat in ("figuras-sueltas", "notas-de-adorno", "puntillos"):
                palos = [p for p in r["parts"] if p["label"] == "palo"]
                if palos and tu.key not in self.unit_palo:
                    q = max(palos, key=lambda p: p["box"][3] - p["box"][1])
                    up = (q.get("stem") or {}).get("up")
                    if up is None:
                        up = q.get("side") == "right"
                    self.unit_palo[tu.key] = (list(q["box"]), bool(up))
                for p in r["parts"]:
                    if p["label"] == "gancho" and tu.key not in self.unit_gancho:
                        self.unit_gancho[tu.key] = list(p["box"])
                if tu.key not in self.unit_dots or not self.unit_dots[tu.key]:
                    dots = [list(p["box"]) for p in r["parts"] if p["label"] == "puntillo"]
                    if dots:
                        self.unit_dots[tu.key] = dots
                if cat == "puntillos" or cat == "figuras-sueltas" or cat == "notas-de-adorno":
                    for p in r["parts"]:
                        if p["label"] == "alteracion" and p.get("name") and p.get("sign"):
                            for th in tu.heads:
                                if th.name == p["name"] and th.head.sign == p["sign"] and (th.ci, th.staff, th.ui, th.hi) not in self.alt_box:
                                    self.alt_box[(th.ci, th.staff, th.ui, th.hi)] = (list(p["box"]), p["sign"], False)
        # pass B: records keyed by grupo (b-id), for grupos and notas de adorno
        colx = self._colx()
        for r, failure in recs:
            k = r["_k"]
            if not k or k["b"] is None:
                continue
            b = int(k["b"])
            insts = [th for tu in T.units if tu.unit.grupo == b for th in tu.heads]
            parts = [p for p in r["parts"] if p["label"] == "cabeza"]
            self._assign_group(insts, parts, colx, "failure" if failure else "group")
            palos = sorted((p for p in r["parts"] if p["label"] == "palo"), key=lambda p: p["box"][0])
            if palos and b not in self.group_palos:
                self.group_palos[b] = [
                    (list(p["box"]), bool((p.get("stem") or {}).get("up", p.get("side") == "right"))) for p in palos
                ]
            # signs of a nota de adorno of a grupo
            for p in r["parts"]:
                if p["label"] == "alteracion" and p.get("name") and p.get("sign"):
                    for th in insts:
                        key = (th.ci, th.staff, th.ui, th.hi)
                        if th.name == p["name"] and th.head.sign == p["sign"] and key not in self.alt_box:
                            self.alt_box[key] = (list(p["box"]), p["sign"], False)
                            break
        # an `=` head and the head it repeats are one box
        for th in T.heads:
            if th.head.again and th.orig is not None:
                if th.box is not None and th.orig.box is None:
                    th.orig.box, th.orig.src = th.box, th.src
        # records of alteraciones
        for r, failure in recs:
            k = r["_k"]
            if not k or k["hi"] is None or r["categoria"] != "alteraciones":
                continue
            parts = [p for p in r["parts"] if p["label"] == "alteracion"]
            if parts:
                key = (int(k["ci"]), k["st"], int(k["ui"]), int(k["hi"]))
                if key not in self.alt_box:
                    self.alt_box[key] = (list(parts[0]["box"]), parts[0].get("sign"), "pequena" in r["rasgos"])
        # small flags of the signs of the adornos come from the head
        # the heads that nothing gave: estimated
        self._estimate_heads()

    def _colx(self):
        cx = defaultdict(list)
        for th in self.T.heads:
            if th.box is not None and th.src != "est":
                cx[th.ci].append(_cx(th.box))
        return {ci: _median(v) for ci, v in cx.items()}

    def _colx_est(self, colx, ci):
        if ci in colx:
            return colx[ci]
        lo = max((c for c in colx if c < ci), default=None)
        hi = min((c for c in colx if c > ci), default=None)
        if lo is not None and hi is not None:
            return colx[lo] + (colx[hi] - colx[lo]) * (ci - lo) / (hi - lo)
        if lo is not None:
            return colx[lo] + 60.0 * (ci - lo)
        if hi is not None:
            return colx[hi] - 60.0 * (hi - ci)
        return None

    def _assign_group(self, insts, parts, colx, src):
        groups = defaultdict(list)
        for th in insts:
            groups[(th.staff, th.name)].append(th)
        pgroups = defaultdict(list)
        for p in parts:
            pgroups[(p.get("staff"), p.get("name"))].append(p)
        # the names with as many heads as parts first: they say where the columns are for the others
        order = sorted(pgroups, key=lambda k: len(groups.get(k, [])) != len(pgroups[k]))
        for key in order:
            ps = sorted(pgroups[key], key=lambda p: _cx(p["box"]))
            ts = sorted(groups.get(key, []), key=lambda t: (t.ci, t.ui, t.hi))
            if not ts:
                continue
            if len(ts) == len(ps):
                pairs = list(zip(range(len(ts)), range(len(ps))))
            else:
                colx = self._colx()
                xa = [self._colx_est(colx, t.ci) for t in ts]
                pairs = _align(xa, [_cx(p["box"]) for p in ps])
            for i, j in pairs:
                th = ts[i]
                if th.box is None:
                    th.box, th.src = list(ps[j]["box"]), src

    def _estimate_heads(self):
        T = self.T
        colx = self._colx()
        for th in T.heads:
            if th.box is not None:
                continue
            if th.head.again and th.orig is not None and th.orig.box is not None:
                th.box, th.src = th.orig.box, th.orig.src
                continue
            if th.head.again and th.orig is not None:
                continue  # copied below, after the original is estimated
            self._estimate_one(th, colx)
        for th in T.heads:
            if th.box is None and th.head.again and th.orig is not None:
                th.box, th.src = th.orig.box, th.orig.src

    def _estimate_one(self, th, colx):
        small = th.unit.unit.size is not None or self.T.small.get(th.staff, False)
        w, h = (SMALL_W, SMALL_H) if small else (HEAD_W, HEAD_H)
        pent = th.unit.pent
        same_col = [_cx(t.box) for t in self.T.heads if t.ci == th.ci and t is not th and t.box is not None and t.src != "est"]
        if same_col:
            x = _median(same_col)
        else:
            x = self._colx_est(colx, th.ci)
            if x is None:
                x = self.lo + 60.0
        y = self.place_y(pent, x, th.place)
        th.box = [x - w / 2, y - h / 2, x + w / 2, y + h / 2]
        th.src = "est"

    # ---- ids
    def assign_head_ids(self):
        order = sorted((t for t in self.T.heads if not t.head.again), key=lambda t: (_cx(t.box), _cy(t.box)))
        for i, th in enumerate(order):
            th.id = f"h{i}"
        for th in self.T.heads:
            if th.head.again:
                th.id = th.orig.id if th.orig is not None else None
        # an `=` head whose original is unknown becomes a head of its own
        extra = [t for t in self.T.heads if t.head.again and t.id is None]
        for th in extra:
            th.id = f"h{len(order)}"
            order.append(th)
        self.head_list = order

    def unit_head_ids(self, tu, seen=None):
        return [t.id for t in tu.heads if t.id is not None]

    # ---- owners
    def build_owners(self):
        T = self.T
        heads_by_id = {t.id: t for t in self.head_list}
        # members: grupos and adornos of a b-id
        positions = defaultdict(list)  # b -> list of dict(ci, up, units)
        for tu in T.units:
            b = tu.unit.grupo
            if b is None:
                continue
            up = tu.unit.stem == "up"
            for pos in positions[b]:
                if pos["ci"] == tu.ci and pos["up"] == up:
                    pos["units"].append(tu)
                    break
            else:
                positions[b].append({"ci": tu.ci, "up": up, "units": [tu]})
        grupos, adornos, figuras = [], [], []
        owner = {}
        # the palos of each grupo, paired with its positions by x
        for b, plist in positions.items():
            plist.sort(key=lambda p: (p["ci"], not p["up"]))
            palos = self.group_palos.get(b, [])
            xa = []
            for pos in plist:
                hb = [t.box for tu in pos["units"] for t in tu.heads if t.box is not None]
                xa.append((max(x[2] for x in hb) - 2 if pos["up"] else min(x[0] for x in hb) + 2) if hb else None)
            if len(palos) == len(plist):
                pairs = list(zip(range(len(plist)), range(len(palos))))
            else:
                pairs = _align(xa, [_cx(p[0]) for p in palos])
            for i, j in pairs:
                plist[i]["palo"] = palos[j][0]
        members_of = {}
        for b, plist in positions.items():
            members = []
            for pos in plist:
                units = pos["units"]
                heads = []
                for tu in units:
                    for t in tu.heads:
                        if t.id not in heads:
                            heads.append(t.id)
                allh = [heads_by_id[i] for i in heads]
                palo = pos.get("palo")
                est_palo = False
                if palo is None:
                    palo = self._est_palo([t.box for t in allh], pos["up"], units[0].pent)
                    est_palo = True
                    self.est["palo"] += 1
                    self.est_log.append(f"palo grupo b{b} col {pos['ci']}")
                    pos["est_palo"] = True
                left, right = self.T.counts[id(units[0].unit)]
                fig = units[0].unit.figure
                tip = [(_cx(palo)), palo[1] if pos["up"] else palo[3]]
                members.append(
                    {
                        "palo": [round(v, 1) for v in palo],
                        "up": pos["up"],
                        "tip": [round(tip[0], 1), round(tip[1], 1)],
                        "heads": heads,
                        "left": left,
                        "right": right,
                        "figure": fig,
                        "score": 1.0,
                        **({"est": ["palo"]} if est_palo else {}),
                    }
                )
            members.sort(key=lambda m: _cx(m["palo"]))
            members_of[b] = members
        b_adorno = {b for b, plist in positions.items() if all(tu.adorno for pos in plist for tu in pos["units"])}
        self.b_scene = {}
        for b, members in members_of.items():
            boxes = []
            for m in members:
                boxes.append(m["palo"])
                boxes += [heads_by_id[i].box for i in m["heads"]]
            box = _union(boxes)
            pents = sorted({heads_by_id[i].unit.pent for m in members for i in m["heads"]})
            item = {"box": [round(v, 1) for v in box], "score": 1.0}
            if b in b_adorno:
                item.update({"kind": "grupo", "slash": any(tu.unit.size == "gr/" for pos in positions[b] for tu in pos["units"]),
                             "members": [{**m, "ganchos": BEAMS.get(m["figure"], 0)} for m in members],
                             "polys": [], "pentagrama": pents[0], "in_time": False})
                adornos.append((item, b))
            else:
                item.update({"pentagramas": pents, "members": members, "polys": []})
                grupos.append((item, b))
        # one stem across two pentagramas (heads in both, the same figure and tags in two parts of one column): one figura
        merged = {}
        cand = [tu for tu in T.units if tu.unit.grupo is None and tu.unit.figure != 1 and tu.key in self.unit_palo and not tu.adorno]
        for a in cand:
            for b in cand:
                if a.ci == b.ci and a.pent < b.pent and b.key not in merged and a.key not in merged.values():
                    ua, ub = a.unit, b.unit
                    pa, pb = self.unit_palo[a.key][0], self.unit_palo[b.key][0]
                    if ((ua.figure, ua.size, ua.dots, ua.stem) == (ub.figure, ub.size, ub.dots, ub.stem)
                            and abs(_cx(pa) - _cx(pb)) < 6 and min(pa[3], pb[3]) - max(pa[1], pb[1]) > 20):
                        merged[b.key] = a.key
        if merged:
            self.notes.append(f"{len(merged)} stem(s) across two pentagramas made one figura")
        # figuras and adornos of one unit
        for tu in T.units:
            if tu.unit.grupo is not None or tu.key in merged:
                continue
            u = tu.unit
            heads = [t.id for t in tu.heads]
            for k2, k1 in merged.items():
                if k1 == tu.key:
                    heads += [t.id for t in T.by_key[k2].heads]
            allh = [heads_by_id[i] for i in heads if i in heads_by_id]
            palo, up, est_palo = None, None, False
            if u.figure != 1:
                if tu.key in self.unit_palo:
                    palo, up = self.unit_palo[tu.key]
                    for k2, k1 in merged.items():
                        if k1 == tu.key:
                            palo = _union([palo, self.unit_palo[k2][0]])
                else:
                    up = u.stem == "up" if u.stem else (min(t.place for t in tu.heads) < 4)
                    palo = self._est_palo([t.box for t in allh], up, tu.pent)
                    est_palo = True
                    self.est["palo"] += 1
                    self.est_log.append(f"palo unit {tu.key} fig {u.figure} adorno {tu.adorno}")
            gancho = self.unit_gancho.get(tu.key)
            box = _union([t.box for t in allh] + [palo] + ([gancho] if gancho else []))
            if tu.adorno:
                item = {"box": [round(v, 1) for v in box], "kind": "figura", "slash": u.size == "gr/",
                        "members": [{"heads": heads, "palo": palo, "up": up, "ganchos": BEAMS.get(u.figure, 0), "figure": u.figure}],
                        "polys": [], "pentagrama": tu.pent, "score": 1.0, "in_time": False}
                if est_palo:
                    item["members"][0]["est"] = ["palo"]
                adornos.append((item, tu.key))
            else:
                item = {"box": [round(v, 1) for v in box], "heads": heads, "palo": palo, "up": up,
                        "ganchos": BEAMS.get(u.figure, 0), "gancho": gancho, "figure": u.figure, "subgrupo": None,
                        "palo_broken": False, "same_note": False, "pentagrama": tu.pent, "score": 1.0}
                if est_palo:
                    item["est"] = ["palo"]
                figuras.append((item, tu.key))
        grupos.sort(key=lambda t: t[0]["box"][0])
        adornos.sort(key=lambda t: t[0]["box"][0])
        figuras.sort(key=lambda t: t[0]["box"][0])
        self.scene["grupos"], self.scene["adornos"], self.scene["figuras"] = [], [], []
        for i, (item, b) in enumerate(grupos):
            item["id"] = f"g{i}"
            self.b_scene[b] = item["id"]
            self.scene["grupos"].append(item)
            for m in item["members"]:
                for hid in m["heads"]:
                    owner.setdefault(hid, ("grupo", item["id"]))
        for i, (item, b) in enumerate(adornos):
            item["id"] = f"a{i}"
            if isinstance(b, int):
                self.b_scene[b] = item["id"]
            self.scene["adornos"].append(item)
            for m in item["members"]:
                for hid in m["heads"]:
                    owner.setdefault(hid, ("adorno", item["id"]))
        for i, (item, _) in enumerate(figuras):
            item["id"] = f"f{i}"
            self.scene["figuras"].append(item)
            for hid in item["heads"]:
                owner.setdefault(hid, ("figura", item["id"]))
        self.owner = owner

    def _est_palo(self, boxes, up, pent):
        x0 = min(b[0] for b in boxes)
        x1 = max(b[2] for b in boxes)
        cys = [_cy(b) for b in boxes]
        if up:
            return [x1 - STEM_W, min(cys) - 3.5 * SP, x1, max(cys)]
        return [x0, min(cys), x0 + STEM_W, max(cys) + 3.5 * SP]

    # ---- heads of the scene
    def build_heads(self):
        heads = []
        for th in sorted(self.head_list, key=lambda t: int(t.id[1:])):
            u = th.unit.unit
            small = u.size is not None or self.T.small.get(th.staff, False)
            own = self.owner.get(th.id, ("orphan", None))
            hollow = u.figure in (1, 2) and u.grupo is None
            box = th.box
            heads.append(
                {"id": th.id, "box": [round(v, 1) for v in box], "pentagrama": th.unit.pent, "place": th.place,
                 "hollow": hollow, "small": small, "score": 1.0, "owner": own[0], "of": own[1],
                 **({"est": True} if th.src == "est" else {})}
            )
            self.prov["heads"][th.id] = {"part": th.staff, "line": th.unit.line - 1, "unit": th.ui, "head": th.hi,
                                         "src": th.src, **({"est": True} if th.src == "est" else {})}
            if th.src == "est":
                self.est["head"] += 1
        self.scene["heads"] = heads
        self.scene["orphans"] = [h["id"] for h in heads if h["owner"] == "orphan"]

    # ---- signs, dots
    def build_signs_and_dots(self):
        T = self.T
        al = []
        for th in T.heads:
            sign = th.head.sign
            if not sign or th.head.again:
                continue
            key = (th.ci, th.staff, th.ui, th.hi)
            rec = self.alt_box.get(key)
            small = th.unit.unit.size is not None or T.small.get(th.staff, False)
            est = False
            if rec is None:
                w, h = SIGN_SIZE[sign]
                cx = th.box[0] - 1.2 * SP
                cy = _cy(th.box) - (0 if sign != "b" else -0.35 * SP)
                box = [cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2]
                est = True
                self.est["alteracion"] += 1
            else:
                box, _, small_rec = rec
                small = small or bool(small_rec)
            item = {"box": [round(v, 1) for v in box], "kind": SIGN_KIND[sign], "small": bool(small), "parens": False,
                    "pentagrama": th.unit.pent, "place": th.place, "head": th.id, "score": 1.0}
            if est:
                item["est"] = True
            al.append(item)
        al.sort(key=lambda a: _cx(a["box"]))
        for i, a in enumerate(al):
            a["id"] = f"al{i}"
        self.scene["alteraciones"] = al
        # puntillos: the dots of the records, each to its nearest head; the missing ones estimated on the highest head
        pu = []
        for tu in T.units:
            d = tu.unit.dots
            if not d:
                continue
            real = list(self.unit_dots.get(tu.key, []))
            heads = [t for t in tu.heads if not t.head.again] or tu.heads
            per_head = defaultdict(list)
            for b in real:
                best = min(heads, key=lambda t: abs(_cy(t.box) - _cy(b)) + (0 if b[0] > t.box[0] else 1e6))
                per_head[best.id].append(b)
            for th in heads:
                per_head[th.id].sort(key=lambda b: b[0])
            have = {}
            for hid, bs in per_head.items():
                for order, b in enumerate(bs[:2], 1):
                    have[(hid, order)] = b
            top = max(heads, key=lambda t: t.place)
            for order in range(1, d + 1):
                got = [(hid, b) for (hid, o), b in have.items() if o == order]
                if got:
                    # every real dot of this order is a puntillo of the scene
                    for hid, b in got:
                        pu.append({"box": [round(v, 1) for v in b], "of": "nota", "head": hid, "silencio": None, "order": order,
                                   "pentagrama": tu.pent, "score": 1.0})
                else:
                    x = top.box[2] + DOT_GAP + (order - 1) * (DOT + 4) + DOT / 2
                    y = _cy(top.box) - (SP / 2 if top.place % 2 == 0 else 0)
                    box = [x - DOT / 2, y - DOT / 2, x + DOT / 2, y + DOT / 2]
                    pu.append({"box": [round(v, 1) for v in box], "of": "nota", "head": top.id, "silencio": None, "order": order,
                               "pentagrama": tu.pent, "score": 1.0, "est": True})
                    self.est["puntillo"] += 1
        pu.sort(key=lambda p: _cx(p["box"]))
        self.scene["puntillos"] = pu

    # ---- marks
    def _col_ext(self):
        ext = {}
        for th in self.T.heads:
            e = ext.setdefault(th.ci, [th.box[0], th.box[2]])
            e[0], e[1] = min(e[0], th.box[0]), max(e[1], th.box[2])
        return ext

    def _gap(self, after, before):
        gl = self.col_ext[after][1] if after >= 0 else self.lo
        gr = self.col_ext[before][0] if before is not None and before < self.T.ncols else self.hi
        if gl > gr:
            gl = gr = (gl + gr) / 2
        return gl, gr

    def _marks_list(self):
        """Each mark of the truth with the columns around it: (Mark, after, before)."""
        out = []
        ci = -1
        for line in self.ann.lines:
            if isinstance(line, Column):
                ci += 1
                continue
            before = ci + 1 if ci + 1 < self.T.ncols else None
            out.append((line, ci, before))
        return out

    def build_marks(self):
        self.col_ext = self._col_ext()
        marks = self._marks_list()
        self.marks_ = marks
        self._bars(marks)
        self._claves(marks)
        self._armaduras(marks)
        self._octavas(marks)
        self._silencios(marks)
        self._trinos()
        self._numeros()

    def _bars(self, marks):
        ocr_bars = sorted(self.ocr["bars"], key=lambda b: b["x"])
        used = set()
        bars = []
        # the left edge bar of the crop is in the scene
        bars.append({"x": round(self.lo, 1), "kind": "normal", "joined": True, "score": None, "_edge": True})
        claimed = {}
        for mk, after, before in marks:
            if mk.kind != "bar":
                continue
            gl, gr = self._gap(after, before)
            mid = (gl + gr) / 2
            cands = [(abs(b["x"] - mid), i) for i, b in enumerate(ocr_bars)
                     if i not in used and b["x"] > self.lo + 6 and gl - 15 <= b["x"] <= gr + 15]
            kind = mk.value or "normal"
            if cands:
                _, i = min(cands)
                used.add(i)
                claimed[id(mk)] = i
                bar = {"x": round(ocr_bars[i]["x"], 1), "kind": kind, "joined": True, "score": None}
            else:
                self.est["bar"] += 1
                bar = {"x": round(mid, 1), "kind": kind, "joined": True, "score": None, "est": True}
            bars.append(bar)
            self.mark_refs.append((mk.line, "bar", "bars", bar))
        for i, b in enumerate(ocr_bars):
            if i not in used:
                bars.append({"x": round(b["x"], 1), "kind": b["kind"], "joined": True, "score": None, "extra": True})
        bars.sort(key=lambda b: b["x"])
        self.unclaimed_bars = [b for b in bars if b.get("extra") and b["x"] > self.lo + 6]
        for b in bars:
            b.pop("_edge", None)
            b.pop("extra", None)
        self.scene["bars"] = bars
        # compases between consecutive bars of the crop
        comp = []
        idx = [i for i, b in enumerate(bars) if self.lo - 1 <= b["x"] <= self.hi + 1]
        for n, (a, b) in enumerate(zip(idx, idx[1:]), 1):
            comp.append({"index": n, "number": None, "x0": bars[a]["x"], "x1": bars[b]["x"], "left": a, "right": b,
                         "cont_prev": False, "cont_next": False})
        self.scene["compases"] = comp

    def _first_mark_ids(self, marks, kind):
        first = {}
        for mk, _, _ in marks:
            if mk.kind == kind and mk.staff not in first:
                first[mk.staff] = mk
        return first

    def _find_record(self, cat, staff, mk, kind_first):
        """The marks record of `mk`: by its line `m<N>`, else the ctx one (the first mark of its pentagrama)."""
        want_m = f"{cat}:{staff}:m{mk.line}"
        for r in self.R.marks:
            if r["key"] == want_m:
                return r
        if kind_first.get(mk.staff) is mk:
            for r in self.R.marks:
                if r["key"] == f"{cat}:{staff}:ctx":
                    return r
        return None

    def _clef_box_est(self, pent, kind, gl, gr):
        x = gl + 2
        w = 50.0
        ytop = S.staff_y(self.scene, pent, x, 0)
        ybot = S.staff_y(self.scene, pent, x, 4)
        if kind == "clave-de-sol":
            return [x, ytop - 1.5 * SP, x + w, ybot + 1.8 * SP]
        return [x, ytop, x + w, ybot - 1.0 * SP]

    def _claves(self, marks):
        first = self._first_mark_ids(marks, "clef")
        items = []
        for mk, after, before in marks:
            if mk.kind != "clef":
                continue
            pent = self.ctx_staff_index.get(mk.staff)
            if pent is None:
                self.notes.append(f"clef of unknown staff {mk.staff}")
                continue
            kind = "clave-de-sol" if mk.value == "treble" else "clave-de-fa"
            r = self._find_record("claves", mk.staff, mk, first)
            est = False
            if r is not None and r["parts"]:
                p = r["parts"][0]
                box = list(p["box"])
                small = "pequena" in r["rasgos"]
                if r["fields"].get("clef") and r["fields"]["clef"] != mk.value:
                    self.notes.append(f"clef record {r['key']} says {r['fields']['clef']}, truth {mk.value}")
                if p.get("est"):
                    est = True
            else:
                gl, gr = self._gap(after, before)
                box = self._clef_box_est(pent, kind, gl, gr)
                small = False
                est = True
            if mk.value not in ("treble", "bass"):
                self.notes.append(f"clef {mk.value} has no scene kind: drawn as {kind}")
            if est:
                self.est["clave"] += 1
            item = {"box": box, "kind": kind, "small": small, "pentagrama": pent, "score": 1.0}
            if est:
                item["est"] = True
            items.append(item)
            self.mark_refs.append((mk.line, "clef", "claves", item))
        items.sort(key=lambda c: _cx(c["box"]))
        for i, c in enumerate(items):
            c["id"] = f"c{i}"
            c["box"] = [round(v, 1) for v in c["box"]]
        self.scene["claves"] = items

    def _armaduras(self, marks):
        first = self._first_mark_ids(marks, "key")
        items = []
        key_now = self.ann.key
        for mk, after, before in marks:
            if mk.kind != "key":
                continue
            new = mk.value or "0"
            for staff, pent in self.ctx_staff_index.items():
                r = self._find_record("armadura", staff, mk, first)
                if new == "0":
                    kind = "becuadros"
                    old = (r or {}).get("fields", {}).get("old_key", key_now)
                    count = int(re.match(r"\d+", old or "0").group() or 0) if re.match(r"\d+", old or "0") else 0
                else:
                    kind = "sostenidos" if new.endswith("#") else "bemoles"
                    count = int(new[:-1])
                est = False
                signs = []
                if r is not None and r["parts"]:
                    box = list(next(p for p in r["parts"] if p["label"] == "armadura")["box"])
                    for p in r["parts"]:
                        if p["label"] == "signo-armadura":
                            sk = "becuadro" if p.get("natural") else ("sostenido" if kind == "sostenidos" else "bemol")
                            signs.append({"box": [round(v, 1) for v in p["box"]], "kind": sk})
                else:
                    gl, gr = self._gap(after, before)
                    x = gl + 2
                    w = max(count, 1) * 26.0 + 8
                    ytop = S.staff_y(self.scene, pent, x, 0)
                    ybot = S.staff_y(self.scene, pent, x, 4)
                    box = [x, ytop - SP, x + w, ybot + SP]
                    est = True
                    self.est["armadura"] += 1
                item = {"box": [round(v, 1) for v in box], "kind": kind, "count": count, "signs": signs, "pentagrama": pent, "score": 1.0}
                if est:
                    item["est"] = True
                items.append(item)
                self.mark_refs.append((mk.line, "key", "armaduras", item))
            key_now = new
        items.sort(key=lambda a: (_cx(a["box"]), a["pentagrama"]))
        self.scene["armaduras"] = items

    # ---- the number of an octava: the matcher sometimes took a piece of the dashed line for it
    def _first_covered_x(self, staff, st):
        """The left edge of the first column of `staff` after the start mark (None when there is none)."""
        cols = sorted({t.ci for t in self.T.heads if t.staff == staff and t.ci > st[1]})
        return self.col_ext[cols[0]][0] if cols else None

    @staticmethod
    def _octava_number_suspect(num, lin, first_x0):
        w, h = num[2] - num[0], num[3] - num[1]
        if h < 22 or w > 60 or num[2] > lin[0] + 3:
            return True
        # the number stands left of the first note that the line covers
        return first_x0 is not None and num[0] > first_x0 + 15

    def _crop_grey(self):
        if getattr(self, "_grey", None) is None:
            import cv2

            self._grey = cv2.imread(str(CROP_IMAGES / f"{self.crop}.png"), cv2.IMREAD_GRAYSCALE)
        return self._grey

    def _octava_ink(self, num, lin):
        """A number (a tall blob, with the dashes of the line on its right) and the dashes of the line, from the ink."""
        import cv2
        import numpy as np

        g = self._crop_grey()
        if g is None:
            return None
        ym = (lin[1] + lin[3]) / 2
        y0, y1 = int(max(0, ym - 60)), int(min(g.shape[0], ym + 45))
        bw = (g[y0:y1] < 128).astype(np.uint8)
        n, _, st, _ = cv2.connectedComponentsWithStats(bw, connectivity=8)
        blobs = [(st[i][0], st[i][1] + y0, st[i][0] + st[i][2], st[i][1] + y0 + st[i][3]) for i in range(1, n) if st[i][4] >= 6]
        dashes = [b for b in blobs if b[2] - b[0] <= 40 and b[3] - b[1] <= 14 and abs((b[1] + b[3]) / 2 - ym) <= 7]
        heads = [h["box"] for h in self.scene["heads"]]

        def on_head(b):
            for h in heads:
                ix = min(b[2], h[2]) - max(b[0], h[0])
                iy = min(b[3], h[3]) - max(b[1], h[1])
                if ix > 0 and iy > 0 and ix * iy > 0.4 * (b[2] - b[0]) * (b[3] - b[1]):
                    return True
            return False

        cands = []
        for b in blobs:
            w, h = b[2] - b[0], b[3] - b[1]
            if 18 <= h <= 55 and 10 <= w <= 70 and abs((b[1] + b[3]) / 2 - ym) <= 24 and b[2] <= lin[0] + 5 and not on_head(b):
                right = sorted(d for d in dashes if b[2] - 3 <= d[0] <= b[2] + 80)
                if len(right) >= 2:
                    cands.append((right[0][0] - b[2], b))
        if not cands:
            return None
        _, b = min(cands, key=lambda t: t[0])
        # a number of two digits: tall blobs that touch it on either side
        changed = True
        box = list(b)
        while changed:
            changed = False
            for o in blobs:
                if o is b or not (18 <= o[3] - o[1] <= 55) or on_head(o):
                    continue
                if (0 <= o[0] - box[2] <= 8 or 0 <= box[0] - o[2] <= 8) and abs((o[1] + o[3]) / 2 - (box[1] + box[3]) / 2) <= 10:
                    nb = [min(box[0], o[0]), min(box[1], o[1]), max(box[2], o[2]), max(box[3], o[3])]
                    if nb != box:
                        box, changed = nb, True
        # the dashes of the line: the chain that starts after the number
        chain = []
        x = box[2]
        for d in sorted(dashes):
            if d[0] >= x - 3 and d[0] - x <= 40:
                chain.append(d)
                x = d[2]
        if len(chain) < 2:
            return None
        line = [chain[0][0], min(d[1] for d in chain), max(chain[-1][2], lin[2]), max(d[3] for d in chain)]
        return [float(v) for v in box], [float(v) for v in line]

    def _octavas(self, marks):
        by = defaultdict(list)  # (staff, kind) -> list of [start_mark, end_mark]
        for mk, after, before in marks:
            if mk.kind not in ("8va", "8vb", "15ma", "15mb"):
                continue
            lst = by[(mk.staff, mk.kind)]
            if mk.value == "start":
                lst.append([(mk, after, before), None])
            else:
                if lst and lst[-1][1] is None and lst[-1][0] is not None:
                    lst[-1][1] = (mk, after, before)
                else:
                    lst.append([None, (mk, after, before)])
        recs = defaultdict(list)
        for r in self.R.marks:
            if r["categoria"] == "octavas" and r["_k"]:
                m = re.match(r"(\d+(?:va|vb|ma|mb))-(\d+)-pack", r["_k"]["o"] or "")
                recs[(r["_k"]["st"], r["subgrupo"])].append((int(m.group(2)) if m else 0, r))
        items = []
        for (staff, kind), lst in by.items():
            pent = self.ctx_staff_index.get(staff)
            if pent is None:
                continue
            rs = [r for _, r in sorted(recs.get((staff, kind), []), key=lambda t: t[0])]
            for idx, (st, en) in enumerate(lst):
                r = rs[idx] if idx < len(rs) and len(rs) == len(lst) else None
                has_start, has_end = st is not None, en is not None
                est = []
                if r is not None:
                    num = next((p["box"] for p in r["parts"] if p["label"] == "octava-numero"), None)
                    lin = next((p["box"] for p in r["parts"] if p["label"] == "octava-linea"), None)
                    f = r["fields"]
                    if (f.get("has_start"), f.get("has_end")) != (has_start, has_end):
                        self.notes.append(f"octava record {r['key']} has_start/has_end {f.get('has_start')}/{f.get('has_end')} vs truth {has_start}/{has_end}")
                    if lin is None:
                        r = None
                if r is not None:
                    if has_start and num is not None:
                        first = self._first_covered_x(staff, st)
                        if self._octava_number_suspect(num, lin, first):
                            fixed = self._octava_ink(num, lin)
                            if fixed is not None:
                                self.notes.append(f"octava number of {r['key']} moved by the ink ({[round(v) for v in num]} -> {[round(v) for v in fixed[0]]})")
                                num, lin = fixed
                                self.octava_fixed += 1
                            else:
                                self.notes.append(f"octava number of {r['key']} looks wrong and the ink did not give another")
                                self.octava_unfixed += 1
                    x0 = (num[0] if (num and has_start) else lin[0])
                    x1 = lin[2]
                    ym = (lin[1] + lin[3]) / 2
                else:
                    # estimated: from the column after the start to the column before the end
                    cols_s = sorted({t.ci for t in self.T.heads if t.staff == staff})
                    a = st[1] + 1 if st else None
                    z = en[1] if en else None
                    cs = [c for c in cols_s if (a is None or c >= a) and (z is None or c <= z)]
                    if cs:
                        x0 = self.col_ext[cs[0]][0] if has_start else self.lo
                        x1 = self.col_ext[cs[-1]][1] + 2 if has_end else self.hi
                    else:
                        gl, gr = self._gap((st or en)[1], (st or en)[2])
                        x0, x1 = gl, gr
                    above = kind in ("8va", "15ma")
                    ym = S.staff_y(self.scene, pent, x0, 0) - 3 * SP if above else S.staff_y(self.scene, pent, x0, 4) + 3 * SP
                    num = [x0, ym - 18, x0 + 24, ym + 18] if has_start else None
                    lin = [x0 + (26 if has_start else 0), ym - 4, x1, ym + 4]
                    est = ["numero", "linea"]
                    self.est["octava"] += 1
                oct_item = ({"kind": kind, "numero": [round(v, 1) for v in num] if num else None, "linea": [round(v, 1) for v in lin],
                              "line": [[round(lin[0], 1), round(ym, 1)], [round(lin[2], 1), round(ym, 1)]],
                              "x0": round(x0, 1), "x1": round(x1, 1), "has_start": has_start, "has_end": has_end,
                              "hook": False, "pentagrama": pent, "side": "above" if kind in ("8va", "15ma") else "below", "score": 1.0,
                              **({"est": est} if est else {})})
                items.append(oct_item)
                for m3 in (st, en):
                    if m3 is not None:
                        self.mark_refs.append((m3[0].line, "octava", "octavas", oct_item))
        items.sort(key=lambda o: o["x0"])
        self.scene["octavas"] = items

    def _silencios(self, marks):
        items = []
        puntillos = []
        for lab in self.R.labels:
            kind = lab.get("label")
            if kind not in S.SILENCIO_KINDS:
                continue
            m = re.match(r"silencios:(\w+):", lab["key"])
            pent = self.ctx_staff_index.get(m.group(1)) if m else None
            if pent is None:
                continue
            box = [float(v) for v in lab["box"]]
            pun = None
            est = []
            if (lab.get("sol") or {}).get("puntillo"):
                pun = [box[2] + 4, _cy(box) - 4 - 6, box[2] + 4 + 12, _cy(box) + 4 - 6 + 4]
                est = ["puntillo"]
                self.est["silencio-puntillo"] += 1
            items.append({"box": box, "kind": kind, "puntillo": pun, "pentagrama": pent, "score": 1.0, **({"est": est} if est else {})})
        # a `rest` line with no labelled silencio in its gap: one estimated, in the first pentagrama
        for mk, after, before in marks:
            if mk.kind != "rest":
                continue
            gl, gr = self._gap(after, before)
            self.mark_refs.append((mk.line, "rest", "gap", [gl, gr]))
            covered = [s for s in items if gl - 8 <= _cx(s["box"]) <= gr + 8]
            if covered:
                continue
            m = re.match(r"(\d+)(\.*)", mk.value or "4")
            fig, dots = int(m.group(1)), len(m.group(2))
            kind = FIGURE_KIND.get(fig, "negra")
            w, h = SILENCIO_SIZE[kind]
            x = (gl + gr) / 2
            if kind == "redonda-o-blanca":
                if fig == 1:
                    ytop = S.staff_y(self.scene, 0, x, 1)
                    box = [x - w / 2, ytop, x + w / 2, ytop + h]
                else:
                    yb = S.staff_y(self.scene, 0, x, 2)
                    box = [x - w / 2, yb - h, x + w / 2, yb]
            else:
                ym = S.staff_y(self.scene, 0, x, 2)
                box = [x - w / 2, ym - h / 2, x + w / 2, ym + h / 2]
            pun = None
            est = ["box"]
            if dots:
                pun = [box[2] + 4, _cy(box) - 10, box[2] + 16, _cy(box) + 2]
                est.append("puntillo")
            self.est["silencio"] += 1
            items.append({"box": box, "kind": kind, "puntillo": pun, "pentagrama": 0, "score": 1.0, "est": est})
        items.sort(key=lambda s: _cx(s["box"]))
        for i, s in enumerate(items):
            s["id"] = f"s{i}"
            s["box"] = [round(v, 1) for v in s["box"]]
            if s["puntillo"]:
                s["puntillo"] = [round(v, 1) for v in s["puntillo"]]
                puntillos.append({"box": s["puntillo"], "of": "silencio", "head": None, "silencio": s["id"], "order": 1,
                                  "pentagrama": s["pentagrama"], "score": 1.0, **({"est": True} if s.get("est") else {})})
        self.scene["silencios"] = items
        self.scene["puntillos"] = sorted(self.scene["puntillos"] + puntillos, key=lambda p: _cx(p["box"]))

    def _trinos(self):
        T = self.T
        # the zzend marks by pentagrama, in order, with the last column before them
        zz = defaultdict(list)
        for mk, after, before in self.marks_:
            if mk.kind == "zzend":
                zz[mk.staff].append(after)
        items = []
        adj = 0
        for tu in T.units:
            tr = tu.unit.trill
            if not tr:
                continue
            word, sign = tr
            top = max(tu.heads, key=lambda t: t.place)
            rec = None
            for r in self.R.units:
                k = r["_k"]
                if k and r["categoria"] == "otros" and k["ci"] is not None and (int(k["ci"]), k["st"], int(k["ui"])) == tu.key and k["hi"] is None:
                    rec = r
                    break
            est = False
            if rec is not None and rec["parts"]:
                p = rec["parts"][0]
                box = list(p["box"])
                est = bool(p.get("est"))
            else:
                est = True
                x0 = top.box[0] - 12
                ytop = S.staff_y(self.scene, tu.pent, x0, 0)
                y1 = min(top.box[1], ytop) - 12
                box = [x0, y1 - 40, x0 + 90, y1]
            if est:
                self.est["trino"] += 1
            kind = TRILL_KIND[word]
            wave = None
            if kind != "tr":
                w = box[2] - box[0]
                x0w = box[0] + (30.0 if (kind == "tr-zigzag" and w > 60) else 0.0)
                x1w = box[2]
                if kind == "tr-zigzag":
                    ends = [a for a in zz.get(tu.staff, []) if a >= tu.ci]
                    nxt = [t.ci for t in T.units if t.unit.trill and t.staff == tu.staff and t.ci > tu.ci]
                    end_ci = None
                    if ends and (not nxt or ends[0] < min(nxt)):
                        end_ci = ends[0]
                    if end_ci is not None and end_ci in self.col_ext:
                        need = self.col_ext[end_ci][1] + 4
                        if x1w < need:
                            x1w, adj = need, adj + 1
                    elif tu.ci + 1 in self.col_ext:
                        cap = self.col_ext[tu.ci + 1][1] - 1
                        if x1w > cap:
                            x1w, adj = cap, adj + 1
                    if tu.ci in self.col_ext:
                        x1w = max(x1w, self.col_ext[tu.ci][1])
                wave = [x0w, box[1], max(x0w + 1, x1w), box[3]]
                if wave[2] > box[2]:
                    box = [box[0], box[1], wave[2], box[3]]
            alt = None
            if sign:
                kk = {"#": "#", "b": "b", "n": "n", "x": "x", "bb": "bb"}[sign]
                ax = box[0] - 14
                alt = {"box": [ax - 8, box[1] - 4, ax + 8, box[1] + 24], "kind": SIGN_KIND[kk]}
                self.est["trino-alteracion"] += 1
            items.append({"box": [round(v, 1) for v in box], "kind": kind, "wave": [round(v, 1) for v in wave] if wave else None,
                          "head": top.id, "alteracion": alt, "pentagrama": tu.pent, "score": 1.0, **({"est": True} if est else {})})
        if adj:
            self.notes.append(f"{adj} trino wave end(s) moved to agree with the zzend marks")
        items.sort(key=lambda t: _cx(t["box"]))
        self.scene["trinos"] = items

    def _numeros(self):
        T = self.T
        by_t = defaultdict(list)
        for tu in T.units:
            if tu.unit.number is not None:
                by_t[tu.unit.number[0]].append(tu)
        items = []
        for tid, tus in by_t.items():
            n = tus[0].unit.number[1]
            rec = None
            for r in self.R.units:
                k = r["_k"]
                if k and k["t"] is not None and int(k["t"]) == tid and r["categoria"] == "otros":
                    rec = r
                    break
            heads = [t for tu in tus for t in tu.heads]
            pent = min(tu.pent for tu in tus)
            est = False
            if rec is not None and rec["parts"]:
                p = rec["parts"][0]
                box = list(p["box"])
                est = bool(p.get("est"))
            else:
                est = True
                x = sum(_cx(t.box) for t in heads) / len(heads)
                ytop = min(min(t.box[1] for t in heads), S.staff_y(self.scene, pent, x, 0)) - 2.5 * SP
                box = [x - 12, ytop - 28, x + 12, ytop]
            if est:
                self.est["numero"] += 1
            bs = Counter(tu.unit.grupo for tu in tus if tu.unit.grupo is not None)
            grupo = self.b_scene.get(bs.most_common(1)[0][0]) if bs else None
            items.append({"box": [round(v, 1) for v in box], "n": int(n), "bracket": None, "grupo": grupo, "pentagrama": pent,
                          "score": 1.0, **({"est": True} if est else {})})
        items.sort(key=lambda t: _cx(t["box"]))
        self.scene["numeros"] = items

    # ---- the scene
    def build(self) -> dict:
        row = self.row
        self.scene = {
            "version": VERSION,
            "image": {"kind": "crop", "id": self.crop, "pdf": row["pdf"], "page": row["page"], "linea": row["linea"],
                      "size": [self.W, self.H], "origin": [0, 0], "zoom": None, "space": int(SP), "box_pt": row.get("box_pt"),
                      "crop": self.crop, "shift": [0, 0]},
        }
        self.build_staffs()
        self.assign_boxes()
        self.assign_head_ids()
        self.build_owners()
        self.build_heads()
        self.build_signs_and_dots()
        self.build_marks()
        self.scene["dropped"] = []
        self.scene["params"] = {"perfect": VERSION}
        self.scene["timing"] = {}
        # every box inside the image
        self._clamp_all()
        marks = []
        for line, kind, lst, obj in self.mark_refs:
            if lst == "gap":
                marks.append({"line": line, "kind": kind, "gap": [round(obj[0], 1), round(obj[1], 1)]})
                continue
            idx = next((i for i, o in enumerate(self.scene[lst]) if o is obj), None)
            marks.append({"line": line, "kind": kind, "list": lst, "index": idx})
        self.prov["marks"] = marks
        est_heads = sum(1 for h in self.scene["heads"] if h.get("est"))
        complete = not any(self.est.values())
        self.scene["perfect"] = {
            "version": VERSION,
            "crop": self.crop,
            "complete": complete,
            "est": dict(self.est),
            "heads_est": est_heads,
            "heads": len(self.scene["heads"]),
            "heads_src": dict(Counter(v["src"] for v in self.prov["heads"].values())),
            "unclaimed_bars": len(self.unclaimed_bars),
            "notes": self.notes,
            "head_truth": self.prov["heads"],
            "marks": self.prov["marks"],
            "ties": sum(1 for t in self.T.heads if t.head.tie),
            "octava_number_fixed": self.octava_fixed,
            "octava_number_unfixed": self.octava_unfixed,
        }
        return self.scene

    def _clamp_all(self):
        W, H = self.W, self.H

        def fix(o):
            if isinstance(o, dict):
                for k, v in o.items():
                    if k in ("box", "palo", "wave", "linea", "numero", "bracket", "puntillo", "gancho") and isinstance(v, list) and len(v) == 4 and all(isinstance(t, (int, float)) for t in v):
                        o[k] = _clamp_box(v, W, H)
                    else:
                        fix(v)
            elif isinstance(o, list):
                for v in o:
                    fix(v)

        for key in ("heads", "grupos", "figuras", "adornos", "silencios", "alteraciones", "puntillos", "numeros", "claves", "armaduras", "octavas", "trinos"):
            fix(self.scene[key])


# ------------------------------------------------------------------ public


def allowed(crop_id: str) -> str:
    sp = split_of(crop_id)
    if sp not in ALLOWED:
        raise PermissionError(f"{crop_id}: split {sp!r} is not val or train")
    if not (MATCH / "units" / f"{crop_id}.json").exists():
        raise PermissionError(f"{crop_id}: no match record")
    return sp


def perfect_scene(crop_id: str) -> dict:
    """The perfect scene of a crop of granular val or train (a dict in the contract's format; `"perfect"` holds the provenance)."""
    allowed(crop_id)
    b = Builder(crop_id)
    scene = b.build()
    scene["perfect"]["split"] = split_of(crop_id)
    return scene


# ------------------------------------------------------------------ the self-test


def clef_names(scene: dict, ctx_clefs: list[str]) -> dict:
    """Heads of the scene -> names with the ctx clefs, then the scene's claves in x order (a trivial mapping)."""
    clefs = defaultdict(list)
    for c in scene["claves"]:
        clefs[c["pentagrama"]].append((_cx(c["box"]), "treble" if c["kind"] == "clave-de-sol" else "bass"))
    out = defaultdict(list)
    for h in scene["heads"]:
        p = h["pentagrama"]
        clef = ctx_clefs[p]
        x = _cx(h["box"])
        for cx, k in sorted(clefs[p]):
            if cx < x:
                clef = k
        letter, octave = BOTTOM_LINE[clef]
        step = octave * 7 + LETTERS.index(letter) + h["place"]
        out[p].append(f"{LETTERS[step % 7]}{step // 7}")
    return {p: sorted(v) for p, v in out.items()}


def selftest(scene: dict, crop_id: str) -> list[str]:
    """Faults of the trivial mapping against the truth's heads (count and names by pentagrama); empty = pass."""
    ann = parse((ANN / f"{crop_id}.ann").read_text())
    ctx = [s.clef for s in ann.staves]
    got = clef_names(scene, ctx)
    want = defaultdict(list)
    for ph in placed_heads(ann):
        if not ph.head.again:
            want[ann.staff_names.index(ph.staff)].append(ph.head.name)
    want = {p: sorted(v) for p, v in want.items()}
    errs = []
    for p in sorted(set(got) | set(want)):
        if got.get(p, []) != want.get(p, []):
            errs.append(f"pentagrama {p}: scene {len(got.get(p, []))} heads, truth {len(want.get(p, []))}")
    return errs


# ------------------------------------------------------------------ CLI


def run(split: str, crops: list[str] | None, write: bool = True, out_dir: Path = OUT) -> dict:
    ids = crops or crops_of(split)
    out_dir.mkdir(parents=True, exist_ok=True)
    stats = {"crops": 0, "complete": 0, "heads": 0, "heads_est": 0, "est": Counter(), "failed": {}, "check_errors": {}, "selftest_pass": 0, "selftest_fail": {}}
    stats_notes = Counter()
    for cid in ids:
        try:
            scene = perfect_scene(cid)
        except Exception as e:  # noqa: BLE001
            stats["failed"][cid] = f"{type(e).__name__}: {e}\n{traceback.format_exc(limit=3)}"
            continue
        stats["crops"] += 1
        errs = S.check_scene(scene)
        if errs:
            stats["check_errors"][cid] = errs[:5]
        st = selftest(scene, cid)
        if st:
            stats["selftest_fail"][cid] = st
        else:
            stats["selftest_pass"] += 1
        p = scene["perfect"]
        stats["complete"] += int(p["complete"])
        stats["heads"] += p["heads"]
        stats["heads_est"] += p["heads_est"]
        stats["est"].update(p["est"])
        for n in p["notes"]:
            stats_notes[re.sub(r"[\d.]+", "N", n)[:80]] += 1
        stats.setdefault("crops_with_est_head", 0)
        stats["crops_with_est_head"] += int(p["heads_est"] > 0)
        if write:
            (out_dir / f"{cid}.scene.json").write_text(json.dumps(scene))
    stats["notes"] = dict(stats_notes)
    return stats


def report(split: str, st: dict) -> str:
    n = st["crops"]
    lines = [f"== {split}: {n} crops written, {len(st['failed'])} failed"]
    lines.append(f"complete crops (no estimated box): {st['complete']} / {n}")
    lines.append(f"crops with an estimated head: {st.get('crops_with_est_head', 0)}")
    lines.append(f"estimated heads / heads: {st['heads_est']} / {st['heads']} ({100.0 * st['heads_est'] / max(1, st['heads']):.1f} %)")
    lines.append("estimated boxes by kind: " + ", ".join(f"{k} {v}" for k, v in sorted(st["est"].items())))
    lines.append(f"check_scene: {len(st['check_errors'])} crops with errors")
    lines.append(f"self-test (heads -> names with the ctx clefs): {st['selftest_pass']} / {n} crops pass")
    for cid, e in list(st["check_errors"].items())[:8]:
        lines.append(f"  check {cid}: {e}")
    for cid, e in list(st["selftest_fail"].items())[:8]:
        lines.append(f"  selftest {cid}: {e}")
    for cid, e in list(st["failed"].items())[:8]:
        lines.append(f"  FAILED {cid}: {e.splitlines()[0]}")
    for k, v in st["notes"].items():
        lines.append(f"  note x{v}: {k}")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--split", required=True, choices=ALLOWED)
    ap.add_argument("--crops", default=None, help="comma separated crop ids (a few crops of the split)")
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    ids = a.crops.split(",") if a.crops else None
    if ids:
        for c in ids:
            sp = split_of(c)
            if sp != a.split:
                print(f"{c}: split is {sp!r}, not {a.split}", file=sys.stderr)
                return 2
    st = run(a.split, ids, out_dir=Path(a.out) if a.out else OUT)
    print(report(a.split, st))
    (Path(a.out) if a.out else OUT).joinpath(f"_stats-{a.split}.json").write_text(json.dumps(st, indent=1, default=lambda o: dict(o)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
