"""Task 3.4 of implementation 09: skeleton files against truth files (the work starts, the parts, the page kinds).

    cd aitu-backend && OMP_NUM_THREADS=4 PYTHONPATH=ocr:src taskset -c 16-23 .venv/bin/python -m lab.skeleton.evaluate COMMAND ...

    signals [--workers 8]              compute and cache the signals of every book and of the one-work Chopin files
    lobo --split dev [--text]          leave-one-book-out: train on the other books, split the held-out one, measure
    train --out FILE [--text]          train on all dev books and write the weights file
    report ...                         (lobo prints the report)
    score --split heldout --skel-dir D score the skeleton files D/<pdf_id>.skel.json against the truth (task 3.6)

``--split dev|heldout``: only ``dev`` books are read for training and tuning; ``heldout`` is for the final measure (3.6) and
reads the merged truth in ``dataset/skeleton/truth/``. The functions take plain dicts (the truth shape of the notes) so that
they work on drawn examples with no PDF.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Sequence

import numpy as np

OCR_ROOT = Path(__file__).resolve().parents[2]
DATASET = OCR_ROOT / "dataset" / "skeleton"
SKEL = Path("/mnt/ssd2/aimpromptu/ocr/skeleton")
LABELS_A = SKEL / "labels" / "A"
SIGNALS = SKEL / "runs" / "signals"
SEGMENTS = SKEL / "segments"

Pos = tuple[int, int]


# -------------------------------------------------------------------------------------------------------- metrics (plain)


def _pos(d: dict) -> Pos:
    return int(d["page"]), int(d["linea"])


def match_starts(pred: Sequence[Pos], truth: Sequence[Pos], tol: int = 0) -> list[tuple[Pos, Pos]]:
    """One-to-one matches between predicted and true starts: the same page and a línea within ``tol`` (greedy, nearest first)."""
    pairs = sorted(((abs(p[1] - t[1]), p, t) for p in pred for t in truth if p[0] == t[0] and abs(p[1] - t[1]) <= tol),
                   key=lambda x: (x[0], x[1], x[2]))
    used_p, used_t, out = set(), set(), []
    for _, p, t in pairs:
        if p in used_p or t in used_t:
            continue
        used_p.add(p)
        used_t.add(t)
        out.append((p, t))
    return out


@dataclass
class BookScore:
    pdf_id: str
    n_truth: int = 0
    n_pred: int = 0
    tp: int = 0
    tp1: int = 0  # within one línea
    false_splits: list[Pos] = field(default_factory=list)
    missed: list[Pos] = field(default_factory=list)
    part_truth: int = 0
    part_pred: int = 0
    part_tp: int = 0
    kinds_total: int = 0
    kinds_ok: int = 0
    music_ok: int = 0

    def prf(self, tp: int | None = None) -> tuple[float, float]:
        tp = self.tp if tp is None else tp
        return (tp / self.n_pred if self.n_pred else 1.0, tp / self.n_truth if self.n_truth else 1.0)


def score_book(pdf_id: str, pred_works: Sequence[Pos], pred_parts: Sequence[Pos], pred_kinds: dict[int, str], truth: dict
               ) -> BookScore:
    tw = [_pos(w["start"]) for w in truth["works"]]
    tset = set(tw)
    tparts = [_pos(p["start"]) for w in truth["works"] for p in w.get("parts") or [] if _pos(p["start"]) not in tset]
    s = BookScore(pdf_id, len(tw), len(pred_works))
    m0 = match_starts(pred_works, tw, 0)
    s.tp = len(m0)
    s.tp1 = len(match_starts(pred_works, tw, 1))
    ok_p = {p for p, _ in m0}
    ok_t = {t for _, t in m0}
    s.false_splits = [p for p in pred_works if p not in ok_p]
    s.missed = [t for t in tw if t not in ok_t]
    s.part_truth, s.part_pred = len(tparts), len(pred_parts)
    s.part_tp = len(match_starts(pred_parts, tparts, 0))
    tk = {int(k): v for k, v in truth["page_kinds"].items()}
    for pg, k in tk.items():
        s.kinds_total += 1
        s.kinds_ok += pred_kinds.get(pg) == k
        s.music_ok += (pred_kinds.get(pg) == "music") == (k == "music")
    return s


def total(scores: Sequence[BookScore]) -> dict:
    n_t = sum(s.n_truth for s in scores)
    n_p = sum(s.n_pred for s in scores)
    tp = sum(s.tp for s in scores)
    tp1 = sum(s.tp1 for s in scores)
    pt = sum(s.part_truth for s in scores)
    pp = sum(s.part_pred for s in scores)
    ptp = sum(s.part_tp for s in scores)
    kt = sum(s.kinds_total for s in scores)
    return {"work_precision": tp / n_p if n_p else 1.0, "work_recall": tp / n_t if n_t else 1.0,
            "work_precision_pm1": tp1 / n_p if n_p else 1.0, "work_recall_pm1": tp1 / n_t if n_t else 1.0,
            "false_splits": sum(len(s.false_splits) for s in scores), "missed": sum(len(s.missed) for s in scores),
            "part_precision": ptp / pp if pp else 1.0, "part_recall": ptp / pt if pt else 1.0,
            "kind_accuracy": sum(s.kinds_ok for s in scores) / kt if kt else 1.0,
            "music_accuracy": sum(s.music_ok for s in scores) / kt if kt else 1.0,
            "n_truth": n_t, "n_pred": n_p, "tp": tp, "part_truth": pt, "part_pred": pp, "part_tp": ptp}


def one_work_rate(n_works: Sequence[int]) -> float:
    """Share of the one-work files that came out with exactly one work."""
    return sum(1 for n in n_works if n == 1) / len(n_works) if n_works else 1.0


# -------------------------------------------------------------------------------------------------------- truth and signals


DEV_SPLITS = ("dev", "heldout")  # the 6 former held-out books are dev books now (books.json may still say "heldout")


def all_books(split: str = "dev") -> list[dict]:
    """The books of a split of ``books.json``. ``dev`` = every book that is not blind (the former held-out ones included);
    ``blind`` is only given when the caller asks for it by name (``--split blind``): nothing else ever lists it."""
    books = json.loads((DATASET / "books.json").read_text())["books"]
    if split == "dev":
        return [b for b in books if b["split"] in DEV_SPLITS]
    if split == "heldout":  # the former held-out books (a subset of dev)
        return [b for b in books if b["split"] == "heldout" or b.get("was_heldout")]
    return [b for b in books if b["split"] == split]


def dev_books() -> list[dict]:
    return all_books("dev")


def is_former_heldout(pdf_id: str) -> bool:
    for b in all_books("dev"):
        if b["pdf_id"] == pdf_id:
            return bool(b.get("was_heldout")) or b["split"] == "heldout"
    return False


def load_truth(pdf_id: str, split: str) -> dict | None:
    """The truth of a book of the chosen split. dev: the merged file if there is one, else reader A's label; heldout: only the
    merged file (and only when split is 'heldout')."""
    books = {b["pdf_id"]: b for b in json.loads((DATASET / "books.json").read_text())["books"]}
    bs = books[pdf_id]["split"]
    if bs == "blind" and split != "blind":
        raise ValueError(f"{pdf_id} is a blind book: refused (only --split blind opens it)")
    if (bs not in DEV_SPLITS) if split in ("dev", "heldout") else (bs != split):
        raise ValueError(f"{pdf_id} is a {bs} book, not {split}")
    f = DATASET / "truth" / f"{pdf_id}.json"
    if f.exists():
        return json.loads(f.read_text())
    if split in ("dev", "heldout") and (LABELS_A / f"{pdf_id}.json").exists():
        return json.loads((LABELS_A / f"{pdf_id}.json").read_text())
    return None


_SIG_CACHE: dict = {}


def refuse_blind(pdf_id: str) -> None:
    """No signals, no OCR, no split of a blind book from this module (only the frozen run of task 3.8 opens it)."""
    for b in json.loads((DATASET / "books.json").read_text())["books"]:
        if b["pdf_id"] == pdf_id and b["split"] == "blind":
            raise ValueError(f"{pdf_id} is a blind book: refused")


def load_signals(pdf_id: str):
    from aitu_backend.skeleton.signals import BookSignals

    refuse_blind(pdf_id)
    if pdf_id not in _SIG_CACHE:
        _SIG_CACHE[pdf_id] = BookSignals.from_json(json.loads((SIGNALS / f"{pdf_id}.json").read_text()))
    return _SIG_CACHE[pdf_id]


class TruthTextReader:
    """The stand-in text reader: the heading of the true work (or part) that starts at the línea the box is above, given to the
    first box of that línea; "" for every other box. It measures the ceiling "layout + perfect text" (it also tells where the
    starts are, by giving text only there: an upper bound, not a prediction of what a real OCR gives)."""

    def __init__(self, truth: dict):
        self.heading: dict[Pos, str] = {}
        for w in truth["works"]:
            for p in w.get("parts") or []:
                self.heading[_pos(p["start"])] = p.get("heading") or ""
        for w in truth["works"]:
            self.heading[_pos(w["start"])] = w.get("heading") or ""

    def read(self, boxes) -> list[str]:
        seen: set[Pos] = set()
        out = []
        for b in boxes:
            key = (b.page, b.linea)
            if key in self.heading and key not in seen and b.region != "page":
                seen.add(key)
                out.append(self.heading[key])
            else:
                out.append("")
        return out


class EmptyReader:
    def read(self, boxes) -> list[str]:
        return ["" for _ in boxes]


def _truth_sets(t: dict) -> tuple[set[Pos], set[Pos]]:
    works = {_pos(w["start"]) for w in t["works"]}
    parts = {_pos(p["start"]) for w in t["works"] for p in w.get("parts") or []}
    return works, parts


def onework_files() -> list[dict]:
    return json.loads((DATASET / "chopin_onework.json").read_text())["files"]


def onework_split() -> tuple[list[dict], list[dict]]:
    """(train half, test half) of the one-work files: alternate files, so every genre is in both."""
    fs = onework_files()
    return fs[0::2], fs[1::2]


# -------------------------------------------------------------------------------------------------------- the runs


def ocr_reader(pdf_id: str):
    """The real OCR of a book from the cache (``ocrcmp.endtoend.cache_path``): what the app's reader would give."""
    from lab.skeleton.ocrcmp.endtoend import cached_reader

    refuse_blind(pdf_id)
    return cached_reader(pdf_id)


