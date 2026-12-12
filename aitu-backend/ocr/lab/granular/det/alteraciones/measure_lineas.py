"""The Alteraciones detector on FULL líneas (the user, 2026-12-10; ``det/README.md`` section 5): the page is drawn once, every línea cut at 24 px per staff space (``det.lineas.cut_page``), the detector runs on the
whole línea (the pentagramas of the Phase 1 segmenter, an allowed input) and what lies inside the box of every pasajes crop of the split is shifted into the crop's pixels (the crop is found inside the línea by the
pixel grids and checked by the normalised correlation, as ``det.lineas_measure``), written to ``<out>/crops-<split>/<crop>.json`` and measured by ``measure.py`` on whole crops (right / wrong / unknown).
The armaduras the signs are checked against are those of the Claves and Armadura detector on the same línea (``--claves-dir``: its ``lineas-<split>/<línea>.json``; none = run ``Detector("r3,r4")`` here).

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m lab.granular.det.alteraciones.measure_lineas --run r1 --split val [--device cuda] [--thr 0.4] [--out DIR] [--claves-dir DIR]

Only the crops of the granular split ``--split`` are used (``test`` refuses without ``--read-test-once``). Writes ``lineas-<split>/<línea>.json``, ``crops-<split>/`` and ``metrics-lineas-<split>.json``."""
from __future__ import annotations
import argparse, json, sys, time
from collections import Counter, defaultdict
from pathlib import Path
import cv2, numpy as np
from . import known as K, measure as M, predict as P, rules as R
from .. import lineas as L
from ..lineas_measure import find_linea, check_alignment, crop_rows, CROPS_DIR
from ... import tiles as T

OUT = K.G / "det" / "alteraciones"
SP = 24.0


def to_crop(pred: dict, shift, size) -> dict:
    """the signs of a línea in the pixels of a crop: kept when at least 80 % of the box lies inside the crop (the truth's boxes are whole in the crop); ``pentagrama`` is the línea's"""
    dx, dy = shift; W, H = size
    mv = lambda b: [round(b[0] - dx, 1), round(b[1] - dy, 1), round(b[2] - dx, 1), round(b[3] - dy, 1)]
    share = lambda b: max(0.0, min(b[2], W) - max(b[0], 0)) * max(0.0, min(b[3], H) - max(b[1], 0)) / max(1e-9, (b[2] - b[0]) * (b[3] - b[1]))
    al = []
    for a in pred["alteraciones"]:
        b = mv(a["box"])
        if share(b) >= 0.8: al.append({**a, "box": b, "linea_pentagrama": a["pentagrama"], "pentagrama": None})
    return {"alteraciones": al, "dropped": [{**d, "box": mv(d["box"])} for d in pred["dropped"] if share(mv(d["box"])) >= 0.8], "arm": [{"box": mv(x["box"])} for x in pred.get("arm", [])]}


