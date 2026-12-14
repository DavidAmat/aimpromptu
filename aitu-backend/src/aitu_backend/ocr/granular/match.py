# Copied from aitu-backend/ocr/lab/granular/match.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""Phase 3B.1.3 (part 1): pair every truth element attached to notes with the OCR detections that hold it.

The label of an element (figure, sign, number, trill) comes from the truth ``.ann``; the OCR of today (``lab/ocrview/build.py::one``, JSON per
crop) gives only where. The rules: ``dataset/granular/README.md`` sections 2 to 4 and 6.

Categories built here: ``figuras-sueltas``, ``grupos``, ``alteraciones``, ``puntillos``, ``notas-de-adorno`` and the trinos and the tuplet numbers (as ``texto``) of
``otros``. (``marks.py`` builds claves, armadura, octavas and the silencio candidates.)

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m aitu_backend.ocr.granular.match [--split dev|train] [--only SUBSTR]

Output: ``/mnt/ssd2/aimpromptu/ocr/granular/match/units/<crop>.json`` (the list of records of README section 6) and
``.../match/failures-units.jsonl`` (rewritten on a full run, appended with ``--only``).

Choices where the README was not exact (see also the report of the run):

- truth head <-> OCR head: by (pentagrama, place) and left to right order; the order-preserving assignment of each (pentagrama, place) key is
  made by a dynamic program against the x of the truth column (estimated from the keys that agree in count), so one missing or extra
  detection does not shift the rest of the key;
- a head with ``=`` is the head written earlier in the same part and column (same OCR head, second stem); two units that share one pitch
  and have one OCR head share it;
- ``sm`` units are figuras-sueltas / grupos like normal ones; only ``gr`` and ``gr/`` go to notas-de-adorno;
- rasgos are filtered by ``categories.yaml`` (``pequena`` exists only for alteraciones);
- boxes: heads from the OCR box, the ONE beam box of a grupo (``linea-gruesa``, with ``polys``: its bars and stubs as shapes, ``grupos.py``; was per pair of
  stems) and ganchos are approximate from the stem tips and the truth counts (``tiles.py`` measures the final ones), signs and dots about one
  staff space around their point;
- palos (2026-12-09): every unit of figure 2 or shorter gets its palo from ``palos.py`` (``Ctx._solve_palos``: the raw ink, one unbroken run, the
  direction of the truth); the OCR's stems only say which heads they hold and about where. ``"ocr": null, "ocr_stem": index or null`` and
  ``"stem": {x, up, tip, y_head, box, end}``: the box is final, ``tiles.py`` never moves it. A unit with no clean palo is a failure
  ``palo-<reason>`` (``palos.REASONS``), never a silent omission.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from aitu_backend.ocr.core.annotation import parse, resolve
from aitu_backend.ocr.core.annotation.model import BEAMS, Annotation, Column, Mark, Unit
from aitu_backend.ocr.core.annotation.normal import grupo_positions
from aitu_backend.ocr.core.annotation.places import placed_heads
from aitu_backend.ocr.core.annotation.write import unit_text

OCR = Path(__file__).resolve().parents[2]
SAMPLES = OCR / "dataset" / "samples"
ROOT = Path("/mnt/ssd2/aimpromptu/ocr/granular")
CROPS = Path("/mnt/ssd2/aimpromptu/ocr/crops/dataset")
OCR_DIRS = (ROOT / "ocr", Path("/mnt/ssd2/aimpromptu/ocr/runs/ocrview/crops"))
OUT_UNITS = ROOT / "match" / "units"
OUT_FAIL = ROOT / "match" / "failures-units.jsonl"


def set_out_root(path) -> None:
    """Write (``match/units``, ``match/failures-units.jsonl``) under another folder than the live one (``--out-root``); the inputs stay the live ones."""
    global OUT_UNITS, OUT_FAIL
    OUT_UNITS = Path(path) / "match" / "units"
    OUT_FAIL = Path(path) / "match" / "failures-units.jsonl"


SP = 24.0
GATE = 2.0 * SP  # a head may sit this far (px) from the x estimated for its truth column
SKIP = 2.5 * SP  # cost of leaving a head unmatched in the alignment
SIGN_DX = (0.3 * SP, 4.2 * SP)
SIGN_DY = 0.8 * SP
SIGN_BIAS = {"b": 13.0, "bb": 8.0}  # the centre of a flat's box stands this many px above its head
DOT_DX = (0.45 * SP, 2.2 * SP)
DOT_DY = 0.75 * SP

SIGN_SUBGRUPO = {"#": "sostenido", "b": "bemol", "n": "becuadro", "x": "doble-sostenido", "bb": "doble-bemol"}
FIGURE_SUBGRUPO = {1: "redonda", 2: "blanca", 4: "negra", 8: "corchea", 16: "semicorchea", 32: "fusa-o-semifusa", 64: "fusa-o-semifusa"}
CAT_ORDER = ("figuras-sueltas", "grupos", "alteraciones", "puntillos", "notas-de-adorno", "otros")


# ------------------------------------------------------------------------------------------------ subgrupos


def figura_subgrupo(unit: Unit, misma_nota: bool = False) -> str:
    """The subgrupo of a figura suelta: the same pitch in two units of one column and pentagrama, else a chord, else its figure."""
    if misma_nota:
        return "misma-nota-dos-lados"
    if len(unit.heads) >= 2:
        return "acorde"
    return FIGURE_SUBGRUPO[unit.figure]


def grupo_subgrupo(units: list[Unit]) -> str:
    """The subgrupo of a grupo from the figures of its members (one member = one stem, a chord counts once)."""
    figs = [u.figure for u in units]
    n = len(figs)
    if any(f in (1, 2, 4) for f in figs):
        return "otros"
    if all(f == 8 for f in figs):
        return "2-corcheas" if n == 2 else "3-corcheas" if n == 3 else "mas-de-3-corcheas"
    if all(f == 16 for f in figs):
        return "2-semicorcheas" if n == 2 else "3-semicorcheas" if n == 3 else "mas-de-3-semicorcheas"
    s = set(figs)
    if s == {8, 16}:
        return "corchea-y-semicorchea" if n == 2 else "corcheas-y-semicorcheas"
    if s <= {16, 32, 64} and (32 in s or 64 in s):
        return "fusas-y-semifusas"
    return "otros"


# ------------------------------------------------------------------------------------------------ loading


def load_ocr(cid: str) -> dict | None:
    """The OCR JSON of a crop: ``granular/ocr`` first, then the viewer's ``runs/ocrview/crops``."""
    for d in OCR_DIRS:
        p = d / f"{cid}.json"
        if p.is_file():
            return json.loads(p.read_text())
    return None


def split_of() -> dict[str, str]:
    return {r["crop"]: r["split"] for r in csv.DictReader(open(SAMPLES / "splits-3.1.csv"))}


@dataclass
class TH:
    """One truth head with a place (the `=` ones are linked to the head they repeat)."""

    id: int
    ci: int
    staff: str
    ui: int
    hi: int
    place: int
    name: str
    sign: str | None
    again: bool
    unit: Unit
    base: int | None = None  # for an `=` head: the id of the head it repeats
    ocr: int | None = None  # the OCR head index


@dataclass
class TU:
    ci: int
    staff: str
    ui: int
    unit: Unit  # resolved (counts)
    text: str  # the unit as written
    heads: list[TH] = field(default_factory=list)
    stem: tuple[int | None, str] | None = None  # (stem index, reason) once looked up: an OCR stem, or one found on the ink
    stem_ocr: tuple[int | None, str] | None = None  # the OCR's own answer


@dataclass
class Truth:
    ann: Annotation
    names: list[str]
    small: dict[str, bool]
    units: list[TU]
    heads: list[TH]
    bars: list[int]  # number of columns before each bar mark
    positions: dict[int, list]  # grupo id -> positions (normal.grupo_positions)
    ncol: int
    est_col: dict = field(default_factory=dict)  # truth column -> x estimate (px) of its heads in the crop, None when unknown (set by align_heads)


def load_truth(cid: str) -> Truth | None:
    p = SAMPLES / "ann" / f"{cid}.ann"
    if not p.is_file():
        return None
    return truth_from_text(p.read_text())


