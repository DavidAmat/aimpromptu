# Copied from aitu-backend/ocr/lab/granular/det/puntillos/digits.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""The reader of digits of the Puntillos y numeros detector: a small CNN (own code, own weights, no pretrained weight) that tells one blob of ink from a digit 0..9 or from something else (class 10: a slur piece, a head, a stem,
a letter, a bracket, a parenthesis, a dot...). A number is read digit by digit (two digits = two blobs; two digits that touch are cut in the middle), so any n from 2 to 48 can be read.

Input: the blob's own ink (the connected component of the ink without staff lines, nothing of its neighbours) cut to its box and drawn at 26 px on its long side in a 28 x 28 field (aspect kept) as ink = 1 - grey / 255.
Data: real digits of the train pages (the matcher's text boxes whose text is digits, the numbers of the truth: split blob by blob), digits drawn with serif / sans fonts (``fonts.py``), and for class 10 real blobs of the train
crops that are no digit (and letters, parentheses, dots drawn with the fonts).

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m aitu_backend.ocr.granular.det.puntillos.digits --prep          # the real blobs of the train crops
    ... /mnt/ssd2/aimpromptu/ocr/granular/det/gpu_b.sh .venv/bin/python -m aitu_backend.ocr.granular.det.puntillos.digits --train --run d1 [--hold-pdfs a,b]
Weights /mnt/ssd2/aimpromptu/ocr/models/det/puntillos/digits/<run>/weights.pt."""
from __future__ import annotations
from aitu_backend.ocr.weights import det as _weights  # noqa: E402
import argparse, pickle, random, sys, time
from pathlib import Path
import cv2, numpy as np, torch, torch.nn as nn, torch.nn.functional as F
from .fonts import font_glyph, FONTS, _font, ITALIC, UPRIGHT, _path
from . import known as K
from ... import tiles as T
from ..grupos import fast as FX

FAST = True  # ``merge_pieces`` finds the pair to merge with the compiled loop of ``det/grupos/fast.py`` (the same pieces, byte for byte); False: the python loops
SP = 24.0
CACHE = _weights("puntillos/digits")
S = 28
REJECT = 10
cv2.setNumThreads(1)


class DigitNet(nn.Module):
    def __init__(self):
        super().__init__()
        c = lambda i, o: nn.Sequential(nn.Conv2d(i, o, 3, 1, 1, bias=False), nn.BatchNorm2d(o), nn.ReLU(True))
        self.f = nn.Sequential(c(1, 24), c(24, 24), nn.MaxPool2d(2), c(24, 48), c(48, 48), nn.MaxPool2d(2), c(48, 96), c(96, 96), nn.MaxPool2d(2), nn.Flatten(), nn.Dropout(0.3), nn.Linear(96 * 3 * 3, 128), nn.ReLU(True), nn.Linear(128, 11))

    def forward(self, x):
        return self.f(x)


def close_lines(nl: np.ndarray, ink: np.ndarray | None = None, lw: int = 3) -> np.ndarray:
    """the ink without staff lines with the gaps the lines left in a stroke filled (a digit on a staff line is cut in two by the removal): the pixels of the real ink between two pieces of a stroke, in the same
    column, at most ``lw + 8`` rows apart, are put back"""
    cl = cv2.morphologyEx(nl.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((int(lw) + 12, 1), np.uint8)) > 0
    out = (nl | (cl & ink)) if ink is not None else (nl | cl)
    return cv2.morphologyEx(out.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((3, 1), np.uint8)) > 0


def clean_for_digits(nl: np.ndarray, ink: np.ndarray | None = None, lw: int = 3) -> np.ndarray:
    """``close_lines`` and then the long horizontal strokes taken out (a beam, a bracket's line, a slur laid flat: opened by 1.3 spaces, grown by one pixel): a digit that rests on a beam or touches a bracket is a blob of its own"""
    a = close_lines(nl, ink, lw)
    hz = cv2.morphologyEx(a.astype(np.uint8), cv2.MORPH_OPEN, np.ones((1, int(1.3 * SP)), np.uint8))
    return a & ~(cv2.dilate(hz, np.ones((3, 3), np.uint8)) > 0)


def field(ink: np.ndarray) -> np.ndarray:
    """a blob's ink (float 0..1, any size) -> the 28 x 28 field (long side 26, aspect kept, centred)"""
    h, w = ink.shape; s = 26.0 / max(h, w); nh, nw = max(1, int(round(h * s))), max(1, int(round(w * s)))
    r = cv2.resize(ink, (nw, nh), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR)
    out = np.zeros((S, S), np.float32); y0, x0 = (S - nh) // 2, (S - nw) // 2; out[y0:y0 + nh, x0:x0 + nw] = r
    return out


def blob_field(img: np.ndarray, lab: np.ndarray, i, box) -> np.ndarray:
    """the field of component ``i`` (a label or a tuple of labels: a digit cut by a staff line is two pieces) of the label image ``lab`` (box = x0, y0, x1, y1 of the component in the image's pixels)"""
    x0, y0, x1, y1 = [int(v) for v in box]; m = np.isin(lab[y0:y1, x0:x1], i if isinstance(i, tuple) else (i,)).astype(np.uint8)
    m = cv2.dilate(m, np.ones((3, 3), np.uint8))
    ink = (1.0 - img[y0:y1, x0:x1].astype(np.float32) / 255.0) * m
    return field(np.clip(ink / max(0.2, ink.max()), 0, 1))


def merge_pieces(cs: list, sp: float = SP) -> list:
    """pieces of one glyph that a staff line cut (they overlap in x by half of the narrower and stand at most 0.45 spaces apart) -> one entry (x0, y0, x1, y1, labels tuple)"""
    cs = [(q[0], q[1], q[2], q[3], q[4] if isinstance(q[4], tuple) else (q[4],)) for q in cs]; changed = True
    if FAST and len(cs) > 1:  # the search for the first pair is compiled (``det/grupos/fast.py``), the merge is this code
        while True:
            i, j = FX.first_merge_pair(np.array([q[:4] for q in cs], np.float64), float(sp))
            if i < 0: return cs
            a, b = cs[i], cs[j]
            cs[i] = (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]), a[4] + b[4]); del cs[j]
    while changed:
        changed = False
        for i in range(len(cs)):
            for j in range(i + 1, len(cs)):
                a, b = cs[i], cs[j]; ov = min(a[2], b[2]) - max(a[0], b[0]); gap = max(a[1], b[1]) - min(a[3], b[3])
                if ov >= 0.5 * min(a[2] - a[0], b[2] - b[0]) and gap <= 0.45 * sp and max(a[3], b[3]) - min(a[1], b[1]) <= 2.0 * sp:
                    cs[i] = (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]), a[4] + b[4]); del cs[j]; changed = True; break
            if changed: break
    return cs