def arm_from_file(p: Path, thr=P.ARM_THR):
    if not p.is_file(): return None
    d = json.load(open(p)); out = []
    for a in d.get("armaduras", []):
        if a["score"] < thr: continue
        out.append({"box": a["box"]}); out += [{"box": s["box"]} for s in a["signs"]]
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--run", required=True); ap.add_argument("--split", default="val", choices=("train", "val", "test")); ap.add_argument("--device", default="cuda")
    ap.add_argument("--thr", type=float, default=0.4); ap.add_argument("--only-pdfs", default=""); ap.add_argument("--out", default=""); ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--claves-dir", default="/mnt/ssd2/aimpromptu/ocr/granular/det/claves/final"); ap.add_argument("--read-test-once", action="store_true"); ap.add_argument("--max-lineas", type=int, default=0)
    ap.add_argument("--only-crops", default=""); ap.add_argument("--live-claves", action="store_true", help="run the Claves detector on every línea here (and time it) instead of reading its files")
    a = ap.parse_args(argv)
    if a.split == "test" and not a.read_test_once:
        print("refused: granular test is read once, by the orchestrator (--read-test-once)", file=sys.stderr); return 2
    import torch
    from aitu_ocr.segment import load_page, crop_box
    import pymupdf
    torch.set_num_threads(a.threads); cv2.setNumThreads(1)
    base = Path(a.out) if a.out else OUT / a.run.replace(",", "+"); (base / f"lineas-{a.split}").mkdir(parents=True, exist_ok=True); (base / f"crops-{a.split}").mkdir(parents=True, exist_ok=True)
    rows = crop_rows(); pdfs = tuple(x for x in a.only_pdfs.split(",") if x)
    crops = [c for c in K.crops_of(a.split) if not pdfs or c.split("__p0")[0] in pdfs]
    if a.only_crops: crops = [c for c in crops if c in set(a.only_crops.split(","))]
    det = P.Detector(a.run, a.device); by_page = defaultdict(list)
    for c in crops: by_page[(rows[c]["pdf"], rows[c]["page"])].append(c)
    cache: dict = {}; align = {}; n_items = 0; line_viol = Counter(); line_dropped = Counter(); t_det = 0.0; t_arm = 0.0; t_draw = 0.0; n_lin = 0; skipped = []; n_arm_file = 0
    for (pdf, page), cs in sorted(by_page.items()):
        try: seg = load_page(pdf, page)
        except Exception as e:  # noqa
            skipped += [(c, repr(e)) for c in cs]; continue
        want = {c: find_linea(seg, rows[c]["box_pt"], rows[c]["linea"]) for c in cs}
        lineas, td = L.cut_page(pdf, page, "page", only={v for v in want.values() if v is not None}, seg=seg); t_draw += td
        by_idx = {ln.linea: ln for ln in lineas}
        for ln in lineas:
            if a.max_lineas and n_lin >= a.max_lineas: break
            sl = next((q for q in seg.lineas if q.index == ln.linea), None)
            stf = R.staffs_from_seg(sl, ln.zoom, ln.origin, ln.img.shape[1]) if (sl is not None and sl.pentagramas) else None
            if stf is None: stf = R.find_staffs(ln.img)
            arm = None if a.live_claves else arm_from_file(Path(a.claves_dir) / f"lineas-{a.split}" / f"{ln.name}.json")
            n_arm_file += arm is not None
            t0 = time.perf_counter()
            if arm is None: arm = det.arm_of(ln.img, stf)
            t_arm += time.perf_counter() - t0; t0 = time.perf_counter()
            pred = det.detect(ln.img, stf, arm); t_det += time.perf_counter() - t0; n_lin += 1
            vv = R.check_pred({"alteraciones": [x for x in pred["alteraciones"] if x["score"] >= a.thr]}, ln.img, stf, None, arm)
            n_items += sum(1 for x in pred["alteraciones"] if x["score"] >= a.thr); line_viol.update(v["rule"] for v in vv); line_dropped.update(d["rule"] for d in pred["dropped"] if d["score"] >= a.thr)
            cache[(pdf, page, ln.linea)] = (ln, pred)
            (base / f"lineas-{a.split}" / f"{ln.name}.json").write_text(json.dumps({**pred, "size": list(ln.size), "origin": list(ln.origin)})); cv2.imwrite(str(base / f"lineas-{a.split}" / f"{ln.name}.png"), ln.img)
        for c in cs:
            r = rows[c]; ln = by_idx.get(want[c])
            if ln is None or (pdf, page, ln.linea) not in cache: skipped.append((c, "no línea")); continue
            crop_img = cv2.imread(str(CROPS_DIR / r["image"]), cv2.IMREAD_GRAYSCALE); cb = r["box_pt"]
            try:
                ex = crop_box(seg, want[c], r["compases"][0] if len(r["compases"]) == 1 else (r["compases"][0], r["compases"][-1]), 1.0)
                if max(abs(x - y) for x, y in zip(ex, cb)) < 0.15: cb = ex
            except IndexError: pass
            from ..lineas import shift_of
            crop_origin = tuple((pymupdf.Rect(*cb) * pymupdf.Matrix(ln.zoom, ln.zoom)).irect[:2]); nominal = shift_of(ln.origin, crop_origin)
            at_nom, best, bo = check_alignment(crop_img, ln.img, nominal); used = nominal if (at_nom is not None and at_nom >= best - 1e-3) else bo
            align[c] = {"linea": ln.linea, "ncc": at_nom, "ncc_best": best, "used": list(used)}
            (base / f"crops-{a.split}" / f"{c}.json").write_text(json.dumps(to_crop(cache[(pdf, page, ln.linea)][1], used, (crop_img.shape[1], crop_img.shape[0]))))
    errs, unk, drp = [], [], []
    m = M.measure(base / f"crops-{a.split}", a.split, a.thr, errs, unk, drp, True, pdfs, check_rules=False)
    S = M.summarise(m)
    res = {"split": a.split, "thr": a.thr, "run": a.run, "lineas": n_lin, "crops_aligned": len(align), "skipped": skipped[:10], "n_skipped": len(skipped), "arm_from_files": n_arm_file,
           "as_crops": {"units": m["units"], "missing_pred": m["missing"], "subgrupos": S, "dropped_classified": {f"{k[0]}/{k[1]}": v for k, v in sorted(m["dropped_cls"].items())}},
           "rule_checks_on_lineas": {"items_checked": n_items, "violations": dict(line_viol), "dropped_by_rules": dict(line_dropped)},
           "timing": {"lineas": n_lin, "detect_s_per_linea": round(t_det / max(1, n_lin), 4), "claves_s_per_linea": round(t_arm / max(1, n_lin), 4) if a.live_claves else None, "draw_s_total": round(t_draw, 1), "device": a.device,
                      "mean_linea_px": int(np.mean([v[0].img.size for v in cache.values()])) if cache else 0}}
    (base / f"metrics-lineas-{a.split}.json").write_text(json.dumps(res, indent=1))
    for nm, Lst in (("errors", errs), ("unknowns", unk), ("dropped", drp)):
        with open(base / f"{nm}-lineas-{a.split}.jsonl", "w") as f:
            for e in Lst: f.write(json.dumps(e) + "\n")
    print(f"lineas {n_lin}, crops aligned {len(align)}, skipped {len(skipped)}; detect {res['timing']['detect_s_per_linea']} s/linea on {a.device}; arm from files {n_arm_file}")
    for k in M.SUBS + ("_all",):
        r = S[k]; f = lambda v: "  -  " if v is None else f"{v:.3f}"
        print(f"  as crops {k:16s} truth {r['truth']:3d} right {r['right']:3d} recall {f(r['recall'])} prec {f(r['precision'])} (r/e/u {r['pred_right']}/{r['pred_errors']}/{r['pred_unknown']}) place|found {f(r['place_right_of_found'])} errors {r['errors']}")
    print("  rule checks on the líneas:", res["rule_checks_on_lineas"]); print("  dropped classified:", res["as_crops"]["dropped_classified"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
