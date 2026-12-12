"""Trains the tip reader of the small notes (``tipnet.py``).

    cd aitu-backend && /mnt/ssd2/aimpromptu/ocr/granular/det/gpu_b.sh .venv/bin/python -m lab.granular.det.adornos.train --out a1 [--steps 2500] [--exclude-pdfs a,b,c,d]

Data (granular ``train`` page groups only; ``val`` only monitors):
- real: the notas de adorno ``figuras`` of ``dataset/granular/samples.jsonl`` (the tile enlarged by 1.35; the palo box, the figure and ``gr/`` = a slash),
- synthetic: the tip windows of the normal figuras (``figuras/data/tips.npz``: ganchos 0, 1, 2 and 3 of the train pages) shrunk about the tip by 0.8 to 1.0 (a small note on the enlarged image) with a slash drawn
  across the palo for half of them.
Augmentation as the Figuras reader (affine, warp, photo). Weights ``/mnt/ssd2/aimpromptu/ocr/models/det/adornos/<out>/weights.pt`` = {"tip": state dict}."""
from __future__ import annotations
import argparse, json, math, re, sys, time
from pathlib import Path
import cv2, numpy as np, torch, torch.nn.functional as F
from . import tipnet as TN, common as C
from ..figuras import train as FT, prep as PR, model as FM
from ..figuras.train import affine, warp, photo, stem_edge_of, pdf_of, TX
from .. import figuras as _f
from ... import tiles as T

TH, TW = FM.TH, FM.TW


def real_patches(split: str, exclude=()):
    """(x (N, 136, 80) uint8, gancho class (N,), slash (N,), crop (N,)) of the real small figuras"""
    xs, ys, sl, cr = [], [], [], []
    for line in open(T.GRAN_DS / "samples.jsonl"):
        s = json.loads(line)
        if s["categoria"] != "notas-de-adorno" or s["subgrupo"] != "figuras" or s["split"] != split or pdf_of(s["crop"]) in exclude: continue
        pa = [b for b in s["boxes"] if b["label"] == "palo" and b["main"]]; hs = [b for b in s["boxes"] if b["label"] == "cabeza" and b["main"]]
        if not pa or not hs: continue
        im = cv2.imread(str(T.TILES / s["tile"]), 0); E = C.enlarge(im); k = C.SCALE; p = pa[0]
        hy = np.mean([(b["y0"] + b["y1"]) / 2 for b in hs]); up = (p["y0"] + p["y1"]) / 2 < hy
        xs.append(PR.tip_patch(E, (p["x0"] + p["x1"]) / 2 * k, (p["y0"] if up else p["y1"]) * k, up))
        ys.append({4: 0, 8: 1, 16: 2, 32: 3, 64: 4}[s["fields"]["figure"]]); sl.append(1 if s["fields"]["size"] == "gr/" else 0); cr.append(s["crop"])
    return np.array(xs), np.array(ys), np.array(sl), cr


def draw_slash(ink, rng):
    """ink (136, 80) float, ink = 1: a slash across the stem (a thin oblique line, 2 to 3.5 px)"""
    edge = stem_edge_of(np.clip((1 - ink) * 255, 0, 255).astype(np.uint8)); cx = edge - 2.5 + rng.uniform(-1, 1)
    yc = 14 + rng.uniform(26, 62); L = rng.uniform(11, 20); ang = math.radians(rng.uniform(20, 42)) * (1 if rng.random() < 0.75 else -1)
    dx, dy = L * math.cos(ang), -L * math.sin(ang)
    img = np.zeros((TH, TW), np.float32); cv2.line(img, (int(round((cx - dx) * 16)), int(round((yc - dy) * 16))), (int(round((cx + dx) * 16)), int(round((yc + dy) * 16))), 1.0, int(round(rng.uniform(2, 3.6))), cv2.LINE_AA, 4)
    return np.maximum(ink, img * rng.uniform(0.85, 1.0))


