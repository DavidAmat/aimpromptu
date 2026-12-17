# Copied from aitu-backend/ocr/lab/granular/det/puntillos/numclf.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""The classifier "number of a grupo" against "any other digit" (round 4: the place of a digit (``numeros.py``) cannot tell a tuplet's 3 from a fingering 3 over the middle of a grupo).

Candidates = every group of digits (1 to 3 digits read by ``digits.py``) near a pentagrama of the image. For each one:
- a WINDOW of 5 x 5 staff spaces around it (80 x 80 px, ink = 1 - grey / 255, paper normalised): the type (italic or upright), its weight, the bracket or the slur piece beside it, the línea gruesa and where it stands on it;
- 22 numbers (``features``): n, how many digits, the members of the nearest grupo of the finished detector, n == members, the distance to the middle of its línea gruesa (``off``), the gap to its outer edge, the side
  (beams' or heads'), a bracket, how many other digit groups stand near on the same level or above / below it, its height and width, the reader's confidence, the first network's number heat (0 when none).
A small CNN (own code and weights, no pretrained weight) joins the two and gives one probability.

Data (train crops only): positives = the numbers of the truth (box = a digit group of the reader that overlaps it) + drawn ones (a serif italic from ``fonts.py`` or a real glyph, pasted on the middle of a real grupo's línea
gruesa, with and without a bracket, n = its members most of the time); negatives = every other digit group of the train crops (thousands of fingerings: the truth is complete over notes joined by líneas gruesas), the hard ones
drawn too (an upright digit on the middle of a grupo; an italic digit over a loose head with no bracket; n = 1). A digit group that looks like a number but that the truth does not write (centred on the beam side of a grupo) is
ignored (weight 0).

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m aitu_backend.ocr.granular.det.puntillos.numclf --prep          # the cache of the train crops
    ... /mnt/ssd2/aimpromptu/ocr/granular/det/gpu_b.sh .venv/bin/python -m aitu_backend.ocr.granular.det.puntillos.numclf --train --run c1 [--hold-pdfs a,b]
Weights /mnt/ssd2/aimpromptu/ocr/models/det/puntillos/numclf/<run>/weights.pt."""
from __future__ import annotations
from aitu_backend.ocr.weights import det as _weights  # noqa: E402
import argparse, pickle, random, sys, time
from pathlib import Path
import cv2, numpy as np, torch, torch.nn as nn, torch.nn.functional as F
from . import digits as DG, known as K
from .fonts import font_glyph
from .data import warp_glyph, paste
from ... import tiles as T

SP = 24.0
CACHE = _weights("puntillos/numclf")
WIN = 80
NF = 24
READ_REJ, READ_MIN = 0.7, 0.3   # a blob is a digit when the reader's reject probability is at most READ_REJ and its best digit's probability is at least READ_MIN
cv2.setNumThreads(1)


# ------------------------------------------------------------------------------------------------ the candidates
def slant(nl: np.ndarray, box) -> float:
    """the slant of the ink in a box: tan of the lean of the strokes (italic digits lean right: ~0.2 to 0.4; upright ones ~0). On the train truths 87 % of the tuplets' numbers have 0.1 or more, 7 % of the fingering digits"""
    x0, y0, x1, y1 = [int(v) for v in box]; m = nl[max(0, y0):y1 + 1, max(0, x0):x1 + 1]; ys, xs = np.nonzero(m)
    if len(ys) < 20: return 0.0
    return float(-np.cov(xs, ys)[0, 1] / max(float(ys.var()), 1e-6))


