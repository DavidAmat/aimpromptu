"""Inventory of the piano sheet-music PDFs of implementation 08 (task 1.2): which PDFs share a print, which are duplicates, how big the staff is.

Two steps, both rerunnable:

* ``scan``: for every PDF below ``PARTITURAS`` (and the 17 PDFs of the 07 reader, for the ``in_07_books`` column) read the metadata, the
  page info (``omr.pages.page_info``), the staff space of every page (``omr.pages.staff_space``: render about 2 400 px wide, ``quick_staff_space``)
  and a small grey thumbnail of every page (for duplicates and the 07 match). The result is cached per PDF in ``--cache`` (outside git), so a
  rerun only scans the PDFs that have no cache file. Runs in at most ``--workers`` processes.
* ``build``: reads the cache and writes ``dataset/inventory/pdfs.csv``, ``pages.csv`` and ``prints.csv``. The print of each PDF comes from the
  rules in ``PRINT_RULES`` below (signature of the scan plus the checks of a human reading contact sheets of the first music pages); a PDF that
  matches no rule gets its own ``unknown-N`` print, it is never merged by guess.

Staff space is in pixels of the embedded image at native resolution; a page without an embedded image (vector PDF) is drawn at 300 dpi.

Rebuild (from ``aitu-backend``)::

    PYTHONPATH=ocr taskset -c 16-31 env OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 uv run python ocr/lab/inventory.py scan --workers 6
    PYTHONPATH=ocr uv run python ocr/lab/inventory.py build
"""

from __future__ import annotations

import argparse
import base64
import csv
import json
import re
import statistics
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np

import pymupdf

from aitu_backend.omr.pages import open_pdf, page_info, render, staff_space
from aitu_backend.omr.staff_space import quick_staff_space
from aitu_ocr.pdfs import DATASET, PARTITURAS, all_pdfs, pdf_id

BOOKS_07 = Path("/home/david/Documents/projects/music/chopin")
CACHE = Path("/tmp/claude-1000/inventory/cache")
OUT = DATASET / "inventory"
THUMB = (48, 64)  # w, h of the grey thumbnail kept per page


# --------------------------------------------------------------------------------------------------------- scan
def _thumb(gray: np.ndarray) -> str:
    t = cv2.resize(gray, THUMB, interpolation=cv2.INTER_AREA)
    return base64.b64encode(t.tobytes()).decode()


def scan_like(info: dict) -> bool:
    """True when the embedded image is the page itself (portrait or landscape page aspect), not a logo or a strip."""
    return info["img_w"] > 0 and 0.55 <= info["img_h"] / info["img_w"] <= 1.7


def staff_space_300dpi(doc: pymupdf.Document, i: int) -> float:
    """Staff space of a page drawn at 300 dpi (for pages that are not one embedded scan), same quick look as ``staff_space``."""
    page = doc[i]
    z = 300 / 72
    zoom = min(z, 2400 / page.rect.width)
    pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), colorspace=pymupdf.csGRAY, alpha=False)
    gray = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width)
    s = quick_staff_space(gray)
    return s * z / zoom if s else 0.0


