"""Select the líneas the pattern finders look at (08, task 3.4).

Usage (from ``aitu-backend``)::

    PYTHONPATH=ocr taskset -c 16-31 uv run python ocr/lab/select_lineas.py signals --ink --jobs 2 --check-only
    PYTHONPATH=ocr taskset -c 16-31 uv run python ocr/lab/select_lineas.py pick --n 200 --tag check-trial
    ... pick --n 3000 --tag train --exclude-pdfs test-pdfs.csv      # and --only-pdfs test-pdfs.csv for the test pick

``signals``: one row per línea of every segmented unique page with status ok (``dataset/selection/signals.csv``).
``pick``: draws líneas by the rules of ``select_lineas.yaml`` (``dataset/selection/lineas-<tag>.csv``).
Widths are in staff spaces (page ``space`` of the JSON). ``ink_*``: fraction of black pixels per compás after the
staff lines are removed, on a render of the línea box at 8 px per staff space.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import random
import statistics
import sys
import time
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import yaml

OCR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(OCR))
from aitu_ocr.pdfs import pdf_path  # noqa: E402

SEG = OCR / "dataset/segments"
INV = OCR / "dataset/inventory"
SEL = OCR / "dataset/selection"
SIGNAL_COLS = ["pdf_id", "page", "linea", "print_id", "family", "composer", "staff_space_px", "n_pentagramas", "roles",
               "extra_kinds", "has_small", "n_compases", "joined_by", "flags", "compas_width_min", "compas_width_median"]
INK_COLS = ["ink_max", "ink_median"]
PX_PER_SPACE = 8.0


def read_csv(p):
    with open(p, newline="") as f:
        return list(csv.DictReader(f))


# ---------------------------------------------------------------- signals

def ink_fractions(page, seg, lineas, pix_cache={}):
    """Per línea: list of the ink fraction of each compás."""
    import cv2
    import pymupdf as fitz
    import numpy as np

    space = seg["space"]
    zoom = min(PX_PER_SPACE / space, 8000 / max(seg["size"]))
    pg = page
    pm = pg.get_pixmap(matrix=fitz.Matrix(zoom, zoom), colorspace=fitz.csGRAY, alpha=False)
    img = np.frombuffer(pm.samples, np.uint8).reshape(pm.h, pm.w)
    black = (img < 150).astype(np.uint8)
    # staff lines: long horizontal runs
    k = max(5, int(round(PX_PER_SPACE * 3)))
    lines = cv2.morphologyEx(black, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (k, 1)))
    lines = cv2.dilate(lines, np.ones((3, 1), np.uint8))
    ink = black & (1 - lines)
    out = []
    for ln in lines_of(seg):
        x0, y0, x1, y1 = [v * zoom for v in ln["box"]]
        ys, ye = max(0, int(y0)), min(ink.shape[0], int(math.ceil(y1)))
        vals = []
        for c in ln["compases"]:
            cx0, _, cx1, _ = [v * zoom for v in c["box"]]
            xs, xe = max(0, int(cx0)), min(ink.shape[1], int(math.ceil(cx1)))
            area = (xe - xs) * (ye - ys)
            vals.append(float(ink[ys:ye, xs:xe].sum()) / area if area > 0 else 0.0)
        out.append(vals)
    return out


def lines_of(seg):
    return seg["lineas"]


def page_rows(args):
    pdf_id, pnum, meta, with_ink = args
    t0 = time.time()
    f = SEG / pdf_id / f"p{pnum:04d}.json"
    seg = json.loads(f.read_text())
    if seg.get("status") != "ok" or not seg["lineas"]:
        return pdf_id, pnum, [], 0.0
    space = seg["space"] or 1.0
    inks = None
    if with_ink:
        import pymupdf as fitz
        doc = fitz.open(str(pdf_path(pdf_id)))
        try:
            inks = ink_fractions(doc[pnum - 1], seg, seg["lineas"])
        finally:
            doc.close()
    rows = []
    for ln in seg["lineas"]:
        pents = ln["pentagramas"]
        widths = [(c["box"][2] - c["box"][0]) / space for c in ln["compases"]]
        r = dict(meta, pdf_id=pdf_id, page=pnum, linea=ln["index"], n_pentagramas=len(pents),
                 roles="+".join(p["role"] for p in pents),
                 extra_kinds="+".join(p.get("extra", "") for p in pents if p["role"] == "extra"),
                 has_small=int(any(p.get("small") for p in pents)), n_compases=len(ln["compases"]),
                 joined_by=ln.get("joined_by", ""), flags="+".join(ln.get("flags", [])),
                 compas_width_min=round(min(widths), 2) if widths else "",
                 compas_width_median=round(statistics.median(widths), 2) if widths else "")
        if inks is not None:
            v = inks[ln["index"] - 1] if ln["index"] - 1 < len(inks) else []
            r["ink_max"] = round(max(v), 4) if v else ""
            r["ink_median"] = round(statistics.median(v), 4) if v else ""
        rows.append(r)
    return pdf_id, pnum, rows, time.time() - t0


def init_worker():
    os.environ["OMP_NUM_THREADS"] = "1"
    try:
        import cv2
        cv2.setNumThreads(1)
    except Exception:
        pass


def cmd_signals(a):
    pdfs = {r["pdf_id"]: r for r in read_csv(INV / "pdfs.csv")}
    prints = {r["print_id"]: r for r in read_csv(INV / "prints.csv")}
    pages = {(r["pdf_id"], int(r["page"])): r for r in read_csv(INV / "pages.csv")}
    if a.check_only:
        want = {(r["pdf_id"], int(r["page"])) for r in read_csv(SEG / "check-pages.csv")}
    else:
        want = None
    jobs = []
    for f in sorted(SEG.glob("*/p*.json")):
        pid, pn = f.parent.name, int(f.stem[1:])
        if want is not None and (pid, pn) not in want:
            continue
        pr = pages.get((pid, pn))
        if pid not in pdfs or pr is None or pr["unique_page"] != "yes":
            continue
        d = pdfs[pid]
        meta = dict(print_id=d["print_id"], family=prints.get(d["print_id"], {}).get("family", ""),
                    composer=d["composer"], staff_space_px=pr["staff_space_px"] or d["staff_space_px"])
        jobs.append((pid, pn, meta, a.ink))
    cols = SIGNAL_COLS + (INK_COLS if a.ink else [])
    SEL.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    allrows, secs, nok = [], [], 0
    with ProcessPoolExecutor(a.jobs, initializer=init_worker) as ex:
        for pid, pn, rows, s in ex.map(page_rows, jobs, chunksize=1):
            if rows:
                nok += 1
                secs.append(s)
            allrows += rows
    with open(a.out or SEL / "signals.csv", "w", newline="") as f:
        w = csv.DictWriter(f, cols)
        w.writeheader()
        w.writerows(allrows)
    wall = time.time() - t0
    print(f"{len(jobs)} unique pages read, {nok} with líneas, {len(allrows)} líneas -> {a.out or SEL / 'signals.csv'}")
    if secs:
        print(f"time per page: {statistics.mean(secs):.2f} s mean, {statistics.median(secs):.2f} s median in a worker, "
              f"{wall / len(jobs):.2f} s wall with {a.jobs} jobs (total {wall:.0f} s)")


# ---------------------------------------------------------------- pick

def cmd_pick(a):
    cfg = yaml.safe_load(open(a.config))
    rng = random.Random(a.seed)
    n = a.n or cfg["n_default"]
    pdfs = {r["pdf_id"]: r for r in read_csv(INV / "pdfs.csv")}
    prints = {r["print_id"]: r for r in read_csv(INV / "prints.csv")}
    pages = read_csv(INV / "pages.csv")
    excl = {r["pdf_id"] for r in read_csv(a.exclude_pdfs)} if a.exclude_pdfs else set()
    only = {r["pdf_id"] for r in read_csv(a.only_pdfs)} if a.only_pdfs else None

    def allowed(pid):
        return pid not in excl and (only is None or pid in only)

    # unique music pages per print (whole library, over the allowed PDFs)
    npages = defaultdict(int)
    for r in pages:
        if r["unique_page"] == "yes" and r["page_kind"] == "music" and allowed(r["pdf_id"]):
            npages[pdfs[r["pdf_id"]]["print_id"]] += 1
    sig = [r for r in read_csv(a.signals or SEL / "signals.csv") if allowed(r["pdf_id"])]
    has_ink = bool(sig) and "ink_max" in sig[0]
    by_print = defaultdict(list)
    for r in sig:
        by_print[r["print_id"]].append(r)

    qc, sc = cfg["quota"], cfg["signals"]
    weights = {}
    for p in by_print:
        w = max(npages.get(p, 0), 1) ** qc["weight_power"]
        pr = prints[p]
        b = qc["boosts"]
        try:
            if float(pr["staff_space_median"]) < b["small_staff"]["below_px"]:
                w *= b["small_staff"]["factor"]
        except ValueError:
            pass
        pdf_list = [d for d in pdfs.values() if d["print_id"] == p]
        if any("concerto" in d["work"].lower() for d in pdf_list):
            w *= b["concerto"]["factor"]
        for d in pdf_list:
            if d["pdf_id"] in b["pdf_ids"]:
                w *= b["pdf_ids"][d["pdf_id"]]
        if pr["family"] != "paderewski":
            w *= b["non_paderewski"]["factor"]
        weights[p] = w
    mn = min(qc["min_per_print"], max(1, int(0.5 * n / max(len(by_print), 1))))
    avail = {p: len(v) for p, v in by_print.items()}
    lo, hi = 0.0, 1e9
    def total(lam):
        return sum(min(avail[p], max(min(mn, avail[p]), lam * weights[p])) for p in avail)
    if total(hi) <= n:
        lam = hi
    else:
        for _ in range(100):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if total(mid) < n else (lo, mid)
        lam = lo
    quota = {p: int(round(min(avail[p], max(min(mn, avail[p]), lam * weights[p])))) for p in avail}

    picked = []
    for p, rows in by_print.items():
        for r in rows:
            r["_sig"] = []
        flagged = lambda r: any(x in r["flags"].split("+") for x in sc["excluded_flags"])
        widths = [float(r["compas_width_median"]) for r in rows if r["compas_width_median"] and not flagged(r)]
        wmed = statistics.median(widths) if widths else 0
        inks = sorted(float(r["ink_max"]) for r in rows if has_ink and r["ink_max"] not in ("", None))
        ink_thr = inks[min(len(inks) - 1, int(sc["ink_top_quantile"] * len(inks)))] if inks else None
        for r in rows:
            if flagged(r):
                continue
            if sc["extra_pentagrama"] and "extra" in r["roles"].split("+"):
                r["_sig"].append("extra")
            if sc["small_pentagrama"] and r["has_small"] == "1":
                r["_sig"].append("small")
            if ink_thr is not None and r["ink_max"] not in ("", None) and float(r["ink_max"]) >= ink_thr and len(inks) >= 10:
                r["_sig"].append("ink")
            if r["compas_width_min"] and wmed and float(r["compas_width_min"]) < sc["narrow_compas_fraction"] * wmed:
                r["_sig"].append("narrow")
        pool = [r for r in rows if not (sc["drop_flags_from_random"] and flagged(r))]
        cnt_pdf, cnt_page = defaultdict(int), defaultdict(int)
        chosen = set()

        def draw(cands, k, reason):
            for _ in range(k):
                cs = [r for r in cands if id(r) not in chosen and cnt_page[(r["pdf_id"], r["page"])] < cfg["quota"]["max_per_page"]]
                if not cs:
                    return
                ws = [1 / (1 + cfg["spread"]["pdf_penalty"] * cnt_pdf[r["pdf_id"]]) /
                      (1 + cfg["spread"]["page_penalty"] * cnt_page[(r["pdf_id"], r["page"])]) for r in cs]
                r = rng.choices(cs, ws)[0]
                chosen.add(id(r))
                cnt_pdf[r["pdf_id"]] += 1
                cnt_page[(r["pdf_id"], r["page"])] += 1
                picked.append(dict(r, reason=reason if reason != "signal" else "signal:" + "+".join(r["_sig"])))

        q = quota[p]
        with_sig = [r for r in pool if r["_sig"]]
        draw(with_sig, min(len(with_sig), int(round(q * sc["share"]))), "signal")
        draw(pool, q - len(chosen), "random")
    cols = SIGNAL_COLS + (INK_COLS if has_ink else []) + ["reason"]
    out = SEL / f"lineas-{a.tag}.csv"
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(sorted(picked, key=lambda r: (r["pdf_id"], int(r["page"]), int(r["linea"]))))
    print(f"{len(picked)} líneas picked (n={n}, min per print {mn}) -> {out}")
    print(f"{'print':45s} pages  avail quota picked  signal random")
    for p in sorted(quota):
        ps = [r for r in picked if r["print_id"] == p]
        ns = sum(r["reason"].startswith("signal") for r in ps)
        print(f"{p:45s} {npages.get(p, 0):5d} {avail[p]:6d} {quota[p]:5d} {len(ps):6d} {ns:7d} {len(ps) - ns:6d}")
    sigcount = defaultdict(int)
    for r in picked:
        for s in r["reason"].split(":")[-1].split("+") if r["reason"].startswith("signal") else ["(random)"]:
            sigcount[s] += 1
    print("picked by signal (a línea can have several):", dict(sigcount))
    allc = defaultdict(int)
    for r in sig:
        if r["_sig"] if "_sig" in r else False:
            for s in r["_sig"]:
                allc[s] += 1
    print("available líneas by signal:", dict(allc), "of", len(sig))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("signals")
    s.add_argument("--ink", action="store_true")
    s.add_argument("--jobs", type=int, default=2)
    s.add_argument("--check-only", action="store_true", help="only the pages of segments/check-pages.csv")
    s.add_argument("--out")
    s.set_defaults(fn=cmd_signals)
    p = sub.add_parser("pick")
    p.add_argument("--n", type=int, default=3000)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--tag", required=True)
    p.add_argument("--exclude-pdfs")
    p.add_argument("--only-pdfs")
    p.add_argument("--config", default=str(OCR / "lab/select_lineas.yaml"))
    p.add_argument("--signals")
    p.set_defaults(fn=cmd_pick)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
