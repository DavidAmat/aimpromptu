"""The Claves and Armadura detector on FULL líneas (the user, 2026-12-10; ``det/README.md`` section 5): the page is drawn once, every línea cut at 24 px per staff space (``det.lineas.cut_page``),
the detector runs on the whole línea (its staff lines found on the image), and

1. **as a crop**: what lies inside the box of every pasajes crop of the split is shifted into the crop's pixels (the crop is found inside the línea by the pixel grids and checked by the
   normalised correlation, as ``det.lineas_measure``), written to ``<out>/crops-<split>/<crop>.json`` and measured by ``measure.py`` on whole crops (right / wrong / unknown per subgrupo);
2. **per pentagrama at the start of the línea**: for the crops that start their línea (they hold the context zone) the truth says which clave and which armadura stand at the start of each
   pentagrama (``ctx U=treble L=bass key=4b`` of ``crops.jsonl``): the leftmost clave and the armadura that follows it, per pentagrama of the línea, must give the same kind (and the same count).

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m lab.granular.det.claves.measure_lineas --run r1 --split val [--device cuda] [--thr 0.4] [--only-pdfs a,b] [--out DIR]

Only the crops of the granular split ``--split`` are used (``test`` refuses without ``--read-test-once``). Writes ``lineas-<split>/<línea>.json`` (+ ``.png``), ``crops-<split>/`` and ``metrics-lineas.json``."""
from __future__ import annotations
import argparse, json, re, sys, time
from collections import Counter, defaultdict
from pathlib import Path
import cv2, numpy as np
from . import known as K, measure as M, predict as P, rules as R
from .. import lineas as L
from ..lineas_measure import find_linea, check_alignment, crop_rows, CROPS_DIR
from ... import tiles as T

OUT = K.G / "det" / "claves"
SP = 24.0


def parse_ctx(ctx: str) -> tuple[dict, str]:
    """'ctx U=treble L=bass key=4b' -> ({'U': 'treble', 'L': 'bass'}, '4b')"""
    clefs = dict(re.findall(r"\b([A-Z])=(treble|bass|[a-z0-9-]+)\b", ctx.split("key=")[0])); key = re.search(r"key=(\S+)", ctx)
    return clefs, key.group(1) if key else "0"


def key_truth(key: str):
    if key == "0": return None
    return ("sostenidos" if key[-1] == "#" else "bemoles", int(key[:-1]))


def to_crop(pred: dict, shift, size) -> dict:
    """the detections of a línea in the pixels of a crop: a clave or a sign is kept when at least 30 % of its box lies inside the crop (a clave cut by the crop's edge is a clave of that crop: its box is clipped
    to the crop, as the truth's is); an armadura when all its signs are kept; ``pentagrama`` is the línea's (kept as ``linea_pentagrama``)"""
    dx, dy = shift; W, H = size
    mv = lambda b: [round(b[0] - dx, 1), round(b[1] - dy, 1), round(b[2] - dx, 1), round(b[3] - dy, 1)]
    clip = lambda b: [max(0.0, b[0]), max(0.0, b[1]), min(float(W), b[2]), min(float(H), b[3])]
    share = lambda b: max(0.0, min(b[2], W) - max(b[0], 0)) * max(0.0, min(b[3], H) - max(b[1], 0)) / max(1e-9, (b[2] - b[0]) * (b[3] - b[1]))
    cl = []
    for c in pred["claves"]:
        b = mv(c["box"])
        if share(b) >= 0.3: cl.append({**c, "box": clip(b), "linea_pentagrama": c["pentagrama"], "pentagrama": None})
    ar = []
    for a in pred["armaduras"]:
        sg = [{**s, "box": mv(s["box"])} for s in a["signs"]]
        if all(share(s["box"]) >= 0.3 for s in sg):
            sg = [{**s, "box": clip(s["box"])} for s in sg]
            ar.append({**a, "box": [min(s["box"][0] for s in sg), min(s["box"][1] for s in sg), max(s["box"][2] for s in sg), max(s["box"][3] for s in sg)], "signs": sg, "linea_pentagrama": a["pentagrama"], "pentagrama": None})
    return {"claves": cl, "armaduras": ar, "dropped": []}


