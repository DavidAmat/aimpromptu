"""Pages to look at synthetic crops, and the measures of their realism (08, Phase 4, task 4.4).

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 uv run --with verovio==6.4.1 python -m lab.synth.gallery <command>

* `set SET [--n 60] [--seed 0]`: one HTML page for a set made by `lab.synth.make`: 60 random images, each with its overlay
  of labels and its annotation text, and for those from a real crop the real crop beside it. Written into
  `/mnt/ssd2/aimpromptu/ocr/runs/phase4/synth-gallery/<set>/index.html` with relative image paths (served as
  `http://192.168.0.112:8099/08/runs/phase4/synth-gallery/<set>/index.html`).
* `pairs OUT [PRINT ...]`: for every crop of the frozen snapshot, its own truth drawn with the look and damage of its own
  print, the real crop above the synthetic one, and an enlarged cut of the same region of both (`*__zoom.png`); for a
  print with fewer than 3 snapshot crops, other annotations drawn in its look beside other real crops of it.
* `calibrate`: adds to `looks.json` what the look sampler needs beyond G2's measures: per print `crops` (the measures of
  each real crop, `measure_looks.measure_image` plus `beam2`, the beam thickness measured after the staff lines are
  removed, its PDF's native px per staff space and bits per pixel) and `beam_render` (the quantiles of `beam2`), and
  `width_ratio` (the median width of a snapshot crop over its synthetic drawing at Verovio's default spacing).
* `realism TAG [--k 10]`: draws K synthetic crops per print (snapshot annotations, random fonts, the look and damage of
  that print), measures them with `measure_looks` and writes `real-vs-synth-<TAG>.json` and a table into
  `/mnt/ssd2/aimpromptu/ocr/runs/phase4/synth-g3a/`: per print and pooled medians and p10-p90, and the accuracy of a
  classifier (boosted trees and logistic regression, 5-fold cross-validation, as many real as synthetic crops of each
  print) that tells real from synthetic crops on those measures: 50 % is the aim.
"""

from __future__ import annotations

import argparse
import csv
import html
import json
import math
import os
import sys
import zlib
from pathlib import Path

import numpy as np

OCR = Path(__file__).resolve().parents[2]
LOOKS = Path(__file__).with_name("looks.json")
SNAP = Path("/mnt/ssd2/aimpromptu/ocr/runs/phase4/pilot-snapshot")
CROPS = Path("/mnt/ssd2/aimpromptu/ocr/crops/dataset")
RUNS = Path("/mnt/ssd2/aimpromptu/ocr/runs/phase4")
GALLERY = RUNS / "synth-gallery"
FONTS = ("Leipzig", "Bravura", "Leland", "Gootville", "Petaluma")
FEATURES = ["line", "stem", "beam", "beam2", "ramp", "line_jitter", "edge_jitter", "ink_level", "paper_noise", "paper_blot",
            "grey_per_ink", "speck_density", "speck_size", "hole_density", "gap_fraction", "gap_rate", "skew_deg", "curve",
            "ink_ratio"]


# ------------------------------------------------------------------ measures

def unstaff(gray: np.ndarray, ps: float = 24.0) -> np.ndarray:
    """The crop without its staff lines: in each column, the vertical run of ink through a staff line is erased when it is
    not much taller than the line (a beam, a head or a stem crossing the line keeps its run)."""
    from lab.synth import measure_looks as ml

    g = gray.copy()
    b = g < 128
    h, _ = g.shape
    for ln in ml.staff_lines(g, ps):
        r0, r1 = ln["rows"]
        lim = int((r1 - r0) * 1.6 + 3)
        yc = int(round(ln["y"]))
        if not 0 <= yc < h:
            continue
        for x in range(ln["x0"], ln["x1"] + 1):
            if not b[yc, x]:
                continue
            a = yc
            while a > 0 and b[a - 1, x]:
                a -= 1
            z = yc
            while z < h - 1 and b[z + 1, x]:
                z += 1
            if z - a + 1 <= lim:
                g[a:z + 1, x] = 255
    return g