def groups_of(img: np.ndarray, nl: np.ndarray, reader, staffs=None, reach: float = 6.5):
    """every group of digits of the image near a pentagrama: [{box, n, p, ndig}] (the blobs of ``nl`` (staff-line gaps filled, beams taken out) read by ``reader`` = (net, device); a blob that touches the next one
    at a digit's distance is one number; two digits that touch are cut in the middle)"""
    net, device = reader; H, W = nl.shape
    n, lab, st, cen = cv2.connectedComponentsWithStats(nl.astype(np.uint8), connectivity=8); cs = []
    for i in range(1, n):
        x, y, w, h, a = st[i]
        if a < 12 or not (0.4 * SP <= h <= 1.95 * SP) or w > 2.2 * SP: continue
        if staffs:
            cx, cy = x + w / 2, y + h / 2; ok = False
            for s in staffs:
                if s.x0 - 8 <= cx <= s.x1 + 8:
                    t, b = s.top(cx), s.bot(cx); sp = max(1.0, (b - t) / 4)
                    if t - reach * sp <= cy <= b + reach * sp: ok = True; break
            if not ok: continue
        cs.append((int(x), int(y), int(x + w), int(y + h), i))
    if not cs: return []
    cs = DG.merge_pieces(cs); tiny = {k: any(st[l][2] <= 0.5 * SP and st[l][3] <= 0.5 * SP for l in (q[4] if isinstance(q[4], tuple) else (q[4],))) and len(q[4] if isinstance(q[4], tuple) else (q[4],)) >= 2 for k, q in enumerate(cs)}; allb = [((q[0] + q[2]) / 2, (q[1] + q[3]) / 2, q[0], q[2], q[1], q[3]) for q in cs]
    fields, owners = [], []
    for k, q in enumerate(cs):
        x0, y0, x1, y1, ii = q; w, h = x1 - x0, y1 - y0; ii = ii if isinstance(ii, tuple) else (ii,)
        if w > 1.2 * h and w > 0.9 * SP and h >= 0.6 * SP:
            xm = (x0 + x1) // 2; two = []
            for a, b in ((x0, xm), (xm, x1)):
                m = np.isin(lab[y0:y1, a:b], ii).astype(np.uint8); ys, xs = np.nonzero(m)
                if len(ys) < 8: two = None; break
                ink = (1.0 - img[y0:y1, a:b].astype(np.float32) / 255.0) * cv2.dilate(m, np.ones((3, 3), np.uint8))
                two.append(DG.field(np.clip(ink[ys.min():ys.max() + 1, xs.min():xs.max() + 1] / max(0.2, ink.max()), 0, 1)))
            if two is not None: fields += two; owners += [k, k]; continue
        fields.append(DG.blob_field(img, lab, ii, [x0, y0, x1, y1])); owners.append(k)
    P = np.concatenate([DG.read(net, fields[i:i + 512], device) for i in range(0, len(fields), 512)]) if fields else np.zeros((0, 11), np.float32); owners = np.array(owners)
    per = []
    for k in range(len(cs)):
        rows = P[owners == k]
        per.append(None if (len(rows) == 0 or rows[:, 10].max() > READ_REJ or rows[:, :10].max(1).min() < READ_MIN) else [(int(r[:10].argmax()), float(r[:10].max())) for r in rows])
    order = sorted(range(len(cs)), key=lambda k: cs[k][0]); groups = []
    for k in order:   # a digit joins the group whose last digit is at a digit's distance on its level (other blobs in x order between them do not break it)
        if per[k] is None: continue
        for grp in groups:
            l = cs[grp[-1]]
            if cs[k][0] - l[2] <= 0.65 * SP and abs((cs[k][1] + cs[k][3]) / 2 - (l[1] + l[3]) / 2) <= 0.45 * SP: grp.append(k); break
        else: groups.append([k])
    out = []
    for grp in groups:
        digs = [d for k in grp for d in per[k]]
        if len(digs) > 3: continue
        d = {"n": int("".join(str(d) for d, _ in digs)), "p": float(np.mean([p for _, p in digs])), "ndig": len(digs), "dot_piece": any(tiny[k] for k in grp), "prefix1": False,
             "box": [float(min(cs[k][0] for k in grp)), float(min(cs[k][1] for k in grp)), float(max(cs[k][2] for k in grp)), float(max(cs[k][3] for k in grp))], "blobs": allb}
        d["slant"] = slant(nl, d["box"])
        # a thin stroke left of an italic digit that the reader took for a stem: the thin italic 1 of 10 to 19 (15 read as 5)
        if d["slant"] >= 0.1 and d["ndig"] <= 2:
            b = d["box"]; gh = b[3] - b[1]
            for j in range(len(cs)):
                if per[j] is not None: continue
                q = cs[j]; w_, h_ = q[2] - q[0], q[3] - q[1]
                if w_ <= 0.4 * SP and 0.6 * gh <= h_ <= 1.25 * gh and -2 <= b[0] - q[2] <= 0.5 * SP and min(q[3], b[3]) - max(q[1], b[1]) >= 0.7 * min(h_, gh):
                    n2 = int("1" + str(d["n"]))
                    if 10 <= n2 <= 48:
                        d.update({"n": n2, "ndig": d["ndig"] + 1, "prefix1": True, "box": [float(q[0]), min(b[1], float(q[1])), b[2], max(b[3], float(q[3]))], "p": d["p"] * 0.8}); break
        out.append(d)
    return out


