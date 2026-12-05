"""Train the head net on a synthetic set.

    cd aitu-backend && PYTHONPATH=ocr CUDA_VISIBLE_DEVICES=0 taskset -c 16-31 .venv/bin/python -m lab.train.heads.train \\
        --set /mnt/ssd2/aimpromptu/ocr/synth/set-e01-damaged --out /mnt/ssd2/aimpromptu/ocr/models/e01/A --steps 6000
The last 100 images (sorted by id) of the set are held out (sanity test of eval.py), never trained on.
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import torch
import torch.nn.functional as F

from . import data
from .model import HeadNet, n_params

HOLD = 100


def focal(logit, hm, alpha=2.0, beta=4.0):
    p = torch.sigmoid(logit.float()).clamp(1e-4, 1 - 1e-4)
    pos = hm.eq(1).float()
    lp = -((1 - p) ** alpha) * torch.log(p) * pos
    ln = -((1 - hm) ** beta) * (p ** alpha) * torch.log(1 - p) * (1 - pos)
    return (lp.sum() + ln.sum()) / pos.sum().clamp(min=1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--steps", type=int, default=6000)
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--lr", type=float, default=2e-3)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--init", default=None, help="weights to fine-tune")
    ap.add_argument("--real", default=None, help="labels of accepted real train crops (e02)")
    ap.add_argument("--real-frac", type=float, default=0.5)
    a = ap.parse_args()
    torch.set_num_threads(2)
    torch.manual_seed(a.seed)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    ids = sorted(p.stem for p in (Path(a.set) / "labels").glob("*.json"))
    train_ids = ids[:-HOLD]
    t0 = time.time()
    items = data.load_set(a.set, train_ids)
    print(f"{len(items)} images loaded in {time.time() - t0:.0f} s", flush=True)
    real = data.load_real(a.real) if a.real else None
    print("real crops", len(real or []), flush=True)
    ds = data.Train(items, a.steps * a.batch, seed=a.seed, real=real, real_frac=a.real_frac)
    dl = torch.utils.data.DataLoader(ds, batch_size=a.batch, num_workers=a.workers, shuffle=False, drop_last=True, prefetch_factor=4, persistent_workers=True)
    dev = "cuda"
    net = HeadNet(width=128).to(dev).to(memory_format=torch.channels_last)
    print("parameters", n_params(net), flush=True)
    if a.init:
        net.load_state_dict(torch.load(a.init, map_location=dev))
    opt = torch.optim.AdamW(net.parameters(), lr=a.lr, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=a.lr, total_steps=a.steps, pct_start=0.1)
    log = []
    t0 = time.time()
    for step, (x, hm, off, mask) in enumerate(dl, 1):
        x, hm, off, mask = (t.to(dev, non_blocking=True) for t in (x, hm, off, mask))
        with torch.autocast("cuda", dtype=torch.bfloat16):
            y = net(x.contiguous(memory_format=torch.channels_last))
        y = y.float()
        lh = focal(y[:, :6], hm)
        lo = (F.l1_loss(torch.sigmoid(y[:, 6:8]) * mask, off * mask, reduction="sum") / mask.sum().clamp(min=1)) / 2
        loss = lh + lo
        opt.zero_grad(set_to_none=True)
        loss.backward()
        opt.step()
        sched.step()
        if step % 100 == 0 or step == 1:
            rec = {"step": step, "loss": float(loss), "heat": float(lh), "off": float(lo), "s": round(time.time() - t0), "gpu_gb": round(torch.cuda.max_memory_allocated() / 2**30, 2)}
            log.append(rec)
            print(rec, flush=True)
        if step % 1000 == 0:
            torch.save(net.state_dict(), out / "last.pt")
    torch.save(net.state_dict(), out / "last.pt")
    (out / "train_log.json").write_text(json.dumps({"params": n_params(net), "steps": a.steps, "batch": a.batch, "seconds": time.time() - t0, "set": a.set, "log": log}, indent=1))


if __name__ == "__main__":
    main()
