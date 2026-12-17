"""Task 3.7 of implementation 09: the printed table of contents as evidence (``aitu_backend.skeleton.contents``).

    cd aitu-backend && AITU_TESSEROCR_PATH=... AITU_TESSDATA=... OMP_NUM_THREADS=1 PYTHONPATH=ocr:src taskset -c 24-31 \\
        .venv/bin/python -m lab.skeleton.contents_eval [--books ID ...] [--former-heldout] [--no-shortlist]

Per book, on the dev books only (blind books are refused): the contents pages found against the truth page kinds, the entries read, the
printed page numbers read (share of the music pages; reads that disagree with the offset fit), the offset stretches, and, for the true
work starts, the share whose start page an entry nominates (recall), the entries that nominate a page with no work start (false: split
into "a part starts there" and "nothing starts there"), and how many of the work starts that the layout shortlist missed an entry
nominates. Results in ``/mnt/ssd2/aimpromptu/ocr/skeleton/runs/contents/`` (one JSON per book and ``summary.md``).

``--former-heldout`` adds the six books that ``books.json`` still labels ``heldout`` (dev since 2026-12-15 by the notes).
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

from lab.skeleton import evaluate as ev

OUT = Path("/mnt/ssd2/aimpromptu/ocr/skeleton/runs/contents")
LIB = Path("/mnt/ssd2/aimpromptu/ocr/partituras")


def book_list(ids: list[str] | None, former: bool) -> list[dict]:
    books = json.loads((ev.DATASET / "books.json").read_text())["books"]
    keep = ("dev", "heldout") if former else ("dev",)
    out = [b for b in books if b["split"] in keep]
    if ids:
        out = [b for b in out if b["pdf_id"] in ids]
    return out


def shortlist_misses(pid: str, train_ids: list[str], truth_works: set, sig, kinds) -> tuple[set, int]:
    """(true work starts the layout shortlist misses, size of the shortlist) for ``pid``, a model fitted on the other books."""
    from aitu_backend.skeleton.split import candidates_of, fit_model, layout_features

    ow_train, _ = ev.onework_split()
    tbs = ev.make_train_books(train_ids, "dev", False, ow_train)
    model = fit_model(tbs, with_text=False)
    cands = candidates_of(sig, kinds)
    X = np.array([layout_features(c.ps, c.ln, c.idx) for c in cands], dtype=float)
    sc = np.maximum(model.layout["work"].prob(X), model.layout["part"].prob(X))
    sl = sc >= model.low
    sl[0] = True
    in_list = {c.pos for c, s in zip(cands, sl) if s}
    return {p for p in truth_works if p not in in_list}, int(sl.sum())


def evaluate_book(b: dict, shortlist: bool, train_ids: list[str], reader_langs: str = "eng+deu+fra") -> dict:
    from aitu_backend.skeleton.contents import page_numbers, read_contents_full
    from aitu_backend.skeleton.split import page_kinds
    from aitu_backend.skeleton.text import TesseractReader

    pid = b["pdf_id"]
    t = ev.load_truth(pid, "dev")
    sig = ev.load_signals(pid)
    path = str(LIB / t["pdf"])
    reader = TesseractReader(langs=reader_langs, threads=1, pdf_path=lambda _pid, p=path: p)
    t0 = time.perf_counter()
    kinds = page_kinds(sig, reader)
    tn = time.perf_counter()
    nums_all = page_numbers(path, sig, reader, kinds=kinds)  # always read here (the library reads them only when it found a contents page)
    t_numbers = time.perf_counter() - tn
    res = read_contents_full(path, sig, reader, kinds, numbers=nums_all)
    secs = time.perf_counter() - t0

    tk = {int(p): k for p, k in t["page_kinds"].items()}
    true_contents = {p for p, k in tk.items() if k == "contents"}
    found = {c.page for c in res.pages if c.is_contents}
    scanned = {c.page for c in res.pages}
    music_truth = {p for p, k in tk.items() if k == "music"}

    works, parts = ev._truth_sets(t)
    work_pages = {p for p, _ in works}
    part_pages = {p for p, _ in parts}
    # work starts, by page: a page where several works start counts once per page for the nomination
    nominated = {e.pdf_page for e in res.entries if e.pdf_page is not None}
    nom_work = [p for p in work_pages if p in nominated]
    false_entries = [e for e in res.entries if e.pdf_page is not None and e.pdf_page not in work_pages]
    false_part = [e for e in false_entries if e.pdf_page in part_pages]
    false_restart = [e for e in false_entries if e.evidence.get("restart")]  # entries of another volume of the edition (numbering restarts)
    false_none = [e for e in false_entries if e.pdf_page not in part_pages and not e.evidence.get("restart")]
    first_music = min(music_truth) if music_truth else None
    miss, sl_n = (set(), 0)
    miss_nom = []
    if shortlist:
        miss, sl_n = shortlist_misses(pid, train_ids, works, sig, kinds)
        miss_nom = [p for p in miss if p[0] in nominated]

    nums = res.numbers
    read = {p: n for p, n in nums.items() if n.value is not None and p in music_truth}
    outl = [p for p, n in read.items() if n.outlier]
    # entries by level
    lv = {0: 0, 1: 0}
    for e in res.entries:
        lv[min(e.level, 1)] += 1
    out = {
        "pdf_id": pid, "pages": sig.n_pages, "split": b["split"], "seconds": round(secs, 2),
        "seconds_detail": res.seconds, "seconds_numbers": round(t_numbers, 2),
        "contents_true": sorted(true_contents), "contents_found": sorted(found), "scanned": sorted(scanned),
        "contents_ok": sorted(found & true_contents), "contents_extra": sorted(found - true_contents), "contents_missed": sorted(true_contents - found),
        "entries": len(res.entries), "entries_with_page": sum(1 for e in res.entries if e.printed_page is not None),
        "entries_mapped": sum(1 for e in res.entries if e.pdf_page is not None), "levels": lv,
        "music_pages": len(music_truth), "numbers_read": len(read), "numbers_share": round(len(read) / max(len(music_truth), 1), 3),
        "numbers_outliers": len(outl), "segments": [{"offset": s.offset, "pdf": [s.pdf0, s.pdf1], "printed": [s.p0, s.p1], "n": s.n} for s in res.segments],
        "work_starts_pages": len(work_pages), "works_nominated": len(nom_work),
        "recall": round(len(nom_work) / max(len(work_pages), 1), 3) if true_contents else None,
        "false_entries": len(false_entries), "false_part_start": len(false_part), "false_restart": len(false_restart), "false_nothing": len(false_none),
        "false_list": [{"title": e.title[:60], "printed": e.printed_page, "pdf": e.pdf_page, "level": e.level} for e in false_none][:40],
        "shortlist_size": sl_n, "shortlist_missed": len(miss), "shortlist_missed_nominated": len(miss_nom),
        "first_music_page": first_music,
        "pages_detail": [{"page": c.page, "kind": c.kind, "score": c.score, "is_contents": c.is_contents, "n": c.n_rows, "seconds": round(c.seconds, 1)}
                         for c in res.pages],
        "entries_detail": [e.to_json() for e in res.entries],
        "missed_work_pages": sorted(p for p in work_pages if p not in nominated),
    }
    return out


def layout_misses_rescued(ids: list[str]) -> dict:
    """The work starts the layout stage alone does not pass (work score under the layout-only threshold of the model fitted on the other
    books) and how many of them an entry nominates (entries from the saved per-book results; no OCR)."""
    from aitu_backend.skeleton.split import candidates_of, fit_model, layout_features, page_kinds

    ow_train, _ = ev.onework_split()
    out = {}
    for pid in ids:
        f = OUT / f"{pid}.json"
        if not f.exists():
            continue
        d = json.loads(f.read_text())
        nominated = {e["pdf_page"] for e in d["entries_detail"] if e["pdf_page"] is not None}
        t = ev.load_truth(pid, "dev")
        sig = ev.load_signals(pid)
        kinds = page_kinds(sig, None)
        works, _parts = ev._truth_sets(t)
        model = fit_model(ev.make_train_books([i for i in ids if i != pid], "dev", False, ow_train), with_text=False)
        cands = candidates_of(sig, kinds)
        X = np.array([layout_features(c.ps, c.ln, c.idx) for c in cands], dtype=float)
        pw = model.layout["work"].prob(X)
        thr = model.th["layout"]["work"]
        passed = {c.pos for c, p in zip(cands, pw) if p >= thr}
        passed.add(cands[0].pos)
        miss = {w for w in works if w not in passed}
        low_all = np.maximum(pw, model.layout["part"].prob(X))
        short = {c.pos for c, p in zip(cands, low_all) if p >= model.low}
        short_miss = {w for w in works if w not in short}
        out[pid] = {"work_starts": len(works), "layout_only_missed": len(miss), "layout_only_missed_nominated": sum(1 for w in miss if w[0] in nominated),
                    "layout_only_threshold": round(float(thr), 3), "shortlist_missed": len(short_miss),
                    "shortlist_missed_nominated": sum(1 for w in short_miss if w[0] in nominated),
                    "layout_only_false_starts_on_nominated_pages": 0}
        print(pid, out[pid], flush=True)
    (OUT / "rescue.json").write_text(json.dumps(out, indent=1))
    return out


def onework_false_positives(reader_langs: str = "eng+deu+fra") -> dict:
    """The one-work Chopin files print no table of contents: every contents page found there is a false positive. Also the time per file."""
    from aitu_backend.skeleton.contents import read_contents_full
    from aitu_backend.skeleton.split import page_kinds
    from aitu_backend.skeleton.text import TesseractReader

    out = {"files": 0, "pages": 0, "false_pages": [], "entries": 0, "seconds": 0.0}
    for f in ev.onework_files():
        pid = f["pdf_id"]
        try:
            sig = ev.load_signals(pid)
        except FileNotFoundError:
            continue
        path = str(LIB / f["pdf"])
        reader = TesseractReader(langs=reader_langs, threads=1, pdf_path=lambda _p, p=path: p)
        t0 = time.perf_counter()
        kinds = page_kinds(sig, reader)
        res = read_contents_full(path, sig, reader, kinds)
        out["seconds"] += time.perf_counter() - t0
        out["files"] += 1
        out["pages"] += sig.n_pages
        out["entries"] += len(res.entries)
        bad = [c.page for c in res.pages if c.is_contents]
        if bad:
            out["false_pages"].append({"pdf_id": pid, "pages": bad, "entries": len(res.entries)})
    out["seconds"] = round(out["seconds"], 1)
    return out


def debussy_timing(workers: int = 4, reader_langs: str = "eng+deu+fra") -> dict:
    """The 463-page timing book (no truth): signals (not counted), then the contents (kinds, candidates, page numbers) with one thread."""
    from aitu_backend.skeleton.contents import page_numbers, read_contents_full
    from aitu_backend.skeleton.signals import book_signals
    from aitu_backend.skeleton.split import page_kinds
    from aitu_backend.skeleton.text import TesseractReader

    path = str(LIB / "Debussy/full_works.pdf")
    sig = book_signals(path, workers=workers)
    reader = TesseractReader(langs=reader_langs, threads=1, pdf_path=lambda _p: path)
    t0 = time.perf_counter()
    kinds = page_kinds(sig, reader)
    t1 = time.perf_counter()
    nums = page_numbers(path, sig, reader, kinds=kinds)
    t2 = time.perf_counter()
    res = read_contents_full(path, sig, reader, kinds, numbers=nums)
    t3 = time.perf_counter()
    return {"pages": sig.n_pages, "kinds_s": round(t1 - t0, 1), "numbers_s": round(t2 - t1, 1), "contents_s": round(t3 - t2, 1),
            "total_s": round(t3 - t0, 1), "candidates": [c.page for c in res.pages], "contents_found": [c.page for c in res.pages if c.is_contents],
            "entries": len(res.entries), "numbers_read": sum(1 for n in nums.values() if n.value is not None), "music_pages": len(nums),
            "segments": [{"offset": s.offset, "pdf": [s.pdf0, s.pdf1], "n": s.n} for s in res.segments],
            "entries_head": [e.to_json() for e in res.entries[:12]]}


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--books", nargs="*", help="pdf_ids (default: all dev books)")
    ap.add_argument("--former-heldout", action="store_true", help="include the six books books.json still labels heldout")
    ap.add_argument("--no-shortlist", action="store_true", help="skip the leave-one-book-out layout shortlist (slow)")
    ap.add_argument("--summary", action="store_true", help="only rebuild summary.md from the JSON files")
    ap.add_argument("--rescue", action="store_true", help="layout-only misses nominated by an entry, from the saved results -> rescue.json")
    ap.add_argument("--onework", action="store_true", help="contents pages found in the one-work Chopin files (all false) -> onework.json")
    ap.add_argument("--debussy", action="store_true", help="timing on Debussy full_works (463 pages) -> debussy.json")
    a = ap.parse_args(argv)
    OUT.mkdir(parents=True, exist_ok=True)
    if a.rescue:
        layout_misses_rescued([b["pdf_id"] for b in book_list(None, a.former_heldout)])
        return
    if a.onework:
        r = onework_false_positives()
        (OUT / "onework.json").write_text(json.dumps(r, indent=1))
        print(r)
        return
    if a.debussy:
        r = debussy_timing()
        (OUT / "debussy.json").write_text(json.dumps(r, indent=1, ensure_ascii=False))
        print({k: v for k, v in r.items() if k != "entries_head"})
        return
    books = book_list(a.books, a.former_heldout)
    ids = [b["pdf_id"] for b in book_list(None, a.former_heldout)]
    if not a.summary:
        for b in books:
            pid = b["pdf_id"]
            print(f"== {pid}", flush=True)
            r = evaluate_book(b, not a.no_shortlist, [i for i in ids if i != pid])
            (OUT / f"{pid}.json").write_text(json.dumps(r, indent=1, ensure_ascii=False))
            print(f"   {r['seconds']}s contents true {r['contents_true']} found {r['contents_found']} entries {r['entries']} "
                  f"nums {r['numbers_read']}/{r['music_pages']} recall {r['recall']} false {r['false_entries']}", flush=True)
    write_summary(ids)


def write_summary(ids: list[str]) -> None:
    rows = []
    for f in sorted(OUT.glob("*.json")):
        d = json.loads(f.read_text())
        rows.append(d)
    lines = ["# contents_eval summary", "",
             "| book | pages | contents true | found | entries (page, mapped) | numbers read | outliers | stretches | work pages | nominated (recall) | false (part/none/restart) | shortlist missed -> nominated | s |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for d in rows:
        lines.append(f"| {d['pdf_id']} | {d['pages']} | {d['contents_true']} | {d['contents_found']} | {d['entries']} ({d['entries_with_page']}, {d['entries_mapped']}) | "
                     f"{d['numbers_read']}/{d['music_pages']} ({100 * d['numbers_share']:.0f}%) | {d['numbers_outliers']} | {len(d['segments'])} | "
                     f"{d['work_starts_pages']} | {d['works_nominated']} ({d['recall']}) | {d['false_entries']} ({d['false_part_start']}/{d['false_nothing']}/{d.get('false_restart', 0)}) | "
                     f"{d['shortlist_missed']} -> {d['shortlist_missed_nominated']} | {d['seconds']} |")
    (OUT / "summary.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
