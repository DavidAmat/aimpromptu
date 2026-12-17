"""The real test set of the text OCR comparison (09 Phase 3, task 3.3, second part): the crops the pipeline reads at the true
starts and at líneas that start nothing, on the DEV books only.

    cd aitu-backend && PYTHONPATH=ocr:src .venv/bin/python -m lab.skeleton.ocrcmp.testset --out /mnt/ssd2/aimpromptu/ocr/skeleton/ocr/real \
        [--dpi 150 200 300 ada] [--negatives 150] [--seed 1]

Groups (one per línea): ``work`` (a true work start), ``part`` (a true part start), ``neg`` (a línea that starts nothing and has
non-recurring text boxes). For each group:

* ``box`` crops: every non-recurring text box of the línea in the regions the splitter reads (gap, side, ink), re-rendered from
  the PDF with a small margin and a white border (``dpi`` a number, or ``ada``: the zoom that makes the box about ``ADA_PX`` px tall,
  between 150 and 400 dpi);
* one ``strip`` crop: from the bottom staff line of the línea before on the page (or the page top) to the top staff line of the
  línea, full page width (the fallback when the boxes miss the text).

Output: ``<out>/groups.jsonl`` (truth per group: heading, tempo, printed fields, boxes), ``<out>/<mode>/manifest.jsonl`` and
``<out>/<mode>/png/`` where ``<mode>`` is ``d150``, ``d200``, ``d300``, ``dada`` (boxes) and ``s150``, ``s200``... (strips).
Manifest rows: ``{"id", "png", "kind": "box|strip", "gid", "role", "book"}``; ids are ``<gid>#b<k>`` and ``<gid>#strip``.
Never reads a held-out book (books.json ``split``).
"""

from __future__ import annotations

import argparse
import json
import random
import re
from pathlib import Path

import pymupdf
from PIL import Image, ImageOps

from aitu_backend.ocr.core.pdfs import pdf_path
from aitu_backend.ocr.core.segment.model import PageSegments
from aitu_backend.skeleton.signals import BookSignals

HERE = Path(__file__).resolve()
DATASET = HERE.parents[3] / "dataset" / "skeleton"
SKEL = Path("/mnt/ssd2/aimpromptu/ocr/skeleton")
SIGNALS = SKEL / "runs" / "signals"
SEGMENTS = SKEL / "segments"
READ_REGIONS = ("gap", "side", "ink")
MARGIN_PT = 3.0  # around a box
BORDER_PX = 14  # white border added to every crop
ADA_PX = 44.0  # target height of a box crop in the adaptive mode
STRIP_MIN_PT = 10.0


def dev_books() -> list[str]:
    return [b["pdf_id"] for b in json.loads((DATASET / "books.json").read_text())["books"] if b["split"] == "dev"]


def pos_of(d: dict) -> tuple[int, int]:
    return (int(d["page"]), int(d["linea"]))


def load_book(pid: str) -> tuple[BookSignals, dict]:
    sig = BookSignals.from_json(json.loads((SIGNALS / f"{pid}.json").read_text()))
    truth = json.loads((DATASET / "truth" / f"{pid}.json").read_text())
    return sig, truth


def line_boxes(sig: BookSignals, page: int, linea: int):
    for p in sig.pages:
        if p.page == page:
            for ln in p.lineas:
                if ln.linea == linea:
                    return sorted([t for t in ln.text if not t.recurring and t.region in READ_REGIONS],
                                  key=lambda t: (t.box[1], t.box[0]))
    return None


def strip_box(pid: str, page: int, linea: int, trim_ss: float = 0.0) -> tuple[float, float, float, float] | None:
    """The strip above a línea. ``trim_ss`` > 0 cuts that many staff spaces off both ends, below the staff lines of the línea before
    and above the top staff line (the lines themselves are junk for an OCR); a strip from the page top is cut only at the bottom."""
    f = SEGMENTS / pid / f"p{page:04d}.json"
    if not f.exists():
        return None
    seg = PageSegments.load(f)
    me = next((ln for ln in seg.lineas if ln.index == linea), None)
    if me is None:
        return None
    prev = [ln for ln in seg.lineas if ln.index < linea]
    y0 = max(ln.box[3] for ln in prev) if prev else 0.0
    y1 = me.box[1]
    if trim_ss > 0:
        sp = seg.space or 5.0
        y0 = y0 + trim_ss * sp if prev else 0.0
        y1 = y1 - trim_ss * sp
    if y1 - y0 < STRIP_MIN_PT:
        y0 = max(0.0, y1 - STRIP_MIN_PT)
    return (0.0, y0, seg.width, y1)


def render(doc: pymupdf.Document, page: int, box, dpi: float, out: Path) -> tuple[int, int]:
    z = dpi / 72.0
    pix = doc[page - 1].get_pixmap(matrix=pymupdf.Matrix(z, z), clip=pymupdf.Rect(*box), colorspace=pymupdf.csGRAY, alpha=False)
    im = Image.frombytes("L", (pix.width, pix.height), pix.samples)
    im = ImageOps.expand(im, border=BORDER_PX, fill=255)
    im.save(out)
    return im.size


def ada_dpi(box_h: float) -> float:
    return max(150.0, min(400.0, ADA_PX / max(box_h, 4.0) * 72.0))


