# Copied from aitu-backend/ocr/lab/granular/det/figuras/predict.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""Predicts figuras sueltas (single notes and chords in no beamed group). ``Detector.detect(img, staffs)`` -> the contract of ``det/README.md`` section 10.

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m aitu_backend.ocr.granular.det.figuras.predict --run rules --tiles val|--crops-of val|--images a.png ...

The heads, palos and grupos come from the finished detector of Grupos (``det/grupos``, weights ``g234``; its output is cached per image under ``.../det/figuras/grupos-cache`` when ``--cache``
is given); the units are assembled by ``assemble.py``; hollow / filled and the ganchos are read by ``read.py`` (rules) or ``readnet.py`` (a small network); every figura passes ``rules.py`` before
it is written."""
from __future__ import annotations
from aitu_backend.ocr.weights import det as _weights  # noqa: E402
import argparse, copy, json, sys, time
from pathlib import Path
import cv2, numpy as np
from . import assemble as A, ink as I, read as RD, rules as RU
from ..claves import rules as CR

SP = 24.0
OUT = Path("/mnt/ssd2/aimpromptu/ocr/granular/det/figuras")
WEIGHTS = _weights("figuras")
SMALL_FRAC = 0.9
HOLE_MIN = 40   # px: the white area at the middle of a hollow head (blanca, redonda): 5th percentile of the real ones 36, median 185; the specks of a filled head stay under 20
FIG = {0: 4, 1: 8, 2: 16, 3: 32, 4: 64}
SUB = {1: "redonda", 2: "blanca", 4: "negra", 8: "corchea", 16: "semicorchea", 32: "fusa-o-semifusa", 64: "fusa-o-semifusa"}


def to_grupos_staffs(staffs):
    from ..grupos.staffs import Staffs
    lines = []
    for s in staffs:
        ls = []
        for k in range(5):
            row = s.cols[k]; ok = np.nonzero(~np.isnan(row))[0]
            ls.append((float(ok[0]), float(row[ok[0]]), float(ok[-1]), float(row[ok[-1]])))
        lines.append(ls)
    return Staffs(lines)


def place_unit(ic, heads):
    """[(pentagrama, place, ledger lines needed, found)] of the heads"""
    return [ic.place(0.5 * (b[0] + b[2]), 0.5 * (b[1] + b[3]), True, 0.5 * (b[2] - b[0])) for b in heads]


def split_twins(cands):
    """two heads at the same height on the two sides of one palo, touching (the same note printed twice: ``same_note``): two units, each with its head and the one palo"""
    out = []
    for c in cands:
        if c["palo"] is None or len(c["heads"]) < 2: out.append(c); continue
        px = 0.5 * (c["palo"][0] + c["palo"][2]); hs = c["heads"]; twin = None
        for i in range(len(hs)):
            for j in range(i + 1, len(hs)):
                xi, xj = 0.5 * (hs[i][0] + hs[i][2]), 0.5 * (hs[j][0] + hs[j][2]); yi, yj = 0.5 * (hs[i][1] + hs[i][3]), 0.5 * (hs[j][1] + hs[j][3]); w = hs[i][2] - hs[i][0]
                if (xi - px) * (xj - px) < 0 and abs(yi - yj) <= 6 and 0.5 * w <= abs(xi - xj) <= 1.35 * w and twin is None: twin = (i, j)
        if twin is None: out.append(c); continue
        i, j = twin; a = [h for k, h in enumerate(hs) if k != j]; out += [{**c, "heads": a}, {**c, "heads": [hs[j]], "shared": True}]
    return out


def mark_same_note(figs, G, ic):
    """``same_note``: a head of a figura has another head at the same height beside it, touching (dx between half a head and 1.35 heads), a figura's, a grupo's or small: the same note printed twice. Both figuras get it"""
    allh = [c["box"] for c in G.get("cabezas", []) if c["score"] >= 0.3]
    for f in figs:
        for h in f["heads"]:
            b = h["box"]; w = b[2] - b[0]; cx, cy = 0.5 * (b[0] + b[2]), 0.5 * (b[1] + b[3])
            for o in allh:
                ox, oy = 0.5 * (o[0] + o[2]), 0.5 * (o[1] + o[3])
                if abs(oy - cy) <= 6 and 0.5 * w <= abs(ox - cx) <= 1.35 * w and not (abs(ox - cx) < 3): f["same_note"] = True
    return figs


def coverage(G, figs, small, dropped, thr: float = 0.5):
    """where every head the Grupos network is sure of (score >= ``thr``) ended: in a grupo, a figura, ``small``, or ``dropped`` (with its rule); ``lost`` lists the heads that ended nowhere"""
    near = lambda a, b, t=9.0: abs(0.5 * (a[0] + a[2]) - 0.5 * (b[0] + b[2])) <= t and abs(0.5 * (a[1] + a[3]) - 0.5 * (b[1] + b[3])) <= t
    gh = [h for g in G.get("grupos", []) for m in g["members"] for h in m["heads"]]; fh = [h["box"] for f in figs for h in f["heads"]]; sh = [s["box"] for s in small]
    dh = [(h, d["rule"]) for d in dropped if d.get("heads") for h in d["heads"]]
    out = {"grupo": 0, "figura": 0, "small": 0, "dropped": 0, "lost": [], "dropped_by_rule": {}}; n = 0
    for c in G.get("cabezas", []):
        if c["score"] < thr: continue
        b = c["box"]; n += 1
        if any(near(b, h) for h in gh): out["grupo"] += 1
        elif any(near(b, h) for h in fh): out["figura"] += 1
        elif any(near(b, h) for h in sh): out["small"] += 1
        else:
            r = next((r for h, r in dh if near(b, h)), None)
            if r: out["dropped"] += 1; out["dropped_by_rule"][r] = out["dropped_by_rule"].get(r, 0) + 1
            else: out["lost"].append({"box": [round(float(v), 1) for v in b], "score": c["score"]})
    out["heads"] = n
    return out


def seconds(c, hb, pls):
    """two heads that touch on both sides of the palo (a second) are ONE place apart: when the places read from the ink say otherwise, the one read with less certainty (farther from a whole place) moves"""
    if c.get("palo") is None or len(hb) < 2: return pls
    px = 0.5 * (c["palo"][0] + c["palo"][2]); pls = [list(p) for p in pls]
    for i in range(len(hb)):
        for j in range(i + 1, len(hb)):
            xi, xj = 0.5 * (hb[i][0] + hb[i][2]), 0.5 * (hb[j][0] + hb[j][2]); yi, yj = 0.5 * (hb[i][1] + hb[i][3]), 0.5 * (hb[j][1] + hb[j][3])
            if pls[i][0] is None or pls[j][0] is None or (xi - px) * (xj - px) >= 0 or abs(yi - yj) > 0.9 * SP or pls[i][0] != pls[j][0]: continue
            hi, lo = (i, j) if yi < yj else (j, i)   # the upper head has the larger place
            if pls[hi][1] - pls[lo][1] == 1: continue
            fi, fj = abs(pls[hi][4] - round(pls[hi][4])), abs(pls[lo][4] - round(pls[lo][4]))
            if fi <= fj: pls[lo][1] = pls[hi][1] - 1
            else: pls[hi][1] = pls[lo][1] + 1
    return [tuple(p) for p in pls]


def build(img, staffs, G, reader, ic=None, thr_head=A.THR_HEAD):
    """the prediction dict from the Grupos output ``G``"""
    ic = ic or I.Ink(img, staffs)
    cands, small, dropped = A.units(img, staffs, G, ic, thr_head, ratio_small=not getattr(reader, "has_small", False))   # the network tells small heads when it can; else the size of the box against the median head
    for c in cands: c["heads"] = sorted(c["heads"], key=lambda b: 0.5 * (b[1] + b[3]))
    cands = split_twins(cands)
    cb_ = [c_["box"] for c_ in G.get("cabezas", []) if c_["score"] >= 0.5]; med_w = float(np.median([b[2] - b[0] for b in cb_])) if len(cb_) >= 3 else 30.5   # a head is small only when the network says so AND it is narrower than 0.9 of the median head of the image
    reads = reader.read(ic, cands); figs = []; icf = copy.copy(ic); icf.loose = ic.faint
    cands2, reads2 = [], []
    for c, rd in zip(cands, reads):   # a small head (the network, or the size of its box) is a nota de adorno: put apart, never a figura
        if rd.get("small") and float(np.mean(rd["small"])) > 0.5 and float(np.mean([b[2] - b[0] for b in c["heads"]])) < SMALL_FRAC * med_w: small += [{"box": b, "score": round(float(np.mean(rd["small"])), 3)} for b in c["heads"]]; c["small"] = True
    cands, reads = [c for c in cands if not c.get("small")], [r for c, r in zip(cands, reads) if not c.get("small")]
    for c, rd in zip(cands, reads):   # the heads of one palo with some hollow and some filled are two units (two voices that share the stem: the truth writes a figure per unit)
        hol = [h > 0.5 for h in rd["hollow"]]
        if len(hol) > 1 and any(hol) and not all(hol):   # a filled chord and a hollow head are two figuras: but a head is hollow in a filled chord only when it is clearly so (one open white area of a blanca's hole), not specks
            area = [RD.hole_area(ic, b) for b in c["heads"]]
            hol = [h and a >= HOLE_MIN for h, a in zip(hol, area)]
            rd = {**rd, "hollow": [0.05 if (h0 > 0.5 and not h) else h0 for h0, h in zip(rd["hollow"], hol)]}
        if len(hol) > 1 and any(hol) and not all(hol):
            for want in (True, False):
                idx = [i for i, h in enumerate(hol) if h == want]
                cands2.append({**c, "heads": [c["heads"][i] for i in idx]}); reads2.append({**rd, "hollow": [rd["hollow"][i] for i in idx]})
        else: cands2.append(c); reads2.append(rd)
    cands, reads = cands2, reads2
    work = list(zip(cands, reads))
    while work:
        c, rd = work.pop(0)
        hb = [RU.refine_head(ic, b) for b in c["heads"]]; pls = place_unit(ic, hb)
        pls = seconds(c, hb, pls)
        if any(p[0] is None for p in pls): dropped.append({"item": "figura", "rule": "no-pentagrama", "box": hb[0], "heads": hb, "score": c["score"]}); continue
        if any(b[1] < 1 or b[3] > ic.H - 1 for b in hb) and any(p[2] >= 1 for p in pls): dropped.append({"item": "figura", "rule": "cut-by-edge", "box": hb[0], "heads": hb, "score": c["score"]}); continue   # a head cut by the image's edge, far from its pentagrama: a note of the neighbour línea
        if any(p[2] >= 2 and p[3] == 0 for p in pls): dropped.append({"item": "figura", "rule": "no-ledger-lines", "box": hb[0], "heads": hb, "score": c["score"]}); continue   # a head far from its pentagrama with no ledger lines: a text, a metronome mark
        ph = float(np.mean(rd["hollow"])); hollow = ph > 0.5; hconf = max(ph, 1 - ph)
        palo, up = c["palo"], c["up"]; gb = None; n = 0; gconf = 1.0; broken = False; beam = None
        if palo is not None:   # the palo on its ink: centred, ended where the ink ends; a faint or broken one is kept (``palo_broken``), bridged from the head to its far end over the pieces
            pr, trimmed, reach = RU.refine_palo(ic, palo, up, hb)
            if pr is None:
                pr, trimmed, reach = RU.refine_palo(icf, palo, up, hb); broken = pr is not None   # faint print: the same walk on the fainter ink; a palo found only there is flagged
            if pr is None or trimmed:
                dropped.append({"item": "palo", "rule": "palo-broken" if pr is not None else "palo-no-ink", "box": palo, "score": c["score"], "kept": True}); broken = True
                pr = RU.bridge(ic, palo, up, hb, pr)
            if len(reach) < len(hb) and not (pr is None):   # heads the stem's ink does not reach: a head of the same column within 3 spaces of the stem's end stays in the chord, any other is a unit of its own (another voice, a stem the Grupos detector joined by mistake)
                px = 0.5 * (pr[0] + pr[2]); keep = set(reach)
                for i, h in enumerate(hb):
                    if i in keep: continue
                    hw = 0.5 * (h[2] - h[0]); hy = 0.5 * (h[1] + h[3]); gap = max(pr[1] - hy, hy - pr[3], 0.0)
                    if 0.25 * hw <= abs(px - 0.5 * (h[0] + h[2])) <= hw + 6 and gap <= 3.3 * SP: keep.add(i)
                reach = sorted(keep)
                if not reach: reach = list(range(len(hb)))   # no head reached by ink: the palo is the Grupos detector's, bridged
                if len(reach) < len(hb):
                    rest = [hb[i] for i in range(len(hb)) if i not in reach]; pk = A.ink_palo(ic, rest) or A.ink_palo(icf, rest)
                    work.append(({**c, "heads": rest, "palo": pk[0] if pk else None, "up": pk[1] if pk else None, "shared": False}, {**rd, "hollow": [rd["hollow"][i] for i in range(len(hb)) if i not in reach], "small": [], "g": rd["g"] if pk else None}))
                    hb = [hb[i] for i in reach]; pls = [pls[i] for i in reach]; rd = {**rd, "hollow": [rd["hollow"][i] for i in reach]}
            palo = pr
        if palo is None:
            if hollow: figure = 1; up = None
            else: figure = 4; up = None; broken = True; dropped.append({"item": "palo", "rule": "filled-no-palo", "box": hb[0], "score": c["score"], "kept": True})   # a printed note with no palo that can be seen: a negra, its palo broken by the print
        else:
            g = rd["g"]
            if g is not None and g[5] > 0.5: beam = float(g[5])   # looks like the end of a grupo's palo: flagged, never dropped (the Grupos detector is the judge)
            n = int(np.argmax(g[:5])) if g is not None else 0; gconf = float(g[n] / max(1e-6, g[:5].sum())) if g is not None else 0.5
            if hollow: figure, n = 2, 0
            else:
                figure = FIG[n]
                if n:
                    gb = RD.flag_box(ic, palo, up, hb)
                    if gb is not None and RU.gancho_cut(ic, gb, palo, hb):   # ink of the stroke goes on outside the box: the same measure in a wider window, taken when it holds the stroke whole
                        g2 = RD.flag_box(ic, palo, up, hb, wmul=1.9, Lmul=5.4)
                        if g2 is not None and g2[2] - g2[0] <= 1.4 * SP and not RU.gancho_cut(ic, g2, palo, hb): gb = g2
        heads = [{"box": [round(float(v), 1) for v in b], "place": int(p[1]), "hollow": bool(hollow)} for b, p in zip(hb, pls)]
        bs = [h["box"] for h in heads] + ([palo] if palo else []) + ([gb] if gb else [])
        box = [min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs), max(b[3] for b in bs)]
        f = {"box": [round(float(v), 1) for v in box], "heads": heads, "palo": [round(float(v), 1) for v in palo] if palo else None, "up": up, "ganchos": n, "gancho": [round(float(v), 1) for v in gb] if gb else None,
             "figure": figure, "subgrupo": "acorde" if len(heads) >= 2 else SUB[figure], "same_note": False, "pentagrama": int(pls[0][0]), "shared": bool(c.get("shared")), "palo_broken": bool(broken), "beam": beam,
             "score": round(float(c["score"] * hconf * gconf), 4)}
        figs.append(f)
    figs = mark_same_note(figs, G, ic)
    ok, bad = RU.filter_figuras(figs, ic, G)
    dropped += bad
    ok, en_grupo = apart_grupo(ok, G, img)
    return {"figuras": ok, "en_grupo": en_grupo, "small": small, "dropped": dropped, "coverage": coverage(G, ok + en_grupo, small, dropped)}


def bar_thick(img, palo, up, sides=(-1, 1), strict=False) -> int:
    """px of ink (staff lines in) in a column 8 to 14 px beside the palo's free end, the thicker side: 9 or more is a línea gruesa, less an accent or nothing"""
    ty = palo[1] if up else palo[3]; best = 0; ink = img < 140
    for sgn in sides:
        rs = []
        for d in range(3 if strict else 8, 15):
            x = int(round((palo[0] if sgn < 0 else palo[2]) + sgn * d))
            if not 0 <= x < img.shape[1]: continue
            m = r = 0
            for v in ink[max(0, int(ty - 14)):int(ty + 15), x]: r = r + 1 if v else 0; m = max(m, r)
            rs.append(m)
        if rs: best = max(best, min(rs) if strict else sorted(rs)[len(rs) // 3])
    return best


def under_bar(img, f) -> bool:
    """a línea gruesa (ink 9 px thick or more in every column 3 to 14 px beside it) comes out of the palo, up to 1.6 spaces from its free end (a fingering digit may stand on the end) and 2 spaces or more from its heads"""
    x0, y0, x1, y1 = f["palo"]; hy = [0.5 * (h["box"][1] + h["box"][3]) for h in f["heads"]]
    for k in range(0, int(1.6 * SP), 4):
        q = [x0, y0 + k, x1, y1 - k]; y = q[1] if f["up"] else q[3]
        if min(abs(y - v) for v in hy) < 2 * SP: break
        if bar_thick(img, q, f["up"], (-1, 1), True) >= 9: return True
    return False


def apart_grupo(figs, G, img):
    """-> (figuras sueltas, the notes of a grupo that the Grupos detector missed). The second: a filled figura whose palo the reader says ends in a línea gruesa (``beam``; nearly all are grupos cut at the end of a línea), or a filled
    head with no palo whose column stands inside the x range of a predicted grupo's líneas gruesas, within 6 spaces of them (a member whose palo is too faint). Never lost: they go to ``en_grupo``."""
    ok, out = [], []
    for f in figs:
        hollow = any(h["hollow"] for h in f["heads"]); why = None
        if not hollow and f["palo"] and f["ganchos"] >= 1 and bar_thick(img, f["palo"], f["up"], (-1,), True) >= 9: why = "beam"   # a gancho hangs on the right of its palo: thick ink on the left of its end is a línea gruesa
        elif not hollow and f["palo"] and f["ganchos"] == 0 and f["score"] < 0.4 and under_bar(img, f): why = "beam"
        elif not hollow and (f.get("beam") or 0) > 0.5 and f["palo"] and bar_thick(img, f["palo"], f["up"]) >= 9: why = "beam"
        elif not hollow and f["palo"] is None and len(f["heads"]) == 1:
            b = f["heads"][0]["box"]; hx, hy = 0.5 * (b[0] + b[2]), 0.5 * (b[1] + b[3])
            for g in G.get("grupos", []):
                pts = [q for pl in g.get("polys", []) for q in pl["points"]]
                if not pts or g["score"] < 0.05: continue
                xs, ys = [q[0] for q in pts], [q[1] for q in pts]
                hs = [0.5 * (h[1] + h[3]) for m in g["members"] for h in m["heads"]]   # the head lies on the side of the bars where the grupo's heads are
                below = sum(h > np.mean(ys) for h in hs) >= 0.5 * max(1, len(hs))
                gap = hy - max(ys) if below else min(ys) - hy
                if min(xs) + 6 < hx + 0.5 * (b[2] - b[0]) and hx - 0.5 * (b[2] - b[0]) < max(xs) - 6 and 0 < gap < 6 * SP: why = "under-grupo"
        (out if why else ok).append({**f, "en_grupo": why} if why else f)
    return ok, out


class Detector:
    def __init__(self, run: str = "rules", device: str = "cuda", gr_run: str = "g234"):
        from ..grupos import predict as GP
        self.gr = GP.Detector(GP.weights_of(gr_run), device); self.device = device
        from . import readnet
        self.reader = readnet.RuleRead() if run == "rules" else readnet.NetReader(run, device)

    def grupos(self, img, staffs, gstaffs=None):
        return self.gr.predict(img, staffs=gstaffs if gstaffs is not None else (to_grupos_staffs(staffs) if staffs else None))

    def more_heads(self, img, G, zoom: float = 1.35, thr: float = 0.7, enlarged_heads=None):
        """``G`` with the heads that the Grupos network only sees when the image is enlarged (the notes of a small pentagrama: redondas of 19 px high): a sure head there that no head of ``G`` covers is added.
        ``enlarged_heads``: the ``cabezas`` of a Grupos read already made on the image enlarged by ``zoom`` (``cv2.resize`` cubic; pixels of the enlarged image); given, the enlarged image is not read again (speed only)"""
        from ..grupos import predict as GP
        found = []
        if enlarged_heads is not None: found = [{"box": list(c["box"]), "score": c["score"]} for c in enlarged_heads]
        else:
            big = cv2.resize(img, None, fx=zoom, fy=zoom, interpolation=cv2.INTER_CUBIC); W = big.shape[1]; step = 1000
            for x0 in range(0, max(1, W), step):   # in pieces 1000 px wide with 160 px of margin: little GPU memory
                a0, a1 = max(0, x0 - 160), min(W, x0 + step + 160); sub = big[:, a0:a1]
                if sub.shape[1] < 32: continue
                for c in GP.decode(self.gr.raw(sub), sub, find=False, repair=False)["cabezas"]:
                    cx = a0 + 0.5 * (c["box"][0] + c["box"][2])
                    if x0 <= cx < x0 + step: found.append({"box": [c["box"][0] + a0, c["box"][1], c["box"][2] + a0, c["box"][3]], "score": c["score"]})
        cb = [dict(c) for c in G.get("cabezas", [])]; n = 0
        for c in found:
            if c["score"] < thr: continue
            b = [v / zoom for v in c["box"]]; x, y, w, h = 0.5 * (b[0] + b[2]), 0.5 * (b[1] + b[3]), b[2] - b[0], b[3] - b[1]
            near = [o for o in cb if abs(0.5 * (o["box"][0] + o["box"][2]) - x) < 0.6 * w and abs(0.5 * (o["box"][1] + o["box"][3]) - y) < 0.45 * h]
            if any(o["score"] >= 0.5 or any(abs(o["box"][0] - k[0]) < 2 and abs(o["box"][1] - k[1]) < 2 for g in G.get("grupos", []) for m in g["members"] for k in m["heads"]) for o in near): continue
            cb = [o for o in cb if o not in near]; cb.append({"box": [round(v, 1) for v in b], "score": c["score"], "big": True}); n += 1
        return {**G, "cabezas": cb, "heads_big": n}

    def detect(self, img: np.ndarray, staffs=None, grupos: dict | None = None, gstaffs=None, enlarged_heads=None) -> dict:
        """``img`` grey uint8 at 24 px per space; ``staffs`` list of ``claves.rules.Staff`` (the OCR's, the segmenter's or None: found on the image); ``grupos`` = a cached output of the Grupos
        detector; ``gstaffs`` = the ``grupos.staffs.Staffs`` of the image for the Grupos detector (default: made from ``staffs``)"""
        if staffs is None: staffs = CR.find_staffs(img)
        G = grupos if grupos is not None else self.grupos(img, staffs, gstaffs)
        G = self.more_heads(img, G, enlarged_heads=enlarged_heads)
        d = build(img, staffs, G, self.reader)
        d["grupos_n"] = len(G.get("grupos", [])); d["heads_big"] = G["heads_big"]
        return d


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--run", default="rules"); ap.add_argument("--tiles", default=""); ap.add_argument("--crops-of", default=""); ap.add_argument("--crops", default=""); ap.add_argument("--images", nargs="*", default=[])
    ap.add_argument("--device", default="cuda"); ap.add_argument("--threads", type=int, default=3); ap.add_argument("--out", default=""); ap.add_argument("--cache", default=str(OUT / "grupos-cache"))
    ap.add_argument("--no-cache", action="store_true"); ap.add_argument("--only-pdfs", default=""); ap.add_argument("--read-test-once", action="store_true"); ap.add_argument("--gr-run", default="g234")
    ap.add_argument("--no-ocr-staffs", action="store_true", help="the staff lines found on the image (``claves.rules.find_staffs``) instead of the OCR's")
    a = ap.parse_args(argv)
    if "test" in (a.tiles, a.crops_of) and not a.read_test_once:
        print("refused: granular test is read once, by the orchestrator (--read-test-once)", file=sys.stderr); return 2
    import torch
    from . import known as K
    from ..grupos import staffs as GS
    from ... import tiles as T
    torch.set_num_threads(a.threads); cv2.setNumThreads(1)
    det = Detector(a.run, a.device, a.gr_run); base = Path(a.out) if a.out else OUT / a.run.replace(",", "+"); only = tuple(x for x in a.only_pdfs.split(",") if x); timing = {}

    def run(items, name, cache_name):
        d = base / name; d.mkdir(parents=True, exist_ok=True); cd = Path(a.cache) / a.gr_run / cache_name; cd.mkdir(parents=True, exist_ok=True); t0 = time.time(); n = 0
        for i, path, st, gst in items:
            im = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
            if im is None: print("cannot read", path, file=sys.stderr); continue
            G = None; cf = cd / f"{i.replace('/', '_')}.json"
            if not a.no_cache and cf.is_file(): G = json.loads(cf.read_text())
            if st is None and not a.no_ocr_staffs: st = None
            sts = st if st is not None else CR.find_staffs(im)
            if G is None:
                G = det.grupos(im, sts, gst)
                if not a.no_cache: cf.write_text(json.dumps(G))
            (d / f"{i}.json").write_text(json.dumps(det.detect(im, sts, G))); n += 1
        dt = time.time() - t0
        return {"images": n, "seconds": round(dt, 2), "ms_per_image": round(1000 * dt / max(1, n), 1), "device": a.device}
    if a.tiles:
        items = []
        for s in K.tile_samples(a.tiles):
            if only and s["crop"].split("__p0")[0] not in only: continue
            o, _ = T.load_ocr(s["crop"]); img_path = T.TILES / s["tile"]
            if o and "staffs" in o and not a.no_ocr_staffs:
                tb = s["tile_box"]; W = tb[2] - tb[0]; st = CR.staffs_for_tile(s["crop"], tb, W); gst = GS.Staffs.of_ocr(o, tb[0], tb[1])
            else: st = gst = None
            items.append((s["id"], img_path, st, gst))
        timing["tiles"] = {"split": a.tiles, **run(items, f"tiles-{a.tiles}", f"tiles-{a.tiles}")}
    if a.crops_of or a.crops:
        ids = K.crops_of(a.crops_of) if a.crops_of else a.crops.split(","); items = []
        for c in ids:
            if only and c.split("__p0")[0] not in only: continue
            o, _ = T.load_ocr(c); path = T.CROPS / T._crop_rows()[c]["image"]
            if o and "staffs" in o and not a.no_ocr_staffs: im = cv2.imread(str(path), 0); st = CR.staffs_from_ocr(o, im.shape[1]); gst = GS.Staffs.of_ocr(o)
            else: st = gst = None
            items.append((c, path, st, gst))
        timing["crops"] = {"split": a.crops_of, **run(items, f"crops-{a.crops_of}" if a.crops_of else "crops", f"crops-{a.crops_of}" if a.crops_of else "crops")}
    if a.images:
        timing["images"] = run([(Path(p).stem, p, None, None) for p in a.images], "images", "images")
    base.mkdir(parents=True, exist_ok=True); (base / f"timing-{a.device}.json").write_text(json.dumps(timing, indent=1)); print(json.dumps(timing))
    return 0


if __name__ == "__main__":
    sys.exit(main())
