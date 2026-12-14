"""Task 1.1 of implementation 09: choose the speed bench and the 150-page test, by code, reproducibly.

    cd aitu-backend && OMP_NUM_THREADS=1 PYTHONPATH=ocr:src taskset -c 16-19 .venv/bin/python -m lab.fast.bench choose \
        --out ../context/implementations/09-ocr-fast/09-speed-bench.json [--seed 9] [--procs 3] [--rescan]
    ... -m lab.fast.bench show <json>

``choose`` samples candidate pages over the whole corpus (seeded), segments each one with the classical segmenter
(``aitu_ocr.segment.segment_page``, CPU, no network), measures líneas, staffs, bars and an ink density (share of dark pixels
inside the ink boxes of the líneas), and picks about 40 pages: the 7 named pages of the 08 trial (always), at least 3 stratified pages
of every composer folder, at most 2 pages of a PDF (the named sets aside), balanced over the cells light/medium/dense x
few/some/many líneas. The 150-page test is a real PDF of 140-170 pages that is a collection of works, of typical density.
Pages are numbered from 1. The scan is stored in ``SCAN`` so that a second ``choose`` with the same seed costs nothing.
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
import time
from datetime import datetime, timezone
from multiprocessing import Pool
from pathlib import Path

ROOT = Path("/mnt/ssd2/aimpromptu/ocr/partituras")
SCRATCH = Path("/mnt/ssd2/aimpromptu/ocr/fast/bench")
SCAN = SCRATCH / "scan.json"
SEED = 9
BENCH_PAGES = 40

# The three page sets of the 08 trial (Phase 5, task 5.5). "Op. 2" is Chopin's Op. 2 variations (a book of the Chopin
# archive, 24 pages, with an extra staff), not Beethoven's; the Nocturne is the one-work PDF of Op. 9/2 (3 pages).
NAMED = [
    ("Chopin/archive/chopin_op2_variations.pdf", [9, 10, 11], "Op. 2 p9-11"),
    ("Chopin/nocturnes/nocturne_op9_no2.pdf", [1, 2], "Nocturne Op. 9/2 p1-2"),
    ("Schubert/impromptus_moments_musicals.pdf", [6, 7], "Schubert Impromptus p6-7"),
]
SKIP_FIRST = 2  # covers and title pages of a book (PDFs of more than 8 pages)
MAX_PER_PDF = 2  # stratified pages of a PDF (3 more when a composer has no other PDF)
MAX_LINEAS = 12  # a page with more is a segmenter oddity, not a typical page
TEST150_RANGE = (140, 170)


# ---------------------------------------------------------------------------------------------------------- corpus

def list_pdfs() -> list[Path]:
    return sorted(p for p in ROOT.rglob("*.pdf") if not any(part.startswith(".") for part in p.relative_to(ROOT).parts))


def count_pages(path: Path) -> tuple[int, int]:
    """(pages, characters of text on the first 3 pages)."""
    import pymupdf
    with pymupdf.open(path) as d:
        n = len(d)
        t = sum(len(d[i].get_text().strip()) for i in range(min(n, 3)))
    return n, t


def sample_pages(n: int, rng: random.Random) -> list[int]:
    """Candidate pages (from 1) of a PDF of ``n`` pages: few for a short work, more for a book."""
    first = SKIP_FIRST + 1 if n > 8 else 1
    last = n - 1 if n > 8 else n
    pool = list(range(first, last + 1))
    k = 3 if n <= 8 else 5 if n < 60 else 12
    return sorted(rng.sample(pool, min(k, len(pool))))


# --------------------------------------------------------------------------------------------------------- scanning

def scan_page(args: tuple[str, int]) -> dict:
    """Segment page ``page`` of a PDF (relative path) and measure it. Never raises."""
    rel, page = args
    import numpy as np
    import pymupdf
    from aitu_ocr.segment import segment_page
    out = {"pdf": rel, "page": page}
    try:
        t0 = time.perf_counter()
        seg = segment_page(str(ROOT / rel), page)
        out.update(status=seg.status, seconds=round(time.perf_counter() - t0, 3))
        lines = seg.lineas
        out["lineas"] = len(lines)
        out["staffs"] = sum(len(ln.pentagramas) for ln in lines)
        out["bars"] = sum(len(ln.compases) for ln in lines)
        out["density"] = 0.0
        if lines:
            zoom = 0.5
            with pymupdf.open(ROOT / rel) as d:
                pix = d[page - 1].get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), colorspace=pymupdf.csGRAY)
            g = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.h, pix.w)
            dark = area = 0
            for ln in lines:
                x0, y0, x1, y1 = ln.ink
                a, b, c, e = max(0, int(y0 * zoom)), max(0, int(y1 * zoom)), max(0, int(x0 * zoom)), max(0, int(x1 * zoom))
                reg = g[a:b, c:e]
                dark += int((reg < 128).sum())
                area += int(reg.size)
            out["density"] = round(dark / area, 4) if area else 0.0
    except Exception as e:  # noqa: BLE001
        out.update(status="error", message=f"{type(e).__name__}: {e}", lineas=0, staffs=0, bars=0, density=0.0)
    return out


def scan(seed: int, procs: int, rescan: bool) -> dict:
    """{"seed", "pdfs": {rel: {"pages": n, "text": chars}}, "cands": [page records]}; cached in SCAN."""
    if SCAN.exists() and not rescan:
        d = json.loads(SCAN.read_text())
        if d.get("seed") == seed:
            return d
    rng = random.Random(seed)
    pdfs, jobs = {}, []
    t0 = time.time()
    for p in list_pdfs():
        rel = str(p.relative_to(ROOT))
        n, text = count_pages(p)
        pdfs[rel] = {"pages": n, "text": text}
        pages = set(sample_pages(n, rng))
        for name_pdf, name_pages, _ in NAMED:
            if rel == name_pdf:
                pages |= set(name_pages)
        jobs += [(rel, pg) for pg in sorted(pages)]
    print(f"{len(pdfs)} PDFs, {sum(v['pages'] for v in pdfs.values())} pages, {len(jobs)} candidates "
          f"({time.time() - t0:.0f} s to count)", flush=True)
    cands = []
    with Pool(procs) as pool:
        for i, r in enumerate(pool.imap(scan_page, jobs, chunksize=4), 1):
            cands.append(r)
            if i % 100 == 0:
                print(f"  scanned {i}/{len(jobs)} ({time.time() - t0:.0f} s)", flush=True)
    d = {"seed": seed, "pdfs": pdfs, "cands": cands}
    SCRATCH.mkdir(parents=True, exist_ok=True)
    SCAN.write_text(json.dumps(d))
    return d


# ------------------------------------------------------------------------------------------------------- choosing

def composer_of(rel: str) -> str:
    return rel.split("/")[0]


def lines_bucket(n: int) -> int:
    return 0 if n <= 4 else 1 if n <= 6 else 2


def choose_pages(cands: list[dict], seed: int) -> tuple[list[dict], dict]:
    rng = random.Random(seed + 1)
    ok = [c for c in cands if c["status"] == "ok" and 2 <= c["lineas"] <= MAX_LINEAS and c["density"] > 0]
    dens = sorted(c["density"] for c in ok)
    lo, hi = dens[len(dens) // 3], dens[2 * len(dens) // 3]
    for c in ok:
        c["class"] = "light" if c["density"] < lo else "dense" if c["density"] >= hi else "medium"
        c["composer"] = composer_of(c["pdf"])
    thresholds = {"light_below": lo, "dense_from": hi, "basis": f"terciles of {len(ok)} sampled pages"}
    byk = {(c["pdf"], c["page"]): c for c in ok}
    chosen: list[dict] = []
    for rel, pages, label in NAMED:
        for pg in pages:
            c = byk.get((rel, pg))
            if c is None:
                raise SystemExit(f"named page {rel} p{pg} did not segment ({label})")
            chosen.append({**c, "why": f"named set: {label}"})
    named_keys = {(c["pdf"], c["page"]) for c in chosen}
    composers = sorted({c["composer"] for c in ok})
    classes = ("light", "medium", "dense")
    per_composer_min = 3  # stratified pages a composer gets besides the named ones

    def cell(c: dict) -> tuple[str, int]:
        return c["class"], lines_bucket(c["lineas"])

    def counts() -> tuple[dict, dict, dict]:
        cc, pc, kc = {}, {}, {}
        for c in chosen:
            cc[c["composer"]] = cc.get(c["composer"], 0) + 1
            pc[c["pdf"]] = pc.get(c["pdf"], 0) + 1
            kc[cell(c)] = kc.get(cell(c), 0) + 1
        return cc, pc, kc

    pool_ = [c for c in ok if (c["pdf"], c["page"]) not in named_keys]
    while len(chosen) < BENCH_PAGES:
        cc, pc, kc = counts()
        own = {m: sum(1 for x in chosen if x['composer'] == m and x['why'] == 'stratified') for m in composers}
        short = [m for m in composers if own[m] < per_composer_min]
        best, best_s = None, None
        for extra in (0, 1):  # a composer with a single PDF may exceed the cap by one
            for c in pool_:
                if pc.get(c["pdf"], 0) >= MAX_PER_PDF + extra + sum(1 for k in named_keys if k[0] == c["pdf"]):
                    continue
                if any(x["pdf"] == c["pdf"] and x["page"] == c["page"] for x in chosen):
                    continue
                if short and c["composer"] not in short:
                    continue
                s = -3.0 * cc.get(c["composer"], 0) - 2.0 * kc.get(cell(c), 0) - 1.5 * pc.get(c["pdf"], 0) + rng.random()
                if best_s is None or s > best_s:
                    best, best_s = c, s
            if best is not None:
                break
        if best is None:
            break
        chosen.append({**best, "why": "stratified"})
    chosen.sort(key=lambda c: (c["composer"], c["pdf"], c["page"]))
    return chosen, thresholds


def choose_test150(pdfs: dict, cands: list[dict]) -> dict:
    """A real PDF of 140-170 pages, not a one-work file, of typical density (mean over its sampled pages close to the
    corpus median), without a text layer (the works are split later by a text OCR), the closest to 150 pages."""
    ok = [c for c in cands if c["status"] == "ok" and c["lineas"] >= 1]
    med_d = statistics.median(c["density"] for c in ok)
    med_l = statistics.median(c["lineas"] for c in ok)
    rows = []
    for rel, v in pdfs.items():
        n = v["pages"]
        if composer_of(rel) == "Chopin" and "/archive/" not in rel:
            continue  # one work a file
        if n < 100:
            continue
        mine = [c for c in cands if c["pdf"] == rel]
        good = [c for c in mine if c["status"] == "ok" and c["lineas"] >= 1]
        if len(good) < 6:
            continue
        md = statistics.mean(c["density"] for c in good)
        ml = statistics.mean(c["lineas"] for c in good)
        fail = 1 - len(good) / len(mine)
        inside = TEST150_RANGE[0] <= n <= TEST150_RANGE[1]
        score = (abs(md - med_d) / med_d + abs(ml - med_l) / med_l + abs(n - 150) / 150 + 2 * fail
                 + (0.0 if v["text"] == 0 else 0.5) + (0.0 if inside else 5.0))
        rows.append((score, rel, n, md, ml, v["text"], inside))
    rows.sort()
    if not rows:
        raise SystemExit("no candidate for the 150-page test")
    _, rel, n, md, ml, text, inside = rows[0]
    why = (f"a real volume of {n} pages holding several works, no text layer" if text == 0
           else f"a real volume of {n} pages holding several works (text layer on its first pages)")
    why += (f"; mean density {md:.3f} (median of the corpus sample {med_d:.3f}), mean {ml:.1f} líneas a page "
            f"(median {med_l:.0f}); closest to 150 pages among the volumes in {TEST150_RANGE[0]}-{TEST150_RANGE[1]} "
            f"pages ranked by density, líneas and size")
    if not inside:
        why += "; EXCEPTION: no PDF has 140-170 pages, this is the closest"
    return {"pdf": rel, "pages": n, "why": why,
            "alternatives": [{"pdf": r[1], "pages": r[2], "score": round(r[0], 3)} for r in rows[1:5]]}


def choose(out: Path, seed: int, procs: int, rescan: bool) -> None:
    t0 = time.time()
    d = scan(seed, procs, rescan)
    cands = d["cands"]
    chosen, thr = choose_pages(cands, seed)
    test150 = choose_test150(d["pdfs"], cands)
    pages = [{"pdf": c["pdf"], "page": c["page"], "composer": c["composer"], "lineas": c["lineas"], "staffs": c["staffs"],
              "bars": c["bars"], "density": c["density"], "class": c["class"], "why": c["why"]} for c in chosen]
    failed = [f"{c['pdf']} p{c['page']}: {c['status']}" for c in cands if c["status"] != "ok" or c["lineas"] == 0]
    res = {"version": 1, "written": datetime.now(timezone.utc).isoformat(timespec="seconds"), "seed": seed,
           "root": str(ROOT), "pages": pages, "test150": test150, "classes": thr,
           "summary": {"pages": len(pages), "pdfs": len({p["pdf"] for p in pages}),
                       "composers": sorted({p["composer"] for p in pages}), "lineas": sum(p["lineas"] for p in pages),
                       "candidates": len(cands), "candidates_failed_or_empty": len(failed),
                       "classes": {k: sum(1 for p in pages if p["class"] == k) for k in ("light", "medium", "dense")}}}
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n")
    print(f"written {out}  ({time.time() - t0:.0f} s)")
    if failed:
        print(f"{len(failed)} candidates failed or had no líneas (left out): " + "; ".join(failed[:12]))
    show(out)


def show(path: Path) -> None:
    d = json.loads(Path(path).read_text())
    print(f"{'composer':12} {'pdf':58} {'page':>4} {'líneas':>6} {'class':>6}")
    for p in d["pages"]:
        print(f"{p['composer']:12} {p['pdf'][-58:]:58} {p['page']:>4} {p['lineas']:>6} {p['class']:>6}")
    s = d["summary"]
    print(f"{s['pages']} pages, {s['pdfs']} PDFs, {len(s['composers'])} composers, {s['lineas']} líneas; classes {s['classes']}")
    t = d["test150"]
    print(f"150-page test: {t['pdf']} ({t['pages']} pages) - {t['why']}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("choose")
    c.add_argument("--out", required=True, type=Path)
    c.add_argument("--seed", type=int, default=SEED)
    c.add_argument("--procs", type=int, default=3)
    c.add_argument("--rescan", action="store_true")
    s = sub.add_parser("show")
    s.add_argument("json", type=Path)
    a = ap.parse_args()
    if a.cmd == "choose":
        choose(a.out, a.seed, a.procs, a.rescan)
    else:
        show(a.json)


if __name__ == "__main__":
    sys.exit(main())