class Data:
    def __init__(self, exclude=()):
        tips = np.load("/mnt/ssd2/aimpromptu/ocr/granular/det/figuras/data/tips.npz", allow_pickle=True)
        keep = np.array([(s == "train") and (pdf_of(c) not in exclude) for s, c in zip(tips["split"], tips["crop"])])
        self.tx, self.ty = tips["x"][keep], tips["y"][keep]; self.cls = {k: np.nonzero(self.ty == k)[0] for k in range(5)}
        self.rx, self.ry, self.rs, _ = real_patches("train", exclude); self.vx, self.vy, self.vs, _ = real_patches("val")
        print({"synthetic sources": {k: len(v) for k, v in self.cls.items()}, "real train": len(self.ry), "real val": len(self.vy), "real slash": int(self.rs.sum())}, flush=True)
        self.rng = np.random.default_rng(0)

    def synth(self, B):
        out = np.zeros((B, TH, TW), np.float32); y = np.zeros(B, np.int64); s = np.zeros(B, np.float32)
        for i in range(B):
            k = int(self.rng.choice([0, 1, 2, 3], p=[0.12, 0.58, 0.26, 0.04])); j = int(self.rng.choice(self.cls[k])); r = self.rng.uniform(0.8, 1.02)
            p = self.tx[j]; M = np.float32([[r, 0, (1 - r) * TX], [0, r, (1 - r) * 14]]); p = cv2.warpAffine(p, M, (TW, TH), flags=cv2.INTER_AREA if r < 1 else cv2.INTER_LINEAR, borderValue=255)
            ink = 1.0 - p.astype(np.float32) / 255.0; sl = 0
            if self.rng.random() < 0.55: ink = draw_slash(ink, self.rng); sl = 1
            out[i] = ink; y[i] = k; s[i] = sl
        return out, y, s

    def batch(self, B, dev, p_real=0.4):
        nr = int(B * p_real) if len(self.ry) else 0; xs, ys, ss = [], [], []
        if nr:
            idx = self.rng.integers(0, len(self.ry), nr); xs.append(1.0 - self.rx[idx].astype(np.float32) / 255.0); ys.append(self.ry[idx]); ss.append(self.rs[idx].astype(np.float32))
        x, y, s = self.synth(B - nr); xs.append(x); ys.append(y); ss.append(s)
        x = torch.from_numpy(np.concatenate(xs)).to(dev)[:, None]; y = torch.from_numpy(np.concatenate(ys)).to(dev); s = torch.from_numpy(np.concatenate(ss)).to(dev)
        x = photo(warp(affine(x))); return x, y, s


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0]); ap.add_argument("--out", required=True); ap.add_argument("--steps", type=int, default=2500); ap.add_argument("--exclude-pdfs", default="")
    ap.add_argument("--device", default="cuda"); ap.add_argument("--init", default="f4a"); ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args(argv); C.cap_gpu(); torch.manual_seed(a.seed); np.random.seed(a.seed); dev = a.device
    excl = tuple(x for x in a.exclude_pdfs.split(",") if x); D = Data(excl); D.rng = np.random.default_rng(a.seed)
    net = TN.SlashTip(); d = torch.load(f"/mnt/ssd2/aimpromptu/ocr/models/det/figuras/{a.init}/weights.pt", map_location="cpu")["tip"]
    sd = net.state_dict()
    for k, v in d.items():
        if k in sd and sd[k].shape == v.shape: sd[k] = v
        elif k in sd and v.shape[0] == 6 and sd[k].shape[0] == 7: sd[k][:6] = v
    net.load_state_dict(sd); net.to(dev)
    opt = torch.optim.AdamW(net.parameters(), lr=5e-4, weight_decay=1e-4); sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=5e-4, total_steps=a.steps, pct_start=0.1)
    t0 = time.time()
    for step in range(a.steps):
        net.train(); x, y, s = D.batch(128, dev); lg = net(x)
        loss = F.cross_entropy(lg[:, :5], y) + F.binary_cross_entropy_with_logits(lg[:, 6], s)
        opt.zero_grad(); loss.backward(); opt.step(); sched.step()
        if (step + 1) % 250 == 0 or step == a.steps - 1:
            net.eval()
            with torch.no_grad():
                msg = {"step": step + 1, "loss": round(float(loss), 4), "s": round(time.time() - t0)}
                for name, (X, Y, S) in {"val": (D.vx, D.vy, D.vs), "train-real": (D.rx, D.ry, D.rs)}.items():
                    if len(Y): 
                        lg = net((1.0 - torch.from_numpy(X).float() / 255.0)[:, None].to(dev)); msg[name] = {"figure_acc": round(float((lg[:, :5].argmax(1).cpu().numpy() == Y).mean()), 3), "slash_acc": round(float(((lg[:, 6] > 0).cpu().numpy() == (S > 0)).mean()), 3), "n": len(Y)}
            print(json.dumps(msg), flush=True)
    out = Path(TN.WEIGHTS) / a.out; out.mkdir(parents=True, exist_ok=True); torch.save({"tip": net.state_dict(), "exclude": list(excl)}, out / "weights.pt"); print("saved", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
