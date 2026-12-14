# Copied from aitu-backend/ocr/lab/granular/det/otros/predict.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""Runs the Trinos detector: the network's two maps (tr letters / wavy line) of an image, then CODE: the letters and the lines are found as pieces of the maps, joined (a "tr" and the wavy line that follows it = one
``tr-zigzag``), measured tight on the ink, given the note they stand over (the heads of the Grupos detector: ``det/grupos``, finished, imported) and passed through the rules.

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m aitu_backend.ocr.granular.det.otros.predict --run r1 --tiles val|--crops-of val [--only-pdfs a,b] [--device cuda] [--thr 0.5] [--out DIR]

Output ``<out>/<id>.json``: ``{"trinos": [...], "dropped": [{"why", "box", "kind", "score"}]}`` in pixels of the image (``det/README.md`` section 12). A trino = ``{"box", "kind", "wave", "note": {"head", "x"},
"alteracion", "pentagrama", "score"}``; ``dropped`` is what the rules took out (drawn by ``view.py`` too).
Rules (``why``): a letters box of an impossible size; a wave that is vertical (an arpegio), a zigzag inside a pentagrama, a long wave with no letters (the end of a line whose letters are in the line before:
``continuation``), a sign with no head of a note under it (``no-note``), a box that holds a head or a stem (``holds-a-note``)."""
from __future__ import annotations
import argparse, json, sys, time
from pathlib import Path
import cv2, numpy as np, torch
from . import known as K, rules as RU
from .model import TrNet, prep

MODELS = K.WEIGHTS; OUT = K.OUT; SP = 24.0


def load(run: str, device: str = "cuda"):
    nets = []
    for r in run.split(","):
        n = TrNet().to(device); n.load_state_dict(torch.load(MODELS / r / "weights.pt", map_location=device)); nets.append(n.eval())
    return nets


@torch.no_grad()
def maps(nets, img: np.ndarray, device: str, amp: bool = True, max_px: int = 4_000_000) -> np.ndarray:
    """-> (2, H/2, W/2) probabilities (float16): the average of the nets, the image padded to a multiple of 32 with white (the pad is cut)"""
    H, W = img.shape; ph, pw = (-H) % 32, (-W) % 32; im = np.pad(img, ((0, ph), (0, pw)), constant_values=255)
    out = np.zeros((2, (H + ph) // 2, (W + pw) // 2), np.float32)
    rows = max(256, (max_px // im.shape[1]) // 32 * 32); strips = [(a, min(im.shape[0], a + rows)) for a in range(0, im.shape[0], rows)]
    for a, b in strips:
        x = prep(im[a:b]).to(device)
        for net in nets:
            with torch.autocast(device, dtype=torch.bfloat16, enabled=amp): o = net(x)
            out[:, a // 2:b // 2] += torch.sigmoid(o.float())[0].cpu().numpy() / len(nets)
    return out[:, :(H + 1) // 2, :(W + 1) // 2].astype(np.float16)


def ink_of(img):
    thr = int(np.clip(cv2.threshold(img, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[0], 128, 180)); return img < min(205, thr + 25)


def up(m, shape): return cv2.resize(m.astype(np.uint8), (m.shape[1] * 2, m.shape[0] * 2), interpolation=cv2.INTER_NEAREST)[:shape[0], :shape[1]] > 0


def pieces(P, ink, thr, close, shape, min_px, low=None):
    """-> [{"box" (tight on the ink the map explains), "score", "mask"}]: the connected pieces of ``P > thr`` closed by ``close`` (half-res kernel (h, w)), each box measured on the ink of the full-res mask"""
    m = P > thr; ml = (P > low) if low is not None else m   # hysteresis: the pieces of ``P > low`` that hold a seed of ``P > thr`` (the faint end of a thin wavy line)
    cl = cv2.morphologyEx(ml.astype(np.uint8), cv2.MORPH_CLOSE, np.ones(close, np.uint8)); n, lab, st, _ = cv2.connectedComponentsWithStats(cl, connectivity=8); out = []
    for i in range(1, n):
        x, y, w, h, a = st[i]
        if (m & (lab == i)).sum() < min_px: continue
        sel = ml & (lab == i); full = up(cv2.dilate(sel.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0, shape) & ink
        ys, xs = np.nonzero(full)
        if len(ys) < 4: continue
        cols = np.unique(xs); cy = np.array([ys[xs == c].mean() for c in cols]); k = max(1, len(cy) // 6)
        sm = np.convolve(cy, np.ones(3) / 3, "valid") if len(cy) >= 3 else cy
        out.append({"box": [float(xs.min()), float(ys.min()), float(xs.max() + 1), float(ys.max() + 1)], "score": float(P[sel].mean()), "peak": float(P[sel].max()), "cstd": float(sm.std()) if len(sm) > 2 else 0.0, "n": int(len(ys))})
    return out


def merge_waves(Wv: list) -> list:
    """the pieces of ONE wavy line that a stem, a slur or a note cut: pieces at the same height (the vertical centres within 0.7 space) and less than 5 spaces apart are one line (box = their union, score = the mean)"""
    Wv = sorted(Wv, key=lambda v: v["box"][0]); out = []
    for v in Wv:
        for o in out:
            b, c = o["box"], v["box"]; gap = (c[0] - b[2]) / SP
            if -1.0 <= gap <= 5.0 and abs((b[1] + b[3]) / 2 - (c[1] + c[3]) / 2) <= 0.7 * SP and (b[3] - b[1]) / SP < 1.6 and (c[3] - c[1]) / SP < 1.6:
                n = o["n"] + v["n"]; o["box"] = [min(b[0], c[0]), min(b[1], c[1]), max(b[2], c[2]), max(b[3], c[3])]; o["score"] = (o["score"] * o["n"] + v["score"] * v["n"]) / n; o["cstd"] = max(o["cstd"], v["cstd"]); o["peak"] = max(o["peak"], v["peak"]); o["n"] = n; break
        else: out.append(dict(v))
    return out


def decode(P: np.ndarray, img: np.ndarray, staffs, heads, palos=(), thr: float = 0.5, alt=None) -> dict:
    """``P`` (2, H/2, W/2) maps, ``heads`` the boxes of the heads of the image (Grupos ``cabezas``), ``palos`` its stems -> {"trinos", "dropped"} (the scores are not thresholded: the caller thresholds)"""
    P = P.astype(np.float32); H, W = img.shape; ink = ink_of(img); dropped = []
    L = pieces(P[0], ink, 0.4, (3, 9), (H, W), 6); Wv = pieces(P[1], ink, 0.22, (3, 22), (H, W), 6, low=0.1)   # seeds from 0.22: a thin faint line after a tr counts; a line with no letters needs a peak of 0.4
    drop = lambda why, b, kind, s: dropped.append({"why": why, "box": [round(v, 1) for v in b], "kind": kind, "score": round(float(s), 3)})
    Wv = merge_waves(Wv)
    items = []; used = set()
    for l in L:
        b = l["box"]; w, h = (b[2] - b[0]) / SP, (b[3] - b[1]) / SP
        if not (0.7 <= h <= 3.4 and 0.8 <= w <= 3.6): drop("letters-size", b, "tr", l["score"]); continue
        pair = None
        for j, v in enumerate(Wv):
            if j in used: continue
            vb = v["box"]; gap = (vb[0] - b[2]) / SP; ov = min(b[3], vb[3]) - max(b[1], vb[1])
            if -0.7 <= gap <= 1.6 and ov > 0 and (pair is None or gap < pair[0]): pair = (gap, j)
        if pair is not None: used.add(pair[1])
        items.append({"letters": b, "wave": Wv[pair[1]]["box"] if pair else None, "score": l["score"] if not pair else 0.5 * (l["score"] + Wv[pair[1]]["score"]), "kind": "tr-zigzag" if pair else "tr"})
    from . import tail as TL
    for it in items:   # the wavy line of the letters: the one the network missed, and the rest of a line it cut short (rules on the ink)
        wv = it["wave"] or TL.wave_after(img, it["letters"])
        if wv is not None: it["wave"], it["kind"] = [float(v) for v in TL.extend(img, wv)], "tr-zigzag"
    for j, v in enumerate(Wv):
        if j in used: continue
        if any(it["wave"] and RU.inter(v["box"], it["wave"]) > 0.5 * RU.area(v["box"]) for it in items if it["letters"]): continue   # a piece of the wavy line of a tr
        b = v["box"]; w, h = (b[2] - b[0]) / SP, (b[3] - b[1]) / SP
        if v["peak"] < 0.4: drop("weak-wave", b, "zigzag", v["score"]); continue
        if h > 1.8 or h > w * 1.2 and w < 3.0: drop("wave-vertical", b, "zigzag", v["score"]); continue
        if w < 0.8: drop("wave-short", b, "zigzag", v["score"]); continue
        if h < 0.34 and v["cstd"] < 0.9: drop("flat-dashes", b, "zigzag", v["score"]); continue   # the dashes of an octava, a hairpin, a dotted line: no wave
        if w > 6.0 or b[0] <= 2: drop("continuation", b, "zigzag", v["score"]); continue
        items.append({"letters": None, "wave": b, "score": v["score"], "kind": "zigzag"})
    trinos = []
    for it in items:
        sb = it["letters"] or it["wave"]; box = it["letters"] or it["wave"]; kind = it["kind"]
        if any(RU.inter(box, hb) > 0.25 * min(RU.area(box), RU.area(hb)) for hb in heads): drop("holds-a-note", box, kind, it["score"]); continue
        hb, pent = RU.note_of(sb, kind, heads, staffs)
        if hb is None: drop("no-note", box, kind, it["score"]); continue
        if kind == "zigzag" and staffs:   # a zigzag inside the staff is a mordente only when its note stands right under it
            p_, side, d_ = RU.pentagrama_of(staffs, *RU.ctr(box))
            if side == "inside" and not (RU.ctr(hb)[1] > box[3] and (RU.ctr(hb)[1] - box[3]) / SP <= 3.5): drop("zigzag-inside-staff", box, kind, it["score"]); continue
        al = None
        if alt is not None:
            from . import alt as AL
            r_ = AL.find(alt, img, [it["letters"] or it["wave"]]); al = {"box": [round(v, 1) for v in r_["box"]], "kind": r_["kind"]} if r_ else None
        trinos.append({"box": [round(v, 1) for v in box], "kind": kind, "wave": [round(v, 1) for v in it["wave"]] if (it["wave"] and kind != "tr") else None, "note": {"box": [round(v, 1) for v in hb], "x": round(RU.ctr(hb)[0], 1)},
                       "alteracion": al, "pentagrama": pent, "score": round(it["score"], 3)})
    return {"trinos": trinos, "dropped": dropped}


class Detector:
    def __init__(self, run: str = "r1", device: str = "cuda", gr_run: str = "g234", alt: str = "weights.pt"):
        self.device = device; self.nets = load(run, device); self.gr = None; self.gr_run = gr_run
        from . import alt as AL
        self.alt = AL.AltNet(); self.alt.load_state_dict(torch.load(AL.W_ / alt, map_location="cpu")); self.alt.eval() if alt else None

    def grupos(self, img, staffs):
        if self.gr is None:
            from ..grupos import predict as GP
            self.gr = GP.Detector(GP.weights_of(self.gr_run), self.device)
        from ..figuras import predict as FP
        return self.gr.predict(img, staffs=FP.to_grupos_staffs(staffs))

    def detect(self, img: np.ndarray, staffs, G: dict | None = None, thr: float = 0.5) -> dict:
        P = maps(self.nets, img, self.device, amp=self.device == "cuda"); G = G if G is not None else self.grupos(img, staffs)   # bf16 on the CPU is ~50x slower (Phase 5)
        heads = [c["box"] for c in G["cabezas"] if c.get("score", 1.0) >= 0.4]; self.last_heads = heads
        return decode(P, img, staffs, heads, [p["box"] for p in G.get("palos", [])], thr, self.alt)


def gcache_dir(gr_run="g234") -> Path: return OUT / "gcache" / gr_run


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--run", required=True); ap.add_argument("--tiles", default=""); ap.add_argument("--crops-of", default=""); ap.add_argument("--only-pdfs", default=""); ap.add_argument("--device", default="cuda"); ap.add_argument("--thr", type=float, default=0.5)
    ap.add_argument("--out", default=""); ap.add_argument("--threads", type=int, default=3); ap.add_argument("--read-test-once", action="store_true"); ap.add_argument("--gr-run", default="g234"); ap.add_argument("--alt", default="weights.pt")
    a = ap.parse_args(argv)
    if "test" in (a.tiles, a.crops_of) and not a.read_test_once: print("refused: granular test is read once, by the orchestrator (--read-test-once)", file=sys.stderr); return 2
    torch.set_num_threads(a.threads); cv2.setNumThreads(1)
    if a.device == "cuda": torch.cuda.set_per_process_memory_fraction(4.0 / 24.0)
    from ..adornos import common as C
    only = tuple(x for x in a.only_pdfs.split(",") if x); det = Detector(a.run, a.device, a.gr_run, a.alt); tag = a.run.replace(",", "+")
    items = []
    if a.crops_of: items += [("crop", c, c) for c in K.crops_of(a.crops_of) if not only or c.split("__p0")[0] in only]
    if a.tiles: items += [("tile", s["id"], s) for s in K.tile_samples(a.tiles) if not only or s["crop"].split("__p0")[0] in only]
    base = Path(a.out) if a.out else OUT / tag; gd = gcache_dir(a.gr_run); gd.mkdir(parents=True, exist_ok=True); n = 0; t0 = time.time()
    for kind, name, src in items:
        d = base / ("tiles-" + a.tiles if kind == "tile" else "crops-" + a.crops_of); d.mkdir(parents=True, exist_ok=True)
        im, st, gst = C.inputs_of_crop(src) if kind == "crop" else C.inputs_of_tile(src)
        gf = gd / f"{name.replace('/', '_')}.json"
        if gf.is_file(): G = json.loads(gf.read_text())
        else: G = det.grupos(im, st); gf.write_text(json.dumps({"cabezas": G["cabezas"], "palos": G["palos"]}))
        pred = det.detect(im, st, {"cabezas": G["cabezas"], "palos": G.get("palos", [])}); (d / f"{name}.json").write_text(json.dumps(pred)); n += 1
        if a.device == "cuda": torch.cuda.empty_cache()
    print(f"{n} images in {time.time() - t0:.0f}s -> {base}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
