# Copied from aitu-backend/ocr/lab/granular/det/puntillos/predict.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""Predicts puntillos and numeros: the granular tiles of a split, whole crops of a split, a list of crops, any image of any size, or ``Detector`` from Python (whole líneas).

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m aitu_backend.ocr.granular.det.puntillos.predict --run p1 --tiles val
    ... --run p1 --crops-of val [--ocr-staffs]   # every crop of the split with a usable OCR (image + the finished detectors' saved predictions for heads / silencios / grupos)
    ... --run p1 --crops a,b,c    |    --images x.png y.png --device cpu --threads 4
    Python:  det = Detector("p1", "cuda");  out = det.detect(grey_uint8_image, staffs=None, context=None)   # one dict, the JSON below

Weights ``/mnt/ssd2/aimpromptu/ocr/models/det/puntillos/<run>/weights.pt`` (``p1,p2`` = an ensemble: the mean of the probabilities); output ``/mnt/ssd2/aimpromptu/ocr/granular/det/puntillos/<run>/<tiles-split|crops-split|...>/<id>.json``
(the contract of ``det/README.md`` section 9)::

    {"puntillos": [{"box", "of": "nota"|"silencio", "head": [box], "order": 1|2, "pentagrama", "score"}], "numeros": [{"box", "n", "bracket", "grupo", "pentagrama", "score"}],
     "dropped": [{"item", "rule", "box", "score"}]}

