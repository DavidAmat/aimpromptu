"""Make a synthetic set (08, Phase 4, task 4.4): annotations in, a dataset of damaged synthetic crops out.

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 uv run --with verovio==6.4.1 python -m lab.synth.make \\
        --out /mnt/ssd2/aimpromptu/ocr/synth/<set> --n N --dataset <folder with crops.jsonl, samples.jsonl, ann/> \\
        --source truth[,mutate][,compose] --seed S [--clean] [--clutter 0..1] [--workers 4]
    ... python -m lab.synth.make --verify-ink <set> [--limit 200]     # do the labels sit on the ink after the damage?

The set is a dataset that `aitu_ocr.dataset.load` and `lab.bench` read (`--dataset <set> --images <set>/images`):
`crops.jsonl` (`synthetic: true`, the source crop, the font, the print whose look was used, the seed), `samples.jsonl`
(the section and subsection of the source sample; a composed crop: its recipe's), `ann/<id>.ann` (the truth as drawn,
`Sample.ann`), `images/<id>.png`, `labels/<id>.json` (spec section 4, after the damage) and `stats.json` (made, refused
by reason, per font, per print look, per source, per subsection, objects per class in truth and not in truth, seconds).

Each image: a source drawn from `--source` (the accepted truth of a crop of the dataset; a mutation of one,
`aitu_ocr.synth.mutate`; a made-up compás of a subsection, `aitu_ocr.synth.compose`), a font of the five, the look and
damage of a print drawn uniformly over the prints of `looks.json` (no print dominates), 24 px per staff space; with
`--clutter` the clutter plan of `aitu_ocr.synth.clutter`. The three modules of agent G3b are imported only when asked
for; without them the set is made from the truth alone. Image `i` uses the generator `default_rng([seed, i])`: the set is
the same whatever the number of workers. An annotation whose PDF is in `dataset/test-pdfs.csv` (or whose PDF cannot be
told) is never read. A sample that the engine refuses or that fails a check of `aitu_ocr.synth.check` is not written;
it is counted by reason.
"""

from __future__ import annotations

import argparse
import copy
import csv
import importlib
import json
import os
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

OCR = Path(__file__).resolve().parents[2]
FONTS = ("Leipzig", "Bravura", "Leland", "Gootville", "Petaluma")
DEFAULT_FONTS = "Leipzig:3,Bravura:3,Leland:3,Gootville:2,Petaluma:0.5"  # Petaluma is a jazz handwriting font: rare
DEFAULT_NEIGHBOURS = 0.7
NEIGHBOUR_MARGIN = (1.5, 3.5)  # staff spaces of the cut around the compases when a neighbour is drawn (else 1)
MUTATED_NEIGHBOUR = 0.3  # share of the neighbours that are a mutation of a real truth
PX_PER_SPACE = 24.0


# ------------------------------------------------------------------ sources

def _optional(name: str):
    """A module of agent G3b (`mutate`, `clutter`, `compose`) or None when it does not exist (yet)."""
    try:
        return importlib.import_module(f"aitu_ocr.synth.{name}")
    except ImportError:
        return None


def _pdf_table() -> tuple[dict[str, dict], set[str]]:
    pdfs = {r["pdf_id"]: r for r in csv.DictReader(open(OCR / "dataset/inventory/pdfs.csv", encoding="utf-8"))}
    test = {r["pdf_id"] for r in csv.DictReader(open(OCR / "dataset/test-pdfs.csv", encoding="utf-8"))}
    return pdfs, test


def pdf_candidates(row: dict, pdfs: dict[str, dict]) -> set[str]:
    """The PDFs a crop may come from: its `pdf_id`, or its `pdf` as an id, a path or a file name (a file name such as
    `preludes.pdf` may name several PDFs)."""
    if row.get("pdf_id") in pdfs:
        return {str(row["pdf_id"])}
    pdf = str(row.get("pdf") or "")
    if not pdf or pdf == row.get("pdf_id"):
        return set()
    if pdf in pdfs:
        return {pdf}
    out = {k for k, r in pdfs.items() if r["path"] == pdf}
    if not out:
        base = Path(pdf).name
        out = {k for k, r in pdfs.items() if Path(r["path"]).name == base}
    return out