def make_train_books(ids: Sequence[str], split: str, with_text, onework: Sequence[dict] = ()):
    """``with_text``: False (layout only), True / "truth" (the stand-in reader from the truth) or "ocr" (the cached real OCR)."""
    from aitu_backend.skeleton.model import parse_file_hint
    from aitu_backend.skeleton.split import TrainBook

    out = []
    for pid in ids:
        t = load_truth(pid, split)
        if t is None:
            continue
        w, p = _truth_sets(t)
        rd = ocr_reader(pid) if with_text == "ocr" else TruthTextReader(t) if with_text else None
        out.append(TrainBook(load_signals(pid), w, p, rd, parse_file_hint(t["pdf"])))
    for k, f in enumerate(onework):
        sig = load_signals(f["pdf_id"])
        first = None
        for pg in sig.pages:
            if pg.lineas:
                first = (pg.page, pg.lineas[0].linea)
                break
        rd = ocr_reader(f["pdf_id"]) if with_text == "ocr" else EmptyReader() if with_text else None
        out.append(TrainBook(sig, {first} if first else set(), set(), rd, parse_file_hint(f["pdf"]), onework=True,
                             group=10_000 + k % 6))
    return out


def lobo(split: str, with_text: bool, use_onework: bool = True, l2: float = 3.0, pos_w: float = 4.0, ow_w: float = 0.5,
         verbose: bool = True, dec_l2: float = 1.0) -> dict:
    """Leave-one-book-out over the books of ``split`` (dev): the splitter trained on the other books (and the train half of the
    one-work files) splits the held-out book. Also the one-work rate on the test half, with and without the name prior."""
    from aitu_backend.skeleton.model import parse_file_hint
    from aitu_backend.skeleton.split import fit_model, page_kinds, split_book

    ids = [b["pdf_id"] for b in all_books(split)]
    truths = {pid: load_truth(pid, split) for pid in ids}
    ids = [pid for pid in ids if truths[pid] is not None]
    ow_train, ow_test = onework_split()
    scores, errors, rows, fields = [], [], [], []
    ow_counts = {"no_prior": [], "prior": []}
    t0 = time.perf_counter()
    for hold in ids:
        train_ids = [i for i in ids if i != hold]
        tbs = make_train_books(train_ids, split, with_text, ow_train if use_onework else ())
        model = fit_model(tbs, with_text=bool(with_text), l2=l2, pos_w=pos_w, ow_w=ow_w, dec_l2=dec_l2)
        t = truths[hold]
        sig = load_signals(hold)
        reader = ocr_reader(hold) if with_text == "ocr" else TruthTextReader(t) if with_text else None
        res = split_book(sig, reader, model, hint=None)
        pw = [s.pos for s in res.works()]
        pp = [s.pos for s in res.starts if s.type == "part"]
        sc = score_book(hold, pw, pp, res.page_kinds, t)
        scores.append(sc)
        if with_text == "ocr":
            from aitu_backend.skeleton.model import parse_file_hint as _pfh

            fields.append(field_scores(res, t, sig, reader, _pfh(t["pdf"]), str(Path(t["pdf"]).parent)))
            fields[-1]["book"] = hold
        th = model.th["layout"] if not (with_text and model.dec is not None) else {"work": 0.5, "part": 0.5}
        errors += _errors(hold, res, t, sig, th)
        if verbose:
            p, r = sc.prf()
            print(f"  {hold:44s} works {sc.n_truth:3d} pred {sc.n_pred:3d} P {p:.3f} R {r:.3f} fs {len(sc.false_splits)} miss {len(sc.missed)}"
                  f" | parts {sc.part_truth:3d}/{sc.part_pred:3d} tp {sc.part_tp:3d} | kinds {sc.kinds_ok}/{sc.kinds_total}", flush=True)
        # one-work files, test half: the model of the last fold (the held-out dev book is not one of them)
        if hold == ids[-1] or True:
            pass
        rows.append((hold, model))
    # one-work rate with a model trained on all dev books + the train half
    tbs = make_train_books(ids, split, with_text, ow_train if use_onework else ())
    model_all = fit_model(tbs, with_text=bool(with_text), l2=l2, pos_w=pos_w, ow_w=ow_w, dec_l2=dec_l2)
    for f in ow_test:
        sig = load_signals(f["pdf_id"])
        for key, hint in (("no_prior", None), ("prior", parse_file_hint(f["pdf"]))):
            reader = ocr_reader(f["pdf_id"]) if with_text == "ocr" else EmptyReader() if with_text else None
            r = split_book(sig, reader, model_all, hint=hint)
            ow_counts[key].append(len(r.works()))
    out = {"scores": scores, "total": total(scores), "errors": errors, "fields": fields,
           "one_work": {k: one_work_rate(v) for k, v in ow_counts.items()}, "one_work_counts": ow_counts,
           "seconds": time.perf_counter() - t0, "model": model_all}
    return out


