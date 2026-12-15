"""Task 3.9 diagnostic (dev books only): the decoder's local probabilities along the chosen path at chosen positions.

    ... -m lab.skeleton.diag39 BOOK_SUBSTR [--pos 79,1 --pos 136,1] [--errors] [--feat]
"""
from __future__ import annotations

import argparse
import math
from dataclasses import replace

import numpy as np

from lab.skeleton import evaluate as ev
from lab.skeleton import lobo2


def trace(hold: str, positions=None, errors=True, feat=False, mode="dec"):
    from aitu_backend.skeleton import decoder as D
    from aitu_backend.skeleton.split import (build_items, candidates_of, evidence_of, layout_features, _logit, page_kinds)

    lobo2.KW.update(method="ml", dec_l2=1.0, passes=1, dec_pos_w=1.0)
    ids = [b["pdf_id"] for b in ev.dev_books() if ev.load_truth(b["pdf_id"], "dev") is not None]
    hold = [i for i in ids if hold in i][0]
    model = lobo2._fit(mode, [i for i in ids if i != hold], 10)
    t = ev.load_truth(hold, "dev")
    tb = lobo2._tbs()[hold]
    book, reader = tb.book, tb.reader
    kinds = page_kinds(book, reader)
    cands = candidates_of(book, kinds)
    XL = np.array([layout_features(c.ps, c.ln, c.idx) for c in cands], dtype=float)
    pw = model.layout["work"].prob(XL)
    pp = model.layout["part"].prob(XL)
    sl = np.maximum(pw, pp) >= model.low
    sl[0] = True
    short = [c for c, s in zip(cands, sl) if s]
    evs = evidence_of(book, short, reader)
    items = build_items(cands, evs, _logit(pw), _logit(pp), sl, None, False, None)
    dec = D.decode(items, model.dec)[0]
    tw, tp = ev._truth_sets(t)
    st = D.INIT_STATE
    w = model.dec
    out = []
    for it, lab in zip(items, dec.labels):
        if it.skipped_before and st.prev_start:
            st = replace(st, prev_start=False)
        pos = it.ev.pos
        gold = "work" if pos in tw else "part" if pos in tp else "none"
        want = (positions and pos in positions) or (errors and gold != lab)
        f = dict(it.ef)
        f.update(D.state_features(st, it.ev))
        sw, sp = D._dot(w.work, f), D._dot(w.part, f)
        z = 1 + math.exp(sw) + math.exp(sp)
        if want:
            print(f"{pos} pred={lab:5s} gold={gold:5s} P(work)={math.exp(sw)/z:.3f} P(part)={math.exp(sp)/z:.3f} P(none)={1/z:.3f} form={st.form} set={st.setf} roman={st.roman} parts={st.n_parts}  | {it.ev.text[:80]!r} side={it.ev.side.text!r}")
            if feat:
                for nm, ww in (("work", w.work), ("part", w.part)):
                    c = sorted(((ww.get(k, 0.0) * v, k, v) for k, v in f.items() if abs(ww.get(k, 0.0) * v) > 0.3), key=lambda x: -abs(x[0]))
                    print("    ", nm, " ".join(f"{k}={v:.1f}*{c0/v if v else 0:.1f}" for c0, k, v in c))
        st = D.advance_state(st, lab, it.ev)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("book")
    ap.add_argument("--pos", action="append", default=[])
    ap.add_argument("--no-errors", action="store_true")
    ap.add_argument("--feat", action="store_true")
    a = ap.parse_args()
    trace(a.book, {tuple(int(x) for x in p.split(",")) for p in a.pos}, not a.no_errors, a.feat)
