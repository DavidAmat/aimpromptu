"""How many líneas the splitter reads on each dev book, and what the OCR costs (task 3.3 numbers).

    cd aitu-backend && PYTHONPATH=ocr:src .venv/bin/python -m lab.skeleton.ocrcmp.shortlist [--s-strip 0.3] [--s-box 0.012]

Leave-one-book-out layout model (``evaluate.make_train_books`` + ``fit_model(with_text=False)``): the shortlist of a held-out book is
the líneas whose layout score (work or part) is at least the model's ``low`` (keeps 99 % of the true starts of the other books),
plus the first música línea. Prints per book: pages, música líneas, líneas read, share, boxes read (``boxes_to_read``), strips, and
the OCR seconds at the given seconds per strip / per box, divided by ``--workers``.
"""
from __future__ import annotations

import argparse

import numpy as np

from lab.skeleton import evaluate as ev
from aitu_backend.skeleton.split import candidates_of, fit_model, layout_features, page_kinds


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--s-strip", type=float, default=0.3, help="seconds to read one strip (one thread)")
    ap.add_argument("--s-box", type=float, default=0.012, help="seconds to read one box (one thread)")
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    ids = [b["pdf_id"] for b in ev.dev_books()]
    ow_train, _ = ev.onework_split()
    tot = {"pages": 0, "cands": 0, "read": 0, "boxes": 0}
    print(f"{'book':40s} {'pages':>5s} {'lineas':>6s} {'read':>5s} {'share':>6s} {'true':>5s} {'boxes':>6s} | s strips  s boxes ({a.workers} workers)")
    for hold in ids:
        tbs = ev.make_train_books([i for i in ids if i != hold], "dev", False, ow_train)
        model = fit_model(tbs, with_text=False)
        sig = ev.load_signals(hold)
        kinds = page_kinds(sig, None)
        cands = candidates_of(sig, kinds)
        X = np.array([layout_features(c.ps, c.ln, c.idx) for c in cands], dtype=float)
        sc = np.maximum(model.layout["work"].prob(X), model.layout["part"].prob(X))
        sl = sc >= model.low
        sl[0] = True
        t = ev.load_truth(hold, "dev")
        works, parts = ev._truth_sets(t)
        truth = works | parts
        read = [c for c, s in zip(cands, sl) if s]
        got = sum(1 for c in read if c.pos in truth)
        nb = sum(len(c.boxes_to_read()) for c in read)
        tot["pages"] += sig.n_pages; tot["cands"] += len(cands); tot["read"] += len(read); tot["boxes"] += nb
        print(f"{hold[:40]:40s} {sig.n_pages:5d} {len(cands):6d} {len(read):5d} {100 * len(read) / len(cands):5.0f}% {got:3d}/{len(truth):<3d} {nb:6d} |"
              f" {len(read) * a.s_strip / a.workers:7.1f}  {nb * a.s_box / a.workers:7.1f}", flush=True)
    print(f"{'total':40s} {tot['pages']:5d} {tot['cands']:6d} {tot['read']:5d} {100 * tot['read'] / tot['cands']:5.0f}%       {tot['boxes']:6d}")


if __name__ == "__main__":
    main()