def _edge_at(g, x, up):
    from .numeros import edge_at
    return edge_at(g, x, up)


def best_grupo(box, grupos):
    """the grupo (dict of the context: box, up, members, polys / tips) the digit group belongs to by place, with off, gap and the side; None when no grupo is within 3.6 spaces"""
    cx = (box[0] + box[2]) / 2; best = None
    for g in grupos:
        if not isinstance(g, dict) or g.get("up") is None or g.get("members", 0) < 2: continue
        gb = g["box"]; up = g["up"]
        if not (gb[0] - 1.2 * SP <= cx <= gb[2] + 1.2 * SP): continue
        gcx, ghw = (gb[0] + gb[2]) / 2, (gb[2] - gb[0]) / 2; off = abs(cx - gcx) / (0.6 * ghw + SP)
        edge = _edge_at(g, cx, up); gap = (edge - box[3]) / SP if up else (box[1] - edge) / SP
        hgap = ((box[1] - gb[3]) / SP) if up else ((gb[1] - box[3]) / SP); side = 0
        if not (-1.0 <= gap <= 3.6):
            if -1.0 <= hgap <= 3.6: gap, side = hgap, 1
            else: continue
        score = off + 0.15 * abs(gap) + 0.5 * side
        if best is None or score < best[0]: best = (score, g, off, gap, side)
    return best[1:] if best else (None, 3.0, 3.6, 0)


def text_neighbours(box, blobs) -> int:
    """blobs (digit-sized pieces of ink, whatever they are) beside the group on its level within 2.8 spaces: the letters, parentheses and digits of a text (a tempo mark, a bar number); a tuplet's number stands alone"""
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2; n = 0
    for bl in blobs or []:
        bx, by, x0, x1 = bl[:4]
        if len(bl) > 5 and (x1 - x0) > 2.2 * (bl[5] - bl[4]): continue   # a line (a bracket's, a slur's piece), not a letter
        if x0 >= box[0] - 2 and x1 <= box[2] + 2 and abs(by - cy) <= 0.5 * SP: continue   # a piece of the group itself
        if x1 - x0 < 6: continue   # a thin stroke: the hook of a bracket, a stem's piece
        gap = max(box[0] - x1, x0 - box[2])
        if gap <= 1.4 * SP and abs(by - cy) <= 0.9 * SP: n += 1
    return n


def features(box, n, ndig, p, groups_all, grupos, bracket: bool, net_pos: float, self_idx=None, blobs=None, slant_v: float = 0.0):
    g, off, gap, side = best_grupo(box, grupos)
    b = box; cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2; h, w = (b[3] - b[1]) / SP, (b[2] - b[0]) / SP
    members = g.get("members", 0) if g else 0
    near = stack = 0
    for k, o in enumerate(groups_all):
        if k == self_idx or o["box"] == box: continue
        ob = o["box"]; ocx, ocy = (ob[0] + ob[2]) / 2, (ob[1] + ob[3]) / 2
        if abs(ocx - cx) <= 5.5 * SP and abs(ocy - cy) <= 0.8 * SP: near += 1
        if abs(ocx - cx) <= 0.7 * SP and 0.7 * SP <= abs(ocy - cy) <= 2.4 * SP: stack += 1
    gw = ((g["box"][2] - g["box"][0]) / SP / 10.0) if g else 0.0
    return np.array([min(n, 48) / 10.0, ndig - 1, float(n == 1), float(n == 2), float(n == 3), float(n == 4), float(n >= 5), float(g is not None), members / 10.0, float(g is not None and n == members),
                     float(g is not None and n > 1 and abs(n - members) <= 1), min(off, 3.0), max(-1.0, min(gap, 3.0)) / 3.0, float(side), float(bracket), min(near, 4) / 4.0, min(stack, 3) / 3.0, h, w / max(1, ndig), p,
                     net_pos, gw, min(text_neighbours(box, blobs), 4) / 4.0, max(-0.3, min(slant_v, 0.6)) / 0.3], np.float32)


