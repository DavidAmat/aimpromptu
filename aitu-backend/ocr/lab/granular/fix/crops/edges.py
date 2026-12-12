"""Cuts at the border of a pasaje crop (grey uint8, 24 px per staff space), from the image alone (3B.4.1, gate G4: "algunos crops cortan grupos o la mitad del pentagrama").

``find_flags(img) -> list[dict]``, one dict per finding: ``kind``, ``edge`` (top|bottom|left|right), ``confidence`` (high|medium|low), ``box`` [x0, y0, x1, y1] in crop pixels
(the evidence region) and ``note``. The kinds:

  pentagrama-top / pentagrama-bottom   a staff with fewer than five lines inside (the finder ``fix.pentagramas.detect.find_all`` ``cut``: 3-4 lines whose continuation leaves the image;
                                       or here 1-2 long lines at the edge and an evenly spaced partner); high: 4 lines inside and long, medium: 3, 2 lines / a line half cut: low
  cabeza-top / cabeza-bottom           a note head (an opened blob of head size) touching the edge; medium when its ink is connected (stem, ledger line) to one of the crop's staffs, else low
  grupo-top / grupo-bottom             a stem (thin vertical stroke, a head or a beam at its end) or a beam touching the edge
  grupo-left / grupo-right             kinds ``grupo-cortado`` (no bar line near the edge: the segmenter put a bar line inside a grupo: high), ``grupo-cruza-barra`` (a printed bar line near the
                                       edge and the beam continues on both sides of it: medium) or ``grupo-vecino`` (a bar line and the beam only beyond it, in the margin: low)

A beam = a stroke that survives an opening by a 7 px disk (a staff line, a stem, a slur are thinner), 7-18 px thick vertically (0.3-0.75 space), traced inwards from the edge column
through at most 5 broken columns; it must be traced for at least 20 px.
"""

from __future__ import annotations

import cv2
import numpy as np

from lab.granular.fix.pentagramas import detect as D

OPEN = 9
BEAM_MIN, BEAM_MAX = 9, 20
BEAM_LEN = 20
BAR_FRAC = 0.9


def _dark(img: np.ndarray) -> np.ndarray:
    return (img < 128).astype(np.uint8)


def hlines(dark: np.ndarray) -> np.ndarray:
    """the long horizontal strokes (an opening by a 60 px row: staff lines; a ledger line is shorter, a beam is thicker but also long)"""
    return cv2.morphologyEx(dark, cv2.MORPH_OPEN, np.ones((1, 60), np.uint8))


def line_thickness(dark: np.ndarray, hl: np.ndarray | None = None) -> float:
    """median thickness in px of the long horizontal strokes (the staff lines dominate them: 10 or more per column against a beam or two); 3 px when there are none"""
    hl = hlines(dark) if hl is None else hl
    H, W = hl.shape
    vals = []
    for x in range(0, W, 6):
        vals += [b - a + 1 for a, b in _runs(hl[:, x])]
    return float(np.median(vals)) if vals else 3.0


