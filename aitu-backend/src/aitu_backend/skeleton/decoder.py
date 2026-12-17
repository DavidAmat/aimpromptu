"""The whole-book decoder of the splitter (implementation 09, phase 3, task 3.7).

The layout shortlist and the local scores stay as *evidence*; the label of every candidate línea (``none``, ``work`` start, ``part``
start) is decided for the whole book at once. A candidate is scored by a log-linear model on

* the evidence of the línea alone: the layout scores, the heading above it (``labels.Info``), the label at the left of its first
  staff (``labels.Side``: "Var. XVIII.", "TEMA.", "II.", a piece number) and, when given, the printed table of contents;
* the state of the book so far (``DState``): the form of the open work (movements / a collection / one piece), the numbering at each
  level (item number, Roman numeral, variation number, catalogue number, opus), the typography of the last work heading and of the
  last part heading.

The states are advanced by the labels, so the best labelling of the whole book is searched by a beam: a later heading (the next
variation, the next numbered piece) supports the labelling that makes it a continuation, and settles an earlier ambiguity. Every
rule is a soft weight learned from the dev books (a margin-averaged structured perceptron, ``fit_decoder``): nothing here is a
constant one heading cannot outweigh. A Trio, a Coda or a Minore inside a piece is no start, as the truth rule 8 says.

``decode`` returns the labels; ``split.split_book`` turns them into starts, and ``assemble`` into the skeleton file.
"""

from __future__ import annotations

import difflib
import math
import random
from dataclasses import dataclass, field, replace
from typing import Mapping, Sequence

from aitu_backend.skeleton.labels import Info, Side, parse_info, parse_side, typo_sim
from aitu_backend.skeleton.words import norm_text

__all__ = ["ContentsEntry", "CandEv", "DState", "DecoderWeights", "decode", "fit_decoder", "ev_features", "Decoded", "layout_cues",
           "contents_features", "INIT_STATE", "advance_state", "LABELS"]

LABELS = ("none", "work", "part")
BEAM = 12
MARGIN = 1.0  # structured margin of the training: a wrong label costs this much in the search
LAYOUT_SCALE = 4.0
NEAR_CERTAIN = 0.98  # a label this probable on the evidence of its own línea and the path before it is the only one the search keeps
SET_L2_SCALE = 0.1  # the L2 of the set features (the names of SET_PRIOR) against the others: the data hold few sets
# Truth rule 16 as a prior (the centre the L2 of the fit pulls the set features to, instead of zero; the data move the weights from
# it). Logits against "no start". Inside an open set (a work whose pieces the print numbers only with Roman numerals) a candidate is a
# piece (part) unless the print says it is a new item: an Arabic item number or a number with its own opus, a new collective
# heading, or a title printed as the start of a work.
SET_PRIOR = {
    "work": {"set_open": -2.5, "set_item": 3.0, "set_newhead": 3.0, "set_seq_roman": -2.0, "set_bigtempo": 2.0, "set_new_opus": 2.0, "set_caps": 1.5, "set_same_title": -1.5},
    "part": {"set_open": 2.5, "set_item": -2.0, "set_newhead": -2.0, "set_seq_roman": 2.0, "set_bigtempo": -1.0, "set_new_opus": -1.0, "set_caps": -1.0, "set_same_title": 1.5},
}


# --------------------------------------------------------------------------------------------------------------------
# the contents page hook


@dataclass(frozen=True)
class ContentsEntry:
    """An entry of the printed table of contents that nominates a PDF page where a work starts: ``conf`` 0-1, the printed title."""

    page: int
    conf: float = 1.0
    title: str = ""
    linea: int | None = None


def entry_page(e) -> int | None:
    """The PDF page an entry of the contents nominates: ``ContentsEntry.page`` here, ``pdf_page`` of ``contents.ContentsEntry`` (the
    reader of the printed table of contents; an entry that did not map to a page nominates none)."""
    p = getattr(e, "pdf_page", None) if hasattr(e, "pdf_page") else getattr(e, "page", None)
    return int(p) if p is not None else None


def contents_pages(entries) -> set[int]:
    return {p for p in (entry_page(e) for e in entries or []) if p is not None}


