"""The Puntillos y numeros detector on FULL líneas (the user, 2026-12-10; ``det/README.md`` section 5): the page is drawn once, every línea cut at 24 px per staff space (``det.lineas.cut_page``), the finished
detectors (grupos g234 for the heads and grupos, silencios r3+r5+r6) and this detector run on the whole línea (its staff lines = the segmenter's), and what lies inside the box of every pasajes crop of the split is shifted
into the crop's pixels (found inside the línea by the pixel grids and checked by the normalised correlation, as ``det.lineas_measure``), written to ``<out>/crops-<split>/<crop>.json`` and measured by ``measure.py`` on whole
crops (right / error / unknown per subgrupo). Also written: ``lineas-<split>/<línea>.json`` + ``.png`` (what the detector saw and predicted, the context included) for looking at what is predicted there.

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m lab.granular.det.puntillos.measure_lineas --run p1 --split val [--device cuda] [--thr 0.5] [--only-pdfs a,b] [--out DIR]

Only the crops of the granular split ``--split`` are used (``test`` refuses without ``--read-test-once``)."""
from __future__ import annotations
import argparse, json, sys, time
from collections import Counter, defaultdict
from pathlib import Path
import cv2, numpy as np
from . import known as K, measure as M, predict as P, rules as R
from .. import lineas as L
from ..lineas_measure import find_linea, check_alignment, crop_rows, CROPS_DIR
from ... import tiles as T

OUT = K.G / "det" / "puntillos"
SP = 24.0