def _errors(pdf_id: str, res, truth: dict, sig, th: dict) -> list[dict]:
    """Every work-start error of a book with the evidence: the scores, what the layout had there."""
    tw = {_pos(w["start"]): w for w in truth["works"]}
    pred = {s.pos: s for s in res.works()}
    out = []
    m = {p for p, _ in match_starts(list(pred), list(tw), 0)}
    mt = {t for _, t in match_starts(list(pred), list(tw), 0)}

    def facts(pos: Pos) -> str:
        ps = sig.page(pos[0])
        if ps is None or pos[1] > len(ps.lineas):
            return "no signal"
        ln = ps.lineas[pos[1] - 1]
        boxes = [f"{t.region}{'*' if t.recurring else ''}:{t.h_ss or 0:.1f}ss" for t in ln.text][:5]
        return (f"prev_bar={ln.prev_bar} gap_rel={ln.gap_rel} indent={ln.indent_book_ss} time={ln.time_sig} key_ch={ln.key_changed} "
                f"first={ln.first_on_page} boxes={boxes}")

    for p, s in pred.items():
        if p not in m:
            near = [t for t in tw if t[0] == p[0] and abs(t[1] - p[1]) <= 1]
            kind = "false split" + (" (off by one línea)" if near else "")
            part = [q for q in res.starts if q.pos == p and q.type == "work"]
            out.append({"book": pdf_id, "kind": kind, "pos": p, "p": s.p, "gap": s.p - th["work"], "why": facts(p), "text": s.text[:60]})
    for t, w in tw.items():
        if t not in mt:
            sc = res.scores.get(t, (0.0, 0.0))
            kind = "missed work"
            if res.page_kinds.get(t[0]) != "music":
                kind += f" (page judged {res.page_kinds.get(t[0])})"
            out.append({"book": pdf_id, "kind": kind, "pos": t, "p": sc[0], "gap": th["work"] - sc[0], "why": facts(t),
                        "text": (w.get("heading") or "")[:60]})
    return out


