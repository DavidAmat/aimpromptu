# Copied from aitu-backend/ocr/lab/granular/det/octavas/predict.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""Runs the Octavas detector: the network's three maps (dash / number 8 / number 15) of an image, then CODE that joins the dashes along a line into one octava, bridges the gaps (a note, a stem, a slur
that crosses the line does not cut it), finds the two ends and the hook, takes the number that stands before the line, and assigns kind + pentagrama + side.

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m aitu_backend.ocr.granular.det.octavas.predict --run r1 --crops-of val [--tiles val] [--device cuda] [--thr 0.4] [--out DIR]

Output ``<out>/<id>.json``: ``{"octavas": [{"kind", "numero": [x0,y0,x1,y1] or null, "linea": [x0,y0,x1,y1], "line": [[x, y], ...], "has_start", "has_end", "hook", "pentagrama", "side", "score"}],
"dropped": [{"why", "box", "score"}]}`` in pixels of the image (``det/README.md`` section 7). ``dropped`` is what the rules took out (drawn by ``view.py`` too).
Rules: a line inside a pentagrama's band, further than 9 spaces from every staff, a line of less than 2 spaces, a line with no number that neither starts at the border of the image nor in the first
6 spaces of its staff (the end of an octava whose number is in another línea has no start: fine at the border; in the middle of a línea a line alone is a cresc., a pedal...), a number with no line (fingering)."""
from __future__ import annotations
from aitu_backend.ocr.weights import det as _weights  # noqa: E402
import argparse, json, sys, time
from pathlib import Path
import cv2, numpy as np, torch
from . import rules as RU
from .model import OctNet, prep
from .finish import finish

MODELS = _weights("octavas")
OUT = Path("/mnt/ssd2/aimpromptu/ocr/granular/det/octavas")
SP = 24.0


def load(run: str, device: str = "cuda") -> OctNet:
    net = OctNet().to(device); net.load_state_dict(torch.load(MODELS / run / "weights.pt", map_location=device)); return net.eval()


@torch.no_grad()
def maps(net, img: np.ndarray, device: str, amp: bool = True, max_px: int = 5_000_000) -> np.ndarray:
    """-> (3, H/2, W/2) probabilities (float16) of the image padded to a multiple of 32 with white (the pad is cut)"""
    H, W = img.shape; ph, pw = (-H) % 32, (-W) % 32; im = np.pad(img, ((0, ph), (0, pw)), constant_values=255)
    out = np.zeros((3, (H + ph) // 2, (W + pw) // 2), np.float16)
    strips = [(0, im.shape[0])] if im.size <= max_px else [(a, min(im.shape[0], a + max(256, (max_px // im.shape[1]) // 32 * 32))) for a in range(0, im.shape[0], max(256, (max_px // im.shape[1]) // 32 * 32))]
    for a, b in strips:
        x = prep(im[a:b]).to(device)
        with torch.autocast(device, dtype=torch.bfloat16 if device == "cuda" else torch.bfloat16, enabled=amp):
            o = net(x)
        out[:, a // 2:b // 2] = torch.sigmoid(o.float())[0].cpu().numpy().astype(np.float16)
    return out[:, :(H + 1) // 2, :(W + 1) // 2]


def has_start_edge(c, W): return False


def _comps(m):
    n, lab, st, cen = cv2.connectedComponentsWithStats(m.astype(np.uint8), connectivity=8); return n, lab, st


def decode(P: np.ndarray, img: np.ndarray, staffs, thr: float = 0.5, gap_sp: float = 2.6, merge_sp: float = 8.0, dash_thr: float = 0.5, num_thr: float = 0.5, rules: bool = True) -> dict:
    """``P`` (3, H/2, W/2) probabilities, ``staffs`` list of rules.Staff -> {"octavas": [...], "dropped": [...]} (the scores are not thresholded: the caller thresholds)"""
    H, W = img.shape; h2, w2 = P.shape[1:]; P = P.astype(np.float32); dm = P[0] > dash_thr; dropped = []
    G = int(round(gap_sp * SP / 2))
    closed = cv2.morphologyEx(dm.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((3, G), np.uint8))   # joins the dashes of a line across a gap; 3 rows of tolerance
    n, lab, st = _comps(closed)
    # numbers: blobs of the 8 and 15 maps (the glyphs of "8va" joined)
    both = np.maximum(P[1], P[2]); nm = both > num_thr
    n2, l2, _ = _comps(both > 0.2)   # a faint number (0.2 to ``num_thr``): its blob counts only before a line of 4 spaces or more (``weak``)
    for i in range(1, n2):
        if (l2 == i).sum() >= 3 and not (nm & (l2 == i)).any(): nm |= l2 == i
    nclosed = cv2.morphologyEx(nm.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((5, 9), np.uint8)); nn, nlab, nst = _comps(nclosed)
    blobs = []
    for i in range(1, nn):
        x, y, w, h, a = nst[i]
        if a < 3: continue
        mk = (nlab == i) & nm; s8 = float(P[1][mk].mean()) if mk.any() else 0.0; s15 = float(P[2][mk].mean()) if mk.any() else 0.0
        blobs.append({"box": [2.0 * x, 2.0 * y, 2.0 * (x + w), 2.0 * (y + h)], "is15": float(P[2][mk].sum()) > float(P[1][mk].sum()), "score": max(s8, s15) if mk.any() else 0, "used": False, "weak": float(both[mk].max()) <= num_thr if mk.any() else True})
        if a < 6 and not blobs[-1]["weak"]: blobs.pop()
    # the number box is tight on the ink: the connected ink pieces (the dashes taken out) that the number map explains by 10 % or 12 px, joined
    thr_ink = int(np.clip(cv2.threshold(img, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[0], 128, 180)); ink = (img < thr_ink); ink_loose = img < min(205, thr_ink + 40); dm_full = cv2.resize(dm.astype(np.uint8), (w2 * 2, h2 * 2), interpolation=cv2.INTER_NEAREST)[:H, :W] > 0
    ink = ink & ~(cv2.dilate(dm_full.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0); nm_full = cv2.resize(nm.astype(np.uint8), (w2 * 2, h2 * 2), interpolation=cv2.INTER_NEAREST)[:H, :W] > 0
    ni, ilab, ist, _ = cv2.connectedComponentsWithStats(ink.astype(np.uint8), connectivity=8)
    for b in blobs:
        x0, y0, x1, y1 = [int(v) for v in b["box"]]; x0, y0, x1, y1 = max(0, x0 - 3), max(0, y0 - 3), min(W, x1 + 3), min(H, y1 + 3); ids = np.unique(ilab[y0:y1, x0:x1]); ids = ids[ids > 0]; bx = []
        for k in ids:
            x, y, w, h, a = ist[k]
            if w > 3.5 * SP or h > 3.2 * SP: continue
            inside = (nm_full[y:y + h, x:x + w] & (ilab[y:y + h, x:x + w] == k)).sum()
            if inside >= 0.1 * a or inside >= 12: bx.append((x, y, x + w, y + h))
        if bx and max(q[3] for q in bx) - min(q[1] for q in bx) >= 0.7 * (b["box"][3] - b["box"][1]): b["box"] = [float(min(q[0] for q in bx)), float(min(q[1] for q in bx)), float(max(q[2] for q in bx)), float(max(q[3] for q in bx))]
    chains = []; nd, dlab, _, _ = cv2.connectedComponentsWithStats(dm.astype(np.uint8), connectivity=8)
    for i in range(1, n):
        x, y, w, h, a = st[i]; mk = (lab == i) & dm
        if mk.sum() < 3: continue
        ys, xs = np.nonzero(mk); chains.append({"x0": 2.0 * xs.min(), "x1": 2.0 * (xs.max() + 1), "y0": 2.0 * ys.min(), "y1": 2.0 * (ys.max() + 1), "xs": xs * 2.0, "ys": ys * 2.0, "p": float(P[0][ys, xs].mean()), "n": int(mk.sum()), "ndash": int(len(np.unique(dlab[mk])))})
    chains.sort(key=lambda c: c["x0"])
    # the body of a chain: the dash rows (the hook is the tall part at an end); fit y(x) on the thin rows
    for c in chains:
        w = c["x1"] - c["x0"]; ys, xs = c["ys"], c["xs"]; med = np.median(ys)
        body = np.abs(ys - med) <= 5; hk = False; hl = 0.0
        if body.sum() >= 3:
            bx0, bx1 = xs[body].min(), xs[body].max(); yb = np.median(ys[body])
            tall = ~body & (np.abs(ys - yb) > 5)
            for end in (bx1, bx0):
                sel = tall & (np.abs(xs - end) <= 14)
                if sel.sum() >= 4 and (ys[sel].max() - ys[sel].min()) >= 0.35 * SP: hk = True; hl = float(ys[sel].max() - ys[sel].min()); c["hook_x"] = float(end)
        c["hook"] = hk; c["body_y"] = float(np.median(ys[body])) if body.sum() else float(med)
        if body.sum() >= 3 and (xs[body].max() - xs[body].min()) > 2 * SP: c["slope"] = float(np.polyfit(xs[body], ys[body], 1)[0])
        else: c["slope"] = 0.0
    # long-gap merge: two chains on the same line (a long text, a big gap) with no hook at the left one's end and no number before the right one are one octava
    def num_before(c):
        for b in blobs:
            bx0, by0, bx1, by1 = b["box"]; yc = (by0 + by1) / 2
            if b["weak"] and c["x1"] - c["x0"] < 4 * SP: continue
            if c["x0"] - 5 * SP <= bx1 <= c["x0"] + 1.5 * SP and abs(yc - c["body_y"]) <= 1.8 * SP: return b
        return None
    merged = []
    for c in chains:
        if merged:
            m = merged[-1]; yexp = m["body_y"] + m["slope"] * (c["x0"] - m["x0"]); gap = c["x0"] - m["x1"]
            if gap <= merge_sp * SP and abs(c["body_y"] - yexp) <= 5 and not m["hook"] and num_before(c) is None and gap > 0:
                xs = np.concatenate([m["xs"], c["xs"]]); ys = np.concatenate([m["ys"], c["ys"]])
                m.update(x1=c["x1"], y0=min(m["y0"], c["y0"]), y1=max(m["y1"], c["y1"]), xs=xs, ys=ys, hook=c["hook"], p=(m["p"] * m["n"] + c["p"] * c["n"]) / (m["n"] + c["n"]), n=m["n"] + c["n"]); continue
        merged.append(c)
    # a number inside a chain starts a new octava there
    chains = []
    for c in merged:
        cuts = []
        for b in blobs:
            bx0, by0, bx1, by1 = b["box"]
            if c["x0"] + 1.5 * SP < (bx0 + bx1) / 2 < c["x1"] - 1.5 * SP and abs((by0 + by1) / 2 - c["body_y"]) <= 1.8 * SP and b["score"] > 0.6: cuts.append(b)
        if not cuts: chains.append(c); continue
        cuts.sort(key=lambda b: b["box"][0]); edges = [c["x0"] - 1] + [b["box"][2] - 0.5 * SP for b in cuts] + [c["x1"] + 1]
        for a, bnd in zip(edges[:-1], edges[1:]):
            sel = (c["xs"] >= a) & (c["xs"] <= bnd)
            if sel.sum() >= 3:
                xs, ys = c["xs"][sel], c["ys"][sel]; chains.append({**c, "x0": float(xs.min()), "x1": float(xs.max() + 2), "y0": float(ys.min()), "y1": float(ys.max() + 2), "xs": xs, "ys": ys, "n": int(sel.sum()), "hook": c["hook"] and bnd >= c["x1"]})
    out = []
    side = lambda yv: RU.side_of(staffs, yv)
    dys, dxs = np.nonzero(dm); dxs = dxs * 2.0; dys = dys * 2.0
    for c in chains:
        # the hook: vertical dashes below (above) the last dash, not joined to the line by the horizontal closing (``ndash`` counts the dashes of the line itself)
        if True:
            xe = c["x1"]; yl = c["body_y"]; sel = (dxs >= xe - 12) & (dxs <= xe + 18) & (np.abs(dys - yl) <= 3.0 * SP)
            if sel.sum() >= 3:
                hy = dys[sel]; ext = float(hy.max() - hy.min())
                if ext >= 0.45 * SP and (np.abs(hy - yl) > 6).sum() >= 3:
                    c["hook"] = True; c["x1"] = float(max(c["x1"], dxs[sel].max() + 2)); c["y0"] = float(min(c["y0"], hy.min())); c["y1"] = float(max(c["y1"], hy.max() + 2))
    for c in chains:
        sp_ = RU.local_sp(staffs, (c["x0"] + c["x1"]) / 2) or SP; L = (c["x1"] - c["x0"]); yl = c["body_y"]
        b = num_before(c); has_num = b is not None
        pent, sd, dist = RU.pentagrama_of(staffs, (c["x0"] + c["x1"]) / 2, yl)
        why = None
        if L < 2 * SP: why = "short"
        elif not has_num and (L < 4 * SP or c.get("ndash", 9) < 4): why = "short-no-number"
        elif rules and sd == "inside": why = "inside-staff"
        elif rules and dist is not None and dist > 9.5: why = "far-from-staff"
        has_start = has_num or c["x0"] > 1.2 * SP * 0 + 0 and False
        at_border = c["x0"] <= 0.8 * SP
        st_x0 = RU.staff_x0(staffs, pent)
        if not has_num and not at_border and not (st_x0 is not None and c["x0"] <= st_x0 + 6 * SP) and why is None: why = "no-number-mid-linea"
        has_end = c["x1"] < W - 0.8 * SP
        sc_line = c["p"]; sc_num = b["score"] if b else 0.0
        score = float(np.sqrt(sc_line * sc_num)) if has_num else float(sc_line * 0.7)
        kind15 = b["is15"] if b else False
        kind = ("15ma" if sd != "below" else "15mb") if kind15 else ("8va" if sd != "below" else "8vb")
        line = [[float(c["x0"]), float(yl + c["slope"] * 0)], [float(c["x1"]), float(yl + c["slope"] * (c["x1"] - c["x0"]))]]
        # tight on the ink (the loose level of faint scans): the box shrinks to the ink it holds (an end that the image cuts stays at the border)
        sx0, sy0, sx1, sy1 = max(0, int(c["x0"])), max(0, int(c["y0"])), min(W, int(c["x1"]) + 1), min(H, int(c["y1"]) + 1); lo = ink_loose[sy0:sy1, sx0:sx1]
        if lo.any():
            yy, xx = np.nonzero(lo); c = {**c, "y0": float(sy0 + yy.min()), "y1": float(sy0 + yy.max() + 1)}
            if c["x0"] > 1: c["x0"] = float(sx0 + xx.min())
            if c["x1"] < W - 1: c["x1"] = float(sx0 + xx.max() + 1)
        item = {"kind": kind, "numero": [round(v, 1) for v in b["box"]] if b else None, "linea": [float(c["x0"]), float(c["y0"]), float(c["x1"]), float(c["y1"])], "line": line, "has_start": bool(has_num or not at_border and False or has_num), "has_end": bool(has_end),
                "hook": bool(c["hook"]), "pentagrama": pent, "side": "below" if sd == "below" else "above", "score": round(score, 4), "dash_score": round(sc_line, 4), "number_score": round(sc_num, 4)}
        item["has_start"] = bool(has_num or (not at_border and st_x0 is not None and c["x0"] > st_x0 + 6 * SP))
        # text: a word's letters (a printed "Edition", a title) have ink above and below the thin dashes; a dashed line has none but the hook, the notes' stems and a slur that cross it
        yc = int((item["linea"][1] + item["linea"][3]) / 2); bx0, bx1 = max(0, int(item["linea"][0])), int(item["linea"][2]) + 1; band = ink_loose[max(0, yc - 8):yc + 9, bx0:bx1]; body = ink_loose[max(0, int(item["linea"][1])):int(item["linea"][3]) + 1, bx0:bx1]
        clutter = float((band.sum() - body.sum()) / max(1, body.sum())); item["clutter"] = round(clutter, 3)
        if why is None and clutter > 0.35: why = "text-like"
        if b is not None: b["used"] = True
        if why: dropped.append({"why": why, "box": item["linea"], "score": item["score"], "kind": kind}); continue
        out.append(item)
    for b in blobs:
        if not b["used"] and b["score"] > 0.5: dropped.append({"why": "number-no-line", "box": b["box"], "score": round(b["score"], 3), "kind": "15" if b["is15"] else "8"})
    return {"octavas": out, "dropped": dropped}


END_GAP = 1.3 * SP   # the dashes stop this close to the end of their pentagrama and have no hook: the octava goes on in the next línea (3B.3.1)
END_GAP_HOOK = 6.0   # ... or 6 px when there is a hook (the "hook" of a line that runs into the end of the staff is the barline)


def open_ends(pred: dict, staffs) -> dict:
    """an octava whose dashes run into the end of their pentagrama (within ``END_GAP``, ``END_GAP_HOOK`` with a hook) is open at the end (``has_end`` false): the octava goes on in the next línea (the truth writes ``8va X start`` and no end:
    liszt rhapsodies p0035, debussy full works p0375, 9 of the 36 octavas of val ran into the end of the staff with ``has_end`` true). The image's own border rule of ``finish`` stays"""
    for o in pred["octavas"]:
        p = o.get("pentagrama")
        if not o["has_end"] or p is None or not staffs or not (0 <= p < len(staffs)): continue
        if staffs[p].x1 - o["linea"][2] <= (END_GAP_HOOK if o["hook"] else END_GAP): o["has_end"] = False
    return pred