def scan_one(args: tuple[str, str]) -> str:
    path, cache_file = args
    t0 = time.perf_counter()
    doc = open_pdf(path)
    meta = {k: (v or "") for k, v in doc.metadata.items()}
    pages = []
    texts = []
    for i in range(doc.page_count):
        t = time.perf_counter()
        try:
            info = page_info(doc, i).to_dict()
            basis = "native" if scan_like(info) else "300dpi"
            ss = staff_space(doc, i) if basis == "native" else staff_space_300dpi(doc, i)
            small = render(doc, i, min(1.0, 600 / max(1, info["img_w"] or 1)) if info["img_w"] else 0.25)
            th = _thumb(small)
            err = ""
        except Exception as e:  # a broken page is a row, not a crash
            info, ss, th, err = {"img_w": 0, "img_h": 0, "bpc": 0, "compression": "", "text_chars": 0, "nominal_dpi": 0.0, "n_images": 0}, 0.0, "", repr(e)
            basis = "native"
        pages.append({**{k: info[k] for k in ("img_w", "img_h", "bpc", "compression", "text_chars", "nominal_dpi", "n_images")},
                      "ss": round(ss, 2), "basis": basis, "thumb": th, "err": err, "seconds": round(time.perf_counter() - t, 3)})
        if i < 4:
            texts.append(doc[i].get_text()[:600])
    Path(cache_file).write_text(json.dumps({"path": path, "meta": meta, "pages": pages, "texts": texts, "page_size_pt": [round(doc[0].rect.width, 1), round(doc[0].rect.height, 1)] if doc.page_count else [0, 0]}))
    return f"{path} {doc.page_count} pages {time.perf_counter() - t0:.0f} s"


def cmd_scan(a: argparse.Namespace) -> None:
    a.cache.mkdir(parents=True, exist_ok=True)
    jobs = []
    for p in all_pdfs():
        jobs.append((str(p), str(a.cache / f"{pdf_id(p)}.json")))
    for p in sorted(BOOKS_07.glob("*.pdf")):
        jobs.append((str(p), str(a.cache / f"_07__{p.stem}.json")))
    todo = [j for j in jobs if not Path(j[1]).exists()]
    print(f"{len(jobs)} PDFs, {len(todo)} to scan", flush=True)
    todo.sort(key=lambda j: -Path(j[0]).stat().st_size)
    with ProcessPoolExecutor(a.workers) as ex:
        for msg in ex.map(scan_one, todo):
            print(msg, flush=True)


# --------------------------------------------------------------------------------------------------------- build
# Decisions of the human look at contact sheets (first music pages of every PDF) and of the title pages / text layers / footers.
# Chopin: every volume of the Paderewski "Complete Works" (title pages read: Fryderyk Chopin Institute, Polish Music Publications) is one print
# (the volume = one physical book, one scan); a Chopin piece PDF belongs to the volume whose pages it reproduces (thumbnail match against the 17 books
# of 07), else to the book of its folder. All volumes share one engraving, so ``family`` = ``paderewski`` lets a later phase hold out the family.
PADEREWSKI_TITLE_YEAR = {  # volumes whose title page (read on a contact sheet) gives the year / edition
    "ballades": "Complete Works, MCMXLIX (1949)",
    "impromptus": "Complete Works, MCMXLIX (1949)",
    "mazurkas": "Complete Works, MCMXLIX (1949)",
    "polonaises": "Complete Works, MCMXLIX (1949)",
    "minor_works": "Complete Works, MCMXLIX (1949)",
    "preludes": "Complete Works, MCMXLIX (1949); sixteenth edition",
    "etudes": "Complete Works; twelfth edition",
    "scherzos": "Complete Works, 1949 (centenary dedication page)",
}
PADEREWSKI_PUBLISHER = "Fryderyk Chopin Institute / Polish Music Publications (PWM)"
FOLDER_BOOK = {"ballades": "ballades", "etudes": "etudes", "fantasia-berceuse-barcarolle": "fantasia-berceuse-barcarolle",
               "impromptus": "impromptus", "mazurkas": "mazurkas", "minor_works": "minor_works", "nocturnes": "nocturnes",
               "piano_concerto_1": "piano_concerto_1", "piano_concerto_2": "piano_concerto_2.pdf", "polonaises": "polonaises",
               "polonaises_posth": "polonaises_posth", "preludes": "preludes", "rondeaus": "rondeaus", "scherzos": "scherzos",
               "sonatas": "sonatas", "variations": "variations", "waltzes": "waltzes"}