def window(img: np.ndarray, box) -> np.ndarray:
    """5 x 5 spaces around a digit group as 80 x 80 ink (float 0..1, white paper = 0)"""
    H, W = img.shape; cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2; r = 2.5 * SP
    x0, y0 = int(round(cx - r)), int(round(cy - r)); x1, y1 = x0 + int(2 * r), y0 + int(2 * r)
    pad = np.full((int(2 * r), int(2 * r)), 255, np.uint8)
    ax0, ay0, ax1, ay1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
    if ax1 > ax0 and ay1 > ay0: pad[ay0 - y0:ay1 - y0, ax0 - x0:ax1 - x0] = img[ay0:ay1, ax0:ax1]
    paper = float(np.percentile(pad, 90)); a = np.clip(1.0 - pad.astype(np.float32) / max(paper, 100.0), 0, 1)
    return cv2.resize(a, (WIN, WIN), interpolation=cv2.INTER_AREA)


class NumNet(nn.Module):
    def __init__(self):
        super().__init__()
        c = lambda i, o: nn.Sequential(nn.Conv2d(i, o, 3, 1, 1, bias=False), nn.BatchNorm2d(o), nn.ReLU(True))
        self.cnn = nn.Sequential(c(1, 16), c(16, 16), nn.MaxPool2d(2), c(16, 32), c(32, 32), nn.MaxPool2d(2), c(32, 64), c(64, 64), nn.MaxPool2d(2), c(64, 96), nn.AdaptiveAvgPool2d(2), nn.Flatten())
        self.mlp = nn.Sequential(nn.Linear(NF, 48), nn.ReLU(True), nn.Linear(48, 48), nn.ReLU(True))
        self.out = nn.Sequential(nn.Dropout(0.3), nn.Linear(96 * 4 + 48, 96), nn.ReLU(True), nn.Linear(96, 1))

    def forward(self, w, f):
        return self.out(torch.cat([self.cnn(w), self.mlp(f)], 1)).squeeze(1)


def load(run: str, device: str):
    net = NumNet(); net.load_state_dict(torch.load(CACHE / run / "weights.pt", map_location="cpu")); return net.eval().to(device)


@torch.no_grad()
def score(net, wins: list, feats: list, device: str) -> np.ndarray:
    if not wins: return np.zeros(0, np.float32)
    out = []
    for i in range(0, len(wins), 256):
        w = torch.from_numpy(np.stack(wins[i:i + 256])[:, None]).float().to(device); f = torch.from_numpy(np.stack(feats[i:i + 256])).float().to(device)
        out.append(torch.sigmoid(net(w, f)).cpu().numpy())
    return np.concatenate(out)


# ------------------------------------------------------------------------------------------------ the data
def truth_grupos(kn):
    """the grupos of the truth (the matcher's records) in the shape of the detector's context: box, up, members, polys (the línea gruesa's box)"""
    return [{"box": g["box"], "up": g["up"], "members": g["members"] or 0, "tips": [], "polys": ([[[g["beam"][0], g["beam"][1]], [g["beam"][2], g["beam"][1]], [g["beam"][2], g["beam"][3]], [g["beam"][0], g["beam"][3]]]] if g["beam"] else [])}
            for g in kn["grupos"] if g["up"] is not None and (g["members"] or 0) >= 2]


def prep(reader_run: str = "d1", out_name: str = "cands.pkl"):
    """the candidates of the TRAIN crops: window, features, label, weight (1 positive, 0 negative, ignore = weight 0)"""
    from .digits import clean_for_digits
    reader = (DG.load(reader_run, "cpu"), "cpu"); out = {"pos": [], "neg": [], "meta": {}}; rng = random.Random(3); n_pos = n_neg = 0
    for cid in K.crops_of("train"):
        try: c = K.crop_of(cid)
        except Exception: continue
        kn = K.known(cid); nl = clean_for_digits(c.nl, c.ink, c.lw); from .rules import Staff
        staffs = [Staff(cols) for cols in c.lines]
        gr = [{"box": g["box"], "up": g["up"], "members": g["members"] or 0, "tips": [], "polys": ([[[g["beam"][0], g["beam"][1]], [g["beam"][2], g["beam"][1]], [g["beam"][2], g["beam"][3]], [g["beam"][0], g["beam"][3]]]] if g["beam"] else [])}
              for g in kn["grupos"] if g["up"] is not None and (g["members"] or 0) >= 2]
        gs = groups_of(c.img, nl, reader, staffs)
        for k, d in enumerate(gs):
            b = d["box"]; match = [m for m in kn["numeros"] if K._iou(b, m["box"]) >= 0.3]
            from .numeros import find_bracket_any
            f = features(b, d["n"], d["ndig"], d["p"], gs, gr, find_bracket_any(c.nl, b) is not None, 0.0, k, d.get("blobs"), d.get("slant", 0.0)); w = window(c.img, b)
            if match:
                lab = 1.0 if match[0]["n"] == d["n"] else None
                if lab is None: continue
                out["pos"].append({"w": (w * 255).astype(np.uint8), "f": f, "y": 1.0, "wt": 1.0, "cid": cid}); n_pos += 1; continue
            g, off, gap, side = best_grupo(b, gr)
            if g is not None and side == 0 and off <= 0.6 and -0.3 <= gap <= 1.5 and d["n"] > 1: continue   # looks like a number and the truth does not write it: unknown
            keep = g is not None or rng.random() < 1.0
            if keep: out["neg"].append({"w": (w * 255).astype(np.uint8), "f": f, "y": 0.0, "wt": 1.0, "cid": cid}); n_neg += 1
        # the pieces for the pasted ones: real grupos (box, up, members, beam) and the loose heads
        out["meta"][cid] = {"grupos": gr, "heads": [h["box"] for h in kn["heads"] if not h["small"]]}
    pickle.dump(out, open(CACHE / out_name, "wb"), protocol=4); print("positives", n_pos, "negatives", n_neg)