def measure(gray: np.ndarray, ps: float = 24.0) -> dict:
    """`measure_looks.measure_image` plus `beam2` (beams measured after the staff lines are removed: thick staff lines
    pass the beam filter of `measure_beam` and pull its median down on heavy prints)."""
    from lab.synth import measure_looks as ml

    m = ml.measure_image(gray, ps)
    m["beam2"] = ml.measure_beam(unstaff(np.asarray(gray), ps), ps)
    return m


def _real_one(args):
    import cv2
    from PIL import Image

    cv2.setNumThreads(1)
    rid, img, pid, pdf = args
    g = np.asarray(Image.open(CROPS / img).convert("L"))
    m = measure(g)
    m.update(id=rid, print_id=pid, pdf_id=pdf, w=int(g.shape[1]), h=int(g.shape[0]))
    return m


def real_measures(workers: int = 4) -> list[dict]:
    """The measures of every real crop that is not of a test PDF (cached beside the realism tables)."""
    from multiprocessing import Pool

    from lab.synth.measure_looks import real_crops

    cache = RUNS / "synth-g3a" / "real-measures.json"
    rows = [(r["id"], r["image"], p["print_id"], r["pdf_id"]) for r, p in real_crops()]
    if cache.exists():
        got = json.loads(cache.read_text())
        if {m["id"] for m in got} == {r[0] for r in rows}:
            return got
    with Pool(workers) as pool:
        got = pool.map(_real_one, rows, chunksize=4)
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(got))
    return got


def _r(v, n=4):
    return None if v is None or not math.isfinite(v) else round(float(v), n)


def calibrate(workers: int = 4) -> None:
    from lab.synth.measure_looks import METRICS, _quant

    looks = json.loads(LOOKS.read_text())
    pdfs = {r["pdf_id"]: r for r in csv.DictReader(open(OCR / "dataset/inventory/pdfs.csv", encoding="utf-8"))}
    real = real_measures(workers)
    for pid, pr in looks["prints"].items():
        ms = [m for m in real if m["print_id"] == pid]
        pr["crops"] = [{"id": m["id"], "pdf_id": m["pdf_id"], "native": float(pdfs[m["pdf_id"]]["staff_space_px"] or 24.0),
                        "bpc": pdfs[m["pdf_id"]]["bpc"], **{k: _r(m[k]) for k in [*METRICS, "beam2"]}} for m in ms]
        pr["beam_render"] = _quant([m["beam2"] for m in ms])
    looks["width_ratio"] = _width_ratios(looks)
    LOOKS.write_text(json.dumps(looks, indent=1))
    print("looks.json: crops, beam_render, width_ratio added for", len(looks["prints"]), "prints")


def _width_ratios(looks: dict) -> dict:
    """Per print: the median width of the snapshot's real crops over their synthetic drawing at Verovio's default
    spacing (Leipzig), shrunk toward 1 by the number of crops (n / (n + 1) in the log)."""
    from aitu_ocr.synth import make
    from aitu_ocr.synth.render import Look
    from PIL import Image

    pdfs = {r["pdf_id"]: r for r in csv.DictReader(open(OCR / "dataset/inventory/pdfs.csv", encoding="utf-8"))}
    out: dict[str, list[float]] = {}
    for line in open(SNAP / "crops.jsonl", encoding="utf-8"):
        r = json.loads(line)
        try:
            s = make((SNAP / "ann" / f"{r['id']}.ann").read_text(), font="Leipzig", look=Look())
        except Exception:
            continue
        if not s.ok:
            continue
        w = Image.open(CROPS / r["image"]).size[0]
        out.setdefault(pdfs[r["pdf_id"]]["print_id"], []).append(w / s.image.shape[1])
    res = {}
    for pid in looks["prints"]:
        v = out.get(pid, [])
        n = len(v)
        res[pid] = round(float(math.exp(np.median(np.log(v)) * n / (n + 1))), 3) if n else 1.0
    return res


# ------------------------------------------------------------------ pairs

def _staff_tops(g: np.ndarray) -> list[float]:
    from lab.synth import measure_looks as ml

    ys = [ln["y"] for ln in ml.staff_lines(g, 24.0)]
    out, i = [], 0
    while i + 4 < len(ys):
        if np.all(np.abs(np.diff(ys[i:i + 5]) - 24) < 6):
            out.append(ys[i])
            i += 5
        else:
            i += 1
    return out