def contents_features(cand_page: int, cand_idx: int, text: str, entries) -> dict[str, float]:
    """What the contents say about a candidate: an entry on its page (the first línea of the page gets the page's entry; a línea
    whose strip is like the printed title gets the title's), and how alike the title and the strip are. ``entries``: a list of
    ``ContentsEntry`` (here) or of ``contents.ContentsEntry`` (``pdf_page``, ``conf``, ``title``, ``level``); None or empty: no features."""
    if not entries:
        return {}
    here = [e for e in entries if entry_page(e) == cand_page]
    if not here:
        return {"ct_none_on_page": 0.0}
    e = max(here, key=lambda x: x.conf)
    sim = 0.0
    if e.title and text:
        a, b = _plain(e.title), _plain(text)
        sim = max(difflib.SequenceMatcher(None, a, b).ratio(), 1.0 if a and a in b else 0.0)
    f = {"ct_page": e.conf, "ct_sim": sim * e.conf}
    if getattr(e, "level", 0):
        f["ct_sub"] = e.conf  # an indented entry (a piece under a header, a movement)
    linea = getattr(e, "linea", None)
    if linea is not None:
        f["ct_linea"] = e.conf * (cand_idx + 1 == linea)
    else:
        f["ct_first"] = e.conf * (cand_idx == 0)
    return f


def _plain(s: str) -> str:
    import unicodedata

    t = unicodedata.normalize("NFKD", s.lower())
    return " ".join("".join(c for c in t if c.isalnum() or c == " ").split())


# --------------------------------------------------------------------------------------------------------------------
# the evidence of a candidate


@dataclass
class CandEv:
    """A shortlisted candidate: where it is, what was read, and the parsed print. Independent of any weights."""

    pos: tuple[int, int]
    idx: int  # index in the book's list of candidates
    first_on_page: bool = False
    cue: dict[str, float] = field(default_factory=dict)  # layout cues
    text: str = ""
    lines: list[dict] = field(default_factory=list)
    side_lines: list[dict] = field(default_factory=list)
    info: Info = field(default_factory=Info)
    side: Side = field(default_factory=Side)
    lw: float = 0.0  # the layout logits of the candidate (set by ``split.build_items``)
    lp: float = 0.0


def layout_cues(ln, ps) -> dict[str, float]:
    """The raw layout cues of a línea (the rest of the layout is in the two layout scores)."""
    bar = ln.prev_bar
    boxes = [t for t in ln.text if not t.recurring]
    gap = [t for t in boxes if t.region == "gap"]
    f = {}
    if bar == "final":
        f["L_final"] = 1.0
    elif bar in ("double", "repeat-end") or (bool(bar) and bar.startswith("repeat")):
        f["L_double"] = 1.0
    if ln.first_on_page:
        f["L_first"] = 1.0
    if (ln.indent_book_ss or 0.0) > 2.5:
        f["L_indent"] = 1.0
    if ln.time_sig:
        f["L_time"] = 1.0
    if ln.key_changed:
        f["L_key"] = 1.0
    if gap:
        f["L_gapbox"] = 1.0
    if any((t.h_ss or 0.0) >= 1.6 for t in gap):
        f["L_gapbig"] = 1.0
    if ln.pages_between:
        f["L_pages"] = 1.0
    if ln.prev_open:
        f["L_open"] = 1.0
    if any(t.region == "side" for t in boxes):
        f["L_sidebox"] = 1.0
    return f


def build_cand_ev(c, text: str, lines: list[dict], side_lines: list[dict]) -> CandEv:
    """The evidence of one candidate (a ``split.Cand``) from its strip text and lines and the lines read at the left of its staff."""
    info = parse_info(text, lines, c.ps.space or None, c.ps.width or None) if text else Info()
    return CandEv((c.page, c.linea), -1, bool(c.ln.first_on_page), layout_cues(c.ln, c.ps), text, lines, side_lines, info,
                  parse_side(side_lines))


# --------------------------------------------------------------------------------------------------------------------
# the state


@dataclass(frozen=True)
class DState:
    """What the starts so far say about the work that is open (hashable: equal states are merged in the search)."""

    form: str = "none"  # none, other, multi (movements, variations), coll (a collection of pieces)
    opus: str | None = None
    cat: str | None = None
    num: int | None = None  # the item number of the last work
    roman: int | None = None  # the last Roman numeral inside the open work
    var: int | None = None  # the last variation number inside the open work (0: the theme)
    n_parts: int = 0  # parts since the work started (0, 1, 2: two or more)
    n_items: int = 0  # works in the open collection (0-3)
    sig_w: tuple | None = None  # typography of the last work heading
    sig_p: tuple | None = None  # typography of the last part heading
    prev_start: bool = False  # the candidate before was a start (the next línea on the same page)
    lead_w: bool = False  # the last work heading was numbered ("2. Andante in C")
    cat_w: bool = False  # the last work heading carried a catalogue number
    fmt_w: tuple = (False, False, False, False, False)  # the form of the last work heading (see ``labels.Info.fmt``)
    set_key: str = ""  # the title of the open set (letters only): a piece that repeats it in its own heading is still a piece
    setf: bool = False  # the open work is a SET of pieces the print numbers only with Roman numerals (truth rule 16): its pieces are parts


