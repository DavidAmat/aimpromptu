"""Task 3.7 measure: leave-one-book-out on the 16 dev books with the real (cached) OCR, for four configurations, in parallel.

    cd aitu-backend && ... PYTHONPATH=ocr:src taskset -c 16-31 .venv/bin/python -m lab.skeleton.lobo2 --mode dec [--workers 8] [--only BOOK]

modes: ``old`` (the splitter frozen for 3.6: two regressions + context + the guard), ``old_side`` (the same with the label at the left of the
staff added to the heading text: step 1), ``dec`` (the whole-book decoder: step 2), ``dec_ct`` (the decoder with a contents stand-in made
from the truth: the ceiling of step 3, reported apart). Only dev books (never a blind one). Each fold trains on the 15 other books and the
train half of the one-work Chopin files; a last fold trains on all 16 and splits the test half of the one-work files.
"""

from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import random
import time
from pathlib import Path

import numpy as np

from lab.skeleton import evaluate as ev

Pos = tuple[int, int]
_TB: dict = {}
KW: dict = {}


def standin_contents(truth: dict, pdf_id: str, keep: float = 0.85, fake: float = 0.10, conf: float = 0.9) -> list:
    """A stand-in for the printed table of contents made from the truth: an entry for each true work page that the contents list
    (``keep`` of them), with the printed title; and a few entries on pages that start no work (``fake`` x the works). Seeded by the book."""
    from aitu_backend.skeleton.decoder import ContentsEntry

    rnd = random.Random(pdf_id)
    out, starts = [], set()
    for w in truth["works"]:
        pg = int(w["start"]["page"])
        starts.add(pg)
        if rnd.random() < keep:
            t = (w.get("printed") or {}).get("title") or (w.get("heading") or "").split(" / ")[0]
            out.append(ContentsEntry(pg, conf, t))
    pages = [p for p, k in truth["page_kinds"].items() if k == "music" and int(p) not in starts]
    for _ in range(int(round(fake * len(truth["works"])))):
        if pages:
            out.append(ContentsEntry(int(rnd.choice(pages)), 0.5, ""))
    return out


def _tbs():
    """Every dev book and every one-work file as a ``TrainBook`` with its cached OCR (built once per process)."""
    if not _TB:
        from aitu_backend.skeleton.model import parse_file_hint

        ids = [b["pdf_id"] for b in ev.dev_books()]
        for tb, pid in zip(ev.make_train_books(ids, "dev", "ocr", []), [i for i in ids if ev.load_truth(i, "dev") is not None]):
            _TB[pid] = tb
        ow = ev.onework_files()
        for tb, f in zip(ev.make_train_books([], "dev", "ocr", ow), ow):
            _TB[f["pdf_id"]] = tb
    return _TB


def parts_with_parent(res, truth: dict) -> dict:
    """Part starts (not work starts): found, true, and found with the right parent work (the work whose start precedes it)."""
    tw = sorted(ev._pos(w["start"]) for w in truth["works"])
    tset = set(tw)
    tparent = {}
    for w in truth["works"]:
        for p in w.get("parts") or []:
            q = ev._pos(p["start"])
            if q not in tset:
                tparent[q] = ev._pos(w["start"])
    pw = sorted(s.pos for s in res.works())
    out = {"true": len(tparent), "pred": 0, "tp": 0, "tp_parent": 0}
    for s in res.starts:
        if s.type != "part":
            continue
        out["pred"] += 1
        if s.pos in tparent:
            out["tp"] += 1
            par = max([w for w in pw if w <= s.pos], default=None)
            out["tp_parent"] += par == tparent[s.pos]
    return out


def shortlist_recall(res, truth: dict) -> tuple[int, int, int, int]:
    """(work starts in the shortlist, true work starts, part starts in it, true part starts)."""
    tw = {ev._pos(w["start"]) for w in truth["works"]}
    tp = {ev._pos(p["start"]) for w in truth["works"] for p in w.get("parts") or []} - tw
    sh = res.short
    return len(tw & sh), len(tw), len(tp & sh), len(tp)


def _fit(mode: str, train_ids: list[str], epochs: int, **kw):
    from lab.skeleton import oldsplit
    from aitu_backend.skeleton.split import fit_model

    tbs = _tbs()
    ow_train, _ = ev.onework_split()
    books = [tbs[i] for i in train_ids] + [tbs[f["pdf_id"]] for f in ow_train]
    if mode.startswith("old"):
        return oldsplit.fit_old(books, side=mode == "old_side")
    ct = mode.endswith("_ct")
    if ct:
        for i in train_ids:
            tbs[i].contents = standin_contents(ev.load_truth(i, "dev"), i)
    else:
        for i in train_ids:
            tbs[i].contents = None
    return fit_model(books, with_text=True, epochs=epochs, use_contents=ct, **{**KW, **kw})