FIELDS = ("title", "subtitle", "opus", "number", "key", "composer")


def _near(a, b, thr: float = 0.9) -> bool:
    """Two normalized values that differ by an OCR slip or two (similarity >= thr); None only matches None."""
    import difflib

    if a is None or b is None:
        return a == b
    return difflib.SequenceMatcher(None, str(a), str(b)).ratio() >= thr


def field_scores(res, truth: dict, sig, reader, hint=None, folder: str = "") -> dict:
    """The printed fields of the predicted works against the truth, at the works whose start is exactly a true start: per field the
    count and the normalized matches (case, accents, trailing dots; opus and number by their digits), ``other`` (the list), the
    ``group``, how many saved fields have evidence, and the review share of ALL predicted works."""
    from aitu_backend.skeleton.assemble import build_works
    from lab.skeleton.fieldseval import _norm, _norm_num, _norm_opus

    works = build_works(res, sig, reader, hint, folder, {})
    tw = {_pos(w["start"]): w for w in truth["works"]}
    out = {"n": 0, "review": sum(1 for w in works if w.review), "pred": len(works), "ev_fields": 0, "ev_with": 0, "bad": [],
           "works": works}
    for f in FIELDS + ("other", "group"):
        out[f"ok_{f}"] = 0
        out[f"near_{f}"] = 0
    for w in works:
        t = tw.get((w.start.page, w.start.linea))
        if t is None:
            continue
        out["n"] += 1
        ev_fields = {e.field for e in w.evidence if e.box}
        for f in FIELDS:
            tv, pv = t["printed"].get(f), getattr(w.printed, f)
            a, b = ((_norm_opus(tv), _norm_opus(pv)) if f == "opus" else (_norm_num(tv), _norm_num(pv)) if f == "number"
                    else (_norm(tv), _norm(pv)))
            ok = a == b
            out[f"ok_{f}"] += ok
            out[f"near_{f}"] += ok or _near(a, b)
            if not ok:
                out["bad"].append((f, (w.start.page, w.start.linea), tv, pv))
            if pv:
                out["ev_fields"] += 1
                out["ev_with"] += f in ev_fields
        to, po = " ".join(_norm(o) or "" for o in t["printed"].get("other", [])), " ".join(_norm(o) or "" for o in w.printed.other)
        out["ok_other"] += [_norm(o) for o in t["printed"].get("other", [])] == [_norm(o) for o in w.printed.other]
        out["near_other"] += to == po or _near(to, po)
        ok = _norm(t.get("group")) == _norm(w.group)
        out["ok_group"] += ok
        out["near_group"] += ok or _near(_norm(t.get("group")), _norm(w.group))
        if not ok:
            out["bad"].append(("group", (w.start.page, w.start.linea), t.get("group"), w.group))
    return out


def format_fields(fs: Sequence[dict]) -> str:
    n = sum(f["n"] for f in fs)
    lines = [f"printed fields at the {n} work starts that are exactly right (normalized match):"]
    lines.append("  exact " + "  ".join(f"{k} {sum(f['ok_' + k] for f in fs) / max(n, 1):.3f}" for k in FIELDS + ("other", "group")))
    lines.append("  near  " + "  ".join(f"{k} {sum(f['near_' + k] for f in fs) / max(n, 1):.3f}" for k in FIELDS + ("other", "group"))
                 + "   (similarity >= 0.9: an OCR slip such as 'fiir' for 'für')")
    ev, evw = sum(f["ev_fields"] for f in fs), sum(f["ev_with"] for f in fs)
    pred, rev = sum(f["pred"] for f in fs), sum(f["review"] for f in fs)
    lines.append(f"  saved fields with evidence {evw}/{ev}; works marked for review {rev}/{pred} ({rev / max(pred, 1):.3f})")
    return "\n".join(lines)


def format_report(name: str, r: dict) -> str:
    T = r["total"]
    lines = [f"== {name}",
             f"work starts exact: precision {T['work_precision']:.3f} recall {T['work_recall']:.3f}   (tp {T['tp']}, truth {T['n_truth']}, pred {T['n_pred']})",
             f"work starts within 1 línea: precision {T['work_precision_pm1']:.3f} recall {T['work_recall_pm1']:.3f}",
             f"false splits {T['false_splits']}, missed works {T['missed']}",
             f"part starts (not at a work start): precision {T['part_precision']:.3f} recall {T['part_recall']:.3f}   (tp {T['part_tp']}, truth {T['part_truth']}, pred {T['part_pred']})",
             f"page kinds: 5-class accuracy {T['kind_accuracy']:.3f}, music-vs-not {T['music_accuracy']:.3f}",
             f"one-work Chopin files (test half, {len(r['one_work_counts']['prior'])}): exactly one work: no name prior {r['one_work']['no_prior']:.3f}, "
             f"with name prior {r['one_work']['prior']:.3f}",
             f"time {r['seconds']:.0f} s"]
    if r.get("fields"):
        lines.append(format_fields(r["fields"]))
    errs = sorted(r["errors"], key=lambda e: -abs(e["gap"]))[:10]
    lines.append("ten worst work-start errors (by distance of the score from its threshold):")
    for e in errs:
        lines.append(f"  {e['book']} {e['kind']} at page {e['pos'][0]} línea {e['pos'][1]} p={e['p']:.2f} | {e['text']!r} | {e['why']}")
    return "\n".join(lines)


