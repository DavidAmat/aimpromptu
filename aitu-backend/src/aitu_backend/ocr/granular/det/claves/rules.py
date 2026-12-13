# Copied from aitu-backend/ocr/lab/granular/det/claves/rules.py by ocr/lab/export_app.py (lab commit f63f284e9400). Do not edit: change the lab and copy again.
"""Staff lines (a finder for an image that has no OCR), the standard positions of the signs of an armadura, and the RULE CHECKS of the contract
(``lab/granular/det/README.md`` sections 2.1 and 6; the user's hard rules), run by ``measure.py`` over EVERY prediction and by ``predict.py`` before it writes one.

A pentagrama = ``Staff``: ``cols`` (5, W) float array, the y of each of the five lines at every x (nan where the staff does not exist). ``top(x)`` / ``bot(x)`` / ``sp(x)``.
Positions ``p`` of a sign are in half staff spaces from the top line (0 = top line, 2 = the second line, -1 = the space above, +1 = the first space, down is +)."""
from __future__ import annotations
import cv2, numpy as np
from ... import tiles as T

SP = 24.0
# the positions of the signs of an armadura, in order of appearance (half spaces from the top line)
POS = {("treble", "sostenido"): [0, 3, -1, 2, 5, 1, 4], ("treble", "bemol"): [4, 1, 5, 2, 6, 3, 7],
       ("bass", "sostenido"): [2, 5, 1, 4, 7, 3, 6], ("bass", "bemol"): [6, 3, 7, 4, 8, 5, 9]}


class Staff:
    def __init__(self, cols: np.ndarray, clef: str | None = None, name: str | None = None):
        self.cols, self.clef, self.name = cols, clef, name
        ok = ~np.isnan(cols[0]) & ~np.isnan(cols[4])
        self.x0, self.x1 = (int(np.nonzero(ok)[0][0]), int(np.nonzero(ok)[0][-1])) if ok.any() else (0, 0)

    def _at(self, k, x):
        x = int(min(max(x, self.x0), self.x1)); v = self.cols[k, x]
        return float(v) if not np.isnan(v) else float(np.nanmean(self.cols[k]))

    def top(self, x): return self._at(0, x)
    def bot(self, x): return self._at(4, x)
    def sp(self, x): return (self.bot(x) - self.top(x)) / 4.0
    def y_of(self, p, x): return self.top(x) + p * self.sp(x) / 2.0


def staffs_from_ocr(o: dict, W: int) -> list[Staff]:
    return [Staff(T.staff_columns(s["lines"], W), s.get("clef"), s.get("name")) for s in o["staffs"]]


def staffs_from_seg(seg_linea, zoom: float, origin, W: int) -> list[Staff]:
    """The pentagramas of a línea as the Phase 1 segmenter gives them (``seg.lineas[i].pentagramas``: x0, x1 and the curve of the top and bottom lines in PDF points; an allowed
    input) in the pixels of the línea image drawn at ``zoom`` px per point whose top left is ``origin`` (the five lines evenly spaced between the top and the bottom one)."""
    out = []
    for p in seg_linea.pentagramas:
        cv = np.array(p.curve, np.float64) if getattr(p, "curve", None) else np.array([[p.x0, p.y_left[0], p.y_left[4]], [p.x1, p.y_right[0], p.y_right[4]]], np.float64)
        xs = cv[:, 0] * zoom - origin[0]; top = cv[:, 1] * zoom - origin[1]; bot = cv[:, 2] * zoom - origin[1]
        xa = np.arange(W, dtype=np.float32); t = np.interp(xa, xs, top); b = np.interp(xa, xs, bot)
        cols = np.stack([t + (b - t) * k / 4.0 for k in range(5)]).astype(np.float32)
        cols[:, (xa < xs[0] - 4) | (xa > xs[-1] + 4)] = np.nan
        out.append(Staff(cols, None, p.role))
    return out


def staffs_for_tile(cid: str, tile_box, W: int):
    """the OCR's pentagramas of the crop ``cid`` in the pixels of a tile (``tile_box`` = [x0, y0, x1, y1] in crop pixels); None when the crop has no usable OCR"""
    o, _ = T.load_ocr(cid)
    if not o or "staffs" not in o: return None
    cw = o["W"]; out = []
    for st in o["staffs"]:
        cols = T.staff_columns(st["lines"], cw)[:, tile_box[0]:tile_box[2]].copy() - tile_box[1]
        if cols.shape[1] < W: cols = np.pad(cols, ((0, 0), (0, W - cols.shape[1])), constant_values=np.nan)
        out.append(Staff(cols, st.get("clef"), st.get("name")))
    return out