INIT_STATE = DState()


def _title_key(ev: CandEv) -> str:
    """The main title line of a heading, letters only and lower case ("Liebesträume" -> "liebestraume"): what a set prints again on every piece."""
    t = ev.info.title or (ev.info.head.text.split(" / ")[0] if not ev.info.empty else "")
    import unicodedata

    t = unicodedata.normalize("NFKD", t.lower()).encode("ascii", "ignore").decode()
    return "".join(c for c in t if c.isalpha())[:24]


def _same_title(a: str, b: str) -> bool:
    if len(a) < 5 or len(b) < 5:
        return False
    return a == b or a in b or b in a or difflib.SequenceMatcher(None, a, b).ratio() >= 0.8


def _item_of(ev: CandEv) -> int | None:
    """The number a start carries as an item: the number before its title, a printed number, the number beside the staff."""
    i = ev.info
    if i.item is not None:
        return i.item
    s = ev.side
    if s.kind == "num" and s.dot:
        return s.value
    return None


def _roman_of(ev: CandEv) -> int | None:
    h = ev.info.raw
    if h.roman is not None:
        return h.roman
    s = ev.side
    if s.kind == "roman":
        return s.value
    return None


def _var_of(ev: CandEv) -> int | None:
    s = ev.side
    if s.kind in ("var", "thema"):
        return s.value
    return ev.info.raw.var


def advance_state(st: DState, label: str, ev: CandEv | None) -> DState:
    """The state after a candidate with ``label`` (work, part, none). ``ev`` None: nothing was read there."""
    if label == "none" or ev is None:
        return replace(st, prev_start=False) if st.prev_start else st
    i = ev.info
    h = i.head
    if label == "part":
        n = replace(st, n_parts=min(st.n_parts + 1, 2), prev_start=True)
        r, v = _roman_of(ev), _var_of(ev)
        if r is not None:
            n = replace(n, roman=r)
        if v is not None:
            n = replace(n, var=v)
            if n.form != "multi":
                n = replace(n, form="multi")  # Var. N labels: the work that is open is a set of variations
        return n
    # a work start
    if h.empty and ev.side.empty:
        return replace(st, roman=None, var=None, n_parts=0, prev_start=True)
    item = _item_of(ev)
    new_opus = bool(i.opus) and i.opus != st.opus
    if h.multi or ev.side.kind in ("thema", "var"):
        form = "multi"
    elif h.coll or h.section or i.counted:
        form = "coll"
    elif st.form == "coll" and not new_opus and (item is not None and st.num is not None and item == st.num + 1):
        form = "coll"
    elif new_opus:
        form = "other"
    else:
        form = st.form if st.form in ("coll",) and not i.cat2 else "other"
    same_form_run = form == st.form and form == "coll"
    var0 = _var_of(ev)
    # a collective heading whose first piece is numbered with a Roman numeral (or has no number of its own) opens a set: its pieces are
    # told apart by Roman numerals alone (rule 16); a collective heading whose first piece prints an Arabic number or an opus number
    # ("Préludes Op. 28 No. 1") is a collection of works
    setf = form == "coll" and (h.coll or i.counted) and not h.section and (_roman_of(ev) is not None or item is None)
    return DState(
        form,
        i.opus or (st.opus if same_form_run else None),
        i.cat2 or (st.cat if same_form_run else None),
        item,
        None if _roman_of(ev) is None or form != "coll" else _roman_of(ev),
        var0 if (var0 is not None and (ev.side.kind in ("thema", "var") or i.raw.var == 0)) else None,
        0,
        min(st.n_items + 1, 3) if same_form_run else (1 if form == "coll" else 0),
        i.sig if i.sig is not None else st.sig_w,
        None,
        True,
        i.lead is not None,
        bool(i.cat2),
        i.fmt if sum(i.fmt) >= 1 else st.fmt_w,
        _title_key(ev) if setf else "",
        setf,
    )


# --------------------------------------------------------------------------------------------------------------------
# features: evidence (alone) and state (with the evidence)


