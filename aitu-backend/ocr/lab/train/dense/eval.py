"""Measure the dense net (e05): held-out synthetic images, real val crops (heads as e01/e02; weak checks of stems, beams, digits),
dets JSON per val crop and drawings. Only the val split of the real crops is read (never test).

    cd aitu-backend && PYTHONPATH=ocr CUDA_VISIBLE_DEVICES=0 .venv/bin/python -m lab.train.dense.eval --model /mnt/ssd2/aimpromptu/ocr/models/e05/D1/last.pt \\
        --set /mnt/ssd2/aimpromptu/ocr/synth/set-e01-damaged --out /mnt/ssd2/aimpromptu/ocr/runs/phase4/e05
"""
from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

import cv2
import numpy as np
import torch

from aitu_ocr.annotation import parse, resolve
from aitu_ocr.annotation.places import placed_heads

from ..align.align import align, truth_heads
from ..heads import data as hd
from ..heads.eval import CROPS, SAMPLES, Tally, layout, net_heads, val_crops
from . import data
from .dets import decode, infer, load_net
from .train import HOLD

SP = 24.0


# ------------------------------------------------------------------ synthetic

def match(gt, dt, tol):
    """Greedy nearest matching of points; returns list of (gt index, det index)."""
    pairs, used = [], set()
    if not len(gt) or not len(dt):
        return pairs
    D = np.hypot(gt[:, None, 0] - dt[None, :, 0], gt[:, None, 1] - dt[None, :, 1])
    order = np.dstack(np.unravel_index(np.argsort(D, axis=None), D.shape))[0]
    ug = set()
    for i, j in order:
        if D[i, j] > tol:
            break
        if i in ug or j in used:
            continue
        ug.add(i)
        used.add(j)
        pairs.append((int(i), int(j)))
    return pairs


