"""The Octavas detector on FULL líneas (``det/README.md`` section 5, "Full línea first"): the page is drawn once, every línea cut at 24 px per staff space (``det.lineas.cut_page``), the detector runs on
the whole línea with the staff lines of the Phase 1 segmenter, and

1. **as a crop** (``--split val``): what lies inside the box of every pasajes crop of the split is shifted into the crop's pixels (the crop is found inside the línea by the pixel grids and checked by the
   normalised correlation, as ``det.lineas_measure``), written to ``<out>/crops-lineas-<split>/<crop>.json`` and measured by ``measure.py`` on whole crops. An octava cut by the crop's border keeps its
   ends at the border (its ``has_start`` / ``has_end`` false), as the truth's does;
2. **free** (``--free-pdfs a,b --n-lineas 100``): ``n`` random líneas of TRAIN-split pages of PDFs left out of the training (use the run trained with ``--hold-pdfs``): no truth, every octava found is
   written, with the dropped ones, for the eye (``sheet.py --lineas``).

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m lab.granular.det.octavas.measure_lineas --run r1 --split val [--device cuda] [--thr 0.4] [--out DIR]
    ... --run h1 --free-pdfs debussy__full_works,liszt__rhapsodies,rachmaninoff__preludes,chopin__archive__polonaises --n-lineas 100

``--split test`` refuses without ``--read-test-once``. Writes ``lineas-<split>/<línea>.json`` (+ ``.png``), ``crops-lineas-<split>/``, ``metrics-lineas-<split>.json``."""
from __future__ import annotations
import argparse, json, random, sys, time
from collections import defaultdict
from pathlib import Path
import cv2, numpy as np
from . import known as K, measure as M, predict as P, rules as R
from .. import lineas as L
from ..lineas_measure import find_linea, check_alignment, crop_rows, CROPS_DIR
from ... import tiles as T

OUT = K.G / "det" / "octavas"
SP = 24.0