def _split(mode: str, model, pid: str, truth: dict, hint=None):
    from lab.skeleton import oldsplit
    from aitu_backend.skeleton.split import split_book

    tb = _tbs()[pid]
    if mode.startswith("old"):
        return oldsplit.split_old(tb.book, tb.reader, model, hint, side=mode == "old_side")
    ct = standin_contents(truth, pid) if (truth and mode.endswith("_ct")) else None
    return split_book(tb.book, tb.reader, model, hint=hint, contents=ct)


def fold(a: tuple) -> dict:
    mode, hold, epochs = a
    t0 = time.perf_counter()
    ids = [b["pdf_id"] for b in ev.dev_books() if ev.load_truth(b["pdf_id"], "dev") is not None]
    if hold == "ALL":  # the model of all dev books: the one-work test half
        from aitu_backend.skeleton.model import parse_file_hint

        model = _fit(mode, ids, epochs)
        counts = {"no_prior": [], "prior": []}
        _, ow_test = ev.onework_split()
        for f in ow_test:
            tb = _tbs()[f["pdf_id"]]
            for key, hint in (("no_prior", None), ("prior", parse_file_hint(f["pdf"]))):
                counts[key].append(len(_split(mode, model, f["pdf_id"], None, hint).works()))
        return {"hold": "ALL", "counts": counts, "secs": time.perf_counter() - t0}
    train_ids = [i for i in ids if i != hold]
    model = _fit(mode, train_ids, epochs)
    t = ev.load_truth(hold, "dev")
    res = _split(mode, model, hold, t)
    tb = _tbs()[hold]
    sc = ev.score_book(hold, [s.pos for s in res.works()], [s.pos for s in res.starts if s.type == "part"], res.page_kinds, t)
    from aitu_backend.skeleton.model import parse_file_hint

    fs = ev.field_scores(res, t, tb.book, tb.reader, parse_file_hint(t["pdf"]), str(Path(t["pdf"]).parent))
    flagged = {w.start.page: 0 for w in fs["works"]}
    byp = {(w.start.page, w.start.linea): w for w in fs["works"]}
    starts_sorted = sorted(byp)
    false_flagged = sum(1 for q in sc.false_splits if byp[tuple(q)].review)
    miss_flagged = 0
    for q in sc.missed:
        cont = [x for x in starts_sorted if x <= tuple(q)]
        miss_flagged += bool(cont and byp[cont[-1]].review)
    title_bad = [b for b in fs["bad"] if b[0] == "title"]
    title_flagged = sum(1 for b in title_bad if byp[tuple(b[1])].review)
    out = {"hold": hold, "score": sc, "parts": parts_with_parent(res, t), "short": shortlist_recall(res, t),
           "n_true": len(t["works"]), "ok_title": fs["ok_title"], "n_exact": fs["n"], "review": fs["review"], "pred": fs["pred"],
           "fok": {f: fs[f"ok_{f}"] for f in ev.FIELDS + ("other", "group")}, "fnear": {f: fs[f"near_{f}"] for f in ev.FIELDS + ("other", "group")},
           "false_flagged": false_flagged, "missed_flagged": miss_flagged, "title_flagged": title_flagged, "title_bad": len(title_bad),
           "bad": fs["bad"], "false": sc.false_splits, "missed": sc.missed, "secs": time.perf_counter() - t0,
           "starts": [(s.pos, s.type, round(s.p, 3), s.text[:70], s.side) for s in res.starts]}
    if getattr(model, "dec", None) is not None and hold == ids[0]:
        out["weights"] = model.dec.to_json()
    return out


