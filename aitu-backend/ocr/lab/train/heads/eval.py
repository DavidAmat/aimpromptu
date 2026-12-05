"""Measure a head net on real val crops (multiset of (pentagrama, place)), on a held-out synthetic part, and draw crops.

    cd aitu-backend && PYTHONPATH=ocr CUDA_VISIBLE_DEVICES=0 .venv/bin/python -m lab.train.heads.eval \\
        --models A=/mnt/ssd2/aimpromptu/ocr/models/e01/A/last.pt B=.../B/last.pt --sets A=<damaged set> B=<clean set> \\
        --out /mnt/ssd2/aimpromptu/ocr/runs/phase4/e01
Only the val split is read (never test). Truth: `dataset/samples/ann/<crop>.ann`; reference: a run's `val/ann/`.
Place of a head = steps of half a staff space above the bottom line of its pentagrama (ledger places extend the rule),
the staff lines are the segmenter's (`dataset/segments`), moved onto the crop image.
"""
from __future__ import annotations

import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

import cv2
import numpy as np
import torch

from aitu_ocr.annotation import parse
from aitu_ocr.annotation.places import placed_heads

from . import data
from .model import CLASSES, KINDS, STRIDE, HeadNet

OCR = Path(__file__).resolve().parents[3]
CROPS = Path("/mnt/ssd2/aimpromptu/ocr/crops/dataset")
SAMPLES = OCR / "dataset/samples"
SEGS = OCR / "dataset/segments"
REF = Path("/mnt/ssd2/aimpromptu/ocr/runs/e00c-val-w4b/val/ann")
COL = {"filled": (0, 0, 255), "hollow": (0, 160, 0), "whole": (255, 0, 0)}  # BGR; small ones are drawn with a ring + dot


# ---------------------------------------------------------------- net

def load_net(path, dev="cuda"):
    net = HeadNet(width=128).to(dev)
    net.load_state_dict(torch.load(path, map_location=dev))
    return net.eval()