# -------------------------------------------------------------------------------------------------------- signals cache


def cmd_signals(workers: int) -> None:
    import multiprocessing as mp

    from aitu_backend.skeleton.signals import book_signals

    SIGNALS.mkdir(parents=True, exist_ok=True)
    books = dev_books()  # never a blind book
    jobs = [(b["pdf"], b["pdf_id"], workers) for b in books]
    for pdf, pid, w in jobs:
        t = time.perf_counter()
        b = book_signals(pdf, workers=w, seg_dir=SEGMENTS / pid)
        (SIGNALS / f"{pid}.json").write_text(b.dumps())
        print(pid, round(time.perf_counter() - t, 1), "s", flush=True)

    def one(a):
        pdf, pid = a
        b = book_signals(pdf, workers=1, seg_dir=SEGMENTS / pid)
        (SIGNALS / f"{pid}.json").write_text(b.dumps())
        return pid

    t = time.perf_counter()
    with mp.get_context("fork").Pool(workers) as pool:
        for _ in pool.imap_unordered(one, [(f["pdf"], f["pdf_id"]) for f in onework_files()]):
            pass
    print("one-work files", round(time.perf_counter() - t, 1), "s")


# -------------------------------------------------------------------------------------------------------- score skeleton files (3.6)


def _skel_works(sk: dict) -> tuple[list[Pos], list[Pos]]:
    works = [_pos(w["start"]) for w in sk["works"]]
    wset = set(works)
    parts = [_pos(p["start"]) for w in sk["works"] for p in w.get("parts") or [] if _pos(p["start"]) not in wset]
    return works, parts


def _norm_field(f: str, v):
    from lab.skeleton.fieldseval import _norm, _norm_num, _norm_opus

    return _norm_opus(v) if f == "opus" else _norm_num(v) if f == "number" else _norm(v)


def parts_with_parent(sk: dict, truth: dict) -> dict:
    """Part starts that are not work starts: true, predicted, matched exactly (``part_tp_exact``), and matched with the right parent
    (the skeleton work that holds the part starts at the start of the true work that holds it)."""
    tset = {_pos(w["start"]) for w in truth["works"]}
    tparent = {_pos(p["start"]): _pos(w["start"]) for w in truth["works"] for p in w.get("parts") or [] if _pos(p["start"]) not in tset}
    wset = {_pos(w["start"]) for w in sk["works"]}
    pred = [(_pos(p["start"]), _pos(w["start"])) for w in sk["works"] for p in w.get("parts") or [] if _pos(p["start"]) not in wset]
    tp = [(q, par) for q, par in pred if q in tparent]
    return {"pp_true": len(tparent), "pp_pred": len(pred), "pp_tp": len(tp),
            "pp_tp_parent": sum(1 for q, par in tp if tparent[q] == par)}


def review_flags(sk: dict, truth: dict, bs: BookScore) -> dict:
    """How many of the errors are flagged for review: the false splits (a skeleton work that starts at no true start) whose work is
    flagged, and the missed true works whose containing skeleton work (the last one starting before it) is flagged."""
    byp = {_pos(w["start"]): w for w in sk["works"]}
    starts = sorted(byp)
    fs = sum(1 for p in bs.false_splits if byp[p].get("review"))
    miss = 0
    for t in bs.missed:
        cont = [p for p in starts if p <= t]
        miss += bool(cont and byp[cont[-1]].get("review"))
    return {"false_flagged": fs, "missed_flagged": miss}


def collapse_groups(works: Sequence[dict]) -> list[Pos]:
    """Sensitivity (rule 13 the other way): consecutive works that share the same non-empty ``group`` (normalized) are one work, which
    starts at the first of them; a work with no group stays alone. ``works``: dicts with ``start`` and ``group``, in book order."""
    from lab.skeleton.fieldseval import _norm

    out: list[Pos] = []
    last = None
    for w in sorted(works, key=lambda w: _pos(w["start"])):
        g = _norm(w.get("group"))
        if g is not None and g == last:
            continue
        out.append(_pos(w["start"]))
        last = g
    return out


def truth_group_spans(works: Sequence[dict]) -> list[tuple[Pos, Pos | None]]:
    """The runs of two or more consecutive works that share the same non-empty ``group`` (normalized): (first start, start of the next
    work after the run, or None at the end of the book)."""
    from lab.skeleton.fieldseval import _norm

    ws = sorted(works, key=lambda w: _pos(w["start"]))
    out, i = [], 0
    while i < len(ws):
        g = _norm(ws[i].get("group"))
        j = i + 1
        while g is not None and j < len(ws) and _norm(ws[j].get("group")) == g:
            j += 1
        if j - i >= 2:
            out.append((_pos(ws[i]["start"]), _pos(ws[j]["start"]) if j < len(ws) else None))
        i = j
    return out


def collapse_by_truth(sk_works: Sequence[dict], spans: Sequence[tuple[Pos, Pos | None]]) -> list[Pos]:
    """The skeleton's works collapsed by the TRUE group runs (the oracle: the group text of the skeleton, its OCR, no longer matters):
    the skeleton works that start inside one true run (from its start up to the next work after it) are one work, at the first of them.
    A skeleton work outside every run stays as it is (a false split inside an ungrouped work is still a false split)."""
    out: list[Pos] = []
    seen: set[int] = set()
    for pos in sorted(_pos(w["start"]) for w in sk_works):
        k = next((i for i, (a, b) in enumerate(spans) if a <= pos and (b is None or pos < b)), None)
        if k is not None:
            if k in seen:
                continue
            seen.add(k)
        out.append(pos)
    return out


