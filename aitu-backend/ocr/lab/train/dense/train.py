"""Train the dense net (e05). Trunk and head branch start from B1 (e02). The last 300 images (sorted by id) of the set are held out.

    cd aitu-backend && PYTHONPATH=ocr CUDA_VISIBLE_DEVICES=0 taskset -c 16-31 .venv/bin/python -m lab.train.dense.train \\
        --set /mnt/ssd2/aimpromptu/ocr/synth/set-e01-damaged --out /mnt/ssd2/aimpromptu/ocr/models/e05/D1 --steps 20000 \\
        --init /mnt/ssd2/aimpromptu/ocr/models/e02/B1/last.pt --real /mnt/ssd2/aimpromptu/ocr/runs/phase4/e02/labels
Real crops: only the heads are supervised; the synthetic-only terms are masked by the sample flag.
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import torch
import torch.nn.functional as F

from . import data
from .model import CH, DenseNet, n_params

HOLD = 300


def focal(logit, hm, w=None, alpha=2.0, beta=4.0):
    p = torch.sigmoid(logit.float()).clamp(1e-4, 1 - 1e-4)
    pos = hm.eq(1).float()
    lp = -((1 - p) ** alpha) * torch.log(p) * pos
    ln = -((1 - hm) ** beta) * (p ** alpha) * torch.log(1 - p) * (1 - pos)
    if w is not None:
        lp, ln, pos = lp * w, ln * w, pos * w
    return (lp.sum() + ln.sum()) / pos.sum().clamp(min=1)


def mask_loss(logit, t, w):
    """BCE + dice of a mask channel (B,1,H,W), weighted per sample by w (B,1,1,1)."""
    p = torch.sigmoid(logit.float())
    bce = (F.binary_cross_entropy_with_logits(logit.float(), t, reduction="none") * w).sum() / (w.sum() * t[0].numel()).clamp(min=1)
    num = (2 * p * t * w).sum((1, 2, 3)) + 1
    den = ((p + t) * w).sum((1, 2, 3)) + 1
    dice = ((1 - num / den) * w.flatten()).sum() / w.sum().clamp(min=1)
    return bce + dice


def losses(y1, y2, hm, off, mask, T, cnt, om, valid, w_real=1.0):
    """T may carry 2 extra channels (e05b): real digit labels (tuplet, fingering) at the cells of labelled digits, -1 elsewhere.
    Count targets of real crops (valid = 0) are their own term; with w_real = 0 and no real labels this is e05's loss."""
    dl = T[:, 38:40] if T.shape[1] > 38 else None
    T = T[:, :38]
    w = valid.view(-1, 1, 1, 1)
    L = {}
    L["heads"] = focal(y1[:, :6], hm)
    L["off"] = (F.l1_loss(torch.sigmoid(y1[:, 6:8]) * mask, off * mask, reduction="sum") / mask.sum().clamp(min=1)) / 2
    g = lambda k: slice(CH[k][0], CH[k][0] + CH[k][1])
    for k in ("stem", "beam", "clutter"):
        L[k] = mask_loss(y2[:, g(k)], T[:, g(k)], w)
    L["tip"] = focal(y2[:, g("tip")], T[:, g("tip")], w)
    L["tip_off"] = (F.l1_loss(torch.sigmoid(y2[:, g("tip_off")]) * T[:, g("tip")].eq(1) * w, T[:, g("tip_off")] * T[:, g("tip")].eq(1) * w, reduction="sum") / (T[:, g("tip")].eq(1) * w).sum().clamp(min=1)) / 2
    for j, k in enumerate(("left", "right", "flag")):
        syn = valid.view(-1, 1, 1).bool()
        tgt = torch.where(syn, cnt[:, j], torch.full_like(cnt[:, j], -1))
        L[k] = 0.5 * F.cross_entropy(y2[:, g(k)].float(), tgt, ignore_index=-1) if (tgt >= 0).any() else y2.sum() * 0
        rt = torch.where(syn, torch.full_like(cnt[:, j], -1), cnt[:, j])
        if (rt >= 0).any() and w_real:
            L["real_" + k] = 0.5 * w_real * F.cross_entropy(y2[:, g(k)].float(), rt, ignore_index=-1)
    if dl is not None and (dl >= 0).any() and w_real:
        m = (dl[:, :1] >= 0).float()
        yy = torch.cat([y2[:, g("tuplet")], y2[:, g("finger")]], 1).float()
        L["real_digit"] = w_real * (F.binary_cross_entropy_with_logits(yy, dl.clamp(min=0), reduction="none") * m).sum() / m.sum().clamp(min=1)
    sel = torch.cat([T[:, g("sign")], T[:, g("dot")], T[:, g("tuplet")], T[:, g("finger")]], 1)
    ys = torch.cat([y2[:, g("sign")], y2[:, g("dot")], y2[:, g("tuplet")], y2[:, g("finger")]], 1)
    L["objects"] = focal(ys, sel, w)
    mk = om * w
    oo = torch.sigmoid(y2[:, g("obj_off")]).float()
    L["obj_off"] = (F.l1_loss(oo * mk, T[:, g("obj_off")] * mk, reduction="sum") / mk.sum().clamp(min=1)) / 2
    L["obj_size"] = (F.l1_loss(y2[:, g("obj_size")].float() * mk, T[:, g("obj_size")] * mk, reduction="sum") / mk.sum().clamp(min=1)) / 2
    return L


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--steps", type=int, default=20000)
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--lr", type=float, default=2e-3)
    ap.add_argument("--workers", type=int, default=5)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--init", default=None, help="HeadNet weights (B1)")
    ap.add_argument("--real", default=None)
    ap.add_argument("--real-frac", type=float, default=0.3)
    ap.add_argument("--real-tips", default=None, help="e05b labels of tips and digits (real_labels.py)")
    ap.add_argument("--w-real", type=float, default=0.0)
    ap.add_argument("--resume", default=None, help="DenseNet weights to fine-tune (instead of --init)")
    ap.add_argument("--limit", type=int, default=0, help="images to load (test)")
    a = ap.parse_args()
    torch.set_num_threads(2)
    torch.manual_seed(a.seed)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    ids = sorted(p.stem for p in (Path(a.set) / "labels").glob("*.json"))[:-HOLD]
    if a.limit:
        ids = ids[: a.limit]
    t0 = time.time()
    items = data.load_set(a.set, ids)
    print(f"{len(items)} images loaded in {time.time() - t0:.0f} s", flush=True)
    real = data.load_real(a.real, tips_dir=a.real_tips) if a.real else None
    print("real crops", len(real or []), flush=True)
    ds = data.Train(items, a.steps * a.batch, seed=a.seed, real=real, real_frac=a.real_frac)
    dl = torch.utils.data.DataLoader(ds, batch_size=a.batch, num_workers=a.workers, shuffle=False, drop_last=True, prefetch_factor=4, persistent_workers=True)
    net = DenseNet().cuda().to(memory_format=torch.channels_last)
    print("parameters", n_params(net), flush=True)
    if a.resume:
        net.load_state_dict(torch.load(a.resume, map_location="cuda"))
        print("fine-tuning from", a.resume, flush=True)
    elif a.init:
        print("loaded tensors from init:", net.load_heads(a.init), flush=True)
    opt = torch.optim.AdamW(net.parameters(), lr=a.lr, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=a.lr, total_steps=a.steps, pct_start=0.1)
    log, t0 = [], time.time()
    for step, batch in enumerate(dl, 1):
        x, hm, off, mask, T, cnt, om, valid = (t.cuda(non_blocking=True) for t in batch)
        with torch.autocast("cuda", dtype=torch.bfloat16):
            y1, y2 = net(x.contiguous(memory_format=torch.channels_last))
        L = losses(y1.float(), y2.float(), hm, off, mask, T, cnt, om, valid, a.w_real)
        loss = sum(L.values())
        opt.zero_grad(set_to_none=True)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(net.parameters(), 10.0)
        opt.step()
        sched.step()
        if step % 100 == 0 or step == 1:
            rec = {"step": step, "loss": round(float(loss), 4), **{k: round(float(v), 4) for k, v in L.items()}, "s": round(time.time() - t0), "gpu_gb": round(torch.cuda.max_memory_allocated() / 2**30, 2)}
            log.append(rec)
            print(rec, flush=True)
        if step % 1000 == 0:
            torch.save(net.state_dict(), out / "last.pt")
    torch.save(net.state_dict(), out / "last.pt")
    (out / "train_log.json").write_text(json.dumps({"params": n_params(net), "steps": a.steps, "batch": a.batch, "seconds": time.time() - t0, "set": a.set, "log": log}, indent=1))


if __name__ == "__main__":
    main()