# print of every non-Paderewski PDF: key -> list of pdf ids. Prints named ``unknown`` get ``unknown-NN`` in the order of this table.
OTHER_PRINTS: list[dict] = [
    dict(key="musicians-library-beethoven", family="musicians-library", publisher="The Musicians Library (series; Sherman, Clay & Co. library copy)", year="",
         pdfs=["beethoven__piano-compositions-i", "beethoven__piano-compositions-ii"], evidence="title page",
         description="Beethoven piano compositions vol. I and II, Google Books scans (8-bit JPX, 600 dpi, Google watermark); 'The Musicians Library' on the pages; both volumes are the same scan batch (2024-05-10)."),
    dict(key="augener-beethoven", family="augener", publisher="Augener (London)", year="", pdfs=["beethoven__sonatas_32"], evidence="title page",
         description="Beethoven sonatas, old London edition scanned small (1077x1559, ABBYY FineReader, 150 dpi); the text layer of the first page names Augener & Co., London; staff only 8 px."),
    dict(key="unknown", hint="beethoven piano_compositions_ii", pdfs=["beethoven__piano_compositions_ii"], evidence="visual cluster",
         description="Beethoven piano compositions II, 340 pages, 1-bit JBIG2 at 510 dpi (Acrobat 10.1.4, 2012), commentary pages in French; publisher not stated. Not the same print as the Google Books piano-compositions-ii (196 pages)."),
    dict(key="unknown", hint="beethoven variations", pdfs=["beethoven__variations"], evidence="visual cluster",
         description="Beethoven variations, 1-bit JBIG2 at 479 dpi (Acrobat 10.1.2, 2012). Same scanner software family and year as the previous print but another size; possibly the same series, not merged."),
    dict(key="peters-brahms", family="peters", publisher="Edition Peters", year="", pdfs=["brahms__works_1", "brahms__works_2"], evidence="title page",
         description="Brahms works vol. 1 and 2, 1-bit CCITT at 600 dpi, same Acrobat 19.12 batch (2019-09-08/09); the page footer reads Edition Peters (seen on a contact sheet)."),
    dict(key="unknown", hint="debussy full works", pdfs=["debussy__full_works"], evidence="visual cluster",
         description="Debussy full works, 463 pages, 1-bit JBIG2 at 600 dpi (Acrobat 21.1); publisher not read."),
    dict(key="schirmer-liszt", family="schirmer", publisher="G. Schirmer", year="", pdfs=["liszt__consolations_liebestraum"], evidence="title page",
         description="Liszt Consolations and Liebestraum, 1-bit CCITT at 600 dpi; the footer has a G. Schirmer Inc. copyright line (year not read reliably)."),
    dict(key="kalmus-liszt", family="kalmus", publisher="Edwin F. Kalmus (read on early_and_late_works; assumed for dances_for_piano_i)", year="",
         pdfs=["liszt__dances_for_piano_i", "liszt__early_and_late_works"], evidence="visual cluster",
         description="Liszt dances and early/late works: two-page spreads of 10208x6590 px, 1-bit JBIG2 at about 1130 dpi, scanned 2015-04/05; Kalmus is printed on the early_and_late_works page, the dances volume matches in scan and layout (publisher assumed)."),
    dict(key="unknown", hint="liszt hungarian rhapsodies", pdfs=["liszt__rhapsodies", "liszt__rhapsodies_ii"], evidence="visual cluster",
         description="Liszt Hungarian Rhapsodies I and II, JBIG2 at about 250 dpi from one Fujitsu fi-4530Cdj scanner (2008-11); same layout, staff 17.5 vs 16.1 px so the two scans differ by 8 percent; publisher not read."),
    dict(key="unknown", hint="mozart klavierstucke", pdfs=["mozart__klavierstucke"], evidence="visual cluster",
         description="Mozart Klavierstucke, 1-bit Flate at 342 dpi, old engraved edition with Kochel numbers."),
    dict(key="unknown", hint="mozart concerto 21", pdfs=["mozart__piano_concerto_21"], evidence="visual cluster",
         description="Mozart concerto 21, only 9 pages, 10096x13044 px, ImageMagick PDF (2024-04-02), old engraved edition; layout like concerto no3 but another scan, not merged."),
    dict(key="unknown", hint="mozart concerto 3", pdfs=["mozart__piano_concerto_no3"], evidence="visual cluster",
         description="Mozart concerto no3, 6086x8277 px 1-bit CCITT, ImageMagick/cpdf (2024-04-30), old engraved edition; layout like concerto 21 but another scan, not merged."),
    dict(key="unknown", hint="mozart concerto 7", pdfs=["mozart__piano_concerto_no7"], evidence="visual cluster",
         description="Mozart concerto no7, 'Microsoft Print to PDF' (2025-09-29), mixed pages of small images and drawn content, author field Andreas Ahlborn; old engraved layout."),
    dict(key="unknown", hint="mozart concerto 8", pdfs=["mozart__piano_concerto_no8"], evidence="visual cluster",
         description="Mozart concerto no8, 1-bit Flate at 300 dpi, IrfanView PDF plugin (2017)."),
    dict(key="unknown", hint="mozart concerto 9", pdfs=["mozart__piano_concerto_no9"], evidence="visual cluster",
         description="Mozart concerto no9, 1-bit Flate at 299 dpi, Mac OS X Quartz (2009)."),
    dict(key="unknown", hint="mozart sonatas", pdfs=["mozart__sonatas"], evidence="visual cluster",
         description="Mozart sonatas, 313 pages, 8-bit JPEG at 292 dpi (Acrobat Distiller 3.01, 2004), a musiciansportal watermark in the text layer of every page. Same Distiller version and size as the Chopin Op. 2 scan, but another print."),
    dict(key="unknown", hint="rachmaninoff nocturnes", pdfs=["rachmaninoff__nocturnes"], evidence="visual cluster",
         description="Rachmaninoff nocturnes (15 pages), 1-bit CCITT at 300 dpi, old engraving."),
    dict(key="unknown", hint="rachmaninoff concerto 2 lilypond", pdfs=["rachmaninoff__piano_concerto_no2"], evidence="metadata",
         description="Rachmaninoff concerto no2, piano solo arrangement by Vincent G. Stoks, drawn by LilyPond 2.24 (vector, no image)."),
    dict(key="unknown", hint="rachmaninoff concerto 3", pdfs=["rachmaninoff__piano_concerto_no3"], evidence="visual cluster",
         description="Rachmaninoff concerto no3: each page is a vector page with a small 1204x291 image (not the page); staff measured on a 300 dpi render."),
    dict(key="scriptorium-rachmaninoff", family="scriptorium", publisher="Scriptorium (Juddson Elderose, editor), Rachmaninoff Complete Works", year="",
         pdfs=["rachmaninoff__preludes", "rachmaninoff__sonatas"], evidence="metadata",
         description="Rachmaninoff preludes (vol. XVIII) and sonatas (vol. XX): modern engraving by Dorico 6 (vector); the text layer names Scriptorium and Juddson Elderose."),
    dict(key="unknown", hint="rachmaninoff paganini variation", pdfs=["rachmaninoff__variation_theme_paganini"], evidence="metadata",
         description="Rachmaninoff Paganini rhapsody, piano reduction by Laurent Le Coustumer, 3 vector pages drawn by MuseScore Studio."),
    dict(key="unknown", hint="schubert dances", pdfs=["schubert__dances_for_piano"], evidence="visual cluster",
         description="Schubert dances, 1-bit JBIG2 at 600 dpi, 5924x7536 px, modern engraving with a German foreword; same engraving style as the Klavierstucke and sonatas but another scan size, not merged."),
    dict(key="unknown", hint="schubert impromptus moments musicaux", pdfs=["schubert__impromptus_moments_musicals"], evidence="visual cluster",
         description="Schubert impromptus and Moments musicaux, 8-bit images of 13521x18007 px (1200 dpi), cut with PDFsam (SAMBox); modern engraving."),
    dict(key="unknown", hint="schubert klavierstucke", pdfs=["schubert__klavierstucke_i", "schubert__klavierstucke_ii"], evidence="visual cluster",
         description="Schubert Klavierstucke I and II, 1-bit JBIG2 at 600 dpi, same 5585x7524 px size and layout (two volumes of one set)."),
    dict(key="unknown", hint="schubert sonatas", pdfs=["schubert__sonatas", "schubert__sonatas_ii"], evidence="visual cluster",
         description="Schubert sonatas I and II, 1-bit JBIG2 at 600 dpi, same 5468x7588 px size and layout (two volumes of one set)."),
    dict(key="peters-schubert-swan", family="peters", publisher="Edition Peters", year="", pdfs=["schubert__swan_songs"], evidence="title page",
         description="Schubert Schwanengesang, 1700x2339 px at 206 dpi (Acrobat 5 scan, 2008), the footer reads Edition Peters; staff only 14 px."),
    dict(key="peters-schumann", family="peters", publisher="Edition Peters", year="", pdfs=[f"schumman__piano_works_{k}" for k in (1, 2, 3, 4)], evidence="metadata",
         description="Schumann piano works vol. 1 to 4 ('Rob. Schumann's Werke fur Pianoforte solo'), Internet Archive scans (8-bit JPX, 300 dpi, same LuraDocument batch 2011-03); the page footers read Edition Peters; grey paper."),
    dict(key="unknown", hint="chopin op2 variations", pdfs=["chopin__archive__chopin_op2_variations"], evidence="visual cluster",
         description="Chopin Op. 2 variations, 24 pages, 1-bit CCITT at 292 dpi (Acrobat Distiller 3.01), staff 18.9 px; a different scan and engraving from every other Chopin PDF."),
]
UE_BOOKS = {"piano_concerto_1", "piano_concerto_2.pdf"}
UE_PRINT = dict(print_id="ue-chopin-concertos", family="universal-edition", publisher="Universal Edition", year_or_edition="", evidence="title page",
                description="Chopin piano concertos 1 and 2, 1-bit CCITT at 600 dpi (3196x4164, iLovePDF, 2025-10-16); the footer reads U.E. with the plate number; the pieces under Chopin/piano_concerto_* reproduce the pages of the two archive books.")


