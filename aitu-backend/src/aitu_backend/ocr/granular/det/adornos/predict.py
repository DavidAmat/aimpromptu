# Copied from aitu-backend/ocr/lab/granular/det/adornos/predict.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""Predicts notas de adorno (grace notes: single ones and beamed groups of them). ``Detector.detect(img, staffs)`` -> the contract of ``det/README.md`` section 11.

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m aitu_backend.ocr.granular.det.adornos.predict --tiles val|--crops-of val|--crops a,b|--images a.png ... [--out DIR]

How it works (no network of its own: the finished detectors read the image twice, at its size and enlarged by 1.35 so that a small head gets the size of a normal one):
1. ``det/grupos`` (g234) and ``det/figuras`` (f4a,f4b,f4c) on the image (G0, F0) and on the enlarged image (G1, F1, moved back to the original pixels): heads, palos, ganchos, grupos.
2. The size of every head against the normal heads of the same image (``sizes.py``): a unit (a figura or a grupo) whose heads are small is a nota de adorno candidate. A whole small pentagrama, or a run
   of more than 8, is ``in_time`` (``sm``: found, never an adorno).
3. The units come from the enlarged read when it has them (the small head looks normal there), else from the plain one; a small head with no unit goes to ``dropped`` (``small-no-unit``).
4. The slash (``slash.py``) and the alteraciones of each (``alteraciones`` detector r2) are added; every adorno passes ``rules.py`` (a box whole, tight, nothing of another pentagrama, a línea gruesa only where
   a palo comes out of it).
