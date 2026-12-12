"""Train the Grupos detector (GPU; the orchestrator holds the kb-compute claim; at most 12 GB; 5 data workers on cores 16-31).

    cd aitu-backend && PYTHONPATH=ocr CUDA_VISIBLE_DEVICES=0 taskset -c 16-31 .venv/bin/python -m lab.granular.det.grupos.train \\
        --out g1 --steps 6000 --batch 12 [--synth-frac 0.4] [--workers 5]

Needs the label cache (``python -m lab.granular.det.grupos.data build``). Weights and logs: /mnt/ssd2/aimpromptu/ocr/models/det/grupos/<out>/
(``last.pt``, ``train_log.json``, ``command.txt``). Train data: real crops of the ``train`` page groups (random windows, 70 % centred on a labelled
object) + the Verovio set ``set-e01-damaged`` (all but its last 300 images). The validation lines (every 500 steps) are the loss on 96 fixed windows of
real ``val`` crops and 64 of the synthetic hold-out; the real measure is ``predict.py`` + ``measure.py``.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F

from . import data as D
from .model import GruposNet, n_params, split

OUT = Path("/mnt/ssd2/aimpromptu/ocr/models/det/grupos")


def focal(logit, hm, w, alpha=2.0, beta=4.0):
    p = torch.sigmoid(logit.float()).clamp(1e-4, 1 - 1e-4)
    pos = hm.eq(1).float()
    lp = -((1 - p) ** alpha) * torch.log(p) * pos
    ln = -((1 - hm) ** beta) * (p ** alpha) * torch.log(1 - p) * (1 - pos)
    return ((lp * w).sum() + (ln * w).sum()) / pos.sum().clamp(min=1)


def mask_loss(logit, t, w):
    """Soft BCE + dice on the cells where the weight is 1."""
    lg = logit.float()
    bce = (F.binary_cross_entropy_with_logits(lg, t, reduction="none") * w).sum() / w.sum().clamp(min=1)
    p = torch.sigmoid(lg)
    num = (2 * p * t * w).sum((1, 2)) + 1
    den = ((p + t) * w).sum((1, 2)) + 1
    return bce + (1 - num / den).mean()


def l1(pred, tgt, m):
    """pred, tgt (B, C, H, W), m (B, H, W) or (B, 1, H, W)."""
    if m.dim() == 3:
        m = m[:, None]
    return (F.smooth_l1_loss(pred.float(), tgt, reduction="none", beta=0.1) * m).sum() / (m.sum() * pred.shape[1]).clamp(min=1)


def losses(y, T):
    o = split(y.float())
    w = T["w"]
    L = {}
    L["head"] = focal(o["head"][:, 0], T["head"], w)
    L["tip"] = focal(o["tip"][:, 0], T["tip"], w)
    L["beam"] = mask_loss(o["beam"][:, 0], T["beam"], w)
    L["palo"] = mask_loss(o["palo"][:, 0], T["palo"], w)
    L["head_reg"] = l1(o["head_reg"], T["head_reg"], T["head_m"])
    L["tip_reg"] = l1(o["tip_reg"], T["tip_reg"], T["tip_m"])
    for j, k in enumerate(("left", "right", "kind")):
        tgt = T["cls"][:, j]
        L[k] = 0.5 * F.cross_entropy(o[k], tgt, ignore_index=-1) if (tgt >= 0).any() else y.sum() * 0
    dt = T["cls"][:, 3]
    L["depth"] = 0.5 * F.cross_entropy(o["depth"], dt, ignore_index=-1) if (dt >= 0).any() else y.sum() * 0
    lm = T["link_m"]
    L["prev"] = 2 * l1(o["link"][:, 0:2], T["link"][:, 0:2], lm[:, 0])
    L["next"] = 2 * l1(o["link"][:, 2:4], T["link"][:, 2:4], lm[:, 1])
    return L


@torch.no_grad()
def validate(net, sets, dev):
    net.eval()
    res = {}
    for name, items in sets.items():
        tot: dict = {}
        for i in range(0, len(items), 8):
            batch = torch.utils.data.default_collate(items[i:i + 8])
            batch = {k: v.to(dev) for k, v in batch.items()}
            with torch.autocast("cuda", dtype=torch.bfloat16):
                y = net(batch["x"])
            L = losses(y, batch)
            for k, v in L.items():
                tot[k] = tot.get(k, 0) + float(v) / ((len(items) + 7) // 8)
        res[name] = {k: round(v, 4) for k, v in tot.items()} | {"sum": round(sum(tot.values()), 4)}
    net.train()
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--steps", type=int, default=6000)
    ap.add_argument("--batch", type=int, default=12)
    ap.add_argument("--lr", type=float, default=2e-3)
    ap.add_argument("--workers", type=int, default=5)
    ap.add_argument("--synth-frac", type=float, default=0.4)
    ap.add_argument("--ph", type=int, default=448)
    ap.add_argument("--pw", type=int, default=704)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--resume", default=None)
    ap.add_argument("--exclude-pdfs", default="", help="comma list of PDF names (a crop id up to __p<page>) left out of the real train crops: the unseen-PDF check")
    ap.add_argument("--cache", default=None, help="a label cache folder (``pseudo.py`` writes one: the cache + the grupos that the matcher failed on and the prediction got right)")
    a = ap.parse_args()
    out = OUT / a.out
    out.mkdir(parents=True, exist_ok=True)
    (out / "command.txt").write_text("cd aitu-backend && PYTHONPATH=ocr CUDA_VISIBLE_DEVICES=0 taskset -c 16-31 .venv/bin/python -m lab.granular.det.grupos.train " + " ".join(sys.argv[1:]) + "\n")
    torch.set_num_threads(1)
    torch.manual_seed(a.seed)
    dev = "cuda"
    cache = D.Cache("train", Path(a.cache)) if a.cache else D.Cache("train")
    if a.exclude_pdfs:
        ex = set(a.exclude_pdfs.split(","))
        cache.ids = [i for i in cache.ids if D.pdf_of(i) not in ex]
        cache.L = {i: cache.L[i] for i in cache.ids}
        print("left out PDFs", sorted(ex), "-> train crops", len(cache.ids), flush=True)
    vcache = D.Cache("val")
    sy_train, sy_hold = D.synth_split()
    ds = D.Windows(cache, sy_train, a.steps * a.batch, a.ph, a.pw, a.synth_frac, seed=a.seed)
    dl = torch.utils.data.DataLoader(ds, batch_size=a.batch, num_workers=a.workers, shuffle=False, drop_last=True, prefetch_factor=4, persistent_workers=True)
    sets = {"real-val": [D.Windows(vcache, [], 96, a.ph, a.pw, 0.0, seed=7, aug=False)[i] for i in range(96)],
            "synth-hold": [D.Windows(vcache, sy_hold, 64, a.ph, a.pw, 1.0, seed=8, aug=False)[i] for i in range(64)]}
    net = GruposNet().to(dev)
    if a.resume:
        net.load_state_dict(torch.load(a.resume, map_location=dev))
    print("parameters", n_params(net), "real train crops", len(cache.ids), "grupos", sum(len(cache.L[i]["grupos"]) for i in cache.ids), flush=True)
    opt = torch.optim.AdamW(net.parameters(), lr=a.lr, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=a.lr, total_steps=a.steps, pct_start=0.08)
    log, t0 = [], time.time()
    run = {}
    for step, batch in enumerate(dl, 1):
        batch = {k: v.to(dev, non_blocking=True) for k, v in batch.items()}
        with torch.autocast("cuda", dtype=torch.bfloat16):
            y = net(batch["x"])
        L = losses(y, batch)
        loss = sum(L.values())
        opt.zero_grad(set_to_none=True)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(net.parameters(), 10.0)
        opt.step()
        sched.step()
        for k, v in L.items():
            run[k] = 0.98 * run.get(k, float(v)) + 0.02 * float(v)
        if step % 100 == 0 or step == 1:
            rec = {"step": step, "loss": round(sum(run.values()), 3), **{k: round(v, 3) for k, v in run.items()}, "s": round(time.time() - t0), "gpu_gb": round(torch.cuda.max_memory_allocated() / 2 ** 30, 2)}
            print(json.dumps(rec), flush=True)
            log.append(rec)
        if step % 500 == 0 or step == a.steps:
            v = validate(net, sets, dev)
            print("VAL", step, json.dumps(v), flush=True)
            log.append({"step": step, "val": v})
            torch.save(net.state_dict(), out / "last.pt")
    torch.save(net.state_dict(), out / "last.pt")
    (out / "train_log.json").write_text(json.dumps({"params": n_params(net), "steps": a.steps, "batch": a.batch, "seconds": time.time() - t0, "args": vars(a), "log": log}, indent=1))
    print("done", round(time.time() - t0), "s")


if __name__ == "__main__":
    main()