def to_crop(pred: dict, shift, size) -> dict:
    """the detections of a línea in the pixels of a crop: kept when their centre lies inside the crop; ``head`` / ``grupo`` / ``bracket`` shifted"""
    dx, dy = shift; W, H = size
    mv = lambda b: None if b is None else [round(b[0] - dx, 1), round(b[1] - dy, 1), round(b[2] - dx, 1), round(b[3] - dy, 1)]
    inside = lambda b: 0 <= (b[0] + b[2]) / 2 < W and 0 <= (b[1] + b[3]) / 2 < H
    pun = [{**p, "box": mv(p["box"]), "head": mv(p["head"]), "pentagrama": None} for p in pred["puntillos"] if inside(mv(p["box"]))]
    num = [{**n, "box": mv(n["box"]), "bracket": mv(n["bracket"]), "grupo": mv(n["grupo"]), "pentagrama": None} for n in pred["numeros"] if inside(mv(n["box"]))]
    return {"puntillos": pun, "numeros": num, "dropped": []}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--run", required=True); ap.add_argument("--split", default="val", choices=("train", "val", "test")); ap.add_argument("--device", default="cuda")
    ap.add_argument("--thr", type=float, default=0.5); ap.add_argument("--only-pdfs", default=""); ap.add_argument("--out", default=""); ap.add_argument("--threads", type=int, default=3)
    ap.add_argument("--digits", default="d2"); ap.add_argument("--numclf", default="c2"); ap.add_argument("--find-staffs", action="store_true"); ap.add_argument("--read-test-once", action="store_true"); ap.add_argument("--max-lineas", type=int, default=0); ap.add_argument("--only-crops", default="")
    a = ap.parse_args(argv)
    if a.split == "test" and not a.read_test_once:
        print("refused: granular test is read once, by the orchestrator (--read-test-once)", file=sys.stderr); return 2
    import torch
    from aitu_ocr.segment import load_page, crop_box
    import pymupdf
    from .context import Context
    torch.set_num_threads(a.threads); cv2.setNumThreads(1)
    base = Path(a.out) if a.out else OUT / a.run.replace(",", "+"); (base / f"lineas-{a.split}").mkdir(parents=True, exist_ok=True); (base / f"lineas-crops-{a.split}").mkdir(parents=True, exist_ok=True)
    rows = crop_rows(); pdfs = tuple(x for x in a.only_pdfs.split(",") if x)
    crops = [c for c in K.crops_of(a.split) if not pdfs or c.split("__p0")[0] in pdfs]
    if a.only_crops: crops = [c for c in crops if c in set(a.only_crops.split(","))]
    det = P.Detector(a.run, a.device, digits=a.digits, numclf=a.numclf); ctx = Context(a.device); by_page = defaultdict(list)
    for c in crops: by_page[(rows[c]["pdf"], rows[c]["page"])].append(c)
    cache: dict = {}; align = {}; n_items = 0; line_viol = Counter(); line_dropped = Counter(); t_det = 0.0; n_lin = 0; skipped = []
    for (pdf, page), cs in sorted(by_page.items()):
        try: seg = load_page(pdf, page)
        except Exception as e:  # noqa
            skipped += [(c, repr(e)) for c in cs]; continue
        want = {c: find_linea(seg, rows[c]["box_pt"], rows[c]["linea"]) for c in cs}
        lineas, td = L.cut_page(pdf, page, "page", only={v for v in want.values() if v is not None}, seg=seg)
        by_idx = {ln.linea: ln for ln in lineas}
        for ln in lineas:
            if a.max_lineas and n_lin >= a.max_lineas: break
            sl = next((q for q in seg.lineas if q.index == ln.linea), None)
            stf = R.staffs_from_seg(sl, ln.zoom, ln.origin, ln.img.shape[1]) if (sl is not None and sl.pentagramas and not a.find_staffs) else None
            t0 = time.perf_counter(); cx = ctx.of(ln.img); pred = det.detect(ln.img, stf, cx); t_det += time.perf_counter() - t0; n_lin += 1
            stf_used = stf if stf is not None else R.find_staffs(ln.img)
            sel = {"puntillos": [p for p in pred["puntillos"] if p["score"] >= a.thr], "numeros": [n for n in pred["numeros"] if n["score"] >= M.THR_NUM]}
            vv = R.check_pred(sel, ln.img, stf_used)
            n_items += len(sel["puntillos"]) + len(sel["numeros"]); line_viol.update(v["rule"] for v in vv); line_dropped.update(d["rule"] for d in pred["dropped"] if d["score"] >= a.thr)
            cache[(pdf, page, ln.linea)] = (ln, pred)
            (base / f"lineas-{a.split}" / f"{ln.name}.json").write_text(json.dumps({**pred, "context": cx, "size": list(ln.size), "origin": list(ln.origin)})); cv2.imwrite(str(base / f"lineas-{a.split}" / f"{ln.name}.png"), ln.img)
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
            (base / f"lineas-crops-{a.split}" / f"{c}.json").write_text(json.dumps(to_crop(cache[(pdf, page, ln.linea)][1], used, (crop_img.shape[1], crop_img.shape[0]))))
    errs, unk = [], []
    acc, missing = M.measure(base / f"lineas-crops-{a.split}", a.split, a.thr, errs, unk, False, pdfs, only_crops=set(align))
    res = {"split": a.split, "thr": a.thr, "run": a.run, "lineas": n_lin, "crops_aligned": len(align), "skipped": skipped[:10], "n_skipped": len(skipped), "as_crops": {"missing_pred": missing, "subgrupos": M.summarise(acc)},
           "rule_checks_on_lineas": {"items_checked": n_items, "violations": dict(line_viol), "dropped_by_rules": dict(line_dropped)},
           "timing": {"lineas": n_lin, "detect_s_per_linea": round(t_det / max(1, n_lin), 4), "device": a.device}}
    (base / f"metrics-lineas-{a.split}.json").write_text(json.dumps(res, indent=1))
    with open(base / f"errors-lineas-{a.split}.jsonl", "w") as f:
        for e in errs: f.write(json.dumps(e) + "\n")
    with open(base / f"unknowns-lineas-{a.split}.jsonl", "w") as f:
        for e in unk: f.write(json.dumps(e) + "\n")
    M.show("lineas as crops", {"split": a.split, "thr": a.thr, "missing_pred": missing, "subgrupos": res["as_crops"]["subgrupos"]})
    print(f"lineas {n_lin}, crops aligned {len(align)}, skipped {len(skipped)}; detect {res['timing']['detect_s_per_linea']} s/linea on {a.device}; rule checks on the líneas: {res['rule_checks_on_lineas']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