def build_groups(seed: int, n_neg: int) -> list[dict]:
    rng = random.Random(seed)
    groups: list[dict] = []
    books = dev_books()
    neg_pool: dict[str, list[tuple[int, int]]] = {}
    for pid in books:
        sig, truth = load_book(pid)
        starts: dict[tuple[int, int], tuple[str, dict]] = {}
        for w in truth["works"]:
            for p in w.get("parts") or []:
                starts[pos_of(p["start"])] = ("part", {"heading": p.get("heading") or "", "kind": p.get("kind")})
        for w in truth["works"]:
            starts[pos_of(w["start"])] = ("work", {"heading": w.get("heading") or "", "tempo": w.get("tempo"),
                                                   "printed": w.get("printed") or {}, "collection": w.get("group")})
        kinds = {int(k): v for k, v in truth["page_kinds"].items()}
        for p in sig.pages:
            if kinds.get(p.page, "music") != "music":
                continue
            for ln in p.lineas:
                pos = (p.page, ln.linea)
                if pos in starts:
                    role, info = starts[pos]
                    groups.append({"gid": f"{pid}|p{p.page}|l{ln.linea}", "book": pid, "page": p.page, "linea": ln.linea,
                                   "role": role, **info})
                elif any(not t.recurring and t.region in READ_REGIONS for t in ln.text):
                    neg_pool.setdefault(pid, []).append(pos)
    # negatives: spread over the books in proportion to the sqrt of their pool, at random inside each
    tot = sum(len(v) ** 0.5 for v in neg_pool.values())
    chosen = []
    for pid, pool in neg_pool.items():
        k = max(3, round(n_neg * (len(pool) ** 0.5) / tot))
        for pos in rng.sample(pool, min(k, len(pool))):
            chosen.append((pid, pos))
    rng.shuffle(chosen)
    for pid, (pg, ln) in chosen[:n_neg]:
        groups.append({"gid": f"{pid}|p{pg}|l{ln}", "book": pid, "page": pg, "linea": ln, "role": "neg", "heading": ""})
    return groups


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", required=True)
    ap.add_argument("--dpi", nargs="+", default=["150", "200", "300", "ada"])
    ap.add_argument("--strip-dpi", nargs="+", type=int, default=[150, 200])
    ap.add_argument("--strip-trim", type=float, default=0.0, help="staff spaces cut off both ends of a strip; the mode is named s<dpi>t")
    ap.add_argument("--skip-boxes", action="store_true", help="only the strips (groups.jsonl is not rewritten)")
    ap.add_argument("--negatives", type=int, default=150)
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()
    out = Path(a.out)
    groups = build_groups(a.seed, a.negatives)
    by_book: dict[str, list[dict]] = {}
    for g in groups:
        by_book.setdefault(g["book"], []).append(g)
    mans: dict[str, list[dict]] = {}
    for pid, gs in by_book.items():
        sig, truth = load_book(pid)
        doc = pymupdf.open(str(pdf_path(pid)))
        try:
            for g in gs:
                boxes = line_boxes(sig, g["page"], g["linea"]) or []
                g["boxes"] = [[round(v, 1) for v in t.box] for t in boxes]
                g["box_h_ss"] = [t.h_ss for t in boxes]
                for k, t in enumerate([] if a.skip_boxes else boxes):
                    bx = (t.box[0] - MARGIN_PT, t.box[1] - MARGIN_PT, t.box[2] + MARGIN_PT, t.box[3] + MARGIN_PT)
                    for d in a.dpi:
                        mode = f"d{d}"
                        dpi = ada_dpi(t.box[3] - t.box[1]) if d == "ada" else float(d)
                        png = out / mode / "png" / f"{g["gid"].replace('|', '_')}_b{k}.png"
                        png.parent.mkdir(parents=True, exist_ok=True)
                        render(doc, g["page"], bx, dpi, png)
                        mans.setdefault(mode, []).append({"id": f"{g["gid"]}#b{k}", "png": str(png), "kind": "box", "gid": g["gid"],
                                                           "role": g["role"], "book": pid})
                sb = strip_box(pid, g["page"], g["linea"], a.strip_trim)
                g["strip"] = [round(v, 1) for v in sb] if sb else None
                if sb:
                    for d in a.strip_dpi:
                        mode = f"s{d}t" if a.strip_trim > 0 else f"s{d}"
                        png = out / mode / "png" / f"{g["gid"].replace('|', '_')}_strip.png"
                        png.parent.mkdir(parents=True, exist_ok=True)
                        render(doc, g["page"], sb, float(d), png)
                        mans.setdefault(mode, []).append({"id": f"{g["gid"]}#strip", "png": str(png), "kind": "strip",
                                                           "gid": g["gid"], "role": g["role"], "book": pid})
        finally:
            doc.close()
        print(pid, len(gs), "groups", flush=True)
    out.mkdir(parents=True, exist_ok=True)
    if not a.skip_boxes:
        with open(out / "groups.jsonl", "w") as f:
            for g in groups:
                f.write(json.dumps(g, ensure_ascii=False) + "\n")
    for mode, rows in mans.items():
        with open(out / mode / "manifest.jsonl", "w") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        print(mode, len(rows), "crops")
    n = {r: sum(1 for g in groups if g["role"] == r) for r in ("work", "part", "neg")}
    print("groups", n)


if __name__ == "__main__":
    main()
