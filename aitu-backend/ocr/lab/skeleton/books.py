"""Task 3.1 of implementation 09: the truth books, the one-work Chopin files and the segmentation cache.

    cd aitu-backend && OMP_NUM_THREADS=1 PYTHONPATH=ocr:src taskset -c 16-23 .venv/bin/python -m lab.skeleton.books choose
    ... -m lab.skeleton.books show [books|onework]
    ... -m lab.skeleton.books segment [--procs 8] [--only books|timing|onework] [--limit-temp 95]
    ... -m lab.skeleton.books stats

``choose`` writes ``ocr/dataset/skeleton/books.json`` (the books that two readers label, plus one 400-page book for the timing test
only) and ``chopin_onework.json`` (the Chopin files whose name names exactly one work). The choice is written here, by hand, from
looking at title pages and contents; ``choose`` checks it against the PDFs (page counts, rules) so a wrong edit fails loudly.
``segment`` runs the app's segmenter (``aitu_backend.ocr.core.segment.segment_page``, live) on every page of those PDFs and stores
the JSON of each page in ``SEGMENTS/<pdf_id>/pNNNN.json`` (resume-safe; temperature watched).
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import subprocess
import sys
import threading
import time
from multiprocessing import Pool
from pathlib import Path

from aitu_backend.ocr.core.pdfs import PARTITURAS, all_pdfs, pdf_id

OCR_ROOT = Path(__file__).resolve().parents[2]  # aitu-backend/ocr
OUT = OCR_ROOT / "dataset" / "skeleton"
BOOKS = OUT / "books.json"
ONEWORK = OUT / "chopin_onework.json"
SCRATCH = Path("/mnt/ssd2/aimpromptu/ocr/skeleton")
SEGMENTS = SCRATCH / "segments"
SCAN = Path("/mnt/ssd2/aimpromptu/ocr/fast/bench/scan.json")  # page counts of the 272 PDFs (09 Phase 1)

KINDS = ("collection", "multi-movement", "variations", "mixed-volume")
MAX_PAGES_BOOK = 350
MAX_PAGES_TOTAL = 2600
SPLITS = ("dev", "blind")
# The 6 books that were held out until 2026-12-14 (the splitter missed its target on them); they are dev books now.
WAS_HELDOUT = {"Beethoven/variations.pdf", "Chopin/archive/impromptus.pdf", "Chopin/archive/fantasia-berceuse-barcarolle.pdf",
               "Mozart/piano_concerto_no7.pdf", "Rachmaninoff/preludes.pdf", "Schubert/Klavierstucke_i.pdf"}

# (pdf below partituras, kind, split, why). Looked at: title pages and contents of each.
CHOICE: list[tuple[str, str, str, str]] = [
    ("Beethoven/variations.pdf", "variations", "dev",
     "Peters volume of 7 independent sets of variations (Op. 34, 35, 76, 120, ...), a contents page, a title per set, "
     "Thema / Var. N markers that start mid-page"),
    ("Brahms/works_1.pdf", "mixed-volume", "dev",
     "Band I: 4 sonatas (4 movements, tempo headings only), Ballades Op. 10 (numbered pieces of a cycle), 3 sets of variations"),
    ("Chopin/archive/preludes.pdf", "collection", "dev",
     "Préludes Op. 28 (24 short pieces, several to a page, numbered) plus the other preludes: works that start mid-page"),
    ("Chopin/archive/minor_works.pdf", "mixed-volume", "dev",
     "Short unrelated pieces of different genres and sizes (bolero, tarantella, march, fugue, dance), pieces that start mid-page"),
    ("Chopin/archive/variations.pdf", "variations", "dev",
     "The Chopin sets of variations and the Allegro de concert; each variation is a part"),
    ("Chopin/archive/impromptus.pdf", "collection", "dev",
     "The four impromptus (Op. 29, 36, 51, 66) and the Fantasie-Impromptu, with a possible extra title page"),
    ("Chopin/archive/fantasia-berceuse-barcarolle.pdf", "mixed-volume", "dev",
     "Three big single pieces (Fantasy Op. 49, Berceuse Op. 57, Barcarolle Op. 60): few works, many pages each"),
    ("Liszt/consolations_liebestraum.pdf", "collection", "dev",
     "Six Consolations (numbered I-VI, several per page) and three Liebesträume: short works that start mid-page; pilot book"),
    ("Liszt/dances_for_piano_i.pdf", "collection", "dev",
     "Dances (Mephisto Waltz, Csardas, ...): works of different sizes, first music pages and dedications"),
    ("Mozart/klavierstucke.pdf", "collection", "dev",
     "Henle Klavierstücke: about 80 small pieces (Menuett, Allegro, Andante), a contents page, a Köchel number on each, "
     "two or three pieces to a page; the densest case"),
    ("Mozart/piano_concerto_no7.pdf", "multi-movement", "dev",
     "Piano concerto (solo transcription), 3 movements I. Allegro / II. Adagio / III. Rondo with a contents page; one work, parts"),
    ("Rachmaninoff/preludes.pdf", "collection", "dev",
     "Preludes (Op. 3 No. 2, Op. 23, Op. 32): numbered pieces of opus cycles, several works per opus group"),
    ("Rachmaninoff/piano_concerto_no2.pdf", "multi-movement", "dev",
     "Piano concerto No. 2 (with a text layer, unlike the rest): 3 movements, one work, parts"),
    ("Schubert/Klavierstucke_i.pdf", "collection", "dev",
     "The 150-page test PDF of this plan: several works (was held-out, dev since the 2026-12-15 blind-set change)"),
    ("Schubert/impromptus_moments_musicals.pdf", "collection", "dev",
     "Impromptus Op. 90 and Op. 142 (4 each), Moments musicaux Op. 94 (6): numbered pieces of cycles, mid-page starts"),
    ("Schumman/piano_works_1.pdf", "mixed-volume", "dev",
     "Band I: Album für die Jugend (43 numbered pieces), Kinderszenen, Albumblätter, Bunte Blätter, Arabeske, ...: cycles and groups"),
    # The blind test set (chosen 2026-12-15 by code and by title pages only, before any prediction; labeled by two readers, then used once).
    ("Beethoven/piano-compositions-ii.pdf", "mixed-volume", "blind",
     "Musicians Library volume II (Ditson, ed. d'Albert; a Google scan, new edition for the set): 32 Variations in C minor, Rondo Op. 51/2, "
     "4 sonatas (Op. 53, 57, 90, 111) and the 11 Bagatelles Op. 119: different genres, movements and a variation set in one volume"),
    ("Mozart/sonatas.pdf", "multi-movement", "blind",
     "Schirmer's Library vol. 1304, Nineteen Sonatas (ed. Epstein; a new publisher for sonatas): 19 sonatas of 2-3 movements each, tempo-only "
     "movement headings. 313 pages, 13 over the 300 cap (no other non-sister sonata volume exists)"),
    ("Schumman/piano_works_4.pdf", "variations", "blind",
     "Peters Band III: Etudes symphoniques (theme + variations + finale), Abegg-Variationen, Impromptus Op. 5 (variations on a theme), "
     "Papillons (12 short pieces), Humoreske, Faschingsschwank, Fantasie, Toccata, Allegro, Intermezzi. Sister of works_1 (same Peters "
     "series): accepted because no other variation volume is free"),
    ("Schubert/dances_for_piano.pdf", "collection", "blind",
     "Bärenreiter NSA Band 7 Teil a, Tänze II: very many short dances (Walzer, Ländler, Ecossaisen, Menuette), several to a page, many "
     "mid-page starts. Sister of Klavierstucke_i (same NSA series): accepted because it is the best simple-short-pieces volume"),
    ("Rachmaninoff/piano_concerto_no3.pdf", "multi-movement", "blind",
     "Piano concerto No. 3 (a different edition from the Stoks arrangement of concerto No. 2): 3 movements, one work with parts, "
     "no title page (music starts on page 1, headed PIANO CONCERTO No. 3)"),
]
TIMING = ("Debussy/full_works.pdf", "463 pages; speed of the splitter on a 400-page volume (no truth). The only Debussy file is "
          "over the 350-page cap of a truth book, so Debussy has no truth book")

# Chopin one-work files: <genre>[_<more>]_(op<N>|b<N>)[_no<M>][_<variant>].pdf
_SINGULAR = {"allegro_de_concert", "ballade", "barcarolle", "berceuse", "bolero", "concerto", "dance", "etude", "fantasy", "fugue",
             "impromptu", "march", "mazurka", "nocturne", "piece", "polonaise", "prelude", "rondo", "scherzo", "sonata",
             "tarantella", "waltz", "variations"}  # a set of variations is one work
_NAME = re.compile(r"^(?P<genre>[a-z_]+?)_(?:(?:op|b)(?P<n>\d+))(?:_no(?P<no>\d+))?(?:_(?P<variant>[a-z_]+))?$")
_MULTI_PART = {"concerto", "sonata", "variations", "allegro_de_concert", "rondo"}


def pages_of(rel: str) -> int:
    """Page count of a PDF (relative to PARTITURAS): the Phase 1 scan when present, else the file."""
    if SCAN.exists():
        d = json.loads(SCAN.read_text())["pdfs"]
        if rel in d:
            return int(d[rel]["pages"])
    import pymupdf
    with pymupdf.open(PARTITURAS / rel) as doc:
        return len(doc)


def parse_onework(rel: str) -> dict | None:
    """The fields a one-work file name gives, or None when the name does not name exactly one work."""
    p = Path(rel)
    stem = p.stem
    if stem.endswith(".pdf"):
        stem = stem[:-4]
    if p.parts[1] == "archive":
        # chopin_op2_variations: the one work file of the archive folder
        m = re.match(r"^chopin_op(\d+)_([a-z_]+)$", stem)
        if not m or m.group(2) not in _SINGULAR:
            return None
        return {"genre": m.group(2), "opus": int(m.group(1)), "number": None, "catalogue": None, "variant": None}
    m = _NAME.match(stem)
    if not m or m.group("genre") not in _SINGULAR:
        return None
    is_b = bool(re.search(r"_b\d+(_|$)", stem)) and "_op" not in stem
    n = int(m.group("n"))
    return {"genre": m.group("genre"), "opus": None if is_b else n, "number": int(m.group("no")) if m.group("no") else None,
            "catalogue": f"B. {n}" if is_b else None, "variant": m.group("variant")}


def onework_files() -> list[dict]:
    out = []
    for p in all_pdfs():
        rel = str(p.relative_to(PARTITURAS))
        if not rel.startswith("Chopin/"):
            continue
        f = parse_onework(rel)
        if f is None:
            continue
        f.update(pdf=rel, pdf_id=pdf_id(p), pages=pages_of(rel), folder=rel.split("/")[1],
                 multi_part=f["genre"] in _MULTI_PART)
        out.append({"pdf": f.pop("pdf"), "pdf_id": f.pop("pdf_id"), "pages": f.pop("pages"), **f})
    return out


def validate(doc: dict) -> list[str]:
    """The rules of books.json (also tested): empty list when it obeys them."""
    errs = []
    books = doc["books"]
    if not 15 <= len(books) <= 25:
        errs.append(f"{len(books)} books, need 15-25")
    tot = sum(b["pages"] for b in books)
    if tot > MAX_PAGES_TOTAL:
        errs.append(f"{tot} pages in total, at most {MAX_PAGES_TOTAL}")
    seen = set()
    for b in books:
        if b["pages"] > MAX_PAGES_BOOK:
            errs.append(f"{b['pdf']}: {b['pages']} pages, at most {MAX_PAGES_BOOK}")
        if b["kind"] not in KINDS:
            errs.append(f"{b['pdf']}: kind {b['kind']!r}")
        if b["split"] not in SPLITS:
            errs.append(f"{b['pdf']}: split {b['split']!r}")
        if b["pdf_id"] != pdf_id(b["pdf"]):
            errs.append(f"{b['pdf']}: pdf_id")
        if b["pdf"] in seen:
            errs.append(f"{b['pdf']}: twice")
        seen.add(b["pdf"])
        if not b.get("why"):
            errs.append(f"{b['pdf']}: no reason")
    comps = {b["pdf"].split("/")[0] for b in books}
    # Debussy is the documented exception: its only PDF has 463 pages
    missing = {c for c in {p.relative_to(PARTITURAS).parts[0] for p in all_pdfs()} if c not in comps}
    if missing - {"Debussy"}:
        errs.append(f"composer folders without a book: {sorted(missing - {'Debussy'})}")
    ch = [b for b in books if b["pdf"].startswith("Chopin/archive/")]
    if not 3 <= len(ch) <= 5:
        errs.append(f"{len(ch)} Chopin archive books, need 3-5")
    for k in KINDS:
        if not any(b["kind"] == k for b in books):
            errs.append(f"no book of kind {k}")
    dev = sum(b["pages"] for b in books if b["split"] == "dev")
    if not 0.5 <= dev / max(tot, 1) <= 0.7:
        errs.append(f"dev share {dev / max(tot, 1):.2f}, need about 0.6")
    if not any(b["split"] == "dev" for b in books):
        errs.append("no dev book")
    for b in books:
        if b["pdf"] in WAS_HELDOUT and (b["split"] != "dev" or not b.get("was_heldout")):
            errs.append(f"{b['pdf']} was held out: split dev and was_heldout true")
        if b["pdf"] not in WAS_HELDOUT and b.get("was_heldout"):
            errs.append(f"{b['pdf']}: was_heldout but not a former held-out book")
    blind = [b for b in books if b["split"] == "blind"]
    if blind:
        if not 600 <= sum(b["pages"] for b in blind) <= 1000:
            errs.append(f"blind books have {sum(b['pages'] for b in blind)} pages, need about 700-900")
        if len(blind) != 5:
            errs.append(f"{len(blind)} blind books, need 5")
        if len({b["pdf"].split("/")[0] for b in blind}) < 4:
            errs.append("blind books: need at least 4 composers")
    for rel in WAS_HELDOUT - seen:
        errs.append(f"{rel} missing")
    t = doc.get("timing_only")
    if not t or not 380 <= t["pages"] <= 480:
        errs.append("timing_only book of about 400 pages missing")
    return errs


def choose() -> None:
    books = []
    for rel, kind, split, why in CHOICE:
        if not (PARTITURAS / rel).exists():
            raise SystemExit(f"missing PDF {rel}")
        b = {"pdf": rel, "pdf_id": pdf_id(rel), "pages": pages_of(rel), "kind": kind, "split": split, "why": why}
        if rel in WAS_HELDOUT:
            b["was_heldout"] = True
        books.append(b)
    trel, twhy = TIMING
    doc = {"version": "books-1", "books": books,
           "timing_only": {"pdf": trel, "pdf_id": pdf_id(trel), "pages": pages_of(trel), "why": twhy},
           "totals": {"books": len(books), "pages": sum(b["pages"] for b in books),
                      "dev": sum(b["pages"] for b in books if b["split"] == "dev"),
                      "blind": sum(b["pages"] for b in books if b["split"] == "blind"),
                      "was_heldout": sum(b["pages"] for b in books if b.get("was_heldout"))}}
    errs = validate(doc)
    if errs:
        raise SystemExit("books.json rules broken:\n  " + "\n  ".join(errs))
    OUT.mkdir(parents=True, exist_ok=True)
    BOOKS.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n")
    one = onework_files()
    ODOC = {"version": "onework-1", "count": len(one), "pages": sum(f["pages"] for f in one),
            "note": "Chopin files whose name names exactly one work; excluded: archive collections, plural or opus-only names "
                    "such as op28, nocturnes.pdf; variants (bis, ter, friedlein, fontana, oxford, two_pianos) are other editions "
                    "or versions of the same work",
            "files": one}
    ONEWORK.write_text(json.dumps(ODOC, indent=1, ensure_ascii=False) + "\n")
    print(f"wrote {BOOKS} ({len(books)} books, {doc['totals']['pages']} pages) and {ONEWORK} ({len(one)} files, {ODOC['pages']} pages)")


def show(what: str = "books") -> None:
    if what == "onework":
        d = json.loads(ONEWORK.read_text())
        print(f"{d['count']} one-work Chopin files, {d['pages']} pages")
        for f in d["files"]:
            print(f"  {f['pages']:3d}  {f['pdf']:58s} {f['genre']:12s} op={f['opus']} no={f['number']} cat={f['catalogue']} var={f['variant']}")
        return
    d = json.loads(BOOKS.read_text())
    print(f"{'pages':>5}  {'split':7} {'kind':15} pdf")
    for b in d["books"]:
        print(f"{b['pages']:5d}  {b['split']:7} {b['kind']:15} {b['pdf']}")
    t = d["totals"]
    print(f"total {t['pages']} pages in {t['books']} books (dev {t['dev']}, blind {t['blind']}); timing only: "
          f"{d['timing_only']['pdf']} ({d['timing_only']['pages']} pages)")


# ------------------------------------------------------------------------------------------------------- segmentation

def seg_path(pid: str, page: int) -> Path:
    return SEGMENTS / pid / f"p{page:04d}.json"


def _seg_one(args: tuple[str, str, int]) -> tuple[str, int, float, float]:
    """Segment one page (live, the app's way) and store its JSON. (pdf_id, page, wall seconds, segmenter seconds)."""
    rel, pid, page = args
    from aitu_backend.ocr.core.segment import segment_page
    t0 = time.perf_counter()
    seg = segment_page(str(PARTITURAS / rel), page)
    wall = time.perf_counter() - t0
    f = seg_path(pid, page)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(seg.dumps())
    tmp.rename(f)
    return pid, page, wall, seg.seconds


def _package_temp() -> float:
    try:
        out = subprocess.run(["sensors"], capture_output=True, text=True, timeout=10).stdout
        m = re.search(r"Package id 0:\s*\+([\d.]+)", out)
        return float(m.group(1)) if m else 0.0
    except Exception:
        return 0.0


def targets(only: str) -> list[tuple[str, str, int]]:
    bk = json.loads(BOOKS.read_text())
    files: list[tuple[str, int]] = []
    if only in ("all", "books"):
        files += [(b["pdf"], b["pages"]) for b in bk["books"]]
    if only in ("all", "timing"):
        files.append((bk["timing_only"]["pdf"], bk["timing_only"]["pages"]))
    if only in ("all", "onework"):
        files += [(f["pdf"], f["pages"]) for f in json.loads(ONEWORK.read_text())["files"]]
    out, seen = [], set()
    for rel, n in files:
        if rel in seen:
            continue
        seen.add(rel)
        pid = pdf_id(rel)
        out += [(rel, pid, p) for p in range(1, n + 1) if not seg_path(pid, p).exists()]
    return out


def segment(procs: int, only: str, limit_temp: float) -> None:
    todo = targets(only)
    print(f"{len(todo)} pages to segment ({procs} processes)")
    if not todo:
        return
    stop = threading.Event()
    state = {"max": 0.0, "hot": False}

    def watch() -> None:
        while not stop.is_set():
            t = _package_temp()
            state["max"] = max(state["max"], t)
            if t > limit_temp:
                state["hot"] = True
                print(f"temperature {t} C above {limit_temp}: stopping", flush=True)
                return
            stop.wait(10)

    th = threading.Thread(target=watch, daemon=True)
    th.start()
    t0 = time.perf_counter()
    done, walls = 0, []
    with Pool(procs) as pool:
        for pid, page, wall, secs in pool.imap_unordered(_seg_one, todo, chunksize=4):
            done += 1
            walls.append(wall)
            if done % 200 == 0:
                print(f"  {done}/{len(todo)}  {time.perf_counter() - t0:.0f} s  {state['max']:.0f} C", flush=True)
            if state["hot"]:
                pool.terminate()
                break
    stop.set()
    total = time.perf_counter() - t0
    log = {"pages": done, "of": len(todo), "wall_total_s": round(total, 1), "procs": procs, "max_package_c": state["max"],
           "median_page_s": round(statistics.median(walls), 3) if walls else None}
    print(json.dumps(log))
    with open(SCRATCH / "segments_run.log", "a") as f:
        f.write(json.dumps({"at": time.strftime("%Y-%m-%d %H:%M:%S"), **log}) + "\n")
    if state["hot"]:
        raise SystemExit("stopped: too hot; run again to resume")


def stats() -> None:
    """Time per page from the stored JSON (the segmenter's own seconds: render + segment), by group."""
    bk = json.loads(BOOKS.read_text())
    groups = {"books": [b["pdf_id"] for b in bk["books"]], "timing": [bk["timing_only"]["pdf_id"]],
              "onework": [f["pdf_id"] for f in json.loads(ONEWORK.read_text())["files"]]}
    allv = []
    for g, ids in groups.items():
        v, n = [], 0
        for pid in ids:
            for f in (SEGMENTS / pid).glob("p*.json"):
                d = json.loads(f.read_text())
                v.append(d["seconds"])
                n += 1
        allv += v
        if v:
            v.sort()
            print(f"{g:8s} {n:5d} pages  median {statistics.median(v):.2f} s  p90 {v[int(0.9 * (len(v) - 1))]:.2f} s  sum {sum(v):.0f} s")
    if allv:
        allv.sort()
        print(f"all      {len(allv):5d} pages  median {statistics.median(allv):.2f} s  p90 {allv[int(0.9 * (len(allv) - 1))]:.2f} s  "
              f"sum {sum(allv):.0f} s")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("choose")
    s = sub.add_parser("show")
    s.add_argument("what", nargs="?", default="books", choices=["books", "onework"])
    g = sub.add_parser("segment")
    g.add_argument("--procs", type=int, default=8)
    g.add_argument("--only", default="all", choices=["all", "books", "timing", "onework"])
    g.add_argument("--limit-temp", type=float, default=95.0)
    sub.add_parser("stats")
    a = ap.parse_args()
    if a.cmd == "choose":
        choose()
    elif a.cmd == "show":
        show(a.what)
    elif a.cmd == "segment":
        if a.procs > 8:
            raise SystemExit("at most 8 processes (cores 16-23)")
        segment(a.procs, a.only, a.limit_temp)
    else:
        stats()


if __name__ == "__main__":
    sys.exit(main())