def ink_of(img: np.ndarray):
    thr = int(np.clip(cv2.threshold(img, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[0], 128, 180))
    return img < thr, thr


def find_staffs(img: np.ndarray, sp: float = SP, block: int = 48) -> list[Staff]:
    """Pentagramas of an image with no OCR: in every block of ``block`` columns the rows that hold a long horizontal run, five at an even spacing = a staff; the staffs of
    neighbouring blocks that agree in height are one pentagrama (a piecewise linear y per line follows a slanted scan)."""
    ink, _ = ink_of(img); H, W = img.shape
    block = int(max(24, min(block, (W // 3) // 8 * 8)))   # a narrow image (a tile) is cut in narrower blocks
    h = cv2.morphologyEx(ink.astype(np.uint8), cv2.MORPH_OPEN, np.ones((1, min(29, block - 8)), np.uint8))
    tracks: list = []   # each: {"blocks": [(xc, [y0..y4])]}
    for bx in range(0, max(1, W - block // 2), block):
        sub = h[:, bx:bx + block]; w = sub.shape[1]
        if w < block // 2: break
        prof = sub.sum(1) >= 0.5 * w
        ys, i = [], 0
        while i < H:
            if prof[i]:
                j = i
                while j < H and prof[j]: j += 1
                if j - i <= 8: ys.append((i + j - 1) / 2.0)
                i = j
            else: i += 1
        found, k = [], 0
        while k + 4 < len(ys):
            d = np.diff(ys[k:k + 5])
            if d.min() > 0.7 * sp and d.max() < 1.35 * sp and d.max() / d.min() < 1.3:
                found.append(ys[k:k + 5]); k += 5
            else: k += 1
        for f in found:
            best = None
            for t in tracks:
                dy = abs(t["blocks"][-1][1][0] - f[0])
                if t["last"] >= bx - 3 * block and dy < 0.45 * sp and (best is None or dy < best[0]): best = (dy, t)
            if best: best[1]["blocks"].append((bx + w / 2.0, f)); best[1]["last"] = bx
            else: tracks.append({"blocks": [(bx + w / 2.0, f)], "last": bx})
    out = []
    for t in tracks:
        if len(t["blocks"]) < max(1 if W < 4 * block else 3, int(0.2 * W / block)): continue
        xs = np.array([b[0] for b in t["blocks"]]); Y = np.array([b[1] for b in t["blocks"]])
        xa = np.arange(W, dtype=np.float32); cols = np.stack([np.interp(xa, xs, Y[:, k]) for k in range(5)]).astype(np.float32)
        cols[:, (xa < xs[0] - 2 * block) | (xa > xs[-1] + 2 * block)] = np.nan
        out.append(Staff(cols))
    out.sort(key=lambda s: s.top(W // 2) if not np.isnan(s.cols[0]).all() else 0)
    return out


def lines_of(staffs: list[Staff]) -> list:
    return [s.cols for s in staffs]


def nl_of(img: np.ndarray, staffs: list[Staff]):
    """(ink without staff lines, ink, thr, line thickness)"""
    ink, thr = ink_of(img)
    lw = T.line_thickness(ink, lines_of(staffs)) if staffs else 3
    return (T.remove_lines(ink, lines_of(staffs), lw) if staffs else ink), ink, thr, lw


def pentagrama_of(staffs: list[Staff], box) -> int | None:
    """the staff whose band (top line - 3.5 spaces .. bottom line + 3.5 spaces, at the box's centre) holds the box's centre best; None when there is none"""
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2; best = None
    for i, s in enumerate(staffs):
        if not (s.x0 - 8 <= cx <= s.x1 + 8): continue
        t, b = s.top(cx), s.bot(cx); sp = (b - t) / 4
        d = 0.0 if t <= cy <= b else min(abs(cy - t), abs(cy - b))
        if d <= 3.5 * sp and (best is None or d < best[0]): best = (d, i)
    return best[1] if best else None


def expected_y(staffs, pent, clef, kind, n, x):
    return staffs[pent].y_of(POS[(clef, kind)][n], x)


# ------------------------------------------------------------------------------------------------ the checks
def tight_box(nl: np.ndarray, box, pad: int = 0):
    """bbox of the ink of ``nl`` inside the box (the box clipped to the image); None when there is none"""
    H, W = nl.shape
    x0, y0, x1, y1 = int(max(0, np.floor(box[0]))), int(max(0, np.floor(box[1]))), int(min(W, np.ceil(box[2]))), int(min(H, np.ceil(box[3])))
    if x1 <= x0 or y1 <= y0: return None
    sub = nl[y0:y1, x0:x1]
    if not sub.any(): return None
    ys, xs = np.nonzero(sub)
    return [x0 + int(xs.min()), y0 + int(ys.min()), x0 + int(xs.max()) + 1, y0 + int(ys.max()) + 1]


def check_box(box, nl, staffs, pent, what, wide_ok=3.0):
    """rule violations of one box: 'empty', 'white-border', 'leaves-pentagrama' (a clef or a sign reaches into another pentagrama's lines, or its centre is far from its own)"""
    v = []
    tb = tight_box(nl, box)
    if tb is None or (tb[2] - tb[0]) * (tb[3] - tb[1]) < 12 or nl[int(max(0, box[1])):int(box[3]), int(max(0, box[0])):int(box[2])].sum() < 15:
        return ["empty"]
    if max(tb[0] - box[0], tb[1] - box[1], box[2] - tb[2], box[3] - tb[3]) > 4.0:
        v.append("white-border")
    if staffs:
        cx = (box[0] + box[2]) / 2
        for i, s in enumerate(staffs):
            if i == pent or not (s.x0 - 8 <= cx <= s.x1 + 8): continue
            if box[1] < s.bot(cx) - 2 and box[3] > s.top(cx) + 2:   # the box lies over another pentagrama's lines
                v.append("leaves-pentagrama"); break
        if pent is None: v.append("no-pentagrama")
    return v


def nat_run_ok(nats: list, st: Staff, clef: str) -> bool:
    """the becuadros of a change of armadura cancel signs of the old one: they stand on consecutive places of the sharps' or of the flats' order, not always from the first (6 to 3 bemoles
    cancels the last 3). ``nats`` = [{box}] from left to right."""
    n = len(nats)
    if n == 0 or n > 7: return n == 0
    cs = [((s["box"][0] + s["box"][2]) / 2, (s["box"][1] + s["box"][3]) / 2) for s in nats]
    return any(all(abs(y - st.y_of(POS[(clef, k)][a + j], x)) <= 0.8 * st.sp(x) for j, (x, y) in enumerate(cs)) for k in ("sostenido", "bemol") for a in range(0, 8 - n))


BEFORE_RIGHT = None   # off: a clave whose centre is less than one space right of the staff's x0 is dropped 'before-the-pentagrama'. A number (spaces): only when its RIGHT edge is also left of x0 + that much
# (a brace stands left of the staff; a clave at the start of a línea whose staff the segmenter began right of the clave's left edge reaches over the lines: ``fix/frame/claves.py`` sets 1.5)


def check_clave_place(box, kind, st: Staff) -> list[str]:
    """A clave has one place and one size (measured on the 713 known claves of train + val, 2026-12-10; the few outside are wrong truths: braces, cut clefs). It takes out the brace read as a
    clave de sol and the silencio de corchea read as a clave de fa."""
    cx = (box[0] + box[2]) / 2; sp = max(1.0, st.sp(cx)); w, h = (box[2] - box[0]) / sp, (box[3] - box[1]) / sp
    top, bot = (box[1] - st.top(cx)) / sp, (box[3] - st.bot(cx)) / sp   # > 0 = below the line
    v = []
    if cx - st.x0 < 1.0 * sp and st.x0 > 0 and (BEFORE_RIGHT is None or box[2] < st.x0 + BEFORE_RIGHT * sp): v.append("before-the-pentagrama")
    if kind == "clave-de-fa":
        if h < 1.4 or w < 1.1: v.append("too-small")
        if not -0.9 <= top <= 0.9: v.append("wrong-height")
    else:
        if h < 3.8 or w < 1.4: v.append("too-small")
        if top > 0.9 or bot < -0.6: v.append("wrong-height")
    return v


def with_dots(nl: np.ndarray, box, st: Staff):
    """the box of a clave de fa, wide enough to hold its two dots (first and second space of the pentagrama) when both stand at its right edge"""
    x0, y0, x1, y1 = box; sp = st.sp(x1); H, W = nl.shape
    xa, xb = int(max(0, x1 - 0.6 * sp)), int(min(W, x1 + 1.1 * sp)); ya, yb = int(max(0, st.y_of(0, x1) - 2)), int(min(H, st.y_of(4, x1) + 3))
    if xb <= xa or yb <= ya: return box
    n, _, stats, cen = cv2.connectedComponentsWithStats(nl[ya:yb, xa:xb].astype(np.uint8), connectivity=8)
    dots = [[], []]
    for i in range(1, n):
        x, y, w, h, _a = stats[i]
        if not (0.15 * sp <= w <= 0.75 * sp and 0.15 * sp <= h <= 0.75 * sp) or x + w >= xb - xa: continue
        for k, pos in enumerate((1, 3)):
            if abs(cen[i][1] + ya - st.y_of(pos, x1)) <= 0.4 * sp: dots[k].append((cen[i][0], xa + x + w))
    pairs = [(a, b) for a in dots[0] for b in dots[1] if abs(a[0] - b[0]) <= 0.3 * sp]
    if not pairs: return box
    a, b = min(pairs, key=lambda q: q[0][0] + q[1][0])
    return [x0, y0, float(max(x1, a[1], b[1])), y1]


def check_pred(pred: dict, img: np.ndarray, staffs: list[Staff], nl: np.ndarray | None = None) -> list[dict]:
    """every violation of every item of one prediction: [{item: 'clave'|'armadura'|'signo', index, rule, detail}]. Empty list = the prediction obeys the rules."""
    if nl is None: nl = nl_of(img, staffs)[0]
    out = []
    add = lambda item, i, rule, d="": out.append({"item": item, "index": i, "rule": rule, "detail": d})
    for i, c in enumerate(pred.get("claves", [])):
        for r in check_box(c["box"], nl, staffs, pentagrama_of(staffs, c["box"]) if staffs else None, "clave"): add("clave", i, r)
        if c.get("pentagrama") is not None and staffs and pentagrama_of(staffs, c["box"]) != c["pentagrama"]: add("clave", i, "pentagrama-mismatch")
        if staffs and pentagrama_of(staffs, c["box"]) is not None:
            for r in check_clave_place(c["box"], c["kind"], staffs[pentagrama_of(staffs, c["box"])]): add("clave", i, r)
    for i, a in enumerate(pred.get("armaduras", [])):
        sg = a.get("signs", [])
        if not sg: add("armadura", i, "no-signs"); continue
        if a.get("count") != len(sg): add("armadura", i, "count-mismatch")
        ub = [min(s["box"][0] for s in sg), min(s["box"][1] for s in sg), max(s["box"][2] for s in sg), max(s["box"][3] for s in sg)]
        if max(abs(ub[k] - a["box"][k]) for k in range(4)) > 1.5: add("armadura", i, "box-not-union")
        pents = {pentagrama_of(staffs, s["box"]) for s in sg} if staffs else {None}
        if len(pents) > 1: add("armadura", i, "signs-in-several-pentagramas"); continue
        pent = next(iter(pents))
        for j, s in enumerate(sg):
            for r in check_box(s["box"], nl, staffs, pent, "signo"): add("signo", i * 100 + j, r)
        xs = [(s["box"][0] + s["box"][2]) / 2 for s in sg]
        if any(b <= a_ for a_, b in zip(xs, xs[1:])): add("armadura", i, "signs-out-of-order")
        if staffs and pent is not None:
            ok = False; kinds = [s["kind"] for s in sg]
            nat = [k for k in kinds if k == "becuadro"]; new = [k for k in kinds if k != "becuadro"]
            if (kinds[:len(nat)] != nat and kinds[len(new):] != nat) or len(set(new)) > 1 or (a["kind"] == "cambio-con-becuadros") != bool(nat):
                add("armadura", i, "mixed-or-misordered-kinds"); continue
            for clef in ("treble", "bass"):   # the clave of this place may have changed in the línea: either one
                if clef not in ("treble", "bass"): clef = "treble"
                good = True
                for n, s in enumerate([q for q in sg if q["kind"] != "becuadro"]):
                    cy = (s["box"][1] + s["box"][3]) / 2; ey = expected_y(staffs, pent, clef, new[0], n, (s["box"][0] + s["box"][2]) / 2) if n < 7 else 1e9
                    if abs(cy - ey) > 1.1 * staffs[pent].sp(xs[0]) or n >= 7: good = False
                if not nat_run_ok([q for q in sg if q["kind"] == "becuadro"], staffs[pent], clef): good = False
                ok = ok or good
            if not ok: add("armadura", i, "implausible-heights")
    return out


def bar_columns(ink: np.ndarray, st: Staff, x0: float, x1: float) -> list[int]:
    """x of the bar lines of a pentagrama in [x0, x1]: a column that is ink in the middle of each of the four spaces (a stem rarely crosses all four)"""
    H, W = ink.shape; out = []
    for x in range(int(max(0, x0)), int(min(W, x1))):
        t, b = st.top(x), st.bot(x); sp = (b - t) / 4.0
        if sp <= 0: continue
        ok = True
        for k in range(4):
            y = int(round(t + (k + 0.5) * sp))
            if not ink[max(0, y - 2):y + 3, x].any() or not ink[max(0, y - 2):y + 3, x].all(): ok = False; break
        if ok: out.append(x)
    return out


def anchored(x0: float, pent: int, staffs: list, claves: list, ink: np.ndarray, W: int) -> str | None:
    """why the signs starting at ``x0`` may be an armadura: a clave of the pentagrama ends shortly before them ('clave'), a bar line stands shortly before them ('barra'), or they start at the left
    edge of the image ('borde'); None = nothing before them explains an armadura (a lone alteracion of a note)"""
    if x0 <= 3.2 * SP: return "borde"
    for c in claves:
        if c["pentagrama"] == pent and -8 <= x0 - c["box"][2] <= 5 * SP: return "clave"
    if bar_columns(ink, staffs[pent], x0 - 4.5 * SP, x0 + 4): return "barra"
    return None
