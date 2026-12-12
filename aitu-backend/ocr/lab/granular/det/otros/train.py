"""Trains the Trinos detector (GPU, about 20 minutes).

    cd aitu-backend && /mnt/ssd2/aimpromptu/ocr/granular/det/gpu_b.sh .venv/bin/python -m lab.granular.det.otros.train --run r1 --steps 5000 [--hold-pdfs a,b]

Data: ``data.py`` (synthetic set from train crops, real train crops, drawn signs and hard negatives; ``prep.py`` builds the cache). Weights, log and command.txt: /mnt/ssd2/aimpromptu/ocr/models/det/otros/<run>/.
At most 4 GB of the GPU, 2 workers. ``--hold-pdfs`` leaves PDFs out of the training, the synthetic set and the real signs included (the generalisation test)."""
import argparse, json, random, sys, time
from pathlib import Path
import numpy as np, torch, torch.nn.functional as F
from torch.utils.data import IterableDataset, DataLoader
from . import data as D, known as K
from .model import TrNet

ap = argparse.ArgumentParser()
ap.add_argument("--run", default="r1"); ap.add_argument("--steps", type=int, default=5000); ap.add_argument("--bs", type=int, default=12); ap.add_argument("--workers", type=int, default=2); ap.add_argument("--lr", type=float, default=3e-3)
ap.add_argument("--seed", type=int, default=0); ap.add_argument("--init", default=""); ap.add_argument("--hold-pdfs", default=""); ap.add_argument("--device", default="cuda")
a = ap.parse_args()
OUT = K.WEIGHTS / a.run; OUT.mkdir(parents=True, exist_ok=True)
(OUT / "command.txt").write_text(" ".join(sys.argv) + "\n" + json.dumps(vars(a)) + "\n")
torch.set_num_threads(1)
if a.device == "cuda": torch.cuda.set_per_process_memory_fraction(4.0 / 24.0)
data = D.Data(hold_pdfs=tuple(x for x in a.hold_pdfs.split(",") if x))
print(len(data.real), "real crops", len(data.real_pos), "real positives", len(data.patches), "patches", len(data.syn_pos), "syn pos", len(data.syn_neg), "syn neg", flush=True)


class DS(IterableDataset):
    def __iter__(self):
        w = torch.utils.data.get_worker_info(); R = random.Random(w.seed + a.seed * 1000); g = D.Gen(data); np.random.seed(R.randrange(1 << 30))
        while True:
            win, y, wt = g(R)
            yield torch.from_numpy(1.0 - win.astype(np.float32) / 255.0)[None], torch.from_numpy(y), torch.from_numpy(wt)


def loss_fn(logit, y, w):
    x = logit.float(); p = torch.sigmoid(x); w = w[:, None]
    bce = F.binary_cross_entropy_with_logits(x, y, pos_weight=torch.tensor([5.0, 5.0], device=x.device)[None, :, None, None], reduction="none") * w
    lb = bce.sum() / w.sum().clamp(min=1) / 2
    pw = p * w; yw = y * w; inter = (pw * yw).sum((0, 2, 3)); den = pw.sum((0, 2, 3)) + yw.sum((0, 2, 3)); ld = (1 - (2 * inter + 1) / (den + 1)).mean()
    return lb + 0.5 * ld, lb.item(), ld.item()


net = TrNet().to(a.device)
if a.init: net.load_state_dict(torch.load(a.init))
print(sum(p.numel() for p in net.parameters()) / 1e6, "M params", flush=True)
opt = torch.optim.AdamW(net.parameters(), a.lr, weight_decay=1e-4); sch = torch.optim.lr_scheduler.OneCycleLR(opt, a.lr, a.steps, pct_start=0.1)
dl = iter(DataLoader(DS(), batch_size=a.bs, num_workers=a.workers, persistent_workers=True, prefetch_factor=8, pin_memory=a.device == "cuda"))
t0 = time.time(); run = [0, 0, 0]; log = open(OUT / "log.txt", "a"); torch.backends.cudnn.benchmark = True
for s in range(1, a.steps + 1):
    x, y, w = [v.to(a.device, non_blocking=True) for v in next(dl)]
    with torch.autocast(a.device, dtype=torch.bfloat16): lg = net(x)
    l, lb, ld = loss_fn(lg, y, w)
    opt.zero_grad(set_to_none=True); l.backward(); torch.nn.utils.clip_grad_norm_(net.parameters(), 5.0); opt.step(); sch.step()
    run = [0.98 * r + 0.02 * v if s > 1 else v for r, v in zip(run, (l.item(), lb, ld))]
    if s % 100 == 0 or s == 1:
        msg = f"{s} loss {run[0]:.3f} bce {run[1]:.3f} dice {run[2]:.3f} {time.time() - t0:.0f}s" + (f" mem {torch.cuda.max_memory_allocated() / 1e9:.2f}GB" if a.device == "cuda" else "")
        print(msg, flush=True); log.write(msg + "\n"); log.flush()
    if s % 500 == 0: torch.save(net.state_dict(), OUT / "weights.pt")
torch.save(net.state_dict(), OUT / "weights.pt")
msg = f"done {a.steps} steps in {time.time() - t0:.0f}s"; print(msg); log.write(msg + "\n")