def zoom_pair(real: np.ndarray, syn: np.ndarray, labels: dict, k: int = 3, W: int = 210, H: int = 150) -> np.ndarray:
    """Real (left) and synthetic (right) cut around the same thing: an accidental, else a beam, else a head of the
    synthetic labels; the same staff of the real crop, the same height on it, the same share of the width."""
    from PIL import Image

    objs = [o for o in labels["objects"] if o["in_truth"]]
    pick = None
    for want in ("accid", "beam", "head"):
        c = [o for o in objs if o["cls"].startswith(want) and o.get("role", "note") == "note"]
        if c:
            pick = c[len(c) // 2]
            break
    cx, cy = pick["c"] if pick else (syn.shape[1] / 2, syn.shape[0] / 2)
    tops = [st["lines"][0] for st in labels["staves"]]
    si = int(np.argmin([abs(cy - (t + 48)) for t in tops])) if tops else 0
    dy = cy - tops[si] if tops else 0
    rt = _staff_tops(real)
    ry = (rt[min(si, len(rt) - 1)] + dy) if rt else real.shape[0] * cy / syn.shape[0]
    rx = cx / syn.shape[1] * real.shape[1]

    def cut(g, x, y):
        x0 = int(max(0, min(g.shape[1] - W, x - W / 2)))
        y0 = int(max(0, min(g.shape[0] - H, y - H / 2)))
        c = np.full((H, W), 255, np.uint8)
        part = g[y0:y0 + H, x0:x0 + W]
        c[:part.shape[0], :part.shape[1]] = part
        return c

    z = np.hstack([cut(real, rx, ry), np.full((H, 4), 128, np.uint8), cut(syn, cx, cy)])
    return np.asarray(Image.fromarray(z).resize((z.shape[1] * k, H * k), Image.NEAREST))


def stack(top: np.ndarray, bottom: np.ndarray, gap: int = 6) -> np.ndarray:
    w = max(top.shape[1], bottom.shape[1])

    def padw(g):
        o = np.full((g.shape[0], w), 255, np.uint8)
        o[:, :g.shape[1]] = g
        return o

    return np.vstack([padw(top), np.full((gap, w), 128, np.uint8), padw(bottom)])


def pairs(out: Path, only: list[str], per_print: int = 3) -> None:
    from aitu_ocr.synth import noise
    from lab.synth import measure_looks as ml
    from lab.synth.make import Refused, draw
    from PIL import Image

    out.mkdir(parents=True, exist_ok=True)
    pdfs = {r["pdf_id"]: r for r in csv.DictReader(open(OCR / "dataset/inventory/pdfs.csv", encoding="utf-8"))}
    snap = [json.loads(line) for line in open(SNAP / "crops.jsonl", encoding="utf-8")]
    looks = noise.load_looks()
    by_print: dict[str, list] = {}
    for r, p in ml.real_crops():
        by_print.setdefault(p["print_id"], []).append(r)
    index = []
    for pid in sorted(looks["prints"]):
        if only and pid not in only:
            continue
        own = [r for r in snap if pdfs[r["pdf_id"]]["print_id"] == pid]
        others = [r for r in snap if pdfs[r["pdf_id"]]["print_id"] != pid]
        reals = [r for r in by_print[pid] if r["id"] not in {o["id"] for o in own}] or by_print[pid]
        prng = np.random.default_rng(zlib.crc32(pid.encode()))
        queue = [(r, r, True) for r in own] + [(others[int(prng.integers(len(others)))], reals[j % len(reals)], False)
                                               for j in range(3 * per_print)]
        done = 0
        for a, rr, same in queue:
            if done >= per_print and not same:
                break
            ann = (SNAP / "ann" / f"{a['id']}.ann").read_text()
            real = np.asarray(Image.open(CROPS / rr["image"]).convert("L"))
            rng = np.random.default_rng([zlib.crc32((pid + a["id"]).encode()), 1])
            res = None
            for t in range(8):
                font = FONTS[(zlib.crc32(a["id"].encode()) + t) % 5]
                try:
                    res = draw(ann, rng, looks, font=font, print_id=pid)
                    break
                except Refused:
                    continue
            if res is None:
                continue
            img, lab, _ = res
            name = f"{pid}__{'same' if same else 'other'}__{a['id'][:48]}"
            Image.fromarray(stack(real, img)).save(out / f"{name}.png")
            Image.fromarray(zoom_pair(real, img, lab)).save(out / f"{name}__zoom.png")
            (out / f"{name}.json").write_text(json.dumps({"font": font, "look": lab["look"], "noise": lab["noise"],
                                                          "real": rr["id"], "annotation": a["id"], "same_music": same}))
            index.append(name)
            done += 1
    (out / "index.json").write_text(json.dumps(index, indent=0))
    print(len(index), "pairs in", out)


# ------------------------------------------------------------------ realism

def _synth_one(args):
    import cv2
    from PIL import Image

    cv2.setNumThreads(1)
    from aitu_ocr.synth import noise
    from lab.synth.make import draw

    pid, j, save_dir = args
    looks = noise.load_looks()
    anns = sorted((SNAP / "ann").glob("*.ann"))
    rng = np.random.default_rng([zlib.crc32(pid.encode()), j, 7])
    for _ in range(10):
        f = anns[int(rng.integers(len(anns)))]
        font = FONTS[int(rng.integers(5))]
        try:
            img, _lab, _ = draw(f.read_text(), rng, looks, font=font, print_id=pid)
            break
        except Exception:
            continue
    else:
        return None
    if save_dir and j < 3:
        Path(save_dir).mkdir(parents=True, exist_ok=True)
        Image.fromarray(img).save(Path(save_dir) / f"{pid}__{j}.png")
    m = measure(img)
    m.update(id=f"{pid}__{j}", print_id=pid, src=f.stem, font=font, w=int(img.shape[1]), h=int(img.shape[0]))
    return m


def classifier(real: list[dict], syn: list[dict], features=FEATURES, seed: int = 0) -> dict:
    """Accuracy (5-fold cross-validation) of telling real from synthetic crops on the measures, balanced per print."""
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.impute import SimpleImputer
    from sklearn.linear_model import LogisticRegression
    from sklearn.model_selection import StratifiedKFold, cross_val_score
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    rng = np.random.default_rng(seed)
    X, y = [], []
    for p in sorted({m["print_id"] for m in syn}):
        r = [m for m in real if m["print_id"] == p]
        s = [m for m in syn if m["print_id"] == p]
        k = min(len(r), len(s))
        for lab, lst in ((0, r), (1, s)):
            for i in rng.permutation(len(lst))[:k]:
                X.append([lst[i].get(f, float("nan")) for f in features])
                y.append(lab)
    X, y = np.array(X, float), np.array(y)
    cv = StratifiedKFold(5, shuffle=True, random_state=seed)
    gb = HistGradientBoostingClassifier(max_depth=3, max_iter=150, learning_rate=0.05)
    lr = make_pipeline(SimpleImputer(strategy="median", add_indicator=True), StandardScaler(), LogisticRegression(max_iter=3000))
    single = {f: round(float(cross_val_score(HistGradientBoostingClassifier(max_depth=2, max_iter=60), X[:, [j]], y,
                                             cv=cv).mean()), 3) for j, f in enumerate(features)}
    return {"n": int(len(y)), "trees": round(float(cross_val_score(gb, X, y, cv=cv).mean()), 3),
            "logistic": round(float(cross_val_score(lr, X, y, cv=cv).mean()), 3),
            "one_feature": dict(sorted(single.items(), key=lambda kv: -kv[1]))}


def _q(a) -> list[float] | None:
    a = np.array([x for x in a if x is not None and math.isfinite(x)], float)
    return [round(float(v), 4) for v in np.percentile(a, [10, 50, 90])] if len(a) else None


def realism(tag: str, k: int = 10, workers: int = 4, prints: list[str] | None = None) -> dict:
    from multiprocessing import Pool

    from aitu_ocr.synth import noise

    looks = noise.load_looks()
    real = real_measures(workers)
    prints = prints or sorted(looks["prints"])
    out = RUNS / "synth-g3a"
    with Pool(workers) as pool:
        syn = [m for m in pool.map(_synth_one, [(p, j, str(out / "realism-images" / tag)) for p in prints for j in range(k)],
                                   chunksize=2) if m]
    real = [m for m in real if m["print_id"] in prints]
    table = {"per_print": {}, "pooled": {}}
    for p in prints:
        r = [m for m in real if m["print_id"] == p]
        s = [m for m in syn if m["print_id"] == p]
        table["per_print"][p] = {f: {"real": _q([m[f] for m in r]), "synth": _q([m[f] for m in s])} for f in FEATURES}
    for f in FEATURES:
        table["pooled"][f] = {"real": _q([m[f] for m in real]), "synth": _q([m[f] for m in syn])}
    table["classifier"] = classifier(real, syn)
    table["n_synth"] = len(syn)
    (out / f"real-vs-synth-{tag}.json").write_text(json.dumps({"table": table, "synth": syn}, indent=0))
    lines = [f"{'metric':14s} {'real p10 / med / p90':>28s}   {'synthetic p10 / med / p90':>28s}"]
    for f in FEATURES:
        a, b = table["pooled"][f]["real"], table["pooled"][f]["synth"]
        fa = "%8.4f %8.4f %8.4f" % tuple(a) if a else "nan"
        fb = "%8.4f %8.4f %8.4f" % tuple(b) if b else "nan"
        lines.append(f"{f:14s} {fa:>28s}   {fb:>28s}")
    c = table["classifier"]
    lines.append(f"classifier n={c['n']}: trees {c['trees']:.3f}, logistic {c['logistic']:.3f}; one feature: " +
                 ", ".join(f"{f} {v:.2f}" for f, v in list(c["one_feature"].items())[:6]))
    show = ["line", "stem", "beam2", "ramp", "line_jitter", "grey_per_ink", "speck_density", "hole_density", "gap_rate",
            "ink_ratio"]
    lines.append("")
    lines.append(f"{'print (median real/synth)':30s}" + "".join(f"{f[:13]:>15s}" for f in show))
    for p in prints:
        row = table["per_print"][p]
        def cell(f, row=row):
            a, b = (row[f]["real"] or [0, float("nan")])[1], (row[f]["synth"] or [0, float("nan")])[1]
            return f"{a:7.3f}/{b:<7.3f}"
        lines.append(f"{p[:30]:30s}" + "".join(cell(f) for f in show))
    (out / f"real-vs-synth-{tag}.txt").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return table


# ------------------------------------------------------------------ the page of a set

def _overlay(image: np.ndarray, labels: dict):
    from aitu_ocr.synth.__main__ import overlay

    return overlay(image, labels, scale=1)


def set_page(folder: Path, n: int = 60, seed: int = 0, out_root: Path = GALLERY) -> Path:
    from PIL import Image

    folder = Path(folder)
    out = out_root / folder.name
    (out / "img").mkdir(parents=True, exist_ok=True)
    crops = [json.loads(line) for line in open(folder / "crops.jsonl", encoding="utf-8") if line.strip()]
    samples: dict[str, list[str]] = {}
    for line in open(folder / "samples.jsonl", encoding="utf-8"):
        if line.strip():
            s = json.loads(line)
            samples.setdefault(s["crop"], []).append(f"{s['section']}/{s['subsection']}")
    stats = json.loads((folder / "stats.json").read_text()) if (folder / "stats.json").exists() else {}
    rng = np.random.default_rng(seed)
    pick = [crops[int(i)] for i in sorted(rng.permutation(len(crops))[:n])]
    real_index = {json.loads(line)["id"]: json.loads(line) for line in open(SNAP / "crops.jsonl", encoding="utf-8")}
    dataset_index = {}
    if (OCR / "dataset/samples/crops.jsonl").exists():
        for line in open(OCR / "dataset/samples/crops.jsonl", encoding="utf-8"):
            if line.strip():
                r = json.loads(line)
                dataset_index[r["id"]] = r
    cards = []
    for c in pick:
        sid = c["id"]
        img = np.asarray(Image.open(folder / "images" / c["image"]).convert("L"))
        lab = json.loads((folder / "labels" / f"{sid}.json").read_text())
        Image.fromarray(img).save(out / "img" / f"{sid}.png")
        _overlay(img, lab).save(out / "img" / f"{sid}.overlay.png")
        real_html = ""
        src = c.get("source_crop")
        rr = real_index.get(src) or dataset_index.get(src) if src else None
        if rr and (CROPS / rr["image"]).exists():
            Image.open(CROPS / rr["image"]).convert("L").save(out / "img" / f"{sid}.real.png")
            real_html = f'<figure><img src="img/{sid}.real.png" loading="lazy"><figcaption>real crop {html.escape(src)}</figcaption></figure>'
        ann = (folder / "ann" / f"{sid}.ann").read_text(encoding="utf-8")
        nz = lab.get("noise") or {}
        meta = (f"font {html.escape(c.get('font', ''))} &middot; look of <b>{html.escape(c.get('look_print', ''))}</b> "
                f"({html.escape(str(nz.get('kind', '')))}) &middot; source {html.escape(c.get('source', ''))} "
                f"&middot; {html.escape(', '.join(samples.get(sid, [])))}")
        cards.append(f"""<section class="card"><h2>{html.escape(sid)}</h2><p class="meta">{meta}</p>
<div class="row"><figure><img src="img/{sid}.png" loading="lazy"><figcaption>synthetic</figcaption></figure>
<figure><img src="img/{sid}.overlay.png" loading="lazy"><figcaption>labels (grey: not in truth)</figcaption></figure>{real_html}</div>
<details><summary>annotation</summary><pre>{html.escape(ann)}</pre></details></section>""")
    refused = stats.get("refused_by_reason", {})
    head = (f"<p>{stats.get('made', len(crops))} images made, {stats.get('refused', 0)} refused; "
            f"{stats.get('seconds_wall_per_image', '?')} s per image (wall, {stats.get('workers', '?')} workers). "
            f"Showing {len(pick)} at random.</p>")
    if refused:
        head += "<details><summary>refused by reason</summary><ul>" + "".join(
            f"<li>{v} &times; {html.escape(k)}</li>" for k, v in refused.items()) + "</ul></details>"
    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Synthetic set {html.escape(folder.name)}</title><style>
:root{{--bg:#fafaf8;--fg:#1d1d1b;--mute:#6b6b66;--line:#ddd;--card:#fff}}
@media (prefers-color-scheme: dark){{:root{{--bg:#161615;--fg:#eee;--mute:#aaa;--line:#333;--card:#1f1f1d}}}}
body{{background:var(--bg);color:var(--fg);font:15px/1.45 system-ui,sans-serif;margin:0 auto;max-width:1500px;padding:16px}}
h1{{font-size:22px}} h2{{font-size:14px;margin:0 0 4px;font-family:ui-monospace,monospace}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:12px;margin:14px 0}}
.meta{{color:var(--mute);margin:0 0 8px;font-size:13px}} .row{{display:flex;flex-wrap:wrap;gap:12px;align-items:flex-start}}
figure{{margin:0;max-width:100%}} figure img{{max-width:100%;height:auto;background:#fff;border:1px solid var(--line)}}
figcaption{{color:var(--mute);font-size:12px}} pre{{font-size:12px;overflow-x:auto}}
</style></head><body><h1>Synthetic set {html.escape(folder.name)}</h1>{head}{''.join(cards)}</body></html>"""
    (out / "index.html").write_text(page, encoding="utf-8")
    return out / "index.html"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("set")
    a.add_argument("folder", type=Path)
    a.add_argument("--n", type=int, default=60)
    a.add_argument("--seed", type=int, default=0)
    a.add_argument("--out-root", type=Path, default=GALLERY)
    b = sub.add_parser("pairs")
    b.add_argument("out", type=Path)
    b.add_argument("prints", nargs="*")
    b.add_argument("--per-print", type=int, default=3)
    sub.add_parser("calibrate")
    c = sub.add_parser("realism")
    c.add_argument("tag")
    c.add_argument("--k", type=int, default=10)
    c.add_argument("--prints", nargs="*")
    args = ap.parse_args(argv)
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    if args.cmd == "set":
        print(set_page(args.folder, args.n, args.seed, args.out_root))
    elif args.cmd == "pairs":
        pairs(args.out, args.prints, args.per_print)
    elif args.cmd == "calibrate":
        calibrate()
    elif args.cmd == "realism":
        realism(args.tag, args.k, prints=args.prints)
    return 0


if __name__ == "__main__":
    sys.exit(main())
