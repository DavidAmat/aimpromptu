"""The splitter of 3.4 part 2 as it was frozen for 3.6 (two logistic regressions + context features + the multi-quiet guard), kept in the
lab as the baseline of task 3.7 and to measure step 1 (the label at the left of the staff given to that splitter as one more line of the
heading: ``side=True``). Not shipped. Uses ``aitu_backend.skeleton.context`` (State, advance, ctx_features, ctx_prior) and the
layout stage of ``split.py`` as they are."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from dataclasses import replace

from aitu_backend.skeleton.context import Head, head_of
from aitu_backend.skeleton.split import (LAYOUT_NAMES, LR, ONEWORK_LOGIT, SplitResult, Start, TrainBook, _best_f1_threshold, _build_rows,
                                         _fit_pair, _logit, _why, candidates_of, fit_layout, fit_lr, layout_features, page_kinds, read_sides,
                                         read_texts)
from aitu_backend.skeleton.words import TEXT_NAMES, text_features

# ---- the context of 3.4 part 2 (moved here from context.py: only this baseline uses it) -----------------------------------------------
@dataclass
class State:
    """What the starts before say about the work that is open (see the module text)."""

    form: str = "none"  # none, multi, coll, other
    opus: str | None = None
    cat: str | None = None  # the catalogue number of the last work
    num: int | None = None  # the number of the last work (printed number, else Roman numeral)
    roman: int | None = None  # the last Roman numeral inside this work
    var: int | None = None  # the last variation number inside this work (0: Thema)
    n_parts: int = 0


def _continues(st: State, h: Head) -> bool:
    """The candidate is the next piece of what is open: its number is the last number + 1 (same opus when both print one)."""
    if h.opus and st.opus and h.opus != st.opus:
        return False
    n = h.num if h.num is not None else h.roman
    return n is not None and st.num is not None and n == st.num + 1


CTX_NAMES = [
    "x_multi", "x_coll", "x_other",
    "x_multi_quiet", "x_multi_quiet_final", "x_multi_loud", "x_multi_rom", "x_multi_tmp", "x_multi_var",
    "x_coll_quiet", "x_coll_rom", "x_coll_ttl", "x_coll_num",
    "x_free_tmp", "x_multi_tmp_final", "x_free_tmp_final", "x_big_tmp", "x_big_tmp_multi",
    "x_seq_num", "x_seq_num_coll", "x_seq_rom_multi", "x_seq_rom_coll", "x_seq_rom_free", "x_seq_var", "x_rom1",
    "x_new_opus", "x_same_opus", "x_new_cat", "x_ded", "x_form_word",
]


def ctx_features(st: State, h: Head, final: bool) -> list[float]:
    """The context features of a candidate (``CTX_NAMES``), all 0 when nothing was read above it. *Quiet* is a heading with
    nothing that only a work start prints (no form or genre word, opus or catalogue number, dedication): in a multi-part work it
    is a movement, in a collection a piece number."""
    if h.empty:
        return [0.0] * len(CTX_NAMES)
    multi, coll = st.form == "multi", st.form == "coll"
    free = not multi
    rom, tmp, var, ttl, num = h.roman is not None, h.tempo_only, h.partlike, h.title_like, h.num is not None
    seq = _continues(st, h)
    seq_rom = h.roman is not None and st.roman is not None and h.roman == st.roman + 1
    seq_var = h.var is not None and st.var is not None and h.var == st.var + 1
    new_op = bool(h.opus) and h.opus != st.opus
    same_op = bool(h.opus) and h.opus == st.opus
    quiet = not h.loud
    f = [
        multi, coll, st.form == "other",
        multi and quiet, multi and quiet and final, multi and not quiet, multi and rom, multi and tmp, multi and var,
        coll and quiet, coll and rom, coll and ttl and not rom and not tmp, coll and num,
        free and tmp, multi and tmp and final, free and tmp and final, h.big_tempo, h.big_tempo and multi,
        seq, seq and coll, seq_rom and multi, seq_rom and coll, seq_rom and not multi and not coll, seq_var, h.roman == 1 or h.num == 1,
        new_op, same_op, bool(h.cat) and h.cat != st.cat, h.ded, h.multi or h.coll or h.section,
    ]
    assert len(f) == len(CTX_NAMES)
    return [float(v) for v in f]


MULTI_QUIET_PRIOR = -8.0  # logit added to "this línea starts a work" when a multi-part work is open and the heading is quiet


def ctx_prior(st: State, h: Head) -> tuple[float, float]:
    """The fixed prior (logit of the work score, of the part score) the open form gives, outside what is learned: with a
    multi-part work open, a heading that carries nothing a work start prints (a tempo word, a Roman numeral, a poem, noise) is a
    movement of it, not a work. Nothing read above the línea: no prior."""
    if h.empty or st.form != "multi" or h.loud:
        return 0.0, 0.0
    return MULTI_QUIET_PRIOR, 0.0


def advance(st: State, kind: str, h: Head) -> State:
    """The state after a start of ``kind`` ("work" or "part") whose heading is ``h``."""
    if kind == "part":
        n = replace(st, n_parts=st.n_parts + 1)
        if h.roman is not None:
            n.roman = h.roman
        if h.var is not None:
            n.var = h.var
        return n
    if h.empty:  # a start nothing was read above: what is open stays as it is, but its parts restart
        return replace(st, roman=None, var=None, n_parts=0)
    seq = _continues(st, h)
    new_opus = bool(h.opus) and h.opus != st.opus
    if h.multi:
        form = "multi"
    elif h.coll or h.section:
        form = "coll"
    elif seq:
        form = st.form
    elif new_opus or (st.form == "multi" and h.loud):  # a new opus ends the open form; so does a heading a movement does not print
        form = "other"
    else:
        form = st.form if st.form != "none" else "other"
    own = h.num if h.num is not None else h.roman
    return State(form, h.opus or (st.opus if form == st.form else None), h.cat or (st.cat if form == st.form else None), own,
                 h.roman, h.var, 0)


STAGE2_NAMES = list(TEXT_NAMES) + list(CTX_NAMES)


def _text_row(c, text: str) -> list[float]:
    t = text_features(text)
    final = float(c.ln.prev_bar == "final")
    double = float(c.ln.prev_bar in ("double", "repeat-end"))
    t[TEXT_NAMES.index("t_roman_x_final")] = t[TEXT_NAMES.index("t_roman_only")] * final
    t[TEXT_NAMES.index("t_roman_x_double")] = t[TEXT_NAMES.index("t_roman_only")] * double
    t[TEXT_NAMES.index("t_tempo_x_final")] = t[TEXT_NAMES.index("t_tempo_only")] * final
    return t


def _heads(cands, texts, lines):
    return [head_of(texts.get(c.pos, ""), lines.get(c.pos), c.ps.space, c.ps.width) for c in cands]


def _text_matrix(cands, texts, heads=None, kinds=None):
    T = np.array([_text_row(c, texts.get(c.pos, "")) + [0.0] * len(CTX_NAMES) for c in cands], dtype=float)
    T = T.reshape(len(cands), len(STAGE2_NAMES))
    P = np.zeros((len(cands), 2))
    if heads is not None and kinds is not None:
        st = State()
        n = len(TEXT_NAMES)
        for i, (c, h, k) in enumerate(zip(cands, heads, kinds)):
            T[i, n:] = ctx_features(st, h, c.ln.prev_bar == "final")
            P[i] = ctx_prior(st, h)
            if k:
                st = advance(st, k, h)
    return T, P


def _read(book, cands, reader, side: bool):
    texts, lines = read_texts(book, cands, reader)
    if side:
        sides = read_sides(cands, reader)
        from aitu_backend.skeleton.labels import parse_side

        for c in cands:
            s = parse_side(sides.get(c.pos, []))
            if s.kind in ("var", "thema", "roman", "finale") or (s.kind == "num" and s.dot):
                t = s.text
                texts[c.pos] = (texts[c.pos] + " / " + t) if texts.get(c.pos) else t
                lines.setdefault(c.pos, []).append({"text": t, "box": [s.x0, s.y0, s.x0 + 30, s.y0 + 10], "conf": max(s.conf, 0.6), "page": c.page})
    return texts, lines


@dataclass
class OldModel:
    layout: dict
    text: dict
    low: float
    th: dict


def fit_old(train, l2=3.0, pos_w=4.0, ow_w=0.5, l2_text=1.0, side=False) -> OldModel:
    lay, rows, oof = fit_layout(train, l2, pos_w, ow_w)
    n = len(train)
    keep = [~r.forced for r in rows]
    yw = [r.y_work for r in rows]
    yp = [r.y_part for r in rows]
    ow = [tb.onework for tb in train]
    gid = [tb.group if tb.group is not None else -1 - j for j, tb in enumerate(train)]
    XT, short, offs = [], [], []
    for j, (tb, r) in enumerate(zip(train, rows)):
        sl = (np.maximum(oof[j]["work"], oof[j]["part"]) >= lay.low) | r.forced
        texts, lines = _read(tb.book, [c for c, s_ in zip(r.cands, sl) if s_], tb.reader, side)
        kinds_true = [("work" if (i == 0 or c.pos in tb.works) else "part" if c.pos in tb.parts else None) for i, c in enumerate(r.cands)]
        T_, P_ = _text_matrix(r.cands, texts, _heads(r.cands, texts, lines), kinds_true)
        XT.append(T_)
        short.append(sl)
        offs.append({"work": _logit(oof[j]["work"]) + P_[:, 0], "part": _logit(oof[j]["part"]) + P_[:, 1]})
    kp = [k & s_ for k, s_ in zip(keep, short)]

    def fitp(idx):
        X = np.vstack([XT[j][kp[j]] for j in idx])
        w_y = np.concatenate([yw[j][kp[j]] for j in idx])
        w_sw = np.concatenate([np.where(yw[j][kp[j]] > 0, pos_w, ow_w if ow[j] else 1.0) for j in idx])
        w_off = np.concatenate([offs[j]["work"][kp[j]] for j in idx])
        out = {"work": fit_lr(X, w_y, w_sw, l2_text, offset=w_off)}
        sel = [kp[j] & ~(yw[j] > 0) for j in idx]
        pj = [j for j in idx if not ow[j]]
        Xp = np.vstack([XT[j][s_] for j, s_ in zip(idx, sel) if not ow[j]])
        p_y = np.concatenate([yp[j][s_] for j, s_ in zip(idx, sel) if not ow[j]])
        p_off = np.concatenate([offs[j]["part"][s_] for j, s_ in zip(idx, sel) if not ow[j]])
        out["part"] = fit_lr(Xp, p_y, np.where(p_y > 0, pos_w, 1.0), l2_text, offset=p_off)
        return out

    res = {}
    for g in sorted(set(gid)):
        tr = [j for j in range(n) if gid[j] != g] or list(range(n))
        m = fitp(tr)
        for hold in (j for j in range(n) if gid[j] == g):
            res[hold] = {k: v.prob(XT[hold], offs[hold][k]) for k, v in m.items()}
    final = fitp(list(range(n)))
    lab = [j for j in range(n) if not ow[j]]
    th = {}
    for k, y, use in (("work", yw, list(range(n))), ("part", yp, lab)):
        p = np.concatenate([res[j][k][kp[j]] for j in use])
        yy = np.concatenate([y[j][kp[j]] for j in use])
        th[k] = _best_f1_threshold(p, yy)
    return OldModel(lay.layout, final, lay.low, th)


def split_old(book, reader, model: OldModel, hint=None, side=False) -> SplitResult:
    kinds = page_kinds(book, reader)
    cands = candidates_of(book, kinds)
    if not cands:
        return SplitResult(kinds, [], None)
    XL = np.array([layout_features(c.ps, c.ln, c.idx) for c in cands], dtype=float)
    pw = model.layout["work"].prob(XL)
    pp = model.layout["part"].prob(XL)
    sl = np.maximum(pw, pp) >= model.low
    sl[0] = True
    short = [c for c, s_ in zip(cands, sl) if s_]
    texts, lines = _read(book, short, reader, side)
    heads = _heads(cands, texts, lines)
    TW = np.array([_text_row(c, texts.get(c.pos, "")) for c in cands], dtype=float).reshape(len(cands), len(TEXT_NAMES))
    lw0, lp0 = _logit(pw), _logit(pp)
    one = hint is not None and hint.one_work
    th = model.th
    starts, snaps = [], []
    st = State()
    scores = {}
    for i, c in enumerate(cands):
        h = heads[i]
        if not sl[i]:
            pw_i = pp_i = 0.0
        else:
            x = np.concatenate([TW[i], ctx_features(st, h, c.ln.prev_bar == "final")])[None, :]
            pr_w, pr_p = ctx_prior(st, h)
            pw_i = float(model.text["work"].prob(x, lw0[i] + pr_w + (ONEWORK_LOGIT if one else 0.0))[0])
            pp_i = float(model.text["part"].prob(x, lp0[i] + pr_p)[0])
        scores[c.pos] = (pw_i, pp_i)
        if i == 0:
            kind, p = "work", 1.0
        elif pw_i >= th["work"]:
            kind, p = "work", pw_i
        elif pp_i >= th["part"]:
            kind, p = "part", pp_i
        else:
            continue
        if starts and starts[-1].type == "work" == kind and starts[-1].pos[0] == c.page and starts[-1].pos[1] == c.linea - 1 and i != 0:
            if p <= starts[-1].p:
                continue
            starts.pop()
            st = snaps.pop()
        starts.append(Start(c.page, c.linea, kind, p, [], texts.get(c.pos, ""), [], lines.get(c.pos, []), st.form))
        snaps.append(st)
        st = advance(st, kind, h)
    return SplitResult(kinds, starts, cands[-1].pos, texts, scores, lines)
