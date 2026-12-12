"""Trains the Puntillos y numeros detector (GPU, about 20 minutes).

    cd aitu-backend && /mnt/ssd2/aimpromptu/ocr/granular/det/gpu_b.sh .venv/bin/python -m lab.granular.det.puntillos.train --run p1 --steps 12000 [--hold-pdfs a,b]

Data: ``data.py`` (train crops + pasted real glyphs). Weights, log and command.txt: /mnt/ssd2/aimpromptu/ocr/models/det/puntillos/<run>/. At most 4 GB of the GPU, 2 workers."""
import argparse, json, random, sys, time
from pathlib import Path
import numpy as np, torch, torch.nn.functional as F
from torch.utils.data import IterableDataset, DataLoader
from . import data as D
from .model import PunNet

ap = argparse.ArgumentParser()
ap.add_argument("--run", default="p1"); ap.add_argument("--steps", type=int, default=12000); ap.add_argument("--bs", type=int, default=12)
ap.add_argument("--workers", type=int, default=2); ap.add_argument("--lr", type=float, default=3e-3); ap.add_argument("--seed", type=int, default=0)
ap.add_argument("--init", default=""); ap.add_argument("--hold-pdfs", default="", help="comma separated PDFs left out of the training (generalisation test)")
ap.add_argument("--device", default="cuda"); ap.add_argument("--w-n", type=float, default=1.0)
a = ap.parse_args()
OUT = Path("/mnt/ssd2/aimpromptu/ocr/models/det/puntillos") / a.run; OUT.mkdir(parents=True, exist_ok=True)
(OUT / "command.txt").write_text(" ".join(sys.argv) + "\n" + json.dumps(vars(a)) + "\n")
torch.set_num_threads(1)
if a.device == "cuda": torch.cuda.set_per_process_memory_fraction(4.0 / 24.0)
data = D.Data(hold_pdfs=tuple(x for x in a.hold_pdfs.split(",") if x))
print(len(data.crops), "crops", len(data.dots), "dot glyphs", len(data.nums), "number glyphs", len(data.fing), "fingering glyphs", flush=True)


class DS(IterableDataset):
    def __iter__(self):
        w = torch.utils.data.get_worker_info(); R = random.Random(w.seed + a.seed * 1000); g = D.Gen(data)
        while True:
            win, pos, ign = g(R)
            heat, reg, rm, wgt, nc = D.targets(pos, ign)
            yield (torch.from_numpy(1.0 - win.astype(np.float32) / 255.0)[None], torch.from_numpy(heat), torch.from_numpy(reg), torch.from_numpy(rm), torch.from_numpy(wgt), torch.from_numpy(nc))


CW = torch.tensor([1.0, 1.0, 1.0, 1.0]).view(1, 4, 1, 1)


def loss_fn(heat_l, reg_p, ncls_l, heat, reg, rm, wgt, nc):
    x = heat_l.float(); p = torch.sigmoid(x).clamp(1e-4, 1 - 1e-4)
    pos = (heat >= 0.999).float(); neg = 1 - pos; w = wgt[:, None]
    lp = -(torch.log(p) * (1 - p) ** 2 * pos)
    ln = -(torch.log(1 - p) * p ** 2 * (1 - heat) ** 4 * neg * w)
    lh = (lp.sum() + ln.sum()) / pos.sum().clamp(min=1)
    m = rm[:, None]
    lr = (F.smooth_l1_loss(reg_p.float(), reg, reduction="none", beta=0.05) * m).sum() / (m.sum() * 4).clamp(min=1)
    sel = nc >= 0
    ln_ = F.cross_entropy(ncls_l.float().permute(0, 2, 3, 1)[sel], nc[sel]) if sel.any() else x.sum() * 0
    return lh + 5 * lr + a.w_n * ln_, lh.item(), lr.item(), float(ln_)


net = PunNet().to(a.device)
if a.init: net.load_state_dict(torch.load(a.init))
print(sum(p.numel() for p in net.parameters()) / 1e6, "M params", flush=True)
opt = torch.optim.AdamW(net.parameters(), a.lr, weight_decay=1e-4)
sch = torch.optim.lr_scheduler.OneCycleLR(opt, a.lr, a.steps, pct_start=0.1)
dl = iter(DataLoader(DS(), batch_size=a.bs, num_workers=a.workers, persistent_workers=True, prefetch_factor=6, pin_memory=a.device == "cuda"))
t0 = time.time(); run = [0, 0, 0, 0]; log = open(OUT / "log.txt", "a")
torch.backends.cudnn.benchmark = True
for s in range(1, a.steps + 1):
    x, heat, reg, rm, wgt, nc = [v.to(a.device, non_blocking=True) for v in next(dl)]
    with torch.autocast(a.device, dtype=torch.bfloat16):
        hl, rp, nl = net(x)
    l, lh, lr_, ln_ = loss_fn(hl, rp, nl, heat, reg, rm, wgt, nc)
    opt.zero_grad(set_to_none=True); l.backward(); torch.nn.utils.clip_grad_norm_(net.parameters(), 5.0); opt.step(); sch.step()
    run = [0.98 * r + 0.02 * v if s > 1 else v for r, v in zip(run, (l.item(), lh, lr_, ln_))]
    if s % 200 == 0 or s == 1:
        msg = f"{s} loss {run[0]:.3f} heat {run[1]:.3f} reg {run[2]:.4f} n {run[3]:.3f} {time.time() - t0:.0f}s" + (f" mem {torch.cuda.max_memory_allocated() / 1e9:.2f}GB" if a.device == "cuda" else "")
        print(msg, flush=True); log.write(msg + "\n"); log.flush()
    if s % 1000 == 0: torch.save(net.state_dict(), OUT / "weights.pt")
torch.save(net.state_dict(), OUT / "weights.pt")
msg = f"done {a.steps} steps in {time.time() - t0:.0f}s"; print(msg); log.write(msg + "\n")