def comps_of(nl: np.ndarray, box, min_area=6):
    """connected components (8) of ``nl`` that have their centre in the box, the pieces of a glyph cut by a staff line merged: [(x0, y0, x1, y1, labels)] and the label image of the window (origin returned)"""
    H, W = nl.shape; X0, Y0, X1, Y1 = int(max(0, box[0] - 30)), int(max(0, box[1] - 30)), int(min(W, box[2] + 30)), int(min(H, box[3] + 30))
    n, lab, st, cen = cv2.connectedComponentsWithStats(nl[Y0:Y1, X0:X1].astype(np.uint8), connectivity=8); out = []
    for i in range(1, n):
        x, y, w, h, a = st[i]
        if a < min_area: continue
        out.append((X0 + x, Y0 + y, X0 + x + w, Y0 + y + h, i))
    out = merge_pieces(out)
    out = [q for q in out if box[0] <= (q[0] + q[2]) / 2 <= box[2] and box[1] <= (q[1] + q[3]) / 2 <= box[3]]
    return out, lab, (X0, Y0)


def prep_cache():
    """the real blobs of the TRAIN crops: digits (with their label) and blobs that are no digit"""
    out = {"digits": [], "other": []}; rng = random.Random(1)
    for cid in K.crops_of("train"):
        try: c = K.crop_of(cid)
        except Exception: continue
        kn = K.known(cid); nl = clean_for_digits(c.nl, c.ink, c.lw); boxes = []
        pdf = cid.split("__p0")[0]
        def add(box, text, src):
            cs, lab, (X0, Y0) = comps_of(nl, [box[0] - 2, box[1] - 2, box[2] + 2, box[3] + 2])
            cs = [q for q in cs if 0.3 * SP <= q[3] - q[1] <= 2.2 * SP and q[2] - q[0] <= 2.2 * SP]; cs.sort(key=lambda q: q[0])
            if len(cs) == len(text) and all(ch.isdigit() for ch in text):
                for q, ch in zip(cs, text): out["digits"].append({"f": blob_field(c.img[Y0:, X0:], lab, q[4], [q[0] - X0, q[1] - Y0, q[2] - X0, q[3] - Y0]), "y": int(ch), "cid": cid, "src": src})
        for n in kn["numeros"]: add(n["box"], str(n["n"]), "numero")
        for t in kn["texto"]:
            tx = str(t["text"]).strip()
            if tx.isdigit() and len(tx) <= 3 and "truth" not in t["src"]:
                tb = K.tight_number(c, t["box"], pad=1, join=0.5)
                if tb is not None: add(tb, tx, "texto")
        # blobs that are no digit: every blob of the staff bands not inside a digit text or a number
        dig = [t["box"] for t in kn["texto"] if str(t["text"]).strip().isdigit()] + [n["box"] for n in kn["numeros"]]
        n, lab, st, cen = cv2.connectedComponentsWithStats(nl.astype(np.uint8), connectivity=8); idx = list(range(1, n)); rng.shuffle(idx); k = 0
        for i in idx:
            x, y, w, h, a = st[i]
            if a < 8 or not (0.3 * SP <= h <= 2.4 * SP and w <= 2.4 * SP) or k >= 60: continue
            if any(b[0] - 4 <= cen[i][0] <= b[2] + 4 and b[1] - 4 <= cen[i][1] <= b[3] + 4 for b in dig): continue
            if any(bx[0] <= cen[i][0] <= bx[2] and bx[1] <= cen[i][1] <= bx[3] for bx in [[hb["box"][0], hb["box"][1], hb["box"][2], hb["box"][3]] for hb in kn["heads"]] if False): continue
            out["other"].append({"f": blob_field(c.img, lab, i, [x, y, x + w, y + h]), "y": REJECT, "cid": cid}); k += 1
    pickle.dump(out, open(CACHE / "real.pkl", "wb"), protocol=4)
    from collections import Counter
    print("digits", Counter(d["y"] for d in out["digits"]), "other", len(out["other"]))