def report(mode: str, rows: list[dict]) -> str:
    rows = [r for r in rows if r["hold"] != "ALL"]
    lines = [f"== {mode}", f"{'book':44s} {'true':>4s} {'pred':>4s} {'P':>6s} {'R':>6s} {'false':>5s} {'miss':>4s} | parts true/pred tp parent | e2e"]
    scs = []
    for r in sorted(rows, key=lambda r: r["hold"]):
        s = r["score"]
        p, rc = s.prf()
        pt = r["parts"]
        fh = " *" if ev.is_former_heldout(r["hold"]) else ""
        lines.append(f"{r['hold'][:44]:44s} {s.n_truth:4d} {s.n_pred:4d} {p:6.3f} {rc:6.3f} {len(s.false_splits):5d} {len(s.missed):4d} | "
                     f"{pt['true']:4d}/{pt['pred']:4d} {pt['tp']:3d} {pt['tp_parent']:3d} | {r['ok_title']}/{r['n_true']}{fh}")
        scs.append(s)
    T = ev.total(scs)
    macro_p = np.mean([s.prf()[0] for s in scs])
    macro_r = np.mean([s.prf()[1] for s in scs])
    fh = [r for r in rows if ev.is_former_heldout(r["hold"])]
    Tf = ev.total([r["score"] for r in fh]) if fh else None
    pt = {k: sum(r["parts"][k] for r in rows) for k in ("true", "pred", "tp", "tp_parent")}
    sh = [sum(r["short"][i] for r in rows) for i in range(4)]
    e2e = sum(r["ok_title"] for r in rows)
    lines.append(f"POOLED works P {T['work_precision']:.3f} R {T['work_recall']:.3f} (tp {T['tp']}/{T['n_truth']}, pred {T['n_pred']}, false {T['false_splits']}, missed {T['missed']})")
    lines.append(f"AVERAGE over books P {macro_p:.3f} R {macro_r:.3f}")
    if Tf:
        lines.append(f"FORMER HELD-OUT (6) pooled P {Tf['work_precision']:.3f} R {Tf['work_recall']:.3f} (false {Tf['false_splits']}, missed {Tf['missed']}); "
                     f"the other 10: P/R {ev.total([r['score'] for r in rows if r not in fh])['work_precision']:.3f}/"
                     f"{ev.total([r['score'] for r in rows if r not in fh])['work_recall']:.3f}")
    lines.append(f"parts P {pt['tp'] / max(pt['pred'], 1):.3f} R {pt['tp'] / max(pt['true'], 1):.3f}; with the right parent P {pt['tp_parent'] / max(pt['pred'], 1):.3f} "
                 f"R {pt['tp_parent'] / max(pt['true'], 1):.3f} (true {pt['true']}, pred {pt['pred']})")
    lines.append(f"shortlist recall: works {sh[0]}/{sh[1]} = {sh[0] / max(sh[1], 1):.3f}, parts {sh[2]}/{sh[3]} = {sh[2] / max(sh[3], 1):.3f}")
    lines.append(f"works marked for review {sum(r['review'] for r in rows)}/{sum(r['pred'] for r in rows)}; errors flagged: false splits "
                 f"{sum(r['false_flagged'] for r in rows)}/{T['false_splits']}, missed (container flagged) {sum(r['missed_flagged'] for r in rows)}/{T['missed']}, "
                 f"wrong titles {sum(r['title_flagged'] for r in rows)}/{sum(r['title_bad'] for r in rows)}")
    n = sum(r["n_exact"] for r in rows)
    lines.append(f"fields at the {n} works found exactly (normalized exact; near in brackets): " + "  ".join(
        f"{f} {sum(r['fok'][f] for r in rows) / max(n, 1):.3f}({sum(r['fnear'][f] for r in rows) / max(n, 1):.2f})" for f in ev.FIELDS + ("other", "group")))
    lines.append(f"end-to-end works (start and title right) {e2e}/{sum(r['n_true'] for r in rows)} = {e2e / max(sum(r['n_true'] for r in rows), 1):.3f}")
    al = [r for r in (rows or []) if False]
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", required=True, choices=["old", "old_side", "dec", "dec_ct"])
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--epochs", type=int, default=10)
    ap.add_argument("--method", default="ml", choices=["ml", "perceptron"])
    ap.add_argument("--l2", type=float, default=1.0)
    ap.add_argument("--passes", type=int, default=1)
    ap.add_argument("--pos-w", type=float, default=1.0)
    ap.add_argument("--only")
    ap.add_argument("--out", help="write the fold results (json) here")
    ap.add_argument("--no-all", action="store_true", help="skip the one-work fold")
    a = ap.parse_args()
    KW.update(method=a.method, dec_l2=a.l2, passes=a.passes, dec_pos_w=a.pos_w)
    ids = [b["pdf_id"] for b in ev.dev_books() if ev.load_truth(b["pdf_id"], "dev") is not None]
    tasks = [(a.mode, h, a.epochs) for h in ids if not a.only or a.only in h]
    if not a.only and not a.no_all:
        tasks.append((a.mode, "ALL", a.epochs))
    t0 = time.perf_counter()
    with mp.get_context("fork").Pool(min(a.workers, len(tasks))) as pool:
        rows = list(pool.imap_unordered(fold, tasks))
    print(report(a.mode, rows))
    allr = [r for r in rows if r["hold"] == "ALL"]
    if allr:
        from lab.skeleton.evaluate import one_work_rate

        c = allr[0]["counts"]
        print(f"one-work Chopin files (test half, {len(c['prior'])}): exactly one work: no name prior {one_work_rate(c['no_prior']):.3f}, with the name prior {one_work_rate(c['prior']):.3f}")
    print(f"time {time.perf_counter() - t0:.0f} s")
    if a.out:
        Path(a.out).write_text(json.dumps([{k: (v.__dict__ if hasattr(v, '__dict__') and k == 'score' else v) for k, v in r.items()} for r in rows], default=list))


if __name__ == "__main__":
    main()
