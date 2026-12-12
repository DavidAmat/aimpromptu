"""Trains the Silencios detector (GPU, about 12 minutes).

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m lab.granular.det.silencios.train --run r1 --steps 9000

Data: ``data.py`` (train crops + pasted real silencios). Weights, log and command.txt: /mnt/ssd2/aimpromptu/ocr/models/det/silencios/<run>/. At most 6 GB of the GPU, 4 workers."""
import argparse, json, random, sys, time, os
from pathlib import Path
import numpy as np, torch, torch.nn.functional as F
from torch.utils.data import IterableDataset, DataLoader
from . import data as D
from .model import SilNet

ap = argparse.ArgumentParser()
ap.add_argument("--run", default="r1"); ap.add_argument("--steps", type=int, default=9000); ap.add_argument("--bs", type=int, default=24)
ap.add_argument("--workers", type=int, default=4); ap.add_argument("--lr", type=float, default=3e-3); ap.add_argument("--seed", type=int, default=0)
ap.add_argument("--init", default=""); ap.add_argument("--hold-pdfs", default="", help="comma separated PDFs left out of the training (generalisation test)")
a = ap.parse_args()
OUT = Path("/mnt/ssd2/aimpromptu/ocr/models/det/silencios") / a.run; OUT.mkdir(parents=True, exist_ok=True)
(OUT / "command.txt").write_text(" ".join(sys.argv) + "\n" + json.dumps(vars(a)) + "\n")
torch.set_num_threads(1)
if torch.cuda.is_available():
    torch.cuda.set_per_process_memory_fraction(6.0 / 24.0)
data = D.Data(hold_pdfs=tuple(x for x in a.hold_pdfs.split(",") if x))
print(len(data.crops), "crops", len(data.glyphs), "glyphs", len(data.signs), "signs", flush=True)


class DS(IterableDataset):
    def __iter__(self):
        w = torch.utils.data.get_worker_info(); R = random.Random(w.seed + a.seed * 1000); g = D.Gen(data)
        while True:
            win, ap_, ign = g(R)
            heat, reg, rm, wgt = D.targets(ap_, ign)
            yield torch.from_numpy(1.0 - win.astype(np.float32) / 255.0)[None], torch.from_numpy(heat), torch.from_numpy(reg), torch.from_numpy(rm), torch.from_numpy(wgt)


def loss_fn(heat_l, reg_p, heat, reg, rm, wgt):
    x = heat_l.float(); p = torch.sigmoid(x).clamp(1e-4, 1 - 1e-4)
    pos = (heat >= 0.999).float(); neg = 1 - pos
    w = wgt[:, None]
    lp = -(torch.log(p) * (1 - p) ** 2 * pos)
    ln = -(torch.log(1 - p) * p ** 2 * (1 - heat) ** 4 * neg * w)
    npos = pos.sum().clamp(min=1)
    lh = (lp.sum() + ln.sum()) / npos
    m = rm[:, None]
    lr = (F.smooth_l1_loss(reg_p.float(), reg, reduction="none", beta=0.05) * m).sum() / (m.sum() * 4).clamp(min=1)
    return lh + 5 * lr, lh.item(), lr.item()


net = SilNet().cuda()
if a.init:
    net.load_state_dict(torch.load(a.init))
print(sum(p.numel() for p in net.parameters()) / 1e6, "M params", flush=True)
opt = torch.optim.AdamW(net.parameters(), a.lr, weight_decay=1e-4)
sch = torch.optim.lr_scheduler.OneCycleLR(opt, a.lr, a.steps, pct_start=0.1)
dl = iter(DataLoader(DS(), batch_size=a.bs, num_workers=a.workers, persistent_workers=True, prefetch_factor=6, pin_memory=True))
t0 = time.time(); run = [0, 0, 0]; log = open(OUT / "log.txt", "a")
torch.backends.cudnn.benchmark = True
for s in range(1, a.steps + 1):
    x, heat, reg, rm, wgt = [v.cuda(non_blocking=True) for v in next(dl)]
    with torch.autocast("cuda", dtype=torch.bfloat16):
        hl, rp = net(x)
    l, lh, lr_ = loss_fn(hl, rp, heat, reg, rm, wgt)
    opt.zero_grad(set_to_none=True); l.backward(); torch.nn.utils.clip_grad_norm_(net.parameters(), 5.0); opt.step(); sch.step()
    run = [0.98 * r + 0.02 * v if s > 1 else v for r, v in zip(run, (l.item(), lh, lr_))]
    if s % 200 == 0 or s == 1:
        msg = f"{s} loss {run[0]:.3f} heat {run[1]:.3f} reg {run[2]:.4f} {time.time() - t0:.0f}s mem {torch.cuda.max_memory_allocated() / 1e9:.2f}GB"
        print(msg, flush=True); log.write(msg + "\n"); log.flush()
    if s % 1000 == 0:
        torch.save(net.state_dict(), OUT / "weights.pt")
torch.save(net.state_dict(), OUT / "weights.pt")
msg = f"done {a.steps} steps in {time.time() - t0:.0f}s"; print(msg); log.write(msg + "\n")