def load_sources(folder: Path, only_split: str | None = None) -> tuple[list[dict], dict]:
    """The crops of a dataset folder whose truth may be read: [{id, ann, pdf_id, print_id, samples: [(section,
    subsection)], compases}], and the counts of the crops left out (test PDF, unknown PDF, no truth)."""
    pdfs, test = _pdf_table()
    keep = None
    if only_split:  # only the crops of this split of `<folder>/splits.csv` are sources (e.g. train: no val truth)
        keep = {r["crop"] for r in csv.DictReader(open(folder / "splits.csv", encoding="utf-8")) if r["split"] == only_split}
    samples: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for line in (folder / "samples.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            s = json.loads(line)
            if s.get("status", "accepted") == "accepted":
                samples[s["crop"]].append((s["section"], s["subsection"]))
    out, skipped = [], Counter()
    for line in (folder / "crops.jsonl").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        if r.get("synthetic"):
            skipped["synthetic"] += 1
            continue
        if keep is not None and r["id"] not in keep:
            skipped["other split"] += 1
            continue
        cand = pdf_candidates(r, pdfs)
        if not cand:
            skipped["unknown pdf"] += 1
            continue
        if cand & test:
            skipped["test pdf"] += 1  # never read
            continue
        f = folder / "ann" / f"{r['id']}.ann"
        if not f.is_file() or r["id"] not in samples:
            skipped["no truth or no accepted sample"] += 1
            continue
        pid = sorted(cand)[0]
        out.append({"id": r["id"], "ann": f.read_text(encoding="utf-8"), "pdf_id": pid if len(cand) == 1 else None,
                    "print_id": pdfs[pid]["print_id"] if len(cand) == 1 else None, "samples": samples[r["id"]],
                    "compases": r.get("compases") or [1]})
    return out, dict(skipped)


def _section_of() -> dict[str, str]:
    import yaml

    onto = yaml.safe_load((OCR / "dataset/ontology.yaml").read_text(encoding="utf-8"))
    return {sub: sec for sec, subs in onto["sections"].items() for sub in subs}


def parse_fonts(spec: str) -> tuple[list[str], np.ndarray]:
    """`"Leipzig:3,Bravura:3"` -> (names, probabilities). A bare name weighs 1; a weight 0 leaves the font out."""
    names, w = [], []
    for part in spec.split(","):
        if not part.strip():
            continue
        name, _, wt = part.partition(":")
        name = name.strip()
        if name not in FONTS:
            raise SystemExit(f"--fonts: {name!r} is not one of {FONTS}")
        weight = float(wt) if wt.strip() else 1.0
        if weight < 0:
            raise SystemExit(f"--fonts: a negative weight for {name}")
        if weight > 0:
            names.append(name)
            w.append(weight)
    if not names:
        raise SystemExit("--fonts: no font with a weight above 0")
    p = np.asarray(w, float)
    return names, p / p.sum()


def _staff_key(ann_text: str) -> tuple[tuple[str, ...], tuple[str, ...]] | None:
    """(pentagrama names, their clefs) of an annotation: what a neighbour must share with the crop."""
    from aitu_ocr.annotation import parse

    try:
        a = parse(ann_text)
        return tuple(st.name for st in a.staves), tuple(str(getattr(st, "clef", "")) for st in a.staves)
    except Exception:
        return None


def pick_neighbour(ann_text: str, sources: list[dict], rng: np.random.Generator, mutate=None) -> str | None:
    """The annotation of a neighbour compás: a real truth of `sources` with the same pentagramas (names) and, when
    one exists, the same clefs as `ann_text`; with chance MUTATED_NEIGHBOUR a mutation of it. None when no source has
    the same pentagramas."""
    key = _staff_key(ann_text)
    if key is None or not sources:
        return None
    same, near = [], []
    for k in range(len(sources)):
        sk = sources[k].get("staff_key")
        if sk is None:
            sk = sources[k]["staff_key"] = _staff_key(sources[k]["ann"]) or ()
        if sk and sk[0] == key[0]:
            (same if sk[1] == key[1] else near).append(k)
    pool = same or near
    if not pool:
        return None
    text = sources[pool[int(rng.integers(len(pool)))]]["ann"]
    if mutate is not None and rng.random() < MUTATED_NEIGHBOUR:
        try:
            m = mutate.mutate(text, rng)
            if _staff_key(m) and _staff_key(m)[0] == key[0]:
                text = m
        except Exception:
            pass
    return text


def drawn_neighbours(labels: dict) -> dict[str, bool]:
    """Which neighbours the image shows, from the labels: objects not in truth whose id starts with the neighbour mark
    `x` + measure id (`xm0...` left, `xm<n>...` right)."""
    out = {"left": False, "right": False}
    for o in labels.get("objects", []):
        oid = str(o.get("id", ""))
        if not o.get("in_truth") and oid.startswith("xm"):
            out["left" if oid.startswith("xm0") else "right"] = True
    return out


# ------------------------------------------------------------------ one image

class Refused(Exception):
    def __init__(self, reason: str, detail: str = ""):
        super().__init__(reason)
        self.reason, self.detail = reason, detail


def reason_of(problems) -> str:
    """A short reason for a failed check (the check's name and its message without notes and numbers)."""
    p = problems[0]
    m = re.sub(r"\b[A-G][#bnx]?-?[0-9](,[A-G][#bnx]?[0-9])*(:[0-9]+\.?)?|line [0-9]+|G[0-9]+|[0-9]+", "#", str(p.message))
    return f"{p.check}: {m[:70]}"


def draw(ann_text: str, rng: np.random.Generator, looks: dict, *, font: str, print_id: str, clean: bool = False,
         clutter: float = 0.0, sample_id: str = "", seed: int = 0, left: str | None = None,
         right: str | None = None, margin: float | None = None):
    """One synthetic crop of `ann_text` in `font` with the look and damage of `print_id`: (image, labels, truth text).
    `left`, `right`: the annotation of a neighbour compás drawn at that side (not in truth); `margin`: the cut around the
    compases in staff spaces (the engine's 1 by default). Raises `Refused`."""
    from aitu_ocr.synth import make as synth_make
    from aitu_ocr.synth import noise
    from aitu_ocr.synth.mei import Unsupported
    from aitu_ocr.synth.render import Look

    ref = noise.sample_ref(looks, rng, print_id)  # the real crop whose look this image copies
    lk = noise.sample_look(looks, rng, print_id, ref=ref)
    look = Look(**lk)
    plan = None
    if clutter > 0 and not clean:
        cm = _optional("clutter")
        if cm is not None:
            plan = cm.plan(ann_text, rng, clutter)
    if clean:  # no damage; the look (staff lines over Verovio's limit, heavy ink) stays
        params = noise.off_params()
        params["ink"] = noise.ink_params(looks, print_id, lk, ref)
        params["print_id"], params["look_crop"] = print_id, (ref or {}).get("id")
    else:
        params = noise.sample_params(looks, rng, print_id, look=lk, ref=ref)
    try:
        s = synth_make(ann_text, font=font, look=look, px_per_space=PX_PER_SPACE, seed=seed, clutter=plan,
                       sample_id=sample_id, left=left, right=right, **({"margin": margin} if margin else {}))
    except Unsupported as exc:
        raise Refused(f"unsupported: {re.sub(r'[0-9]+', '#', str(exc))[:70]}", str(exc)) from None
    except Exception as exc:  # an error of the engine on this input: refused, counted
        raise Refused(f"error: {type(exc).__name__}: {re.sub(r'[0-9]+', '#', str(exc))[:60]}", repr(exc)) from None
    if s.problems:
        raise Refused(reason_of(s.problems), "; ".join(str(p) for p in s.problems[:3]))
    image, labels = noise.apply(s.image, s.labels, params)
    labels["print_id"] = print_id
    labels["clean"] = bool(clean)
    if plan is not None:
        labels["clutter_density"] = clutter
    return image, labels, s.ann


def _ctx_line(ann: str) -> str:
    return next((ln.strip() for ln in ann.splitlines() if ln.strip().startswith("ctx")), "ctx U=treble L=bass key=0")


def make_one(i: int, cfg: dict) -> dict:
    """Image `i` of the set: a dict with `ok`, and the rows to write or the reason of the refusal."""
    rng = np.random.default_rng([cfg["seed"], i])
    sources, looks = _STATE["sources"], _STATE["looks"]
    kind = cfg["sources"][int(rng.integers(len(cfg["sources"])))]
    font = cfg["fonts"][int(rng.choice(len(cfg["fonts"]), p=cfg["font_p"]))]
    print_id = cfg["prints"][int(rng.integers(len(cfg["prints"])))]
    sid = f"{cfg['name']}-{i:06d}"
    src = None
    t0 = time.perf_counter()
    info = {"i": i, "id": sid, "font": font, "print_id": print_id, "source": kind}
    try:
        if kind == "compose":
            cm = _optional("compose")
            subs = list(cm.SUBSECTIONS)
            sub = subs[int(rng.integers(len(subs)))]
            ann = cm.compose(sub, rng)
            if "/" in sub:  # a slug `<section>/<subsection>`
                sec, name = sub.split("/", 1)
            else:
                sec, name = _STATE["section_of"].get(sub, "compuesto"), sub
            subsamples = [(sec, name)]
        else:
            src = sources[int(rng.integers(len(sources)))]
            ann = src["ann"]
            if kind == "mutate":
                ann = _optional("mutate").mutate(ann, rng)
            subsamples = src["samples"]
        info["subsections"] = [f"{a}/{b}" for a, b in subsamples]
        # the neighbours come from their own generator: the draws of the image above are the same with or without them
        nrng = np.random.default_rng([cfg["seed"], i, 1])
        nb: dict[str, str | None] = {"left": None, "right": None}
        if cfg["neighbours"] > 0 and not cfg["clean"] and _STATE["sources"]:
            for side in ("left", "right"):
                if nrng.random() < cfg["neighbours"]:
                    nb[side] = pick_neighbour(ann, _STATE["sources"], nrng, _optional("mutate") if "mutate" in cfg["sources"] else None)
        margin = float(nrng.uniform(*NEIGHBOUR_MARGIN))
        kw = dict(font=font, print_id=print_id, clean=cfg["clean"], clutter=cfg["clutter"], sample_id=sid, seed=int(cfg["seed"]))
        state = copy.deepcopy(rng.bit_generator.state)
        retried = False
        if nb["left"] or nb["right"]:
            try:
                image, labels, truth = draw(ann, rng, looks, left=nb["left"], right=nb["right"], margin=margin, **kw)
            except Refused as exc:  # once more without the neighbours before it is refused
                info["neighbour_refusal"] = exc.reason
                retried = True
                rng.bit_generator.state = state
                image, labels, truth = draw(ann, rng, looks, **kw)
        else:
            image, labels, truth = draw(ann, rng, looks, **kw)
        shown = {"left": False, "right": False} if retried else drawn_neighbours(labels)
    except Refused as exc:
        return {**info, "ok": False, "reason": exc.reason, "detail": exc.detail[:300],
                "source_crop": src["id"] if src else None}
    except Exception as exc:  # a mutation or composition that broke: refused, counted
        return {**info, "ok": False, "reason": f"source error: {type(exc).__name__}", "detail": repr(exc)[:300],
                "source_crop": src["id"] if src else None}
    h, w = image.shape
    labels["neighbours"] = shown
    labels.update(id=sid, synthetic=True, source=kind, source_crop=src["id"] if src else None, font=font, seed=int(cfg["seed"]),
                  index=i)
    out = Path(cfg["out"])
    from PIL import Image

    Image.fromarray(image).save(out / "images" / f"{sid}.png", optimize=False, compress_level=3)
    (out / "labels" / f"{sid}.json").write_text(json.dumps(labels), encoding="utf-8")
    (out / "ann" / f"{sid}.ann").write_text(truth, encoding="utf-8")
    n_comp = len(src["compases"]) if src else 1
    crop = {"id": sid, "pdf": "synthetic", "page": 0, "dpi": 0, "box": [0, 0, w, h], "linea_box": [0, 0, w, h], "linea": 0,
            "compases": list(range(1, n_comp + 1)), "ctx": _ctx_line(truth), "image": f"{sid}.png", "linea_image": f"{sid}.png",
            "synthetic": True, "source": kind, "source_crop": src["id"] if src else None,
            "source_print": src["print_id"] if src else None, "font": font, "look_print": print_id, "seed": int(cfg["seed"]),
            "index": i, "engine": "verovio", "px_per_space": PX_PER_SPACE, "clean": cfg["clean"], "neighbours": shown}
    samples = [{"id": f"{sid}#{sub}", "crop": sid, "section": sec, "subsection": sub, "synthetic": True}
               for sec, sub in dict.fromkeys(subsamples)]
    classes = Counter(o["cls"] for o in labels.get("objects", []) if o.get("in_truth"))
    other = Counter(o["cls"] for o in labels.get("objects", []) if not o.get("in_truth"))
    return {**info, "ok": True, "crop": crop, "samples": samples, "classes": dict(classes), "other": dict(other), "neighbours": shown, "retried": retried,
            "seconds": time.perf_counter() - t0}


_STATE: dict = {}


def _init(cfg: dict) -> None:
    import cv2

    cv2.setNumThreads(1)
    from aitu_ocr.synth import noise

    _STATE["looks"] = noise.load_looks(cfg.get("looks"))
    _STATE["sources"], _ = load_sources(Path(cfg["dataset"]), cfg.get("only_split")) if cfg["need_sources"] else ([], {})
    _STATE["section_of"] = _section_of() if "compose" in cfg["sources"] else {}


def make_set(out: Path, n: int, dataset: Path, sources: list[str], seed: int, *, clean: bool = False, clutter: float = 0.0,
             workers: int = 4, max_tries: float = 3.0, looks: str | None = None, neighbours: float = DEFAULT_NEIGHBOURS,
             fonts: str = DEFAULT_FONTS, only_split: str | None = None, log=print) -> dict:
    t_start = time.perf_counter()
    for s in sources:
        if s not in ("truth", "mutate", "compose"):
            raise SystemExit(f"--source: truth, mutate or compose, not {s!r}")
    missing = [s for s in sources if s in ("mutate", "compose") and _optional(s) is None]
    if missing:
        log(f"modules not there yet, sources dropped: {missing}")
        sources = [s for s in sources if s not in missing]
        if not sources:
            raise SystemExit("no source left")
    if clutter > 0 and _optional("clutter") is None:
        log("aitu_ocr.synth.clutter is not there yet: no clutter")
        clutter = 0.0
    from aitu_ocr.synth import noise

    font_names, font_p = parse_fonts(fonts)
    lk = noise.load_looks(looks)
    srcs, skipped = load_sources(dataset, only_split) if set(sources) & {"truth", "mutate"} else ([], {})
    if set(sources) & {"truth", "mutate"} and not srcs:
        raise SystemExit(f"{dataset}: no annotation may be read (left out: {skipped})")
    for sub in ("images", "labels", "ann"):
        (out / sub).mkdir(parents=True, exist_ok=True)
    cfg = {"out": str(out), "dataset": str(dataset), "sources": sources, "seed": seed, "clean": clean, "clutter": clutter,
           "prints": sorted(lk["prints"]), "name": out.name, "need_sources": bool(set(sources) & {"truth", "mutate"}),
           "looks": looks, "neighbours": float(neighbours), "fonts": font_names, "font_p": [float(x) for x in font_p],
           "fonts_spec": fonts, "only_split": only_split}
    results: list[dict] = []
    made = 0
    limit = int(max(n * max_tries, n + 10))
    batch = max(workers * 8, 16)
    i = 0
    if workers > 1:
        from concurrent.futures import ProcessPoolExecutor

        ex = ProcessPoolExecutor(max_workers=workers, initializer=_init, initargs=(cfg,))
        run = lambda idx: list(ex.map(make_one, idx, [cfg] * len(idx), chunksize=4))
    else:
        _init(cfg)
        ex = None
        run = lambda idx: [make_one(j, cfg) for j in idx]
    try:
        while made < n and i < limit:
            idx = list(range(i, min(i + batch, limit)))
            i = idx[-1] + 1
            for r in run(idx):
                if r["ok"] and made >= n:  # past the count: drop the extra image
                    for sub, ext in (("images", "png"), ("labels", "json"), ("ann", "ann")):
                        (out / sub / f"{r['id']}.{ext}").unlink(missing_ok=True)
                    continue
                results.append(r)
                made += r["ok"]
            log(f"{made}/{n} made, {sum(not r['ok'] for r in results)} refused, {time.perf_counter() - t_start:.0f} s")
    finally:
        if ex is not None:
            ex.shutdown()
    ok = [r for r in results if r["ok"]]
    with open(out / "crops.jsonl", "w", encoding="utf-8") as f:
        for r in ok:
            f.write(json.dumps(r["crop"]) + "\n")
    with open(out / "samples.jsonl", "w", encoding="utf-8") as f:
        for r in ok:
            for s in r["samples"]:
                f.write(json.dumps(s) + "\n")
    refused = Counter(r["reason"] for r in results if not r["ok"])
    classes: Counter = Counter()
    other: Counter = Counter()
    for r in ok:
        classes.update(r["classes"])
        other.update(r.get("other", {}))
    secs = [r["seconds"] for r in ok]
    stats = {
        "made": len(ok), "asked": n, "tried": len(results), "refused": sum(refused.values()),
        "refused_by_reason": dict(refused.most_common()),
        "refused_examples": {k: next(r["detail"] for r in results if not r["ok"] and r["reason"] == k) for k in refused},
        "per_font": dict(Counter(r["font"] for r in ok)),
        "neighbours_left": sum(r["neighbours"]["left"] for r in ok), "neighbours_right": sum(r["neighbours"]["right"] for r in ok),
        "neighbours_both": sum(r["neighbours"]["left"] and r["neighbours"]["right"] for r in ok),
        "neighbours_dropped_after_refusal": sum(r["retried"] for r in ok),
        "neighbour_refusal_reasons": dict(Counter(r["neighbour_refusal"] for r in results if r.get("neighbour_refusal")).most_common()), "per_print_look": dict(sorted(Counter(r["print_id"] for r in ok).items())),
        "per_source": dict(Counter(r["source"] for r in ok)),
        "per_subsection": dict(Counter(s for r in ok for s in r["subsections"]).most_common()),
        "objects_per_class": dict(classes.most_common()),
        "objects_not_in_truth_per_class": dict(other.most_common()),  # clutter, neighbours, the system's start
        "seconds_per_image_worker": round(float(np.mean(secs)), 4) if secs else None,
        "seconds_wall": round(time.perf_counter() - t_start, 1), "workers": workers,
        "seconds_wall_per_image": round((time.perf_counter() - t_start) / max(len(ok), 1), 4),
        "config": {k: v for k, v in cfg.items() if k not in ("prints",)}, "n_prints": len(cfg["prints"]),
        "sources_left_out": skipped, "n_source_crops": len(srcs),
    }
    (out / "stats.json").write_text(json.dumps(stats, indent=1), encoding="utf-8")
    return stats


# ------------------------------------------------------------------ the labels sit on the ink

def ink_check(image: np.ndarray, labels: dict, dark: int = 128) -> dict:
    """For the heads in truth: is the centre on dark ink (a filled head) or inside a ring of ink (a hollow head or a
    redonda: ink left and right and above and below the centre within the box)? For the stems in truth: is there a
    dark vertical run, a column within the box (+-1 px) dark over at least 75 % of the stem's height? Counts."""
    h, w = image.shape
    ink = image < dark
    res = Counter()
    bad = []
    for o in labels.get("objects", []):
        if not o.get("in_truth"):
            continue
        if o["cls"].startswith("head_"):
            cx, cy = o["c"]
            x, y = int(round(cx)), int(round(cy))
            if not (0 <= x < w and 0 <= y < h):
                continue
            res["heads"] += 1
            ok = bool(ink[max(0, y - 1):y + 2, max(0, x - 1):x + 2].mean() >= 0.5)
            if not ok:
                x0, y0, x1, y1 = (int(round(v)) for v in o["box"])
                row, col = ink[y, max(0, x0 - 1):min(w, x1 + 2)], ink[max(0, y0 - 1):min(h, y1 + 2), x]
                xr, yr = x - max(0, x0 - 1), y - max(0, y0 - 1)
                ok = bool(row[:xr].any() and row[xr:].any() and col[:yr].any() and col[yr:].any())
            res["heads_ok"] += ok
            if not ok:
                bad.append(("head", o.get("id"), [round(cx, 1), round(cy, 1)]))
        elif o["cls"] == "stem":
            x0, y0, x1, y1 = o["box"]
            a, z = max(0, int(np.floor(x0)) - 1), min(w, int(np.ceil(x1)) + 2)
            b, e = max(0, int(round(y0))), min(h, int(round(y1)))
            if z <= a or e - b < 3:
                continue
            res["stems"] += 1
            ok = bool(ink[b:e, a:z].mean(axis=0).max() >= 0.75)
            res["stems_ok"] += ok
            if not ok:
                bad.append(("stem", o.get("id"), [round(v, 1) for v in o["box"]]))
    return {**res, "bad": bad}


def verify_ink(folder: Path, limit: int = 200) -> dict:
    from PIL import Image

    ids = sorted(p.stem for p in (folder / "labels").glob("*.json"))[:limit]
    tot = Counter()
    bad = []
    for sid in ids:
        lab = json.loads((folder / "labels" / f"{sid}.json").read_text())
        img = np.asarray(Image.open(folder / "images" / f"{sid}.png").convert("L"))
        r = ink_check(img, lab)
        bad += [(sid, *b) for b in r.pop("bad")]
        tot.update(r)
    out = {"images": len(ids), **tot,
           "heads_share": round(tot["heads_ok"] / max(tot["heads"], 1), 5),
           "stems_share": round(tot["stems_ok"] / max(tot["stems"], 1), 5), "bad_examples": bad[:30]}
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path)
    ap.add_argument("--n", type=int, default=100)
    ap.add_argument("--dataset", type=Path, default=Path("/mnt/ssd2/aimpromptu/ocr/runs/phase4/pilot-snapshot"))
    ap.add_argument("--source", default="truth", help="truth[,mutate][,compose]")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--clean", action="store_true", help="no damage, no clutter")
    ap.add_argument("--clutter", type=float, default=0.0, help="clutter density 0..1 (aitu_ocr.synth.clutter)")
    ap.add_argument("--neighbours", type=float, default=DEFAULT_NEIGHBOURS,
                    help="chance, per side, of a neighbour compás at the edge of the cut (not in truth)")
    ap.add_argument("--fonts", default=DEFAULT_FONTS, help='weights of the fonts, "Leipzig:3,Bravura:3,..."')
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--looks", default=None, help="another looks.json")
    ap.add_argument("--verify-ink", type=Path, default=None, help="a set: check that the labels sit on the ink")
    ap.add_argument("--only-split", default=None, help="sources only from this split of <dataset>/splits.csv (train)")
    ap.add_argument("--limit", type=int, default=200)
    a = ap.parse_args(argv)
    if a.verify_ink:
        print(json.dumps(verify_ink(a.verify_ink, a.limit), indent=1))
        return 0
    if a.out is None:
        ap.error("--out is needed")
    if a.workers > 4:
        ap.error("at most 4 workers")
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    st = make_set(a.out, a.n, a.dataset, [s.strip() for s in a.source.split(",") if s.strip()], a.seed, clean=a.clean,
                  clutter=a.clutter, workers=a.workers, looks=a.looks, neighbours=a.neighbours, fonts=a.fonts, only_split=a.only_split)
    print(json.dumps({k: st[k] for k in ("made", "refused", "refused_by_reason", "seconds_wall_per_image",
                                          "seconds_per_image_worker")}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
