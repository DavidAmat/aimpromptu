# Copied from aitu-backend/ocr/lab/granular/det/silencios/predict.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""Predicts silencios (rests): the granular tiles of a split, a list of crops, whole crops of a split, or any image of any size.

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m aitu_backend.ocr.granular.det.silencios.predict --run r1 --tiles val
    ... --run r1 --crops-of val          # every crop of the split with a usable OCR (the OCR is not read: only the image)
    ... --run r1 --crops a,b,c           # crops by id
    ... --run r1 --images x.png y.png --device cpu --threads 4

Weights ``/mnt/ssd2/aimpromptu/ocr/models/det/silencios/<run>/weights.pt`` (or ``--weights``); output ``/mnt/ssd2/aimpromptu/ocr/granular/det/silencios/<run>/<tiles|crops|images>/<id>.json``
= {"silencios": [{"box": [x0,y0,x1,y1], "kind": "negra", "score": 0.98, "puntillo": null}]} (every peak with score >= --min-score; the measure chooses the threshold).
The model is loaded once for all the images. The network is fully convolutional (no tile, no position input): an image is run whole; one wider than
--max-px pixels is cut in vertical strips with a margin of 160 px on each side whose peaks outside the strip's core are dropped, so there is no seam.
Same-size images (the tiles) are batched. ``puntillo`` is always null (the dot is not detected in this version)."""
from __future__ import annotations
from aitu_backend.ocr.weights import det as _weights  # noqa: E402
import argparse, json, sys, time
from pathlib import Path
import cv2, numpy as np, torch, torch.nn.functional as F
from .model import SilNet, prep, STRIDE
from ..grupos import fast as FX
FAST = True  # the 3 x 3 peaks of the heat map with the compiled loop of ``det/grupos/fast.py`` (the same cells, in the same order); False: torch max-pool

KINDS = ("redonda-o-blanca", "negra", "corchea", "semicorchea", "fusa-o-mas-corta")
WEIGHTS = _weights("silencios")
OUT = Path("/mnt/ssd2/aimpromptu/ocr/granular/det/silencios")
SP = 24.0
MARGIN = 160


class Ens(torch.nn.Module):
    """several networks: the mean of the probabilities of the heat maps and of the box distances"""
    def __init__(self, nets):
        super().__init__(); self.nets = torch.nn.ModuleList(nets)

    def forward(self, x):
        outs = [n(x) for n in self.nets]
        p = torch.stack([torch.sigmoid(h.float()) for h, _ in outs]).mean(0).clamp(1e-6, 1 - 1e-6)
        return torch.log(p / (1 - p)), torch.stack([r.float() for _, r in outs]).mean(0)


def load(run_or_path: str, device: str):
    """``r3`` or ``r3,r5`` (an ensemble: the mean of the networks) or a path to a .pt"""
    nets = []
    for part in run_or_path.split(","):
        p = Path(part) if part.endswith(".pt") else WEIGHTS / part / "weights.pt"
        net = SilNet(); net.load_state_dict(torch.load(p, map_location="cpu")); nets.append(net.eval())
    return (nets[0] if len(nets) == 1 else Ens(nets)).eval().to(device)


def pad32(a: np.ndarray, ox: int = 0):
    h, w = a.shape; H, W = -(-h // 32) * 32, -(-w // 32) * 32
    if (H, W) == (h, w):
        return a
    return np.pad(a, ((0, H - h), (0, W - w)), constant_values=255)


@torch.no_grad()
def raw(net, batch, device, amp):
    """list of equal-size (H,W) uint8 arrays -> heat probs (B,5,h,w) and reg (B,4,h,w) as numpy"""
    x = prep(np.stack(batch)).to(device)
    with torch.autocast(device if device == "cuda" else "cpu", dtype=torch.bfloat16, enabled=amp):
        hl, rg = net(x)
    return torch.sigmoid(hl.float()).cpu().numpy(), rg.float().cpu().numpy()


def decode(heat, reg, x_off=0, y_off=0, core=None, min_score=0.05, topk=150, size=None):
    """heat (5,h,w), reg (4,h,w) of ONE image or strip -> boxes in the image's pixels; ``core`` = (x0, x1) pixels: peaks whose cell centre is outside are dropped"""
    S = heat.max(0)
    t = torch.from_numpy(S)[None, None]
    keep = FX.keep_peaks(S, min_score) if FAST else None
    if keep is None: keep = (F.max_pool2d(t, 3, 1, 1)[0, 0].numpy() == S) & (S >= min_score)
    ys, xs = np.nonzero(keep)
    out = []
    for y, x in zip(ys, xs):
        cx, cy = x * STRIDE + (STRIDE - 1) / 2.0 + x_off, y * STRIDE + (STRIDE - 1) / 2.0 + y_off
        if core is not None and not (core[0] <= cx < core[1]):
            continue
        if size is not None and not (0 <= cx < size[1] and 0 <= cy < size[0]):
            continue   # a peak in the white padding that makes the size a multiple of 32
        k = int(heat[:, y, x].argmax()); l, tp, r, b = (reg[:, y, x] * SP).tolist()
        bx = [cx - l, cy - tp, cx + r, cy + b]
        if size is not None:
            bx = [max(0.0, bx[0]), max(0.0, bx[1]), min(float(size[1]), bx[2]), min(float(size[0]), bx[3])]
        out.append({"box": [round(v, 1) for v in bx], "kind": KINDS[k], "score": round(float(S[y, x]), 4),
                    "probs": [round(float(v), 3) for v in heat[:, y, x]], "puntillo": None})
    return nms(out)[:topk]


