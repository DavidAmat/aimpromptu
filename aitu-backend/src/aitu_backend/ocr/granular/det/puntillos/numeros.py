# Copied from aitu-backend/ocr/lab/granular/det/puntillos/numeros.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""The numeros of tuplets, found where they must be: on the beam side of a grupo (the finished detector of grupos gives its líneas gruesas and its palos), centred on it, a digit-shaped blob of ink or two
(``digits.py`` reads them one by one: any n from 2 to 48), with or without its bracket. A digit that stands by one head, off the middle of a grupo, in a row of digits, or by a text is told apart by its place.
(Round 3: the first method, the network's own number heat alone, took fingering rows and tempo marks for numbers and missed clean 3s of unseen PDFs.)

``find(img, nl, grupos, digit_reader, staffs, net_items=None)`` -> (numeros, dropped): numeros in the contract's format (``box``, ``n``, ``n_prob``, ``bracket``, ``grupo``, ``pentagrama``, ``score``).
Rules measured on the truth of train + val (158 numbers on grupos): the number is 0.9 to 1.9 spaces tall, 0.4 to 1.7 spaces per digit wide; its centre is within 0.6 of the grupo's half width + 1 space of the grupo's centre;
it stands 0 to 2.4 spaces beyond the beam's outer edge; no other digit group within 3.5 spaces on its level in a row of three or more (fingering)."""
from __future__ import annotations
import cv2, numpy as np
from . import digits as DG, rules as R

SP = 24.0
SURE, LIKELY, LIKELY_FINGER = 0.95, 0.6, 0.8   # the user (2026-12-11): a number is given only when it surely belongs to a grupo; unsure = no number
UPRIGHT_RULE = True   # an upright single digit with no bracket is fingering (the ablation of the cross-validation turns it off)
DIG_H = (0.4 * SP, 1.95 * SP)


def find_bracket(nl, nb):
    """the bracket of a tuplet: straight thin horizontal lines left and right of the number on its middle level (a run of at least 0.7 spaces within +-2 px, at most 4 px thick, starting within 0.8 spaces of the number),
    with the end hook (a vertical tick of 5 px or more at the far end) on at least one side; a slur's arc drifts and has no hook. -> box or None"""
    H, W = nl.shape; ym = int((nb[1] + nb[3]) / 2); sides = []
    for side in (-1, 1):
        x = int(nb[0] - 2) if side < 0 else int(nb[2] + 2); best = None
        for dy in range(-4, 5):
            y = ym + dy
            if y < 2 or y >= H - 2: continue
            gap = 0; run = 0; x_end = None; k = 0
            while k < int(3.6 * SP):
                xx = x + side * k
                if xx < 0 or xx >= W: break
                if nl[y - 1:y + 2, xx].any():
                    if x_end is None and k > 0.8 * SP: break
                    run += 1; x_end = xx; gap = 0
                else:
                    gap += 1
                    if x_end is not None and gap > 3: break
                    if x_end is None and k > 0.8 * SP: break
                k += 1
            if x_end is not None and run >= 0.7 * SP and (best is None or run > best[0]): best = (run, x_end, y)
        if best is None: continue
        run, x_end, y = best
        # the line must be thin and straight: its columns near the middle hold ink in few rows
        xm = (x + x_end) // 2; col = nl[max(0, y - 8):y + 9, xm]
        if int(col.sum()) > 5: continue
        hook = False
        for xx in range(min(x_end, x_end - side * 3), max(x_end, x_end - side * 3) + 1):
            if 0 <= xx < W and int(nl[max(0, y - 10):y + 11, xx].sum()) >= 6 + 1: hook = True
        sides.append((x_end, hook))
    if not sides or not (len(sides) == 2 or any(h for _, h in sides)): return None
    xs = [x for x, _ in sides]; x0, x1 = min(xs + [nb[0]]), max(xs + [nb[2]])
    return [float(x0), float(nb[1] - 2), float(x1), float(nb[3] + 2)]


def find_bracket_slant(nl, nb, reach: float = 5.0):
    """as ``find_bracket``, for the bracket that slants with the línea gruesa: on each side a thin line (5 px at most) followed pixel by pixel from 0.1 to 1.4 spaces off the number, straight (within 1.6 px of a line), 0.5 spaces
    long or more, with its end hook (a vertical tick, the ink of a column grows by 5 px or more). Both sides, with one slope, and a hook on each. -> box or None"""
    H, W = nl.shape; ym = (nb[1] + nb[3]) / 2; out = []
    for side in (-1, 1):
        x0 = int(nb[0] - 3) if side < 0 else int(nb[2] + 3); best = None
        for st in range(0, int(1.4 * SP), 2):
            xs = x0 + side * st
            if not 2 <= xs < W - 2: break
            for dy in range(-14, 15, 2):
                y = int(ym + dy)
                if not 14 <= y < H - 14 or not nl[y, xs]: continue
                pts = []; yy = y; x = xs; hook = False
                while 2 <= x < W - 2 and len(pts) < int(reach * SP):
                    a = yy
                    while a > yy - 14 and a > 0 and nl[a - 1, x]: a -= 1
                    b = yy
                    while b < yy + 14 and b < H - 1 and nl[b + 1, x]: b += 1
                    t = b - a + 1
                    if t > 5:
                        hook = t >= 8 and len(pts) >= int(0.45 * SP); break
                    yy = (a + b) / 2; pts.append((x, yy)); yy = int(round(yy)); x += side
                    if not nl[yy, x]:
                        c = [q for q in (yy - 1, yy + 1, yy - 2, yy + 2) if 0 <= q < H and nl[q, x]]
                        if not c: break
                        yy = c[0]
                if not hook or len(pts) < 0.5 * SP: continue
                px, py = np.array(pts).T; k, c0 = np.polyfit(px, py, 1)
                if np.abs(py - (k * px + c0)).max() > 1.6 or abs(k) > 0.6: continue
                if best is None or len(pts) > best[0]: best = (len(pts), float(x), float(k), float(py[0]))
            if best: break
        if best is None: return None
        out.append(best)
    if abs(out[0][2] - out[1][2]) > 0.2: return None
    return [min(out[0][1], nb[0]), float(nb[1] - 2), max(out[1][1], nb[2]), float(nb[3] + 2)]


def find_bracket_over(nl, nb, reach: float = 1.5):
    """a bracket ABOVE or BELOW the number (not beside it): one thin straight horizontal line (4 px at most) 0.2 to 1.5 spaces off the digits, 2.2 spaces long or more, covering the number's middle, with its end hook (a
    vertical tick of 6 px or more) at one end at least. -> box or None"""
    H, W = nl.shape; cx = int((nb[0] + nb[2]) / 2); best = None
    for sgn in (-1, 1):
        for dyp in range(int(0.2 * SP), int(reach * SP) + 1, 2):
            y = int(nb[1] - dyp) if sgn < 0 else int(nb[3] + dyp)
            if not 6 <= y < H - 6: continue
            if not nl[y - 1:y + 2, cx - int(0.8 * SP):cx + int(0.8 * SP) + 1].any(axis=0).all(): continue
            def walk(step):
                x = cx; gap = 0; last = cx
                while 2 <= x < W - 2:
                    if nl[y - 1:y + 2, x].any(): last = x; gap = 0
                    else:
                        gap += 1
                        if gap > 3: break
                    x += step
                return last
            xl, xr = walk(-1), walk(1)
            if xr - xl < 2.2 * SP: continue
            xm = (xl + xr) // 2
            if int(nl[y - 6:y + 7, xm].sum()) > 5: continue
            cys = []   # the line is straight: the centre of its ink in every column of the run stays within 1.5 px of one level (a slur's flat top is not: it drifts, and its ends curve away instead of hooking)
            for xx in range(xl + 6, xr - 5, 3):
                col = np.nonzero(nl[y - 5:y + 6, xx])[0]
                if len(col): cys.append(y - 5 + col.mean())
            if len(cys) < 8 or np.ptp(cys) > 3.0: continue
            hook = any(int(nl[max(0, y - 12):y + 13, x].sum()) >= 6 + 1 for x in (list(range(xl, xl + 4)) + list(range(xr - 3, xr + 1))))
            if hook and (best is None or xr - xl > best[0]): best = (xr - xl, xl, xr, y)
    if best is None: return None
    _, xl, xr, y = best
    return [float(min(xl, nb[0])), float(min(nb[1], y)), float(max(xr, nb[2])), float(max(nb[3], y))]


def find_bracket_any(nl, nb):
    """a bracket beside the number: level, or slanting with the línea gruesa (the bracket above or below the number, ``find_bracket_over``, only rescues a number that stands under no grupo: a slur's flat top looks like it)"""
    return find_bracket(nl, nb) or find_bracket_slant(nl, nb)


def edge_at(g, x: float, up: bool) -> float:
    """the y of the outer edge of the líneas gruesas of a grupo at ``x`` (the beams slant: the number is centred on the beam, not on its highest corner)"""
    polys = g.get("polys", [])
    if not polys:
        ys = [t[1] for t in g.get("tips", [])]
        return (min(ys) if up else max(ys)) if ys else (g["box"][1] if up else g["box"][3])
    xs = [p[0] for poly in polys for p in poly]; x = min(max(x, min(xs)), max(xs)); out = []
    for poly in polys:
        for k in range(len(poly)):
            a, b = poly[k], poly[(k + 1) % len(poly)]
            if (a[0] - x) * (b[0] - x) <= 0 and a[0] != b[0]: out.append(a[1] + (b[1] - a[1]) * (x - a[0]) / (b[0] - a[0]))
            elif a[0] == b[0] == x: out += [a[1], b[1]]
    if not out: return _edge(g, up)
    return min(out) if up else max(out)


def _edge(g, side_up: bool):
    ys = [p[1] for poly in g.get("polys", []) for p in poly]
    if not ys: ys = [t[1] for t in g.get("tips", [])] or [g["box"][1] if side_up else g["box"][3]]
    return min(ys) if side_up else max(ys)


def _split_wide(img, lab, q):
    """a blob that is two digits that touch (wider than tall): the two halves' fields"""
    x0, y0, x1, y1, i = q; w, h = x1 - x0, y1 - y0; i = i if isinstance(i, tuple) else (i,)
    if w > 1.2 * h and w > 0.9 * SP and h >= 0.6 * SP:
        xm = (x0 + x1) // 2; out = []
        for a, b in ((x0, xm), (xm, x1)):
            m = np.isin(lab[y0:y1, a:b], i).astype(np.uint8); ink = (1.0 - img[y0:y1, a:b].astype(np.float32) / 255.0) * cv2.dilate(m, np.ones((3, 3), np.uint8))
            ys, xs = np.nonzero(m)
            if len(ys) < 8: return None
            out.append(DG.field(np.clip(ink[ys.min():ys.max() + 1, xs.min():xs.max() + 1] / max(0.2, ink.max()), 0, 1)))
        return out
    return None


def find(img: np.ndarray, nl: np.ndarray, grupos: list, reader, staffs=None, net_items=None, lw: int = 3, ink=None):
    """``reader`` = (net, device); ``net_items`` = the candidates of the network (cls 1) used as a mild second opinion"""
    net, device = reader; out, dropped, cands, blobs = [], [], [], []
    nl = DG.clean_for_digits(nl, ink, lw)
    H, W = nl.shape
    for g in grupos:
        if not isinstance(g, dict) or g.get("up") is None or g.get("members", 0) < 2: continue
        gb = g["box"]; up = g["up"]; e0, e1 = edge_at(g, gb[0], up), edge_at(g, gb[2], up)
        beam_reg = [gb[0] - 0.9 * SP, min(e0, e1) - 3.6 * SP, gb[2] + 0.9 * SP, max(e0, e1) + 0.3 * SP] if up else [gb[0] - 0.9 * SP, min(e0, e1) - 0.3 * SP, gb[2] + 0.9 * SP, max(e0, e1) + 3.6 * SP]
        head_reg = [gb[0] - 0.9 * SP, gb[3] - 0.3 * SP, gb[2] + 0.9 * SP, gb[3] + 3.6 * SP] if up else [gb[0] - 0.9 * SP, gb[1] - 3.6 * SP, gb[2] + 0.9 * SP, gb[1] + 0.3 * SP]   # the other side: the heads' (a number may stand there)
        reg = [min(beam_reg[0], head_reg[0]), min(beam_reg[1], head_reg[1]), max(beam_reg[2], head_reg[2]), max(beam_reg[3], head_reg[3])]
        reg = [max(0, reg[0]), max(0, reg[1]), min(W, reg[2]), min(H, reg[3])]
        if reg[2] - reg[0] < 10 or reg[3] - reg[1] < 10: continue
        cs, lab, (X0, Y0) = DG.comps_of(nl, reg, 8)
        cs = [q for q in cs if DIG_H[0] <= q[3] - q[1] <= DIG_H[1] and q[2] - q[0] <= 2.2 * SP]
        if not cs: continue
        # the labels' window is (X0, Y0)-based: shift the boxes into the label image's own pixels for the readers
        L = lambda q: (q[0] - X0, q[1] - Y0, q[2] - X0, q[3] - Y0, q[4])
        sub = img[Y0:, X0:]
        fields, owners = [], []
        for k, q in enumerate(cs):
            two = _split_wide(sub, lab, L(q))
            if two is not None: fields += two; owners += [k, k]
            else: fields.append(DG.blob_field(sub, lab, q[4], [q[0] - X0, q[1] - Y0, q[2] - X0, q[3] - Y0])); owners.append(k)
        P = DG.read(net, fields, device); owners = np.array(owners)
        per = []   # per blob: list of (digit, prob) or None when it is no digit
        for k in range(len(cs)):
            rows = P[owners == k]
            if len(rows) == 0 or rows[:, 10].max() > 0.5 or rows[:, :10].max(1).min() < 0.5: per.append(None); continue
            per.append([(int(r[:10].argmax()), float(r[:10].max())) for r in rows])
        order = sorted(range(len(cs)), key=lambda k: cs[k][0]); groups = []
        for k in order:
            if per[k] is None: continue
            for grp in groups:
                l = cs[grp[-1]]
                if cs[k][0] - l[2] <= 0.65 * SP and abs((cs[k][1] + cs[k][3]) / 2 - (l[1] + l[3]) / 2) <= 0.45 * SP: grp.append(k); break
            else: groups.append([k])
        for grp in groups:
            digs = [d for k in grp for d in per[k]]
            if len(digs) > 3: continue
            nn = int("".join(str(d) for d, _ in digs)); box = [min(cs[k][0] for k in grp), min(cs[k][1] for k in grp), max(cs[k][2] for k in grp), max(cs[k][3] for k in grp)]
            blobs.append({"n": nn, "p": float(np.mean([p for _, p in digs])), "box": [float(v) for v in box], "ndig": len(digs), "g": g, "src": "blob"})
    # the network's own peaks (what it saw as a number) are candidates too: the place decides, the digits are read from the blobs when they read, else by the network
    from types import SimpleNamespace
    from . import known as K
    nlobj = SimpleNamespace(nl=nl, lw=lw, ink=None)
    for it in (net_items or []):
        if it["cls"] != 1 or it["score"] < 0.15 or not it.get("n"): continue
        tb = K.tight_number(nlobj, it["box"], pad=2, join=0.5)
        if tb is None: continue
        for g in grupos:
            if isinstance(g, dict) and g.get("up") is not None and g.get("members", 0) >= 2:
                blobs.append({"n": int(it["n"]), "p": float(it["score"]) * float(it.get("n_prob", 0.5)) ** 0.5, "box": [float(v) for v in tb], "ndig": len(str(it["n"])), "g": g, "src": "net"})
    for d in blobs:
        g = d["g"]; gb = g["box"]; up = g["up"]; gcx, ghw = (gb[0] + gb[2]) / 2, (gb[2] - gb[0]) / 2
        b = d["box"]; cx = (b[0] + b[2]) / 2; off = abs(cx - gcx) / (0.6 * ghw + SP)
        edge = edge_at(g, cx, up); gap = (edge - b[3]) / SP if up else (b[1] - edge) / SP
        hgap = ((b[1] - gb[3]) / SP) if up else ((gb[1] - b[3]) / SP)   # the same on the heads' side of the grupo
        head_side = not (-0.8 <= gap <= 2.4) and (-1.0 <= hgap <= 2.4)   # a number on the heads' side of the grupo (the beams are on the other)
        if head_side: gap = hgap
        net_pos = max([it["score"] for it in (net_items or []) if it["cls"] == 1 and _iou(it["box"], b) > 0.15] + [0.0])
        row = [o for o in blobs if o["src"] == "blob" and o is not d and _iou(o["box"], b) < 0.3 and abs(((o["box"][1] + o["box"][3]) - (b[1] + b[3])) / 2) <= 0.8 * SP and abs((o["box"][0] + o["box"][2]) / 2 - cx) <= 3.5 * SP and o["g"] is g]
        reasons = []
        if not (2 <= d["n"] <= 48): reasons.append("n")
        if off > 1.0: reasons.append("off-centre")
        if not (-0.8 <= gap <= 2.4): reasons.append("gap")
           # a digit by the heads is a fingering unless the network sees a number there and it is centred and tall
        stack = [o for o in blobs if o["src"] == "blob" and o is not d and _iou(o["box"], b) < 0.3 and abs((o["box"][0] + o["box"][2]) / 2 - cx) <= 0.7 * SP and 0.7 * SP <= abs((o["box"][1] + o["box"][3]) / 2 - (b[1] + b[3]) / 2) <= 2.4 * SP and o["ndig"] == 1]
        if stack and d["ndig"] == 1: reasons.append("stacked-digits")
        if head_side and (off > 0.5 or (b[3] - b[1]) < 1.0 * SP or d["p"] < 0.7 or not (net_pos >= 0.3 or (d["n"] == g.get("members") and not row and not stack))): reasons.append("head-side")
        row = [o for o in blobs if o["src"] == "blob" and o is not d and _iou(o["box"], b) < 0.3 and abs(((o["box"][1] + o["box"][3]) - (b[1] + b[3])) / 2) <= 0.8 * SP and abs((o["box"][0] + o["box"][2]) / 2 - cx) <= 5.5 * SP]
        near1 = [o for o in row if o["ndig"] == 1 and abs((o["box"][0] + o["box"][2]) / 2 - cx) <= (3.2 if o["n"] == d["n"] else 5.5) * SP]
        if len(row) >= 2 or (near1 and d["ndig"] == 1): reasons.append("row-of-digits")
        if (b[3] - b[1]) < 0.9 * SP: reasons.append("small")
        cands.append({"box": b, "n": d["n"], "p": d["p"], "g": g, "geom": max(0.0, 1.0 - 0.5 * off), "gap": gap, "off": off, "reasons": reasons, "side_up": up, "src": d["src"]})
    # one candidate per box (the grupo that suits best), then the network's second opinion
    cands.sort(key=lambda c: -(c["p"] * c["geom"] * (0 if c["reasons"] else 1)))
    for c in cands:
        if any(_iou(c["box"], o["box"]) > 0.3 for o in out): continue
        if c["reasons"]: dropped.append({"item": "numero", "rule": ",".join(c["reasons"]), "box": [round(v, 1) for v in c["box"]], "score": round(c["p"] * c["geom"], 4), "n": c["n"]}); continue
        net_pos = max([it["score"] for it in (net_items or []) if it["cls"] == 1 and _iou(it["box"], c["box"]) > 0.15] + [0.0])
        br = find_bracket(nl, c["box"])
        score = c["p"] * c["geom"] * (0.7 + 0.3 * net_pos)
        out.append({"box": [round(v, 1) for v in c["box"]], "n": c["n"], "n_prob": round(c["p"], 3), "bracket": [round(v, 1) for v in br] if br else None, "grupo": [round(v, 1) for v in c["g"]["box"]],
                    "pentagrama": R.near_pentagrama(staffs, c["box"], 7.0) if staffs else None, "score": round(score, 4), "net": round(net_pos, 3)})
    return out, dropped


def _iou(a, b):
    w = min(a[2], b[2]) - max(a[0], b[0]); h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0: return 0.0
    i = w * h; return i / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - i)


