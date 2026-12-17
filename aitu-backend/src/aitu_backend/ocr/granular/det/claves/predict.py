# Copied from aitu-backend/ocr/lab/granular/det/claves/predict.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""Predicts claves and armaduras: the granular tiles of a split, a list of crops, whole crops of a split, any image of any size, or ``Detector`` from Python (whole líneas).

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m aitu_backend.ocr.granular.det.claves.predict --run r1 --tiles val
    ... --run r1 --crops-of val [--ocr-staffs]   # every crop of the split with a usable OCR (the image only; ``--ocr-staffs``: the staff lines of the OCR, an allowed input)
    ... --run r1 --crops a,b,c           # crops by id
    ... --run r1 --images x.png y.png --device cpu --threads 4     # any image; its staff lines are found by ``rules.find_staffs`` unless a ``<image>.staffs.json`` is beside it
    Python:  det = Detector("r1,r2", "cuda");  out = det.detect(grey_uint8_image, staffs=None)   # one dict, the JSON below

Weights ``/mnt/ssd2/aimpromptu/ocr/models/det/claves/<run>/weights.pt`` (``r1,r2`` = an ensemble: the mean of the probabilities); output
``/mnt/ssd2/aimpromptu/ocr/granular/det/claves/<run>/<tiles-split|crops-split|crops|images>/<id>.json`` (the contract of ``det/README.md`` section 6)::

    {"claves": [{"box", "kind", "small", "pentagrama", "score"}], "armaduras": [{"box", "kind", "count", "signs": [{"box", "kind", "score"}], "pentagrama", "score"}],
     "dropped": [{"item", "rule", "box", "score"}], "alts": [{"box", "score"}]}