def iou(a, b):
    w = min(a[2], b[2]) - max(a[0], b[0]); h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0: return 0.0
    i = w * h; return i / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - i)


def nms(P, thr=0.4):
    P = sorted(P, key=lambda p: -p["score"]); out = []
    for p in P:
        if p["box"][2] - p["box"][0] < 4 or p["box"][3] - p["box"][1] < 4: continue
        if all(iou(p["box"], q["box"]) < thr for q in out): out.append(p)
    return out


def predict_image(net, img, device, max_px=6_000_000, amp=True, min_score=0.05):
    h, w = img.shape
    if h * w <= max_px or w <= 2 * MARGIN + 256:
        heat, reg = raw(net, [pad32(img)], device, amp)
        return decode(heat[0], reg[0], 0, 0, None, min_score, size=img.shape)
    # vertical strips: core width so that (core + 2 margin) * h <= max_px, core a multiple of 32
    core = max(256, (max_px // h - 2 * MARGIN) // 32 * 32); out = []
    x0 = 0
    while x0 < w:
        a = max(0, x0 - MARGIN); a -= a % 32; b = min(w, x0 + core + MARGIN)
        heat, reg = raw(net, [pad32(img[:, a:b])], device, amp)
        out += decode(heat[0], reg[0], a, 0, (x0, min(w, x0 + core)), min_score, size=(h, w))
        x0 += core
    return nms(out)


def run(net, items, device, out_dir: Path, max_px, amp, bs=16, min_score=0.05):
    """items: list of (id, path or array). Same-size images are batched. -> timing dict"""
    out_dir.mkdir(parents=True, exist_ok=True)
    imgs = []
    for i, p in items:
        im = p if isinstance(p, np.ndarray) else cv2.imread(str(p), cv2.IMREAD_GRAYSCALE)
        if im is None: print("cannot read", p, file=sys.stderr); continue
        imgs.append((i, im))
    by = {}
    for i, im in imgs:
        by.setdefault(im.shape, []).append((i, im))
    n = 0; t0 = time.time(); px = 0
    if device == "cuda": torch.cuda.synchronize()
    for shape, lst in by.items():
        big = shape[0] * shape[1] > max_px
        for k in range(0, len(lst), 1 if big or shape[0] * shape[1] > 400_000 else bs):
            chunk = lst[k:k + (1 if big or shape[0] * shape[1] > 400_000 else bs)]
            if big or len(chunk) == 1:
                res = [predict_image(net, im, device, max_px, amp, min_score) for _, im in chunk]
            else:
                heat, reg = raw(net, [pad32(im) for _, im in chunk], device, amp)
                res = [decode(heat[j], reg[j], 0, 0, None, min_score, size=chunk[j][1].shape) for j in range(len(chunk))]
            for (i, im), P in zip(chunk, res):
                (out_dir / f"{i}.json").write_text(json.dumps({"silencios": P}))
                n += 1; px += im.size
    if device == "cuda": torch.cuda.synchronize()
    dt = time.time() - t0
    return {"images": n, "seconds": round(dt, 2), "ms_per_image": round(1000 * dt / max(1, n), 2), "megapixels": round(px / 1e6, 2), "s_per_megapixel": round(dt / max(1e-9, px / 1e6), 3), "device": device}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--run", required=True, help="run name, or run1,run2 for an ensemble"); ap.add_argument("--weights", default="")
    ap.add_argument("--tiles", default=""); ap.add_argument("--crops-of", default=""); ap.add_argument("--crops", default=""); ap.add_argument("--images", nargs="*", default=[])
    ap.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu"); ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--max-px", type=int, default=6_000_000); ap.add_argument("--out", default=""); ap.add_argument("--min-score", type=float, default=0.05)
    ap.add_argument("--read-test-once", action="store_true"); ap.add_argument("--no-amp", action="store_true")
    a = ap.parse_args(argv)
    if "test" in (a.tiles, a.crops_of) and not a.read_test_once:
        print("refused: granular test is read once, by the orchestrator (--read-test-once)", file=sys.stderr); return 2
    torch.set_num_threads(a.threads); cv2.setNumThreads(1)
    from . import known as K
    from ... import tiles as T
    net = load(a.weights or a.run, a.device); amp = (a.device == "cuda") and not a.no_amp
    base = Path(a.out) if a.out else OUT / a.run.replace(",", "+")
    timing = {}
    if a.tiles:
        items = [(s["id"], T.TILES / s["tile"]) for lst in K.samples_by_crop().values() for s in lst if s["split"] == a.tiles]
        timing["tiles"] = {"split": a.tiles, **run(net, items, a.device, base / f"tiles-{a.tiles}", a.max_px, amp, min_score=a.min_score)}
    if a.crops_of or a.crops:
        ids = K.crops_of(a.crops_of) if a.crops_of else a.crops.split(",")
        items = [(c, T.CROPS / T._crop_rows()[c]["image"]) for c in ids]
        timing["crops"] = {"split": a.crops_of, **run(net, items, a.device, base / (f"crops-{a.crops_of}" if a.crops_of else "crops"), a.max_px, amp, min_score=a.min_score)}
    if a.images:
        timing["images"] = run(net, [(Path(p).stem, p) for p in a.images], a.device, base / "images", a.max_px, amp, min_score=a.min_score)
    base.mkdir(parents=True, exist_ok=True)
    (base / f"timing-{a.device}.json").write_text(json.dumps(timing, indent=1)); print(json.dumps(timing))
    return 0


if __name__ == "__main__":
    sys.exit(main())