``context`` = {"cabezas": [box], "silencios": [{box, score}], "grupos": [{box, up, members, tips, palos, polys}]} (the finished detectors; ``context.py``; allowed input): the head a dot belongs to, the silencio it follows, the grupo a number
covers. Without it the detector runs the finished detectors itself (``Detector(..., own_context=True)``) or gives ``head`` null (and every dot of a note is then taken out by the rule ``no-head``).
Numeros (round 3): the grupos of the context give the place (``numeros.py``: the beam side, centred, a digit-shaped blob read digit by digit by ``digits.py`` (weights ``models/det/puntillos/digits/<digits>/``, default d1), plus the network's own peaks as candidates;
a digit by one head, off the middle, in a row or a stack of digits, or by a tempo text is not a numero). Dots: the network's puntillo peaks, boxes tightened on the ink, one dot per head (the heads of the grupos detector, else a head found on the ink), dotted lines (rows of 3 dots) out.
``dropped`` = what ``rules.py`` took out (every box obeys them: whole, tight, nothing else, own pentagrama, in the place a puntillo takes); every peak with score >= --min-score is kept (the measure chooses
the threshold). The network is fully convolutional: an image is run whole, one wider than --max-px pixels in strips with a margin."""
from __future__ import annotations
from aitu_backend.ocr.weights import det as _weights  # noqa: E402
import argparse, json, sys, time
from pathlib import Path
from types import SimpleNamespace
import cv2, numpy as np, torch, torch.nn.functional as F
from .model import PunNet, prep, STRIDE, NCH, NN, class_to_n
from . import rules as R, known as K, numeros as NU, digits as DG
from ... import tiles as T
from ..grupos import fast as FX
FAST = True  # the 3 x 3 peaks of the heat map with the compiled loop of ``det/grupos/fast.py`` (the same cells, in the same order); False: torch max-pool

WEIGHTS = _weights("puntillos")
OUT = Path("/mnt/ssd2/aimpromptu/ocr/granular/det/puntillos")
SP = 24.0
MARGIN = 192


class Ens(torch.nn.Module):
    def __init__(self, nets):
        super().__init__(); self.nets = torch.nn.ModuleList(nets)

    def forward(self, x):
        outs = [n(x) for n in self.nets]
        p = torch.stack([torch.sigmoid(h.float()) for h, _, _ in outs]).mean(0).clamp(1e-6, 1 - 1e-6)
        return torch.log(p / (1 - p)), torch.stack([r.float() for _, r, _ in outs]).mean(0), torch.stack([torch.log_softmax(n.float(), 1) for _, _, n in outs]).mean(0)


def load(run_or_path: str, device: str):
    nets = []
    for part in run_or_path.split(","):
        p = Path(part) if part.endswith(".pt") else WEIGHTS / part / "weights.pt"
        net = PunNet(); net.load_state_dict(torch.load(p, map_location="cpu")); nets.append(net.eval())
    return (nets[0] if len(nets) == 1 else Ens(nets)).eval().to(device)


def pad32(a: np.ndarray):
    h, w = a.shape; H, W = -(-h // 32) * 32, -(-w // 32) * 32
    return a if (H, W) == (h, w) else np.pad(a, ((0, H - h), (0, W - w)), constant_values=255)


@torch.no_grad()
def raw(net, batch, device, amp):
    x = prep(np.stack(batch)).to(device)
    with torch.autocast(device if device == "cuda" else "cpu", dtype=torch.bfloat16, enabled=amp):
        hl, rg, nc = net(x)
    return torch.sigmoid(hl.float()).cpu().numpy(), rg.float().cpu().numpy(), torch.softmax(nc.float(), 1).cpu().numpy()


def iou(a, b):
    w = min(a[2], b[2]) - max(a[0], b[0]); h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0: return 0.0
    i = w * h; return i / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - i)


def peaks(heat, reg, ncls, x_off=0, y_off=0, core=None, min_score=0.05, size=None):
    """heat (4,h,w), reg (4,h,w), ncls (NN,h,w) of one image or strip -> candidates {box, cls, score, n, n_prob, neg} in the image's pixels. ``neg`` = the strongest of the two negative classes near the peak."""
    out = []
    t = torch.from_numpy(heat)[None]
    keep = FX.keep_peaks(heat, min_score) if FAST else None
    if keep is None: keep = (F.max_pool2d(t, 3, 1, 1)[0].numpy() == heat) & (heat >= min_score)
    neg = FX.neg_pool(heat[2:4]) if FAST else None
    if neg is None: neg = F.max_pool2d(torch.from_numpy(heat[2:4]).max(0)[0][None, None], 5, 1, 2)[0, 0].numpy()
    for k, y, x in zip(*np.nonzero(keep[:2].astype(np.uint8))):
        cx, cy = x * STRIDE + (STRIDE - 1) / 2.0 + x_off, y * STRIDE + (STRIDE - 1) / 2.0 + y_off
        if core is not None and not (core[0] <= cx < core[1]): continue
        if size is not None and not (0 <= cx < size[1] and 0 <= cy < size[0]): continue
        l, tp, r, b = (reg[:, y, x] * SP).tolist()
        bx = [cx - l, cy - tp, cx + r, cy + b]
        c = {"box": bx, "cls": int(k), "score": float(heat[k, y, x]), "neg": float(neg[y, x]), "n": 0, "n_prob": 0.0}
        if k == 1:
            pn = ncls[:, y, x]; c["n"] = class_to_n(int(pn.argmax())); c["n_prob"] = float(pn.max())
        out.append(c)
    out.sort(key=lambda p: -p["score"]); res = []
    for p in out:
        if p["box"][2] - p["box"][0] < 3 or p["box"][3] - p["box"][1] < 3: continue
        if all(p["cls"] != q["cls"] or iou(p["box"], q["box"]) < 0.3 for q in res): res.append(p)
    return res


