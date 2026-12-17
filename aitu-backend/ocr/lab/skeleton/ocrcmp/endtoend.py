"""The OCR engines inside the splitter: leave-one-book-out on the dev books with the text of a real OCR (task 3.3).

    cd aitu-backend && PYTHONPATH=ocr:src:<tesserocr dir> .venv/bin/python -m lab.skeleton.ocrcmp.endtoend cands --out $R/e2e [--dpi 150]
    # run an engine on $R/e2e/manifest_<k>.jsonl (the manifest is split in K parts, one per process), then:
    PYTHONPATH=ocr:src .venv/bin/python -m lab.skeleton.ocrcmp.endtoend eval --root $R/e2e --runs tess=$R/e2e/runs/tess_*.jsonl \
        paddle=$R/e2e/runs/paddle_*.jsonl

``cands``: the líneas the splitter would read on each dev book (the leave-one-book-out layout shortlist, a little wider: score >=
``--widen`` x the model's ``low``) plus every true start, plus the first música línea: one strip each (``text.strip_ref``, signals only),
rendered to ``<out>/png`` and listed in ``<out>/manifest_<k>.jsonl`` (``id`` = ``<pdf_id>|p<page>|l<linea>#strip``).
``eval``: ``evaluate.lobo`` with the text of each run (the strip text goes to the first box of its línea, junk lines left out) in place
of the truth stand-in; also the layout-only and the perfect-text references. A línea that is not in the cache reads as no text.
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path
from typing import Sequence

import numpy as np

from lab.skeleton import evaluate as ev
from aitu_backend.skeleton.split import (candidates_of, fit_model, layout_features, page_kinds, page_refs, side_refs, split_book)
from aitu_backend.skeleton.text import (STRIP_TRIM_SS, CachedReader, TesseractReader, load_cache, ref_key, save_cache, strip_ref)

OCR_CACHE = ev.SKEL / "runs" / "ocr_cache"

MIN_CONF, MIN_ALNUM = 0.5, 2


def cmd_cands(out: Path, dpi: float, widen: float, parts: int) -> None:
    ids = [b["pdf_id"] for b in ev.dev_books()]
    ow_train, _ = ev.onework_split()
    out.mkdir(parents=True, exist_ok=True)
    (out / "png").mkdir(exist_ok=True)
    rd = TesseractReader(dpi=dpi)
    rows = []
    for hold in ids:
        tbs = ev.make_train_books([i for i in ids if i != hold], "dev", False, ow_train)
        model = fit_model(tbs, with_text=False)
        sig = ev.load_signals(hold)
        cands = candidates_of(sig, page_kinds(sig, None))
        X = np.array([layout_features(c.ps, c.ln, c.idx) for c in cands], dtype=float)
        sc = np.maximum(model.layout["work"].prob(X), model.layout["part"].prob(X))
        works, prts = ev._truth_sets(ev.load_truth(hold, "dev"))
        for i, c in enumerate(cands):
            if sc[i] >= widen * model.low or i == 0 or c.pos in works or c.pos in prts:
                ref = strip_ref(c.ps, c.ln, STRIP_TRIM_SS)
                im, _, _ = rd.render(ref)
                png = out / "png" / f"{hold}_p{c.page}_l{c.linea}.png"
                im.save(png)
                rows.append({"id": f"{hold}|p{c.page}|l{c.linea}#strip", "png": str(png), "kind": "strip", "book": hold})
        print(hold, sum(1 for r in rows if r["book"] == hold), "strips", flush=True)
    for k in range(parts):
        with open(out / f"manifest_{k}.jsonl", "w") as f:
            for r in rows[k::parts]:
                f.write(json.dumps(r) + "\n")
    print(len(rows), "strips in", parts, "manifests")


class StripTextReader:
    """The OLD stand-in of the 3.3 comparison: the text of the strips of one book, ``{(page, linea): text}``, given to the first
    box of the línea in the call (kept for the runs of the first part; the real path is ``CachedReader`` of ``text.py``)."""

    def __init__(self, texts: dict[tuple[int, int], str]):
        self.texts = texts

    def read(self, boxes) -> list[str]:
        seen: set[tuple[int, int]] = set()
        out = []
        for b in boxes:
            key = (b.page, b.linea)
            if b.linea and key in self.texts and key not in seen and b.region != "page":
                seen.add(key)
                out.append(self.texts[key])
            else:
                out.append("")
        return out


# --------------------------------------------------------------------------------------------------------- the OCR cache


def cache_path(pdf_id: str) -> Path:
    return OCR_CACHE / f"{pdf_id}.json"


def cache_refs(sig, kinds=None) -> list:
    """Every read the splitter and the field stage can ask of a book: the page boxes of the page kinds, the strip and the side
    boxes of every línea of a music page (so a leave-one-out fold finds whatever its shortlist asks)."""
    kinds = kinds or page_kinds(sig, None)
    refs = list(page_refs(sig))
    for c in candidates_of(sig, kinds):
        refs.append(strip_ref(c.ps, c.ln, STRIP_TRIM_SS))
        refs += side_refs(c)
    return refs


def cmd_cache(workers: int, which: str, only: str | None, region: str | None = None) -> None:
    """Read (Tesseract, ``workers`` processes) every strip and side box of the dev books and the one-work Chopin files into
    ``runs/ocr_cache/<pdf_id>.json`` (a book that has a file is skipped; with ``region`` only the reads of that region are done again
    and merged into the file)."""
    import time

    OCR_CACHE.mkdir(parents=True, exist_ok=True)
    ids = [b["pdf_id"] for b in ev.dev_books()] if which in ("dev", "all") else []
    if which in ("onework", "all"):
        ids += [f["pdf_id"] for f in ev.onework_files()]
    rd = TesseractReader(threads=workers)
    t00 = time.perf_counter()
    done = 0
    for pid in ids:
        if only and only not in pid or (cache_path(pid).exists() and not region):
            continue
        sig = ev.load_signals(pid)
        refs = cache_refs(sig)
        entries = {}
        if region:
            if not cache_path(pid).exists():
                continue
            entries = load_cache(cache_path(pid))
            refs = [r for r in refs if r.region == region]
        t0 = time.perf_counter()
        res = rd.read_boxes(refs)
        entries.update({ref_key(r): x.lines for r, x in zip(refs, res)})
        errs = sum(1 for x in res if x.error)
        save_cache(cache_path(pid), entries)
        done += 1
        print(f"{pid:46s} {len(refs):5d} reads {time.perf_counter() - t0:6.1f} s errors {errs}  (total {time.perf_counter() - t00:.0f} s)", flush=True)
    rd.close()


def cached_reader(pdf_id: str, strict: bool = False) -> CachedReader:
    p = cache_path(pdf_id)
    if not p.exists():
        if strict:
            raise FileNotFoundError(p)
        return CachedReader({})
    return CachedReader(load_cache(p))


def load_texts(files: Sequence[str], min_conf: float = MIN_CONF, min_alnum: int = MIN_ALNUM) -> dict[str, dict[tuple[int, int], str]]:
    by: dict[str, dict[tuple[int, int], str]] = defaultdict(dict)
    for f in files:
        for ln in Path(f).read_text().splitlines():
            if not ln.strip():
                continue
            r = json.loads(ln)
            pid, p, l = r["id"].removesuffix("#strip").split("|")
            keep = [x["text"] for x in r.get("lines", []) if x.get("conf", 1.0) >= min_conf
                    and sum(c.isalnum() for c in x["text"]) >= min_alnum]
            by[pid][(int(p[1:]), int(l[1:]))] = " / ".join(keep)
    return by


def lobo_with(readers: dict[str, object] | None, label: str) -> dict:
    """``evaluate.lobo`` with a reader per book (None: layout only). Returns the total and the per-book scores."""
    from aitu_backend.skeleton.model import parse_file_hint
    from aitu_backend.skeleton.split import TrainBook

    ids = [b["pdf_id"] for b in ev.dev_books()]
    truths = {pid: ev.load_truth(pid, "dev") for pid in ids}
    ow_train, ow_test = ev.onework_split()
    scores, per = [], {}
    for hold in ids:
        tbs = []
        for pid in ids:
            if pid == hold:
                continue
            w, p = ev._truth_sets(truths[pid])
            tbs.append(TrainBook(ev.load_signals(pid), w, p, readers[pid] if readers else None, parse_file_hint(truths[pid]["pdf"])))
        for k, f in enumerate(ow_train):
            sig = ev.load_signals(f["pdf_id"])
            first = next(((pg.page, pg.lineas[0].linea) for pg in sig.pages if pg.lineas), None)
            tbs.append(TrainBook(sig, {first} if first else set(), set(), ev.EmptyReader() if readers else None,
                                 parse_file_hint(f["pdf"]), onework=True, group=10_000 + k % 6))
        model = fit_model(tbs, with_text=readers is not None)
        sig = ev.load_signals(hold)
        res = split_book(sig, readers[hold] if readers else None, model, hint=None)
        sc = ev.score_book(hold, [s.pos for s in res.works()], [s.pos for s in res.starts if s.type == "part"], res.page_kinds,
                           truths[hold])
        scores.append(sc)
        per[hold] = sc
    tot = ev.total(scores)
    print(f"{label:14s} works P {tot['work_precision']:.3f} R {tot['work_recall']:.3f} (false {tot['false_splits']}, missed {tot['missed']}) | "
          f"parts P {tot['part_precision']:.3f} R {tot['part_recall']:.3f} ({tot['part_tp']}/{tot['part_truth']}, pred {tot['part_pred']}) | "
          f"kinds {tot['kind_accuracy']:.3f}", flush=True)
    return {"total": tot, "per": per}


def cmd_eval(root: Path, runs: list[str], min_conf: float, min_alnum: int, refs: bool) -> None:
    ids = [b["pdf_id"] for b in ev.dev_books()]
    if refs:
        lobo_with(None, "layout only")
        truth_readers = {pid: ev.TruthTextReader(ev.load_truth(pid, "dev")) for pid in ids}
        lobo_with(truth_readers, "perfect text")
    for spec in runs:
        name, _, pat = spec.partition("=")
        files = sorted(str(p) for p in Path(pat).parent.glob(Path(pat).name))
        texts = load_texts(files, min_conf, min_alnum)
        n = sum(len(v) for v in texts.values())
        res = lobo_with({pid: StripTextReader(texts.get(pid, {})) for pid in ids}, f"{name} c{min_conf} a{min_alnum}")
        for pid, sc in res["per"].items():
            p, r = sc.prf()
            print(f"    {pid[:40]:40s} works P {p:.2f} R {r:.2f} false {len(sc.false_splits)} miss {len(sc.missed)} | parts tp {sc.part_tp}/{sc.part_truth} pred {sc.part_pred}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("cands")
    c.add_argument("--out", required=True)
    c.add_argument("--dpi", type=float, default=150.0)
    c.add_argument("--widen", type=float, default=0.6)
    c.add_argument("--parts", type=int, default=4)
    k = sub.add_parser("cache")
    k.add_argument("--workers", type=int, default=8)
    k.add_argument("--which", default="dev", choices=["dev", "onework", "all"])
    k.add_argument("--only")
    k.add_argument("--region", help="read again only the boxes of this region (side) and merge them into the cache")
    e = sub.add_parser("eval")
    e.add_argument("--root", required=True)
    e.add_argument("--runs", nargs="+", required=True, help="name=glob of JSONL run files")
    e.add_argument("--min-conf", type=float, default=MIN_CONF)
    e.add_argument("--min-alnum", type=int, default=MIN_ALNUM)
    e.add_argument("--no-refs", action="store_true", help="skip the layout-only and perfect-text reference runs")
    e.add_argument("--quiet", action="store_true", help="no per-book lines")
    a = ap.parse_args()
    if a.cmd == "cands":
        cmd_cands(Path(a.out), a.dpi, a.widen, a.parts)
    elif a.cmd == "cache":
        cmd_cache(a.workers, a.which, a.only, a.region)
    else:
        cmd_eval(Path(a.root), a.runs, a.min_conf, a.min_alnum, not a.no_refs)


if __name__ == "__main__":
    main()