class Detector:
    def __init__(self, run: str, device: str = "cuda", amp: bool | None = None, max_px: int = 5_000_000):
        self.net = None if run == "imgcode" else load(run, device); self.device = device; self.amp = (device == "cuda") if amp is None else amp; self.max_px = max_px

    def detect(self, img: np.ndarray, staffs=None, **kw) -> dict:
        """``img`` grey uint8, 24 px per staff space. ``staffs``: list of claves.rules.Staff or None (found on the image)"""
        if staffs is None: staffs = RU.find_staffs(img)
        if self.net is None:
            from . import imgcode
            return open_ends(finish(decode(imgcode.maps(img), img, staffs, **kw), img), staffs)
        return open_ends(finish(decode(maps(self.net, img, self.device, self.amp, self.max_px), img, staffs, **kw), img), staffs)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--run", required=True); ap.add_argument("--tiles", default=""); ap.add_argument("--crops-of", default=""); ap.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu"); ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--out", default=""); ap.add_argument("--read-test-once", action="store_true"); ap.add_argument("--ocr-staffs", action="store_true"); ap.add_argument("--only-pdfs", default="")
    a = ap.parse_args(argv)
    if "test" in (a.tiles, a.crops_of) and not a.read_test_once:
        print("refused: granular test is read once, by the orchestrator (--read-test-once)", file=sys.stderr); return 2
    torch.set_num_threads(a.threads); cv2.setNumThreads(1)
    from . import known as K
    from ... import tiles as T
    det = Detector(a.run, a.device); base = Path(a.out) if a.out else OUT / a.run.replace(",", "+"); only = tuple(x for x in a.only_pdfs.split(",") if x)
    if a.tiles:
        d = base / f"tiles-{a.tiles}"; d.mkdir(parents=True, exist_ok=True); n = 0; t0 = time.time()
        for l in open(T.GRAN_DS / "samples.jsonl"):
            s = json.loads(l)
            if s["categoria"] != "octavas" or s["split"] != a.tiles: continue
            im = cv2.imread(str(T.TILES / s["tile"]), cv2.IMREAD_GRAYSCALE); st = RU.staffs_for_tile(s["crop"], s["tile_box"], im.shape[1]) if a.ocr_staffs else None
            (d / f"{s['id']}.json").write_text(json.dumps(det.detect(im, st))); n += 1
        print(f"tiles {a.tiles}: {n} in {time.time() - t0:.1f}s -> {d}")
    if a.crops_of:
        d = base / f"crops-{a.crops_of}"; d.mkdir(parents=True, exist_ok=True); n = 0; t0 = time.time()
        for cid in K.crops_of(a.crops_of):
            if only and cid.split("__p0")[0] not in only: continue
            im = cv2.imread(str(T.CROPS / T._crop_rows()[cid]["image"]), cv2.IMREAD_GRAYSCALE); st = None
            if a.ocr_staffs:
                o, _ = T.load_ocr(cid); st = RU.staffs_from_ocr(o, im.shape[1]) if o and "staffs" in o else None
            (d / f"{cid}.json").write_text(json.dumps(det.detect(im, st))); n += 1
        print(f"crops {a.crops_of}: {n} in {time.time() - t0:.1f}s -> {d}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
