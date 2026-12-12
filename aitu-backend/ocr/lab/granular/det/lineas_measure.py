"""The two detectors on FULL líneas against the same detectors on the crops alone: the official measures on the 190 whole pasajes crops of ``crops-val.txt``.

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m lab.granular.det.lineas_measure [--variants page,clip,alone,page-nobatch]

For every crop: the línea that holds it (the one whose ``crop_box(seg, linea, "all")`` holds the crop's ``box_pt``, so a crop cut by an older segmenter finds its
línea too), the línea drawn at the crop's scale, the offset of the crop inside it from the pixel grids (``lineas.shift_of``) and checked by the normalised
correlation of the crop image with the línea image around that offset (the search ±3 px is only a check: ``align.json`` lists every crop's nominal offset,
the best offset and the correlation), the detections of the línea shifted into the crop's pixels and cut by the crop's box (``lineas.to_crop``). The predictions
go to ``<out>/<variant>/<crop>.json`` and the official measures run on them: ``measure_grupos_crops`` (grupos exact on whole crops) and
``silencios.measure`` (right / wrong / unknown on the crops of the granular val groups, threshold 0.4).

Variants: ``page`` (page drawn once and cut, GPU batches + pool), ``clip`` (each línea drawn through its own clip), ``page-nobatch`` (one línea at a time, no pool: the
output must equal ``page``), ``alone`` (the stored crop image, same detectors; the numbers of section 2 and 3 of the phase notes).
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import cv2
import numpy as np

from lab.granular.det import lineas as L
from lab.granular.det import measure_grupos_crops as MG
from lab.granular.det.silencios import known as K
from lab.granular.det.silencios import measure as MS

OCR = Path(__file__).resolve().parents[3]
CROPS_DIR = Path("/mnt/ssd2/aimpromptu/ocr/crops/dataset")
LIST = Path("/mnt/ssd2/aimpromptu/ocr/granular/det/grupos/ocr-today/crops-val.txt")
OUT = L.OUT / "measure"
SIL_THR = 0.4


def crop_rows() -> dict:
    return {json.loads(x)["id"]: json.loads(x) for x in open(OCR / "dataset" / "samples" / "crops.jsonl")}


def find_linea(seg, box_pt, hint: int | None = None):
    """The index of the línea of ``seg`` that holds ``box_pt`` (the crop's box, 0.1 pt rounded): the box of the línea ("all", margin 1) holds it within 0.3 pt;
    among those the one with the same index as ``hint``, else the best overlap."""
    from aitu_ocr.segment import crop_box

    best, bi = None, -1.0
    for ln in seg.lineas:
        b = crop_box(seg, ln.index, "all", 1.0)
        ov_y = min(b[3], box_pt[3]) - max(b[1], box_pt[1])
        ov_x = min(b[2], box_pt[2]) - max(b[0], box_pt[0])
        holds = b[0] - 0.3 <= box_pt[0] and b[1] - 0.3 <= box_pt[1] and b[2] + 0.3 >= box_pt[2] and b[3] + 0.3 >= box_pt[3]
        if ov_x <= 0 or ov_y <= 0:
            continue
        score = (holds, ln.index == hint, ov_x * ov_y)
        if best is None or score > bi:
            best, bi = ln.index, score
    return best


def ncc(a: np.ndarray, b: np.ndarray) -> float:
    a = a.astype(np.float32) - a.mean()
    b = b.astype(np.float32) - b.mean()
    return float((a * b).sum() / (np.sqrt((a * a).sum() * (b * b).sum()) + 1e-9))


def check_alignment(crop_img: np.ndarray, line_img: np.ndarray, nominal: tuple, search: int = 3):
    """Normalised correlation of the crop with the línea at the nominal offset and at every offset within ±search px. -> (ncc at nominal, best ncc, best offset)."""
    h, w = crop_img.shape
    pad = search + 2
    P = np.pad(line_img, pad, constant_values=255)
    best, bo = -2.0, nominal
    at_nom = None
    for dy in range(-search, search + 1):
        for dx in range(-search, search + 1):
            ox, oy = nominal[0] + dx + pad, nominal[1] + dy + pad
            if ox < 0 or oy < 0 or oy + h > P.shape[0] or ox + w > P.shape[1]:
                continue
            c = ncc(crop_img, P[oy : oy + h, ox : ox + w])
            if dx == 0 and dy == 0:
                at_nom = c
            if c > best:
                best, bo = c, (nominal[0] + dx, nominal[1] + dy)
    return at_nom, best, bo


# ------------------------------------------------------------------------------------------------------------------------------ the runs


def run_lineas(crops: list[str], rows: dict, render: str, parallel: bool, batch: bool, runner, keep: dict | None = None):
    """Detections on the líneas that hold the crops -> {crop: prediction in the crop's pixels}, align rows, timing."""
    from aitu_ocr.segment import load_page

    by_page = defaultdict(list)
    for c in crops:
        by_page[(rows[c]["pdf"], rows[c]["page"])].append(c)
    preds, align = {}, {}
    t_all = Counter()
    n_lines = 0
    for (pdf, page), cs in sorted(by_page.items()):
        seg = load_page(pdf, page)
        want = {}
        for c in cs:
            r = rows[c]
            want[c] = find_linea(seg, r["box_pt"], r["linea"])
        lineas, t_draw = L.cut_page(pdf, page, render, only=set(want.values()), seg=seg)
        by_idx = {ln.linea: ln for ln in lineas}
        res, t = runner.detect(lineas, parallel=parallel, batch=batch)
        for k in ("gpu", "decode_wait", "decode_cpu", "wall"):
            t_all[k] += t[k]
        t_all["draw"] += t_draw
        n_lines += len(lineas)
        res_by = {r_["linea"]: r_ for r_ in res}
        if keep is not None:
            for r_ in res:
                keep[(pdf, page, r_["linea"])] = r_
        for c in cs:
            r = rows[c]
            ln = by_idx.get(want[c])
            if ln is None:
                align[c] = {"error": f"no línea for {c}"}
                continue
            crop_img = cv2.imread(str(CROPS_DIR / r["image"]), cv2.IMREAD_GRAYSCALE)
            # the crop's own pixel box: the segmenter's box (exact) when it is the crop's box_pt, else box_pt
            from aitu_ocr.segment import crop_box

            cb = r["box_pt"]
            comp = r["compases"]
            try:
                ex = crop_box(seg, want[c], comp[0] if len(comp) == 1 else (comp[0], comp[-1]), 1.0)
                if max(abs(a - b) for a, b in zip(ex, cb)) < 0.15:
                    cb = ex
            except IndexError:
                pass
            import pymupdf

            crop_origin = tuple((pymupdf.Rect(*cb) * pymupdf.Matrix(ln.zoom, ln.zoom)).irect[:2])
            nominal = L.shift_of(ln.origin, crop_origin)
            at_nom, best, bo = check_alignment(crop_img, ln.img, nominal)
            used = nominal if (at_nom is not None and at_nom >= best - 1e-3) else bo
            align[c] = {"linea": ln.linea, "nominal": list(nominal), "ncc_nominal": at_nom, "best": list(bo), "ncc_best": best, "used": list(used),
                        "crop_size": [crop_img.shape[1], crop_img.shape[0]], "linea_size": list(ln.size), "scale_ratio": [crop_img.shape[1] / max(1e-9, (cb[2] - cb[0]) * ln.zoom),
                                                                                                                          crop_img.shape[0] / max(1e-9, (cb[3] - cb[1]) * ln.zoom)]}
            preds[c] = L.to_crop(res_by[ln.linea], used, (crop_img.shape[1], crop_img.shape[0]))
    t_all["lineas"] = n_lines
    return preds, align, dict(t_all)


def run_alone(crops: list[str], rows: dict, runner):
    preds = {}
    t = 0.0
    for c in crops:
        img = cv2.imread(str(CROPS_DIR / rows[c]["image"]), cv2.IMREAD_GRAYSCALE)
        ln = L.Linea(rows[c]["pdf"], rows[c]["page"], rows[c]["linea"], tuple(rows[c]["box_pt"]), (0, 0), 1.0, img, "crop")
        t0 = time.perf_counter()
        res, _ = runner.detect([ln], parallel=False, batch=False)
        t += time.perf_counter() - t0
        r = res[0]
        preds[c] = {"grupos": r["grupos"], "cabezas": r["cabezas"], "palos": r["palos"], "silencios": r["silencios"]}
    return preds, {"seconds": t}


# ------------------------------------------------------------------------------------------------------------------------------ measures


def grupos_measure(preds: dict, crops: list[str], thr: float = 0.0):
    """The official per-crop evaluation (``evaluate_crop``) with grupos below ``thr`` dropped. -> summary, {(crop, gid): row}, per-crop results."""
    results = []
    for c in crops:
        truth = MG.truth_of(c)
        if truth is None:
            continue
        p = dict(preds.get(c) or {})
        p["grupos"] = [g for g in p.get("grupos", []) if g["score"] >= thr]
        results.append(MG.evaluate_crop(c, truth, p))
    s = MG.summarise(results)
    rows = {(r["crop"], r["gid"]): r for res in results for r in res["truth"]}
    return s, rows, results


def sil_measure(preds: dict, crops: list[str], thr: float = SIL_THR):
    """The silencios measure on whole crops, per crop (the loop of ``measure.measure_crops``). -> totals Counter, {crop: detail}."""
    val = set(K.crops_of("val"))
    tot = Counter()
    per = {}
    for c in crops:
        if c not in val or c not in preds:
            continue
        P = sorted([p for p in preds[c]["silencios"] if p["score"] >= thr], key=lambda p: -p["score"])
        kn = K.known(c)
        cl, taken = MS.classify(P, kn["sil"], kn["neutral"], kn["neg"])
        d = {"right": [], "wrong": [], "unknown": [], "missed": []}
        for (cc, det, bi, v), p in zip(cl, P):
            if cc == "right":
                tot["right"] += 1
                d["right"].append((p["box"], p["kind"]))
            elif cc == "unknown":
                tot["unknown"] += 1
                d["unknown"].append((p["box"], p["kind"], p["score"]))
            elif cc in ("neutral", "border", "dup"):
                tot[cc] += 1
            else:
                tot["wrong"] += 1
                d["wrong"].append((p["box"], p["kind"], cc, det, p["score"]))
        for i, t in enumerate(kn["sil"]):
            if t["main"] and i not in taken:
                tot["missed"] += 1
                d["missed"].append((t["box"], t["kind"]))
            if t["main"]:
                tot["truth"] += 1
        per[c] = d
    return tot, per


def _iou(a, b) -> float:
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    i = w * h
    return i / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - i)


def match_boxes(A: list, B: list, thr: float = 0.5):
    """Greedy one-to-one matching of two lists of boxes by IoU. -> (pairs (i, j), unmatched in A, unmatched in B)."""
    cand = sorted(((_iou(a, b), i, j) for i, a in enumerate(A) for j, b in enumerate(B)), reverse=True)
    ua, ub, pairs = set(range(len(A))), set(range(len(B))), []
    for v, i, j in cand:
        if v < thr:
            break
        if i in ua and j in ub:
            ua.discard(i), ub.discard(j), pairs.append((i, j))
    return pairs, sorted(ua), sorted(ub)


def compare_grupos(rows_a: dict, rows_b: dict, name_a: str, name_b: str) -> list:
    """Truth grupos whose outcome changes: exact in one and not in the other."""
    out = []
    for k in sorted(rows_a):
        a, b = rows_a[k], rows_b.get(k)
        if b is None:
            continue
        if (a["kind"] == "exact") != (b["kind"] == "exact"):
            out.append({"crop": k[0], "gid": k[1], "subgrupo": a["subgrupo"], name_a: a["kind"] + (f"/{a['cause']}" if a["cause"] else ""), name_b: b["kind"] + (f"/{b['cause']}" if b["cause"] else "")})
    return out


def compare_sil(per_a: dict, per_b: dict, name_a: str, name_b: str) -> list:
    """Per crop and class (right / wrong / unknown / missed): the boxes that are in one variant and have no box (IoU >= 0.5) in the other."""
    out = []
    for c in sorted(set(per_a) & set(per_b)):
        for key in ("right", "wrong", "unknown", "missed"):
            A, B = per_a[c][key], per_b[c][key]
            _, ua, ub = match_boxes([x[0] for x in A], [x[0] for x in B])
            for i in ua:
                out.append({"crop": c, "class": key, "only_in": name_a, "box": [round(v) for v in A[i][0]], "detail": [str(v) for v in A[i][1:]]})
            for j in ub:
                out.append({"crop": c, "class": key, "only_in": name_b, "box": [round(v) for v in B[j][0]], "detail": [str(v) for v in B[j][1:]]})
    return out


def pick_pages(n: int = 10) -> list:
    """n pages of n different PDFs, pasajes train / dev only: the page of the first crop of the list for each PDF, PDFs taken evenly from the sorted ones."""
    rows = crop_rows()
    crops = MG.read_crops(LIST)
    MG.check_crops(crops)
    first = {}
    for c in crops:
        first.setdefault(rows[c]["pdf"], (rows[c]["pdf"], rows[c]["page"]))
    pdfs = sorted(first)
    idx = [round(i * (len(pdfs) - 1) / (n - 1)) for i in range(n)]
    return [first[pdfs[i]] for i in idx]


def time_pages(out: Path, workers: int = 4) -> dict:
    """Seconds per page for 10 pages of different PDFs: drawing + cutting, networks, decode, total; one línea at a time against all the líneas of the page in parallel;
    the 10 pages in one pipeline (the next page drawn and run on the GPU while the pool decodes the last); one page on the CPU (4 threads)."""
    import subprocess

    def gpu_state():
        try:
            return subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu,memory.used", "--format=csv,noheader"], capture_output=True, text=True).stdout.strip()
        except OSError:
            return ""

    pages = pick_pages(10)
    rep = {"pages": pages, "gpu_before": gpu_state()}
    runner = L.Runner(workers=workers)
    ln0, _ = L.cut_page(*pages[0])
    runner.detect(ln0)  # warm-up (CUDA kernels, the pool's imports)
    runner.detect(ln0, parallel=False)
    per = []
    for pdf, page in pages:
        row = {"pdf": pdf, "page": page}
        for mode in ("serial", "parallel"):
            lineas, td = L.cut_page(pdf, page)
            t0 = time.perf_counter()
            _, t = runner.detect(lineas, parallel=mode == "parallel", batch=mode == "parallel")
            row[mode] = {"lineas": len(lineas), "draw": td, "gpu": t["gpu"], "decode": t["decode_wait"] if mode == "serial" else t["decode_wait"], "decode_cpu": t["decode_cpu"],
                         "detect_wall": t["wall"], "total": td + t["wall"]}
        per.append(row)
    rep["per_page"] = per
    # the pipeline: draw page k, run its networks, send its decodes; collect page k-1
    t0 = time.perf_counter()
    prev, n_l = None, 0
    for pdf, page in pages:
        lineas, _ = L.cut_page(pdf, page)
        n_l += len(lineas)
        job = runner.submit(lineas)
        if prev is not None:
            runner.collect(prev)
        prev = job
    runner.collect(prev)
    dt = time.perf_counter() - t0
    rep["pipeline"] = {"pages": len(pages), "lineas": n_l, "seconds": dt, "pages_per_min": 60 * len(pages) / dt, "lineas_per_min": 60 * n_l / dt}
    rep["gpu_after"] = gpu_state()
    runner.close()
    # one page on the CPU, 4 torch threads, one línea at a time, the decode in the same process
    import resource

    cpu = L.Runner(device="cpu", threads=4, workers=0, batch=False)
    pdf, page = pages[len(pages) // 2]
    lineas, td = L.cut_page(pdf, page)
    cpu.detect(lineas[:1], parallel=False)  # warm-up
    t0 = time.perf_counter()
    _, t = cpu.detect(lineas, parallel=False)
    rep["cpu_4_threads"] = {"pdf": pdf, "page": page, "lineas": len(lineas), "draw": td, "networks": t["gpu"], "decode": t["decode_wait"], "total": td + t["wall"]}
    rep["peak_rss_mb"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    (out / "time.json").write_text(json.dumps(rep, indent=1))
    return rep


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--variants", default="page,clip,page-nobatch,alone")
    ap.add_argument("--crops", default=str(LIST))
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--from-saved", action="store_true", help="do not run the detectors: read the predictions of each variant in --out and measure them again")
    ap.add_argument("--time", action="store_true", help="only the timing of 10 pages (writes time.json in --out)")
    ap.add_argument("--limit", type=int, default=0, help="only the first N crops (a quick try)")
    a = ap.parse_args(argv)
    if a.time:
        Path(a.out).mkdir(parents=True, exist_ok=True)
        print(json.dumps(time_pages(Path(a.out), a.workers), indent=1))
        return 0
    crops = MG.read_crops(Path(a.crops))
    MG.check_crops(crops)  # pasajes train / dev only
    if a.limit:
        crops = crops[: a.limit]
    rows = crop_rows()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    runner = None if a.from_saved else L.Runner(workers=a.workers)
    allp, report = {}, {"crops": len(crops), "variants": {}}
    for v in a.variants.split(","):
        t0 = time.perf_counter()
        if a.from_saved:
            allp[v] = {c: json.loads((out / v / f"{c}.json").read_text()) for c in crops if (out / v / f"{c}.json").is_file()}
            report["variants"][v] = {"time": json.loads((out / "report.json").read_text())["variants"][v]["time"]}
            continue
        if v == "alone":
            preds, tm = run_alone(crops, rows, runner)
            al = None
        else:
            render = "clip" if v == "clip" else "page"
            preds, al, tm = run_lineas(crops, rows, render, parallel=v != "page-nobatch", batch=v != "page-nobatch", runner=runner)
        tm["total"] = time.perf_counter() - t0
        allp[v] = preds
        d = out / v
        d.mkdir(parents=True, exist_ok=True)
        for c, p in preds.items():
            (d / f"{c}.json").write_text(json.dumps(p))
        if al is not None:
            (d / "align.json").write_text(json.dumps(al, indent=0))
        report["variants"][v] = {"time": tm}
        print(f"[{v}] {len(preds)} crops in {tm['total']:.0f}s", flush=True)
    if runner:
        runner.close()
    # measures
    gm, sm = {}, {}
    for v, preds in allp.items():
        for thr in (0.0, 0.5):
            s, rws, res = grupos_measure(preds, crops, thr)
            gm[(v, thr)] = rws
            bl = s["all"]
            report["variants"][v][f"grupos_thr{thr}"] = {"truth": bl["truth_grupos"], "exact": bl["exact"], "by_kind": bl["by_kind"],
                                                         "predicted": s.get("predicted", None), "pred_summary": {k: s[k] for k in s if k.startswith("pred")}}
        tot, per = sil_measure(preds, crops)
        sm[v] = per
        report["variants"][v]["silencios"] = dict(tot)
        m = MS.measure_crops(out / v, "val", SIL_THR, [], [])
        report["variants"][v]["silencios_official"] = {"crops": m["crops"], "classes": m["classes"], "median_iou": m["median_iou"]}
    base = "alone" if "alone" in allp else None
    for v in allp:
        if base and v != base:
            report["variants"][v]["grupos_changes_vs_alone"] = compare_grupos(gm[(v, 0.0)], gm[(base, 0.0)], v, base)
            report["variants"][v]["silencios_changes_vs_alone"] = compare_sil(sm[v], sm[base], v, base)
    if "page" in allp and "page-nobatch" in allp:
        report["batch_equivalence"] = {"grupos_changes": compare_grupos(gm[("page", 0.0)], gm[("page-nobatch", 0.0)], "page", "page-nobatch"),
                                       "silencios_changes": compare_sil(sm["page"], sm["page-nobatch"], "page", "page-nobatch"), "diff": batch_diff(allp["page"], allp["page-nobatch"])}
    if "page" in allp and "clip" in allp:
        report["page_vs_clip"] = {"grupos_changes": compare_grupos(gm[("page", 0.0)], gm[("clip", 0.0)], "page", "clip"), "silencios_changes": compare_sil(sm["page"], sm["clip"], "page", "clip"),
                                  "diff": batch_diff(allp["page"], allp["clip"])}
    if "page" in allp and "alone" in allp:
        report["page_vs_alone_diff"] = batch_diff(allp["page"], allp["alone"])
    (out / "report.json").write_text(json.dumps(report, indent=1, default=str))
    for v, r in report["variants"].items():
        g = r["grupos_thr0.0"]
        print(f"{v:14s} grupos exact {g['exact']}/{g['truth']}  silencios {r['silencios']}  (official {r['silencios_official']['classes']})")
    return 0


def batch_diff(A: dict, B: dict) -> dict:
    """The difference between two predictions of the same crops: detections without a partner (IoU >= 0.5) and, among the pairs, the largest box and score differences."""
    d = Counter()
    mx = {"box": 0.0, "score": 0.0, "pairs": 0}
    for c in A:
        if c not in B:
            continue
        for key in ("grupos", "cabezas", "palos", "silencios"):
            pairs, ua, ub = match_boxes([x["box"] for x in A[c][key]], [x["box"] for x in B[c][key]])
            d[key + "_unmatched"] += len(ua) + len(ub)
            for i, j in pairs:
                x, y = A[c][key][i], B[c][key][j]
                mx["pairs"] += 1
                mx["box"] = max(mx["box"], max(abs(p - q) for p, q in zip(x["box"], y["box"])))
                mx["score"] = max(mx["score"], abs(x["score"] - y["score"]))
    return {"unmatched": dict(d), **mx}


if __name__ == "__main__":
    sys.exit(main())
