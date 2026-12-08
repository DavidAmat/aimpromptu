"""Profile of layer 1 per page (task 3.1.4.6): where the time goes for "segmenter + D2 + decode + place filter" and for the 07 reader.

    cd aitu-backend && PYTHONPATH=ocr:src CUDA_VISIBLE_DEVICES=0 taskset -c 16-31 .venv/bin/python -m lab.train.speed.profile STAGE [STAGE ...]
        [--out /mnt/ssd2/aimpromptu/ocr/runs/phase3.1/speed] [--threads 4] [--n-pages 10] [--cool 78] [--exact-batches] [--b07-pages 5]

Stages (each writes <out>/<stage>.json; ``report`` joins them into profile.json and summary.md):
  b07     the 07 reader (aitu_backend.omr) on 5 val pages: stage seconds from the cache (all 364 cached pages and the val pages
          chosen here) and a fresh run on the GPU and on the CPU (4 threads)
  parts   per page: render, segmenter, crop cut (as ``crop()`` is called, and with the PDF opened once), 24 -> 12 px resize
  gpu     D2 on the GPU: per-crop vs batched, fp32 / tf32 / bf16 / fp16, channels_last, BN folded, torch.compile; peak memory;
          agreement of the heatmaps and of the decoded objects with strict fp32
  decode  ``dets.decode`` per page, the y filter and place code (``heads.eval.layout`` + ``net_heads``) per crop
  cpu     D2 on the CPU (threads): PyTorch fp32 per crop and batched, BN folded, bf16, ONNX Runtime (exports d2.onnx if missing)
  report  profile.json + summary.md

The pages: 10 val pages (splits-3.1.csv, never test), one per PDF, drawn with a fixed seed among those cached by the 07 reader.
The crops: every compás of every línea of the page (segmenter boxes, 1 staff space margin), drawn at 24 px per staff space
like the dataset and resized to 12 (INTER_AREA).
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
import os
import random
import statistics as st
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import torch

from aitu_ocr.pdfs import DATASET, all_pdfs, pdf_id
from aitu_ocr.segment import SEGMENTS, crop_box, load_page
from lab.train.dense import dets
from lab.train.dense.model import CH, DenseNet
from lab.train.heads import eval as heval

OCR = Path(__file__).resolve().parents[3]
OUT = Path("/mnt/ssd2/aimpromptu/ocr/runs/phase3.1/speed")
WEIGHTS = Path("/mnt/ssd2/aimpromptu/ocr/models/e05b/D2/last.pt")
ONNX = WEIGHTS.parent / "d2.onnx"
CACHE07 = Path("/mnt/ssd2/aimpromptu/ocr/runs/_cache/baseline07")
T = time.perf_counter
KEYS = ("heads", "hoff", "stem", "beam", "clutter", "tip", "tip_off", "left", "right", "flag", "sign", "dot", "tuplet", "finger", "obj_off", "obj_size")


# ------------------------------------------------------------------ helpers

def temp() -> float:
    best = 0.0
    for f in glob.glob("/sys/class/hwmon/hwmon*/temp*_input"):
        try:
            if "coretemp" in Path(f).parent.joinpath("name").read_text():
                best = max(best, int(Path(f).read_text()) / 1000)
        except OSError:
            pass
    return best


def cool(limit=88.0):
    while temp() > limit:
        print(f"  temperature {temp():.0f} C: waiting", flush=True)
        time.sleep(10)


def med(v):
    return round(st.median(v), 4) if v else None


def summ(v):
    return {"median": med(v), "max": round(max(v), 4) if v else None, "mean": round(st.mean(v), 4) if v else None}


_PDFS: dict[str, Path] = {}


def pdf_file(pid: str) -> Path:
    if not _PDFS:
        for p in all_pdfs():
            _PDFS[pdf_id(p)] = p
    return _PDFS[pid]


def val_pages(n=10, seed=0):
    sp = {r["crop"]: r["split"] for r in csv.DictReader(open(DATASET / "samples/splits-3.1.csv"))}
    pages = set()
    for line in open(DATASET / "samples/crops.jsonl"):
        r = json.loads(line)
        if sp.get(r["id"]) == "val":
            pages.add((r["pdf_id"], r["page"]))
    ok = sorted(p for p in pages if (CACHE07 / p[0] / f"p{p[1]}.json").is_file() and (SEGMENTS / p[0] / f"p{p[1]:04d}.json").is_file())
    by = {}
    for p, n_ in ok:
        by.setdefault(p, []).append(n_)
    rng = random.Random(seed)
    pdfs = sorted(by)
    rng.shuffle(pdfs)
    return [(p, rng.choice(by[p])) for p in pdfs[:n]]


def render_crop(page, seg, linea, compas, space_px):
    import pymupdf

    box = crop_box(seg, linea, compas, 1.0)
    z = space_px / seg.space
    pix = page.get_pixmap(matrix=pymupdf.Matrix(z, z), clip=pymupdf.Rect(*box), colorspace=pymupdf.csGRAY, alpha=False)
    img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.stride)[:, : pix.width].copy()
    return img, box


def page_crops(pid, n):
    """Every compás crop of a page at 12 px per space (24 rendered, then resized) plus its crop row for ``layout``."""
    import pymupdf

    seg = load_page(pid, n)
    doc = pymupdf.open(str(pdf_file(pid)))
    page = doc[n - 1]
    out = []
    for ln in seg.lineas:
        for c in ln.compases:
            img24, box = render_crop(page, seg, ln.index, c.index, 24.0)
            out.append({"img": heval.data.to12(img24), "shape24": img24.shape, "row": {"pdf_id": pid, "page": n, "linea": ln.index, "compases": [c.index], "box_pt": list(box)},
                        "n_own": len([p for p in ln.pentagramas if p.role != "extra"]) or len(ln.pentagramas)})
    return seg, out


class Sync:
    def __init__(self, dev):
        self.dev = dev

    def __call__(self):
        if self.dev == "cuda":
            torch.cuda.synchronize()
        return T()


# ------------------------------------------------------------------ the net on a batch

def fold_bn(net):
    """Fold every BatchNorm2d into the Conv2d before it (eval mode); returns the same net."""
    from torch.nn.utils.fusion import fuse_conv_bn_eval

    def walk(m):
        names = list(m._modules)
        for i, k in enumerate(names):
            ch = m._modules[k]
            if isinstance(ch, torch.nn.BatchNorm2d) and i > 0 and isinstance(m._modules[names[i - 1]], torch.nn.Conv2d):
                m._modules[names[i - 1]] = fuse_conv_bn_eval(m._modules[names[i - 1]], ch)
                m._modules[k] = torch.nn.Identity()
            else:
                walk(ch)

    walk(net)
    return net


def load(dev, strict_fp32=False):
    net = DenseNet().to(dev)
    net.load_state_dict(torch.load(WEIGHTS, map_location=dev))
    return net.eval()


def buckets(shapes, b):
    """Group crop indices by padded shape (multiples of ``b``); b=0: one single batch of the max shape, b=1: one crop per batch."""
    if b == 1:
        return [([i], -(-h // 16) * 16, -(-w // 16) * 16) for i, (h, w) in enumerate(shapes)]
    if b == 0:
        H, W = max(-(-h // 16) * 16 for h, w in shapes), max(-(-w // 16) * 16 for h, w in shapes)
        return [(list(range(len(shapes))), H, W)]
    g = {}
    for i, (h, w) in enumerate(shapes):
        g.setdefault((-(-h // b) * b, -(-w // b) * b), []).append(i)
    return [(ix, H, W) for (H, W), ix in sorted(g.items())]


def activations(y1, y2):
    """The maps of ``dets.infer`` for a whole batch, as numpy (B, C, h, w): sigmoid / softmax like infer."""
    y1, y2 = y1.float(), y2.float()
    g = lambda k: slice(CH[k][0], CH[k][0] + CH[k][1])  # noqa: E731
    sg = torch.sigmoid
    m = {"heads": sg(y1[:, :6]), "hoff": sg(y1[:, 6:8]), "stem": sg(y2[:, g("stem")]), "beam": sg(y2[:, g("beam")]), "clutter": sg(y2[:, g("clutter")]),
         "tip": sg(y2[:, g("tip")]), "tip_off": sg(y2[:, g("tip_off")]), "left": torch.softmax(y2[:, g("left")], 1), "right": torch.softmax(y2[:, g("right")], 1),
         "flag": torch.softmax(y2[:, g("flag")], 1), "sign": sg(y2[:, g("sign")]), "dot": sg(y2[:, g("dot")]), "tuplet": sg(y2[:, g("tuplet")]),
         "finger": sg(y2[:, g("finger")]), "obj_off": sg(y2[:, g("obj_off")]), "obj_size": y2[:, g("obj_size")]}
    return m


def split_maps(m_cpu, i, h, w):
    """Maps of crop i of a batch, cut to the crop's own padded size (multiples of 16) like ``infer`` and in its layout."""
    hc, wc = (-(-h // 16) * 16) // 4, (-(-w // 16) * 16) // 4
    out = {}
    for k, v in m_cpu.items():
        a = v[i, :, :hc, :wc]
        out[k] = a[0] if k in ("stem", "beam", "clutter", "tip", "dot", "tuplet", "finger") else a
    out["shape"] = (h, w)
    return out


class Runner:
    """D2 on one device with one setting: dtype in fp32 / tf32 / bf16 / fp16 / half, channels_last, folded BN, compiled."""

    def __init__(self, dev, dtype="bf16", cl=False, fold=False, compile_=False):
        self.dev, self.dtype, self.cl, self.fold, self.compile_ = dev, dtype, cl, fold, compile_
        self.net = load(dev)
        if fold:
            fold_bn(self.net)
        if dtype == "half":
            self.net.half()
        if cl:
            self.net.to(memory_format=torch.channels_last)
        self.fwd = torch.compile(self.net, dynamic=True) if compile_ else self.net
        torch.backends.cudnn.allow_tf32 = dtype != "fp32"
        torch.backends.cuda.matmul.allow_tf32 = dtype != "fp32"

    def forward(self, x):
        if self.dtype in ("bf16", "fp16"):
            with torch.autocast(self.dev, dtype=torch.bfloat16 if self.dtype == "bf16" else torch.float16, enabled=True):
                return self.fwd(x)
        return self.fwd(x)

    @torch.no_grad()
    def run(self, imgs, mode=64, want_maps=True):
        """imgs: list of 12 px uint8 images. Returns (maps list or None, seconds by part)."""
        sync = Sync(self.dev)
        shapes = [im.shape for im in imgs]
        t_pre = t_net = t_post = 0.0
        res = [None] * len(imgs)
        for ix, H, W in buckets(shapes, mode):
            t0 = sync()
            stack = np.full((len(ix), H, W), 255, np.uint8)
            for j, i in enumerate(ix):
                h, w = shapes[i]
                stack[j, :h, :w] = imgs[i]
            x = torch.from_numpy(stack)[:, None].to(self.dev).float().div_(255)
            if self.dtype == "half":
                x = x.half()
            if self.cl:
                x = x.contiguous(memory_format=torch.channels_last)
            t1 = sync()
            y1, y2 = self.forward(x)
            t2 = sync()
            m = activations(y1, y2)
            m = {k: v.contiguous().cpu().numpy() for k, v in m.items()}
            t3 = T()
            if want_maps:
                for j, i in enumerate(ix):
                    res[i] = split_maps(m, j, *shapes[i])
            t_pre += t1 - t0
            t_net += t2 - t1
            t_post += t3 - t2
        return res, {"prep": t_pre, "net": t_net, "post": t_post}


# ------------------------------------------------------------------ agreement

INNER = 8  # cells (4 px each at 12 px/space: 32 px, 2.7 staff spaces) away from the crop border


def match_heads(da, db):
    """Heads of da with no head of db of the same class and size within 3 px (24 px/space coordinates)."""
    used, unm = set(), 0
    for h in da:
        hit = None
        for j, g in enumerate(db):
            if j not in used and g["cls"] == h["cls"] and g["small"] == h["small"] and abs(g["c"][0] - h["c"][0]) <= 3 and abs(g["c"][1] - h["c"][1]) <= 3:
                hit = j
                break
        if hit is None:
            unm += 1
        else:
            used.add(hit)
    return unm


def agree(ref, got, ref_dec=None):
    """Max abs diff of the maps (all cells, and cells at least INNER cells from the crop border), and agreement of the decoded objects
    per crop: same number of heads, heads of one side with no match in the other (within 3 px of the 24 px crop), same count of every kind."""
    mx = {k: 0.0 for k in KEYS}
    mxi = {k: 0.0 for k in KEYS}
    heads_eq = all_eq = 0
    unm_ref = unm_got = n_ref = n_got = 0
    kind_diff = {}
    ks = ("heads", "stems", "beams", "signs", "dots", "digits", "clutter")
    for n_, (a, b) in enumerate(zip(ref, got)):
        for k in KEYS:
            d = np.abs(a[k] - b[k])
            mx[k] = max(mx[k], float(d.max()))
            h, w = d.shape[-2:]
            inner = d[..., INNER:h - INNER, INNER:w - INNER]
            if inner.size:
                mxi[k] = max(mxi[k], float(inner.max()))
        da, db = (ref_dec[n_] if ref_dec else dets.decode(a)), dets.decode(b)
        heads_eq += len(da["heads"]) == len(db["heads"])
        all_eq += all(len(da[k]) == len(db[k]) for k in ks)
        for k in ks:
            kind_diff[k] = kind_diff.get(k, 0) + int(len(da[k]) != len(db[k]))
        n_ref += len(da["heads"])
        n_got += len(db["heads"])
        unm_ref += match_heads(da["heads"], db["heads"])
        unm_got += match_heads(db["heads"], da["heads"])
    prob = lambda m: round(max(v for k, v in m.items() if k != "obj_size"), 5)  # noqa: E731
    return {"max_abs_diff_by_map": {k: round(v, 5) for k, v in mx.items()}, "max_abs_diff_prob": prob(mx), "max_abs_diff_obj_size": round(mx["obj_size"], 5),
            "max_abs_diff_inner_by_map": {k: round(v, 5) for k, v in mxi.items()}, "max_abs_diff_inner_prob": prob(mxi),
            "crops": len(ref), "crops_same_head_count": heads_eq, "crops_same_counts_all_kinds": all_eq, "crops_diff_count_by_kind": kind_diff,
            "heads_ref": n_ref, "heads_got": n_got, "heads_ref_unmatched": unm_ref, "heads_got_unmatched": unm_got}


def merge_agree(rows):
    out = {"max_abs_diff_by_map": {k: max(r["max_abs_diff_by_map"][k] for r in rows) for k in KEYS},
           "max_abs_diff_inner_by_map": {k: max(r["max_abs_diff_inner_by_map"][k] for r in rows) for k in KEYS},
           "max_abs_diff_prob": max(r["max_abs_diff_prob"] for r in rows), "max_abs_diff_inner_prob": max(r["max_abs_diff_inner_prob"] for r in rows),
           "max_abs_diff_obj_size": max(r["max_abs_diff_obj_size"] for r in rows)}
    for k in ("crops", "crops_same_head_count", "crops_same_counts_all_kinds", "heads_ref", "heads_got", "heads_ref_unmatched", "heads_got_unmatched"):
        out[k] = sum(r[k] for r in rows)
    out["crops_diff_count_by_kind"] = {k: sum(r["crops_diff_count_by_kind"][k] for r in rows) for k in rows[0]["crops_diff_count_by_kind"]}
    return out


# ------------------------------------------------------------------ stages

def stage_parts(args):
    pages = val_pages(args.n_pages)
    import pymupdf

    from aitu_ocr.pdfs import pdf_path  # noqa: F401
    from aitu_ocr.segment import crop
    from aitu_ocr.segment.page import segment_image
    from aitu_ocr.segment.render import page_image

    rows = []
    for pid, n in pages:
        cool()
        path = pdf_file(pid)
        r = {"pdf": pid, "page": n}
        t0 = T()
        img = page_image(str(path), n - 1)
        r["render_page_s"] = T() - t0  # the page drawn for the segmenter (1 500 px wide probe, or at 12 px/space)
        t0 = T()
        seg, _ = segment_image(img, pid, n)
        r["segment_only_s"] = T() - t0
        r["segment_total_s"] = r["render_page_s"] + r["segment_only_s"]
        r["status"] = seg.status
        r["segmenter_space_px"] = float(img.space_px) if img.space_px else None
        seg = load_page(pid, n)
        r["n_lineas"] = len(seg.lineas)
        crops = [(ln.index, c.index) for ln in seg.lineas for c in ln.compases]
        r["n_crops"] = len(crops)
        t0 = T()
        for li, ci in crops:  # as the public ``crop()`` is called: opens the PDF each time (the path is given, not looked up)
            crop(seg, li, ci, 1.0, 24.0, pdf=path)
        r["crop_api_24px_s"] = T() - t0
        t0 = T()
        doc = pymupdf.open(str(path))
        pg = doc[n - 1]
        r["open_pdf_s"] = T() - t0
        t0 = T()
        imgs = [render_crop(pg, seg, li, ci, 24.0)[0] for li, ci in crops]
        r["crop_open_once_24px_s"] = T() - t0
        t0 = T()
        for li, ci in crops:
            render_crop(pg, seg, li, ci, 12.0)
        r["crop_open_once_12px_s"] = T() - t0
        t0 = T()
        for im in imgs:
            heval.data.to12(im)
        r["resize_24_to_12_s"] = T() - t0
        for sp_px in (24.0, 12.0):  # the page drawn once at that scale and the crops sliced from the array (no per-crop PDF render)
            t0 = T()
            z = sp_px / seg.space
            pix = pg.get_pixmap(matrix=pymupdf.Matrix(z, z), colorspace=pymupdf.csGRAY, alpha=False)
            arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.stride)[:, : pix.width]
            t_r = T() - t0
            t0 = T()
            for li, ci in crops:
                bx = crop_box(seg, li, ci, 1.0)
                x0, y0, x1, y1 = (int(round(v * z)) for v in bx)
                arr[y0:y1, x0:x1].copy()
            r[f"page_once_{int(sp_px)}px_render_s"] = t_r
            r[f"page_once_{int(sp_px)}px_slice_s"] = T() - t0
        r["crop_px_mean"] = float(np.mean([im.shape[0] * im.shape[1] / 4 for im in imgs])) if imgs else 0
        # the cost of loading the stored page JSON (what load_page does when the page was segmented before)
        t0 = T()
        load_page(pid, n)
        r["load_segment_json_s"] = T() - t0
        rows.append(r)
        print(pid, n, {k: round(v, 3) for k, v in r.items() if isinstance(v, float)}, flush=True)
    save(args, "parts", {"pages": rows, "temp_c": temp()})


def save(args, name, obj):
    Path(args.out).mkdir(parents=True, exist_ok=True)
    (Path(args.out) / f"{name}.json").write_text(json.dumps(obj, indent=1) + "\n")


def all_crops(args):
    pages = val_pages(args.n_pages)
    data = []
    for pid, n in pages:
        seg, cr = page_crops(pid, n)
        data.append({"pdf": pid, "page": n, "seg": seg, "crops": cr})
    return data


def stage_gpu(args):
    assert torch.cuda.is_available()
    dev = "cuda"
    data = all_crops(args)
    print("crops per page", [len(d["crops"]) for d in data], flush=True)
    imgs = [[c["img"] for c in d["crops"]] for d in data]
    # strict fp32 reference, one crop at a time
    ref = Runner(dev, "fp32")
    ref_maps = [ref.run(im, mode=1)[0] for im in imgs]
    del ref
    today = Runner(dev, "bf16")  # what dets.infer computes (bf16 autocast, one crop at a time)
    today_maps = [today.run(im, mode=1)[0] for im in imgs]
    del today
    # today's code: dets.infer (bf16 autocast, one crop at a time, as in the repo)
    net = dets.load_net(WEIGHTS, dev)
    for im in imgs[0][:3]:
        dets.infer(net, im)
    infer_rows = []
    for pi, im in enumerate(imgs):
        reps = []
        for _ in range(3):
            torch.cuda.synchronize()
            t0 = T()
            for x in im:
                dets.infer(net, x)
            torch.cuda.synchronize()
            reps.append(T() - t0)
        infer_rows.append(med(reps))
    del net
    results = []
    variants = []
    variants += [("fp32", False, False, False)]  # (strict fp32 with channels_last is 40x slower: not measured further)
    for dtype in ("tf32", "bf16", "fp16", "half"):
        variants += [(dtype, False, False, False), (dtype, True, False, False), (dtype, True, True, False)]
    variants += [("bf16", True, True, True), ("fp16", True, True, True)]
    modes = (1, 64, 0)
    if args.exact_batches:  # only crops of the same padded shape in a batch (multiples of 16): no change of the padding, outputs as per crop
        variants = [("bf16", False, False, False), ("fp16", True, True, False), ("half", True, True, False)]
        modes = (16,)
    ref_dec = [[dets.decode(m) for m in maps] for maps in ref_maps]
    today_dec = [[dets.decode(m) for m in maps] for maps in today_maps]
    for dtype, cl, fold, comp in variants:
        for mode in modes:
            if comp and mode != 64:
                continue
            tag = f"{dtype}{'+cl' if cl else ''}{'+fold' if fold else ''}{'+compile' if comp else ''}"
            name = f"{tag}|{'single' if mode == 1 else 'one batch' if mode == 0 else f'bucket{mode}'}"
            try:
                t_c = T()
                r = Runner(dev, dtype, cl, fold, comp)
                r.run(imgs[0][:4], mode)  # warm-up (the compile happens here)
                for im in imgs[:3]:
                    r.run(im, mode, want_maps=False)
                t_setup = T() - t_c
            except Exception as e:  # noqa: BLE001
                results.append({"variant": name, "error": repr(e)[:300]})
                print(name, "failed", repr(e)[:200], flush=True)
                continue
            pages, peak, parts, agreement, agreement_today = [], 0, [], [], []
            torch.cuda.empty_cache()
            for pi, im in enumerate(imgs):
                reps = []
                torch.cuda.reset_peak_memory_stats()
                for k in range(3):
                    torch.cuda.synchronize()
                    t0 = T()
                    maps, pt = r.run(im, mode, want_maps=(k == 0))
                    torch.cuda.synchronize()
                    reps.append((T() - t0, pt))
                    if k == 0:
                        first = maps
                peak = max(peak, torch.cuda.max_memory_allocated())
                best = sorted(reps, key=lambda x: x[0])[1]  # median of 3
                pages.append(best[0])
                parts.append(best[1])
                agreement.append(agree(ref_maps[pi], first, ref_dec[pi]))
                agreement_today.append(agree(today_maps[pi], first, today_dec[pi]))
            ag = merge_agree(agreement)
            ag_today = merge_agree(agreement_today)
            res = {"variant": name, "dtype": dtype, "channels_last": cl, "bn_folded": fold, "compile": comp, "batching": "single" if mode == 1 else "one batch" if mode == 0 else f"bucket{mode}",
                   "n_batches": [len(buckets([c.shape for c in im], mode)) for im in imgs],
                   "seconds_per_page": [round(p, 4) for p in pages], "page_median": med(pages), "page_max": round(max(pages), 4),
                   "parts_median": {k: med([p[k] for p in parts]) for k in ("prep", "net", "post")},
                   "peak_gpu_mb": round(peak / 2**20, 1), "setup_and_warmup_s": round(t_setup, 1), "agreement_vs_fp32": ag, "agreement_vs_today_bf16_single": ag_today}
            results.append(res)
            print(name, "median", res["page_median"], "max", res["page_max"], "peak MB", res["peak_gpu_mb"], "diff", ag["max_abs_diff_prob"], "inner", ag["max_abs_diff_inner_prob"], "heads same", ag["crops_same_head_count"], "/", ag["crops"], "unm", ag["heads_ref_unmatched"], ag["heads_got_unmatched"], flush=True)
            del r
            torch.cuda.empty_cache()
    if args.exact_batches:
        old = json.loads((Path(args.out) / "gpu.json").read_text())
        old["variants"] = [v for v in old["variants"] if v.get("batching") != "bucket16"] + results
        save(args, "gpu", old)
        return
    save(args, "gpu", {"pages": [{"pdf": d["pdf"], "page": d["page"], "n_crops": len(d["crops"])} for d in data], "infer_today_s": infer_rows, "variants": results,
                       "gpu": torch.cuda.get_device_name(), "torch": torch.__version__})


def decode_heads(m, thr=0.2):
    """The head part of ``dets.decode`` alone (what a layer 1 that only wants the noteheads needs): peaks of the head map and their offsets."""
    h, w = m["shape"]
    s_, c = m["heads"].max(0), m["heads"].argmax(0)
    out = []
    for yy, xx in dets.peaks(s_, thr):
        px, py = (xx + m["hoff"][0, yy, xx]) * dets.STRIDE, (yy + m["hoff"][1, yy, xx]) * dets.STRIDE
        if px < w + 8 and py < h + 8:
            out.append((px, py, float(s_[yy, xx]), int(c[yy, xx])))
    return out


def stage_decode(args):
    data = all_crops(args)
    r = Runner("cuda" if torch.cuda.is_available() else "cpu", "bf16")
    rows = []
    for d in data:
        imgs = [c["img"] for c in d["crops"]]
        maps, _ = r.run(imgs, 64)
        reps = []
        for _ in range(3):
            t0 = T()
            outs = [dets.decode(m) for m in maps]
            reps.append(T() - t0)
        # y filter + place: layout (reads the page JSON per crop) and net_heads
        t_lay, t_nh = [], []
        for _ in range(3):
            tl = tn = 0.0
            for c, m, o in zip(d["crops"], maps, outs):
                h24 = c["shape24"]
                t0 = T()
                own, foreign, xr = heval.layout(c["row"], h24, c["n_own"])
                tl += T() - t0
                dt = [(h["c"][0] * heval.data.SCALE, h["c"][1] * heval.data.SCALE, h["score"], ["head_filled", "head_hollow", "head_whole"].index(h["cls"]) + 3 * h["small"]) for h in o["heads"]]
                t0 = T()
                heval.net_heads(dt, own, xr, foreign=foreign)
                tn += T() - t0
            t_lay.append(tl)
            t_nh.append(tn)
        reps_h = []
        for _ in range(3):
            t0 = T()
            for m in maps:
                decode_heads(m)
            reps_h.append(T() - t0)
        t_heads_only = med(reps_h)
        n_obj = {k: sum(len(o[k]) for o in outs) for k in ("heads", "stems", "beams", "signs", "dots", "digits", "clutter")}
        rows.append({"pdf": d["pdf"], "page": d["page"], "n_crops": len(imgs), "decode_s": med(reps), "layout_s": med(t_lay), "net_heads_s": med(t_nh), "decode_heads_only_s": t_heads_only, "objects": n_obj})
        print(rows[-1], flush=True)
    import cProfile
    import io
    import pstats

    big = max(range(len(data)), key=lambda i: len(data[i]["crops"]))
    maps, _ = r.run([c["img"] for c in data[big]["crops"]], 64)
    pr = cProfile.Profile()
    pr.enable()
    for m in maps:
        dets.decode(m)
    pr.disable()
    buf = io.StringIO()
    pstats.Stats(pr, stream=buf).sort_stats("tottime").print_stats(8)
    save(args, "decode", {"pages": rows, "cprofile_decode_page": {"pdf": data[big]["pdf"], "page": data[big]["page"], "top_by_own_time": buf.getvalue().split("\n")[:24]}})


def export_onnx():
    if ONNX.is_file():
        return
    net = load("cpu")

    class W(torch.nn.Module):
        def __init__(self, n):
            super().__init__()
            self.n = n

        def forward(self, x):
            return self.n(x)

    x = torch.rand(2, 1, 192, 320)
    torch.onnx.export(W(net), (x,), str(ONNX), input_names=["x"], output_names=["y1", "y2"], dynamic_axes={"x": {0: "b", 2: "h", 3: "w"}, "y1": {0: "b", 2: "h4", 3: "w4"}, "y2": {0: "b", 2: "h4", 3: "w4"}},
                      opset_version=17, dynamo=False)
    print("exported", ONNX, ONNX.stat().st_size, flush=True)


class OrtRunner:
    def __init__(self, threads, path=None):
        import onnxruntime as ort

        so = ort.SessionOptions()
        so.intra_op_num_threads = threads
        so.inter_op_num_threads = 1
        so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        self.s = ort.InferenceSession(str(path or ONNX), so, providers=["CPUExecutionProvider"])

    def run(self, imgs, mode=64, want_maps=True, **_):
        shapes = [im.shape for im in imgs]
        res = [None] * len(imgs)
        tn = tp = 0.0
        for ix, H, W in buckets(shapes, mode):
            t0 = T()
            stack = np.full((len(ix), 1, H, W), 255, np.uint8)
            for j, i in enumerate(ix):
                h, w = shapes[i]
                stack[j, 0, :h, :w] = imgs[i]
            x = stack.astype(np.float32) / 255
            t1 = T()
            y1, y2 = self.s.run(None, {"x": x})
            t2 = T()
            m = activations(torch.from_numpy(y1), torch.from_numpy(y2))
            m = {k: v.numpy() for k, v in m.items()}
            t3 = T()
            if want_maps:
                for j, i in enumerate(ix):
                    res[i] = split_maps(m, j, *shapes[i])
            tp += t1 - t0 + t3 - t2
            tn += t2 - t1
        return res, {"prep": tp, "net": tn, "post": 0.0}


def stage_cpu(args):
    torch.set_num_threads(args.threads)
    export_onnx()
    data = all_crops(args)
    imgs = [[c["img"] for c in d["crops"]] for d in data]
    # outputs of the ONNX file against PyTorch on one crop, logits level
    net = load("cpu")
    x = torch.rand(1, 1, 192, 320)
    with torch.no_grad():
        a1, a2 = net(x)
    o = OrtRunner(args.threads)
    b1, b2 = o.s.run(None, {"x": x.numpy()})
    onnx_diff = float(max(np.abs(a1.numpy() - b1).max(), np.abs(a2.numpy() - b2).max()))
    ref_maps = None
    res = []

    class R2(Runner):
        pass

    configs = [("torch fp32 per crop", lambda: Runner("cpu", "fp32"), 1), ("torch fp32 bucket64", lambda: Runner("cpu", "fp32"), 64),
               ("torch fp32 +BN folded per crop", lambda: Runner("cpu", "fp32", fold=True), 1),
               ("onnxruntime per crop", lambda: OrtRunner(args.threads), 1), ("onnxruntime bucket64", lambda: OrtRunner(args.threads), 64)]
    for name, mk, mode in configs:
        cool()
        r = mk()
        r.run(imgs[0][:2], mode, want_maps=False)
        pages, parts, ag = [], [], []
        for pi, im in enumerate(imgs):
            cool(args.cool)  # the machine overheats: wait between pages
            t0 = T()
            maps, pt = r.run(im, mode, want_maps=True)
            pages.append(T() - t0)
            parts.append(pt)
            if name == "torch fp32 per crop":
                ref_maps = (ref_maps or []) + [maps]
            elif ref_maps is not None and pi < 3:
                ag.append(agree(ref_maps[pi], maps))
            print(" ", name, pi, round(pages[-1], 2), "s", f"{temp():.0f} C", flush=True)
        res.append({"variant": name, "seconds_per_page": [round(p, 3) for p in pages], "page_median": med(pages), "page_max": round(max(pages), 3),
                    "parts_median": {k: med([p[k] for p in parts]) for k in ("prep", "net", "post")}, "agreement_first_3_pages_vs_torch_fp32": merge_agree(ag) if ag else None})
        print(name, res[-1]["page_median"], res[-1]["page_max"], res[-1]["agreement_first_3_pages_vs_torch_fp32"], flush=True)
    save(args, "cpu", {"threads": args.threads, "onnx_vs_torch_max_abs_logit_diff": onnx_diff, "onnx_path": str(ONNX), "onnx_mb": round(ONNX.stat().st_size / 2**20, 2),
                       "onnxruntime": __import__("onnxruntime").__version__, "pages": [{"pdf": d["pdf"], "page": d["page"], "n_crops": len(d["crops"])} for d in data], "variants": res})


def stage_b07(args):
    # cached timings: all pages and the chosen val pages
    allr, val = {}, {}
    pages = val_pages(args.n_pages)
    vset = {(p, n) for p, n in pages}
    for f in glob.glob(str(CACHE07 / "*" / "p*.json")):
        try:
            d = json.loads(Path(f).read_text())
            s = d["seconds"]
        except Exception:  # noqa: BLE001
            continue
        for k, v in s.items():
            allr.setdefault(k, []).append(v)
        if (Path(f).parent.name, d["page"]) in vset:
            val[(Path(f).parent.name, d["page"])] = s
    out = {"cached_all_pages": {"n": len(allr["total"]), **{k: summ(v) for k, v in allr.items()}, "note": "device cpu, torch threads 4 (runner default); cores not pinned when run"},
           "cached_val_pages": [{"pdf": k[0], "page": k[1], **v} for k, v in val.items()]}
    from lab.ocrs import baseline07, baseline07_page

    fresh = {}
    for device in args.b07_devices.split(","):
        cool()
        torch.set_num_threads(args.threads)
        nets = baseline07._Models(baseline07.MODELS, device, args.threads)
        rows = []
        t0 = T()
        m = nets.get()
        out[f"load_models_{device}_s"] = round(T() - t0, 2)
        for pid, n in pages[: args.b07_pages]:
            folder = Path(args.out) / "b07_scratch" / pid
            space = baseline07_page.pdf_space(pdf_file(pid), folder)
            t0 = T()
            rec, _ = baseline07_page.read_page(pdf_file(pid), n, m, space, device=device)
            tot = T() - t0
            rows.append({"pdf": pid, "page": n, "wall_s": round(tot, 2), **rec["seconds"]})
            print(device, rows[-1], f"{temp():.0f} C", flush=True)
        fresh[device] = rows
    out["fresh"] = fresh
    save(args, "b07", out)


def stage_report(args):
    """profile.json (the stage files joined) and summary.md (the table: stage x device, median and max over the pages)."""
    o = Path(args.out)
    prof = {}
    for n in ("b07", "parts", "gpu", "decode", "cpu"):
        f = o / f"{n}.json"
        if f.is_file():
            prof[n] = json.loads(f.read_text())
    (o / "profile.json").write_text(json.dumps(prof, indent=1) + "\n")
    parts, dec, gpu, cpu, b07 = (prof.get(k) for k in ("parts", "decode", "gpu", "cpu", "b07"))
    L = []
    fmt = lambda v: "-" if v is None else f"{v:.3f}"  # noqa: E731
    row = lambda name, g, c, note="": L.append(f"| {name} | {fmt(st.median(g)) if g else '-'} / {fmt(max(g)) if g else '-'} | {fmt(st.median(c)) if c else '-'} / {fmt(max(c)) if c else '-'} | {note} |")  # noqa: E731
    pg = parts["pages"]
    n = len(pg)
    col = lambda rows, k: [r[k] for r in rows]  # noqa: E731
    L += ["# Layer 1 speed profile (3.1.4.6)", "", f"{n} val pages ({', '.join(p['pdf'] + ' p' + str(p['page']) for p in pg)}); crops per page {col(pg, 'n_crops')} (every compas of the page, 1 space margin).",
          "CPU stages ran on cores 16-31, 4 threads. Seconds per page, median / max over the pages.", ""]
    if gpu and cpu and dec:
        gbest = min((v for v in gpu["variants"] if "error" not in v and v["dtype"] == "half" and v["channels_last"] and v["bn_folded"] and v["batching"] == "bucket64"), key=lambda v: v["page_median"])
        gtoday = gpu["infer_today_s"]
        cbest = min(cpu["variants"], key=lambda v: v["page_median"])
        ctorch = next(v for v in cpu["variants"] if v["variant"] == "torch fp32 per crop")
        seg_render, seg_only = col(pg, "render_page_s"), col(pg, "segment_only_s")
        crop_api = col(pg, "crop_api_24px_s")
        crop_once = [a + b for a, b in zip(col(pg, "page_once_24px_render_s"), col(pg, "page_once_24px_slice_s"))]
        resize = col(pg, "resize_24_to_12_s")
        d_full, d_heads = col(dec["pages"], "decode_s"), col(dec["pages"], "decode_heads_only_s")
        place = [a + b for a, b in zip(col(dec["pages"], "layout_s"), col(dec["pages"], "net_heads_s"))]
        g_d2, c_d2, c_torch = gbest["seconds_per_page"], cbest["seconds_per_page"], ctorch["seconds_per_page"]
        L += ["| stage | GPU (RTX 4090) | CPU (4 threads) | note |", "|---|---|---|---|"]
        row("page render (the segmenter's own)", seg_render, seg_render, "CPU in both columns")
        row("segmenter (without render)", seg_only, seg_only, "CPU in both columns")
        row("crop cut, page drawn once at 24 px/space + slices", crop_once, crop_once, "alternative: reuse the segmenter's grey page (about 10-13 px/space), free")
        row("crop cut as `crop()` is called (PDF render per crop)", crop_api, crop_api, "not used in the totals; dominated by scans (re-decodes the page image per crop)")
        row("24 -> 12 px resize", resize, resize, "")
        row(f"D2 net, today's `dets.infer` per crop (bf16 autocast)", gtoday, None, "includes the maps to numpy")
        row(f"D2 net, best GPU = {gbest['variant']}", g_d2, None, f"net {fmt(gbest['parts_median']['net'])} s, activations + copy back {fmt(gbest['parts_median']['post'])} s")
        row(f"D2 net, torch fp32 per crop", None, c_torch, "")
        row(f"D2 net, best CPU = {cbest['variant']}", None, c_d2, "")
        row("decode (`dets.decode`, every object kind)", d_full, d_full, "CPU; max_pool2d on tiny maps dominates")
        row("decode, heads only", d_heads, d_heads, "stand-in for a layer 1 that wants only noteheads")
        row("y filter + place (`layout` + `net_heads`)", place, place, "stand-ins from heads/eval.py")
        L.append("| assembly (notes, chords, beams) | not built | not built | |")
        base = [a + b + c + d + e for a, b, c, d, e in zip(seg_render, seg_only, crop_once, resize, place)]
        for label, d2g, d2c, dec_ in (("with full decode", g_d2, c_d2, d_full), ("with heads-only decode", g_d2, c_d2, d_heads)):
            tg = [b + x + y for b, x, y in zip(base, d2g, dec_)]
            tc = [b + x + y for b, x, y in zip(base, d2c, dec_)]
            row(f"**TOTAL layer 1 per page, {label}** (without assembly)", tg, tc, "page render + segmenter + crop once + resize + D2 + decode + place")
        L.append("")
        L += ["## D2 on the GPU: variants (median of the page medians; peak GPU memory = torch max_memory_allocated)", "",
              "| variant | s/page median | max | net s | prep s | acts+copy s | peak MB | heads: crops same count / unmatched ref->var, var->ref (of ref heads) vs fp32 | max abs diff of the maps (any / 8+ cells from the border) vs fp32 | vs today's bf16 per crop |", "|---|---|---|---|---|---|---|---|---|---|"]
        for v in gpu["variants"]:
            if "error" in v:
                L.append(f"| {v['variant']} | failed: {v['error']} |")
                continue
            a, t = v["agreement_vs_fp32"], v["agreement_vs_today_bf16_single"]
            L.append(f"| {v['variant']} | {v['page_median']:.4f} | {v['page_max']:.4f} | {v['parts_median']['net']:.4f} | {v['parts_median']['prep']:.4f} | {v['parts_median']['post']:.4f} | {v['peak_gpu_mb']:.0f} | "
                     f"{a['crops_same_head_count']}/{a['crops']}, {a['heads_ref_unmatched']}, {a['heads_got_unmatched']} of {a['heads_ref']} | {a['max_abs_diff_prob']:.3f} / {a['max_abs_diff_inner_prob']:.3f} | "
                     f"{t['crops_same_head_count']}/{t['crops']}, {t['heads_ref_unmatched']}, {t['heads_got_unmatched']}; diff {t['max_abs_diff_prob']:.3f} |")
        L += ["", "## D2 on the CPU", "", f"onnxruntime {cpu['onnxruntime']}; ONNX vs PyTorch logits max abs diff {cpu['onnx_vs_torch_max_abs_logit_diff']:.2e}; file {cpu['onnx_path']} ({cpu['onnx_mb']} MB).", "",
              "| variant | s/page median | max | net s | agreement vs torch fp32 per crop (first 3 pages): heads same count crops, unmatched ref->var, var->ref, max abs diff |", "|---|---|---|---|---|"]
        for v in cpu["variants"]:
            a = v["agreement_first_3_pages_vs_torch_fp32"]
            ag = "reference" if a is None else f"{a['crops_same_head_count']}/{a['crops']}, {a['heads_ref_unmatched']}, {a['heads_got_unmatched']} of {a['heads_ref']}; {a['max_abs_diff_prob']:.4f}"
            L.append(f"| {v['variant']} | {v['page_median']:.3f} | {v['page_max']:.3f} | {v['parts_median']['net']:.3f} | {ag} |")
    if b07:
        L += ["", "## The 07 reader (aitu_backend.omr), seconds per page", ""]
        c = b07["cached_all_pages"]
        L += [f"Cached records ({c['n']} pages, CPU, 4 threads): " + "; ".join(f"{k} {c[k]['median']} / {c[k]['max']}" for k in ("total", "render", "lines", "network", "symbols", "notes")) + " (median / max).", ""]
        L += ["| device | page | total | render | lines | network | symbols | notes |", "|---|---|---|---|---|---|---|---|"]
        for dev, rows in b07["fresh"].items():
            for r in rows:
                L.append(f"| {dev} | {r['pdf']} p{r['page']} | {r['total']:.1f} | {r['render']:.2f} | {r['lines']:.2f} | {r['network']:.2f} | {r['symbols']:.2f} | {r['notes']:.2f} |")
    L += ["", "## Caveats", "",
          "- Timings are medians of 3 repetitions per page (GPU) or one pass (CPU, 4 threads, with a wait for the package temperature to fall below `--cool` before each page; the machine reaches 85-100 C).",
          "- The `bucket16` GPU rows (batches of crops with the same padded shape only) were measured in a later separate run while another job was using the GPU and the CPU: their seconds are not comparable, their agreement is.",
          "- Peak GPU memory is `torch.cuda.max_memory_allocated` (weights, inputs, activations); the CUDA context and the cuDNN workspaces are not in it.",
          "- Batched (padded) outputs differ from per-crop outputs because the padded border changes the context of the cells near the crop edge (receptive field about 150 px of the 12 px/space input); the agreement columns count what that does to the decoded heads.",
          "- Crops are every compas (segmenter box, 1 staff space margin), drawn at 24 px/space and resized to 12; whole-linea crops were not measured."]
    (o / "summary.md").write_text("\n".join(L) + "\n")
    print("wrote", o / "profile.json", o / "summary.md")


STAGES = {"b07": stage_b07, "parts": stage_parts, "gpu": stage_gpu, "decode": stage_decode, "cpu": stage_cpu, "report": stage_report}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stages", nargs="+", choices=list(STAGES))
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--cool", type=float, default=78.0, help="cpu stage: wait for this temperature (C) before each page")
    ap.add_argument("--exact-batches", action="store_true", help="gpu stage: only the bucket16 variants, appended to gpu.json")
    ap.add_argument("--n-pages", type=int, default=10)
    ap.add_argument("--b07-pages", type=int, default=5)
    ap.add_argument("--b07-devices", default="cuda,cpu")
    args = ap.parse_args()
    torch.set_num_threads(args.threads)
    cv2.setNumThreads(1)
    for s in args.stages:
        print("== stage", s, f"{temp():.0f} C", flush=True)
        STAGES[s](args)


if __name__ == "__main__":
    main()