def score_collapsed(sk: dict, truth: dict, oracle: bool = False) -> BookScore:
    """The work-start scores when the works that share a group collapse into one in the truth AND in the skeleton (each by its own
    groups; ``oracle``: the skeleton by the true runs, so that a wrong group text does not count). Parts and page kinds are not scored."""
    tw = collapse_groups(truth["works"])
    pw = collapse_by_truth(sk["works"], truth_group_spans(truth["works"])) if oracle else collapse_groups(sk["works"])
    s = BookScore(truth.get("pdf_id") or sk.get("pdf_id", ""), len(tw), len(pw))
    m0 = match_starts(pw, tw, 0)
    s.tp = len(m0)
    s.tp1 = len(match_starts(pw, tw, 1))
    ok_p, ok_t = {p for p, _ in m0}, {t for _, t in m0}
    s.false_splits = [p for p in pw if p not in ok_p]
    s.missed = [t for t in tw if t not in ok_t]
    return s


def macro(vals: Sequence[float]) -> float:
    return sum(vals) / len(vals) if vals else 1.0


def score_skeleton(sk: dict, truth: dict) -> dict:
    """One skeleton file (the JSON dict of ``Skeleton.save``) against its truth: the work-start scores of ``score_book``, the printed
    fields of the works that start exactly at a true start (normalized match as ``field_scores``), the evidence coverage (every saved
    printed field has an evidence entry with a box) and the review share. Plain dicts: no PDF."""
    from lab.skeleton.fieldseval import _norm

    pw, pp = _skel_works(sk)
    kinds = {int(k): v for k, v in sk.get("page_kinds", {}).items()}
    bs = score_book(truth.get("pdf_id") or sk.get("pdf_id", ""), pw, pp, kinds, truth)
    tw = {_pos(w["start"]): w for w in truth["works"]}
    out = {"book": bs, "n": 0, "pred": len(sk["works"]), "review": sum(1 for w in sk["works"] if w.get("review")),
           "ev_fields": 0, "ev_with": 0, "title_mismatch": [], "bad": [], "timing_s": sk.get("timing_s", {}), "e2e": 0}
    out.update(parts_with_parent(sk, truth))
    out.update(review_flags(sk, truth, bs))
    for f in FIELDS + ("other", "group"):
        out[f"ok_{f}"] = 0
    out["title_flagged"] = 0
    for w in sk["works"]:
        pr = w.get("printed") or {}
        ev = {e["field"] for e in w.get("evidence") or [] if e.get("box")}
        for f in FIELDS:  # every printed field saved, at any work (also a false split), needs evidence
            if pr.get(f):
                out["ev_fields"] += 1
                out["ev_with"] += f in ev
        if pr.get("other"):
            out["ev_fields"] += 1
            out["ev_with"] += "other" in ev
        if w.get("group"):
            out["ev_fields"] += 1
            out["ev_with"] += "group" in ev
        t = tw.get(_pos(w["start"]))
        if t is None:
            continue
        out["n"] += 1
        for f in FIELDS:
            tv, pv = t["printed"].get(f), pr.get(f)
            ok = _norm_field(f, tv) == _norm_field(f, pv)
            out[f"ok_{f}"] += ok
            if not ok:
                out["bad"].append((f, _pos(w["start"]), tv, pv))
                if f == "title":
                    out["title_mismatch"].append((_pos(w["start"]), tv, pv))
                    out["title_flagged"] += bool(w.get("review"))
        out["e2e"] += _norm_field("title", t["printed"].get("title")) == _norm_field("title", pr.get("title"))
        to = [_norm(o) for o in t["printed"].get("other") or []]
        po = [_norm(o) for o in pr.get("other") or []]
        out["ok_other"] += to == po
        ok = _norm(t.get("group")) == _norm(w.get("group"))
        out["ok_group"] += ok
        if not ok:
            out["bad"].append(("group", _pos(w["start"]), t.get("group"), w.get("group")))
    return out


def cmd_score(split: str, skel_dir: str) -> dict:
    books = all_books(split)
    d = Path(skel_dir)
    rows, scores = [], []
    for b in books:
        f = d / f"{b['pdf_id']}.skel.json"
        if not f.exists():
            print(f"missing {f}", file=sys.stderr)
            continue
        truth = load_truth(b["pdf_id"], split)
        r = score_skeleton(json.loads(f.read_text()), truth)
        rows.append(r)
        scores.append(r["book"])
    print(format_score(rows))
    print(format_extra(rows))
    print(format_field_table(rows))
    coll = []
    for b in books:
        f = d / f"{b['pdf_id']}.skel.json"
        if f.exists():
            coll.append(score_collapsed(json.loads(f.read_text()), load_truth(b["pdf_id"], split)))
    print(format_collapsed(coll))
    coll_o = [score_collapsed(json.loads((d / f"{b['pdf_id']}.skel.json").read_text()), load_truth(b["pdf_id"], split), oracle=True)
              for b in books if (d / f"{b['pdf_id']}.skel.json").exists()]
    print(format_collapsed(coll_o).replace("(truth and skeleton each by its own groups)", "(oracle: the skeleton collapsed by the TRUE group runs)"))
    return {"rows": rows, "total": total(scores), "collapsed": coll}


def _pr(tp: int, n_pred: int, n_truth: int) -> tuple[float, float]:
    return (tp / n_pred if n_pred else 1.0, tp / n_truth if n_truth else 1.0)