def sure(d: dict, p: float, br, g) -> bool:
    """the number surely belongs to a grupo: the classifier is sure, or it is likely and the grupo has as many notes as the number says and the number stands on its middle (or in a bracket)"""
    if p >= SURE: return True
    if p < (LIKELY_FINGER if d["n"] <= 5 else LIKELY) or g is None or g.get("members") != d["n"]: return False
    b, gb = d["box"], g["box"]; off = abs((b[0] + b[2]) / 2 - (gb[0] + gb[2]) / 2)
    return br is not None or off <= max(0.25 * (gb[2] - gb[0]), 0.5 * SP)


def find_clf(img: np.ndarray, nl: np.ndarray, grupos: list, reader, staffs, lw: int, ink, clf, thr_keep: float = 0.35, net_items=None):
    """Round 4: every group of digits near a pentagrama is judged by the classifier "number of a grupo" (``numclf.py``: a 5 x 5 spaces window + the place and count numbers), then the hard rules of the contract:
    n = 1 never; n = 2 or 4 only with a bracket or a very sure classifier; a digit with no grupo near is a numero only with a bracket. -> (numeros, dropped) (score = the classifier's probability)"""
    from . import numclf as NC
    net, device = clf
    nlc = DG.clean_for_digits(nl, ink, lw); gs = NC.groups_of(img, nlc, reader, staffs)
    wins, feats, br_of, gr_of = [], [], [], []
    for k, d in enumerate(gs):
        b = d["box"]; br = find_bracket_any(nl, b); g = NC.best_grupo(b, grupos)[0]
        f = NC.features(b, d["n"], d["ndig"], d["p"], gs, grupos, br is not None, 0.0, k, d.get("blobs"), d.get("slant", 0.0)); f[20] = 0.0
        wins.append(NC.window(img, b)); feats.append(f); br_of.append(br); gr_of.append(g)
    # the first network's own number peaks that no group of digits explains (a digit that touches a slur or a beam is no blob of its own): candidates too, n read by the network
    from types import SimpleNamespace
    from . import known as K
    nlobj = SimpleNamespace(nl=nl, lw=lw, ink=None)
    for it in (net_items or []):
        if it["cls"] != 1 or it["score"] < 0.3 or not it.get("n") or any(_iou(it["box"], d["box"]) > 0.25 for d in gs): continue
        tb = K.tight_number(nlobj, it["box"], pad=2, join=0.5)
        if tb is None or any(_iou(tb, d["box"]) > 0.25 for d in gs): continue
        d = {"n": int(it["n"]), "p": float(it["score"]) * float(it.get("n_prob", 0.5)) ** 0.5, "ndig": len(str(it["n"])), "box": [float(v) for v in tb], "blobs": gs[0].get("blobs") if gs else None, "slant": NC.slant(nlc, tb)}
        gs.append(d); b = d["box"]; br = find_bracket_any(nl, b); g = NC.best_grupo(b, grupos)[0]
        f = NC.features(b, d["n"], d["ndig"], d["p"], gs, grupos, br is not None, 0.0, len(gs) - 1, d.get("blobs"), d.get("slant", 0.0)); f[20] = 0.0
        wins.append(NC.window(img, b)); feats.append(f); br_of.append(br); gr_of.append(g)
    P = NC.score(net, wins, feats, device); out, dropped = [], []
    order = sorted(range(len(gs)), key=lambda k: -P[k])
    for k in order:
        d, p, br, g = gs[k], float(P[k]), br_of[k], gr_of[k]
        br = br or find_bracket_any(nl, d["box"]); br_over = None if br is not None else find_bracket_over(nl, d["box"])
        if p < thr_keep: continue
        reasons = []
        if not (2 <= d["n"] <= 48): reasons.append("n")
        if d["n"] in (2, 4) and not (br is not None or p >= 0.8): reasons.append("n2-4-needs-proof")
        if d.get("dot_piece"): reasons.append("dot-on-digit")   # a dot touching a digit (a staccato over a fingering): never a tuplet's number
        if g is None and br is None and br_over is None and not ((d.get("slant", 0.0) >= 0.12 and p >= 0.9) or (d["ndig"] >= 2 and p >= 0.8)): reasons.append("no-grupo-no-bracket")
        if UPRIGHT_RULE and br is None and d["ndig"] == 1 and d.get("slant", 0.0) < 0.05 and not (br_over is not None and g is None): reasons.append("upright")   # an UPRIGHT single digit with no bracket is fingering (97 % of the upright digits of the train pages are; 87 % of the tuplets' numbers lean)   # a digit over no grupo is a numero with a bracket, or italic and very sure, or two digits (fingering is one)
        if br is None and d["ndig"] == 1 and d["n"] <= 9:   # fingering is a cloud of single digits (a row, a stack, 1 2 3 around the beam); a tuplet's number stands alone (or in its bracket)
            cx_, cy_ = (d["box"][0] + d["box"][2]) / 2, (d["box"][1] + d["box"][3]) / 2
            cloud = [o for o in gs if o is not d and o["ndig"] == 1 and abs((o["box"][0] + o["box"][2]) / 2 - cx_) <= 4.5 * SP and abs((o["box"][1] + o["box"][3]) / 2 - cy_) <= 1.6 * SP and o["box"] != d["box"]]
            if cloud: reasons.append("digit-cloud")
            dots_near = sum(1 for bl in (d.get("blobs") or []) if 0.5 * SP <= abs(bl[1] - cy_) <= 1.7 * SP and abs(bl[0] - cx_) <= 1.0 * SP and (bl[3] - bl[2]) <= 0.55 * SP and len(bl) > 5 and (bl[5] - bl[4]) <= 0.55 * SP)
            if dots_near and p < 0.99: reasons.append("dots-by-digit")   # staccato dots over or under a digit: a fingering
        if br is None and not (g is not None and p >= 0.98) and NC.text_neighbours(d["box"], d.get("blobs")) >= 2: reasons.append("text")   # digits among letters, parentheses and digits of a text (a tempo mark, a bar number)
        if (d["box"][3] - d["box"][1]) < 0.9 * SP: reasons.append("small")
        if not sure(d, p, br, g): reasons.append("unsure")
        if any(_iou(d["box"], o["box"]) > 0.3 for o in out): continue
        if reasons: dropped.append({"item": "numero", "rule": ",".join(reasons), "box": [round(v, 1) for v in d["box"]], "score": round(p, 4), "n": d["n"]}); continue
        out.append({"box": [round(v, 1) for v in d["box"]], "n": d["n"], "n_prob": round(d["p"], 3), "bracket": [round(v, 1) for v in (br or br_over)] if (br or br_over) else None, "grupo": [round(v, 1) for v in g["box"]] if g else None,
                    "pentagrama": R.near_pentagrama(staffs, d["box"], 10.0) if staffs else None, "score": round(p, 4)})
    return out, dropped