def predict_maps(net, img, device, max_px=6_000_000, amp=True, min_score=0.05):
    h, w = img.shape
    if h * w <= max_px or w <= 2 * MARGIN + 256:
        heat, reg, nc = raw(net, [pad32(img)], device, amp); return peaks(heat[0], reg[0], nc[0], 0, 0, None, min_score, size=img.shape)
    core = max(256, (max_px // h - 2 * MARGIN) // 32 * 32); out = []; x0 = 0
    while x0 < w:
        a = max(0, x0 - MARGIN); a -= a % 32; b = min(w, x0 + core + MARGIN)
        heat, reg, nc = raw(net, [pad32(img[:, a:b])], device, amp)
        out += peaks(heat[0], reg[0], nc[0], a, 0, (x0, min(w, x0 + core)), min_score, size=(h, w)); x0 += core
    out.sort(key=lambda p: -p["score"]); res = []
    for p in out:
        if all(p["cls"] != q["cls"] or iou(p["box"], q["box"]) < 0.3 for q in res): res.append(p)
    return res


# ------------------------------------------------------------------------------------------------ from items to the contract
def _clip(b): return [round(float(v), 1) for v in b]


def tight_dot(nl, ink, lw, box):
    """the box of the dot of the ink under a peak: the blob of the opened ink (T.dot_on_ink) nearest the box's centre; None when there is none"""
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    b = T.dot_on_ink(ink, nl, cx, cy, lw, SP, 0.45, 0.8)
    if b is None: return None
    w, h = b[2] - b[0], b[3] - b[1]
    if w < 4 or h < 4: return None
    return [float(v) for v in b]


def number_box(nl, box):
    """the box of the digits under a peak (``known.tight_number``: the digit-like blobs of the ink without lines inside the regressed box (+1 px), joined along the line): the box is the ink the network
    pointed at, so a digit that touches a slur or a beam is cut at the box's edge, not stretched over it"""
    return K.tight_number(SimpleNamespace(nl=nl, lw=3, ink=None), box, pad=1, join=0.5)


def ink_head(ink, box):
    """a head found on the ink left of a dot when the finished detectors found none (a head cut by the image's border, a head the grupos detector missed): the solid blob (holes of a hollow head filled,
    opened by a disc of 0.4 spaces so that stems, lines and slurs go) that ends 0 to 1.7 spaces left of the dot, level with it. -> box or None"""
    H, W = ink.shape; cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    x0, x1, y0, y1 = int(max(0, box[0] - 3.4 * SP)), int(min(W, box[0] + 1)), int(max(0, cy - 1.3 * SP)), int(min(H, cy + 1.3 * SP))
    if x1 - x0 < 8 or y1 - y0 < 8: return None
    sub = ink[y0:y1, x0:x1].astype(np.uint8)
    inv = 1 - sub; n, lab, st, _ = cv2.connectedComponentsWithStats(inv, connectivity=4)
    filled = sub.copy()
    for i in range(1, n):
        x, y, w, h, a = st[i]
        if a <= 0.9 * SP * SP and x > 0 and y > 0 and x + w < sub.shape[1] and y + h < sub.shape[0]: filled[lab == i] = 1
    k = int(0.4 * SP) | 1
    op = cv2.morphologyEx(filled, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    n, lab, st, _ = cv2.connectedComponentsWithStats(op, connectivity=8); best = None
    for i in range(1, n):
        x, y, w, h, a = st[i]; bx0, by0, bx1, by1 = x0 + x, y0 + y, x0 + x + w, y0 + y + h
        dx = box[0] - bx1; dy = cy - (by0 + by1) / 2
        touches_edge = bx0 <= 1
        if (w >= 0.45 * SP or touches_edge) and 0.5 * SP <= h <= 5.0 * SP and -0.3 * SP <= dx <= 1.7 * SP and by0 - 0.35 * SP <= cy <= by1 + 0.35 * SP:
            if h > 2.2 * SP:   # a chord: its heads are fused in one blob; the head at the dot's level
                hb = [float(bx0), float(max(by0, cy - 0.55 * SP)), float(bx1), float(min(by1, cy + 0.55 * SP))]; d = abs(dx)
            else:
                if abs(dy) > 0.8 * SP: continue
                hb = [float(bx0), float(by0), float(bx1), float(by1)]; d = abs(dx) + abs(dy)
            if best is None or d < best[0]: best = (d, hb)
    return best[1] if best else None


def build(items, img, staffs, ctx=None, thr_dot=0.2, thr_num=0.05, nl=None, ink=None, lw=3, reader=None, clf=None):
    """candidate items -> the prediction dict. ``staffs`` = list of rules.Staff; ``ctx`` = {"cabezas", "silencios", "grupos"} or None"""
    if nl is None: nl, ink, _, lw = R.nl_of(img, staffs)
    if ink is None: ink = R.CR.ink_of(img)[0]
    pun, num, dropped = [], [], []
    heads = [h for h in (ctx or {}).get("cabezas", [])]; sils = [s for s in (ctx or {}).get("silencios", []) if s["score"] >= 0.3]; grupos = [g for g in (ctx or {}).get("grupos", []) if isinstance(g, dict)]
    cand = []
    for p in items:
        if p["cls"] == 0 and p["score"] >= thr_dot:
            tb = tight_dot(nl, ink, lw, p["box"])
            if tb is None: dropped.append({"item": "puntillo", "rule": "empty", "box": _clip(p["box"]), "score": round(p["score"], 4)}); continue
            cand.append({"box": tb, "score": p["score"], "neg": p["neg"]})
    # two peaks on one dot are one
    cand.sort(key=lambda c: -c["score"]); k2 = []
    for c in cand:
        if all(iou(c["box"], q["box"]) < 0.3 for q in k2): k2.append(c)
        else: dropped.append({"item": "puntillo", "rule": "overlap", "box": _clip(c["box"]), "score": round(c["score"], 4)})
    cand = k2
    # what the Silencios and Octavas detectors say is theirs, and the dots of a dotted line (the user, 2026-12-11)
    from . import veto as V
    dotted = V.dotted_lines(V.ink_dots(nl)); k2 = []
    for c in cand:
        why = V.vetoes(c["box"], ctx, dotted)
        if why: dropped.append({"item": "puntillo", "rule": why, "box": _clip(c["box"]), "score": round(c["score"], 4)})
        else: k2.append(c)
    cand = k2
    # the two dots of a repeat bar: one above the other in the two middle spaces, a bar line (a thick one) at their side. Never puntillos
    rep = set()
    for i, a in enumerate(cand):
        for b in cand[i + 1:]:
            ax, ay = (a["box"][0] + a["box"][2]) / 2, (a["box"][1] + a["box"][3]) / 2; bx, by = (b["box"][0] + b["box"][2]) / 2, (b["box"][1] + b["box"][3]) / 2
            if abs(ax - bx) > 4 or not (0.75 * SP <= abs(ay - by) <= 1.4 * SP) or not staffs: continue
            pe = R.near_pentagrama(staffs, a["box"], 1.0)
            if pe is None: continue
            st = staffs[pe]; mid = (ay + by) / 2
            if abs(mid - st.y_of(4, ax)) > 0.35 * SP: continue
            has_head = lambda c: any(-0.3 * SP <= c["box"][0] - hb[2] <= 1.7 * SP and abs((c["box"][1] + c["box"][3]) / 2 - (hb[1] + hb[3]) / 2) <= 0.8 * SP for hb in heads)
            if has_head(a) or has_head(b): continue   # a chord's two dots stacked before a bar line: its heads are there
            if R.CR.bar_columns(ink, st, ax - 2.4 * SP, ax + 2.4 * SP): rep.update((id(a), id(b)))
    kept = []
    for c in cand:
        if id(c) in rep: dropped.append({"item": "puntillo", "rule": "repeat-dots", "box": _clip(c["box"]), "score": round(c["score"], 4)})
        else: kept.append(c)
    cand = kept
    # a row of three dots or more at one height, each at most 1.3 spaces from the next, is a dotted line (octava, a dotted slur, a decrescendo's dashes): never puntillos
    cand.sort(key=lambda c: c["box"][0]); row_of = set()
    for i, c in enumerate(cand):
        ch = [c]
        for q in cand[i + 1:]:
            if abs((q["box"][1] + q["box"][3]) / 2 - (ch[-1]["box"][1] + ch[-1]["box"][3]) / 2) <= 0.17 * SP and 0.15 * SP <= q["box"][0] - ch[-1]["box"][2] <= 1.3 * SP: ch.append(q)
        if len(ch) >= 3: row_of.update(id(x) for x in ch)
    kept = []
    for c in cand:
        if id(c) in row_of: dropped.append({"item": "puntillo", "rule": "dotted-line", "box": _clip(c["box"]), "score": round(c["score"], 4)})
        else: kept.append(c)
    cand = kept
    # the second dot of a doble puntillo: a dot right of another dot, level with it (its head is the first's)
    cand.sort(key=lambda c: c["box"][0])
    for c in cand: c["order"] = 1; c["head"] = None; c["of"] = "nota"
    firsts = []
    for i, c in enumerate(cand):
        prev = [q for q in cand[:i] if q["order"] == 1 and 0.1 * SP <= c["box"][0] - q["box"][2] <= 1.2 * SP and abs((c["box"][1] + c["box"][3]) / 2 - (q["box"][1] + q["box"][3]) / 2) <= 0.2 * SP and "second" not in q]
        if prev: c["order"] = 2; c["first"] = prev[-1]; prev[-1]["second"] = c
        else: firsts.append(c)
    # one dot per head: the pairs (dot, head) in order of cost (the place a dot takes: level with a head in a space, half a space up or down for a head on a line), each head and each dot once
    def exp_dy(hb):
        if not staffs: return None
        pe = R.near_pentagrama(staffs, hb)
        if pe is None: return None
        hx, hy = (hb[0] + hb[2]) / 2, (hb[1] + hb[3]) / 2; s_ = staffs[pe]; sp = s_.sp(hx); q = (s_.bot(hx) - hy) / (sp / 2.0)
        return "line" if (abs(q - round(q)) < 0.3 and int(round(q)) % 2 == 0) else ("space" if abs(q - round(q)) < 0.3 else None)
    pairs = []
    for ci, c in enumerate(firsts):
        b = c["box"]; cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        for hi, hb in enumerate(heads):
            hy = (hb[1] + hb[3]) / 2; dx = b[0] - hb[2]; dy = cy - hy
            if -0.3 * SP <= dx <= 1.7 * SP and abs(dy) <= 0.8 * SP:
                kind = exp_dy(hb); dyc = abs(dy) if kind == "space" else (min(abs(dy + 0.5 * SP), abs(dy - 0.5 * SP)) if kind == "line" else min(abs(dy), abs(dy + 0.5 * SP), abs(dy - 0.5 * SP)))
                pairs.append((abs(dx - 0.5 * SP) / SP + 2.0 * dyc / SP, ci, ("h", hi)))
        for si, sl in enumerate(sils):
            sb = sl["box"]; dx = b[0] - sb[2]
            if -0.35 * SP <= dx <= 1.7 * SP and sb[1] - 0.6 * SP <= cy <= sb[3] + 0.3 * SP: pairs.append((abs(dx - 0.5 * SP) / SP + 0.3, ci, ("s", si)))
    pairs.sort(); used_c, used_h = set(), set()
    for cost, ci, (kind, hi) in pairs:
        if ci in used_c or (kind == "h" and hi in used_h): continue
        used_c.add(ci)
        if kind == "h": used_h.add(hi); firsts[ci]["head"] = heads[hi]
        else: firsts[ci]["head"] = sils[hi]["box"]; firsts[ci]["of"] = "silencio"
    for c in firsts:
        if c["head"] is None:   # the heads of the finished detectors are all taken or none is there: a head on the ink (a head cut by the image's border, one they missed)
            ih = ink_head(ink, c["box"])
            if ih is not None: c["head"] = ih
    for c in cand:
        if c["order"] == 2: c["head"], c["of"] = c["first"]["head"], c["first"]["of"]
    for c in cand:
        pent = R.near_pentagrama(staffs, c["box"]) if staffs else None
        pun.append({"box": _clip(c["box"]), "of": c["of"], "head": _clip(c["head"]) if c["head"] is not None else None, "order": c["order"], "pentagrama": pent, "score": round(c["score"], 4), "neg": round(c["neg"], 3)})
    # numeros: where they must be (the beam side of a grupo), read digit by digit
    num = []
    if reader is not None and clf is not None:
        num, dnum = NU.find_clf(img, nl, grupos, reader, staffs, lw, ink, clf, max(thr_num, 0.35), items); dropped += dnum
    elif reader is not None and grupos:
        num, dnum = NU.find(img, nl, grupos, reader, staffs, items, lw, ink); dropped += dnum
        num = [n for n in num if n["score"] >= thr_num]
    pred = {"puntillos": pun, "numeros": num}
    # the rule checks: what breaks one is taken out (twice: a second dot loses its first)
    for _ in range(2):
        v = R.check_pred(pred, img, staffs, nl)
        if not v: break
        bad = {(x["item"], x["index"]): x["rule"] for x in v}
        rules_of: dict = {}
        for x in v: rules_of.setdefault((x["item"], x["index"]), []).append(x["rule"])
        for key in ("puntillo", "numero"):
            lst = pred["puntillos" if key == "puntillo" else "numeros"]; keep = []
            for i, it in enumerate(lst):
                if (key, i) in rules_of: dropped.append({"item": key, "rule": ",".join(sorted(set(rules_of[(key, i)]))), "box": it["box"], "score": it["score"]})
                else: keep.append(it)
            pred["puntillos" if key == "puntillo" else "numeros"] = keep
    pred["dropped"] = dropped
    return pred


class Detector:
    def __init__(self, run: str, device: str = "cuda", amp: bool | None = None, max_px: int = 6_000_000, min_score: float = 0.05, own_context: bool = False, digits: str = "d2", numclf: str = "c2"):
        self.reader = (DG.load(digits, device), device) if digits else None
        from . import numclf as NC
        self.clf = (NC.load(numclf, device), device) if (numclf and digits) else None
        self.net = load(run, device); self.device = device; self.amp = (device == "cuda") if amp is None else amp; self.max_px = max_px; self.min_score = min_score
        self.own_context = own_context; self._ctx = None

    def context(self, img):
        if self._ctx is None:
            from .context import Context
            self._ctx = Context(self.device)
        return self._ctx.of(img)

    def detect(self, img: np.ndarray, staffs=None, context=None, thr_dot=0.2, thr_num=0.05) -> dict:
        """``img`` grey uint8, 24 px per staff space. ``staffs``: list of rules.Staff (the OCR's / the segmenter's lines) or None (found on the image). ``context``: see the module doc"""
        if staffs is None: staffs = R.find_staffs(img)
        if context is None and self.own_context: context = self.context(img)
        nl, ink, _, lw = R.nl_of(img, staffs)
        items = predict_maps(self.net, img, self.device, self.max_px, self.amp, self.min_score)
        return build(items, img, staffs, context, thr_dot, thr_num, nl, ink, lw, self.reader, self.clf)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--run", required=True); ap.add_argument("--tiles", default=""); ap.add_argument("--crops-of", default=""); ap.add_argument("--crops", default=""); ap.add_argument("--images", nargs="*", default=[])
    ap.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu"); ap.add_argument("--threads", type=int, default=3)
    ap.add_argument("--max-px", type=int, default=6_000_000); ap.add_argument("--out", default=""); ap.add_argument("--min-score", type=float, default=0.05)
    ap.add_argument("--ocr-staffs", action="store_true"); ap.add_argument("--only-pdfs", default=""); ap.add_argument("--read-test-once", action="store_true")
    ap.add_argument("--digits", default="d2"); ap.add_argument("--numclf", default="c2"); ap.add_argument("--context-dir", default="", help="a folder of <name>.json made by context.py (tiles / images); crops use the finished detectors' saved predictions")
    a = ap.parse_args(argv)
    if "test" in (a.tiles, a.crops_of) and not a.read_test_once:
        print("refused: granular test is read once, by the orchestrator (--read-test-once)", file=sys.stderr); return 2
    torch.set_num_threads(a.threads); cv2.setNumThreads(1)
    from . import context as C
    det = Detector(a.run, a.device, max_px=a.max_px, min_score=a.min_score, digits=a.digits, numclf=a.numclf); base = Path(a.out) if a.out else OUT / a.run.replace(",", "+")
    only = tuple(x for x in a.only_pdfs.split(",") if x); timing = {}

    def run(items, name, kind):
        d = base / name; d.mkdir(parents=True, exist_ok=True); t0 = time.time(); n = 0
        for i, p, cid in items:
            im = cv2.imread(str(p), cv2.IMREAD_GRAYSCALE)
            if im is None: print("cannot read", p, file=sys.stderr); continue
            st = None; ctx = None
            if kind == "crops" and cid:
                ctx = C.saved_crop(cid)
                if ctx is None:
                    cp = Path(a.context_dir or (C.OUT / name)) / f"{cid}.json"
                    ctx = json.load(open(cp)) if cp.is_file() else None
                if a.ocr_staffs:
                    o, _ = T.load_ocr(cid)
                    if o and "staffs" in o: st = R.staffs_from_ocr(o, im.shape[1])
            elif kind == "tiles":
                if a.ocr_staffs and i in tile_boxes: st = R.staffs_for_tile(tile_boxes[i][0], tile_boxes[i][1], im.shape[1])   # the OCR's pentagramas (allowed input) in the tile's pixels
                cp = Path(a.context_dir or (C.OUT / name)) / f"{i}.json"
                ctx = json.load(open(cp)) if cp.is_file() else None
            elif a.context_dir and (Path(a.context_dir) / f"{i}.json").is_file(): ctx = json.load(open(Path(a.context_dir) / f"{i}.json"))
            (d / f"{i}.json").write_text(json.dumps(det.detect(im, st, ctx))); n += 1
        dt = time.time() - t0
        return {"images": n, "seconds": round(dt, 2), "ms_per_image": round(1000 * dt / max(1, n), 1), "device": a.device}
    tile_boxes = {s["id"]: (s["crop"], s["tile_box"]) for lst in K.samples_by_crop().values() for s in lst if s["categoria"] == "puntillos"}
    if a.tiles:
        items = [(s["id"], T.TILES / s["tile"], None) for lst in K.samples_by_crop().values() for s in lst if s["split"] == a.tiles and s["categoria"] == "puntillos" and (not only or s["crop"].split("__p0")[0] in only)]
        timing["tiles"] = {"split": a.tiles, **run(items, f"tiles-{a.tiles}", "tiles")}
    if a.crops_of or a.crops:
        ids = K.crops_of(a.crops_of) if a.crops_of else a.crops.split(",")
        ids = [c for c in ids if not only or c.split("__p0")[0] in only]
        timing["crops"] = {"split": a.crops_of, **run([(c, T.CROPS / T._crop_rows()[c]["image"], c) for c in ids], f"crops-{a.crops_of}" if a.crops_of else "crops", "crops")}
    if a.images:
        timing["images"] = run([(Path(p).stem, p, None) for p in a.images], "images", "images")
    base.mkdir(parents=True, exist_ok=True); (base / f"timing-{a.device}.json").write_text(json.dumps(timing, indent=1)); print(json.dumps(timing))
    return 0


if __name__ == "__main__":
    sys.exit(main())