def truth_from_text(text: str) -> Truth:
    orig = parse(text)
    orig = orig[0] if isinstance(orig, tuple) else orig
    ann = resolve(orig)
    names = [s.name for s in ann.staves]
    small = {s.name: s.small for s in ann.staves}
    units, heads, bars = [], [], []
    ph_of: dict[tuple[int, str, int, int], object] = {}
    for ph in placed_heads(ann):
        ph_of[(ph.column, ph.staff, ph.unit_index, ph.unit.heads.index(ph.head))] = ph
    ci = -1
    for line, oline in zip(ann.lines, orig.lines):
        if not isinstance(line, Column):
            if isinstance(line, Mark) and line.kind == "bar":
                bars.append(ci + 1)
            continue
        ci += 1
        for staff, us in line.parts.items():
            for ui, u in enumerate(us):
                tu = TU(ci, staff, ui, u, unit_text(oline.parts[staff][ui]))
                for hi, h in enumerate(u.heads):
                    ph = ph_of[(ci, staff, ui, hi)]
                    th = TH(len(heads), ci, staff, ui, hi, ph.place if ph.place is not None else 999, h.name, h.sign, h.again, u)
                    heads.append(th)
                    tu.heads.append(th)
                units.append(tu)
    # `=`: the head of the same part and column with the same name
    for th in heads:
        if th.again:
            for o in heads:
                if o.ci == th.ci and o.staff == th.staff and not o.again and o.name == th.name:
                    th.base = o.id
                    break
    return Truth(ann, names, small, units, heads, bars, grupo_positions(ann), ci + 1)


# ------------------------------------------------------------------------------------------------ heads: truth <-> OCR


def _dp(est: list[float | None], xs: list[float]) -> list[tuple[int, int]]:
    """Order-preserving matching of truth heads (their column's x estimate) to OCR heads (x), minimal total |dx|, skips cost SKIP."""
    n, m = len(est), len(xs)
    INF = 1e18
    D = [[0.0] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1):
        for j in range(m + 1):
            if i == 0 and j == 0:
                continue
            best = INF
            if i > 0:
                best = min(best, D[i - 1][j] + SKIP)
            if j > 0:
                best = min(best, D[i][j - 1] + SKIP)
            if i > 0 and j > 0:
                e = est[i - 1]
                c = 0.0 if e is None else abs(xs[j - 1] - e)
                if c <= GATE:
                    best = min(best, D[i - 1][j - 1] + c)
            D[i][j] = best
    out, i, j = [], n, m
    while i > 0 and j > 0:
        e = est[i - 1]
        c = 0.0 if e is None else abs(xs[j - 1] - e)
        if c <= GATE and D[i][j] == D[i - 1][j - 1] + c:
            out.append((i - 1, j - 1))
            i, j = i - 1, j - 1
        elif D[i][j] == D[i - 1][j] + SKIP:
            i -= 1
        else:
            j -= 1
    return out[::-1]