def start_of_pentagrama(pred: dict, pent: int, thr: float):
    """(leftmost clave kind or None, armadura (kind, count) that follows it or None) of pentagrama ``pent`` of a línea prediction"""
    cl = sorted([c for c in pred["claves"] if c["pentagrama"] == pent and c["score"] >= thr], key=lambda c: c["box"][0])
    ar = sorted([a for a in pred["armaduras"] if a["pentagrama"] == pent and a["score"] >= thr], key=lambda a: a["box"][0])
    clef = cl[0] if cl else None
    key = None
    if ar and (clef is None or ar[0]["box"][0] <= clef["box"][2] + 3 * SP): key = (ar[0]["kind"], ar[0]["count"])
    return (clef["kind"] if clef else None), key


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--run", required=True); ap.add_argument("--split", default="val", choices=("train", "val", "test")); ap.add_argument("--device", default="cuda")
    ap.add_argument("--thr", type=float, default=0.4); ap.add_argument("--only-pdfs", default=""); ap.add_argument("--out", default=""); ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--find-staffs", action="store_true", help="the staff lines found on the image (rules.find_staffs) instead of the segmenter's"); ap.add_argument("--read-test-once", action="store_true"); ap.add_argument("--max-lineas", type=int, default=0); ap.add_argument("--only-crops", default="")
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
    cache: dict = {}; align = {}; n_items = 0; line_viol = Counter(); line_dropped = Counter(); t_det = 0.0; t_draw = 0.0; n_lin = 0; skipped = []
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
            stf = R.staffs_from_seg(sl, ln.zoom, ln.origin, ln.img.shape[1]) if (sl is not None and sl.pentagramas and not a.find_staffs) else None
            t0 = time.perf_counter(); pred = det.detect(ln.img, stf); t_det += time.perf_counter() - t0; n_lin += 1
            # the rule checks over EVERY item of the línea that reaches the threshold, with the staffs the detector used (a línea's pentagramas are those of the segmenter)
            stf_used = stf if stf is not None else R.find_staffs(ln.img)
            vv = R.check_pred({"claves": [c_ for c_ in pred["claves"] if c_["score"] >= a.thr], "armaduras": [a_ for a_ in pred["armaduras"] if a_["score"] >= a.thr]}, ln.img, stf_used)
            n_items += sum(1 for c_ in pred["claves"] + pred["armaduras"] if c_["score"] >= a.thr); line_viol.update(v["rule"] for v in vv); line_dropped.update(d["rule"] for d in pred["dropped"] if d["score"] >= a.thr)
            cache[(pdf, page, ln.linea)] = (ln, pred)
            (base / f"lineas-{a.split}" / f"{ln.name}.json").write_text(json.dumps({**pred, "size": list(ln.size), "origin": list(ln.origin)})); cv2.imwrite(str(base / f"lineas-{a.split}" / f"{ln.name}.png"), ln.img)
        for c in cs:
            r = rows[c]; ln = by_idx.get(want[c]); 
            if ln is None or (pdf, page, ln.linea) not in cache: skipped.append((c, "no línea")); continue
            crop_img = cv2.imread(str(CROPS_DIR / r["image"]), cv2.IMREAD_GRAYSCALE); cb = r["box_pt"]
            try:
                ex = crop_box(seg, want[c], r["compases"][0] if len(r["compases"]) == 1 else (r["compases"][0], r["compases"][-1]), 1.0)
                if max(abs(x - y) for x, y in zip(ex, cb)) < 0.15: cb = ex
            except IndexError: pass
            crop_origin = tuple((pymupdf.Rect(*cb) * pymupdf.Matrix(ln.zoom, ln.zoom)).irect[:2]); nominal = L.shift_of(ln.origin, crop_origin)
            at_nom, best, bo = check_alignment(crop_img, ln.img, nominal); used = nominal if (at_nom is not None and at_nom >= best - 1e-3) else bo
            align[c] = {"linea": ln.linea, "ncc": at_nom, "ncc_best": best, "used": list(used)}
            (base / f"crops-{a.split}" / f"{c}.json").write_text(json.dumps(to_crop(cache[(pdf, page, ln.linea)][1], used, (crop_img.shape[1], crop_img.shape[0]))))
    # 1. as a crop
    errs, unk = [], []
    pred_dir = base / f"crops-{a.split}"
    acc, rg, viol, dropped, missing, nitems, ss = M.measure(pred_dir, a.split, a.thr, errs, unk, True, False, pdfs, check_rules=False)
    res = {"split": a.split, "thr": a.thr, "run": a.run, "lineas": n_lin, "crops_aligned": len(align), "skipped": skipped[:10], "n_skipped": len(skipped),
           "as_crops": {"missing_pred": missing, "subgrupos": M.summarise(acc, rg, ss)},
           "rule_checks_on_lineas": {"items_checked": n_items, "violations": dict(line_viol), "dropped_by_rules": dict(line_dropped)}}
    # 2. per pentagrama at the start of the línea
    seen = set(); st = {"pentagramas": 0, "clef_right": 0, "key_right": 0, "both_right": 0, "lineas": 0, "staves_mismatch": 0}; per_kind = Counter(); errors = []
    for c in crops:
        if c not in align: continue
        o, _ = T.load_ocr(c)
        if not o or not (o.get("ctxzone") and o["ctxzone"][2] > 1): continue   # a crop that starts its línea
        ln = cache[(rows[c]["pdf"], rows[c]["page"], align[c]["linea"])]; key = (rows[c]["pdf"], rows[c]["page"], align[c]["linea"])
        if key in seen: continue
        seen.add(key); pred = ln[1]; clefs, k0 = parse_ctx(rows[c]["ctx"]); names = [s["name"] for s in o["staffs"]]
        n_pred = len(R.find_staffs(ln[0].img)) if False else len({c_["pentagrama"] for c_ in pred["claves"]} | {a_["pentagrama"] for a_ in pred["armaduras"]} - {None})
        st["lineas"] += 1; kt = key_truth(k0)
        npred_staffs = max([x["pentagrama"] for x in pred["claves"] + pred["armaduras"] if x["pentagrama"] is not None] + [-1]) + 1
        if npred_staffs != len(names): st["staves_mismatch"] += 1
        for i, nm in enumerate(names):
            tclef = {"treble": "clave-de-sol", "bass": "clave-de-fa"}.get(clefs.get(nm))
            if tclef is None: continue
            pc, pk = start_of_pentagrama(pred, i, a.thr); st["pentagramas"] += 1
            okc, okk = pc == tclef, pk == kt
            st["clef_right"] += okc; st["key_right"] += okk; st["both_right"] += okc and okk
            sub = (tclef, "sostenidos" if kt and kt[0] == "sostenidos" else "bemoles" if kt else "sin-armadura")
            per_kind[(sub[0], "n")] += 1; per_kind[(sub[0], "right")] += okc; per_kind[(sub[1], "n")] += 1; per_kind[(sub[1], "right")] += okk
            if kt: per_kind[(f"{kt[0]}-{kt[1]}", "n")] += 1; per_kind[(f"{kt[0]}-{kt[1]}", "right")] += okk
            if not (okc and okk): errors.append({"crop": c, "linea": f"{key[0]}__p{key[1]:04d}__l{key[2]}", "pentagrama": i, "name": nm, "truth": [tclef, kt], "pred": [pc, pk]})
    st["per_kind"] = {k: {"n": per_kind[(k, "n")], "right": per_kind[(k, "right")]} for k in sorted({k for k, _ in per_kind})}; st["errors"] = errors
    res["start_of_linea"] = st
    res["timing"] = {"lineas": n_lin, "detect_s_per_linea": round(t_det / max(1, n_lin), 4), "draw_s_total": round(t_draw, 1), "device": a.device,
                     "mean_linea_px": int(np.mean([v[0].img.size for v in cache.values()])) if cache else 0}
    (base / f"metrics-lineas-{a.split}.json").write_text(json.dumps(res, indent=1))
    with open(base / f"errors-lineas-{a.split}.jsonl", "w") as f:
        for e in errs: f.write(json.dumps(e) + "\n")
    with open(base / f"unknowns-lineas-{a.split}.jsonl", "w") as f:
        for e in unk: f.write(json.dumps(e) + "\n")
    S = res["as_crops"]["subgrupos"]
    print(f"lineas {n_lin}, crops aligned {len(align)}, skipped {len(skipped)}; detect {res['timing']['detect_s_per_linea']} s/linea on {a.device}")
    for k in M.SUBS:
        r = S[k]; f = lambda v: "  -  " if v is None else f"{v:.3f}"
        print(f"  as crops {k:22s} truth {r['truth']:3d} right {r['right']:3d} recall {f(r['recall'])} prec {f(r['precision'])} (r/e/u {r['pred_right']}/{r['pred_errors']}/{r['pred_unknown']}) errors {r['errors']}")
    print("  rule checks on the líneas:", res["rule_checks_on_lineas"])
    print("  start of línea:", {k: v for k, v in st.items() if k not in ("errors", "per_kind")}); print("  per kind", st["per_kind"])
    for e in errors[:12]: print("   ", e)
    return 0


if __name__ == "__main__":
    sys.exit(main())
