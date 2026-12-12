"""Trains the two readers of the Figuras sueltas detector (``model.py``) on the patches of ``prep.py`` (granular ``train`` page groups; ``val`` patches only monitor).

    cd aitu-backend && /mnt/ssd2/aimpromptu/ocr/granular/det/gpu_b.sh .venv/bin/python -m lab.granular.det.figuras.train --out f1 [--steps 4000] [--exclude-pdfs a,b,c,d]

Augmentation on the GPU: a small affine (shift, rotation, scale), gamma / contrast, blur, a lower scan resolution, noise. The ganchos 2, 3, 4 are made, half of the time, from the
flag of a real one-gancho palo copied one gancho lower (``synth_gancho``): real semicorcheas (54) and fusas (15) are few. Weights ``/mnt/ssd2/aimpromptu/ocr/models/det/figuras/<out>/weights.pt``."""
from __future__ import annotations
import argparse, json, math, re, sys, time
from pathlib import Path
import numpy as np, torch, torch.nn.functional as F
from .model import TipNet, HeadNet, TH, TW, HP, n_params
TX = 29

DATA = Path("/mnt/ssd2/aimpromptu/ocr/granular/det/figuras/data")
WEIGHTS = Path("/mnt/ssd2/aimpromptu/ocr/models/det/figuras")
SP = 24.0
TIGHT = 0.4   # share of the synthetic multi-gancho palos made with the ganchos close together


def pdf_of(c): return re.match(r"(.*)__p\d+__l", c).group(1)


def affine(x, shift=(3.0, 4.0), rot=2.0, scale=0.07):
    """random small affine of (B, 1, H, W)"""
    B, _, H, W = x.shape; dev = x.device
    a = (torch.rand(B, device=dev) * 2 - 1) * math.radians(rot); s = 1 + (torch.rand(B, device=dev) * 2 - 1) * scale
    tx = (torch.rand(B, device=dev) * 2 - 1) * shift[0] * 2 / W; ty = (torch.rand(B, device=dev) * 2 - 1) * shift[1] * 2 / H
    th = torch.zeros(B, 2, 3, device=dev); th[:, 0, 0] = torch.cos(a) / s; th[:, 0, 1] = -torch.sin(a) * H / W / s; th[:, 1, 0] = torch.sin(a) * W / H / s; th[:, 1, 1] = torch.cos(a) / s
    th[:, 0, 2] = tx; th[:, 1, 2] = ty
    g = F.affine_grid(th, x.shape, align_corners=False)
    return F.grid_sample(x, g, mode="bilinear", padding_mode="zeros", align_corners=False)   # x: ink = 1, outside = 0 (white paper)


