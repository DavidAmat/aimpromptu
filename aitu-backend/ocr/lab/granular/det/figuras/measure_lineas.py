"""The Figuras sueltas detector on FULL líneas (``det/README.md`` section 5): the page is drawn once, every línea cut at 24 px per staff space (``det.lineas.cut_page``), the detector runs on the whole
línea (its pentagramas = the segmenter's: an allowed input; the Grupos detector inside it gets them too) and what lies inside the box of every pasajes crop of the split is shifted into the crop's pixels,
written to ``<out>/lineas-crops-<split>/<crop>.json`` and measured as whole crops (``measure.measure_crops``).

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m lab.granular.det.figuras.measure_lineas --run f1 --split val [--device cuda] [--thr 0.5] [--out DIR] [--only-pdfs a,b] [--max-lineas N]

Only the crops of the granular split ``--split`` are used (``test`` refuses without ``--read-test-once``). Writes ``lineas-<split>/<línea>.json`` (+ ``.png``), ``lineas-crops-<split>/``, ``metrics-lineas-<split>.json``."""
from __future__ import annotations
import argparse, json, sys, time
from collections import Counter, defaultdict
from pathlib import Path
import cv2, numpy as np
from . import known as K, measure as M, predict as P, rules as RU, ink as I
from ..claves import rules as CR
from .. import lineas as L
from ..lineas_measure import find_linea, check_alignment, crop_rows, CROPS_DIR

OUT = K.G / "det" / "figuras"