def synth(R: random.Random, cands, metas, crops):
    """one drawn example (window, features, label, weight): a font digit group on the middle of a real grupo of a train crop, or a hard negative"""
    for _ in range(20):
        cid = R.choice(list(metas)); m = metas[cid]
        if not m["grupos"] and R.random() < 0.7: continue
        c = crops.get(cid)
        if c is None: continue
        img = c["img"].copy(); H, W = img.shape
        kind = R.choices(["pos", "upright", "one", "text"], [0.5, 0.2, 0.08, 0.22])[0]
        if kind == "text":   # digits in a text: a tempo mark "88 (86)", "= 105", a bar number "65 a": never a numero
            a_ = str(R.choice([R.randint(2, 9), R.randint(10, 199)])); rest = R.choice(["(" + str(R.randint(40, 190)) + ")", "a", "b", ")", "= " + str(R.randint(40, 190)), "00" + str(R.randint(1, 9)), "m." , "bis", "17b"])
            italic = R.random() < 0.6; g1 = font_glyph(a_, R, italic, (0.9, 1.5)); g2 = font_glyph(rest, R, italic, (0.9, 1.5))
            if g1 is None or g2 is None: continue
            w1 = warp_glyph(g1, R, 1.0); w2 = warp_glyph(g2, R, 1.0)
            if w1 is None or w2 is None: continue
            (p1, k1), (p2, k2) = w1, w2; h1, ww1 = k1.shape; h2, ww2 = k2.shape
            if m["heads"]:
                hb = R.choice(m["heads"]); xx = int(hb[0] + R.uniform(-60, 60)); yy = int(hb[1] + R.choice([-1, 1]) * R.uniform(2.0, 4.0) * SP)
            else: xx, yy = int(R.uniform(50, W - 200)), int(R.uniform(50, H - 80))
            gap_ = int(R.uniform(0.2, 0.6) * SP); x2 = xx + ww1 + gap_; y2 = yy + h1 - h2
            if xx < 0 or yy < 0 or x2 + ww2 > W or yy + h1 > H or y2 < 0 or c["nl_has"](xx - 3, yy - 3, x2 + ww2 + 3, yy + h1 + 3): continue
            for (pt, kk, x_, y_) in ((p1, k1, xx, yy), (p2, k2, x2, y2)):
                sub = img[y_:y_ + kk.shape[0], x_:x_ + kk.shape[1]]; v = np.clip(pt, 0, 255).astype(np.uint8); sub[kk] = np.minimum(sub[kk], v[kk])
            box = [float(xx), float(yy), float(xx + ww1), float(yy + h1)]
            gl_ = [g for g in m["grupos"] if g["box"][0] - 1.2 * SP <= (box[0] + box[2]) / 2 <= g["box"][2] + 1.2 * SP]
            blobs = [((x2 + ww2 / 2), (y2 + h2 / 2), x2, x2 + ww2)]
            f = features(box, int(a_), len(a_), R.uniform(0.75, 1.0), [], gl_, False, 0.0, None, blobs, slant(k1, [0, 0, ww1, h1]))
            return window(img, box), f, 0.0, 1.0
        if kind in ("pos", "upright", "one") and m["grupos"]:
            g = R.choice(m["grupos"]); gb = g["box"]; up = g["up"]; members = g["members"]
            n = (1 if kind == "one" else (members if R.random() < 0.6 and 2 <= members <= 24 else R.choice([3, 3, 3, 5, 6, 7, 9, 10, 12, 4, 2, 11, 13, 15, 17, 21, 8, 24, 36])))
            italic = kind != "upright"
            gl = font_glyph(str(n), R, italic, (1.0, 1.6) if italic else (0.8, 1.3))
            if gl is None: continue
            wg = warp_glyph(gl, R, 1.0); patch, ink = wg if wg else (None, None)
            if patch is None: continue
            h_, w_ = ink.shape
            edge = (min(p[1] for q in g["polys"] for p in q) if up else max(p[1] for q in g["polys"] for p in q)) if g["polys"] else (gb[1] if up else gb[3])
            off = R.uniform(-0.12, 0.12) * (gb[2] - gb[0]); xc = (gb[0] + gb[2]) / 2 + off; x = xc - w_ / 2
            head_side = R.random() < 0.4   # the number on the heads' side of the grupo (an italic 3 centred over three heads, often under a small slur)
            slur = None
            if head_side:
                hedge = gb[3] if up else gb[1]; gapv = R.uniform(0.9, 2.2) * SP if R.random() < 0.6 else R.uniform(3, 16)   # (with or without a slur between the heads and the number)
                y = (hedge + gapv) if up else (hedge - gapv - h_)
                if gapv > 0.9 * SP: slur = (hedge + (0.35 * SP if up else -0.35 * SP))
            else:
                gap = R.uniform(3, 16); y = (edge - gap - h_) if up else (edge + gap)
            xx, yy = int(round(x)), int(round(y))
            if xx < 0 or yy < 0 or xx + w_ > W or yy + h_ > H or (c["nl_has"](xx - 3, yy - 3, xx + w_ + 3, yy + h_ + 3)): continue
            sub = img[yy:yy + h_, xx:xx + w_]; val = np.clip(patch, 0, 255).astype(np.uint8); sub[ink] = np.minimum(sub[ink], val[ink])
            if slur is not None and kind == "pos":   # a small slur over the members, between them and the number
                xa, xb = int(gb[0] + 8), int(gb[2] - 8); ys_ = int(slur); sag = int(R.uniform(0.15, 0.5) * SP) * (1 if up else -1)
                pts = np.array([[x_, ys_ + int(sag * (1 - ((x_ - (xa + xb) / 2) / max(1.0, (xb - xa) / 2)) ** 2))] for x_ in range(xa, xb, 3)], np.int32)
                if len(pts) > 2 and 0 <= pts[:, 1].min() and pts[:, 1].max() < H: cv2.polylines(img, [pts.reshape(-1, 1, 2)], False, 20, 2)
            bracket = False
            if kind == "pos" and R.random() < 0.5 and (gb[2] - gb[0]) > w_ + 40:
                ym = int(yy + h_ / 2); xl, xr = int(gb[0]), int(gb[2]); th = R.choice([2, 2, 3]); hk = int(R.uniform(6, 12)); d = (1 if up else -1) * (-1 if head_side else 1)
                for (xa, xb, hx) in ((xl, int(xx - R.uniform(5, 9)), xl), (int(xx + w_ + R.uniform(5, 9)), xr, xr)):
                    if xb - xa >= 6: cv2.line(img, (xa, ym), (xb, ym), 20, th); cv2.line(img, (hx, ym), (hx, ym + d * hk), 20, th)
                bracket = True
            elif kind == "pos" and R.random() < 0.15 and (gb[2] - gb[0]) > w_ + 60:   # a bracket line ABOVE or BELOW the number, with its hooks
                yl = int(yy - R.uniform(0.3, 1.3) * SP) if R.random() < 0.5 else int(yy + h_ + R.uniform(0.3, 1.3) * SP); th = R.choice([2, 2, 3])
                if 6 <= yl < H - 6:
                    cv2.line(img, (int(gb[0]), yl), (int(gb[2]), yl), 20, th); dh = 9 if yl > yy else -9
                    cv2.line(img, (int(gb[0]), yl), (int(gb[0]), yl + dh), 20, th); cv2.line(img, (int(gb[2]), yl), (int(gb[2]), yl + dh), 20, th)   # (the feature stays 0: the detector's bracket features are the level and slanting ones)
            box = [float(xx), float(yy), float(xx + w_), float(yy + h_)]
            gdict = {"box": gb, "up": up, "members": members, "tips": [], "polys": g["polys"]}
            f = features(box, n, len(str(n)), R.uniform(0.75, 1.0), [], [gdict], bracket, 0.0, None, None, slant(ink, [0, 0, w_, h_]))
            y_lab = 1.0 if kind == "pos" else 0.0
            return window(img, box), f, y_lab, (1.0 if kind != "upright" else 0.6)
    return None


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--prep", action="store_true"); ap.add_argument("--train", action="store_true"); ap.add_argument("--run", default="c1")
    ap.add_argument("--reader", default="d1"); ap.add_argument("--cands", default="cands.pkl"); ap.add_argument("--steps", type=int, default=5000); ap.add_argument("--hold-pdfs", default=""); ap.add_argument("--device", default="cuda"); ap.add_argument("--bs", type=int, default=128)
    a = ap.parse_args(); CACHE.mkdir(parents=True, exist_ok=True)
    if a.prep: prep(a.reader, a.cands); return 0
    if a.train:
        torch.set_num_threads(2)
        if a.device == "cuda": torch.cuda.set_per_process_memory_fraction(1.0 / 24.0)
        hold = tuple(x for x in a.hold_pdfs.split(",") if x); data = pickle.load(open(CACHE / a.cands, "rb"))
        keep = lambda L: [x for x in L if x["cid"].split("__p0")[0] not in hold]
        pos, neg = keep(data["pos"]), keep(data["neg"]); metas = {c: m for c, m in data["meta"].items() if c.split("__p0")[0] not in hold}
        print(len(pos), "real positives", len(neg), "real negatives", len(metas), "crops for the drawn ones", flush=True)
        crops = {}
        for cid in metas:
            c = K.crop_of(cid); crops[cid] = {"img": c.img, "nl_has": (lambda nl: (lambda x0, y0, x1, y1: bool(nl[max(0, y0):y1, max(0, x0):x1].any())))(c.nl)}
        net = NumNet().to(a.device); opt = torch.optim.AdamW(net.parameters(), 2e-3, weight_decay=1e-4); sch = torch.optim.lr_scheduler.OneCycleLR(opt, 2e-3, a.steps, pct_start=0.1)
        R = random.Random(0); OUT = CACHE / a.run; OUT.mkdir(parents=True, exist_ok=True); t0 = time.time()
        for s in range(1, a.steps + 1):
            ws, fs, ys, wts = [], [], [], []
            while len(ws) < a.bs:
                u = R.random()
                if u < 0.25 and pos: d = R.choice(pos); r = (d["w"].astype(np.float32) / 255.0, d["f"], d["y"], 1.0)
                elif u < 0.65 and neg: d = R.choice(neg); r = (d["w"].astype(np.float32) / 255.0, d["f"], d["y"], 1.0)
                else: r = synth(R, None, metas, crops)
                if r is None: continue
                w = r[0]
                if R.random() < 0.5:
                    M = cv2.getRotationMatrix2D((WIN / 2, WIN / 2), R.uniform(-4, 4), R.uniform(0.94, 1.06)); M[:, 2] += (R.uniform(-2, 2), R.uniform(-2, 2)); w = cv2.warpAffine(w, M, (WIN, WIN))
                if R.random() < 0.3: w = cv2.GaussianBlur(w, (0, 0), R.uniform(0.4, 0.8))
                f = r[1].copy(); f[20] = 0.0   # the first network's heat is not used (it was never in the real data of the train crops)
                ws.append(w); fs.append(f); ys.append(r[2]); wts.append(r[3])
            w = torch.from_numpy(np.stack(ws)[:, None]).float().to(a.device); f = torch.from_numpy(np.stack(fs)).float().to(a.device); y = torch.tensor(ys).float().to(a.device); wt = torch.tensor(wts).float().to(a.device)
            loss = (F.binary_cross_entropy_with_logits(net(w, f), y, reduction="none") * wt).mean(); opt.zero_grad(); loss.backward(); opt.step(); sch.step()
            if s % 500 == 0: print(s, f"{loss.item():.3f} {time.time() - t0:.0f}s", flush=True)
        torch.save(net.state_dict(), OUT / "weights.pt"); print("done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
