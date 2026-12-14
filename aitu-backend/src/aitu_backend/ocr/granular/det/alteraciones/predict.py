# Copied from aitu-backend/ocr/lab/granular/det/alteraciones/predict.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""Predicts alteraciones: the granular tiles of a split, whole crops, any image of any size, or ``Detector`` from Python (whole líneas).

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m aitu_backend.ocr.granular.det.alteraciones.predict --run r1 --tiles val --crops-of val [--device cuda] [--out DIR]
    ... --run r1 --images x.png y.png --device cpu --threads 4     # any image; its staff lines are found by ``rules.find_staffs`` unless a ``<image>.staffs.json`` is beside it
    Python:  det = Detector("r1", "cuda");  out = det.detect(grey_uint8_image, staffs=None, arm=None)   # one dict, the JSON below

Weights ``/mnt/ssd2/aimpromptu/ocr/models/det/alteraciones/<run>/weights.pt``; output ``/mnt/ssd2/aimpromptu/ocr/granular/det/alteraciones/<run>/<tiles-split|crops-split|...>/<id>.json``
(the contract of ``det/README.md`` section 8)::

    {"alteraciones": [{"box", "kind", "small", "parens", "pentagrama", "place", "score"}], "dropped": [{"rule", "box", "kind", "score"}], "arm": [{"box"}]}

``dropped`` = what the rule checks of ``rules.py`` took out (the alteraciones obey every rule); ``arm`` = the armaduras (their boxes and signs) of the Claves and Armadura detector the signs were
checked against (``arm=None``: ``det/claves`` ``Detector("r3,r4")`` runs on the same image; or give its boxes). Every candidate with score >= ``--min-score`` is kept (the measure chooses the threshold).
The network is fully convolutional: an image is run whole, one wider than --max-px pixels in strips with a margin."""
from __future__ import annotations
from aitu_backend.ocr.weights import det as _weights  # noqa: E402
import argparse, json, sys, time
from pathlib import Path
import cv2, numpy as np, torch, torch.nn.functional as F
from .model import AltNet, prep, STRIDE, NCH, CHANNELS
from . import rules as R
from ..grupos import fast as FX
FAST = True  # the 3 x 3 peaks of the heat map with the compiled loop of ``det/grupos/fast.py`` (the same cells, in the same order); False: torch max-pool
from ... import tiles as T

WEIGHTS = _weights("alteraciones")
OUT = Path("/mnt/ssd2/aimpromptu/ocr/granular/det/alteraciones")
SP = 24.0
MARGIN = 192
KIND_OF = {i: k for i, k in enumerate(R.KINDS)}
ARM_THR = 0.4   # score of an armadura of the Claves detector that vetoes the signs on it
ENL = 1.35      # the second pass: the image enlarged by this factor, for the signs of small print (a cadenza, a run of small notes), which the network (trained on normal signs) misses
ENL_SMALL = 0.8  # a sign found only on the enlarged image counts when it is small: its height, back in the image's pixels, is under this fraction of the typical height of its kind (``rules.TYPICAL_H``)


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
        net = AltNet(); net.load_state_dict(torch.load(p, map_location="cpu")); nets.append(net.eval())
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


def peaks(heat, reg, x_off=0, y_off=0, core=None, min_score=0.05, size=None):
    """heat (10,h,w), reg (4,h,w) of one image or strip -> candidates {box, cls, score} in the image's pixels: per channel peaks, then NMS across channels (the classes of the armaduras and claves
    stay in the list: a sign that one of them explains better is theirs, not an alteracion's)"""
    out = []; t = torch.from_numpy(heat)[None]
    keep = FX.keep_peaks(heat, min_score) if FAST else None
    if keep is None: keep = (F.max_pool2d(t, 3, 1, 1)[0].numpy() == heat) & (heat >= min_score)
    for k, y, x in zip(*np.nonzero(keep)):
        cx, cy = x * STRIDE + (STRIDE - 1) / 2.0 + x_off, y * STRIDE + (STRIDE - 1) / 2.0 + y_off
        if core is not None and not (core[0] <= cx < core[1]): continue
        if size is not None and not (0 <= cx < size[1] and 0 <= cy < size[0]): continue
        l, tp, r, b = (reg[:, y, x] * SP).tolist(); bx = [cx - l, cy - tp, cx + r, cy + b]
        if size is not None: bx = [max(0.0, bx[0]), max(0.0, bx[1]), min(float(size[1]), bx[2]), min(float(size[0]), bx[3])]
        out.append({"box": bx, "cls": int(k), "score": float(heat[k, y, x])})
    out.sort(key=lambda p: -p["score"]); res = []
    for p in out:
        if p["box"][2] - p["box"][0] < 4 or p["box"][3] - p["box"][1] < 4: continue
        if all(R.iou(p["box"], q["box"]) < 0.4 for q in res): res.append(p)
    return res


