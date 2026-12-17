# Copied from aitu-backend/ocr/lab/granular/det/otros/alt.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""The accidental printed over / beside a trino sign (``alteracion`` of ``det/README.md`` section 12): a tiny network (own code, own weights, trained here on the alteración boxes of granular TRAIN tiles and on blobs that are no accidental).

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m aitu_backend.ocr.granular.det.otros.alt --train [--steps 3000] [--hold-pdfs a,b]

Classes: 0 nothing (a digit, a letter, a head, a piece of the sign, a slur...), 1 sostenido, 2 bemol, 3 becuadro. Input 28 x 20 px (the blob scaled to fit, centred, ink = 1). ``find(img, box_of_sign)`` -> {"box", "kind", "score"} or None: the
ink blobs (staff lines out) of a window around the sign are classified; the best accidental blob wins. The doubles are not taken (a trino's sign is a sharp, flat or natural)."""
from __future__ import annotations
import argparse, glob, json, random, sys
from pathlib import Path
import cv2, numpy as np, torch, torch.nn as nn, torch.nn.functional as F
from . import known as K
from ... import tiles as T

W_ = K.WEIGHTS / "alt"; SP = 24.0; KINDS = {1: "sostenido", 2: "bemol", 3: "becuadro"}; SUB = {"sostenido": 1, "bemol": 2, "becuadro": 3}


class AltNet(nn.Module):
    def __init__(self):
        super().__init__()
        c = lambda i, o: nn.Sequential(nn.Conv2d(i, o, 3, 1, 1, bias=False), nn.BatchNorm2d(o), nn.ReLU(True), nn.MaxPool2d(2))
        self.f = nn.Sequential(c(1, 16), c(16, 32), c(32, 48)); self.h = nn.Sequential(nn.Flatten(), nn.Dropout(0.2), nn.Linear(48 * 3 * 2, 4))

    def forward(self, x): return self.h(self.f(x))


def norm(patch):
    """uint8 ink mask crop -> float (1, 28, 20): scaled to fit keeping the aspect, centred"""
    h, w = patch.shape; s = min(26 / max(h, 1), 18 / max(w, 1)); q = cv2.resize(patch.astype(np.float32), (max(1, int(round(w * s))), max(1, int(round(h * s)))), interpolation=cv2.INTER_AREA)
    out = np.zeros((28, 20), np.float32); y0, x0 = (28 - q.shape[0]) // 2, (20 - q.shape[1]) // 2; out[y0:y0 + q.shape[0], x0:x0 + q.shape[1]] = q; return out[None]


def blobs(img, box, ink=None, margin=(2.2, 1.8, 2.2, 0.3)):
    """the ink blobs (box, mask crop) in a window around ``box`` (margins in spaces: left, top, right, bottom), the staff lines taken out by an opening along the rows"""
    H, W = img.shape; thr = int(np.clip(cv2.threshold(img, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[0], 128, 180)); m = (img < thr + 20).astype(np.uint8)
    x0, y0 = max(0, int(box[0] - margin[0] * SP)), max(0, int(box[1] - margin[1] * SP)); x1, y1 = min(W, int(box[2] + margin[2] * SP)), min(H, int(box[3] + margin[3] * SP))
    sub = m[y0:y1, x0:x1].copy(); lines = cv2.morphologyEx(sub, cv2.MORPH_OPEN, np.ones((1, 15), np.uint8)); sub = sub & ~cv2.dilate(lines, np.ones((3, 1), np.uint8))
    sub = cv2.morphologyEx(sub, cv2.MORPH_CLOSE, np.ones((7, 1), np.uint8)) & (cv2.dilate(sub, np.ones((7, 1), np.uint8)))   # the gap a staff line leaves in a sign is closed
    n, lab, st, _ = cv2.connectedComponentsWithStats(sub, connectivity=8); out = []
    for i in range(1, n):
        x, y, w, h, a = st[i]
        if a < 12: continue
        out.append(([x0 + x, y0 + y, x0 + x + w, y0 + y + h], (lab[y:y + h, x:x + w] == i).astype(np.uint8)))
    return out


def find(net, img, sign_boxes, device="cpu", thr=0.8):
    """the accidental of a trino: -> {"box", "kind", "score"} or None. ``sign_boxes``: the boxes of the letters / zigzag (their ink is excluded)"""
    sb = sign_boxes[0]; c = blobs(img, [min(b[0] for b in sign_boxes), sb[1], max(b[2] for b in sign_boxes[:1]), sb[3]])
    cand = []
    for b, m in c:
        h, w = (b[3] - b[1]) / SP, (b[2] - b[0]) / SP
        if not (0.5 <= h <= 2.8 and 0.2 <= w <= 1.6): continue
        if any(min(b[2], s[2]) - max(b[0], s[0]) > 0.4 * (b[2] - b[0]) and min(b[3], s[3]) - max(b[1], s[1]) > 0.4 * (b[3] - b[1]) for s in sign_boxes): continue
        cand.append((b, norm(m)))
    if not cand: return None
    with torch.no_grad(): p = F.softmax(net(torch.from_numpy(np.stack([x for _, x in cand])).to(device)), 1).cpu().numpy()
    best = max(range(len(cand)), key=lambda i: p[i, 1:].max())
    k = int(p[best, 1:].argmax()) + 1
    return {"box": [float(v) for v in cand[best][0]], "kind": KINDS[k], "score": float(p[best, k])} if p[best, k] >= thr else None


def load(device="cpu"):
    n = AltNet().to(device); n.load_state_dict(torch.load(W_ / "weights.pt", map_location=device)); return n.eval()


def aug(m, R):
    """a mask crop made worse like a small print: scaled down and up again (blur), dilated or eroded, cut at an edge"""
    h, w = m.shape; f = R.uniform(0.3, 1.0); q = cv2.resize(m.astype(np.float32), (max(3, int(w * f)), max(3, int(h * f))), interpolation=cv2.INTER_AREA)
    q = (q > R.uniform(0.25, 0.6)).astype(np.uint8); k = R.random()
    if k < 0.25: q = cv2.dilate(q, np.ones((2, 2), np.uint8))
    elif k < 0.4 and min(q.shape) > 6: q = cv2.erode(q, np.ones((2, 2), np.uint8))
    return q if q.any() else m


def dataset(hold=()):
    X, Y = [], []
    pdf = lambda c: c.split("__p0")[0]
    for line in open(T.GRAN_DS / "samples.jsonl"):
        s = json.loads(line)
        if s["split"] != "train" or pdf(s["crop"]) in hold: continue
        im = cv2.imread(str(T.TILES / s["tile"]), cv2.IMREAD_GRAYSCALE)
        if im is None: continue
        thr = int(np.clip(cv2.threshold(im, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[0], 128, 180)); m = (im < thr + 20).astype(np.uint8)
        for b in s["boxes"]:
            x0, y0, x1, y1 = int(b["x0"]), int(b["y0"]), int(b["x1"]), int(b["y1"])
            if x1 - x0 < 4 or y1 - y0 < 4: continue
            if b["label"] == "alteracion" and s["categoria"] in ("alteraciones", "notas-de-adorno") and s["subgrupo"] in SUB and b.get("main") and (x1 - x0) <= 2.2 * SP and (y1 - y0) <= 4.2 * SP:
                
                if s["categoria"] == "alteraciones": X.append(m[y0:y1, x0:x1].copy()); Y.append(SUB[s["subgrupo"]])
            elif b["label"] in ("texto", "cabeza", "palo", "puntillo", "ligadura", "octava-numero") and (y1 - y0) >= 8 and (x1 - x0) >= 6: X.append(m[y0:y1, x0:x1].copy()); Y.append(0)
    return X, np.array(Y)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0]); ap.add_argument("--train", action="store_true"); ap.add_argument("--steps", type=int, default=4000); ap.add_argument("--hold-pdfs", default="")
    a = ap.parse_args(argv); torch.set_num_threads(3); hold = tuple(x for x in a.hold_pdfs.split(",") if x)
    X, Y = dataset(hold); Y = list(Y); print(len(X), "samples", np.bincount(Y))
    import pickle   # the signs of trinos (real train patches) and their letters: class 0
    for c in pickle.load(open(K.WEIGHTS / "cache" / "real.pkl", "rb")):
        if c["pdf"] in hold: continue
        for p in c["patches"]:
            thr = int(np.clip(cv2.threshold(p["img"], 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[0], 128, 180)); m = (p["img"] < thr + 20).astype(np.uint8)
            X.append(m); Y.append(0)
            n, lab, st, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
            for i in range(1, n):
                x, y, w, h, ar = st[i]
                if ar >= 12: X.append((lab[y:y + h, x:x + w] == i).astype(np.uint8)); Y.append(0)
    pos = [i for i in range(len(Y)) if Y[i] > 0]; neg = [i for i in range(len(Y)) if Y[i] == 0]; R = random.Random(0); print(len(X), "with the signs of trinos")
    net = AltNet(); opt = torch.optim.AdamW(net.parameters(), 3e-3, weight_decay=1e-3)
    for s in range(a.steps):
        idx = [R.choice(pos) if R.random() < 0.5 else R.choice(neg) for _ in range(64)]
        x = torch.from_numpy(np.stack([norm(aug(X[i], R) if R.random() < 0.8 else X[i]) for i in idx])); y = torch.tensor([Y[i] for i in idx])
        x = torch.roll(x, (R.randint(-1, 1), R.randint(-2, 2)), (2, 3)); x = x * (0.7 + 0.3 * torch.rand(len(x), 1, 1, 1))
        l = F.cross_entropy(net(x), y); opt.zero_grad(); l.backward(); opt.step()
        if s % 500 == 0: print(s, l.item(), flush=True)
    net.eval(); Xn = torch.from_numpy(np.stack([norm(m) for m in X])); acc = (net(Xn).argmax(1) == torch.tensor(Y)).float().mean().item(); print("train acc", acc)
    W_.mkdir(parents=True, exist_ok=True); torch.save(net.state_dict(), W_ / ("weights.pt" if not hold else "weights-hold.pt")); return 0


if __name__ == "__main__":
    sys.exit(main())