``dropped`` = what the rule checks of ``rules.py`` (a box in one pentagrama, nothing empty, no white border of more than 4 px, an armadura's signs in order at plausible heights)
took out; ``claves`` and ``armaduras`` obey every rule. The boxes are tightened to the ink (staff lines out). Every peak with score >= --min-score is kept (the measure
chooses the threshold; ``thr`` of the grouping is --thr). The network is fully convolutional: an image is run whole, one wider than --max-px pixels in strips with a margin."""
from __future__ import annotations
from aitu_backend.ocr.weights import det as _weights  # noqa: E402
import argparse, json, sys, time
from pathlib import Path
import cv2, numpy as np, torch, torch.nn.functional as F
from .model import ClaNet, prep, STRIDE, NCH
from . import rules as R
from ..grupos import fast as FX
FAST = True  # the 3 x 3 peaks of the heat map with the compiled loop of ``det/grupos/fast.py`` (the same cells, in the same order); False: torch max-pool

WEIGHTS = _weights("claves")
OUT = Path("/mnt/ssd2/aimpromptu/ocr/granular/det/claves")
SP = 24.0
MARGIN = 192
CLS = ("clave-de-sol", "clave-de-fa", "sostenido", "bemol", "becuadro", "alt")
SMALL = 0.75   # the second size at which the claves are looked for (0 = off)
CHAIN_GAP = 14.0   # px: the signs of an armadura touch or nearly touch; a note's own alteración stands further from the key


class Ens(torch.nn.Module):
    def __init__(self, nets):
        super().__init__(); self.nets = torch.nn.ModuleList(nets)

    def forward(self, x):
        outs = [n(x) for n in self.nets]
        p = torch.stack([torch.sigmoid(h.float()) for h, _ in outs]).mean(0).clamp(1e-6, 1 - 1e-6)
        return torch.log(p / (1 - p)), torch.stack([r.float() for _, r in outs]).mean(0)


def load(run_or_path: str, device: str):
    nets = []
    for part in run_or_path.split(","):
        p = Path(part) if part.endswith(".pt") else WEIGHTS / part / "weights.pt"
        net = ClaNet(); net.load_state_dict(torch.load(p, map_location="cpu")); nets.append(net.eval())
    return (nets[0] if len(nets) == 1 else Ens(nets)).eval().to(device)


def pad32(a: np.ndarray):
    h, w = a.shape; H, W = -(-h // 32) * 32, -(-w // 32) * 32
    return a if (H, W) == (h, w) else np.pad(a, ((0, H - h), (0, W - w)), constant_values=255)


@torch.no_grad()
def raw(net, batch, device, amp):
    x = prep(np.stack(batch)).to(device)
    with torch.autocast(device if device == "cuda" else "cpu", dtype=torch.bfloat16, enabled=amp):
        hl, rg = net(x)
    return torch.sigmoid(hl.float()).cpu().numpy(), rg.float().cpu().numpy()


def iou(a, b):
    w = min(a[2], b[2]) - max(a[0], b[0]); h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0: return 0.0
    i = w * h; return i / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - i)


def peaks(heat, reg, x_off=0, y_off=0, core=None, min_score=0.05, size=None):
    """heat (6,h,w), reg (4,h,w) of one image or strip -> candidate items {box, cls, score, probs} in the image's pixels (per channel peaks, then NMS across channels)"""
    out = []
    t = torch.from_numpy(heat)[None]
    keep = FX.keep_peaks(heat, min_score) if FAST else None
    if keep is None: keep = (F.max_pool2d(t, 3, 1, 1)[0].numpy() == heat) & (heat >= min_score)
    for k, y, x in zip(*np.nonzero(keep)):
        cx, cy = x * STRIDE + (STRIDE - 1) / 2.0 + x_off, y * STRIDE + (STRIDE - 1) / 2.0 + y_off
        if core is not None and not (core[0] <= cx < core[1]): continue
        if size is not None and not (0 <= cx < size[1] and 0 <= cy < size[0]): continue
        l, tp, r, b = (reg[:, y, x] * SP).tolist()
        bx = [cx - l, cy - tp, cx + r, cy + b] if k < 5 else [cx - 10, cy - 30, cx + 10, cy + 30]
        if size is not None: bx = [max(0.0, bx[0]), max(0.0, bx[1]), min(float(size[1]), bx[2]), min(float(size[0]), bx[3])]
        out.append({"box": bx, "cls": int(k), "score": float(heat[k, y, x]), "probs": [round(float(v), 3) for v in heat[:, y, x]]})
    out.sort(key=lambda p: -p["score"]); res = []
    for p in out:
        if p["box"][2] - p["box"][0] < 4 or p["box"][3] - p["box"][1] < 4: continue
        if all(iou(p["box"], q["box"]) < 0.4 for q in res): res.append(p)
    return res


def predict_maps(net, img, device, max_px=6_000_000, amp=True, min_score=0.05):
    """-> candidate items of one whole image (strips when it is bigger than ``max_px``)"""
    h, w = img.shape
    if h * w <= max_px or w <= 2 * MARGIN + 256:
        heat, reg = raw(net, [pad32(img)], device, amp); return peaks(heat[0], reg[0], 0, 0, None, min_score, size=img.shape)
    core = max(256, (max_px // h - 2 * MARGIN) // 32 * 32); out = []; x0 = 0
    while x0 < w:
        a = max(0, x0 - MARGIN); a -= a % 32; b = min(w, x0 + core + MARGIN)
        heat, reg = raw(net, [pad32(img[:, a:b])], device, amp)
        out += peaks(heat[0], reg[0], a, 0, (x0, min(w, x0 + core)), min_score, size=(h, w)); x0 += core
    out.sort(key=lambda p: -p["score"]); res = []
    for p in out:
        if all(iou(p["box"], q["box"]) < 0.4 for q in res): res.append(p)
    return res


# ------------------------------------------------------------------------------------------------ from items to the contract
def _clip(b): return [round(float(v), 1) for v in b]


def tighten(nl, box):
    tb = R.tight_box(nl, [box[0] - 2, box[1] - 2, box[2] + 2, box[3] + 2]) if False else R.tight_box(nl, box)
    return [float(v) for v in tb] if tb else None


def build(items, img, staffs, thr_clef=0.3, thr_sign=0.3, nl=None, anchor=True):
    """candidate items -> the prediction dict. ``staffs`` = list of rules.Staff"""
    ink = None
    if nl is None: nl, ink, _, _ = R.nl_of(img, staffs)
    if ink is None: ink = R.ink_of(img)[0]
    claves, signs, alts, dropped = [], [], [], []
    for p in items:
        if p["cls"] == 5:
            if p["score"] >= 0.2: alts.append({"box": _clip(p["box"]), "score": round(p["score"], 4)})
            continue
        tb = tighten(nl, p["box"])
        if tb is None:
            dropped.append({"item": CLS[p["cls"]], "rule": "empty", "box": _clip(p["box"]), "score": round(p["score"], 4)}); continue
        pent = R.pentagrama_of(staffs, tb) if staffs else None
        if p["cls"] < 2:
            if p["score"] < thr_clef: continue
            if p["cls"] == 1 and pent is not None: tb = R.with_dots(nl, tb, staffs[pent])
            h_sp = (tb[3] - tb[1]) / SP
            small = h_sp < (5.5 if p["cls"] == 0 else 2.6)
            c = {"box": _clip(tb), "kind": CLS[p["cls"]], "small": bool(small), "pentagrama": pent, "score": round(p["score"], 4)}
            v = R.check_pred({"claves": [c]}, img, staffs, nl)
            if v: dropped.append({"item": "clave", "rule": ",".join(sorted({x["rule"] for x in v})), "box": c["box"], "score": c["score"]})
            else: claves.append(c)
        else:
            if p["score"] < thr_sign: continue
            signs.append({"box": _clip(tb), "kind": CLS[p["cls"]], "score": round(p["score"], 4), "pent": pent})
    # claves of one pentagrama never overlap (the stronger stays)
    claves.sort(key=lambda c: -c["score"]); k2 = []
    for c in claves:
        if all(iou(c["box"], q["box"]) < 0.3 for q in k2): k2.append(c)
        else: dropped.append({"item": "clave", "rule": "overlap", "box": c["box"], "score": c["score"]})
    claves = sorted(k2, key=lambda c: (c["pentagrama"] if c["pentagrama"] is not None else -1, c["box"][0]))
    # signs -> armaduras: per pentagrama, chains of signs that touch
    arms = []
    by: dict = {}
    for s in signs: by.setdefault(s["pent"], []).append(s)
    for pent, L in by.items():
        L.sort(key=lambda s: (s["box"][0] + s["box"][2]) / 2)
        chains, cur = [], []
        for s in L:
            if cur and s["box"][0] - max(q["box"][2] for q in cur) > CHAIN_GAP: chains.append(cur); cur = []
            cur.append(s)
        if cur: chains.append(cur)
        for ch in chains:
            for a in make_armaduras(ch, pent, staffs, claves, img, nl, dropped, ink if anchor else None, signs): arms.append(a)
    if anchor and staffs:   # an armadura in the middle of a línea stands in both pentagramas: one that stands alone is the alteracion of a note
        H = img.shape[0]; raw = [p for p in items if 2 <= p["cls"] <= 4 and p["score"] >= 0.1]; keep = []
        for a in arms:
            x0, x1 = a["box"][0], a["box"][2]; cx = (x0 + x1) / 2; st = staffs[a["pentagrama"]]
            oth = [i for i, q in enumerate(staffs) if i != a["pentagrama"] and q.x0 <= cx <= q.x1 and q.top(cx) >= 0 and q.bot(cx) <= H]
            paired = not oth or x0 - st.x0 < 12 * SP or any(R.pentagrama_of(staffs, p["box"]) in oth and p["box"][0] < x1 + 1.5 * SP and p["box"][2] > x0 - 1.5 * SP for p in raw)
            if paired: keep.append(a)
            else: dropped.append({"item": "armadura", "rule": "unpaired", "box": a["box"], "score": a["score"]})
        arms = keep
    arms.sort(key=lambda a: (a["pentagrama"] if a["pentagrama"] is not None else -1, a["box"][0]))
    return {"claves": claves, "armaduras": arms, "dropped": dropped, "alts": alts}


def _in_both(ch, pent, signs):
    """the same chain of signs (2 or more, the same first kind, one sign of difference at most) stands at the same x in another pentagrama: an armadura, whatever stands before it"""
    if len(ch) < 2: return False
    x0, x1 = ch[0]["box"][0] - SP, ch[-1]["box"][2] + SP
    for p in {s["pent"] for s in signs if s["pent"] not in (None, pent)}:
        o = sorted((s for s in signs if s["pent"] == p and s["box"][0] > x0 and s["box"][2] < x1), key=lambda s: s["box"][0])
        if len(o) >= 2 and abs(len(o) - len(ch)) <= 1 and o[0]["kind"] == ch[0]["kind"]: return True
    return False


def make_armaduras(ch, pent, staffs, claves, img, nl, dropped, ink=None, signs=()):
    """one chain of signs of one pentagrama -> [armadura] (the longest valid prefix: a sign that stands off the standard places, or of another kind, ends the armadura)"""
    if pent is None or not staffs:
        for s in ch: dropped.append({"item": "signo", "rule": "no-pentagrama", "box": s["box"], "score": s["score"]})
        return []
    if ink is not None and R.anchored(min(s["box"][0] for s in ch), pent, staffs, claves, ink, img.shape[1]) is None and not _in_both(ch, pent, signs):   # an alteracion of a note, not an armadura
        for s in ch: dropped.append({"item": "signo", "rule": "unanchored", "box": s["box"], "score": s["score"]})
        return []
    nat = []
    for s in ch:
        if s["kind"] == "becuadro": nat.append(s)
        else: break
    rest = ch[len(nat):]
    tail = []
    if any(s["kind"] == "becuadro" for s in rest):   # becuadros after the new signs: the old armadura cancelled after them (nothing else follows)
        cut = next(i for i, s in enumerate(rest) if s["kind"] == "becuadro")
        while cut < len(rest) and rest[cut]["kind"] == "becuadro" and not nat: tail.append(rest[cut]); cut += 1
        for s in rest[cut:]: dropped.append({"item": "signo", "rule": "becuadro-after-signs", "box": s["box"], "score": s["score"]})
        rest = rest[:cut - len(tail)]
    if rest:
        kind = max(("sostenido", "bemol"), key=lambda k: sum(s["score"] for s in rest if s["kind"] == k))
        for s in rest:
            if s["kind"] != kind: dropped.append({"item": "signo", "rule": "mixed-kinds", "box": s["box"], "score": s["score"]})
        rest = [s for s in rest if s["kind"] == kind]
    st = staffs[pent]; x0 = ch[0]["box"][0]
    cl = [c for c in claves if c["pentagrama"] == pent and c["box"][2] <= x0 + 12]
    clefs = [max(cl, key=lambda c: c["box"][2])["kind"].replace("clave-de-sol", "treble").replace("clave-de-fa", "bass")] if cl else [st.clef if st.clef in ("treble", "bass") else None]
    if clefs == [None]: clefs = ["treble", "bass"]
    best = None
    for clef in clefs:
        good = 0
        if rest:
            for n, s in enumerate(rest):
                cy = (s["box"][1] + s["box"][3]) / 2; ey = R.expected_y([st], 0, clef, rest[0]["kind"], n, (s["box"][0] + s["box"][2]) / 2)
                if n < 7 and abs(cy - ey) <= 1.1 * st.sp(x0): good += 1
                else: break
        if best is None or good > best[0]: best = (good, clef)
    good = best[0] if rest else 0
    for s in rest[good:]: dropped.append({"item": "signo", "rule": "implausible-heights", "box": s["box"], "score": s["score"]})
    if good < len(rest) and tail:
        for s in tail: dropped.append({"item": "signo", "rule": "implausible-heights", "box": s["box"], "score": s["score"]})
        tail = []
    rest = rest[:good]
    for name in ("nat", "tail"):   # becuadros off the places of any armadura are alteraciones of notes
        g = nat if name == "nat" else tail
        if g and not any(R.nat_run_ok(g, st, c) for c in clefs):
            for s in g: dropped.append({"item": "signo", "rule": "implausible-heights", "box": s["box"], "score": s["score"]})
            if name == "nat": nat = []
            else: tail = []
    if not rest and not nat: return []
    signs = nat + rest + tail
    nat = nat + tail
    kind = "cambio-con-becuadros" if nat else ("sostenidos" if rest[0]["kind"] == "sostenido" else "bemoles")
    box = [min(s["box"][0] for s in signs), min(s["box"][1] for s in signs), max(s["box"][2] for s in signs), max(s["box"][3] for s in signs)]
    a = {"box": _clip(box), "kind": kind, "count": len(signs), "signs": [{"box": s["box"], "kind": s["kind"], "score": s["score"]} for s in signs], "pentagrama": pent,
         "score": round(float(np.exp(np.mean([np.log(max(1e-6, s["score"])) for s in signs]))), 4)}
    v = R.check_pred({"armaduras": [a]}, img, staffs, nl)
    if v:
        dropped.append({"item": "armadura", "rule": ",".join(sorted({x["rule"] for x in v})), "box": a["box"], "score": a["score"]}); return []
    return [a]


class Detector:
    def __init__(self, run: str, device: str = "cuda", amp: bool | None = None, max_px: int = 6_000_000, min_score: float = 0.05):
        self.net = load(run, device); self.device = device; self.amp = (device == "cuda") if amp is None else amp; self.max_px = max_px; self.min_score = min_score

    def detect(self, img: np.ndarray, staffs=None, thr_clef=0.3, thr_sign=0.3, anchor=True) -> dict:
        """``img`` grey uint8, 24 px per staff space. ``staffs``: list of rules.Staff (the OCR's lines) or None (found on the image)"""
        if staffs is None: staffs = R.find_staffs(img)
        items = self.items(img)
        return build(items, img, staffs, thr_clef, thr_sign, None, anchor)

    def items(self, img):
        """the candidates at the normal size, and the claves also at ``SMALL`` of it: a medium clave pressed between notes and alteraciones scores low at 1.0 and high at 0.75 (2026-12-10)"""
        out = predict_maps(self.net, img, self.device, self.max_px, self.amp, self.min_score)
        if not SMALL: return out
        q = cv2.resize(img, None, fx=SMALL, fy=SMALL, interpolation=cv2.INTER_AREA); fx, fy = img.shape[1] / q.shape[1], img.shape[0] / q.shape[0]
        for p in predict_maps(self.net, q, self.device, self.max_px, self.amp, self.min_score):
            if p["cls"] > 1 or p["score"] < 0.6: continue   # only when it is sure (a compasillo read as a clave de fa had 0.44)
            b = [p["box"][0] * fx, p["box"][1] * fy, p["box"][2] * fx, p["box"][3] * fy]; m = [o for o in out if o["cls"] == p["cls"] and iou(o["box"], b) >= 0.4]
            if m:
                o = max(m, key=lambda o: o["score"]); o["score"] = max(o["score"], p["score"])
            else: out.append({**p, "box": b})
        return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--run", required=True); ap.add_argument("--tiles", default=""); ap.add_argument("--crops-of", default=""); ap.add_argument("--crops", default=""); ap.add_argument("--images", nargs="*", default=[])
    ap.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu"); ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--max-px", type=int, default=6_000_000); ap.add_argument("--out", default=""); ap.add_argument("--min-score", type=float, default=0.05)
    ap.add_argument("--thr", type=float, default=0.3); ap.add_argument("--ocr-staffs", action="store_true"); ap.add_argument("--only-pdfs", default="")
    ap.add_argument("--read-test-once", action="store_true")
    a = ap.parse_args(argv)
    if "test" in (a.tiles, a.crops_of) and not a.read_test_once:
        print("refused: granular test is read once, by the orchestrator (--read-test-once)", file=sys.stderr); return 2
    torch.set_num_threads(a.threads); cv2.setNumThreads(1)
    from . import known as K
    from ... import tiles as T
    det = Detector(a.run, a.device, max_px=a.max_px, min_score=a.min_score); base = Path(a.out) if a.out else OUT / a.run.replace(",", "+")
    only = tuple(x for x in a.only_pdfs.split(",") if x); timing = {}

    def run(items, name, ocr_staffs=False, tile_boxes=None):
        d = base / name; d.mkdir(parents=True, exist_ok=True); t0 = time.time(); n = 0
        for i, p, cid in items:
            im = p if isinstance(p, np.ndarray) else cv2.imread(str(p), cv2.IMREAD_GRAYSCALE)
            if im is None: print("cannot read", p, file=sys.stderr); continue
            st = None
            if tile_boxes is not None and i in tile_boxes: st = R.staffs_for_tile(tile_boxes[i][0], tile_boxes[i][1], im.shape[1])   # the OCR's pentagramas (allowed input), in the tile's pixels
            if ocr_staffs and cid:
                o, _ = T.load_ocr(cid)
                if o and "staffs" in o: st = R.staffs_from_ocr(o, im.shape[1])
            (d / f"{i}.json").write_text(json.dumps(det.detect(im, st, a.thr, a.thr))); n += 1
        dt = time.time() - t0
        return {"images": n, "seconds": round(dt, 2), "ms_per_image": round(1000 * dt / max(1, n), 1), "device": a.device}
    if a.tiles:
        items = [(s["id"], T.TILES / s["tile"], None) for lst in K.samples_by_crop().values() for s in lst if s["split"] == a.tiles and s["categoria"] in ("claves", "armadura")
                 and (not only or s["crop"].split("__p0")[0] in only)]
        tb = {s["id"]: (s["crop"], s["tile_box"]) for lst in K.samples_by_crop().values() for s in lst if s["split"] == a.tiles}
        timing["tiles"] = {"split": a.tiles, **run(items, f"tiles-{a.tiles}", False, tb if a.ocr_staffs else None)}
    if a.crops_of or a.crops:
        ids = K.crops_of(a.crops_of) if a.crops_of else a.crops.split(",")
        ids = [c for c in ids if not only or c.split("__p0")[0] in only]
        timing["crops"] = {"split": a.crops_of, **run([(c, T.CROPS / T._crop_rows()[c]["image"], c) for c in ids], f"crops-{a.crops_of}" if a.crops_of else "crops", a.ocr_staffs)}
    if a.images:
        timing["images"] = run([(Path(p).stem, p, None) for p in a.images], "images")
    base.mkdir(parents=True, exist_ok=True); (base / f"timing-{a.device}.json").write_text(json.dumps(timing, indent=1)); print(json.dumps(timing))
    return 0


if __name__ == "__main__":
    sys.exit(main())