def predict_maps(net, img, device, max_px=6_000_000, amp=True, min_score=0.05):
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
        if all(R.iou(p["box"], q["box"]) < 0.4 for q in res): res.append(p)
    return res


# ------------------------------------------------------------------------------------------------ from candidates to the contract
def _r(b): return [round(float(v), 1) for v in b]


def merge_bemoles(items: list) -> list:
    """two bemoles pressed together at one height (side by side, the same height) are ONE doble bemol: replaced by a doble-bemol candidate on their union"""
    items = sorted(items, key=lambda p: -p["score"]); used = set(); extra = []
    for i, a in enumerate(items):
        if i in used or a["cls"] != 1: continue
        for j, b in enumerate(items):
            if j <= i or j in used or b["cls"] != 1: continue
            gap = max(a["box"][0], b["box"][0]) - min(a["box"][2], b["box"][2]); dy = abs((a["box"][1] + a["box"][3]) / 2 - (b["box"][1] + b["box"][3]) / 2)
            if dy <= 5 and -6 <= gap <= 4:
                u = [min(a["box"][0], b["box"][0]), min(a["box"][1], b["box"][1]), max(a["box"][2], b["box"][2]), max(a["box"][3], b["box"][3])]
                if (u[2] - u[0]) <= 2.5 * SP: used |= {i, j}; extra.append({"box": u, "cls": 4, "score": min(a["score"], b["score"]), "merged": True}); break
    return [p for k, p in enumerate(items) if k not in used] + extra


def build(items, img, staffs, nl=None, lw=3, arm=(), keep_score=0.1):
    """candidates -> {"alteraciones", "dropped"}: boxes refined on the ink, place and pentagrama by code, every rule of ``rules.py`` applied (a candidate that breaks one is in ``dropped``)"""
    if nl is None: nl, _, _, lw = R.nl_of(img, staffs)
    # the network's classes 5 to 7 (a sign of an armadura) are signs too: the Claves and Armadura detector (``arm``) is the judge. A diagonal stack of becuadros before an acorde looks like a change of armadura
    # (rachmaninoff sonatas p0127, 3 lost in silence, 2026-12-10)
    H, W = img.shape; cand = [p for p in items if p["cls"] < 5 and p["score"] >= keep_score]
    for p in items:
        if 5 <= p["cls"] <= 7 and p["score"] >= 0.4 and not any(R.iou(p["box"], q["box"]) >= 0.4 and q["score"] >= 0.4 for q in cand): cand.append({**p, "cls": p["cls"] - 5, "as_armadura": True})
    cand = merge_bemoles(cand); cand.sort(key=lambda p: -p["score"]); kept, dropped = [], []
    arm = list(arm)
    for p in cand:
        kind = KIND_OF[p["cls"]]; sp = SP
        drop = lambda rule, bx=None: dropped.append({"rule": rule, "box": _r(bx or p["box"]), "kind": kind, "score": round(p["score"], 4)})
        pent0 = R.pent_of(staffs, (p["box"][0] + p["box"][2]) / 2, (p["box"][1] + p["box"][3]) / 2) if staffs else None
        if pent0 is not None: sp = max(8.0, staffs[pent0].sp((p["box"][0] + p["box"][2]) / 2))
        bx = [float(v) for v in p["box"]]   # the network's box as it is: its anchor is within 0.7 px of the truth's (sd) on val; growing it to the connected ink made it worse (a stem, a line or a head joins the piece)
        if R.tight_box(nl, bx) is None: drop("empty"); continue
        tb = R.tight_box(nl, bx)
        if max(tb[0] - bx[0], tb[1] - bx[1], bx[2] - tb[2], bx[3] - tb[3]) > 3.0: bx = [float(v) for v in tb]   # not tight: shrunk to the ink (rule ``not-tight``)
        pent, place = R.place_of(bx, kind, staffs) if staffs else (None, None)
        it = {"box": bx, "kind": kind, "pentagrama": pent, "place": place, "score": p["score"], "enl": bool(p.get("enl"))}
        v = R.check_one(it, nl, staffs, H, W)
        if v == ["size"] and p.get("enl") and R.SIZE[kind][2] * 0.9 * sp > bx[3] - bx[1] > 0.7 * R.SIZE[kind][2] * sp:
            # a sign of small print read on the enlarged image whose ink box (the faint tips of its strokes are not ink) is a few px under the shortest sign of its kind: the box is grown back by up to 2.9 px a side
            # (inside the network's own box, so the white border stays under the 3 px of ``not-tight``)
            nb = [max(p["box"][0], bx[0] - 2.9), max(p["box"][1], bx[1] - 2.9), min(p["box"][2], bx[2] + 2.9), min(p["box"][3], bx[3] + 2.9)]
            pent2, place2 = R.place_of(nb, kind, staffs) if staffs else (None, None); it2 = {**it, "box": nb, "pentagrama": pent2, "place": place2}
            if not R.check_one(it2, nl, staffs, H, W): bx, it, v = nb, it2, []
        if v: drop(v[0], bx); continue
        if any(R.iou(bx, a["box"]) >= 0.3 or R.inside(bx, a["box"]) >= 0.5 for a in arm): drop("on-armadura", bx); continue
        clash = next((q for q in kept if R.iou(bx, q["box"]) > 0.3 or (R.inside(bx, q["box"]) > 0.6 and kind == q["kind"])), None)
        if clash is not None: drop("duplicate", bx); continue
        nest = next((q for q in kept if (R.inside(q["box"], bx) >= 0.6 and R.area(bx) > R.area(q["box"])) or (R.inside(bx, q["box"]) >= 0.6 and R.area(q["box"]) >= R.area(bx))), None)
        if nest is not None: drop("two-signs", bx); continue
        kept.append({**it, "merged": p.get("merged", False)})
    # small / parentheses
    by = {}
    for q in kept: by.setdefault(q["kind"], []).append(q["box"][3] - q["box"][1])
    out = []
    for q in sorted(kept, key=lambda q: (q["pentagrama"], q["box"][0])):
        sp = max(8.0, staffs[q["pentagrama"]].sp((q["box"][0] + q["box"][2]) / 2)) if staffs and q["pentagrama"] is not None else SP
        ref = float(np.median(by[q["kind"]])) if len(by[q["kind"]]) >= 3 else R.TYPICAL_H[q["kind"]] * sp
        ref = max(ref, 0.0); small = (q["box"][3] - q["box"][1]) < 0.75 * max(ref, R.TYPICAL_H[q["kind"]] * sp * 0.9)
        try: parens = bool(T.parentheses_around(nl, [int(v) for v in q["box"]], lw))
        except Exception: parens = False
        out.append({"box": _r(q["box"]), "kind": q["kind"], "small": bool(small), "parens": parens, "pentagrama": q["pentagrama"], "place": q["place"], "score": round(float(q["score"]), 4), **({"enl": True} if q.get("enl") else {})})
    return {"alteraciones": out, "dropped": dropped}