def synth_eval(net, folder, hold=HOLD):
    folder = Path(folder)
    ids = sorted(p.stem for p in (folder / "labels").glob("*.json"))[-hold:]
    R = defaultdict(lambda: Counter())
    cnt = Counter()
    pix = Counter()
    for i in ids:
        img = cv2.imread(str(folder / "images" / f"{i}.png"), cv2.IMREAD_GRAYSCALE)
        lab = json.loads((folder / "labels" / f"{i}.json").read_text())
        im12 = hd.to12(img)
        m = infer(net, im12)
        d = decode(m, {"head": 0.4, "tip": 0.4, "obj": 0.4})
        o = data.objects_of(lab)
        h, w = im12.shape
        def inside(x, y):
            return 0 <= x < w * 2 and 0 <= y < h * 2
        # heads (all drawn heads count as truth); class = kind + size
        g = np.array([[x * 2, y * 2, c] for x, y, bw, bh, c, _ in o["heads"] if inside(x * 2, y * 2)], np.float32).reshape(-1, 3)
        t = np.array([[a["c"][0], a["c"][1], (("filled", "hollow", "whole").index(a["cls"][5:]) + 3 * a["small"])] for a in d["heads"]], np.float32).reshape(-1, 3)
        pr = match(g[:, :2], t[:, :2], 8)
        R["heads"].update(tp=len(pr), gt=len(g), det=len(t), cls_ok=sum(g[a, 2] == t[b, 2] for a, b in pr), kind_ok=sum(g[a, 2] % 3 == t[b, 2] % 3 for a, b in pr), size_ok=sum((g[a, 2] >= 3) == (t[b, 2] >= 3) for a, b in pr))
        # stems / tips
        g = np.array([[s[2] * 2, s[3] * 2, s[4], s[5], s[6]] for s in o["stems"] if inside(s[2] * 2, s[3] * 2)], np.float32).reshape(-1, 5)
        t = np.array([[a["tip"][0], a["tip"][1], a["left"], a["right"], a["flag"]] for a in d["stems"]], np.float32).reshape(-1, 5)
        pr = match(g[:, :2], t[:, :2], 10)
        R["stem_tip"].update(tp=len(pr), gt=len(g), det=len(t))
        for a, b in pr:
            cnt["tips"] += 1
            cnt["left_ok"] += g[a, 2] == t[b, 2]
            cnt["right_ok"] += g[a, 3] == t[b, 3]
            cnt["both_ok"] += (g[a, 2] == t[b, 2]) and (g[a, 3] == t[b, 3])
            cnt["flag_ok"] += g[a, 4] == t[b, 4]
            if g[a, 2] + g[a, 3] > 0:
                cnt["beamed"] += 1
                cnt["beamed_both_ok"] += (g[a, 2] == t[b, 2]) and (g[a, 3] == t[b, 3])
        # signs (kind, then size), dots, digits
        for key, dk, lab_cls in (("signs", "signs", None), ("dots", "dots", None), ("digits", "digits", None)):
            gg = o[key]
            for cname, gsel, tsel in _groups(key, gg, d[dk]):
                gp = np.array([[x * 2, y * 2] for x, y, *_ in gsel if inside(x * 2, y * 2)], np.float32).reshape(-1, 2)
                gs = [(c % 5 if key == "signs" else 0, c >= 5 if key == "signs" else False) for x, y, bw, bh, c in gsel if inside(x * 2, y * 2)]
                tp_ = np.array([a["c"] for a in tsel], np.float32).reshape(-1, 2)
                pr = match(gp, tp_, 8 if key != "dots" else 6)
                R[cname].update(tp=len(pr), gt=len(gp), det=len(tp_))
                if key == "signs":
                    R[cname].update(size_ok=sum(gs[a][1] == tsel[b]["small"] for a, b in pr))
        # masks at stride 4 (pixel level)
        Hp, Wp = -(-h // 16) * 16, -(-w // 16) * 16
        T, _, _ = data.dense_targets({**o, "heads": o["heads"], "stems": o["stems"], "beams": o["beams"], "signs": o["signs"], "dots": o["dots"], "digits": o["digits"], "clutter": o["clutter"]}, Hp, Wp)
        for k in ("stem", "beam", "clutter"):
            tt = T[data.CH[k][0]] > 0.5
            pp = m[k] >= 0.5
            pp = np.pad(pp, ((0, tt.shape[0] - pp.shape[0]), (0, tt.shape[1] - pp.shape[1])))
            pix[k + "_tp"] += int((tt & pp).sum())
            pix[k + "_gt"] += int(tt.sum())
            pix[k + "_det"] += int(pp.sum())
    out = {"images": len(ids)}
    for k, c in R.items():
        p, r = c["tp"] / max(c["det"], 1), c["tp"] / max(c["gt"], 1)
        out[k] = {"gt": c["gt"], "det": c["det"], "precision": round(p, 3), "recall": round(r, 3), "f1": round(2 * p * r / max(p + r, 1e-9), 3)}
        for e in ("cls_ok", "kind_ok", "size_ok"):
            if e in c:
                out[k][e.replace("_ok", "_acc")] = round(c[e] / max(c["tp"], 1), 3)
    out["tip_counts"] = {"matched_tips": cnt["tips"], "left_acc": round(cnt["left_ok"] / max(cnt["tips"], 1), 3), "right_acc": round(cnt["right_ok"] / max(cnt["tips"], 1), 3),
                         "left_and_right_acc": round(cnt["both_ok"] / max(cnt["tips"], 1), 3), "flag_acc": round(cnt["flag_ok"] / max(cnt["tips"], 1), 3),
                         "beamed_tips": cnt["beamed"], "beamed_left_and_right_acc": round(cnt["beamed_both_ok"] / max(cnt["beamed"], 1), 3)}
    for k in ("stem", "beam", "clutter"):
        p, r = pix[k + "_tp"] / max(pix[k + "_det"], 1), pix[k + "_tp"] / max(pix[k + "_gt"], 1)
        out[k + "_mask"] = {"precision": round(p, 3), "recall": round(r, 3), "iou": round(pix[k + "_tp"] / max(pix[k + "_det"] + pix[k + "_gt"] - pix[k + "_tp"], 1), 3)}
    return out


def _groups(key, gg, dd):
    if key == "signs":
        for k, name in enumerate(("sharp", "flat", "natural", "dsharp", "dflat")):
            yield "accid_" + name, [g for g in gg if int(g[4]) % 5 == k], [d for d in dd if d["cls"] == "accid_" + name]
    elif key == "dots":
        yield "dot", list(gg), list(dd)
    else:
        for k, name in enumerate(("tuplet_num", "fingering")):
            yield name, [g for g in gg if int(g[4]) == k], [d for d in dd if d["cls"] == name]


# ------------------------------------------------------------------ real val

def units_of_truth(text):
    """Same list and order as align.truth_heads, with the Unit of each head (counts resolved) and the unit's grupo/number tags."""
    ann = parse(text)
    ann = ann[0] if isinstance(ann, tuple) else ann
    ann = resolve(ann)
    names = [s.name for s in ann.staves]
    out = []
    for ph in placed_heads(ann):
        if ph.head.again or ph.place is None or ph.staff not in names:
            continue
        out.append(ph.unit)
    return out


EXPECT_FLAG = {8: 1, 16: 2, 32: 3, 64: 4}


def real_eval(net, out_dir: Path, thr=0.4):
    crops = val_crops()
    ev = {"tally": Tally(), "accepted": 0, "crops": len(crops)}
    T = Counter()
    dig = Counter()
    per_crop = {}
    dets_dir = out_dir / "dets-val"
    dets_dir.mkdir(parents=True, exist_ok=True)
    for r in crops:
        cid = r["id"]
        img = cv2.imread(str(CROPS / f"{cid}.png"), cv2.IMREAD_GRAYSCALE)
        d = decode(infer(net, hd.to12(img)), {"head": 0.2, "tip": 0.3, "obj": 0.3})
        d.update(id=cid, size=[img.shape[1], img.shape[0]])
        (dets_dir / f"{cid}.json").write_text(json.dumps(d))
        text = (SAMPLES / "ann" / f"{cid}.ann").read_text()
        truth, names = truth_heads(text)
        units = units_of_truth(text)
        own, foreign, xr = layout(r, img.shape, len(names))
        # digits (all val crops): tuplet digit vs the truth's t tags
        tags = {u.number[0] for u in units if u.number}
        nt = sum(a["score"] >= thr for a in d["digits"] if a["cls"] == "tuplet_num")
        nf = sum(a["score"] >= thr for a in d["digits"] if a["cls"] == "fingering")
        dig["crops_with_t"] += bool(tags)
        dig["crops_with_t_found"] += bool(tags) and nt > 0
        dig["crops_no_t"] += not tags
        dig["crops_no_t_with_tuplet_det"] += (not tags) and nt > 0
        dig["tuplet_ids_truth"] += len(tags)
        dig["tuplet_dets"] += nt
        dig["fingering_dets"] += nf
        if len(own) != len(names):
            continue
        raw = [(p["c"][0] * 0.5, p["c"][1] * 0.5, p["score"], ("head_filled", "head_hollow", "head_whole").index(p["cls"]) + 3 * p["small"]) for p in d["heads"] if p["score"] >= thr]
        dets = net_heads(raw, own, xr, foreign=foreign)
        ev["tally"].add([(t["staff"], t["place"], t["small"], t["kind"]) for t in truth], [h[:4] for h in dets])
        status, why, pairs, missing, extra = align(truth, dets)
        if status != "ok" or len(units) != len(truth):
            continue
        ev["accepted"] += 1
        # unit -> aligned head positions (24 px)
        pos = defaultdict(list)
        for i, j in pairs:
            pos[id(units[i])].append((dets[j][5], dets[j][6]))
        uu = {id(u): u for u in units}
        tips = [a for a in d["stems"] if a["score"] >= thr]
        T["tips_all"] += len(tips)
        stem_units = [u for k, u in uu.items() if u.figure >= 2]
        T["truth_stem_units"] += len(stem_units)
        used = set()
        ok_all = True
        cand = []
        for k, u in uu.items():
            if u.figure < 2:
                continue
            xs, ys = [p[0] for p in pos[k]], [p[1] for p in pos[k]]
            for j, a in enumerate(tips):
                dx = min(abs(a["tip"][0] - min(xs)), abs(a["tip"][0] - max(xs)))
                if dx <= 22 and abs(a["tip"][1] - np.mean(ys)) <= 9 * SP:
                    cand.append((dx, k, j))
        got = {}
        for dx, k, j in sorted(cand):
            if k in got or j in used:
                continue
            got[k] = j
            used.add(j)
        n_match = len(got)
        T["units_matched_to_tip"] += n_match
        T["tips_unmatched"] += len(tips) - n_match
        T["crops_tip_count_equal"] += len(tips) == len(stem_units)
        for k, j in got.items():
            u, a = uu[k], tips[j]
            if u.grupo is not None and u.counts:
                T["grupo_units"] += 1
                T["grupo_left_ok"] += a["left"] == u.counts[0]
                T["grupo_right_ok"] += a["right"] == u.counts[1]
                T["grupo_both_ok"] += (a["left"], a["right"]) == tuple(u.counts)
                ok_all = ok_all and (a["left"], a["right"]) == tuple(u.counts)
            elif u.grupo is None:
                T["free_units"] += 1
                T["free_flag_ok"] += a["flag"] == EXPECT_FLAG.get(u.figure, 0)
                T["free_no_beam_ok"] += a["left"] == 0 and a["right"] == 0
        for k, u in uu.items():
            if u.grupo is not None and k not in got:
                T["grupo_units_no_tip"] += 1
                ok_all = False
        T["crops_with_grupo"] += any(u.grupo is not None for u in units)
        T["crops_all_counts_ok"] += any(u.grupo is not None for u in units) and ok_all
        # tuplet digit near its units (x range of the tagged units +- 1.5 spaces)
        for tid in tags:
            xs = [p[0] for u in units if u.number and u.number[0] == tid for p in pos[id(u)]]
            if xs:
                dig["tuplet_ids_in_accepted"] += 1
                dig["tuplet_ids_with_near_digit"] += any(a["cls"] == "tuplet_num" and a["score"] >= thr and min(xs) - 1.5 * SP <= a["c"][0] <= max(xs) + 1.5 * SP for a in d["digits"])
    res = {"heads_y_filtered@%.1f" % thr: ev["tally"].row(), "crops": ev["crops"], "accepted_by_e02_alignment": ev["accepted"], "stems_beams": dict(T), "digits": dict(dig)}
    g, f = T["grupo_units"], T["free_units"]
    res["rates"] = {"tip_recall_of_stem_units": round(T["units_matched_to_tip"] / max(T["truth_stem_units"], 1), 3), "crops_with_equal_tip_count": f"{T['crops_tip_count_equal']}/{ev['accepted']}",
                    "grupo_left": round(T["grupo_left_ok"] / max(g, 1), 3), "grupo_right": round(T["grupo_right_ok"] / max(g, 1), 3), "grupo_both": round(T["grupo_both_ok"] / max(g, 1), 3),
                    "free_flag_acc": round(T["free_flag_ok"] / max(f, 1), 3), "free_no_beam": round(T["free_no_beam_ok"] / max(f, 1), 3),
                    "crops_all_counts_ok": f"{T['crops_all_counts_ok']}/{T['crops_with_grupo']}",
                    "tuplet_crop_recall": round(dig["crops_with_t_found"] / max(dig["crops_with_t"], 1), 3), "tuplet_crop_false_rate": round(dig["crops_no_t_with_tuplet_det"] / max(dig["crops_no_t"], 1), 3)}
    return res


# ------------------------------------------------------------------ drawing

def draw(cid, d, out, zoom=1.0, thr=0.4):
    img = cv2.imread(str(CROPS / f"{cid}.png"), cv2.IMREAD_COLOR)
    big = cv2.resize(img, None, fx=zoom, fy=zoom, interpolation=cv2.INTER_CUBIC)
    P = lambda p: (int(p[0] * zoom), int(p[1] * zoom))
    for c in d["clutter"]:
        cv2.polylines(big, [(np.array(c["poly"]) * zoom).astype(np.int32)], True, (170, 170, 170), 1)
    for b in d["beams"]:
        cv2.polylines(big, [(np.array(b["poly"]) * zoom).astype(np.int32)], True, (255, 0, 255), 2)
    col = {"head_filled": (0, 0, 255), "head_hollow": (0, 160, 0), "head_whole": (255, 0, 0)}
    for h in d["heads"]:
        if h["score"] >= thr:
            cv2.circle(big, P(h["c"]), 8 if h["small"] else 15, col[h["cls"]], 2)
    for s in d["stems"]:
        if s["score"] >= 0.3:
            if "stem" in s:
                cv2.line(big, P(s["stem"]), P(s["tip"]), (0, 140, 255), 2)
            cv2.circle(big, P(s["tip"]), 5, (0, 100, 255), -1)
            cv2.putText(big, f"{s['left']}|{s['right']}" + (f" f{s['flag']}" if s["flag"] else ""), (int(s["tip"][0] * zoom) - 18, int(s["tip"][1] * zoom) - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 2)
            cv2.putText(big, f"{s['left']}|{s['right']}" + (f" f{s['flag']}" if s["flag"] else ""), (int(s["tip"][0] * zoom) - 18, int(s["tip"][1] * zoom) - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 140, 255), 1)
    for a in d["signs"] + d["dots"] + d["digits"]:
        if a["score"] < thr:
            continue
        c = {"dot": (0, 200, 255), "tuplet_num": (200, 0, 120), "fingering": (120, 120, 120)}.get(a["cls"], (200, 200, 0))
        x0, y0, x1, y1 = a["box"]
        cv2.rectangle(big, P((x0, y0)), P((x1, y1)), c, 2)
        lbl = {"tuplet_num": "T", "fingering": "F", "dot": ""}.get(a["cls"], a["cls"][6:9] + ("s" if a.get("small") else ""))
        if lbl:
            cv2.putText(big, lbl, (int(x0 * zoom), int(y0 * zoom) - 3), cv2.FONT_HERSHEY_SIMPLEX, 0.5, c, 2)
    cv2.imwrite(str(out), big)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--set", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--draw", nargs="*", default=[])
    ap.add_argument("--n-draw", type=int, default=5)
    ap.add_argument("--dev", default="cuda")
    a = ap.parse_args()
    out = Path(a.out)
    torch.set_num_threads(4)
    net = load_net(a.model, a.dev)
    syn = synth_eval(net, a.set)
    real = real_eval(net, out)
    (out / "results.json").write_text(json.dumps({"synthetic_heldout": syn, "real_val": real}, indent=1))
    print(json.dumps({"synthetic_heldout": syn, "real_val": real}, indent=1))
    (out / "draw").mkdir(exist_ok=True)
    crops = val_crops()
    ids = a.draw or [r["id"] for r in crops[:: max(1, len(crops) // a.n_draw)][: a.n_draw]]
    for cid in ids:
        draw(cid, json.loads((out / "dets-val" / f"{cid}.json").read_text()), out / "draw" / f"{cid}.png")
    print("max GPU GB", torch.cuda.max_memory_allocated() / 2**30 if a.dev == "cuda" else 0)


if __name__ == "__main__":
    main()