def humanize(rel: str) -> tuple[str, str]:
    """(composer, work) from the path below partituras."""
    parts = Path(rel).with_suffix("").parts
    composer = {"Schumman": "Schumann"}.get(parts[0], parts[0])
    stem = parts[-1].replace(".pdf", "")
    w = stem.replace("-", "_")
    w = re.sub(r"\bop(\d+)\b", r"Op. \1", w)
    w = re.sub(r"\bb(\d+)\b", r"B. \1", w)
    w = re.sub(r"\bno(\d+)\b", r"No. \1", w)
    w = w.replace("_", " ")
    w = w[0].upper() + w[1:]
    if len(parts) > 2 and parts[1] == "archive":
        w += " (complete volume, Chopin/archive)"
    elif composer == "Chopin" and len(parts) == 3:
        w = f"{w} ({parts[1].replace('_', ' ')})"
    return composer, w


def thumbs(d: dict) -> np.ndarray:
    out = []
    for p in d["pages"]:
        t = np.frombuffer(base64.b64decode(p["thumb"]), np.uint8).astype(np.float32) if p["thumb"] else np.zeros(THUMB[0] * THUMB[1], np.float32)
        out.append(255 - t)
    t = np.array(out)
    t -= t.mean(1, keepdims=True)
    t /= np.linalg.norm(t, axis=1, keepdims=True) + 1e-6
    return t