def _small(p, staffs):
    """is the candidate a small sign: its height is under ``ENL_SMALL`` of the typical one of its kind at the pentagrama's size"""
    b = p["box"]; cx, cy = 0.5 * (b[0] + b[2]), 0.5 * (b[1] + b[3]); pent = R.pent_of(staffs, cx, cy) if staffs else None
    sp = max(8.0, staffs[pent].sp(cx)) if pent is not None else SP
    return (b[3] - b[1]) < ENL_SMALL * R.TYPICAL_H[KIND_OF[p["cls"]]] * sp


def second_pass(net, img, device, max_px, amp, min_score, first, staffs, zoom: float = ENL):
    """``first`` (the candidates of the first pass) with the small signs read again on the image enlarged ``zoom`` times: the network was trained on normal signs, a sign of small print is seen better when it is
    enlarged (liszt rhapsodies p0007: sostenidos of 0.21 to 0.6 become 0.5 to 0.96, and their boxes are taller). A candidate of the enlarged pass (its box back in the image's pixels) is taken when it is SMALL
    (``_small``) and no normal-sized candidate of the first pass stands on it; the small candidates of the first pass that a small one of the enlarged pass stands on are replaced by it. Boxes of an armadura's class
    (5 to 7) are never moved. Everything goes through ``build`` as before: its rules and duplicates decide"""
    big = cv2.resize(img, None, fx=zoom, fy=zoom, interpolation=cv2.INTER_CUBIC); mine = []
    for p in predict_maps(net, big, device, max_px, amp, min_score):
        if p["cls"] >= 5: continue
        q = {**p, "box": [v / zoom for v in p["box"]], "enl": True}
        if _small(q, staffs): mine.append(q)
    on = lambda b, a: R.iou(b, a) >= 0.25 or R.inside(b, a) >= 0.5 or R.inside(a, b) >= 0.5
    normal = [p for p in first if p["cls"] < 5 and not _small(p, staffs)]
    mine = [q for q in mine if not any(on(q["box"], p["box"]) for p in normal)]
    keep = [p for p in first if not (p["cls"] < 5 and _small(p, staffs) and any(on(p["box"], q["box"]) for q in mine))]
    return keep + mine


