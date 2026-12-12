"""The Trinos detector on FULL líneas (``det/README.md`` section 5): the page is drawn once, every línea cut at 24 px per staff space (``det.lineas.cut_page``), the detector runs on the whole línea with the staff
lines of the Phase 1 segmenter (the heads of the Grupos detector come from ``figuras/final/lineas-val-grupos`` when the línea is there, else the detector runs), and what lies inside the box of every pasajes crop of the
split (the note's head inside the crop) is shifted into the crop's pixels, written to ``<out>/crops-lineas-<split>/<crop>.json`` and measured as whole crops (``measure.measure_crops``).

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m lab.granular.det.otros.measure_lineas --run r1 --split val [--device cuda] [--thr 0.5] [--out DIR]
    ... --run h1 --split train --only-pdfs a,b,c     # the PDFs left out of the training of h1: the crops of those PDFs (train split)
    ... --run r1 --split val --all-lineas              # every línea of the pages (also those with no pasajes crop)

``--split test`` refuses without ``--read-test-once``. Writes ``lineas-<split>/<línea>.json`` (+ ``.png``: the línea image), ``crops-lineas-<split>/``, ``metrics-lineas-<split>.json``."""
from __future__ import annotations
import argparse, json, sys, time
from collections import Counter, defaultdict
from pathlib import Path
import cv2, numpy as np
from . import known as K, measure as M, predict as P, rules as RU
from .. import lineas as L
from ..lineas_measure import find_linea, check_alignment, crop_rows, CROPS_DIR

SP = 24.0
GCACHE = Path("/mnt/ssd2/aimpromptu/ocr/granular/det/figuras/final/lineas-val-grupos")