def synth(R: random.Random):
    """one drawn example: a digit (0..9) in a serif italic, an upright serif or a sans font, or a non-digit character (class 10)"""
    if R.random() < 0.72:
        d = R.choices(range(10), [1, 2.2, 1, 1.2, 1.6, 1.6, 1, 1, 1, 1])[0]; g = font_glyph(str(d), R, R.random() < 0.6, (0.6, 1.7)); y = d
    else:
        ch = R.choice(list("abcdefgilmnopqrstuvwxyzfpABCDEFGHI()[]=.,-:;/<>*#%&~^+_|"))
        g = font_glyph(ch, R, R.random() < 0.5, (0.4, 1.7)); y = REJECT
    if g is None: return None
    ink = (1.0 - g["img"].astype(np.float32) / 255.0) * cv2.dilate(g["ink"].astype(np.uint8), np.ones((3, 3), np.uint8))
    return field(np.clip(ink / max(0.2, ink.max()), 0, 1)), y


def augment(f: np.ndarray, R: random.Random) -> np.ndarray:
    if R.random() < 0.5:
        a = R.uniform(-8, 8); M = cv2.getRotationMatrix2D((S / 2, S / 2), a, R.uniform(0.9, 1.08)); M[:, 2] += (R.uniform(-1.5, 1.5), R.uniform(-1.5, 1.5)); f = cv2.warpAffine(f, M, (S, S))
    if R.random() < 0.3:   # italic: the strokes lean (a thin italic 1 is nearly a slanted stem)
        sh = R.uniform(-0.1, 0.4); M = np.array([[1, -sh, sh * S / 2], [0, 1, 0]], np.float32); f = cv2.warpAffine(f, M, (S, S))
    r = R.random()
    if r < 0.2: f = cv2.dilate(f, np.ones((3, 3), np.uint8))   # bold
    elif r < 0.32: f = cv2.erode(f, np.ones((2, 2), np.uint8))   # thin
    if R.random() < 0.25:   # a staff line took a band out of the glyph
        y0 = R.randint(8, 18); f = f.copy(); f[y0:y0 + R.randint(2, 5)] = 0
    if R.random() < 0.15:   # broken ink: a few white scratches
        f = f.copy()
        for _ in range(R.randint(1, 3)): x0 = R.randint(4, 22); y0 = R.randint(4, 22); cv2.line(f, (x0, y0), (x0 + R.randint(-4, 4), y0 + R.randint(-4, 4)), 0, 1)
    if R.random() < 0.3: f = cv2.GaussianBlur(f, (0, 0), R.uniform(0.4, 0.9))
    if R.random() < 0.3: f = np.clip(f * R.uniform(0.7, 1.0) + np.random.default_rng(R.randrange(1 << 30)).normal(0, 0.04, f.shape), 0, 1).astype(np.float32)
    return f