def _clip(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def ev_features(ev: CandEv, lw: float, lp: float, hint_one: bool = False, contents: Sequence[ContentsEntry] | None = None) -> dict[str, float]:
    """The features of a candidate that do not depend on the state. ``lw``, ``lp``: the layout logits (work, part)."""
    f: dict[str, float] = {"bias": 1.0, "lw": _clip(lw, -6, 6) / LAYOUT_SCALE, "lp": _clip(lp, -6, 6) / LAYOUT_SCALE}
    f.update(ev.cue)
    i, h, s = ev.info, ev.info.head, ev.side
    if hint_one:
        f["hint_one"] = 1.0
    if contents:
        f.update(contents_features(ev.pos[0], 0 if ev.first_on_page else 1, ev.text, contents))
    r = i.raw
    if not i.raw_empty:
        f["t_raw"] = 1.0
        for name, v in (("tempo", r.tempo_only), ("partlike", r.partlike), ("bigtempo", r.big_tempo), ("roman", r.roman is not None),
                        ("num", r.num is not None)):
            if v:
                f["t_" + name] = 1.0
        if r.roman is not None:
            f["x_roman_final"] = float("L_final" in ev.cue)
            f["x_roman_double"] = float("L_double" in ev.cue)
        if r.tempo_only:
            f["x_tempo_final"] = float("L_final" in ev.cue)
    if i.trio:
        f["t_trio"] = 1.0
        f["x_trio_bar"] = float("L_final" in ev.cue or "L_double" in ev.cue)
    if not i.empty:
        f["t_has"] = 1.0
        loud = h.loud or i.counted or bool(i.cat2) or (i.in_key and i.lead is not None)
        for name, v in (("multi", h.multi), ("coll", h.coll), ("section", h.section), ("counted", i.counted), ("genre1", h.genre1),
                        ("opus", bool(i.opus)), ("cat", bool(i.cat2)), ("ded", h.ded), ("caps", h.caps),
                        ("title", h.title_like and not h.tempo_only), ("lead", i.lead is not None),
                        ("inkey", i.in_key), ("date", i.date), ("hard", i.hard), ("genre_only", h.genre1 and not i.hard),
                        ("lines2", i.n_lines >= 2), ("lines4", i.n_lines >= 4), ("bigline", i.title_h >= 2.4),
                        ("loud", loud), ("quiet", not loud), ("varword", i.variation_word)):
            if v:
                f["t_" + name] = 1.0
        if i.lead is not None and h.title_like:
            f["t_numtitle"] = 1.0  # "2. Andante in C"
        if i.lead is not None and i.cat2:
            f["t_numcat"] = 1.0  # "2. Andante in C / D 29": the numbered catalogue heading
        if h.roman is not None and h.title_like:
            f["t_romtitle"] = 1.0  # "II. Adagio"
        if h.title_like and "L_gapbig" in ev.cue:
            f["x_title_gap"] = 1.0
    # the label of a variation, a theme, a numeral: the same feature wherever it is printed (above the staff or at its left)
    var, rom = _var_of(ev), _roman_of(ev)
    if var is not None:
        f["v_thema" if var == 0 else "v_var"] = 1.0
    if s.kind == "finale" or (r.partlike and var is None):
        f["v_finale"] = 1.0
    if s.kind == "roman":
        f["v_roman_side"] = 1.0
    if not s.empty:
        f["s_any"] = 1.0
        f["s_" + s.kind] = 1.0  # (where it is printed: only a little weight is expected to differ)
        if s.kind == "num" and not s.dot:
            f["s_bare"] = 1.0
        if s.kind == "num" and s.value is not None and s.value > 60:
            f["s_bignum"] = 1.0
        if s.kind in ("var", "thema") and not i.empty and (h.title_like or i.cat2 or h.multi):
            f["v_label_and_title"] = 1.0  # a work heading above and a variation label beside the staff: a work and its theme at once
    return f


def state_features(st: DState, ev: CandEv) -> dict[str, float]:
    """The features of a candidate that depend on the state before it. The ones that depend on the form of the open work are
    emitted for its form; a set of Roman-numeral pieces (rule 16: one work whose pieces are parts) emits them for ``set`` and for
    ``multi`` too: it behaves as a work with movements unless the data say otherwise (a set-specific weight is only a correction)."""
    forms = ("set", "multi") if st.setf else (st.form,)
    f: dict[str, float] = {"f_" + st.form: 1.0}
    if st.setf:
        f["f_set"] = 1.0
        f["f_multi"] = 1.0
        f["set_open"] = 1.0
        if st.n_parts:
            f["set_parts"] = 1.0
    i, h, s, r = ev.info, ev.info.head, ev.side, ev.info.raw
    if st.prev_start:
        f["adj"] = 1.0
    if st.n_parts:
        f["parts_%d" % st.n_parts] = 1.0
    quiet = not (h.loud or i.counted or i.cat2)
    has = not i.empty
    item, rom, var = _item_of(ev), _roman_of(ev), _var_of(ev)

    def put(name: str, v: float) -> None:
        for fm in forms:
            f[f"{fm}_{name}"] = v

    # what the layout says depends on the form that is open: a movement of a sonata starts after a final bar, with a new key and a
    # time signature, as a work does; in an open multi-movement work these cues are no evidence of a new work
    for k in ev.cue:
        put(k, 1.0)
    put("lw", _clip(ev.lw, -6, 6) / LAYOUT_SCALE)
    put("lp", _clip(ev.lp, -6, 6) / LAYOUT_SCALE)
    if item is not None:
        put("item", 1.0)
    if not has:
        put("nohead", 1.0)  # nothing printed above the staff that is a heading (a movement; a work always prints something)
        if not i.raw_empty and r.tempo_only:
            put("nohead_tempo", 1.0)
    if has:
        put("quiet", float(quiet))
        put("loud", float(not quiet))
        put("hard", float(i.hard))
        put("genre_only", float(h.genre1 and not i.hard))
        put("title", float(h.title_like and not h.tempo_only and h.roman is None))
        put("numtitle", float(i.lead is not None and h.title_like))
        put("cat", float(bool(i.cat2)))
    if i.trio:
        put("trio", 1.0)
    if not i.raw_empty:
        put("tempo", float(r.tempo_only))
        put("roman", float(r.roman is not None))
        put("partlike", float(r.partlike))
        put("bigtempo", float(r.big_tempo))
    put("bar", float(bool(ev.cue.get("L_final"))))
    # numbering at each level
    if item is not None and st.num is not None:
        if item == st.num + 1:
            f["seq_item"] = 1.0
            put("seq_item", 1.0)
        elif item == 1:
            f["restart_item"] = 1.0
        elif item > st.num:
            f["jump_item"] = 1.0
        else:
            f["back_item"] = 1.0
    elif item is not None:
        f["first_item"] = 1.0
        put("first_item", 1.0)
    if rom is not None:
        if st.roman is not None and rom == st.roman + 1:
            f["seq_roman"] = 1.0
            put("seq_roman", 1.0)
        elif rom == 1 and st.roman is None:
            f["first_roman"] = 1.0
            put("first_roman", 1.0)
        elif rom == 1:
            f["restart_roman"] = 1.0
        elif st.roman is not None and rom <= st.roman:
            f["back_roman"] = 1.0
        elif st.roman is None and rom == 2 and st.n_parts == 0:
            f["second_roman"] = 1.0
    if var is not None:
        if st.var is not None and var == st.var + 1:
            f["seq_var"] = 1.0
        elif st.var is not None and var == 0:
            f["restart_var"] = 1.0
        elif st.var is None and var == 0:
            f["first_var"] = 1.0
        elif st.var is None:
            f["orphan_var"] = 1.0
        elif var <= st.var:
            f["back_var"] = 1.0
        else:
            f["jump_var"] = 1.0
    if st.var is not None:
        f["var_open"] = 1.0
        if var is None and has and quiet:
            f["var_open_unlabeled"] = 1.0
    # opus and catalogue
    if i.opus:
        f["new_opus" if i.opus != st.opus else "same_opus"] = 1.0
    if i.cat2:
        f["new_cat" if i.cat2 != st.cat else "same_cat"] = 1.0
        if st.cat_w:
            f["cat_after_cat"] = float(i.cat2 != st.cat)
    # a new collection or set heading (a plural genre, a count) ends the set that is open; the set's own title printed again on a piece
    # (Liebesträume on each Notturno) does not
    if st.setf:
        same = _same_title(st.set_key, _title_key(ev))
        if same:
            f["set_same_title"] = 1.0
        if (h.coll or i.counted or h.section) and not same:
            f["set_newhead"] = 1.0
        if i.opus and i.opus != st.opus:
            f["set_new_opus"] = 1.0
        if h.caps and not same:
            f["set_caps"] = 1.0
    # typography of the headings
    sw, sp = typo_sim(i.sig, st.sig_w), typo_sim(i.sig, st.sig_p)
    if i.sig is not None:
        f["typo_work"] = sw
        f["typo_part"] = sp
        if st.sig_w is not None and sw >= 0.99:
            f["typo_work_same"] = 1.0
            if i.lead is not None and st.lead_w:
                f["typo_work_numbered"] = 1.0
        if st.sig_p is not None and sp >= 0.99:
            f["typo_part_same"] = 1.0
    if i.lead is not None and st.lead_w:
        f["lead_after_lead"] = 1.0
    if has and sum(st.fmt_w) >= 1:  # the print of the work headings so far (an item number, a catalogue number, an opus) missing from this one
        for j, nm in ((0, "lead"), (1, "cat"), (4, "opus")):
            if st.fmt_w[j] and not i.fmt[j]:
                f["lacks_" + nm] = 1.0
            elif i.fmt[j] and not st.fmt_w[j]:
                f["extra_" + nm] = 1.0
    if sum(i.fmt) >= 2:
        if i.fmt == st.fmt_w:
            f["fmt_same_work"] = 1.0  # the print of a numbered catalogue heading repeats: "N. Title in Key / D nnn / date"
        elif sum(a and b for a, b in zip(i.fmt, st.fmt_w)) >= 2:
            f["fmt_like_work"] = 1.0
    return f


# --------------------------------------------------------------------------------------------------------------------
# weights


@dataclass
class DecoderWeights:
    """One weight vector per label (work, part): name -> weight."""

    work: dict[str, float] = field(default_factory=dict)
    part: dict[str, float] = field(default_factory=dict)
    info: dict = field(default_factory=dict)

    def to_json(self) -> dict:
        r = lambda d: {k: round(v, 5) for k, v in sorted(d.items()) if abs(v) > 1e-6}
        return {"work": r(self.work), "part": r(self.part), "info": self.info}

    @classmethod
    def from_json(cls, d: dict) -> "DecoderWeights":
        return cls(dict(d["work"]), dict(d["part"]), dict(d.get("info", {})))

    @classmethod
    def initial(cls) -> "DecoderWeights":
        """The layout scores count 1 as they come (the model starts from the layout stage's opinion)."""
        return cls({"lw": 1.0 * LAYOUT_SCALE / 2.0, "bias": -1.0}, {"lp": 1.0 * LAYOUT_SCALE / 2.0, "bias": -2.0})


def _dot(w: Mapping[str, float], f: Mapping[str, float]) -> float:
    g = w.get
    return sum(g(k, 0.0) * v for k, v in f.items())


# --------------------------------------------------------------------------------------------------------------------
# the search


@dataclass
class Node:
    label: str
    parent: "Node | None"
    i: int  # index in the items
    p: float = 1.0  # the probability the model gave this label there (local, given the state of this path)


@dataclass
class Hyp:
    score: float
    state: DState
    node: "Node | None"
    gold: bool = False
    n: int = 0


@dataclass
class Item:
    """One shortlisted candidate of a book: the evidence and its state-independent features and scores."""

    ev: CandEv
    ef: dict[str, float]
    forced: bool = False  # the first música línea of the book: a work start
    gold: str = "none"  # the true label (training)
    skipped_before: bool = False  # candidates that were not read lie between the previous item and this one


@dataclass
class Decoded:
    labels: list[str]  # per item
    margins: list[float]  # per item: how much the best labelling beats the best one that labels the item differently
    score: float
    local: list[float] = field(default_factory=list)  # per item: the probability the model gave its label there (given the path before it)


def _chain(node: "Node | None", n: int) -> list[str]:
    out = ["none"] * n
    while node is not None:
        out[node.i] = node.label
        node = node.parent
    return out


def _allowed(it: Item) -> tuple[str, ...]:
    return ("work",) if it.forced else LABELS


def decode(items: Sequence[Item], w: DecoderWeights, beam: int = BEAM, gold: Sequence[str] | None = None, margin: float = 0.0,
           early: bool = False):
    """The best labelling of ``items`` (in book order). With ``gold`` and ``margin`` (training) the search is loss-augmented: a label
    other than the gold one gains ``margin``; with ``early`` it returns ``(None, i)`` as soon as the gold prefix drops out of the beam
    (early update) with the best hypothesis then. Returns a ``Decoded`` (or the pair for an early stop)."""
    n = len(items)
    norm = bool(w.info.get("norm"))
    es = [(_dot(w.work, it.ef), _dot(w.part, it.ef)) for it in items]
    hyps = [Hyp(0.0, INIT_STATE, None, True)]
    for i, it in enumerate(items):
        if it.skipped_before:
            for h in hyps:
                if h.state.prev_start:
                    h.state = replace(h.state, prev_start=False)
        new: dict[DState, Hyp] = {}
        ew, ep = es[i]
        for h in hyps:
            sf = state_features(h.state, it.ev)
            sw, sp = ew + _dot(w.work, sf), ep + _dot(w.part, sf)
            lz = math.log1p(math.exp(sw) + math.exp(sp)) if norm and not it.forced else 0.0  # log-softmax: none has the score 0
            labs = _allowed(it)
            if norm and not it.forced and gold is None:
                # near-certain evidence (the model's probability of one label here, given this path, is at least NEAR_CERTAIN) is not
                # outvoted by what comes later: a movement whose part evidence is overwhelming is no work because of a final bar, a new
                # key and a time signature, nor a sure work a part
                best_l, best_s = max((("none", 0.0), ("work", sw), ("part", sp)), key=lambda x: x[1])
                if best_l != "none" and math.exp(best_s - lz) >= NEAR_CERTAIN:
                    labs = (best_l,)
            for lab in labs:
                sc = h.score - lz
                if lab == "work":
                    sc += sw
                elif lab == "part":
                    sc += sp
                if gold is not None and margin and lab != gold[i]:
                    sc += margin
                st = advance_state(h.state, lab, it.ev)
                is_gold = h.gold and gold is not None and lab == gold[i]
                cur = new.get(st)
                nd = Node(lab, h.node, i, math.exp(min(sc - h.score - (margin if gold is not None and margin and lab != gold[i] else 0.0), 0.0))) \
                    if lab != "none" else h.node
                if cur is None or sc > cur.score or (sc == cur.score and is_gold):
                    new[st] = Hyp(sc, st, nd, is_gold, i + 1)
                elif is_gold and not cur.gold:
                    pass
        hyps = sorted(new.values(), key=lambda x: -x.score)[:beam]
        if early and gold is not None and not any(h.gold for h in hyps):
            return None, i, hyps[0], hyps
    best = hyps[0]
    labels = _chain(best.node, n)
    local = [1.0] * n
    node = best.node
    while node is not None:
        local[node.i] = node.p
        node = node.parent
    return Decoded(labels, _margins(items, hyps, labels), best.score, local), n, best, hyps


def _margins(items, hyps, labels) -> list[float]:
    """For every start of the best labelling: the score gap to the best final hypothesis that labels it otherwise (large: sure)."""
    n = len(items)
    out = [20.0] * n
    best = hyps[0].score
    chains = [(h.score, _chain(h.node, n)) for h in hyps[1:]]
    for i in range(n):
        if labels[i] == "none":
            continue
        gap = min([best - sc for sc, c in chains if c[i] != labels[i]], default=20.0)
        out[i] = min(gap, 20.0)
    return out


def path_features(items: Sequence[Item], labels: Sequence[str], upto: int | None = None) -> dict[tuple[str, str], float]:
    """The summed features of a labelling (``(label, name) -> value``), the states advanced by the labels."""
    st = INIT_STATE
    acc: dict[tuple[str, str], float] = {}
    for i, it in enumerate(items[: upto if upto is not None else len(items)]):
        if it.skipped_before and st.prev_start:
            st = replace(st, prev_start=False)
        lab = labels[i]
        if lab != "none":
            for k, v in it.ef.items():
                acc[(lab, k)] = acc.get((lab, k), 0.0) + v
            for k, v in state_features(st, it.ev).items():
                acc[(lab, k)] = acc.get((lab, k), 0.0) + v
        st = advance_state(st, lab, it.ev)
    return acc


def fit_decoder(books: Sequence[Sequence[Item]], epochs: int = 10, seed: int = 0, beam: int = BEAM, margin: float = MARGIN,
                init: DecoderWeights | None = None, lr: float = 1.0, verbose: bool = False) -> DecoderWeights:
    """Averaged structured perceptron with a margin and early update, over books given as lists of ``Item`` with their ``gold`` labels."""
    w = init or DecoderWeights.initial()
    cur = {"work": dict(w.work), "part": dict(w.part)}
    tot = {"work": {}, "part": {}}  # sum of the weights over the updates (for the average)
    t = 0
    rnd = random.Random(seed)
    order = list(range(len(books)))
    cw = DecoderWeights(cur["work"], cur["part"])
    for ep in range(epochs):
        rnd.shuffle(order)
        errs = 0
        for b in order:
            items = books[b]
            if not items:
                continue
            gold = [it.gold for it in items]
            res, k, best, hyps = decode(items, cw, beam, gold, margin, early=True)
            if res is None:
                pred = _chain(best.node, len(items))
                upto = k + 1
            else:
                pred = res.labels
                upto = len(items)
                if pred == gold:
                    t += 1
                    _accumulate(tot, cur)
                    continue
            errs += 1
            pg = path_features(items, gold, upto)
            pp = path_features(items, pred, upto)
            keys = set(pg) | set(pp)
            for key in keys:
                d = pg.get(key, 0.0) - pp.get(key, 0.0)
                if d:
                    lab, name = key
                    cur[lab][name] = cur[lab].get(name, 0.0) + lr * d
            t += 1
            _accumulate(tot, cur)
        if verbose:
            print(f"  epoch {ep}: {errs} books with an error", flush=True)
    avg = DecoderWeights({k: v / max(t, 1) for k, v in tot["work"].items()}, {k: v / max(t, 1) for k, v in tot["part"].items()},
                         {"epochs": epochs, "margin": margin, "beam": beam})
    return avg


def _accumulate(tot: dict, cur: dict) -> None:
    for lab in ("work", "part"):
        tl = tot[lab]
        for k, v in cur[lab].items():
            tl[k] = tl.get(k, 0.0) + v


# --------------------------------------------------------------------------------------------------------------------
# the fit by maximum likelihood on the gold paths (a local softmax per candidate, the states advanced by the true labels), then the
# search of the whole book decodes with the same scores


def gold_rows(items: Sequence[Item]) -> list[tuple[dict[str, float], str]]:
    """The features of every item along its gold labelling, and the gold label (a forced first item is left out)."""
    st = INIT_STATE
    out = []
    for it in items:
        if it.skipped_before and st.prev_start:
            st = replace(st, prev_start=False)
        if not it.forced:
            f = dict(it.ef)
            f.update(state_features(st, it.ev))
            out.append((f, it.gold))
        st = advance_state(st, it.gold, it.ev)
    return out


def fit_decoder_ml(books: Sequence[Sequence[Item]], l2: float = 1.0, pos_w: float = 1.0, init: DecoderWeights | None = None,
                   passes: int = 1, beam: int = BEAM, std_floor: float = 1.0, prior: dict | None = SET_PRIOR) -> DecoderWeights:
    """Softmax regression (none, work, part) on the gold paths, L2 on every weight but the bias. ``passes`` > 1: after each pass the
    books are decoded with the weights so far and the states the search visits join the rows (the search makes mistakes the gold paths
    never show), each row with the gold label of its candidate."""
    import numpy as np
    from scipy.optimize import minimize

    rows: list[tuple[dict[str, float], str]] = []
    for b in books:
        rows += gold_rows(b)
    w = init
    for ps in range(max(1, passes)):
        names = sorted({k for f, _ in rows for k in f} | {"bias"} | {k for lab in (prior or {}).values() for k in lab})
        idx = {k: j for j, k in enumerate(names)}
        d = len(names)
        X = np.zeros((len(rows), d))
        for r, (f, _) in enumerate(rows):
            for k, v in f.items():
                X[r, idx[k]] = v
        sd = np.maximum(np.sqrt((X ** 2).mean(0)), std_floor)  # a rare crisp feature (Trio, TEMA) must not be shrunk like a common one
        sd[idx["bias"]] = 1.0
        X = X / sd
        y = np.array([{"none": 0, "work": 1, "part": 2}[lab] for _, lab in rows])
        sw = np.where(y > 0, pos_w, 1.0)
        reg = np.full(d, l2)
        reg[idx["bias"]] = 0.0
        for k, j in idx.items():  # the few crisp set features (rule 16) learn from a handful of sets: a lighter pull to zero
            if any(k in lab for lab in (prior or {}).values()):
                reg[j] = l2 * SET_L2_SCALE
        W0 = np.zeros((2, d))
        for r_, lab in enumerate(("work", "part")):  # the prior, in the standardised units of the fit
            for k, v in (prior or {}).get(lab, {}).items():
                W0[r_, idx[k]] = v * sd[idx[k]]
        Wp = W0.copy()

        def loss(flat):
            W = flat.reshape(2, d)
            Z = np.concatenate([np.zeros((len(rows), 1)), X @ W.T], axis=1)  # none, work, part
            m = Z.max(1, keepdims=True)
            lse = m[:, 0] + np.log(np.exp(Z - m).sum(1))
            nll = (sw * (lse - Z[np.arange(len(rows)), y])).sum()
            P = np.exp(Z - lse[:, None])
            P[np.arange(len(rows)), y] -= 1.0
            G = (sw[:, None] * P[:, 1:]).T @ X
            return nll + 0.5 * (reg * (W - Wp) ** 2).sum(), (G + reg * (W - Wp)).ravel()

        res = minimize(loss, W0.ravel(), jac=True, method="L-BFGS-B", options={"maxiter": 500})
        W = res.x.reshape(2, d) / sd
        w = DecoderWeights({k: float(W[0, j]) for k, j in idx.items() if abs(W[0, j]) > 1e-9},
                           {k: float(W[1, j]) for k, j in idx.items() if abs(W[1, j]) > 1e-9},
                           {"norm": True, "l2": l2, "pos_w": pos_w, "rows": len(rows), "passes": ps + 1})
        if ps + 1 >= passes:
            break
        for b in books:  # the states of the search join the rows
            if not b:
                continue
            gold = [it.gold for it in b]
            res_d = decode(b, w, beam)[0]
            if res_d is None or res_d.labels == gold:
                continue
            st = INIT_STATE
            for it, lab in zip(b, res_d.labels):
                if it.skipped_before and st.prev_start:
                    st = replace(st, prev_start=False)
                if not it.forced and lab != it.gold:
                    f = dict(it.ef)
                    f.update(state_features(st, it.ev))
                    rows.append((f, it.gold))
                st = advance_state(st, lab, it.ev)
    return w