def to_crop(pred: dict, shift, size) -> dict:
    """the octavas of a línea in the pixels of a crop: kept when at least 30 % of the line lies inside the crop; the line is cut at the crop's border (an end cut = ``has_start`` / ``has_end`` false)"""
    dx, dy = shift; W, H = size; out = []; mv = lambda b: [round(b[0] - dx, 1), round(b[1] - dy, 1), round(b[2] - dx, 1), round(b[3] - dy, 1)]
    for o in pred["octavas"]:
        b = mv(o["linea"])
        if b[3] < 0 or b[1] > H: continue
        ln = max(1.0, b[2] - b[0]); ov = min(b[2], W) - max(b[0], 0)
        if ov < max(1.5 * SP, 0.3 * min(ln, W)): continue
        n = mv(o["numero"]) if o.get("numero") else None
        if n is not None and (n[2] <= 0 or n[0] >= W or n[3] <= 0 or n[1] >= H): n = None
        hs = o["has_start"] and b[0] >= 0 and n is not None; he = o["has_end"] and b[2] <= W
        out.append({**o, "linea": [max(0.0, b[0]), b[1], min(float(W), b[2]), b[3]], "numero": n, "has_start": bool(hs), "has_end": bool(he), "linea_pentagrama": o["pentagrama"], "pentagrama": None})
    return {"octavas": out, "dropped": []}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--run", required=True); ap.add_argument("--split", default="val", choices=("train", "val", "test")); ap.add_argument("--device", default="cuda"); ap.add_argument("--thr", type=float, default=0.4)
    ap.add_argument("--out", default=""); ap.add_argument("--threads", type=int, default=4); ap.add_argument("--read-test-once", action="store_true"); ap.add_argument("--free-pdfs", default=""); ap.add_argument("--n-lineas", type=int, default=100)
    ap.add_argument("--find-staffs", action="store_true"); ap.add_argument("--seed", type=int, default=0); ap.add_argument("--max-lineas", type=int, default=0, help="stop after this many líneas (timing runs)")
    a = ap.parse_args(argv)
    if a.split == "test" and not a.read_test_once:
        print("refused: granular test is read once, by the orchestrator (--read-test-once)", file=sys.stderr); return 2
    import torch
    from aitu_ocr.segment import load_page, crop_box
    import pymupdf
    torch.set_num_threads(a.threads); cv2.setNumThreads(1)
    free = tuple(x for x in a.free_pdfs.split(",") if x); tag = "free" if free else a.split
    base = Path(a.out) if a.out else OUT / a.run.replace(",", "+"); (base / f"lineas-{tag}").mkdir(parents=True, exist_ok=True); (base / f"crops-lineas-{tag}").mkdir(parents=True, exist_ok=True)
    rows = crop_rows(); det = P.Detector(a.run, a.device)
    if free:
        allc = [c for c in K.crops_of("train") if c.split("__p0")[0] in free]; seen = {}; 
        for c in allc: seen.setdefault((rows[c]["pdf"], rows[c]["page"], rows[c]["linea"]), c)
        keys = sorted(seen); random.Random(a.seed).shuffle(keys); crops = [seen[k] for k in keys[:a.n_lineas]]
    else: crops = K.crops_of(a.split)
    by_page = defaultdict(list)
    for c in crops: by_page[(rows[c]["pdf"], rows[c]["page"])].append(c)
    from collections import Counter; viol = Counter(); n_items = 0; cache = {}; align = {}; t_det = 0.0; t_draw = 0.0; n_lin = 0; skipped = []; n_found = 0; dropped_why = defaultdict(int)
    for (pdf, page), cs in sorted(by_page.items()):
        try: seg = load_page(pdf, page)
        except Exception as e:  # noqa
            skipped += [(c, repr(e)) for c in cs]; continue
        want = {c: find_linea(seg, rows[c]["box_pt"], rows[c]["linea"]) for c in cs}
        lineas, td = L.cut_page(pdf, page, "page", only={v for v in want.values() if v is not None}, seg=seg); t_draw += td; by_idx = {ln.linea: ln for ln in lineas}
        for ln in lineas:
            if a.max_lineas and n_lin >= a.max_lineas: break
            sl = next((q for q in seg.lineas if q.index == ln.linea), None)
            stf = R.staffs_from_seg(sl, ln.zoom, ln.origin, ln.img.shape[1]) if (sl is not None and sl.pentagramas and not a.find_staffs) else None
            t0 = time.perf_counter(); pred = det.detect(ln.img, stf); t_det += time.perf_counter() - t0; n_lin += 1; n_found += sum(1 for o in pred["octavas"] if o["score"] >= a.thr)
            for d in pred["dropped"]: dropped_why[d["why"]] += 1
            stf_used = stf if stf is not None else R.find_staffs(ln.img); vv = R.check_pred(pred, ln.img, stf_used, a.thr); viol.update(x["rule"] for x in vv); n_items += sum(1 for o in pred["octavas"] if o["score"] >= a.thr)
            if vv: pred["violations"] = vv
            cache[(pdf, page, ln.linea)] = (ln, pred)
            (base / f"lineas-{tag}" / f"{ln.name}.json").write_text(json.dumps({**pred, "size": list(ln.size), "origin": list(ln.origin)})); cv2.imwrite(str(base / f"lineas-{tag}" / f"{ln.name}.png"), ln.img)
        if free: continue
        for c in cs:
            r = rows[c]; ln = by_idx.get(want[c])
            if ln is None or (pdf, page, ln.linea) not in cache: skipped.append((c, "no línea")); continue
            crop_img = cv2.imread(str(CROPS_DIR / r["image"]), cv2.IMREAD_GRAYSCALE); cb = r["box_pt"]
            try:
                ex = crop_box(seg, want[c], r["compases"][0] if len(r["compases"]) == 1 else (r["compases"][0], r["compases"][-1]), 1.0)
                if max(abs(x - y) for x, y in zip(ex, cb)) < 0.15: cb = ex
            except IndexError: pass
            crop_origin = tuple((pymupdf.Rect(*cb) * pymupdf.Matrix(ln.zoom, ln.zoom)).irect[:2]); nominal = L.shift_of(ln.origin, crop_origin)
            at_nom, best, bo = check_alignment(crop_img, ln.img, nominal); used = nominal if (at_nom is not None and at_nom >= best - 1e-3) else bo
            align[c] = {"linea": ln.linea, "ncc": at_nom, "ncc_best": best, "used": list(used)}
            (base / f"crops-lineas-{tag}" / f"{c}.json").write_text(json.dumps(to_crop(cache[(pdf, page, ln.linea)][1], used, (crop_img.shape[1], crop_img.shape[0]))))
    res = {"tag": tag, "thr": a.thr, "run": a.run, "lineas": n_lin, "octavas_found": n_found, "dropped_by_rules": dict(dropped_why), "rule_checks": {"items_checked": n_items, "violations": dict(viol)}, "skipped": skipped[:10], "n_skipped": len(skipped),
           "timing": {"lineas": n_lin, "detect_s_per_linea": round(t_det / max(1, n_lin), 4), "draw_s_total": round(t_draw, 1), "device": a.device, "mean_linea_px": int(np.mean([v[0].img.size for v in cache.values()])) if cache else 0}}
    if not free:
        acc, missing = M.measure(base / f"crops-lineas-{tag}", a.split, a.thr, tiles=False, ids=set(align)); res.update(crops_aligned=len(align), as_crops={"missing_pred": missing, **acc.summary()})
        with open(base / f"errors-lineas-{tag}.jsonl", "w") as f:
            for e in acc.errors: f.write(json.dumps(e) + "\n")
        with open(base / f"unknowns-lineas-{tag}.jsonl", "w") as f:
            for e in acc.unknowns: f.write(json.dumps(e) + "\n")
    (base / f"metrics-lineas-{tag}.json").write_text(json.dumps(res, indent=1))
    print(f"lineas {n_lin}, octavas found {n_found}, skipped {len(skipped)}; detect {res['timing']['detect_s_per_linea']} s/linea on {a.device}; dropped by rules {dict(dropped_why)}; rule checks over {n_items} octavas: violations {dict(viol)}")
    if not free:
        S = res["as_crops"]; print("  as crops:", {k: S[k] for k in ("all",)}, "ends", {k: (round(v, 2) if isinstance(v, float) else v) for k, v in S["ends_sp"].items()}, "reasons", S["wrong_reasons"])
        for k in M.KINDS:
            r = S[k]
            if r["truth"] or r["pred_right"] + r["pred_wrong"]: print(f"  {k}: truth {r['truth']} right {r['right']} wrong {r['wrong']} missed {r['missed']} recall {r['recall']} precision {r['precision']} (pred r/w/u {r['pred_right']}/{r['pred_wrong']}/{r['pred_unknown']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