def sha256(path: Path) -> str:
    import hashlib

    h = hashlib.sha256()
    with open(path, "rb") as f:
        for blk in iter(lambda: f.read(1 << 20), b""):
            h.update(blk)
    return h.hexdigest()


def find_year_publisher(d: dict, rel: str) -> tuple[str, str]:
    """Year / publisher only from the file name, the PDF metadata or the first-pages text layer; empty otherwise."""
    blob = " ".join([rel, d["meta"].get("title", ""), d["meta"].get("author", ""), d["meta"].get("subject", ""), " ".join(d["texts"])])
    pub = ""
    for name in ("Breitkopf", "Peters", "Henle", "Schirmer", "Augener", "Kalmus", "Universal Edition", "Durand", "Bote", "Novello"):
        if re.search(name, blob, re.I):
            pub = name
            break
    m = re.search(r"\b(1[6-9]\d\d)\b", blob)
    return (m.group(1) if m else ""), pub


def cmd_build(a: argparse.Namespace) -> None:
    cache = a.cache
    pdfs = all_pdfs()
    ids = [pdf_id(p) for p in pdfs]
    rel = {pdf_id(p): str(p.relative_to(PARTITURAS)) for p in pdfs}
    data = {i: json.loads((cache / f"{i}.json").read_text()) for i in ids}
    books07 = sorted(f.stem[5:] for f in cache.glob("_07__*.json"))
    d07 = {b: json.loads((cache / f"_07__{b}.json").read_text()) for b in books07}
    T07 = np.vstack([thumbs(d07[b]) for b in books07])
    lab07 = np.concatenate([[b] * len(d07[b]["pages"]) for b in books07])
    T = {i: thumbs(data[i]) for i in ids}

    # ---- per page and per PDF numbers
    page_rows, pdf_rows = [], {}
    for pid in ids:
        pg = data[pid]["pages"]
        for p in pg:
            p["scan_like"] = scan_like(p)
        n_scan = sum(p["scan_like"] for p in pg)
        kind = "scan" if n_scan == len(pg) else "vector" if n_scan == 0 else "mixed"
        ss_all = [p["ss"] for p in pg if p["ss"]]
        med = statistics.median(ss_all) if ss_all else 0.0
        music = []
        for k, p in enumerate(pg, 1):
            if not p["ss"]:
                pk = "no-staff"
            elif 0.7 * med <= p["ss"] <= 1.4 * med:
                pk = "music"
                music.append(p["ss"])
            else:
                pk = "unsure"
            page_rows.append(dict(pdf_id=pid, page=k, img_w=p["img_w"], img_h=p["img_h"], staff_space_px=round(p["ss"], 1) if p["ss"] else "", page_kind=pk, seconds=p["seconds"]))
        basis = {"scan": "native image px", "vector": "300 dpi render", "mixed": "native image px on scan pages, 300 dpi render on the others"}[kind]
        meds = lambda key: statistics.median(p[key] for p in pg)  # noqa: E731
        pdf_rows[pid] = dict(pdf_id=pid, path=rel[pid], pages=len(pg), kind=kind, img_w=int(meds("img_w")), img_h=int(meds("img_h")),
                             bpc=int(meds("bpc")), compression=statistics.mode(p["compression"] for p in pg) or "", nominal_dpi=round(meds("nominal_dpi")),
                             text_chars=sum(p["text_chars"] for p in pg), staff_space_px=round(statistics.median(music), 1) if music else "",
                             staff_space_basis=basis, staff_space_min=round(min(music), 1) if music else "",
                             staff_space_max=round(max(music), 1) if music else "", music_pages=len(music))

    # ---- hash and duplicates (same hash, or same page count and same first pages)
    sha = {i: sha256(PARTITURAS / rel[i]) for i in ids}
    dup: dict[str, str] = {}
    first: dict[str, str] = {}
    for i in ids:
        if sha[i] in first:
            dup[i] = first[sha[i]]
        else:
            first[sha[i]] = i
    for i in ids:
        if i in dup:
            continue
        for j in ids:
            if j >= i or j in dup or len(T[j]) != len(T[i]) or len(T[i]) < 2:
                continue
            n = min(4, len(T[i]))
            if (T[i][:n] * T[j][:n]).sum(1).min() > 0.99:
                dup[i] = j
                break

    # ---- match with the pages of the 17 books of 07 (correlation of 48x64 grey thumbnails > 0.97 for at least half of the pages)
    m07 = {}
    for i in ids:
        S = T[i] @ T07.T
        ok = S.max(1) > 0.97
        frac = round(float(ok.mean()), 2)
        m07[i] = (statistics.mode(list(lab07[S.argmax(1)][ok])) if frac >= 0.5 else "", frac)

    # ---- page level: which page of a Chopin/archive book each page reproduces (same threshold as the 07 match)
    arch = [i for i in ids if i.startswith("chopin__archive__")]
    TA = np.vstack([T[i] for i in arch])
    la = [(i, k) for i in arch for k in range(1, len(T[i]) + 1)]
    link: dict[tuple[str, int], tuple[str, float]] = {}
    near = []  # best scores of pages of non-archive PDFs, for the report
    for i in ids:
        if i in arch:
            continue
        S = T[i] @ TA.T
        b = S.argmax(1)
        for k in range(len(T[i])):
            sc = float(S[k, b[k]])
            near.append((i, k + 1, sc))
            if sc > 0.97:
                link[(i, k + 1)] = (f"{la[b[k]][0]}:{la[b[k]][1]}", sc)
    for r in page_rows:
        l = link.get((r["pdf_id"], r["page"]))
        r["same_as"], r["same_as_score"] = (l[0], f"{l[1]:.3f}") if l else ("", "")
        r["unique_page"] = "no" if l else "yes"
    sc = np.array([x[2] for x in near])
    print(f"pages with same_as {len(link)}; unique {sum(r['unique_page'] == 'yes' for r in page_rows)}; "
          f"best score 0.90-0.97: {int(((sc > 0.90) & (sc <= 0.97)).sum())}; <=0.90: {int((sc <= 0.90).sum())}")
    print("pieces pages without match:", [(i, k, round(x, 3)) for i, k, x in near if x <= 0.97][:12])
    print("preludes no20/no7:", [(i, k, round(x, 3), link.get((i, k), ("",))[0]) for i, k, x in near if i.endswith(("op28_no20", "op28_no7"))])

    # ---- prints
    print_of: dict[str, str] = {}
    prints: dict[str, dict] = {}
    n_unknown = 0
    for spec in OTHER_PRINTS:
        key = spec["key"]
        if key == "unknown":
            n_unknown += 1
            key = f"unknown-{n_unknown:02d}"
        prints[key] = dict(print_id=key, family=spec.get("family", key), publisher=spec.get("publisher", ""), year_or_edition=spec.get("year", ""),
                           description=spec["description"] + (f" (slug hint: {spec['hint']})" if "hint" in spec else ""), evidence=spec["evidence"])
        for p in spec["pdfs"]:
            print_of[p] = key
    prints["ue-chopin-concertos"] = dict(UE_PRINT)
    for i in ids:
        if i in print_of:
            continue
        folder = Path(rel[i]).parts[1]
        book = m07[i][0] or (Path(rel[i]).stem if folder == "archive" else FOLDER_BOOK[folder])
        if book in UE_BOOKS:
            print_of[i] = "ue-chopin-concertos"
            continue
        vol = book.replace(".pdf", "")
        key = "paderewski-" + vol.replace("_", "-")
        print_of[i] = key
        if key not in prints:
            yr = PADEREWSKI_TITLE_YEAR.get(vol, "")
            ev = "title page" if yr else "visual cluster"
            prints[key] = dict(print_id=key, family="paderewski", publisher=PADEREWSKI_PUBLISHER, year_or_edition=yr, evidence=ev,
                               description=f"Paderewski Complete Works, volume '{vol}': one physical book scanned once; the archive book and the single-piece PDFs of this volume are page-for-page the same images "
                                           "(thumbnail match against the 07 book). " + ("Title page read: Fryderyk Chopin Institute / PWM." if yr else
                                           "Same engraving, footer and scan batch as the volumes whose title page was read; this volume's own title page was not read, so the year is empty."))
    for pid in ids:  # a piece that did not match its book is assigned by folder: say so
        pr = print_of[pid]
        if pr.startswith("paderewski") and not m07[pid][0] and Path(rel[pid]).parts[1] != "archive":
            prints[pr]["description"] += f" {pid.split('__', 1)[1]} was assigned by folder (pages not matching the 07 book, probably cropped differently)."
    for pid in ids:
        if pid.startswith("chopin__archive__") and "op2" in pid:
            continue

    # ---- write
    for pid in ids:
        d = data[pid]
        y, pub = find_year_publisher(d, rel[pid])
        pr = prints[print_of[pid]]
        comp, work = humanize(rel[pid])
        pdf_rows[pid].update(composer=comp, work=work, sha256=sha[pid], duplicate_of=dup.get(pid, ""), year_or_edition=pr["year_or_edition"] or y,
                             publisher=pr["publisher"] or pub, print_id=print_of[pid], in_07_books="yes" if m07[pid][0] else "no",
                             match_07_book=m07[pid][0], match_07_fraction=m07[pid][1],
                             producer=d["meta"].get("producer", "").replace("\x00", "")[:60], creator=d["meta"].get("creator", "").replace("\x00", "")[:60])
    cols = ["pdf_id", "path", "composer", "work", "pages", "kind", "img_w", "img_h", "bpc", "compression", "nominal_dpi", "text_chars", "staff_space_px",
            "staff_space_basis", "staff_space_min", "staff_space_max", "music_pages", "sha256", "duplicate_of", "year_or_edition", "publisher", "print_id",
            "in_07_books", "match_07_book", "match_07_fraction", "producer", "creator"]
    OUT.mkdir(parents=True, exist_ok=True)

    def write(name: str, cols_: list[str], rows: list[dict]) -> None:
        with open(OUT / name, "w", newline="") as f:
            w = csv.DictWriter(f, cols_)
            w.writeheader()
            w.writerows(rows)

    write("pdfs.csv", cols, [pdf_rows[i] for i in ids])
    write("pages.csv", ["pdf_id", "page", "img_w", "img_h", "staff_space_px", "page_kind", "seconds", "same_as", "same_as_score", "unique_page"], page_rows)
    out_prints = []
    for key, pr in sorted(prints.items()):
        members = [i for i in ids if print_of[i] == key]
        if not members:
            continue
        ss = [p["staff_space_px"] for p in page_rows if print_of[p["pdf_id"]] == key and p["page_kind"] == "music"]
        out_prints.append({**pr, "n_pdfs": len(members), "n_pages": sum(pdf_rows[i]["pages"] for i in members),
                           "staff_space_median": round(statistics.median(ss), 1) if ss else ""})
    write("prints.csv", ["print_id", "family", "publisher", "year_or_edition", "n_pdfs", "n_pages", "staff_space_median", "description", "evidence"], out_prints)

    kinds = [r["page_kind"] for r in page_rows]
    secs = [r["seconds"] for r in page_rows]
    print(f"PDFs {len(ids)}  pages {len(page_rows)}  music {kinds.count('music')}  no-staff {kinds.count('no-staff')}  unsure {kinds.count('unsure')}  "
          f"duplicates {len(dup)}  prints {len(out_prints)}  in_07 {sum(1 for i in ids if m07[i][0])}  "
          f"seconds/page median {statistics.median(secs):.2f} mean {statistics.mean(secs):.2f}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scan")
    s.add_argument("--workers", type=int, default=6)
    s.add_argument("--cache", type=Path, default=CACHE)
    s.set_defaults(fn=cmd_scan)
    b = sub.add_parser("build")
    b.add_argument("--cache", type=Path, default=CACHE)
    b.set_defaults(fn=cmd_build)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