def format_extra(rows: Sequence[dict]) -> str:
    """Per book, pooled and the average across books: work starts, parts with the right parent, end-to-end works (start and title
    right, over all the true works), evidence coverage, review share and how many of the errors are flagged for review."""
    hdr = (f"{'book':46s} {'P':>6s} {'R':>6s} {'P+-1':>6s} {'R+-1':>6s} {'partP':>6s} {'partR':>6s} {'parentP':>7s} {'parentR':>7s} "
           f"{'e2e':>9s} {'ev':>9s} {'review':>8s} {'fs flag':>8s} {'miss flag':>9s} {'ttl flag':>8s}")
    lines = [hdr]
    per = []
    for r in rows:
        b = r["book"]
        p, rc = b.prf()
        p1, r1 = _pr(b.tp1, b.n_pred, b.n_truth)
        pp, pr_ = _pr(r["pp_tp"], r["pp_pred"], r["pp_true"])
        ppp, prr = _pr(r["pp_tp_parent"], r["pp_pred"], r["pp_true"])
        e2e = r["e2e"] / b.n_truth if b.n_truth else 1.0
        evr = r["ev_with"] / r["ev_fields"] if r["ev_fields"] else 1.0
        rev = r["review"] / r["pred"] if r["pred"] else 0.0
        per.append((p, rc, p1, r1, pp, pr_, ppp, prr, e2e, evr, rev))
        lines.append(f"{b.pdf_id[:46]:46s} {p:6.3f} {rc:6.3f} {p1:6.3f} {r1:6.3f} {pp:6.3f} {pr_:6.3f} {ppp:7.3f} {prr:7.3f} "
                     f"{r['e2e']:4d}/{b.n_truth:<4d} {r['ev_with']:4d}/{r['ev_fields']:<4d} {r['review']:3d}/{r['pred']:<4d} "
                     f"{r['false_flagged']:3d}/{len(b.false_splits):<4d} {r['missed_flagged']:4d}/{len(b.missed):<4d} "
                     f"{r['title_flagged']:3d}/{len(r['title_mismatch']):<4d}")
    # pooled
    T = total([r["book"] for r in rows])
    S = lambda k: sum(r[k] for r in rows)  # noqa: E731
    ppool, rpool = _pr(S("pp_tp"), S("pp_pred"), S("pp_true"))
    ppp, prr = _pr(S("pp_tp_parent"), S("pp_pred"), S("pp_true"))
    lines.append(f"{'POOLED':46s} {T['work_precision']:6.3f} {T['work_recall']:6.3f} {T['work_precision_pm1']:6.3f} {T['work_recall_pm1']:6.3f} "
                 f"{ppool:6.3f} {rpool:6.3f} {ppp:7.3f} {prr:7.3f} {S('e2e'):4d}/{T['n_truth']:<4d} {S('ev_with'):4d}/{S('ev_fields'):<4d} "
                 f"{S('review'):3d}/{S('pred'):<4d} {S('false_flagged'):3d}/{T['false_splits']:<4d} {S('missed_flagged'):4d}/{T['missed']:<4d} "
                 f"{S('title_flagged'):3d}/{sum(len(r['title_mismatch']) for r in rows):<4d}")
    m = [macro([x[i] for x in per]) for i in range(11)]
    lines.append(f"{'AVERAGE across books':46s} {m[0]:6.3f} {m[1]:6.3f} {m[2]:6.3f} {m[3]:6.3f} {m[4]:6.3f} {m[5]:6.3f} {m[6]:7.3f} {m[7]:7.3f} "
                 f"{m[8]:9.3f} {m[9]:9.3f} {m[10]:8.3f}")
    return "\n".join(lines)


def format_field_table(rows: Sequence[dict]) -> str:
    """The printed fields at the exactly found works: per book (ok/n), pooled, and the average of the per-book shares."""
    cols = FIELDS + ("other", "group")
    lines = [f"{'printed fields (normalized) at the exactly found works':46s} {'n':>4s} " + " ".join(f"{c:>9s}" for c in cols)]
    shares = {c: [] for c in cols}
    for r in rows:
        n = r["n"]
        for c in cols:
            shares[c].append(r[f"ok_{c}"] / n if n else 1.0)
        lines.append(f"{r['book'].pdf_id[:46]:46s} {n:4d} " + " ".join(f"{r['ok_' + c]:4d}/{n:<4d}" for c in cols))
    N = sum(r["n"] for r in rows)
    lines.append(f"{'POOLED':46s} {N:4d} " + " ".join(f"{sum(r['ok_' + c] for r in rows) / max(N, 1):9.3f}" for c in cols))
    lines.append(f"{'AVERAGE across books':46s} {'':4s} " + " ".join(f"{macro(shares[c]):9.3f}" for c in cols))
    return "\n".join(lines)


def format_collapsed(scores: Sequence[BookScore]) -> str:
    """The sensitivity variant: works that share a group (in the truth and in the skeleton) are one work each."""
    lines = ["sensitivity: works sharing a group collapsed into one (truth and skeleton each by its own groups)",
             f"{'book':46s} {'truth':>5s} {'pred':>5s} {'P':>6s} {'R':>6s} {'P+-1':>6s} {'R+-1':>6s} {'false':>5s} {'miss':>4s}"]
    per = []
    for b in scores:
        p, r = b.prf()
        p1, r1 = _pr(b.tp1, b.n_pred, b.n_truth)
        per.append((p, r, p1, r1))
        lines.append(f"{b.pdf_id[:46]:46s} {b.n_truth:5d} {b.n_pred:5d} {p:6.3f} {r:6.3f} {p1:6.3f} {r1:6.3f} {len(b.false_splits):5d} {len(b.missed):4d}")
    T = total(scores)
    lines.append(f"{'POOLED':46s} {T['n_truth']:5d} {T['n_pred']:5d} {T['work_precision']:6.3f} {T['work_recall']:6.3f} "
                 f"{T['work_precision_pm1']:6.3f} {T['work_recall_pm1']:6.3f} {T['false_splits']:5d} {T['missed']:4d}")
    m = [macro([x[i] for x in per]) for i in range(4)]
    lines.append(f"{'AVERAGE across books':46s} {'':5s} {'':5s} {m[0]:6.3f} {m[1]:6.3f} {m[2]:6.3f} {m[3]:6.3f}")
    return "\n".join(lines)