def to_crop(pred: dict, shift, size) -> dict:
    """the figuras of a línea in the pixels of a crop: kept when the centre of the box lies inside the crop (a figura cut by the crop's edge is that crop's)"""
    dx, dy = shift; W, H = size
    mv = lambda b: [round(b[0] - dx, 1), round(b[1] - dy, 1), round(b[2] - dx, 1), round(b[3] - dy, 1)] if b else None
    out = []
    for f in pred["figuras"]:
        b = mv(f["box"]); cx, cy = 0.5 * (b[0] + b[2]), 0.5 * (b[1] + b[3])
        if 0 <= cx < W and 0 <= cy < H:
            out.append({**f, "box": b, "palo": mv(f["palo"]), "gancho": mv(f["gancho"]), "heads": [{**h, "box": mv(h["box"])} for h in f["heads"]], "linea_pentagrama": f["pentagrama"], "pentagrama": None})
    return {"figuras": out, "small": [{**s, "box": mv(s["box"])} for s in pred.get("small", [])], "dropped": []}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--run", required=True); ap.add_argument("--split", default="val", choices=("train", "val", "test")); ap.add_argument("--device", default="cuda"); ap.add_argument("--thr", type=float, default=0.05)
    ap.add_argument("--only-pdfs", default=""); ap.add_argument("--out", default=""); ap.add_argument("--threads", type=int, default=3); ap.add_argument("--read-test-once", action="store_true"); ap.add_argument("--max-lineas", type=int, default=0)
    ap.add_argument("--find-staffs", action="store_true"); ap.add_argument("--gr-run", default="g234")
    a = ap.parse_args(argv)
    if a.split == "test" and not a.read_test_once:
        print("refused: granular test is read once, by the orchestrator (--read-test-once)", file=sys.stderr); return 2
    import torch
    from aitu_ocr.segment import load_page, crop_box
    import pymupdf
    from ..grupos import staffs as GS
    torch.set_num_threads(a.threads); cv2.setNumThreads(1)
    base = Path(a.out) if a.out else OUT / a.run.replace(",", "+") / "final"; (base / f"lineas-{a.split}").mkdir(parents=True, exist_ok=True); (base / f"lineas-crops-{a.split}").mkdir(parents=True, exist_ok=True)
    rows = crop_rows(); pdfs = tuple(x for x in a.only_pdfs.split(",") if x); crops = [c for c in K.crops_of(a.split) if not pdfs or c.split("__p0")[0] in pdfs]
    det = P.Detector(a.run, a.device, a.gr_run); by_page = defaultdict(list)
    for c in crops: by_page[(rows[c]["pdf"], rows[c]["page"])].append(c)
    cache: dict = {}; align = {}; skipped = []; t_det = 0.0; n_lin = 0; viol = Counter(); n_items = 0; dropped = Counter()
    for (pdf, page), cs in sorted(by_page.items()):
        try: seg = load_page(pdf, page)
        except Exception as e:  # noqa
            skipped += [(c, repr(e)) for c in cs]; continue
        want = {c: find_linea(seg, rows[c]["box_pt"], rows[c]["linea"]) for c in cs}
        lineas, _ = L.cut_page(pdf, page, "page", only={v for v in want.values() if v is not None}, seg=seg); by_idx = {ln.linea: ln for ln in lineas}
        for ln in lineas:
            if a.max_lineas and n_lin >= a.max_lineas: break
            sl = next((q for q in seg.lineas if q.index == ln.linea), None)
            stf = CR.staffs_from_seg(sl, ln.zoom, ln.origin, ln.img.shape[1]) if (sl is not None and sl.pentagramas and not a.find_staffs) else CR.find_staffs(ln.img)
            t0 = time.perf_counter(); pred = det.detect(ln.img, stf); t_det += time.perf_counter() - t0; n_lin += 1
            # the rule checks again over EVERY figura of the línea that reaches the threshold, with the staffs the detector used
            ic = I.Ink(ln.img, stf)
            for f in pred["figuras"]:
                if f["score"] >= a.thr: n_items += 1; viol.update(RU.check(f, ic))
            dropped.update(d["rule"] for d in pred["dropped"])
            cache[(pdf, page, ln.linea)] = pred
            (base / f"lineas-{a.split}" / f"{ln.name}.json").write_text(json.dumps({**pred, "size": list(ln.size), "origin": list(ln.origin)})); cv2.imwrite(str(base / f"lineas-{a.split}" / f"{ln.name}.png"), ln.img)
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
            (base / f"lineas-crops-{a.split}" / f"{c}.json").write_text(json.dumps(to_crop(cache[(pdf, page, ln.linea)], used, (crop_img.shape[1], crop_img.shape[0]))))
    r = M.measure_crops(base / f"lineas-crops-{a.split}", [c for c in crops if c in align], a.thr); S = M.summarise_crops(r)
    res = {"split": a.split, "thr": a.thr, "run": a.run, "lineas": n_lin, "crops_aligned": len(align), "n_skipped": len(skipped), "skipped": skipped[:10], "as_crops": S,
           "rule_checks_on_lineas": {"figuras_checked": n_items, "violations": dict(viol), "dropped_by_rules": dict(dropped)}, "detect_s_per_linea": round(t_det / max(1, n_lin), 3), "device": a.device}
    (base / f"metrics-lineas-{a.split}.json").write_text(json.dumps(res, indent=1))
    with open(base / f"errors-lineas-{a.split}.jsonl", "w") as f:
        for x in r["truth"]:
            if x["kind"] != "right": f.write(json.dumps({"what": "truth", **x}) + "\n")
        for x in r["pred"]:
            if x["kind"] != "right": f.write(json.dumps({"what": "pred", **x}) + "\n")
    print(f"lineas {n_lin}, crops aligned {len(align)}, skipped {len(skipped)}; detect {res['detect_s_per_linea']} s/linea on {a.device}")
    for k, v in S.items():
        if v["truth"] == 0 and v["pred"] == 0: continue
        print(f"  as crops {k:16s} truth {v['truth']:4d} right {v['right']:4d} recall {M.fmt(v['recall'])} | pred {v['pred']:4d} right {v['pred_right']:4d} precision {M.fmt(v['precision'])} | truth errors {v['truth_errors']} pred errors {v['pred_errors']}")
    print("  rule checks on the líneas:", res["rule_checks_on_lineas"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