Output: ``{"adornos": [...], "grupos_de_adorno": [indexes in the Grupos output G0], "figuras_de_adorno": [indexes in the Figuras output F0], "small": [...], "dropped": [{item, rule, box, ...}]}``."""
from __future__ import annotations
import argparse, copy, json, sys, time
from pathlib import Path
import cv2, numpy as np
from . import common as C, sizes as SZ, alts as AL, rules as RU, after as AF
from ..figuras import predict as FP, ink as I, rules as FR, assemble as A, read as RD
from ..claves import rules as CR

SP = 24.0
CFG = {"small": 0.85, "tiny": 0.74, "tiny_unit": 0.78, "psmall": 0.5, "max_run": 8, "chain_gap": 2.5, "long_palo": 4.0}


def r1(b): return [round(float(v), 1) for v in b] if b is not None else None
def ctr(b): return 0.5 * (b[0] + b[2]), 0.5 * (b[1] + b[3])


def map_figuras(F: dict, f: float) -> dict:
    """the figuras of ``F`` (an output of ``figuras.predict.build``) with every coordinate multiplied by ``f``"""
    F = copy.deepcopy(F)
    for fg in F["figuras"] + F["en_grupo"]:
        fg["box"] = r1([v * f for v in fg["box"]])
        for h in fg["heads"]: h["box"] = r1([v * f for v in h["box"]])
        for k in ("palo", "gancho"):
            if fg.get(k): fg[k] = r1([v * f for v in fg[k]])
    for s in F["small"]: s["box"] = r1([v * f for v in s["box"]])
    return F


def unit_of_figura(fg, src, ic):
    return {"kind": "figura", "src": src, "members": [{"heads": [{"box": h["box"], "place": h["place"], "hollow": h.get("hollow")} for h in fg["heads"]], "palo": fg["palo"], "up": fg["up"], "ganchos": fg["ganchos"], "figure": fg["figure"],
                                                      "gancho": fg.get("gancho")}], "polys": [], "score": fg["score"], "pent": fg["pentagrama"], "flags": fg.get("flags", [])}


def dedupe(boxes, tx=6.0, ty=8.0):
    """a head the network gave twice (two boxes on one head) is one"""
    out = []
    for b in boxes:
        if not any(abs(ctr(b)[0] - ctr(o)[0]) <= tx and abs(ctr(b)[1] - ctr(o)[1]) <= ty for o in out): out.append(b)
    return out


def unit_of_grupo(g, gi, src, ic):
    ms = []
    for m in g["members"]:
        hb = [FR.refine_head(ic, b) for b in dedupe(m["heads"])]; pls = FP.place_unit(ic, hb); hs = []
        for b, p in zip(hb, pls): hs.append({"box": b, "place": int(p[1]) if p[1] is not None else 0, "pent": p[0]})
        ms.append({"heads": sorted(hs, key=lambda h: ctr(h["box"])[1]), "palo": m["palo"], "up": m.get("up"), "ganchos": {8: 1, 16: 2, 32: 3, 64: 4}.get(m["figure"], 1), "figure": m["figure"]})
    pents = [h["pent"] for m in ms for h in m["heads"] if h["pent"] is not None]
    bad = [("no-pentagrama" if p[0] is None else "no-ledger-lines") for m in g["members"] for p in FP.place_unit(ic, [FR.refine_head(ic, b) for b in dedupe(m["heads"])]) if p[0] is None or (p[2] >= 2 and p[3] == 0)]
    if any(not m["heads"] for m in ms): bad.append("member-no-head")   # a palo of the grupo with no head under it: not a grupo of notas de adorno as given
    return {"bad": bad[0] if bad else None, "kind": "grupo", "src": src, "gi": gi, "members": ms, "polys": g.get("polys", []), "score": g["score"], "pent": max(set(pents), key=pents.count) if pents else None, "flags": []}


def heads_of(u): return [h["box"] for m in u["members"] for h in m["heads"]]


def share(u, v, t: float = 7.0) -> bool:
    return any(abs(ctr(a)[0] - ctr(b)[0]) <= t and abs(ctr(a)[1] - ctr(b)[1]) <= t for a in heads_of(u) for b in heads_of(v))


def coverage(heads, out, dropped):
    """where every small head ended: in an adorno, in ``dropped`` (with its rule), or nowhere (``lost``: must be empty)"""
    near = lambda a, b, t=7.0: abs(ctr(a)[0] - ctr(b)[0]) <= t and abs(ctr(a)[1] - ctr(b)[1]) <= t
    ah = [h["box"] for a in out for m in a["members"] for h in m["heads"]]; res = {"small_heads": 0, "in_adorno": 0, "in_time": 0, "dropped": {}, "lost": []}
    it = [h["box"] for a in out if a["in_time"] for m in a["members"] for h in m["heads"]]
    for h in heads:
        if not h["small"]: continue
        res["small_heads"] += 1
        if any(near(h["box"], b) for b in ah): res["in_adorno"] += 1; res["in_time"] += any(near(h["box"], b) for b in it)
        else:
            r = next((d["rule"] for d in dropped if d.get("item") in ("head", "figura") and d.get("box") and (near(h["box"], d["box"]) or any(near(h["box"], q) for q in d.get("heads", [])))), None)
            if r: res["dropped"][r] = res["dropped"].get(r, 0) + 1
            else: res["lost"].append({"box": r1(h["box"]), "score": round(float(h["score"]), 3)})
    return res


class SmallReader:
    """the figuras reader for the heads already decided small, on the enlarged image: no ``small`` answer (the head network's small class would make ``hollow`` noise), hollow read on the ink of the head,
    the ganchos from the tip reader of ``tipnet.py`` when there is one (a slash does not make a gancho)"""
    def __init__(self, r, tip=None): self.r = r; self.has_small = True; self.tip = tip

    def read(self, ic, cands):
        out = self.r.read(ic, cands)
        for c, o in zip(cands, out):
            o["small"] = [0.0] * len(c["heads"]); o["hollow"] = [1.0 if RD.head_fill(ic, b) < 0.45 else 0.0 for b in c["heads"]]
        if self.tip is not None:
            idx = [i for i, c in enumerate(cands) if c["palo"] is not None]
            rs = self.tip.read(ic.img, [(0.5 * (cands[i]["palo"][0] + cands[i]["palo"][2]), cands[i]["palo"][1] if cands[i]["up"] else cands[i]["palo"][3], bool(cands[i]["up"])) for i in idx])
            for i, (g, sl) in zip(idx, rs): out[i]["g"] = np.concatenate([g, [0.0]]); out[i]["slash"] = sl
        return out


def merge_heads(G0, G1, ic, thr=0.3):
    """the heads of both reads: [{"box" (original pixels), "score", "w" (width: the plain read's when it has the head, else the enlarged one's), "src"}]; a head of both reads is one (the plain read's box)"""
    out = []
    for c in G0.get("cabezas", []):
        if c["score"] >= thr: out.append({"box": c["box"], "score": c["score"], "w": c["box"][2] - c["box"][0], "h": c["box"][3] - c["box"][1], "src": "g0", "box1": None})
    for c in G1.get("cabezas", []):
        if c["score"] < thr: continue
        x, y = ctr(c["box"]); m = next((o for o in out if abs(ctr(o["box"])[0] - x) <= 6 and abs(ctr(o["box"])[1] - y) <= 6), None)
        if m: m["box1"] = c["box"]; m["score"] = max(m["score"], c["score"])
        else: out.append({"box": c["box"], "score": c["score"], "w": c["box"][2] - c["box"][0], "h": c["box"][3] - c["box"][1], "src": "g1", "box1": c["box"]})
    for h in out:   # the size as on a staff of 24 px per space: a small pentagrama (an ossia, a part of another instrument) is not made of small notes
        x, y = ctr(h["box"]); p = ic.place(x, y)[0]; sp = float(ic.staffs[p].sp(x)) if p is not None else SP
        k = SP / max(sp, 8.0); h["sp"] = sp; h["w24"] = h["w"] * k; h["h24"] = h["h"] * k; h["pent"] = p
    return out


def build(img, staffs, G0, G1, reader, E, stE, s, ic=None, icE=None, cfg=None, alts=None, tip=None, force_small=None):
    """``G0`` / ``G1``: the Grupos output on the image / on the enlarged image ``E`` (original pixels; ``s`` = the enlargement); the figuras of the small heads are read on ``E`` by ``figuras.predict.build``.
    ``force_small`` (3B.4.9, default None = unchanged): head boxes (original pixels) already known small (the scene's ``small`` heads, read again on a zoomed tile): a head of this read within 7 px of one is small"""
    cfg = {**CFG, **(cfg or {})}; ic = ic or I.Ink(img, staffs); dropped = []
    heads = merge_heads(G0, G1, ic); ref = SZ.reference(heads, ic)
    ps = reader.read(ic, [{"heads": [h["box"]], "palo": None, "up": None} for h in heads]) if heads else []   # the head network's own answer on the plain image: small print or not
    for h, o in zip(heads, ps):
        h["ratio"] = max(h["w24"] / ref["all"], h["h24"] / ref["h"]); h["psmall"] = float(o["small"][0]) if o.get("small") else 0.0
        h["small_staff"] = h["sp"] < 0.88 * SP   # a small pentagrama: the head network (made for 24 px) says nothing there
        h["small"] = ((h["psmall"] > cfg["psmall"] and not h["small_staff"] and h["ratio"] <= cfg["small"]) or h["ratio"] <= cfg["tiny"])
        if force_small and not h["small"] and any(abs(ctr(h["box"])[0] - ctr(b)[0]) <= 7 and abs(ctr(h["box"])[1] - ctr(b)[1]) <= 7 for b in force_small): h["small"] = True
    for h in heads:   # a head that stands in the column of a normal head of the same pentagrama, a step or two from it, is a head of that note's chord (its box is narrowed by the overlap), not a nota de adorno
        if not h["small"]: continue
        for n in heads:
            if n is h or n["small"] or n["score"] < 0.5 or n["pent"] != h["pent"]: continue
            if abs(ctr(h["box"])[0] - ctr(n["box"])[0]) <= 0.6 * n["w"] and abs(ctr(h["box"])[1] - ctr(n["box"])[1]) <= 1.7 * n["sp"]:
                h["small"] = False; dropped.append({"item": "head", "rule": "chord-neighbour", "box": h["box"], "score": h["score"]}); break
    # grupos: the enlarged read first, the plain one for what it did not find; a grupo is an adorno when its heads are small
    gcand = []
    for src, G in (("g1", G1), ("g0", G0)):
        for gi, g in enumerate(G.get("grupos", [])):
            if g["score"] < 0.3: continue
            u = unit_of_grupo(g, gi, src, ic); SZ.rate(u, ref, G0, ic, heads)
            if u["bad"]: dropped.append({"item": "grupo", "rule": u["bad"], "box": g["box"], "heads": heads_of(u), "score": g["score"]}); continue
            if np.mean(u["small_flags"]) >= 0.5 or (u["ratio"] <= cfg["tiny_unit"] and not any(h["small_staff"] for h in heads if share(u, {"members": [{"heads": [{"box": h["box"]}]}]}))): gcand.append(u)
    gcand.sort(key=lambda u: (u["src"] != "g1", -u["score"])); chosen = []
    for u in gcand:
        if any(share(u, v) for v in chosen): continue
        chosen.append(u)
    taken = [hh for u in chosen for hh in heads_of(u)]
    # the other small heads: one unit each read on the enlarged image with the Grupos detector's palos
    sh = [h for h in heads if h["small"] and not any(abs(ctr(h["box"])[0] - ctr(t)[0]) <= 7 and abs(ctr(h["box"])[1] - ctr(t)[1]) <= 7 for t in taken)]
    Gs = {"cabezas": [{"box": [v * s for v in (h["box1"] or h["box"])], "score": max(h["score"], 0.6)} for h in sh], "palos": [{**p, "box": [v * s for v in p["box"]]} for p in G1.get("palos", [])
          if not any(A.same_palo([v * s for v in p["box"]], [v * s for v in m["palo"]]) for u in chosen for m in u["members"])], "grupos": []}
    Fs = map_figuras(FP.build(E, stE, Gs, SmallReader(reader, tip), icE), 1.0 / s)
    for d in Fs["dropped"]:
        if not (d.get("item") == "palo" and d.get("rule") == "no-heads"): dropped.append({**d, "stage": "figuras"})
    for fg in Fs["en_grupo"]: fg["flags"] = fg.get("flags", []) + ["beam-like"]; Fs["figuras"].append(fg)   # a small note whose palo ends in thick ink: a slash or a grupo the Grupos detector missed; kept, flagged
    for sm_ in Fs["small"]: dropped.append({"item": "head", "rule": "net-small", "box": sm_["box"], "score": sm_["score"]})
    slash = {}
    if tip is not None:   # the slash of every figura: the tip reader again on the final palo
        fp = [fg for fg in Fs["figuras"] if fg.get("palo")]
        for fg, (g, sl) in zip(fp, tip.read(E, [(0.5 * (fg["palo"][0] + fg["palo"][2]) * s, (fg["palo"][1] if fg["up"] else fg["palo"][3]) * s, bool(fg["up"])) for fg in fp])): fg["slash_p"] = sl
    keep = []
    for fg in Fs["figuras"]:   # a palo of more than 4 spaces from the heads to its tip that ends in thick ink (a línea gruesa) is a normal note's (a grace note's is 2 to 3.5): a note of a grupo the Grupos detector missed
        if fg.get("palo"):
            ys = [ctr(h["box"])[1] for h in fg["heads"]]; free = (min(ys) - fg["palo"][1]) if fg["up"] else (fg["palo"][3] - max(ys))
            if free <= cfg["long_palo"] * SP:   # the palo of the Grupos detector may stop short of the thick ink: follow the stem on the ink from the far head
                x = 0.5 * (fg["palo"][0] + fg["palo"][2]); y0 = min(ys) if fg["up"] else max(ys); rows, last = FR.track(ic, x, y0, y0 + (-1 if fg["up"] else 1) * 9 * SP, 3, heads=[h["box"] for h in fg["heads"]])
                if abs(last - y0) > cfg["long_palo"] * SP: fg["palo"] = [fg["palo"][0], min(fg["palo"][1], last) if fg["up"] else fg["palo"][1], fg["palo"][2], fg["palo"][3] if fg["up"] else max(fg["palo"][3], last)]; free = abs(last - y0)
            if free > cfg["long_palo"] * SP and FP.bar_thick(img, fg["palo"], fg["up"]) >= 9: dropped.append({"item": "figura", "rule": "long-palo", "box": fg["box"], "heads": [h["box"] for h in fg["heads"]], "score": fg["score"]}); continue
        keep.append(fg)
    Fs["figuras"] = keep
    units = chosen + [unit_of_figura(fg, "fs", ic) for fg in Fs["figuras"]]
    for u, fg in zip(units[len(chosen):], Fs["figuras"]): u["slash"] = (fg["slash_p"] > 0.5) if "slash_p" in fg else None
    for u in units:
        if "ratio" not in u: SZ.rate(u, ref, G0, ic, heads)
    place = lambda b: next((int(p[1]) for p in FP.place_unit(ic, [b]) if p[1] is not None), 0)
    units = AF.no_palo(AF.join_grupos(AF.join_chords(units, heads, place, dropped), img), dropped); AF.cues(units, img)
    # every small head ends in an adorno or in ``dropped``
    got = [hh for u in units for hh in heads_of(u)]
    for h in sh:
        if not any(abs(ctr(h["box"])[0] - ctr(t)[0]) <= 7 and abs(ctr(h["box"])[1] - ctr(t)[1]) <= 7 for t in got) and not any(d.get("rule") in ("net-small",) and abs(ctr(d["box"])[0] - ctr(h["box"])[0]) <= 7 for d in dropped if d.get("box")):
            dropped.append({"item": "head", "rule": "small-no-unit", "box": h["box"], "score": h["score"]})
    out = []
    for u in units:
        hb = heads_of(u); bs = hb + [m["palo"] for m in u["members"] if m["palo"]] + [m["gancho"] for m in u["members"] if m.get("gancho")]
        box = [min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs), max(b[3] for b in bs)]
        in_time = SZ.in_time(u, ref, cfg) or u.get("cue", False)
        out.append({"box": r1(box), "kind": u["kind"], "slash": (False if u["kind"] == "grupo" else u.get("slash")), "members": [{"heads": [{"box": r1(h["box"]), "place": h["place"]} for h in m["heads"]], "palo": r1(m["palo"]), "up": m["up"], "ganchos": m["ganchos"], "figure": m["figure"]}
                                                                              for m in sorted(u["members"], key=lambda m: np.mean([ctr(h["box"])[0] for h in m["heads"]]))],
                    "polys": [{"level": p.get("level", 1), "stub": p.get("stub", False), "points": [r1(q) for q in p["points"]]} for p in u["polys"]], "alteraciones": [], "pentagrama": u["pent"], "in_time": in_time,
                    "score": round(float(u["score"]), 4), "ratio": round(float(u["ratio"]), 3), "src": u["src"]})
    # a run of small notes is ``sm`` (the notes keep the time): more than 8 small heads in a chain of units each within 2.5 spaces of the next, in one pentagrama
    byp = {}
    for a in out: byp.setdefault(a["pentagrama"], []).append(a)
    for p, lst in byp.items():
        lst.sort(key=lambda a: a["box"][0]); chain = [lst[0]] if lst else []
        for a in lst[1:] + [None]:
            if a is not None and a["box"][0] - max(c["box"][2] for c in chain) <= cfg["chain_gap"] * SP: chain.append(a); continue
            if sum(len([h for m in c["members"] for h in m["heads"]]) for c in chain) > cfg["max_run"]:
                for c in chain: c["in_time"] = True; c["run_of"] = sum(len([h for m in c2["members"] for h in m["heads"]]) for c2 in chain)
            chain = [a] if a is not None else []
    # the same on the small HEADS (also the ones a rule put aside): more than 8 small heads in a chain of heads each within 2.5 spaces (edge to edge) of the next, in one pentagrama, are a run in time
    sm_h = sorted((h for h in heads if h["small"]), key=lambda h: (h["pent"] if h["pent"] is not None else -1, h["box"][0])); runs, cur = [], []
    for h in sm_h:
        if cur and h["pent"] == cur[-1]["pent"] and h["box"][0] - cur[-1]["box"][2] <= cfg["chain_gap"] * SP: cur.append(h)
        else:
            if len(cur) > cfg["max_run"]: runs.append(cur)
            cur = [h]
    if len(cur) > cfg["max_run"]: runs.append(cur)
    for r in runs:
        for a in out:
            if any(abs(ctr(h["box"])[0] - ctr(b["box"])[0]) <= 7 and abs(ctr(h["box"])[1] - ctr(b["box"])[1]) <= 7 for m in a["members"] for h in m["heads"] for b in r): a["in_time"] = True; a["run_of"] = len(r)
    if alts is not None: AL.assign(out, alts, [h["box"] for h in heads])
    gst = FP.to_grupos_staffs(staffs) if staffs else None; others = [h["box"] for h in heads if not h["small"]]; viol = {}
    for a in out:   # the hard rules on EVERY adorno: what can be put right is (polys no palo touches), the rest is flagged, never dropped
        cut = RU.fix_polys(a, ic, gst)
        if cut: dropped.append({"item": "polys", "rule": "poly-no-palo", "box": a["box"], "n": len(cut)})
        a["flags"] = RU.check(a, ic, gst, others)
        for f in a["flags"]: viol[f] = viol.get(f, 0) + 1
    gad = sorted({gi for gi, g in enumerate(G0.get("grupos", [])) for a in out if a["kind"] == "grupo" and share({"members": [{"heads": [{"box": h} for h in m["heads"]]} for m in g["members"]]}, {"members": a["members"]})})
    cov = coverage(heads, out, dropped)
    return {"adornos": out, "violations": viol, "coverage": cov, "grupos_de_adorno": gad, "small": [{"box": h["box"], "ratio": round(h["ratio"], 3)} for h in sh], "dropped": dropped}


class Detector:
    def __init__(self, run: str = "f4a,f4b,f4c", device: str = "cuda", gr_run: str = "g234", scale: float = C.SCALE, cfg=None, alt_run: str | None = "r2", tip_run: str | None = "a1"):
        from . import tipnet as TN
        self.tip = TN.TipReader(tip_run, device) if tip_run else None
        self.fd = FP.Detector(run, device, gr_run); self.scale = scale; self.cfg = cfg or {}
        if alt_run:
            from ..alteraciones.predict import Detector as AD
            self.alt = AD(alt_run, device)
        else: self.alt = None

    def grupos(self, img, staffs, gstaffs=None):
        return self.fd.grupos(img, staffs, gstaffs)

    def detect(self, img: np.ndarray, staffs=None, G0: dict | None = None, G1: dict | None = None, gstaffs=None, alts=None, F0: dict | None = None, force_small=None) -> dict:
        """``img`` grey uint8 at 24 px per space; ``staffs`` list of ``claves.rules.Staff`` (the OCR's, the segmenter's or None: found on the image); ``G0`` / ``G1``: cached outputs of the Grupos detector on
        the image / on the enlarged image (moved back to the original pixels)"""
        if staffs is None: staffs = CR.find_staffs(img)
        s = self.scale; E = C.enlarge(img, s); stE = C.scale_staffs(staffs, s, E.shape[1])
        if G0 is None: G0 = self.fd.grupos(img, staffs, gstaffs)
        if G1 is None: G1 = C.scale_G(self.fd.grupos(E, stE), 1.0 / s)
        ic = I.Ink(img, staffs); icE = I.Ink(E, stE)
        if alts is None and self.alt is not None: alts = self.alt.detect(img, staffs)["alteraciones"]
        d = build(img, staffs, G0, G1, self.fd.reader, E, stE, s, ic, icE, self.cfg, alts, self.tip, force_small)
        d["alts_raw"] = alts
        # which figuras of the Figuras detector's output (the same call the reader makes) are adornos: the reader takes them out
        if F0 is None: F0 = self.fd.detect(img, staffs, grupos=G0)   # ``F0``: the Figuras output already computed on this image and ``G0`` (speed only)
        ah = [h["box"] for a in d["adornos"] for m in a["members"] for h in m["heads"]]
        d["figuras_de_adorno"] = [i for i, f in enumerate(F0["figuras"]) if any(abs(ctr(h["box"])[0] - ctr(b)[0]) <= 7 and abs(ctr(h["box"])[1] - ctr(b)[1]) <= 7 for h in f["heads"] for b in ah)]
        return d


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--tiles", default=""); ap.add_argument("--crops-of", default=""); ap.add_argument("--crops", default=""); ap.add_argument("--images", nargs="*", default=[]); ap.add_argument("--out", default="")
    ap.add_argument("--device", default="cuda"); ap.add_argument("--threads", type=int, default=3); ap.add_argument("--only-pdfs", default=""); ap.add_argument("--read-test-once", action="store_true")
    ap.add_argument("--gr-run", default="g234"); ap.add_argument("--run", default="f4a,f4b,f4c"); ap.add_argument("--no-cache", action="store_true"); ap.add_argument("--cfg", default="{}"); ap.add_argument("--alt-run", default="r2"); ap.add_argument("--tip-run", default="a1")
    a = ap.parse_args(argv)
    if "test" in (a.tiles, a.crops_of) and not a.read_test_once:
        print("refused: granular test is read once, by the orchestrator (--read-test-once)", file=sys.stderr); return 2
    import torch
    from . import known as K, cache_g as CG
    torch.set_num_threads(a.threads); cv2.setNumThreads(1); C.cap_gpu()
    det = Detector(a.run, a.device, a.gr_run, cfg=json.loads(a.cfg), alt_run=a.alt_run or None, tip_run=a.tip_run or None); only = tuple(x for x in a.only_pdfs.split(",") if x); base = Path(a.out) if a.out else C.OUT / "pred"
    items = []
    if a.tiles: items += [(s["id"], s) for s in K.tile_samples(a.tiles) if not only or s["crop"].split("__p0")[0] in only]
    ids = K.crops_of(a.crops_of) if a.crops_of else a.crops.split(",") if a.crops else []
    items += [(c, "crop") for c in ids if not only or c.split("__p0")[0] in only]
    timing = {}
    for name, src in items:
        d = base / ("tiles-" + a.tiles if src != "crop" else "crops-" + (a.crops_of or "x")); d.mkdir(parents=True, exist_ok=True)
        im, st, gst = C.inputs_of_crop(name) if src == "crop" else C.inputs_of_tile(src); G0 = G1 = None
        f0, f1 = CG.cache_dir(a.gr_run, 1.0) / f"{name}.json", CG.cache_dir(a.gr_run, C.SCALE) / f"{name}.json"
        if not a.no_cache and f0.is_file() and f1.is_file(): G0, G1 = json.loads(f0.read_text()), json.loads(f1.read_text())
        fa = C.OUT / "acache" / ("tiles" if src != "crop" else "crops") / f"{name}.json"; alts = None
        if not a.no_cache and fa.is_file(): alts = json.loads(fa.read_text())
        t0 = time.time(); r = det.detect(im, st, G0, G1, gst, alts); timing[name] = round(time.time() - t0, 2)
        if alts is None and not a.no_cache and det.alt is not None: fa.parent.mkdir(parents=True, exist_ok=True); fa.write_text(json.dumps(r["alts_raw"]))
        (d / f"{name}.json").write_text(json.dumps(r)); torch.cuda.empty_cache()
    for im_path in a.images:
        im = cv2.imread(im_path, 0); r = det.detect(im, None); (base / "images").mkdir(parents=True, exist_ok=True); (base / "images" / f"{Path(im_path).stem}.json").write_text(json.dumps(r))
    print(json.dumps({"images": len(items) + len(a.images), "seconds": round(sum(timing.values()), 1)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