def format_score(rows: Sequence[dict]) -> str:
    hdr = (f"{'book':46s} {'truth':>5s} {'pred':>4s} {'P':>6s} {'R':>6s} {'P+-1':>6s} {'R+-1':>6s} {'false':>5s} {'miss':>4s} "
           f"{'partP':>6s} {'partR':>6s} {'title':>6s} {'ev':>7s} {'review':>7s} {'kinds':>6s} {'sec':>6s}")
    lines = [hdr]

    def line(name: str, rs: Sequence[dict]) -> str:
        T = total([r["book"] for r in rs])
        n = max(sum(r["n"] for r in rs), 1)
        ev, evw = sum(r["ev_fields"] for r in rs), sum(r["ev_with"] for r in rs)
        rev, pred = sum(r["review"] for r in rs), sum(r["pred"] for r in rs)
        sec = sum(r["timing_s"].get("total", 0.0) for r in rs)
        return (f"{name[:46]:46s} {T['n_truth']:5d} {T['n_pred']:4d} {T['work_precision']:6.3f} {T['work_recall']:6.3f} "
                f"{T['work_precision_pm1']:6.3f} {T['work_recall_pm1']:6.3f} {T['false_splits']:5d} {T['missed']:4d} "
                f"{T['part_precision']:6.3f} {T['part_recall']:6.3f} {sum(r['ok_title'] for r in rs) / n:6.3f} {evw:3d}/{ev:<3d} "
                f"{rev:3d}/{pred:<3d} {T['kind_accuracy']:6.3f} {sec:6.1f}")

    for r in rows:
        lines.append(line(r["book"].pdf_id, [r]))
    lines.append(line("ALL", rows))
    n = max(sum(r["n"] for r in rows), 1)
    lines.append(f"printed fields at the {n} exactly found works (normalized match): "
                 + "  ".join(f"{k} {sum(r['ok_' + k] for r in rows) / n:.3f}" for k in FIELDS + ("other", "group")))
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("signals")
    s.add_argument("--workers", type=int, default=8)
    s = sub.add_parser("lobo")
    s.add_argument("--split", default="dev", choices=["dev", "heldout"])
    s.add_argument("--text", action="store_true", help="layout + the perfect text of the truth stand-in")
    s.add_argument("--ocr", action="store_true", help="layout + the real OCR text (the cache of ocrcmp.endtoend cache)")
    s.add_argument("--no-onework", action="store_true")
    s.add_argument("--l2", type=float, default=3.0)
    s.add_argument("--pos-w", type=float, default=4.0)
    s.add_argument("--dec-l2", type=float, default=1.0)
    s.add_argument("--quiet", action="store_true", help="no per-book lines")
    s = sub.add_parser("train")
    s.add_argument("--out", required=True)
    s.add_argument("--text", action="store_true")
    s.add_argument("--ocr", action="store_true")
    s.add_argument("--dec-l2", type=float, default=1.0)
    s = sub.add_parser("score", help="score skeleton files (python -m aitu_backend.skeleton --out) against the truth")
    s.add_argument("--split", default="heldout", choices=["dev", "heldout", "blind"])
    s.add_argument("--skel-dir", required=True, help="folder of <pdf_id>.skel.json")
    s.add_argument("--json", help="also write the scores here")
    a = ap.parse_args(argv)
    if a.cmd == "score":
        r = cmd_score(a.split, a.skel_dir)
        if a.json:
            Path(a.json).write_text(json.dumps({"total": r["total"], "books": [
                {"pdf_id": x["book"].pdf_id, "false_splits": x["book"].false_splits, "missed": x["book"].missed,
                 "title_mismatch": x["title_mismatch"], "bad": x["bad"]} for x in r["rows"]]}, indent=1, default=list))
    elif a.cmd == "signals":
        cmd_signals(a.workers)
    elif a.cmd == "lobo":
        mode = "ocr" if a.ocr else bool(a.text)
        r = lobo(a.split, mode, not a.no_onework, a.l2, a.pos_w, verbose=not a.quiet, dec_l2=a.dec_l2)
        print(format_report(f"{a.split} leave-one-book-out, {'layout + real OCR' if a.ocr else 'layout + perfect text' if a.text else 'layout only'}", r))
    elif a.cmd == "train":
        ids = [b["pdf_id"] for b in dev_books()]
        from aitu_backend.skeleton.split import fit_model

        mode = "ocr" if a.ocr else bool(a.text)
        m = fit_model(make_train_books(ids, "dev", mode, onework_files()), with_text=bool(mode), dec_l2=a.dec_l2)
        m.info["trained_on"] = "dev books + all 217 one-work Chopin files" + (
            " (decoder: Tesseract strips and side labels, cached)" if a.ocr else " (decoder: TruthTextReader stand-in)" if a.text else "")
        m.save(a.out)
        print("saved", a.out, m.th, "low", m.low, "decoder rows", (m.dec.info if m.dec else None))


if __name__ == "__main__":
    main()