def load(run: str, device: str):
    net = DigitNet(); net.load_state_dict(torch.load(CACHE / run / "weights.pt", map_location="cpu")); return net.eval().to(device)


@torch.no_grad()
def read(net, fields: list, device: str):
    """-> (probabilities (N, 11) of the blobs' fields)"""
    if not fields: return np.zeros((0, 11), np.float32)
    x = torch.from_numpy(np.stack(fields)[:, None]).float().to(device)
    return torch.softmax(net(x).float(), 1).cpu().numpy()


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--prep", action="store_true"); ap.add_argument("--train", action="store_true"); ap.add_argument("--run", default="d1")
    ap.add_argument("--steps", type=int, default=6000); ap.add_argument("--hold-pdfs", default=""); ap.add_argument("--device", default="cuda"); ap.add_argument("--bs", type=int, default=128)
    a = ap.parse_args(); CACHE.mkdir(parents=True, exist_ok=True)
    if a.prep: prep_cache(); return 0
    if a.train:
        torch.set_num_threads(2)
        if a.device == "cuda": torch.cuda.set_per_process_memory_fraction(1.0 / 24.0)
        hold = tuple(x for x in a.hold_pdfs.split(",") if x); real = pickle.load(open(CACHE / "real.pkl", "rb"))
        keep = lambda L: [x for x in L if x["cid"].split("__p0")[0] not in hold]
        dig, oth = keep(real["digits"]), keep(real["other"]); print(len(dig), "real digits", len(oth), "real others", flush=True)
        net = DigitNet().to(a.device); opt = torch.optim.AdamW(net.parameters(), 2e-3, weight_decay=1e-4); sch = torch.optim.lr_scheduler.OneCycleLR(opt, 2e-3, a.steps, pct_start=0.1)
        R = random.Random(0); OUT = CACHE / a.run; OUT.mkdir(parents=True, exist_ok=True); t0 = time.time()
        for s in range(1, a.steps + 1):
            xs, ys = [], []
            while len(xs) < a.bs:
                u = R.random()
                if u < 0.45: r = synth(R)
                elif u < 0.75 and dig: d = R.choice(dig); r = (d["f"], d["y"])
                elif oth: d = R.choice(oth); r = (d["f"], d["y"])
                else: r = None
                if r is None: continue
                xs.append(augment(r[0], R)); ys.append(r[1])
            x = torch.from_numpy(np.stack(xs)[:, None]).float().to(a.device); y = torch.tensor(ys).to(a.device)
            loss = F.cross_entropy(net(x), y, label_smoothing=0.05); opt.zero_grad(); loss.backward(); opt.step(); sch.step()
            if s % 500 == 0: print(s, f"{loss.item():.3f} {time.time() - t0:.0f}s", flush=True)
        torch.save(net.state_dict(), OUT / "weights.pt"); print("done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