def align_heads(truth: Truth, ocr: dict) -> None:
    """Set ``TH.ocr`` for every truth head that has a detection with the same (pentagrama, place)."""
    oh = ocr.get("heads", [])
    tk: dict[tuple, list[TH]] = defaultdict(list)
    ok: dict[tuple, list[int]] = defaultdict(list)
    for th in truth.heads:
        if not th.again and th.place != 999:
            tk[(th.staff, th.place)].append(th)
    for j, h in enumerate(oh):
        ok[(h["staff"], h["place"])].append(j)
    for k in ok:
        ok[k].sort(key=lambda j: oh[j]["x"])
    for k in tk:
        tk[k].sort(key=lambda t: (t.ci, t.ui))
    # pass 1: keys with equal counts give the x of each truth column
    colx: dict[int, list[float]] = defaultdict(list)
    for k, ts in tk.items():
        js = ok.get(k, [])
        if len(ts) == len(js):
            for t, j in zip(ts, js):
                colx[t.ci].append(oh[j]["x"])
    known = {c: sorted(v)[len(v) // 2] for c, v in colx.items()}
    est_col: dict[int, float | None] = {}
    kc = sorted(known)
    for c in range(truth.ncol):
        if c in known:
            est_col[c] = known[c]
        elif kc:
            lo = [k for k in kc if k < c]
            hi = [k for k in kc if k > c]
            if lo and hi:
                a, b = lo[-1], hi[0]
                est_col[c] = known[a] + (known[b] - known[a]) * (c - a) / (b - a)
            else:
                est_col[c] = known[lo[-1]] if lo else known[hi[0]]
        else:
            est_col[c] = None
    truth.est_col = est_col
    for k, ts in tk.items():
        js = ok.get(k, [])
        if not js:
            continue
        for a, b in _dp([est_col[t.ci] for t in ts], [oh[j]["x"] for j in js]):
            ts[a].ocr = js[b]
    # `=` heads and shared pitch: a head with no detection of its own takes the one of the same column, pentagrama and place
    for th in truth.heads:
        if th.again and th.base is not None:
            th.ocr = truth.heads[th.base].ocr
    for k, ts in tk.items():
        for t in ts:
            if t.ocr is None:
                for o in ts:
                    if o is not t and o.ci == t.ci and o.ocr is not None:
                        t.ocr = o.ocr
                        break


# ------------------------------------------------------------------------------------------------ signs, dots, stems


def assign_signs(truth: Truth, ocr: dict) -> dict[int, int]:
    """truth head id -> OCR sign index (greedy by cost; one sign per head, one head per sign)."""
    oh, os_ = ocr.get("heads", []), ocr.get("signs", [])
    cand = []
    for th in truth.heads:
        if th.sign is None or th.again or th.ocr is None:
            continue
        h = oh[th.ocr]
        for si, s in enumerate(os_):
            dx = h["x"] - s["x"]
            dy = abs(h["y"] - s["y"] - SIGN_BIAS.get(s["text"], 0.0))
            if SIGN_DX[0] <= dx <= SIGN_DX[1] and dy <= SIGN_DY:
                cost = dy / SP + 0.12 * max(dx - 38.0, 0.0) / SP + (0.0 if s["text"] == th.sign else 1.0)
                cand.append((cost, th.id, si))
    cand.sort()
    out, used = {}, set()
    for _, ti, si in cand:
        if ti in out or si in used:
            continue
        out[ti] = si
        used.add(si)
    return out


def assign_dots(ocr: dict) -> dict[int, list[int]]:
    """OCR head index -> its dots left to right (a dot belongs to the nearest head on its left within the puntillo window)."""
    oh, od = ocr.get("heads", []), ocr.get("dots", [])
    out: dict[int, list[int]] = defaultdict(list)
    for di, d in enumerate(od):
        best, bj = None, None
        for j, h in enumerate(oh):
            dx, dy = d["x"] - h["x"], abs(d["y"] - h["y"])
            if DOT_DX[0] <= dx <= DOT_DX[1] and dy <= DOT_DY:
                c = dx / SP + 2.0 * dy / SP
                if best is None or c < best:
                    best, bj = c, j
        if bj is not None:
            out[bj].append(di)
    # a second (third) dot of the same head: further right on the same level, 0.4 to 1.5 spaces after the last one
    placed = {di for c in out.values() for di in c}
    for j in list(out):
        out[j].sort(key=lambda di: od[di]["x"])
        while True:
            last = od[out[j][-1]]
            nxt = [di for di, d in enumerate(od) if di not in placed and 0.4 * SP <= d["x"] - last["x"] <= 1.5 * SP and abs(d["y"] - last["y"]) <= 0.35 * SP]
            if not nxt:
                break
            di = min(nxt, key=lambda k: od[k]["x"])
            out[j].append(di)
            placed.add(di)
    return out


class Ctx:
    """Everything one crop needs while its records are built."""

    def __init__(self, cid: str, truth: Truth, ocr: dict):
        self.cid, self.t, self.o = cid, truth, ocr
        self.heads = ocr.get("heads", [])
        self.stems = list(ocr.get("stems", []))  # the OCR's stems, then the ones found on the ink (``ink: True``)
        self.n_ocr_stems = len(self.stems)
        self.sign_of = assign_signs(truth, ocr)
        self.dots_of = assign_dots(ocr)
        self.stems_of_head: dict[int, list[int]] = defaultdict(list)
        for si, s in enumerate(self.stems):
            for hi in s["heads"]:
                self.stems_of_head[hi].append(si)
        self.ocr_grupo_of_stem: dict[int, int] = {}
        for gi, g in enumerate(ocr.get("grupos", [])):
            for si in g["stems"]:
                self.ocr_grupo_of_stem[si] = gi
        # truth units per OCR head (to see a stem or a grupo shared with another unit)
        self.units_of_ocr_head: dict[int, set[int]] = defaultdict(set)
        for ti, tu in enumerate(truth.units):
            for th in tu.heads:
                if th.ocr is not None:
                    self.units_of_ocr_head[th.ocr].add(ti)
        self.uidx = {id(tu): i for i, tu in enumerate(truth.units)}
        self._ink = None
        self._palo_image = None
        self._palos_done = False

    def ink(self) -> np.ndarray:
        """The crop's ink (bool) with the long horizontal strokes (staff lines, ledger lines) taken out."""
        if self._ink is None:
            img = cv2.imread(str(CROPS / self.o["image"]), cv2.IMREAD_GRAYSCALE)
            b = (img < 140).astype(np.uint8)
            lines = cv2.morphologyEx(b, cv2.MORPH_OPEN, np.ones((1, 41), np.uint8))
            lines = cv2.dilate(lines, np.ones((3, 1), np.uint8))
            self._ink = (b & (1 - lines)).astype(bool)
        return self._ink

    # -- boxes
    def head_box(self, j: int) -> list[float]:
        h = self.heads[j]
        return _r([h["x"] - h["w"] / 2, h["y"] - h["h"] / 2, h["x"] + h["w"] / 2, h["y"] + h["h"] / 2])

    def sign_box(self, si: int) -> list[float]:
        s = self.o["signs"][si]
        return _r([s["x"] - 0.6 * SP, s["y"] - 1.2 * SP, s["x"] + 0.6 * SP, s["y"] + 1.2 * SP])

    def dot_box(self, di: int) -> list[float]:
        d = self.o["dots"][di]
        return _r([d["x"] - 0.4 * SP, d["y"] - 0.4 * SP, d["x"] + 0.4 * SP, d["y"] + 0.4 * SP])

    def digit_box(self, di: int) -> list[float]:
        d = self.o["digits"][di]
        return _r([d["x"] - 0.5 * SP, d["y"] - 0.6 * SP, d["x"] + 0.5 * SP, d["y"] + 0.6 * SP])

    # -- stems (``palos.py`` measures them on the raw ink; the OCR's own stems only say about where, see palos.py)
    def palo_image(self):
        if self._palo_image is None:
            from aitu_backend.ocr.granular import palos

            self._palo_image = palos.image(self.cid)
        return self._palo_image

    def find_stem(self, tu: TU) -> tuple[int | None, str]:
        """The palo of a unit: (its index in ``self.stems``, "") or (None, reason). Every palo is measured by ``palos.search_palo``."""
        if tu.stem is None:
            self._solve_palos()
        return tu.stem if tu.stem is not None else (None, "head-missing")

    def resolve_group(self, members: list[TU]) -> None:
        self._solve_palos()

    def _solve_palos(self) -> None:
        """The palos of every unit of the crop. Two units with the same palo (the same column, direction and rows) are one palo when they are
        a chord of the two hands or the same note written twice; two units of one pentagrama on one palo are an error (``stem-shared``)."""
        if self._palos_done:
            return
        self._palos_done = True
        got: list[tuple[TU, object, list[int]]] = []
        for tu in self.t.units:
            if tu.stem is not None or tu.unit.figure == 1:
                continue
            hs = list(dict.fromkeys(th.ocr for th in tu.heads if th.ocr is not None))
            if not hs:
                tu.stem = (None, "head-missing")
                continue
            p, why = self._palo(tu, hs)
            if p is None:
                tu.stem = (None, f"palo-{why}")
            else:
                got.append((tu, p, hs))
        groups: list[list] = []
        for it in got:
            for g in groups:
                if any(_same_palo(it[1], o[1]) for o in g):
                    g.append(it)
                    break
            else:
                groups.append([it])
        for g in groups:
            if any(a[0].staff == b[0].staff and not _twin(a[0], b[0]) for k, a in enumerate(g) for b in g[:k]):
                for tu, _, _ in g:
                    tu.stem = (None, "stem-shared")
                continue
            p = g[0][1]
            hs = list(dict.fromkeys(j for it in g for j in it[2]))
            ya, yb = min(it[1].box[1] for it in g), max(it[1].box[3] for it in g)
            box = [min(it[1].box[0] for it in g), ya, max(it[1].box[2] for it in g), yb]
            tip = ya if p.up else yb - 1
            osi = next((s for s in (self._ocr_stem(it[0])[0] for it in g) if s is not None), None)
            self.stems.append({"x": round(p.x, 1), "y0": ya, "y1": yb - 1, "up": p.up, "tip": tip, "heads": hs, "ink": True, "w": p.w, "side": p.side, "box": box,
                               "end": p.end, "score": round(p.score, 2), "ocr_stem": osi})
            for tu, _, _ in g:
                tu.stem = (len(self.stems) - 1, "")

    def _palo(self, tu: TU, hs: list[int]):
        from aitu_backend.ocr.granular import palos

        u = tu.unit
        si, _ = self._ocr_stem(tu)
        if u.grupo is not None:
            beam = True if u.figure >= 8 else None
        else:
            beam = False
        far = any(th.place != 999 and (th.place <= -4 or th.place >= 12) for th in tu.heads)
        other = [self.head_box(j) for j in self.units_of_ocr_head if j not in hs]  # (the truth's heads: the OCR also sees heads in a beam)
        return palos.search_palo(self.palo_image(), [self.head_box(j) for j in hs], u.stem, beam=beam, flag=u.figure >= 8 and u.grupo is None,
                                 x_hint=self.stems[si]["x"] if si is not None else None, min_sp=0.8 if beam else 0.9 if far else None, stop_heads=other)

    def _ocr_stem(self, tu: TU) -> tuple[int | None, str]:
        if tu.stem_ocr is None:
            tu.stem_ocr = self._find_stem(tu)
        return tu.stem_ocr

    def stem_part(self, si: int, label: str = "palo") -> dict:
        s = self.stems[si]
        return {"label": label, "box": [round(float(v), 1) for v in s["box"]], "ocr": None, "ocr_stem": s["ocr_stem"], "located": "ink", "side": s["side"],
                "stem": {"x": s["x"], "up": s["up"], "tip": s["tip"], "y_head": s["y1"] if s["up"] else s["y0"], "box": s["box"], "end": s["end"]}}

    def _find_stem(self, tu: TU) -> tuple[int | None, str]:
        """The OCR stem that holds the matched heads of a unit: (index, "") or (None, reason)."""
        hs = {th.ocr for th in tu.heads if th.ocr is not None}
        if not hs:
            return None, "head-missing"
        want = tu.unit.stem
        cands = {si for j in hs for si in self.stems_of_head.get(j, [])}
        if not cands:
            return None, "stem-missing"
        if want:
            right = {si for si in cands if self.stems[si]["up"] == (want == "up")}
            if not right:
                return None, "stem-direction"
            cands = right
        best = max(cands, key=lambda si: (len(hs & set(self.stems[si]["heads"])), -abs(self.stems[si]["x"] - self.heads[next(iter(hs))]["x"])))
        got = hs & set(self.stems[best]["heads"])
        if len(got) < len(hs):
            # the OCR may list fewer heads on a stem of a chord; it is a split unit only when another stem of the same direction holds the rest
            for j in hs - got:
                if any(s2 != best and self.stems[s2]["up"] == self.stems[best]["up"] for s2 in self.stems_of_head.get(j, [])):
                    return None, "stem-partial"
        # shared with another unit of the same pentagrama and the same stem side (a stem across pentagramas is one unit in each; the OCR
        # often lists on a stem the head of the voice that stands at its end, which has its own stem on the other side)
        mine = self.uidx[id(tu)]
        for j in self.stems[best]["heads"]:
            for ui in self.units_of_ocr_head.get(j, ()):
                o = self.t.units[ui]
                if ui == mine or o.staff != tu.staff or _twin(o, tu):
                    continue
                if o.unit.stem is not None and tu.unit.stem is not None and o.unit.stem != tu.unit.stem:
                    continue
                return None, "stem-shared"
        return best, ""


def _same_palo(p, q) -> bool:
    """Two palos (``palos.Palo``) on the same ink: the same direction and column, rows shared by more than half of the shorter one."""
    share = min(p.box[3], q.box[3]) - max(p.box[1], q.box[1])
    return p.up == q.up and abs(p.x - q.x) <= 4 and share > 0.5 * min(p.box[3] - p.box[1], q.box[3] - q.box[1])


def _twin(o: TU, tu: TU) -> bool:
    """The same pitch in the same column of one pentagrama (two voices on one head, or the head written again with `=`)."""
    return o.ci == tu.ci and any(h.name == g.name for h in o.heads for g in tu.heads)


def _r(b):
    return [round(float(v), 1) for v in b]


def _union(boxes: list[list[float]], pad: float = 0.0) -> list[float]:
    return _r([min(b[0] for b in boxes) - pad, min(b[1] for b in boxes) - pad, max(b[2] for b in boxes) + pad, max(b[3] for b in boxes) + pad])


# ------------------------------------------------------------------------------------------------ records


class Fail(Exception):
    def __init__(self, reason: str, detail: str = ""):
        super().__init__(reason)
        self.reason, self.detail = reason, detail


def _rasgos(cat: str, rasgos: list[str]) -> list[str]:
    from aitu_backend.ocr.granular.schema import load_categories

    allowed = load_categories()["categorias"][cat]["rasgos"]
    seen, out = set(), []
    for r in rasgos:
        if r in allowed and r not in seen:
            seen.add(r)
            out.append(r)
    return out


def _head_parts(cx: Ctx, tu: TU, label: str = "cabeza") -> list[dict]:
    parts, seen = [], set()
    for th in tu.heads:
        if th.ocr is None:
            raise Fail("head-missing", f"{tu.staff}:{th.name} place {th.place} col {th.ci}")
        if th.ocr in seen:
            continue
        seen.add(th.ocr)
        parts.append({"label": label, "box": cx.head_box(th.ocr), "ocr": ["heads", th.ocr], "name": th.name, "place": th.place, "staff": th.staff})
    return parts


def _stem_parts(cx: Ctx, tus: list[TU], label: str = "palo", need: bool = True) -> tuple[list[dict], list[int]]:
    parts, idx = [], []
    for tu in tus:
        if tu.unit.figure == 1:
            continue
        si, why = cx.find_stem(tu)
        if si is None:
            if need:
                raise Fail(why, f"{tu.staff} col {tu.ci}: {tu.text}")
            continue
        if si not in idx:
            idx.append(si)
            parts.append(cx.stem_part(si, label))
    return parts, idx


def _dot_parts(cx: Ctx, tu: TU) -> list[dict]:
    """The puntillos of a unit: per head its first `dots` OCR dots; the unit needs at least `dots` at one head."""
    n = tu.unit.dots
    chains = []
    for th in tu.heads:
        if th.ocr is not None and cx.dots_of.get(th.ocr) not in chains:
            chains.append(cx.dots_of.get(th.ocr, []))
    if not chains or max(len(c) for c in chains) < n:
        raise Fail("dot-missing", f"{tu.staff} col {tu.ci}: {tu.text}")
    parts, seen = [], set()
    for c in chains:
        if len(c) >= n:
            for di in c[:n]:
                if di not in seen:
                    seen.add(di)
                    parts.append({"label": "puntillo", "box": cx.dot_box(di), "ocr": ["dots", di]})
    return parts


def _gancho_part(cx: Ctx, tu: TU, si: int) -> dict:
    s = cx.stems[si]
    n = BEAMS.get(tu.unit.figure, 1)
    L = (1.0 + 0.5 * (n - 1)) * SP
    if s["up"]:
        box = [s["x"] - 1.5, s["tip"], s["x"] + 0.9 * SP, s["tip"] + L]
    else:
        box = [s["x"] - 1.5, s["tip"] - L, s["x"] + 0.9 * SP, s["tip"]]
    part = {"label": "gancho", "box": _r(box), "ocr": ["stems", si], "est": "at the tip of the stem, to the right"}
    part["ocr"] = None  # tiles.py measures the flag from the palo
    part["stem"] = cx.stem_part(si)["stem"]
    return part


def _sref(cx: Ctx, si: int) -> dict:
    """What the ink measure of tiles.py needs of a stem: its x, its tip, its direction, and the OCR index (None for a stem found on the ink)."""
    s = cx.stems[si]
    return {"x": round(s["x"], 1), "tip": round(s["tip"], 1), "up": bool(s["up"]), "ocr": None, "box": s["box"]}


def _palos_by_the_bar(cx: Ctx, members: list[TU]) -> None:
    """The members whose palo found no thick bar at its tip (``palo-no-beam``): the palo is taken as its ink goes (still one unbroken run), and the bar
    is proved or not by ``grupos.py`` (a straight bar through ALL the palos of the grupo)."""
    from aitu_backend.ocr.granular import palos

    for tu in members:
        if tu.stem is None or tu.stem[0] is not None or tu.stem[1] != "palo-no-beam":
            continue
        hs = list(dict.fromkeys(th.ocr for th in tu.heads if th.ocr is not None))
        other = [cx.head_box(j) for j in cx.units_of_ocr_head if j not in hs]
        p, _ = palos.search_palo(cx.palo_image(), [cx.head_box(j) for j in hs], tu.unit.stem, beam=None, min_sp=0.8, stop_heads=other)
        if p is None or any(s.get("box") and s["up"] == p.up and abs(s["x"] - p.x) <= 4 and min(s["box"][3], p.box[3]) > max(s["box"][1], p.box[1]) for s in cx.stems):
            continue
        cx.stems.append({"x": round(p.x, 1), "y0": p.box[1], "y1": p.box[3] - 1, "up": p.up, "tip": p.y_tip, "heads": hs, "ink": True, "w": p.w, "side": p.side,
                         "box": list(p.box), "end": p.end, "score": round(p.score, 2), "ocr_stem": cx._ocr_stem(tu)[0]})
        tu.stem = (len(cx.stems) - 1, "")


def _beam_parts(cx: Ctx, gid: int, members: list[TU], stems_of_pos: list[int | None], small: bool = False) -> tuple[list[dict], dict[int, list]]:
    """The ONE línea gruesa box of a grupo, measured on the ink by ``grupos.py`` as shapes (``polys``: one per bar and per stub; the red box is their
    bounding box), and the palo box of every stem, ended at the pack: ([part], {stem index: box}). Raises ``Fail`` when the ink does not show the
    líneas gruesas that the truth says, on the grupo's own palos. ``segments``: the palos at the two ends of every pair (for ``con-silencio``)."""
    from aitu_backend.ocr.granular import grupos

    pos = cx.t.positions[gid]
    ms: list = []
    idx: list[int] = []
    for p, si in zip(pos, stems_of_pos):
        us = [tu for tu in members if tu.ci == p.column and any(tu.unit is u for _, u in p.units)]
        if not us:
            continue
        if si is None:
            raise Fail("stem-missing", f"b{gid}: a member with no palo")
        st = cx.stems[si]
        hs = [cx.head_box(th.ocr) for tu in us for th in tu.heads if th.ocr is not None]
        u = us[0].unit
        left, right = u.counts if u.counts else (1, 1)
        ms.append(grupos.Member(tuple(st["box"]), bool(st["up"]), min(h[1] for h in hs) if st["up"] else max(h[3] for h in hs), left, right))
        idx.append(si)
    order = sorted(range(len(ms)), key=lambda i: ms[i].x)
    if order != list(range(len(ms))):
        raise Fail("grupo-order", f"b{gid}: the palos are not in the order of the truth")
    g = grupos.find_grupo(cx.cid, ms, small=small)
    if not g.ok:
        raise Fail("grupo-" + g.reason.split(":")[0], f"b{gid}: {g.reason}")
    segs = [{"a": _sref(cx, a), "b": _sref(cx, b)} for a, b in zip(idx, idx[1:])]
    part = {"label": "linea-gruesa", "box": [float(v) for v in g.red], "ocr": None, "located": "ink", "segments": segs,
            "polys": [{"level": b.level, "stub": b.stub, "points": [[round(x, 1), round(y, 1)] for x, y in b.poly]} for b in g.bars],
            "slope": round(g.slope, 3), "gap": g.gap, "foreign": g.foreign, **({"review": g.review} if g.review else {})}
    return [part], {si: [float(v) for v in box] for si, box in zip(idx, g.palos)}


def _staves(cx: Ctx, tus: list[TU]) -> list[str]:
    s = {tu.staff for tu in tus}
    return [n for n in cx.t.names if n in s]


def _rec(cx: Ctx, key: str, cat: str, sub: str, rasgos: list[str], tus: list[TU], parts: list[dict], fields: dict, truth_lines: list[str] | None = None) -> dict:
    return {"crop": cx.cid, "key": key, "categoria": cat, "subgrupo": sub, "rasgos": _rasgos(cat, rasgos), "match": "full", "staves": _staves(cx, tus),
            "parts": parts, "fields": fields, "truth": truth_lines if truth_lines is not None else [f"{tu.staff}: {tu.text}" for tu in tus],
            "_col": min((tu.ci for tu in tus), default=0)}


def _is_gr(u: Unit) -> bool:
    return u.size in ("gr", "gr/")


def _ledger(tus: list[TU]) -> bool:
    return any(th.place < -1 or th.place > 9 for tu in tus for th in tu.heads if th.place != 999)


def _same_pitch(tu: TU, units: list[TU]) -> bool:
    return any(o is not tu and o.ci == tu.ci and o.staff == tu.staff and {h.name for h in o.heads} & {h.name for h in tu.heads} for o in units)


def build_figura(cx: Ctx, tu: TU) -> dict:
    u = tu.unit
    parts = _head_parts(cx, tu)
    sp, idx = _stem_parts(cx, [tu])
    parts += sp
    if u.figure >= 8 and idx:
        parts.append(_gancho_part(cx, tu, idx[0]))
    if u.dots:
        parts += _dot_parts(cx, tu)
    sub = figura_subgrupo(u, _same_pitch(tu, cx.t.units))
    stem_dir = u.stem or ("up" if idx and cx.stems[idx[0]]["up"] else "dn" if idx else None)
    ras = []
    if u.dots:
        ras.append("con-puntillo")
    if stem_dir == "up" and idx:
        ras.append("palo-arriba")
    if stem_dir == "dn" and idx:
        ras.append("palo-abajo")
    if _ledger([tu]):
        ras.append("en-lineas-adicionales")
    fields = {"figure": u.figure, "dots": u.dots, "heads": [th.name for th in tu.heads], "stem": stem_dir}
    if u.size:
        fields["size"] = u.size
    if idx and cx.stems[idx[0]]["ocr_stem"] is None:
        fields["ink_stems"] = 1
    return _rec(cx, f"figuras-sueltas:{tu.staff}:c{tu.ci}u{tu.ui}", "figuras-sueltas", sub, ras, [tu], parts, fields)


def build_grupo(cx: Ctx, gid: int, members: list[TU], cat: str) -> dict:
    """`grupos` (normal units of one b<id>) or `notas-de-adorno`/grupos (the grace ones)."""
    pos = cx.t.positions[gid]
    allt = members
    # edges of the crop: counts that say the grupo goes on outside
    first, last = pos[0].units, pos[-1].units
    if any(u.counts and u.counts[0] > 0 for _, u in first) or any(u.counts and u.counts[1] > 0 for _, u in last):
        raise Fail("out-of-crop", f"b{gid} goes on outside the crop")
    parts: list[dict] = []
    stem_idx: list[int] = []
    stem_of_pos: list[int | None] = []
    cx.resolve_group(members)
    _palos_by_the_bar(cx, members)
    for p in pos:
        us = [tu for tu in members if tu.ci == p.column and any(tu.unit is u for _, u in p.units)]
        if not us:
            stem_of_pos.append(None)
            continue
        sp, idx = _stem_parts(cx, us)
        if len(idx) > 1:  # one member of a grupo has one palo (the two hands on one palo are one unit in each pentagrama)
            raise Fail("grupo-palo-off", f"b{gid}: {len(idx)} palos in column {p.column}")
        for part, si in zip(sp, idx):
            if si not in stem_idx:
                stem_idx.append(si)
                parts.append(part)
        stem_of_pos.append(idx[0] if idx else None)
    hparts: list[dict] = []
    for tu in members:
        hparts += _head_parts(cx, tu)
    # the OCR's own grupo (its joins): informative only, the record is built from the members' heads and stems
    ocr_idx = [cx.stems[si]["ocr_stem"] for si in stem_idx if cx.stems[si]["ocr_stem"] is not None]  # a palo the OCR had no stem for is in no OCR grupo
    n_ink = len(stem_idx) - len(ocr_idx)
    gs = {cx.ocr_grupo_of_stem.get(si) for si in ocr_idx}
    extra: list[int] = []
    ocr_grupo = "single"
    if n_ink and len(ocr_idx) < 2:
        ocr_grupo = "ink"
    elif len(ocr_idx) >= 2:
        if None in gs or len(gs) != 1:
            ocr_grupo = "split"
        else:
            ocr_grupo = "joined"
            g = cx.o["grupos"][next(iter(gs))]
            extra = [si for si in g["stems"] if si not in ocr_idx]
            if extra:
                ocr_grupo = "merged"
    beams, ended = _beam_parts(cx, gid, members, stem_of_pos, cat == "notas-de-adorno")
    for part, si in zip(parts, stem_idx):  # the palos of a grupo end at its pack of líneas gruesas (grupos.py)
        if si in ended:
            st = part["stem"]
            part["box"] = ended[si]
            part["stem"] = dict(st, box=ended[si], tip=ended[si][1] if st["up"] else ended[si][3])
    boxes = [p["box"] for p in hparts + parts + beams]
    gbox = _union(boxes, 0.25 * SP)
    gi = next(iter(gs)) if ocr_grupo in ("joined", "merged") else None
    gparts = [{"label": "grupo", "box": gbox, "ocr": ["grupos", gi] if gi is not None else None, "est": "union of the members' heads, stems and beams"}] + hparts + parts + beams
    # signs of grace heads
    ras: list[str] = []
    if cat == "notas-de-adorno":
        for tu in members:
            for th in tu.heads:
                if th.sign is not None and not th.again:
                    si = cx.sign_of.get(th.id)
                    if si is None:
                        raise Fail("sign-missing", f"{tu.staff} col {tu.ci}: {th.sign}{th.name}")
                    gparts.append({"label": "alteracion", "box": cx.sign_box(si), "ocr": ["signs", si], "name": th.name, "sign": th.sign})
                    ras.append("con-alteracion")
        sub = "grupos"
        rasgos = ras
    else:
        sub = grupo_subgrupo([tu.unit for tu in members_by_position(members, pos)])
        ups = {tu.unit.stem for tu in members if tu.unit.stem}
        rasgos = []
        if any(max(u.counts or (0, 0)) >= 2 or u.figure >= 16 for u in (tu.unit for tu in members)):
            rasgos.append("varias-paralelas")
        if {"up", "dn"} <= ups:
            rasgos.append("palos-arriba-y-abajo")
        if len({tu.staff for tu in members}) >= 2:
            rasgos.append("entre-manos")
        if any(th.sign for tu in members for th in tu.heads if not th.again):
            rasgos.append("con-alteracion")
        if crosses_bar(cx.t, members):
            rasgos.append("cruza-la-barra")
    figs = [p.units[0][1].figure for p in pos]
    cnts = [f"{p.units[0][1].counts[0]}/{p.units[0][1].counts[1]}" for p in pos]
    fields = {"figures": figs, "counts": cnts, "members": len(pos), "stems": ocr_idx, "ocr_grupo": ocr_grupo}
    if n_ink:
        fields["ink_stems"] = n_ink
    if extra:
        fields["ocr_extra_stems"] = extra
    key = f"{'grupos' if cat == 'grupos' else 'notas-de-adorno'}:{''.join(_staves(cx, members))}:b{gid}"
    return _rec(cx, key, cat, sub, rasgos, members, gparts, fields)


def crosses_bar(truth: Truth, members: list[TU]) -> bool:
    """A `bar` mark stands between two members of the grupo (between two of their columns)."""
    cs = [tu.ci for tu in members]
    return any(min(cs) < b <= max(cs) for b in truth.bars)


def members_by_position(members: list[TU], pos: list) -> list[TU]:
    """One TU per stem position (a chord is one member; a stem across two pentagramas is one)."""
    out = []
    for p in pos:
        for tu in members:
            if tu.ci == p.column and any(tu.unit is u for _, u in p.units):
                out.append(tu)
                break
    return out


def build_alteracion(cx: Ctx, th: TH, tu: TU) -> dict:
    if th.ocr is None:
        raise Fail("head-missing", f"{tu.staff}:{th.name} col {th.ci}")
    si = cx.sign_of.get(th.id)
    if si is None:
        raise Fail("sign-missing", f"{tu.staff} col {tu.ci}: {th.sign}{th.name}")
    s = cx.o["signs"][si]
    ras = []
    if s.get("small") or cx.heads[th.ocr].get("small"):
        ras.append("pequena")
    if tu.unit.grupo is not None:
        ras.append("dentro-de-grupo")
    if len(tu.unit.heads) >= 2:
        ras.append("en-acorde")
    parts = [{"label": "alteracion", "box": cx.sign_box(si), "ocr": ["signs", si], "name": th.name, "place": th.place, "staff": tu.staff, "sign": th.sign}]
    fields = {"sign": th.sign, "head": th.name, "ocr_text": s["text"]}
    return _rec(cx, f"alteraciones:{tu.staff}:c{tu.ci}u{tu.ui}h{th.hi}", "alteraciones", SIGN_SUBGRUPO[th.sign], ras, [tu], parts, fields,
                [f"{tu.staff}: {tu.text}"])


def build_puntillo(cx: Ctx, tu: TU) -> dict:
    for th in tu.heads:
        if th.ocr is None and not th.again:
            raise Fail("head-missing", f"{tu.staff}:{th.name} col {th.ci}")
    parts = _dot_parts(cx, tu)
    fields = {"dots": tu.unit.dots, "figure": tu.unit.figure, "heads": [th.name for th in tu.heads]}
    return _rec(cx, f"puntillos:{tu.staff}:c{tu.ci}u{tu.ui}:dots", "puntillos", "puntillo" if tu.unit.dots == 1 else "doble-puntillo", [], [tu], parts,
                fields)


def _tip_line(cx: Ctx, members: list[TU]) -> tuple[float, float, "np.poly1d | None", float]:
    """The line through the tips of the members' stems (where the beams are): (xmin, xmax, y(x), y at the middle)."""
    pts = {}
    xs = []
    for tu in members:
        for th in tu.heads:
            if th.ocr is not None:
                xs.append(cx.heads[th.ocr]["x"])
        if tu.unit.figure >= 2:
            si, _ = cx.find_stem(tu)
            if si is not None:
                pts[si] = (cx.stems[si]["x"], cx.stems[si]["tip"])
    px = sorted(pts.values())
    if len(px) >= 2 and px[-1][0] - px[0][0] > 1.0:
        f = np.poly1d(np.polyfit([p[0] for p in px], [p[1] for p in px], 1))
    elif px:
        f = np.poly1d([px[0][1]])
    else:
        f = None
    allx = xs + [p[0] for p in px]
    xmin, xmax = min(allx), max(allx)
    return xmin, xmax, f, float(f((xmin + xmax) / 2)) if f is not None else 0.0


def _bands(cx: Ctx, members: list[TU], f) -> list[tuple[str, callable]]:
    """Where a tuplet number may stand, in order: around the line of the tips (on the beam), then beyond the heads on the side away from
    the beam (stems down: above the heads; stems up: below them; both: both sides)."""
    hb = [cx.head_box(th.ocr) for tu in members for th in tu.heads if th.ocr is not None]
    top, bot = min(b[1] for b in hb), max(b[3] for b in hb)
    ups = [cx.stems[si]["up"] for tu in members if tu.unit.figure >= 2 for si in [cx.find_stem(tu)[0]] if si is not None]
    # the number stands beyond the outermost beam: outward from the tips (stems up: above them; stems down: below them)
    if ups and all(ups):
        out = [("tip", lambda x: (float(f(x)) - 4.0 * SP, float(f(x)) + 0.3 * SP))]
    elif ups and not any(ups):
        out = [("tip", lambda x: (float(f(x)) - 0.3 * SP, float(f(x)) + 4.0 * SP))]
    else:
        out = [("tip", lambda x: (float(f(x)) - 4.0 * SP, float(f(x)) + 4.0 * SP))]
    if not ups or not all(ups):
        out.append(("above", lambda x: (top - 4.0 * SP, top + 0.3 * SP)))
    if not ups or any(ups):
        out.append(("below", lambda x: (bot - 0.3 * SP, bot + 4.0 * SP)))
    return out


def _glyph_boxes(ink: np.ndarray, x0: int, x1: int, ya: int, yb: int, solid: list, tall=(0.5, 1.7)) -> list[list[float]]:
    """Glyph-sized ink blobs of a window (staff lines already out). Blobs closer than 3 px are one glyph (a "3" often breaks in two); where a
    slur touches the glyph, blobs closer than 1 px only. A bit of a beam or a slur joins a big blob and fails the size test."""
    win = ink[ya:yb, x0:x1].astype(np.uint8)
    if win.shape[0] < 8 or win.shape[1] < 8:
        return []
    for dil in (7, 3):
        k, lab, st, cen = cv2.connectedComponentsWithStats(cv2.dilate(win, np.ones((dil, dil), np.uint8)), connectivity=8)
        e = dil // 2
        gl = []
        for i in range(1, k):
            x, y, w, h, a = st[i]
            x, y, w, h = x + e, y + e, w - 2 * e, h - 2 * e
            if not (tall[0] * SP <= h <= tall[1] * SP and 0.25 * SP <= w <= 1.5 * SP) or int(((lab == i) & (win > 0)).sum()) < 25:
                continue
            g = [x0 + x, ya + y, x0 + x + w, ya + y + h]
            if any(g[0] < bb[2] and g[2] > bb[0] and g[1] < bb[3] and g[3] > bb[1] for bb in solid):
                continue
            gl.append(g)
        if gl:
            return gl
    return []


def _ink_digits(cx: Ctx, xmin: float, xmax: float, bands, n_glyphs: int) -> list[list[float]]:
    """No OCR digit: the glyph(s) of the printed number as ink blobs in the bands, centred on the grupo. A glyph with other glyphs in line
    beside it is a word (a title, a dynamic), not a number."""
    ink = cx.ink()
    H, W = ink.shape
    cxm = (xmin + xmax) / 2
    tol = max(1.5 * SP, 0.15 * (xmax - xmin))  # a tuplet number is centred on its grupo
    x0, x1 = int(max(cxm - tol, 0)), int(min(cxm + tol, W))
    solid = [[h["x"] - h["w"] / 2 - 4, h["y"] - h["h"] / 2 - 4, h["x"] + h["w"] / 2 + 4, h["y"] + h["h"] / 2 + 4] for h in cx.heads]
    for _name, yb_of in bands:
        lo, hi = yb_of(cxm)
        ya, yb = int(max(lo, 0)), int(min(hi, H))
        gl = _glyph_boxes(ink, x0, x1, ya, yb, solid)
        ymid = (lo + hi) / 2
        gl.sort(key=lambda g: abs((g[0] + g[2]) / 2 - cxm) / SP * 0.5 + abs((g[1] + g[3]) / 2 - ymid) / SP * 0.25)
        for first in gl:
            grp = [first] + [g for g in gl if g is not first and abs(g[1] - first[1]) < 0.6 * SP and (g[0] - first[2] < 0.8 * SP and first[0] - g[2] < 0.8 * SP)]
            grp = sorted(grp, key=lambda g: g[0])[:n_glyphs]
            gx0, gx1 = grp[0][0], grp[-1][2]
            wide = _glyph_boxes(ink, int(max(gx0 - 3.5 * SP, 0)), int(min(gx1 + 3.5 * SP, W)), int(max(first[1] - 0.8 * SP, 0)), int(min(first[3] + 0.8 * SP, H)), solid,
                                tall=(0.3, 2.0))
            beside = [g for g in wide if (g[2] <= gx0 - 1 and gx0 - g[2] < 1.3 * SP or g[0] >= gx1 + 1 and g[0] - gx1 < 1.3 * SP) and abs((g[1] + g[3]) / 2 - (first[1] + first[3]) / 2) < 0.6 * SP]
            if beside:
                continue
            return [_r(g) for g in grp]
    return []


def build_numero(cx: Ctx, nid: int, n: int, members: list[TU]) -> dict:
    """A printed number: the OCR digit centred on the grupo, around the line of the tips of the stems or beyond the heads (else an ink blob)."""
    for tu in members:
        for th in tu.heads:
            if th.ocr is None:
                raise Fail("head-missing", f"{tu.staff}:{th.name} col {th.ci}")
    xmin, xmax, f, ym = _tip_line(cx, members)
    if f is None:
        raise Fail("stem-missing", f"t{nid}={n}: no stem for the tip line")
    cxm = (xmin + xmax) / 2
    solid = [cx.head_box(th.ocr) for tu in members for th in tu.heads]
    bands = _bands(cx, members, f)
    cand = []
    for di, d in enumerate(cx.o.get("digits", [])):
        if abs(d["x"] - cxm) > max(1.5 * SP, 0.15 * (xmax - xmin)):
            continue
        if any(b[0] - 6 < d["x"] < b[2] + 6 and b[1] - 6 < d["y"] < b[3] + 6 for b in solid):
            continue
        for bi, (_name, yb_of) in enumerate(bands):
            lo, hi = yb_of(d["x"])
            if lo <= d["y"] <= hi:
                cand.append((abs(d["x"] - cxm) / SP * 0.5 + 0.5 * bi, di))
                break
    if not cand:
        gl = _ink_digits(cx, xmin, xmax, bands, len(str(n)))
        if not gl:
            raise Fail("number-missing", f"t{nid}={n}")
        parts = [{"label": "texto", "box": g, "ocr": None, "est": "ink blob near the grupo"} for g in gl]
        return _rec(cx, f"otros:{''.join(_staves(cx, members))}:t{nid}", "otros", "texto", [], members, parts,
                    {"n": n, "members": len(members), "bracket": None, "located": "ink-blob"})
    _, d0 = min(cand)
    dg = [d0] + [di for _, di in cand if di != d0 and abs(cx.o["digits"][di]["x"] - cx.o["digits"][d0]["x"]) < 1.3 * SP and abs(cx.o["digits"][di]["y"] - cx.o["digits"][d0]["y"]) < 0.6 * SP]
    parts = [{"label": "texto", "box": cx.digit_box(di), "ocr": ["digits", di]} for di in dg]
    fields = {"n": n, "members": len(members), "bracket": None, "located": "ocr-digit"}
    return _rec(cx, f"otros:{''.join(_staves(cx, members))}:t{nid}", "otros", "texto", [], members, parts, fields)


def picados(cx: Ctx, used_dots: set[int]) -> list[dict]:
    """OCR dots that are no puntillo, within 0.6 spaces of a matched head's x, above or below it on the side away from the stem."""
    out = []
    assigned = {di for c in cx.dots_of.values() for di in c}
    for di, d in enumerate(cx.o.get("dots", [])):
        if di in assigned or di in used_dots:
            continue
        best = None
        for tu in cx.t.units:
            for th in tu.heads:
                if th.ocr is None or th.again:
                    continue
                h = cx.heads[th.ocr]
                if abs(d["x"] - h["x"]) > 0.6 * SP:
                    continue
                dy = d["y"] - h["y"]
                if not (0.6 * SP <= abs(dy) <= 2.6 * SP):
                    continue
                below = dy > 0
                st = tu.unit.stem
                if st == "up" and not below or st == "dn" and below:
                    continue
                c = abs(d["x"] - h["x"]) / SP + abs(dy) / SP
                if best is None or c < best[0]:
                    best = (c, tu, th)
        if best:
            _, tu, th = best
            out.append(_rec(cx, f"puntillos:{tu.staff}:c{tu.ci}u{tu.ui}:picado{di}", "puntillos", "picado", [], [tu],
                            [{"label": "picado", "box": cx.dot_box(di), "ocr": ["dots", di]}], {"head": th.name, "truth_less": True},
                            [f"{tu.staff}: {tu.text}  (no truth for the dot: an OCR dot off the head)"]))
    return out


def build_trino(cx: Ctx, tu: TU) -> dict:
    kind, _sign = tu.unit.trill
    for th in tu.heads:
        if th.ocr is None and not th.again:
            raise Fail("head-missing", f"{tu.staff}:{th.name} col {th.ci}")
    hs = [cx.heads[th.ocr] for th in tu.heads if th.ocr is not None]
    hx = sum(h["x"] for h in hs) / len(hs)
    top = min(h["y"] for h in hs) - 12
    bot = max(h["y"] for h in hs) + 12
    r07 = (cx.o.get("r07") or {}).get("trills", [])
    best = None
    for ti, t in enumerate(r07):
        if abs(t["x0"] - hx) <= 2.5 * SP and abs(t["y"] - top) <= 6 * SP:
            c = abs(t["x0"] - hx)
            if best is None or c < best[0]:
                best = (c, ti, t)
    if best:
        _, ti, t = best
        part = {"label": "trino", "box": _r([t["x0"], t["y"] - 0.7 * SP, min(t["x1"], t["x0"] + 8 * SP), t["y"] + 0.7 * SP]), "ocr": ["r07", "trills", ti]}
        located = "r07"
    else:
        # no detection: a window above the head (or the chord) where the sign stands; tiles.py looks for the ink in it
        part = {"label": "trino", "box": _r([hx - 1.2 * SP, top - 3.2 * SP, hx + 2.5 * SP, top - 0.6 * SP]), "ocr": None,
                "est": "window above the unit's top head"}
        located = "estimated"
    sub = "trino-tr" if kind == "tr" else "trino-zigzag"
    fields = {"trill": kind + (tu.unit.trill[1] or ""), "located": located, "heads": [th.name for th in tu.heads]}
    return _rec(cx, f"otros:{tu.staff}:c{tu.ci}u{tu.ui}:{kind}", "otros", sub, [], [tu], [part], fields)


# ------------------------------------------------------------------------------------------------ one crop


def fail_location(cx: Ctx, tus: list[TU]) -> tuple[list[dict], list[float] | None]:
    """Where a failed element is: the parts that did match (heads, then the stems found so far) and a ``region`` box in crop px.

    The region is the union of those parts; the columns of the truth heads that found no detection add a strip of one head width at the x
    estimated for the column (``Truth.est_col``). When nothing matched, the region is that strip over the pentagrama(s) of the element
    (top line - 1 space to bottom line + 1 space). ``None`` when there is no x estimate either.
    """
    parts: list[dict] = []
    seen_h: set[int] = set()
    for tu in tus:
        for th in tu.heads:
            if th.ocr is not None and th.ocr not in seen_h:
                seen_h.add(th.ocr)
                parts.append({"label": "cabeza", "box": cx.head_box(th.ocr), "ocr": ["heads", th.ocr], "name": th.name, "place": th.place, "staff": th.staff})
    seen_s: set[int] = set()
    for tu in tus:
        if tu.unit.figure == 1:
            continue
        si, _ = cx.find_stem(tu)
        if si is not None and si not in seen_s:
            seen_s.add(si)
            parts.append(cx.stem_part(si))
    boxes = [p["box"] for p in parts]
    for tu in tus:
        for th in tu.heads:
            x = cx.t.est_col.get(th.ci)
            if th.ocr is None and x is not None:
                boxes.append([x - 0.6 * SP, 0.0, x + 0.6 * SP, 0.0])
    if not boxes:
        return parts, None
    x0, x1 = min(b[0] for b in boxes), max(b[2] for b in boxes)
    ys = [b[1] for p in parts for b in [p["box"]]] + [b[3] for p in parts for b in [p["box"]]]
    if not ys:
        for st in cx.o.get("staffs", []):
            if st["name"] in {tu.staff for tu in tus}:
                ys += [min(l[1] for l in st["lines"]) - SP, max(l[1] for l in st["lines"]) + SP]
    if not ys:
        return parts, None
    return parts, _r([x0, min(ys), x1, max(ys)])


def match_units(cid: str) -> tuple[list[dict], list[dict]]:
    """-> (records, failures) of one crop. A crop with no truth or no OCR gives ``([], [{"reason": ...}])``."""
    truth = load_truth(cid)
    if truth is None:
        return [], [{"crop": cid, "key": None, "categoria": None, "subgrupo": None, "reason": "no-truth", "detail": ""}]
    ocr = load_ocr(cid)
    if ocr is None or "fail" in ocr or "heads" not in ocr:
        return [], [{"crop": cid, "key": None, "categoria": None, "subgrupo": None, "reason": "no-ocr", "detail": (ocr or {}).get("fail", "")}]
    align_heads(truth, ocr)
    cx = Ctx(cid, truth, ocr)
    recs: list[dict] = []
    fails: list[dict] = []

    def attempt(key, cat, sub, fn, tus):
        try:
            r = fn()
        except Fail as f:
            parts, region = fail_location(cx, tus)
            fails.append({"crop": cid, "key": key, "categoria": cat, "subgrupo": sub, "reason": f.reason, "detail": f.detail,
                          "truth": [f"{tu.staff}: {tu.text}" for tu in tus][:12], "parts": parts, "region": region})
            return None
        if isinstance(r, dict):
            recs.append(r)
        return r

    units = truth.units
    used_dots: set[int] = set()
    # figuras sueltas and notas de adorno (figuras)
    for tu in units:
        u = tu.unit
        if u.grupo is not None:
            continue
        if _is_gr(u):
            attempt(f"notas-de-adorno:{tu.staff}:c{tu.ci}u{tu.ui}", "notas-de-adorno", "figuras", lambda tu=tu: build_adorno_figura(cx, tu), [tu])
        else:
            sub = figura_subgrupo(u, _same_pitch(tu, units))
            attempt(f"figuras-sueltas:{tu.staff}:c{tu.ci}u{tu.ui}", "figuras-sueltas", sub, lambda tu=tu: build_figura(cx, tu), [tu])
    # grupos
    by_gid: dict[int, list[TU]] = defaultdict(list)
    for tu in units:
        if tu.unit.grupo is not None:
            by_gid[tu.unit.grupo].append(tu)
    for gid, tus in sorted(by_gid.items()):
        grace = [tu for tu in tus if _is_gr(tu.unit)]
        normal = [tu for tu in tus if not _is_gr(tu.unit)]
        for cat, ms in (("notas-de-adorno", grace), ("grupos", normal)):
            if not ms:
                continue
            sub = "grupos" if cat == "notas-de-adorno" else grupo_subgrupo([tu.unit for tu in members_by_position(ms, truth.positions[gid])])
            attempt(f"{cat}:{''.join(_staves(cx, ms))}:b{gid}", cat, sub, lambda gid=gid, ms=ms, cat=cat: build_grupo(cx, gid, ms, cat), ms)
    # alteraciones
    for tu in units:
        for th in tu.heads:
            if th.sign is not None and not th.again:
                attempt(f"alteraciones:{tu.staff}:c{tu.ci}u{tu.ui}h{th.hi}", "alteraciones", SIGN_SUBGRUPO[th.sign], lambda tu=tu, th=th: build_alteracion(cx, th, tu), [tu])
    # puntillos
    for tu in units:
        if tu.unit.dots in (1, 2):
            r = attempt(f"puntillos:{tu.staff}:c{tu.ci}u{tu.ui}:dots", "puntillos", "puntillo" if tu.unit.dots == 1 else "doble-puntillo",
                        lambda tu=tu: build_puntillo(cx, tu), [tu])
            if r:
                used_dots |= {p["ocr"][1] for p in r["parts"]}
    nums: dict[int, list[TU]] = defaultdict(list)
    for tu in units:
        if tu.unit.number is not None:
            nums[tu.unit.number[0]].append(tu)
    for nid, ms in sorted(nums.items()):
        n = ms[0].unit.number[1]
        attempt(f"otros:{''.join(_staves(cx, ms))}:t{nid}", "otros", "texto", lambda nid=nid, n=n, ms=ms: build_numero(cx, nid, n, ms), ms)
    recs += picados(cx, used_dots)
    # trinos
    for tu in units:
        if tu.unit.trill is not None:
            attempt(f"otros:{tu.staff}:c{tu.ci}u{tu.ui}:{tu.unit.trill[0]}", "otros", "trino-tr" if tu.unit.trill[0] == "tr" else "trino-zigzag",
                    lambda tu=tu: build_trino(cx, tu), [tu])
    recs.sort(key=lambda r: (r["_col"], CAT_ORDER.index(r["categoria"]), r["key"]))
    for r in recs:
        del r["_col"]
    return recs, fails


def build_adorno_figura(cx: Ctx, tu: TU) -> dict:
    u = tu.unit
    parts = _head_parts(cx, tu)
    sp, idx = _stem_parts(cx, [tu])
    parts += sp
    if u.figure >= 8 and idx:
        parts.append(_gancho_part(cx, tu, idx[0]))
    ras = []
    for th in tu.heads:
        if th.sign is not None and not th.again:
            si = cx.sign_of.get(th.id)
            if si is None:
                raise Fail("sign-missing", f"{tu.staff} col {tu.ci}: {th.sign}{th.name}")
            parts.append({"label": "alteracion", "box": cx.sign_box(si), "ocr": ["signs", si], "name": th.name, "sign": th.sign})
            ras.append("con-alteracion")
    fields = {"figure": u.figure, "size": u.size, "heads": [th.name for th in tu.heads]}
    if idx and cx.stems[idx[0]]["ocr_stem"] is None:
        fields["ink_stems"] = 1
    return _rec(cx, f"notas-de-adorno:{tu.staff}:c{tu.ci}u{tu.ui}", "notas-de-adorno", "figuras", ras, [tu], parts, fields)


# ------------------------------------------------------------------------------------------------ CLI


def crops_of(split: str, only: str) -> list[str]:
    sp = split_of()
    ids = sorted(c for c, s in sp.items() if s == split and only in c)
    return ids


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="dev", choices=["dev", "train"])
    ap.add_argument("--only", default="")
    ap.add_argument("--out-root", default="", help="write match/units here instead of the live folder (a trial)")
    ap.add_argument("--jobs", type=int, default=1)
    a = ap.parse_args()
    if a.out_root:
        set_out_root(a.out_root)
    OUT_UNITS.mkdir(parents=True, exist_ok=True)
    ids = crops_of(a.split, a.only)
    full_run = not a.only
    n_rec: Counter = Counter()
    n_fail: Counter = Counter()
    reasons: Counter = Counter()
    by_cat_reason: dict[str, Counter] = defaultdict(Counter)
    skipped, no_ocr, new_rows = [], [], []
    todo = [cid for cid in ids if (SAMPLES / "ann" / f"{cid}.ann").is_file()]
    skipped += [cid for cid in ids if cid not in set(todo)]
    if a.jobs > 1 and len(todo) > 4:
        from multiprocessing import Pool

        with Pool(a.jobs) as pool:
            done = pool.map(match_units, todo, chunksize=4)
    else:
        done = [match_units(cid) for cid in todo]
    for cid, (recs, fails) in zip(todo, done):
        if fails and fails[0]["reason"] == "no-ocr":
            no_ocr.append(cid)
            continue
        (OUT_UNITS / f"{cid}.json").write_text(json.dumps(recs, separators=(",", ":")))
        for r in recs:
            n_rec[(r["categoria"], r["subgrupo"])] += 1
        for f in fails:
            f["split"] = a.split
            new_rows.append(json.dumps(f))
            n_fail[(f["categoria"], f["subgrupo"])] += 1
            reasons[f["reason"]] += 1
            by_cat_reason[f["categoria"]][f["reason"]] += 1
    # a full run of one split rewrites that split's rows of the shared file; a run with --only appends
    keep: list[str] = []
    if OUT_FAIL.is_file():
        for line in OUT_FAIL.read_text().splitlines():
            if line.strip() and not (full_run and json.loads(line).get("split") == a.split):
                keep.append(line)
    OUT_FAIL.write_text("".join(x + "\n" for x in keep + new_rows))
    if no_ocr:
        print(f"{len(no_ocr)} crops have no OCR JSON yet (skipped, no failure row)", file=sys.stderr)
    print(f"split {a.split}: {len(ids)} crops, {len(skipped)} without .ann ({', '.join(skipped)})", file=sys.stderr)
    cats = sorted({c for c, _ in list(n_rec) + list(n_fail)}, key=lambda c: CAT_ORDER.index(c) if c in CAT_ORDER else 99)
    print(f"{'categoria / subgrupo':44s} {'full':>6s} {'fail':>6s} {'full %':>7s}")
    for c in cats:
        subs = sorted({s for cc, s in list(n_rec) + list(n_fail) if cc == c})
        tf = sum(n_rec[(c, s)] for s in subs)
        tx = sum(n_fail[(c, s)] for s in subs)
        print(f"{c:44s} {tf:6d} {tx:6d} {100 * tf / max(tf + tx, 1):6.1f}%")
        for s in subs:
            f1, x1 = n_rec[(c, s)], n_fail[(c, s)]
            print(f"    {s:40s} {f1:6d} {x1:6d} {100 * f1 / max(f1 + x1, 1):6.1f}%")
    print("failure reasons:")
    for r, k in reasons.most_common():
        print(f"  {r:20s} {k:6d}   " + ", ".join(f"{c}:{cn[r]}" for c, cn in by_cat_reason.items() if cn[r]))


if __name__ == "__main__":
    main()