@torch.no_grad()
def detect(net, img12: np.ndarray, thr=0.2, dev=None):
    """Heads of a grey image at 12 px/space: [(x, y, score, class index)] in image pixels (12 px/space)."""
    dev = dev or next(net.parameters()).device.type
    h, w = img12.shape
    H, W = -(-h // 16) * 16, -(-w // 16) * 16
    pad = np.full((H, W), 255, np.uint8)
    pad[:h, :w] = img12
    x = torch.from_numpy(pad).float().div(255)[None, None].to(dev)
    with torch.autocast(dev, dtype=torch.bfloat16, enabled=dev == "cuda"):
        y = net(x).float()
    hm = torch.sigmoid(y[:, :6])
    off = torch.sigmoid(y[:, 6:8])
    s, c = hm.max(1, keepdim=True)
    pk = (s == torch.nn.functional.max_pool2d(s, 3, 1, 1)) & (s >= thr)
    ys, xs = torch.nonzero(pk[0, 0], as_tuple=True)
    out = []
    for yy, xx in zip(ys.tolist(), xs.tolist()):
        ox, oy = off[0, 0, yy, xx].item(), off[0, 1, yy, xx].item()
        px, py = (xx + ox) * STRIDE, (yy + oy) * STRIDE
        if px < w + 8 and py < h + 8:
            out.append((px, py, s[0, 0, yy, xx].item(), int(c[0, 0, yy, xx])))
    return out


# ---------------------------------------------------------------- truth and readings as (staff, place, small, kind)

def heads_from_ann(text: str, names: list[str] | None = None):
    ann = parse(text)
    ann = ann[0] if isinstance(ann, tuple) else ann
    st = [s.name for s in ann.staves]
    small = {s.name: s.small for s in ann.staves}
    names = names or st
    out = []
    for ph in placed_heads(ann):
        if ph.head.again or ph.place is None:
            continue
        u = ph.unit
        kind = 2 if u.figure == 1 else 1 if u.figure == 2 else 0
        out.append((names.index(ph.staff) if ph.staff in names else -1, ph.place, bool(u.size or small.get(ph.staff)), kind))
    return out, st


def staff_lines(crop_row: dict, shape):
    """Per pentagrama of the crop's línea: (x0, x1, y_left[5], y_right[5]) in crop pixels, plus the compases' x range."""
    d = json.loads((SEGS / crop_row["pdf_id"] / f"p{crop_row['page']:04d}.json").read_text())
    li = next(l for l in d["lineas"] if l["index"] == crop_row["linea"])
    bx0, by0, bx1, by1 = crop_row["box_pt"]
    H, W = shape
    sx, sy = W / (bx1 - bx0), H / (by1 - by0)
    staves = []
    for p in li["pentagramas"]:
        staves.append({"x0": (p["x"][0] - bx0) * sx, "x1": (p["x"][1] - bx0) * sx,
                       "yl": [(v - by0) * sy for v in p["y_left"]], "yr": [(v - by0) * sy for v in p["y_right"]], "role": p.get("role")})
    cb = [c["box"] for c in li["compases"] if c["index"] in crop_row["compases"]]
    xr = ((min(b[0] for b in cb) - bx0) * sx, (max(b[2] for b in cb) - bx0) * sx) if cb else (0, W)
    return staves, xr


def layout(crop_row: dict, shape, n_own: int):
    """Own pentagramas (the first `n_own` named in the ctx, top to bottom; `extra` ones only when the ctx needs them),
    the foreign ones (all other pentagramas of the page) in crop pixels, and the x range of the crop's compases."""
    d = json.loads((SEGS / crop_row["pdf_id"] / f"p{crop_row['page']:04d}.json").read_text())
    bx0, by0, bx1, by1 = crop_row["box_pt"]
    H, W = shape
    sx, sy = W / (bx1 - bx0), H / (by1 - by0)

    def conv(p):
        return {"x0": (p["x"][0] - bx0) * sx, "x1": (p["x"][1] - bx0) * sx, "yl": [(v - by0) * sy for v in p["y_left"]],
                "yr": [(v - by0) * sy for v in p["y_right"]], "role": p.get("role")}

    own, foreign = [], []
    cb = []
    for li in d["lineas"]:
        ps = li["pentagramas"]
        if li["index"] == crop_row["linea"]:
            ne = [p for p in ps if p.get("role") != "extra"]
            pick = ne[:n_own] if n_own <= len(ne) else ps[:n_own]
            own = [conv(p) for p in pick]
            foreign += [conv(p) for p in ps if not any(p is q for q in pick)]
            cb = [c["box"] for c in li["compases"] if c["index"] in crop_row["compases"]]
        else:
            foreign += [conv(p) for p in ps]
    xr = ((min(b[0] for b in cb) - bx0) * sx, (max(b[2] for b in cb) - bx0) * sx) if cb else (0, W)
    return own, foreign, xr


def _ys(s, x):
    t = np.clip((x - s["x0"]) / max(s["x1"] - s["x0"], 1), 0, 1)
    return [a + (b - a) * t for a, b in zip(s["yl"], s["yr"])]


def in_region(x, y, si, own, foreign, ledger=6.0):
    """Is the point within its own pentagrama (index si) plus `ledger` staff spaces, stopping halfway to any other
    pentagrama (a neighbour línea, an extra staff, the other own staff) whose x range covers x?"""
    ln = _ys(own[si], x)
    sp = (ln[4] - ln[0]) / 4
    up = dn = ledger * sp
    others = [s for j, s in enumerate(own) if j != si] + foreign
    for s in others:
        if not (s["x0"] - 5 <= x <= s["x1"] + 5):
            continue
        o = _ys(s, x)
        if o[4] <= ln[0]:
            up = min(up, (ln[0] - o[4]) / 2)
        elif o[0] >= ln[4]:
            dn = min(dn, (o[0] - ln[4]) / 2)
    return ln[0] - up <= y <= ln[4] + dn


def place_of(x, y, staves):
    """(staff index, place) of a point (crop pixels at 24 px/space): the pentagrama nearest to y."""
    best, bi = 1e9, 0
    ys = []
    for i, s in enumerate(staves):
        t = np.clip((x - s["x0"]) / max(s["x1"] - s["x0"], 1), 0, 1)
        lines = [a + (b - a) * t for a, b in zip(s["yl"], s["yr"])]
        ys.append(lines)
        d = max(lines[0] - y, y - lines[4], 0)
        if d < best:
            best, bi = d, i
    ln = ys[bi]
    half = (ln[4] - ln[0]) / 8
    return bi, int(round((ln[4] - y) / half))


def net_heads(dets, staves, xr, tol=8.0, foreign=None):
    """Detections (12 px/space) -> (staff, place, small, kind, score, x, y at 24 px) inside the compases' x range."""
    out = []
    for x, y, sc, c in dets:
        x, y = x / data.SCALE, y / data.SCALE
        if not (xr[0] - tol <= x <= xr[1] + tol):
            continue
        si, pl = place_of(x, y, staves)
        if foreign is not None and not in_region(x, y, si, staves, foreign):
            continue
        out.append((si, pl, c >= 3, c % 3, sc, x, y))
    return out


# ---------------------------------------------------------------- scores

class Tally:
    def __init__(self):
        self.t = self.n = self.m = 0
        self.small = Counter()
        self.kind = Counter()
        self.confusion = Counter()
        self.n_as_s = self.s_as_n = 0  # per key: more small in the reading than in the truth, and the reverse

    def add(self, truth, read):
        ct, cr = defaultdict(list), defaultdict(list)
        for s, p, sm, k in truth:
            ct[(s, p)].append((sm, k))
        for s, p, sm, k in read:
            cr[(s, p)].append((sm, k))
        self.t += len(truth)
        self.n += len(read)
        for key, a in ct.items():
            b = cr.get(key, [])
            k = min(len(a), len(b))
            self.m += k
            if k:
                sa, sb = sum(x[0] for x in a), sum(x[0] for x in b)
                if k == len(a) == len(b) or True:
                    self.n_as_s += max(0, sb - sa)
                    self.s_as_n += max(0, sa - sb)
                for idx, name in ((0, "small"), (1, "kind")):
                    ca, cb = Counter(x[idx] for x in a), Counter(x[idx] for x in b)
                    agree = sum(min(ca[v], cb[v]) for v in ca)
                    getattr(self, name)["ok"] += agree
                    getattr(self, name)["all"] += k
                for x in a:
                    if x in b:
                        pass
                # confusion on the unambiguous keys (one head each side)
                if len(a) == 1 and len(b) == 1:
                    self.confusion[(a[0], b[0])] += 1

    def row(self):
        p = self.m / max(self.n, 1)
        r = self.m / max(self.t, 1)
        return {"truth": self.t, "read": self.n, "matched": self.m, "precision": round(p, 4), "recall": round(r, 4),
                "f1": round(2 * p * r / max(p + r, 1e-9), 4),
                "normal_as_small": self.n_as_s, "small_as_normal": self.s_as_n, "small_acc": round(self.small["ok"] / max(self.small["all"], 1), 4), "kind_acc": round(self.kind["ok"] / max(self.kind["all"], 1), 4)}


def val_crops():
    sp = {r["crop"]: r["split"] for r in csv.DictReader(open(SAMPLES / "splits.csv"))}
    rows = {}
    for l in open(SAMPLES / "crops.jsonl"):
        r = json.loads(l)
        rows[r["id"]] = r
    return [rows[c] for c in sorted(sp) if sp[c] == "val" and (SAMPLES / "ann" / f"{c}.ann").is_file()]


def real_eval(nets: dict, thrs=(0.2, 0.3, 0.4, 0.5), out: Path | None = None):
    crops = val_crops()
    tallies = {(k, t): Tally() for k in list(nets) + ["e00c"] for t in (thrs if k != "e00c" else (0,))}
    per_crop, notes = {}, Counter()
    cache = {}
    for r in crops:
        cid = r["id"]
        img = cv2.imread(str(CROPS / f"{cid}.png"), cv2.IMREAD_GRAYSCALE)
        staves, xr = staff_lines(r, img.shape)
        truth, names = heads_from_ann((SAMPLES / "ann" / f"{cid}.ann").read_text())
        if len(staves) != len(names):
            notes["staff count differs (segmenter vs truth)"] += 1
        truth = [t for t in truth if t[0] >= 0]
        ref_file = REF / f"{cid}.ann"
        ref = []
        if ref_file.is_file():
            try:
                ref = [h for h in heads_from_ann(ref_file.read_text(), names)[0] if h[0] >= 0]
            except Exception:
                notes["e00c unreadable"] += 1
        else:
            notes["e00c missing"] += 1
        tallies[("e00c", 0)].add(truth, ref)
        im12 = data.to12(img)
        pc = {"truth": len(truth), "e00c": len(ref)}
        for k, net in nets.items():
            dets = net_heads(detect(net, im12, min(thrs)), staves, xr)
            cache[(k, cid)] = dets
            for t in thrs:
                tallies[(k, t)].add(truth, [h[:4] for h in dets if h[4] >= t])
            pc[k] = len([h for h in dets if h[4] >= 0.4])
        per_crop[cid] = pc
    res = {f"{k}@{t}" if k != "e00c" else k: tl.row() for (k, t), tl in tallies.items()}
    return res, dict(notes), per_crop, cache, crops


def synth_eval(nets: dict, sets: dict, hold=100, thr=0.4, tol=6.0):
    """Held-out images (last `hold` ids of the set): a detection within `tol` px (12 px/space) of a head in truth is right;
    one on a head not in truth (a neighbour) is ignored; else extra. Kind and size accuracy on the right ones."""
    res = {}
    for k, net in nets.items():
        folder = Path(sets[k])
        ids = sorted(p.stem for p in (folder / "labels").glob("*.json"))[-hold:]
        tp = fp = fn = nt = ks = ss = 0
        for i in ids:
            img = cv2.imread(str(folder / "images" / f"{i}.png"), cv2.IMREAD_GRAYSCALE)
            heads = data.heads_of(json.loads((folder / "labels" / f"{i}.json").read_text()))
            dets = [d for d in detect(net, data.to12(img), thr)]
            used = set()
            for x, y, sc, c in dets:
                d = np.hypot(heads[:, 0] - x, heads[:, 1] - y) if len(heads) else np.array([])
                d[list(used)] = 1e9 if len(used) else 0
                j = int(np.argmin(d)) if len(d) else -1
                if j >= 0 and d[j] <= tol:
                    used.add(j)
                    if heads[j, 5] > 0:
                        tp += 1
                        ks += (int(heads[j, 4]) % 3) == c % 3
                        ss += (int(heads[j, 4]) >= 3) == (c >= 3)
                else:
                    fp += 1
            ins = heads[:, 5] > 0 if len(heads) else np.array([], bool)
            nt += int(ins.sum())
            fn += int(ins.sum()) - sum(1 for j in used if heads[j, 5] > 0)
        p, r = tp / max(tp + fp, 1), tp / max(nt, 1)
        res[k] = {"images": len(ids), "truth": nt, "precision": round(p, 4), "recall": round(r, 4), "f1": round(2 * p * r / max(p + r, 1e-9), 4),
                  "small_acc": round(ss / max(tp, 1), 4), "kind_acc": round(ks / max(tp, 1), 4)}
    return res


def draw(cid, dets, out, thr=0.4, zoom=1.0):
    img = cv2.imread(str(CROPS / f"{cid}.png"), cv2.IMREAD_COLOR)
    big = cv2.resize(img, None, fx=1.5, fy=1.5, interpolation=cv2.INTER_CUBIC)
    for si, pl, sm, k, sc, x, y in dets:
        if sc < thr:
            continue
        col = COL[KINDS[k]]
        p = (int(x * 1.5), int(y * 1.5))
        cv2.circle(big, p, 7 if sm else 14, col, 2)
        if sm:
            cv2.circle(big, p, 2, col, -1)
    cv2.imwrite(str(out), big)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", nargs="+", required=True)
    ap.add_argument("--sets", nargs="+", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--draw", nargs="*", default=[])
    ap.add_argument("--n-draw", type=int, default=5)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    nets = {s.split("=")[0]: load_net(s.split("=", 1)[1]) for s in a.models}
    sets = dict(s.split("=", 1) for s in a.sets)
    res, notes, per_crop, cache, crops = real_eval(nets)
    syn = synth_eval(nets, sets)
    (out / "results.json").write_text(json.dumps({"real_val": res, "notes": notes, "synthetic_heldout": syn, "per_crop": per_crop}, indent=1))
    print(json.dumps({"real_val": res, "notes": notes, "synthetic_heldout": syn}, indent=1))
    ids = a.draw or [r["id"] for r in crops[:: max(1, len(crops) // a.n_draw)][: a.n_draw]]
    for k in nets:
        for cid in ids:
            draw(cid, cache[(k, cid)], out / f"{k}__{cid}.png")
    print("max GPU GB", torch.cuda.max_memory_allocated() / 2**30)


if __name__ == "__main__":
    main()