def to_crop(pred: dict, shift, size) -> dict:
    """the trinos of a línea in the pixels of a crop: kept when the head of the note (else the centre of the box) lies inside the crop"""
    dx, dy = shift; W, H = size; out = []; mv = lambda b: [round(b[0] - dx, 1), round(b[1] - dy, 1), round(b[2] - dx, 1), round(b[3] - dy, 1)] if b else None
    for t in pred["trinos"]:
        nb = t["note"]["box"] if t.get("note") else None; c = ((nb[0] + nb[2]) / 2 - dx, (nb[1] + nb[3]) / 2 - dy) if nb else ((t["box"][0] + t["box"][2]) / 2 - dx, (t["box"][1] + t["box"][3]) / 2 - dy)
        if not (0 <= c[0] < W and 0 <= c[1] < H): continue
        out.append({**t, "box": mv(t["box"]), "wave": mv(t.get("wave")), "note": {"box": mv(nb), "x": round(t["note"]["x"] - dx, 1)}, "alteracion": t.get("alteracion"), "linea_pentagrama": t["pentagrama"], "pentagrama": None})
    return {"trinos": out, "dropped": []}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--run", required=True); ap.add_argument("--split", default="val", choices=("train", "val", "test")); ap.add_argument("--device", default="cuda"); ap.add_argument("--thr", type=float, default=0.5)
    ap.add_argument("--out", default=""); ap.add_argument("--threads", type=int, default=3); ap.add_argument("--read-test-once", action="store_true"); ap.add_argument("--only-pdfs", default=""); ap.add_argument("--find-staffs", action="store_true")
    ap.add_argument("--max-lineas", type=int, default=0); ap.add_argument("--all-lineas", action="store_true"); ap.add_argument("--tag", default=""); ap.add_argument("--alt", default="weights.pt")
    a = ap.parse_args(argv)
    if a.split == "test" and not a.read_test_once:
        print("refused: granular test is read once, by the orchestrator (--read-test-once)", file=sys.stderr); return 2
    import torch
    from aitu_ocr.segment import load_page, crop_box
    import pymupdf
    torch.set_num_threads(a.threads); cv2.setNumThreads(1)
    if a.device == "cuda": torch.cuda.set_per_process_memory_fraction(4.0 / 24.0)
    only = tuple(x for x in a.only_pdfs.split(",") if x); tag = a.tag or a.split
    base = Path(a.out) if a.out else K.OUT / a.run.replace(",", "+") / "final"; (base / f"lineas-{tag}").mkdir(parents=True, exist_ok=True); (base / f"crops-lineas-{tag}").mkdir(parents=True, exist_ok=True)
    rows = crop_rows(); det = P.Detector(a.run, a.device, alt=a.alt); crops = [c for c in K.crops_of(a.split) if not only or c.split("__p0")[0] in only]
    by_page = defaultdict(list)
    for c in crops: by_page[(rows[c]["pdf"], rows[c]["page"])].append(c)
    viol = Counter(); n_items = 0; cache = {}; align = {}; t_det = 0.0; n_lin = 0; skipped = []; n_found = 0; dropped_why = defaultdict(int)
    for (pdf, page), cs in sorted(by_page.items()):
        try: seg = load_page(pdf, page)
        except Exception as e:  # noqa
            skipped += [(c, repr(e)) for c in cs]; continue
        want = {c: find_linea(seg, rows[c]["box_pt"], rows[c]["linea"]) for c in cs}
        lineas, td = L.cut_page(pdf, page, "page", only={v for v in want.values() if v is not None}, seg=seg); by_idx = {ln.linea: ln for ln in lineas}
        for ln in lineas:
            if a.max_lineas and n_lin >= a.max_lineas: break
            sl = next((q for q in seg.lineas if q.index == ln.linea), None)
            stf = RU.staffs_from_seg(sl, ln.zoom, ln.origin, ln.img.shape[1]) if (sl is not None and sl.pentagramas and not a.find_staffs) else None
            if stf is None: stf = RU.find_staffs(ln.img)
            gf = GCACHE / f"{ln.name}.json"; G = json.loads(gf.read_text()) if gf.is_file() and a.split == "val" else None
            t0 = time.perf_counter(); pred = det.detect(ln.img, stf, G, a.thr); t_det += time.perf_counter() - t0; n_lin += 1; n_found += sum(1 for o in pred["trinos"] if o["score"] >= a.thr)
            for d in pred["dropped"]: dropped_why[d["why"]] += 1
            hb = det.last_heads
            vv = RU.check_pred(pred, ln.img, stf, a.thr, hb); viol.update(x["rule"] for x in vv); n_items += sum(1 for o in pred["trinos"] if o["score"] >= a.thr)
            if vv: pred["violations"] = vv
            cache[(pdf, page, ln.linea)] = (ln, pred)
            (base / f"lineas-{tag}" / f"{ln.name}.json").write_text(json.dumps({**pred, "size": list(ln.size), "origin": list(ln.origin)})); cv2.imwrite(str(base / f"lineas-{tag}" / f"{ln.name}.png"), ln.img)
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
    res = {"tag": tag, "thr": a.thr, "run": a.run, "lineas": n_lin, "trinos_found": n_found, "dropped_by_rules": dict(dropped_why), "rule_checks": {"items_checked": n_items, "violations": dict(viol)}, "skipped": skipped[:10], "n_skipped": len(skipped),
           "timing": {"detect_s_per_linea": round(t_det / max(1, n_lin), 4), "device": a.device}}
    r_ = M.measure_crops(base / f"crops-lineas-{tag}", [c for c in crops if c in align], a.thr); S = M.summarise(r_["truth"], r_["pred"]); res.update(crops_aligned=len(align), as_crops=S)
    with open(base / f"errors-lineas-{tag}.jsonl", "w") as f:
        for x in r_["truth"]:
            if x["kind"] != "right": f.write(json.dumps({"what": "truth", **x}) + "\n")
        for x in r_["pred"]:
            if x["verdict"] not in ("right", "ignored"): f.write(json.dumps({"what": "pred", **x}) + "\n")
    (base / f"metrics-lineas-{tag}.json").write_text(json.dumps(res, indent=1))
    print(f"lineas {n_lin}, trinos found {n_found}, skipped {len(skipped)}; detect {res['timing']['detect_s_per_linea']} s/linea on {a.device}; dropped by rules {dict(dropped_why)}; rule checks over {n_items} trinos: violations {dict(viol)}")
    M.report("lineas", S)
    return 0


if __name__ == "__main__":
    sys.exit(main())