class Detector:
    def __init__(self, run: str, device: str = "cuda", amp: bool | None = None, max_px: int = 6_000_000, min_score: float = 0.05, claves: str = "r3,r4", enlarge: bool = True):
        self.net = load(run, device); self.device = device; self.amp = (device == "cuda") if amp is None else amp; self.max_px = max_px; self.min_score = min_score
        self.claves_run = claves; self._claves = None; self.enlarge = enlarge

    @property
    def claves(self):
        if self._claves is None:
            from ..claves.predict import Detector as CD
            self._claves = CD(self.claves_run, self.device)
        return self._claves

    def arm_of(self, img, staffs):
        """the armaduras of the Claves and Armadura detector on this image: [{"box"}] (each armadura's box and each of its signs)"""
        d = self.claves.detect(img, staffs); out = []
        for a in d["armaduras"]:
            if a["score"] < ARM_THR: continue
            out.append({"box": a["box"]}); out += [{"box": s["box"]} for s in a["signs"]]
        return out

    def detect(self, img: np.ndarray, staffs=None, arm=None, keep_score: float = 0.1) -> dict:
        """``img`` grey uint8, 24 px per staff space. ``staffs``: list of rules.Staff (the OCR's or the segmenter's lines) or None (found on the image); ``arm``: boxes of the armaduras found by the
        Claves and Armadura detector, or None to run it here"""
        if staffs is None: staffs = R.find_staffs(img)
        if arm is None: arm = self.arm_of(img, staffs)
        items = predict_maps(self.net, img, self.device, self.max_px, self.amp, self.min_score)
        if self.enlarge: items = second_pass(self.net, img, self.device, self.max_px, self.amp, self.min_score, items, staffs)
        r = build(items, img, staffs, arm=arm, keep_score=keep_score); r["arm"] = [{"box": _r(a["box"])} for a in arm]
        return r


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--run", required=True); ap.add_argument("--tiles", default=""); ap.add_argument("--crops-of", default=""); ap.add_argument("--crops", default=""); ap.add_argument("--images", nargs="*", default=[])
    ap.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu"); ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--max-px", type=int, default=6_000_000); ap.add_argument("--out", default=""); ap.add_argument("--min-score", type=float, default=0.05)
    ap.add_argument("--only-pdfs", default=""); ap.add_argument("--only-categoria", default="alteraciones"); ap.add_argument("--read-test-once", action="store_true")
    a = ap.parse_args(argv)
    if "test" in (a.tiles, a.crops_of) and not a.read_test_once:
        print("refused: granular test is read once, by the orchestrator (--read-test-once)", file=sys.stderr); return 2
    torch.set_num_threads(a.threads); cv2.setNumThreads(1)
    from . import known as K
    det = Detector(a.run, a.device, max_px=a.max_px, min_score=a.min_score); base = Path(a.out) if a.out else OUT / a.run.replace(",", "+")
    only = tuple(x for x in a.only_pdfs.split(",") if x); timing = {}

    def run(items, name, tile_boxes=None, use_ocr=False):
        d = base / name; d.mkdir(parents=True, exist_ok=True); t0 = time.time(); n = 0
        for i, p, cid in items:
            im = p if isinstance(p, np.ndarray) else cv2.imread(str(p), cv2.IMREAD_GRAYSCALE)
            if im is None: print("cannot read", p, file=sys.stderr); continue
            st = None
            if tile_boxes is not None and i in tile_boxes: st = R.staffs_for_tile(tile_boxes[i][0], tile_boxes[i][1], im.shape[1])
            if use_ocr and cid:
                o, _ = T.load_ocr(cid)
                if o and "staffs" in o: st = R.staffs_from_ocr(o, im.shape[1])
            (d / f"{i}.json").write_text(json.dumps(det.detect(im, st))); n += 1
        dt = time.time() - t0
        return {"images": n, "seconds": round(dt, 2), "ms_per_image": round(1000 * dt / max(1, n), 1), "device": a.device}
    if a.tiles:
        sm = [s for lst in K.samples_by_crop().values() for s in lst if s["split"] == a.tiles and (a.only_categoria == "all" or s["categoria"] == a.only_categoria) and (not only or s["crop"].split("__p0")[0] in only)]
        timing["tiles"] = {"split": a.tiles, **run([(s["id"], T.TILES / s["tile"], None) for s in sm], f"tiles-{a.tiles}", {s["id"]: (s["crop"], s["tile_box"]) for s in sm}, False)}
    if a.crops_of or a.crops:
        ids = K.crops_of(a.crops_of) if a.crops_of else a.crops.split(",")
        ids = [c for c in ids if not only or c.split("__p0")[0] in only]
        timing["crops"] = {"split": a.crops_of, **run([(c, T.CROPS / T._crop_rows()[c]["image"], c) for c in ids], f"crops-{a.crops_of}" if a.crops_of else "crops", None, True)}
    if a.images:
        timing["images"] = run([(Path(p).stem, p, None) for p in a.images], "images")
    base.mkdir(parents=True, exist_ok=True); (base / f"timing-{a.device}.json").write_text(json.dumps(timing, indent=1)); print(json.dumps(timing))
    return 0


if __name__ == "__main__":
    sys.exit(main())