def static_staffs(hl: np.ndarray, items):
    """the straight staffs of a crop too narrow for the finder (< 12 spaces): five evenly spaced rows (10-32 px, residual <= 15 %) that are long strokes over >= 60 % of the width and are not
    a line of a finder item -> [(5, W) float32 lines]"""
    H, W = hl.shape
    prof = hl.mean(1)
    cs = [(a + b) / 2.0 for a, b in _runs(prof >= 0.6)]
    out = []
    i = 0
    while i + 4 < len(cs):
        v = np.array(cs[i:i + 5])
        d = (v[4] - v[0]) / 4.0
        if 10 <= d <= 32 and np.abs(v - (v[0] + d * np.arange(5))).max() <= 0.15 * d:
            if not any(not np.isnan(it["cols"][k, W // 2]) and abs(it["cols"][k, W // 2] - y) < 4 for it in items for k in range(5) for y in v):
                out.append(np.repeat(v[:, None], W, 1).astype(np.float32))
            i += 5
        else:
            i += 1
    return out


def static_cuts(hl: np.ndarray, items, cut):
    """the straight staffs cut by the top / bottom edge in a crop too narrow for the finder: 3-4 evenly spaced long rows whose next line would be off the image -> [cut dict]"""
    H, W = hl.shape
    prof = hl.mean(1)
    cs = [(a + b) / 2.0 for a, b in _runs(prof >= 0.6)]
    taken = [it["cols"][k, W // 2] for it in items for k in range(5)] + [c["cols"][k, W // 2] for c in cut for k in range(5)]
    taken = [t for t in taken if not np.isnan(t)]
    out = []
    for m in (4, 3):
        for i in range(len(cs) - m + 1):
            v = np.array(cs[i:i + m])
            d = (v[-1] - v[0]) / (m - 1)
            if not (10 <= d <= 32 and np.abs(v - (v[0] + d * np.arange(m))).max() <= 0.15 * d):
                continue
            if any(abs(t - y) < 4 for t in taken for y in v):
                continue
            top = v[0] - d < 4.0 and i == 0
            bot = v[-1] + d > H - 5.0 and i + m == len(cs)
            if not (top or bot):
                continue
            if top:
                lines = np.array([v[0] - (5 - m) * d + d * k for k in range(5)])
            else:
                lines = np.array([v[0] + d * k for k in range(5)])
            out.append({"side": "top" if top else "bottom", "cols": np.repeat(lines[:, None], W, 1).astype(np.float32), "x0": 0.0, "x1": float(W - 1), "space": float(d), "nvis": m, "static": True})
            taken += list(v)
    return out


def kernel_for(tl: float) -> int:
    """the opening kernel: wider than the staff lines (a line crossing a stem or a bar line is a plus that a 7 px disk fits when the strokes are 5 px); at least 7"""
    k = max(OPEN, int(round(1.9 * tl)) + 1)
    return k + 1 - k % 2


def _opened(dark: np.ndarray, k: int = OPEN) -> np.ndarray:
    return cv2.morphologyEx(dark, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))


def _runs(col: np.ndarray):
    """[(y0, y1 inclusive)] of the runs of ones in a 1-D array"""
    if not col.any():
        return []
    d = np.diff(np.concatenate([[0], col.astype(np.int8), [0]]))
    return list(zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1) - 1))


def staff_lines(items, cut, W, H):
    """[(5, W) lines with nan outside, complete?] of the crop's staffs, y inside the image only for the visible lines"""
    out = [(it["cols"], True) for it in items]
    out += [(c["cols"], False) for c in cut]
    return out


def trace_beams(op: np.ndarray, lo: int = BEAM_MIN):
    """beams touching the LEFT edge of ``op``: [{y0, y1 at the edge, xend, ok, ys}]: traced inwards while a run of 7-18 px overlaps the last centre (slope up to 3 px a column)"""
    H, W = op.shape
    res = []
    x0 = 2
    for (a, b) in _runs(op[:, x0]):
        if not lo <= b - a + 1 <= BEAM_MAX:
            continue
        cy = (a + b) / 2.0
        miss, ok, x = 0, 0, x0
        ys = [(x0, cy)]
        th = [b - a + 1]
        while x + 1 < W and miss <= 5 and x - x0 < 160:
            x += 1
            best = None
            for (c, d) in _runs(op[:, x]):
                if c - 3 <= cy <= d + 3 and lo <= d - c + 1 <= BEAM_MAX:
                    m = (c + d) / 2.0
                    if best is None or abs(m - cy) < abs(best[0] - cy):
                        best = (m, d - c + 1)
            if best is not None and abs(best[0] - cy) <= 3:
                cy = best[0]
                th.append(best[1])
                ok += 1
                miss = 0
                ys.append((x, cy))
            else:
                miss += 1
        xend = ys[-1][0]
        n = min(len(ys), 48)  # a beam is straight and as thick all along; a slur bends and tapers
        xs_ = np.array([p[0] for p in ys[:n]], float)
        cs_ = np.array([p[1] for p in ys[:n]], float)
        straight = float(np.abs(cs_ - np.polyval(np.polyfit(xs_, cs_, 1), xs_)).max()) if n >= 3 else 9.0
        tstd = float(np.std(th[:n]))
        res.append({"y0": int(a), "y1": int(b), "xend": int(xend), "ok": ok, "cy": float(ys[0][1]), "straight": straight, "tstd": tstd, "ys": ys})
    return [r for r in res if r["xend"] - x0 >= BEAM_LEN - 2 and r["ok"] >= BEAM_LEN * 0.7 and r["straight"] <= 2.0 and r["tstd"] <= 1.5]


def bar_lines(dark: np.ndarray, staves, x_lo: int, x_hi: int):
    """x of the thin vertical strokes over the height of a staff (first to fifth line) in the columns [x_lo, x_hi): [(x, width)]"""
    H, W = dark.shape
    found = []
    for cols, _ in staves:
        ok = np.flatnonzero(~np.isnan(cols[0]))
        if ok.size == 0:
            continue
        frac = np.zeros(W)
        for x in range(max(x_lo, 0), min(x_hi, W)):
            xx = int(np.clip(x, ok[0], ok[-1]))
            y0, y4 = cols[0, xx], cols[4, xx]
            r0, r1 = int(round(max(y0, 0))), int(round(min(y4, H - 1)))
            if r1 - r0 < 40:
                continue
            frac[x] = dark[r0:r1 + 1, x].mean()
        hit = frac >= BAR_FRAC
        for a, b in _runs(hit):
            if b - a + 1 <= 16:
                found.append((float((a + b) / 2.0), int(b - a + 1)))
    return found


def _stems_top(dark, d):
    """thin vertical strokes touching the TOP edge (>= 1.5 spaces long, <= 9 px wide): [{x0, x1, len}]"""
    H, W = dark.shape
    L = np.zeros(W, int)
    for x in range(W):
        c = dark[:, x]
        n = 0
        while n < H and c[n]:
            n += 1
        L[x] = n
    return [{"x0": int(a), "x1": int(b), "len": int(np.median(L[a:b + 1]))} for a, b in _runs(L >= int(1.5 * d)) if b - a + 1 <= 9]


def _head_blobs_top(op):
    """opened blobs touching rows 0-1: ([{x0, x1, y1, w, h, area, i}], label image)"""
    n, lab, stats, _ = cv2.connectedComponentsWithStats(op, connectivity=8)
    out = []
    for i in range(1, n):
        x, y, w, h, area = stats[i]
        if y <= 1:
            out.append({"x0": int(x), "x1": int(x + w - 1), "y1": int(y + h - 1), "w": int(w), "h": int(h), "area": int(area), "i": i})
    return out, lab


def _uniform(m: np.ndarray, rect) -> tuple[float, float]:
    """(median, std) of the cross-section thickness of a blob along its long axis (the mask rotated so that the minAreaRect is axis aligned; the ends, 15 % each, left out): a beam is as thick all
    along, a slur end tapers"""
    (cx, cy), (rw, rh), ang = rect
    M = cv2.getRotationMatrix2D((cx, cy), ang, 1.0)
    r = cv2.warpAffine(m, M, (m.shape[1], m.shape[0]), flags=cv2.INTER_NEAREST)
    ys, xs = np.nonzero(r)
    if xs.size == 0:
        return 0.0, 99.0
    r = r[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    prof = r.sum(0) if r.shape[1] >= r.shape[0] else r.sum(1)
    n = len(prof)
    core = prof[int(0.15 * n):max(int(0.15 * n) + 1, int(0.85 * n))]
    return float(np.median(core)), float(np.std(core))


def _text_like(dark_stats, cx, cy, d, skip) -> bool:
    """the lettering around a point: three or more other small dark components (a letter: 8-40 px high, 5-45 px wide) within 3 spaces along x and 1.2 spaces along y (Ped., a word, a number)"""
    n = 0
    for i, (x, y, w, h, a) in enumerate(dark_stats):
        if i == 0 or i == skip:
            continue
        if 8 <= h <= 40 and 5 <= w <= 45 and abs(x + w / 2 - cx) <= 3 * d and abs(y + h / 2 - cy) <= 1.2 * d:
            n += 1
    return n >= 3


def _own_ink(dark, staves, tl):
    """(label image of the dark ink without the staff lines, the set of its labels that touch a staff line row of the crop's staffs): the ink of a stem, a beam, a ledger line that is
    connected to a staff of the crop, against the ink of the neighbour línea (connected to its own staff, off the image)"""
    H, W = dark.shape
    er = dark.copy()
    lm = np.zeros((H, W), np.uint8)
    h = max(2, int(np.ceil(tl / 2.0)) + 1)
    for cols, _ in staves:
        for k in range(5):
            for x in np.flatnonzero(~np.isnan(cols[k])):
                y = int(round(cols[k, x]))
                er[max(0, y - h):min(H, y + h + 1), x] = 0
                if 0 <= y < H:
                    lm[max(0, y - h - 2):min(H, y + h + 3), x] = 1
    _, lab = cv2.connectedComponents(er, connectivity=8)
    touch = set(np.unique(lab[(lm > 0) & (er > 0)]).tolist()) - {0}
    return lab, touch


def top_flags(img, dark, op, items, cut, d, tl=3.0):
    """the flags of the TOP edge of ``img`` (the caller flips the image for the bottom)"""
    H, W = img.shape
    flags = []
    staves = staff_lines(items, cut, W, H)
    # 1. staffs cut at the top
    for c in cut:
        if c["side"] != "top":
            continue
        nv = c["nvis"]
        ln = (c["x1"] - c["x0"]) / c["space"]
        conf = "high" if nv == 4 and ln >= 20 else "medium" if nv >= 3 else "low"
        y_vis = float(np.nanmax(c["cols"][:, int((c["x0"] + c["x1"]) // 2)]))
        flags.append({"kind": "pentagrama", "edge": "top", "confidence": conf, "box": [int(c["x0"]), 0, int(c["x1"]), int(min(H - 1, y_vis + 6))],
                      "note": f"{nv} of 5 lines inside, {ln:.0f} spaces long"})
    flags += _partial_lines_top(img, items, cut, d)
    lab, touch = _own_ink(dark, staves, tl)
    # 2. heads and beams touching the edge: a head only when it is solid and its ink reaches a staff of the crop; a beam: connected = medium, else (the neighbour's) low
    blobs, blab = _head_blobs_top(op)
    for b in blobs:
        m = (blab == b["i"]).astype(np.uint8)
        ids = set(np.unique(lab[m > 0]).tolist()) - {0}
        own = bool(ids & touch)
        if b["w"] <= 1.8 * d and b["h"] <= 1.4 * d:
            if b["w"] < 16 or b["area"] < 120 or not own:
                continue
            cnt = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]
            c0 = max(cnt, key=cv2.contourArea)
            if cv2.contourArea(c0) / max(1.0, cv2.contourArea(cv2.convexHull(c0))) < 0.9:
                continue
            flags.append({"kind": "cabeza", "edge": "top", "confidence": "low", "box": [b["x0"], 0, b["x1"], b["y1"]], "note": f"head {b['w']}x{b['h']} touching the edge, ink connected to a staff"})
        else:
            cnt = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]
            (cx, cy), (rw, rh), ang = cv2.minAreaRect(max(cnt, key=cv2.contourArea))
            lo, hi = min(rw, rh), max(rw, rh)
            # a beam that is not connected to a staff of the crop is the neighbour's (or the top of a slur): not reported
            tm, ts = _uniform(m, cv2.minAreaRect(max(cnt, key=cv2.contourArea)))
            # a beam: >= 1 space long, a rectangle (not a tapering slur end), as thick all along
            if own and BEAM_MIN <= lo <= BEAM_MAX + 1 and hi >= d and 0.8 * lo * hi <= b["area"] <= 1.25 * lo * hi and ts <= 1.6 and tm >= BEAM_MIN - 1:
                flags.append({"kind": "grupo", "edge": "top", "confidence": "medium", "box": [b["x0"], 0, b["x1"], b["y1"]], "note": f"beam {lo:.0f}x{hi:.0f} touching the edge, ink connected to a staff of the crop"})
    # 3. stems touching the edge: only with a head or beam at the free end (an opened blob) and connected to a staff of the crop
    n2, lab_op, st, _ = cv2.connectedComponentsWithStats(op, connectivity=8)
    nd, lab_d, dst, _ = cv2.connectedComponentsWithStats(dark, connectivity=8)
    for s_ in _stems_top(dark, d):
        xm = (s_["x0"] + s_["x1"]) // 2
        ye = s_["len"]
        ids = set(np.unique(lab[0:ye, s_["x0"]:s_["x1"] + 1]).tolist()) - {0}
        if not ids & touch:
            continue
        near = [i for i in set(np.unique(lab_op[max(0, ye - 12):ye + 14, max(0, xm - 14):xm + 15]).tolist()) - {0} if st[i][4] >= 200]
        if not near:
            continue
        # the end blob must be a solid head (or a beam), and the stem must not be a letter of a word
        ok = False
        for i in near:
            mi = (lab_op == i).astype(np.uint8)
            cnts = cv2.findContours(mi, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]
            c0 = max(cnts, key=cv2.contourArea)
            sol = cv2.contourArea(c0) / max(1.0, cv2.contourArea(cv2.convexHull(c0)))
            w_, h_ = st[i][2], st[i][3]
            if sol >= 0.88 and 12 <= min(w_, h_) and max(w_, h_) <= 3 * d:
                ok = True  # a solid head
            elif max(w_, h_) >= d:
                tm, ts = _uniform(mi, cv2.minAreaRect(c0))
                if ts <= 1.6 and tm >= BEAM_MIN - 1:
                    ok = True  # a beam at the end of the stem
        sk = int(lab_d[min(H - 1, ye // 2), xm])
        if not ok or _text_like(dst, xm, ye, d, sk):
            continue
        flags.append({"kind": "grupo", "edge": "top", "confidence": "medium", "box": [s_["x0"], 0, s_["x1"], ye], "note": f"stem {ye} px long from the edge, head/beam at its end, connected to a staff of the crop"})
    return flags


def _partial_lines_top(img, items, cut, d):
    """1-2 long staff lines at the top edge (the finder needs 3): two lines a staff space apart at y <= 4, or one line half cut. -> flags (low, medium for two lines)"""
    H, W = img.shape
    ink, thin = D._ink(img)
    frac, dfr, xs = D._fractions(ink, thin)
    nb = len(xs)
    cands = [D._candidates(frac[:, b], dfr[:, b]) for b in range(nb)]
    flags = []
    explained = []
    for it in items:
        explained.append(it["cols"])
    for c in cut:
        explained.append(c["cols"])

    def covered(b, y):
        x = int(xs[b] + D.BLOCK // 2)
        for cols in explained:
            for k in range(5):
                if not np.isnan(cols[k, x]) and abs(cols[k, x] - y) <= 3:
                    return True
        return False

    two, one = [], []
    for b, cs in enumerate(cands):
        near = [c for c in cs if c[0] <= 4.0 and not covered(b, c[0])]
        if not near:
            continue
        y = near[0][0]
        partner = [c for c in cs if 10 <= c[0] - y <= 32 and abs((c[0] - y) - d) <= 0.2 * d + 3]
        (two if partner else one).append(b)
    for lst, kind in ((two, "two"), (one, "one")):
        if not lst:
            continue
        runs = []
        s = lst[0]
        p = lst[0]
        for b in lst[1:]:
            if b - p > 2:
                runs.append((s, p))
                s = b
            p = b
        runs.append((s, p))
        for a, b in runs:
            x0, x1 = int(xs[a]), int(xs[b] + D.BLOCK)
            need = 10 * d if kind == "two" else 0.5 * W
            if x1 - x0 < need:
                continue
            flags.append({"kind": "pentagrama", "edge": "top", "confidence": "medium" if kind == "two" else "low", "box": [x0, 0, x1, int(min(H - 1, 2 * d))],
                          "note": f"{'2 lines' if kind == 'two' else '1 line'} of a staff inside, {(x1 - x0) / d:.0f} spaces long"})
    return flags


def side_flags(img, dark, op, items, cut, d, lo=BEAM_MIN, tl=3.0):
    """grupo-cortado / cruza-barra / vecino at the LEFT edge (the caller flips the image for the right one)"""
    H, W = img.shape
    staves = staff_lines(items, cut, W, H)
    flags = []
    lab, touch = _own_ink(dark, staves, tl)
    lab_none = not staves  # no staff found: nothing to connect to
    for tb in trace_beams(op, lo):
        # a thick wobble of a staff line is no beam: the whole trace on a line row and not much thicker than the lines
        near = 0
        for (x, cy) in tb["ys"]:
            if any(not np.isnan(cols[k, x]) and abs(cols[k, x] - cy) <= 3.0 for cols, _ in staves for k in range(5)):
                near += 1
        if near >= 0.8 * len(tb["ys"]) and (tb["y1"] - tb["y0"] + 1) <= 2.2 * tl + 1:
            continue
        # a thick straight line across the whole width of the crop is a (bold) line, not a beam
        row = int(round(tb["cy"]))
        if abs(tb["ys"][-1][1] - tb["ys"][0][1]) <= 2 and op[max(0, row - 2):row + 3, :].any(0).mean() >= 0.85:
            continue
        bars = bar_lines(dark, staves, 0, int(1.9 * d)) if staves else []
        # a beam of the crop's own groups is connected (stems, heads) to a staff of the crop; the neighbour línea's beam in the margin is not
        ids = set()
        for (x, cy) in tb["ys"]:
            ids |= set(np.unique(lab[max(0, int(cy) - 3):int(cy) + 4, x]).tolist())
        own = bool((ids - {0}) & touch) or lab_none
        # the bar belongs to the compás' edge: the crop edge is the bar +- 1 space
        bar = min(bars, key=lambda t: abs(t[0] - d)) if bars else None
        box = [0, tb["y0"] - 4, tb["xend"], tb["y1"] + 4]
        oi = "" if own else " (not connected to a staff of the crop: the neighbour's?)"
        if bar is None:
            flags.append({"kind": "grupo-cortado", "edge": "left", "confidence": "high" if own else "medium", "box": box, "note": f"beam {tb['y1'] - tb['y0'] + 1} px thick touches the edge for {tb['xend']} px; no bar line near the edge{oi}"})
        elif tb["xend"] >= bar[0] + 8:
            flags.append({"kind": "grupo-cruza-barra", "edge": "left", "confidence": "medium" if own else "low", "box": box, "note": f"beam continues across the bar line at x={bar[0]:.0f} (edge at the bar +- 1 space){oi}"})
        else:
            flags.append({"kind": "grupo-vecino", "edge": "left", "confidence": "low", "box": box, "note": f"beam only in the margin beyond the bar line at x={bar[0]:.0f}{oi}"})
    return flags


def _flip_staves(items, cut, H, W, v=False, h=False):
    def tr(cols):
        c = cols.copy()
        if h:
            c = c[:, ::-1]
        if v:
            c = (H - 1 - c)[::-1]
        return c

    items2 = [dict(it, cols=tr(it["cols"])) for it in items]
    cut2 = [dict(c, cols=tr(c["cols"]), side="bottom" if c["side"] == "top" else "top") for c in cut]
    return items2, cut2


def find_flags(img: np.ndarray) -> list[dict]:
    if img.ndim == 3:
        img = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    H, W = img.shape
    items, cut = D.find_all(img)
    big = [it["space"] for it in items if it["space"] >= 19.5]
    d = float(np.median(big)) if big else 24.0
    out = []
    dark = _dark(img)
    hl = hlines(dark)
    tl = line_thickness(dark, hl)
    for cols in static_staffs(hl, items):  # a staff of a narrow crop: the finder wants 12 spaces; it counts as a complete staff here
        items.append({"cols": cols, "x0": 0.0, "x1": float(W - 1), "space": float((cols[4, 0] - cols[0, 0]) / 4.0), "static": True})
    cut = list(cut) + static_cuts(hl, items, cut)
    kk = kernel_for(tl)
    lo = max(BEAM_MIN, kk)
    op = _opened(dark, kk)
    for f in top_flags(img, dark, op, items, cut, d, tl):
        out.append(f)
    # bottom = top of the vertically flipped image
    imv = img[::-1].copy()
    darkv = _dark(imv)
    opv = _opened(darkv, kk)
    itv, cutv = _flip_staves(items, cut, H, W, v=True)
    for f in top_flags(imv, darkv, opv, itv, cutv, d, tl):  # (a cut staff that was at the bottom has side "top" here)
        y0, y1 = H - 1 - f["box"][3], H - 1 - f["box"][1]
        out.append(dict(f, edge="bottom", box=[f["box"][0], y0, f["box"][2], y1]))
    # left
    for f in side_flags(img, dark, op, items, cut, d, lo, tl):
        out.append(f)
    # right = left of the horizontally flipped image
    imh = img[:, ::-1].copy()
    darkh = _dark(imh)
    oph = _opened(darkh, kk)
    ith, cuth = _flip_staves(items, cut, H, W, h=True)
    for f in side_flags(imh, darkh, oph, ith, cuth, d, lo, tl):
        x0, x1 = W - 1 - f["box"][2], W - 1 - f["box"][0]
        out.append(dict(f, edge="right", box=[x0, f["box"][1], x1, f["box"][3]]))
    # the kind: pentagrama-top, cabeza-bottom, grupo-left ...
    for f in out:
        k = f["kind"]
        if k in ("pentagrama", "cabeza", "grupo"):
            f["kind"] = f"{k}-{f['edge']}"
    # a cut below the lowest hand staff, on the small staff of a footnote: the truth never writes it, so it is no fault of the crop: footnote-cortado, low
    hands = [float(np.nanmax(it["cols"][4])) for it in items if it["space"] >= 0.85 * d]
    if hands:
        hand_bot = max(hands)
        for f in out:
            if f["edge"] == "bottom" and f["kind"] in ("grupo-bottom", "cabeza-bottom") and f["box"][1] > hand_bot + d:
                f["kind"], f["confidence"] = "footnote-cortado", "low"
                f["note"] = "below the lowest hand staff (a footnote staff?): " + f["note"]
    return out