def warp(x, amp=2.5, cell=24):
    """a smooth random displacement of (B, 1, H, W): the flags of two prints are never the same curve"""
    B, _, H, W = x.shape; dev = x.device
    d = F.interpolate((torch.rand(B, 2, H // cell + 2, W // cell + 2, device=dev) * 2 - 1) * amp, size=(H, W), mode="bicubic", align_corners=False)
    ys, xs = torch.meshgrid(torch.linspace(-1, 1, H, device=dev), torch.linspace(-1, 1, W, device=dev), indexing="ij")
    g = torch.stack([xs[None] + d[:, 0] * 2 / W, ys[None] + d[:, 1] * 2 / H], -1)
    return F.grid_sample(x, g, mode="bilinear", padding_mode="zeros", align_corners=False)


def photo(x):
    """contrast, gamma, blur, lower resolution, noise on ink = 1 images"""
    B = x.shape[0]; dev = x.device
    g = torch.exp((torch.rand(B, 1, 1, 1, device=dev) * 2 - 1) * 0.35); x = x.clamp(0, 1) ** g
    c = 0.55 + 0.45 * torch.rand(B, 1, 1, 1, device=dev); x = x * c + (torch.rand(B, 1, 1, 1, device=dev) * 0.15 if True else 0)
    k = (torch.rand(B, device=dev) < 0.4)
    if k.any():
        sc = 0.55 + 0.4 * torch.rand(1).item(); h, w = x.shape[-2:]
        y = F.interpolate(x[k], size=(max(8, int(h * sc)), max(8, int(w * sc))), mode="bilinear", align_corners=False); x = x.clone(); x[k] = F.interpolate(y, size=(h, w), mode="bilinear", align_corners=False)
    bl = (torch.rand(B, device=dev) < 0.3)
    if bl.any():
        ker = torch.tensor([1, 2, 1], device=dev, dtype=torch.float32); ker = (ker[:, None] * ker[None, :]); ker = (ker / ker.sum())[None, None]
        x = x.clone(); x[bl] = F.conv2d(x[bl], ker, padding=1)
    x = x + torch.randn_like(x) * (torch.rand(B, 1, 1, 1, device=dev) * 0.05)
    return x.clamp(0, 1)


def synth_gancho(p, fl, k, d_range=(0.42, 0.72)):
    """p (B, 1, H, W) ink = 1 patches of one-gancho palos with their flag masks fl (B, 1, H, W) in {0,1}; k (B,) the new number of ganchos (2..4): the flag copied k - 1 times, each
    one lower by a gancho's spacing (``d_range`` spaces). Returns the new patches."""
    out = p.clone(); B, _, H, W = p.shape
    for i in range(B):
        d = (np.random.uniform(0.22, 0.42) if (np.random.rand() < TIGHT and d_range == (0.42, 0.72)) else np.random.uniform(*d_range)) * SP; f = fl[i, 0] > 0; ink = p[i, 0]   # the ganchos of some prints (the Liszt rhapsodies) hug each other: 0.22 to 0.42 spaces apart, closing like a lens
        for j in range(1, int(k[i])):
            dy = int(round(j * d)); sh = torch.zeros_like(ink); m = torch.zeros_like(f)
            sh[dy:] = (ink * f)[:H - dy]; m[dy:] = f[:H - dy]
            out[i, 0] = torch.maximum(out[i, 0], sh)
    return out


def stem_edge_of(p):
    """column of the right edge of the stem in a tip window (uint8 grey): the median over rows 30..70 of the thin ink run around the stem column"""
    ink = p < 140; es = []
    for y in range(30, 70, 3):
        r = ink[y]; c = TX
        if not r[c]:
            ok = [c + d for d in (-1, 1, -2, 2, -3, 3) if 0 <= c + d < TW and r[c + d]]
            if not ok: continue
            c = ok[0]
        b = c
        while b < TW - 1 and r[b + 1]: b += 1
        a = c
        while a > 0 and r[a - 1]: a -= 1
        if b - a + 1 <= 10: es.append(b)
    return float(np.median(es)) if len(es) >= 4 else float(TX + 3)


class Pools:
    def __init__(self, tips, heads, split="train", exclude=()):
        keep = lambda d: np.array([(s == split) and (pdf_of(c) not in exclude) for s, c in zip(d["split"], d["crop"])])
        mt, mh = keep(tips), keep(heads)
        self.tx, self.ty, self.tf, self.tfig = tips["x"][mt], tips["y"][mt], tips["flag"][mt], tips["fig"][mt]
        self.hx, self.hy = heads["x"][mh], heads["y"][mh]
        self.tcls = [np.nonzero(self.ty == k)[0] for k in range(6)]
        # one-gancho palos whose flag mask is clean (a flag of 3 spaces at most that does not run down to the head): sources of the synthetic 2, 3, 4
        h = tips["flag"][mt].reshape(mt.sum(), -1).sum(1)
        rows = np.array([np.nonzero(f.any(1))[0].max() if f.any() else 0 for f in tips["flag"][mt]])
        self.src = np.nonzero((self.ty == 1) & (h >= 60) & (rows <= 14 + 3.2 * SP))[0]
        self.hcls = [np.nonzero(self.hy == k)[0] for k in range(3)]
        # the real flags (any class 1..4 with a clean mask) to paste on other palos: their stem edges, and the bases (negra palos, class 0, long and clean)
        fm = np.array([f.sum() for f in self.tf]); self.rows_ = np.array([np.nonzero(f.any(1))[0].max() if f.any() else 0 for f in self.tf])
        self.edge = np.array([stem_edge_of(p) if (self.ty[i] in (0, 1, 2, 3, 4)) else TX + 3 for i, p in enumerate(self.tx)])
        self.real_flag = {k: np.nonzero((self.ty == k) & (fm >= 60))[0] for k in (1, 2, 3, 4)}
        self.base = self.tcls[0]
        print({"tips": len(self.ty), "by class": [len(c) for c in self.tcls], "synth sources": len(self.src), "heads": len(self.hy), "hollow": len(self.hcls[1]), "small": len(self.hcls[2])}, flush=True)

    def tip_batch_real(self, B, dev, probs=(0.2, 0.2, 0.17, 0.13, 0.12, 0.18), p_paste=0.4, p_synth=0.15):
        """the real recipe: a real flag class is a real palo (warped), a real flag pasted on another palo (cut and paste: a negra's palo with the flag of a real semicorchea or fusa, any print), or, for the rarest, a one-gancho flag
        copied lower. Warped on the GPU"""
        ks = np.random.choice(6, B, p=np.array(probs) / sum(probs)); out = np.zeros((B, TH, TW), np.float32); lab = ks.copy()
        for i, k in enumerate(ks):
            r = np.random.rand()
            if k in (1, 2, 3, 4) and len(self.real_flag[k]) and r < p_paste:   # cut and paste
                s = np.random.choice(self.real_flag[k]); b = np.random.choice(self.base)
                src = 1.0 - self.tx[s].astype(np.float32) / 255.0; m = self.tf[s] > 0; dx = int(round(self.edge[b] - self.edge[s]))
                base = 1.0 - self.tx[b].astype(np.float32) / 255.0; fl_ = np.zeros_like(base); ys_, xs_ = np.nonzero(m); xs2 = xs_ + dx; ok = (xs2 >= 0) & (xs2 < TW)
                fl_[ys_[ok], xs2[ok]] = src[ys_[ok], xs_[ok]]; out[i] = np.maximum(base, fl_)
            elif k in (2, 3) and len(self.src) and r < p_paste + p_synth:
                j = np.random.choice(self.src); x = torch.from_numpy(1.0 - self.tx[j].astype(np.float32) / 255.0)[None, None]; f = torch.from_numpy(self.tf[j].astype(np.float32))[None, None]
                out[i] = synth_gancho(x, f, torch.tensor([k]))[0, 0].numpy()
            else:
                j = np.random.choice(self.tcls[k]) if len(self.tcls[k]) else np.random.choice(self.tcls[1]); out[i] = 1.0 - self.tx[j].astype(np.float32) / 255.0
        return warp(torch.from_numpy(out)[:, None].to(dev)), torch.from_numpy(lab).to(dev)

    def tip_batch(self, B, dev, probs=(0.2, 0.2, 0.17, 0.13, 0.12, 0.18), synth=0.55):
        ks = np.random.choice(6, B, p=np.array(probs) / sum(probs)); idx = []; fl = []; lab = ks.copy(); syn = np.zeros(B, bool)
        for i, k in enumerate(ks):
            if k in (2, 3, 4) and np.random.rand() < synth:
                j = np.random.choice(self.src); syn[i] = True
            else: j = np.random.choice(self.tcls[k]) if len(self.tcls[k]) else np.random.choice(self.tcls[1])
            idx.append(j)
        idx = np.array(idx); x = torch.from_numpy(1.0 - self.tx[idx].astype(np.float32) / 255.0)[:, None].to(dev)
        if syn.any():
            f = torch.from_numpy(self.tf[idx].astype(np.float32))[:, None].to(dev)
            s = torch.from_numpy(syn).to(dev); x[s] = synth_gancho(x[s], f[s], torch.from_numpy(ks[syn]))
            lab[~syn] = lab[~syn]
        return x, torch.from_numpy(lab).to(dev)

    def head_batch(self, B, dev, probs=(0.4, 0.33, 0.27)):
        ks = np.random.choice(3, B, p=np.array(probs) / sum(probs)); idx = np.array([np.random.choice(self.hcls[k]) for k in ks])
        return torch.from_numpy(1.0 - self.hx[idx].astype(np.float32) / 255.0)[:, None].to(dev), torch.from_numpy(ks).to(dev)


def evaluate(net, x, y, dev, bs=512):
    net.eval(); out = []
    with torch.no_grad():
        for i in range(0, len(x), bs):
            out.append(net(torch.from_numpy(1.0 - x[i:i + bs].astype(np.float32) / 255.0)[:, None].to(dev)).argmax(1).cpu().numpy())
    p = np.concatenate(out); net.train()
    return p


def main(argv=None):
    ap = argparse.ArgumentParser(); ap.add_argument("--out", required=True); ap.add_argument("--steps", type=int, default=4000); ap.add_argument("--batch", type=int, default=96)
    ap.add_argument("--lr", type=float, default=2e-3); ap.add_argument("--seed", type=int, default=0); ap.add_argument("--exclude-pdfs", default=""); ap.add_argument("--recipe", default="old", choices=("old", "real")); ap.add_argument("--only", default="tip,head")
    a = ap.parse_args(argv); np.random.seed(a.seed); torch.manual_seed(a.seed); dev = "cuda" if torch.cuda.is_available() else "cpu"; torch.set_num_threads(2)
    tips, heads = dict(np.load(DATA / "tips.npz")), dict(np.load(DATA / "heads.npz"))
    ex = set(x for x in a.exclude_pdfs.split(",") if x); pools = Pools(tips, heads, "train", ex)
    vm = np.array([s == "val" for s in tips["split"]]); vh = np.array([s == "val" for s in heads["split"]])
    tn, hn = TipNet().to(dev), HeadNet().to(dev); print("params", n_params(tn), n_params(hn), "device", dev, flush=True)
    res = {}
    for name, net, batch, vx, vy in (("tip", tn, pools.tip_batch_real if a.recipe == "real" else pools.tip_batch, tips["x"][vm], tips["y"][vm]), ("head", hn, pools.head_batch, heads["x"][vh], heads["y"][vh])):
        if name not in a.only.split(","): continue
        opt = torch.optim.AdamW(net.parameters(), lr=a.lr, weight_decay=1e-4); sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=a.lr, total_steps=a.steps, pct_start=0.1)
        t0 = time.time(); steps = a.steps if name == "tip" else max(1500, a.steps // 2); sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=a.lr, total_steps=steps, pct_start=0.1); net.train()
        for it in range(steps):
            x, y = batch(a.batch, dev); x = photo(affine(x, shift=(3.0, 5.0) if name == "tip" else (3.0, 3.0), scale=0.07 if name == "tip" else 0.03))
            loss = F.cross_entropy(net(x), y, label_smoothing=0.05); opt.zero_grad(); loss.backward(); opt.step(); sched.step()
            if it % 500 == 0 or it == steps - 1:
                p = evaluate(net, vx, vy, dev); acc = {int(k): (round(float((p[vy == k] == k).mean()), 3), int((vy == k).sum())) for k in np.unique(vy)}
                print(name, it, round(loss.item(), 4), "val per class (acc, n):", acc, round(time.time() - t0), "s", flush=True)
        res[name] = {"steps": steps, "seconds": time.time() - t0}
    d = WEIGHTS / a.out; d.mkdir(parents=True, exist_ok=True)
    torch.save({"tip": tn.state_dict(), "head": hn.state_dict()}, d / "weights.pt"); (d / "train.json").write_text(json.dumps({"args": vars(a), **res, "params": [n_params(tn), n_params(hn)]}, indent=1))
    print("saved", d)
    return 0


if __name__ == "__main__":
    sys.exit(main())
