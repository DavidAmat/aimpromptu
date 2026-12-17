"""Rank the rules of the `.ann` format by the CRITICAL errors they cause in readings by a vision LLM (task 3.1.3.1).

    PYTHONPATH=ocr taskset -c 16-31 uv run python -m lab.llmview.rules_rank [--out DIR] [--check-seed 20261208]

For each critical difference of a reading against its truth (the ones `aitu_ocr.metrics.compare.Comparison.n_critical` counts:
a head missing or extra, a sign, a figure or a puntillos wrong, a clef, an armadura, an octava line or a bar missing, extra or
moved, the clef or the armadura of the ctx line) a heuristic on the two texts names the rule of `08-annotation-format.md` that most
likely caused it. The rules are the sections of that document (`4.1 ...` a part of section 4.1); the class `unknown` is kept
for what no heuristic explains. NO LLM is called: the classifier is code on the texts.

Runs (readings are read where they are; the script can be run again when a run grows):

- `mixed-try2-hints-val`, `mixed-m3-medium-val-m31`: `/mnt/ssd2/aimpromptu/ocr/runs/<run>/val/ann/<crop>.ann`, truths of the val split;
- `sol-v1-dev`, `sol-v6-dev`: `/mnt/ssd2/aimpromptu/ocr/runs/phase31/trials/{v1,v6}/<crop>.ann`, truths of the dev split
  (`splits-3.1.csv`); only the crops that have an answer.

Writes in `--out`: `<run>.rows.csv` (one row per critical difference), `ranking.md`.
The classifier is a heuristic: its limits are measured by the 15-row check of `ranking.md` (see `--check-seed`).
"""

from __future__ import annotations

import argparse
import collections
import csv
import random
import sys
from dataclasses import dataclass
from pathlib import Path

from aitu_ocr.annotation.places import placed_heads
from aitu_ocr.metrics.compare import ADORNO, CRITICAL, _H, _Side, compare

ROOT = Path(__file__).resolve().parents[2]
SAMPLES = ROOT / "dataset" / "samples"
RUNS = Path("/mnt/ssd2/aimpromptu/ocr/runs")
OUT = RUNS / "phase31" / "llmview" / "rules"
SEED = 20261208

# name -> (folder with <crop>.ann, split file, split)
RUN_DEFS: dict[str, tuple[Path, Path, str]] = {
    "mixed-try2-hints-val": (RUNS / "mixed-try2-hints-val" / "val" / "ann", SAMPLES / "splits.csv", "val"),
    "mixed-m3-medium-val-m31": (RUNS / "mixed-m3-medium-val-m31" / "val" / "ann", SAMPLES / "splits.csv", "val"),
    "sol-v1-dev": (RUNS / "phase31" / "trials" / "v1", SAMPLES / "splits-3.1.csv", "dev"),
    "sol-v6-dev": (RUNS / "phase31" / "trials" / "v6", SAMPLES / "splits-3.1.csv", "dev"),
}
COMBINED = ("mixed-try2-hints-val", "mixed-m3-medium-val-m31", "sol-v6-dev")  # the combined ranking
TOP5_RUNS = ("sol-v6-dev", "mixed-try2-hints-val")

# rule id -> what the rule says (the sections of 08-annotation-format.md)
RULES: dict[str, str] = {
    "3 ctx clef": "ctx line: the clef of each pentagrama at the left edge (sec. 3)",
    "3 ctx key": "ctx line: the armadura at the left edge (sec. 3)",
    "3 third pentagrama (X): part missed": "a linea of three pentagramas of one size: all three are played, a column may hold units of any (sec. 3, 5)",
    "3 ctx staves: names of the pentagramas (U L X)": "the ctx names the pentagramas top to bottom, three of one size are U L X, a small one is X (sec. 3)",
    "3/7 clef cascade: heads read under another clef": "the same notes read with a wrong clef (ctx clef or a clef change) land on other places (sec. 3, 7)",
    "5.4 two stems: `=` not used (head written twice)": "a head with two stems (one up to a grupo, one down to another) is written once and again with `=`; written as a new head it is an extra head (sec. 5.4)",
    "5.4 two stems: second stem lost or added (figure)": "a head with two stems sounds for its longest stem; the second stem lost or wrong changes the figure (sec. 5.4)",
    "4.1 stem to a grupo + another stem: ignored stem written": "a stem to a grupo and another stem with a gancho or nothing: one figure, the grupo's; the other stem is ignored, not written as a second unit (sec. 4.1 table)",
    "4 same note printed twice (head in two units)": "the same note printed twice is one note, written once with the shorter figure; a head in two units of one column (sec. 4, 4.1 figure table)",
    "4 column: head in two columns": "one column or two: the head written in two columns (sec. 4)",
    "4 column: head moved to another column": "one column or two: heads of the same place written in a column that is not aligned (sec. 4)",
    "4 column: part or column missed": "a whole part or column of heads not read (sec. 4)",
    "4 two voices (units of one part)": "two voices of one pentagrama are two units; which heads a stem holds (sec. 4, 4.1)",
    "4.1 chord: head missed / seconds": "heads of a chord, seconds on both sides of the stem (sec. 4, 4.1)",
    "4.1 chord: head invented / seconds": "a chord with an extra head, a segunda written on one side (sec. 4, 4.1)",
    "4.1 ledger lines": "count the ledger lines; a head on a line or in a space beside it (sec. 4.1)",
    "4.1 pitch: 1-2 steps off (inside the pentagrama)": "the letter or place of a head one or two steps off, no ledger line involved (sec. 4.1)",
    "4.1 pitch: octave off": "a head an octave away (sec. 4.1, 7 octava)",
    "4.1 pitch: other distance": "a head wrongly placed by more than 2 steps (sec. 4.1)",
    "4.1 small notes gr/sm missed": "small heads (gr, gr/, sm) not read (sec. 4.1)",
    "4.1 small notes gr/sm invented": "a small head invented (sec. 4.1)",
    "4.1 sign: armadura given as printed": "never a sign from the armadura (sec. 4.1)",
    "4.1 sign: from an earlier note": "never a sign from an earlier note of the compas (sec. 4.1)",
    "4.1 sign: printed sign missed": "a printed sign is written (sec. 4.1, 10.4)",
    "4.1 sign: sign kind confused": "sostenido / bemol / becuadro / doble told by its strokes (sec. 4.1)",
    "4.1 sign: invented sign": "a sign that is not printed before the head (sec. 4.1)",
    "4.1 sign: sign on the wrong head of the chord": "the sign belongs to the head at its height (sec. 4.1)",
    "4.1 figure: stem on a grupo (grupo missed)": "a stem that ends on a grupo takes its figure, hollow heads too (sec. 4.1 table)",
    "4.1 figure: grupo invented": "figure read from a grupo that the print does not have (sec. 4.1, 5)",
    "5.1 figure: counts of lineas gruesas": "the figure follows from the count of lineas gruesas (sec. 5.1)",
    "4.1 figure: ganchos": "figure from the ganchos of a stem with no grupo (sec. 4.1 table)",
    "4.1 figure: hollow vs filled head": "blanca / negra / redonda, the shape of the head (sec. 4.1 table)",
    "4 figure: redonda in a chord with a stem": "a redonda is a unit of its own with figure 1 (sec. 4)",
    "4.1 figure: figure of the other voice / stem": "a stem to a grupo and another stem with a gancho: the figure of the grupo; the figure of the other voice is taken (sec. 4.1 table)",
    "4.1 puntillo: picado read as puntillo": "a puntillo is only the dot to the right of the head (sec. 4.1)",
    "4.1 puntillo: puntillo of the ignored stem": "a puntillo of the ignored stem is not written; the puntillo of the grupo itself is (sec. 4.1)",
    "4.1 puntillo: puntillo missed": "a puntillo to the right of the head is written (sec. 4.1)",
    "7 bar: repeat-start after the clefs missed": "a sign printed after the clefs at the start of a linea (a repeat start) is written (sec. 7)",
    "7 bar: left-edge bar written": "the bar line at the left edge is not written (sec. 7 which bar lines)",
    "7 bar: closing bar missed": "write the bar line that closes the last compas (sec. 7)",
    "7 bar: bar missed in the middle": "every bar line of the crop is written (sec. 7)",
    "7 bar: bar invented": "a bar line that the print does not have (sec. 7)",
    "7 bar: bar moved": "a bar line in another gap between columns (sec. 7)",
    "7 clef: clef at the start of the line": "the first compas of a linea shows the clefs as marks (sec. 7)",
    "7 clef: clef change": "a clef change is written where it is printed (sec. 7)",
    "7 clef: clef invented / wrong": "clef wrong or not printed (sec. 7)",
    "7 key: armadura at the start of the line": "the first compas shows the armadura as a mark (sec. 7)",
    "7 key: armadura change": "a change of armadura is a key mark; the ctx keeps the old one (sec. 3, 7)",
    "7 key: key invented / wrong": "an armadura that is not printed, or another one (sec. 7)",
    "7 octava": "octava line missed or of another kind (sec. 7)",
    "7 octava invented (fingering 15 / 8)": "an octava is the text followed by a dashed line; a '15' with no line is fingering (sec. 7, 6)",
    "9 pentagrama of a ledger-line head": "a head on ledger lines belongs to the pentagrama they continue (sec. 9)",
    "9 invented head (text / fingering / other mark)": "a letter, a number, a fingering, a silencio or other mark is never a head (sec. 9)",
    "unreadable reading": "the reading does not parse (it counts as empty)",
    "unknown": "no heuristic explains it",
}


# ---------------------------------------------------------------- texts and helpers


def unit_text(S: _Side, h: _H) -> str:
    """The text of the unit of a head as the annotation writes it (heads, figure, puntillos, tags)."""
    key = (h.ref.column, h.ref.staff, h.ref.unit)
    u = S.units[key]
    heads = ",".join(
        ("~" if x.tie else "=" if x.again else "") + (x.sign or "") + x.letter + str(x.octave) for x in u.heads
    )
    s = f"{heads}:{u.figure}{'.' * u.dots}"
    if u.stem:
        s += f" {u.stem}"
    if u.grupo is not None:
        s += f" b{u.grupo}" + (f"={u.counts[0]}/{u.counts[1]}" if u.counts else "")
    if u.size:
        s += f" {u.size}"
    return s


def sharps_of(key: str) -> dict[str, str]:
    """letter -> the sign that the armadura gives it ('#' or 'b')."""
    if key in ("0", "", None):
        return {}
    n = int(key[:-1])
    if key.endswith("#"):
        return {l: "#" for l in "FCGDAEB"[:n]}
    return {l: "b" for l in "BEADGCF"[:n]}


@dataclass
class Diff:
    kind: str  # head-missing, head-extra, sign, figure, puntillos, bar, clef, key, octava, ctx-clef, ctx-key, unreadable
    rule: str = "unknown"
    why: str = ""  # the reason of the heuristic
    staff: str = ""
    truth_text: str = ""
    read_text: str = ""
    truth_column: int | str = ""
    read_column: int | str = ""
    truth_line: int | str = ""
    read_line: int | str = ""
    near_line: int | str = ""  # a head missing: the read line of its aligned column; an extra head: the truth line of the column it stands in
    event: int | str = 0  # differences of one event (a pair of missing + extra heads) share it
    detail: str = ""


class _Ctx:
    """The two sides of one comparison and the lookups the heuristics use."""

    def __init__(self, c):
        self.c = c
        self.T, self.R = _Side(c.truth), _Side(c.read)
        self.tmap = {(h.ref.column, h.ref.staff, h.ref.unit, h.ref.head): h for h in self.T.heads}
        self.rmap = {(h.ref.column, h.ref.staff, h.ref.unit, h.ref.head): h for h in self.R.heads}
        self.aligned = dict(c.pairs)  # truth column -> read column
        self.back = {r: t for t, r in c.pairs}
        self.t_matched: dict[int, _H] = {}  # truth head id -> read head (strict match)
        for hr in c.heads:
            if hr.read is not None:
                self.t_matched[self.tmap[self._k(hr.truth)].id] = self.rmap[self._k(hr.read)]
        self.r_matched = {rh.id: self.T.heads[t] for t, rh in self.t_matched.items()}
        self.n_t = len(c.truth.columns)
        self.t_staves = {st.name for st in c.truth.staves}
        self.r_staves = {st.name for st in c.read.staves}
        self.t_clef = self._clefs(c.truth, self.T)
        self.r_clef = self._clefs(c.read, self.R)

    def r_clef_at_staff(self, staff: str) -> str | None:
        return next((st.clef for st in self.c.read.staves if st.name == staff), None)

    @staticmethod
    def _clefs(ann, S: _Side) -> dict[int, str | None]:
        """head id -> the clef in force at the head."""
        placed = {(p.column, p.staff, p.unit_index, id(p.head)): p.clef for p in placed_heads(ann)}
        out = {}
        for h in S.heads:
            head = S.units[(h.ref.column, h.ref.staff, h.ref.unit)].heads[h.ref.head]
            out[h.id] = placed.get((h.ref.column, h.ref.staff, h.ref.unit, id(head)))
        return out

    @staticmethod
    def _k(ref):
        return (ref.column, ref.staff, ref.unit, ref.head)

    def head_name(self, S: _Side, h: _H) -> str:
        x = S.units[(h.ref.column, h.ref.staff, h.ref.unit)].heads[h.ref.head]
        return f"{x.letter}{x.octave}"

    def window_of_read_column(self, rc: int) -> range:
        """The truth columns that the read column `rc` may stand for: its aligned one, or those between the neighbours."""
        if rc in self.back:
            return range(self.back[rc], self.back[rc] + 1)
        before = [t for t, r in self.c.pairs if r < rc]
        after = [t for t, r in self.c.pairs if r > rc]
        lo = before[-1] if before else 0
        hi = after[0] if after else self.n_t - 1
        return range(lo, hi + 1)

    def truth_heads_in(self, cols, staff: str) -> list[_H]:
        return [h for col in cols for h in self.T.by_col.get(col, []) if h.ref.staff == staff]

    def sibling_units(self, S: _Side, h: _H) -> list:
        """The other units of the same part (column, pentagrama) of a head."""
        return [u for (ci, st, ui), u in S.units.items() if ci == h.ref.column and st == h.ref.staff and ui != h.ref.unit]


# ---------------------------------------------------------------- the classifier


def classify(truth: str, read: str) -> list[Diff]:
    """Every critical difference of `read` against `truth`, each with a rule."""
    c = compare(truth, read)
    if c.unreadable:
        return [Diff("unreadable", "unreadable reading", c.read_error or "")]
    X = _Ctx(c)
    out: list[Diff] = []
    missing: list[_H] = []
    for hr in c.heads:
        th = X.tmap[X._k(hr.truth)]
        if hr.partner is None:
            missing.append(th)
            continue
        rh = X.rmap[X._k(hr.partner)]
        for f in hr.critical:
            out.append(_field_diff(X, f, th, rh, hr))
    extra = [X.rmap[X._k(r)] for r in c.extra_heads_critical]
    out += _classify_heads(X, missing, extra)
    for it in c.items:
        if it.severity == CRITICAL:
            out.append(_mark_diff(X, it))
    if c.context_clef_differs:
        out.append(Diff("ctx-clef", "3 ctx clef", "the clefs of the ctx line differ", detail=_ctx_text(c)))
    if c.context_key_differs:
        out.append(Diff("ctx-key", "3 ctx key", "the armadura of the ctx line differs", detail=_ctx_text(c)))
    for i, d in enumerate(out, 1):
        d.event = d.event or 10_000 + i  # a wrong figure or puntillos is one event per unit
    return out


def _ctx_text(c) -> str:
    t = " ".join(f"{s.name}={s.clef}" for s in c.truth.staves) + f" key={c.truth.key}"
    r = " ".join(f"{s.name}={s.clef}" for s in c.read.staves) + f" key={c.read.key}"
    return f"truth {t} | read {r}"


# ---- heads of a matched pair


def _field_diff(X: _Ctx, f: str, th: _H, rh: _H, hr) -> Diff:
    d = Diff(
        f,
        staff=th.ref.staff,
        truth_text=unit_text(X.T, th),
        read_text=unit_text(X.R, rh),
        truth_column=th.ref.column,
        read_column=rh.ref.column,
        truth_line=th.ref.line or "",
        read_line=rh.ref.line or "",
    )
    if f in ("figure", "puntillos"):
        d.event = f"{f}-{th.ref.column}-{th.ref.staff}-{th.ref.unit}"
    if f == "sign":
        d.rule, d.why = _sign_rule(X, th, rh)
    elif f == "figure":
        d.rule, d.why = _figure_rule(X, th, rh)
    elif f == "puntillos":
        d.rule, d.why = _dots_rule(X, th, rh)
    return d


def _sign_rule(X: _Ctx, th: _H, rh: _H) -> tuple[str, str]:
    letter = X.head_name(X.T, th)[0]
    given = sharps_of(X.c.truth.key).get(letter)
    ts, rs = th.sign, rh.sign
    d = f"sign {ts or '-'} -> {rs or '-'}"
    if ts is None and rs is not None:
        # the sign sits on another head of the same column in the truth and the read lacks it there: a sign on the wrong head
        for h in X.T.by_col.get(th.ref.column, []):
            if h.ref.staff == th.ref.staff and h.sign == rs and h.id != th.id and X.t_matched.get(h.id) is not None:
                if X.t_matched[h.id].sign != rs:
                    return "4.1 sign: sign on the wrong head of the chord", f"{d}; truth has {rs} on {h.ref.text} of the same column"
        if rs == given:
            return "4.1 sign: armadura given as printed", f"{d}; the armadura gives {letter} a {given}"
        # a sign written for this letter and octave earlier in the read (and in the truth: an earlier note of the compas)
        name = X.head_name(X.R, rh)
        for h in X.R.heads:
            if h.id == rh.id:
                break
            if h.ref.staff == rh.ref.staff and X.head_name(X.R, h) == name and h.sign == rs:
                return "4.1 sign: from an earlier note", f"{d}; the same note carried it earlier in the compas"
        return "4.1 sign: invented sign", d
    if ts is not None and rs is None:
        for h in X.R.by_col.get(rh.ref.column, []):
            if h.ref.staff == rh.ref.staff and h.id != rh.id and h.sign == ts:
                return "4.1 sign: sign on the wrong head of the chord", f"{d}; the read column has {ts} on {h.ref.text}"
        return "4.1 sign: printed sign missed", d
    return "4.1 sign: sign kind confused", d


def _figure_rule(X: _Ctx, th: _H, rh: _H) -> tuple[str, str]:
    tu = X.T.units[(th.ref.column, th.ref.staff, th.ref.unit)]
    ru = X.R.units[(rh.ref.column, rh.ref.staff, rh.ref.unit)]
    d = f"figure {tu.figure} -> {ru.figure}"
    if len(th.stems) > 1 or len(rh.stems) > 1:
        return "5.4 two stems: second stem lost or added (figure)", d + f"; stems truth {th.stems} read {rh.stems}"
    if tu.grupo is not None and ru.grupo is not None:
        return "5.1 figure: counts of lineas gruesas", d + "; both in a grupo, different counts"
    sib = X.sibling_units(X.T, th)
    if sib and any(u.figure == ru.figure for u in sib) and tu.figure != ru.figure:
        return "4.1 figure: figure of the other voice / stem", d + "; the read figure is the figure of another unit of the part"
    if tu.grupo is not None and ru.grupo is None:
        hollow = "; hollow head" if ru.figure in (1, 2) else ""
        return "4.1 figure: stem on a grupo (grupo missed)", d + f"; the read has no grupo{hollow}"
    if tu.grupo is None and ru.grupo is not None:
        return "4.1 figure: grupo invented", d + "; the read puts it in a grupo"
    a, b = tu.figure, ru.figure
    if 1 in (a, b) and sib and {a, b} <= {1, 2, 4}:
        return "4 figure: redonda in a chord with a stem", d
    if {a, b} <= {1, 2, 4}:
        return "4.1 figure: hollow vs filled head", d
    return "4.1 figure: ganchos", d


def _dots_rule(X: _Ctx, th: _H, rh: _H) -> tuple[str, str]:
    tu = X.T.units[(th.ref.column, th.ref.staff, th.ref.unit)]
    ru = X.R.units[(rh.ref.column, rh.ref.staff, rh.ref.unit)]
    d = f"puntillos {tu.dots} -> {ru.dots}"
    if len(th.stems) > 1 or len(rh.stems) > 1:
        return "5.4 two stems: second stem lost or added (figure)", d + f"; stems truth {th.stems} read {rh.stems}"
    if ru.dots > tu.dots:
        sib = X.sibling_units(X.T, th)
        if tu.grupo is not None and any(u.dots for u in sib):
            return "4.1 puntillo: puntillo of the ignored stem", d + "; a unit of the same part has the puntillo"
        return "4.1 puntillo: picado read as puntillo", d
    twin = [
        X.R.units[(h.ref.column, h.ref.staff, h.ref.unit)]
        for h in X.R.by_col.get(rh.ref.column, [])
        if h.ref.staff == rh.ref.staff and h.key == rh.key and h.id != rh.id
    ]
    if any(t.dots > ru.dots for t in twin):
        return "4.1 puntillo: puntillo of the ignored stem", d + "; the read put the puntillo on a second unit of the same head"
    return "4.1 puntillo: puntillo missed", d


# ---- missing and extra heads


def _classify_heads(X: _Ctx, missing: list[_H], extra: list[_H]) -> list[Diff]:
    out: list[Diff] = []
    ev = 0
    m_left, e_left = list(missing), list(extra)

    def pair_up(cond, cost, rule_of, label):
        nonlocal ev
        cand = []
        for m in m_left:
            for e in e_left:
                if cond(m, e):
                    cand.append((cost(m, e), m.id, e.id, m, e))
        cand.sort(key=lambda x: x[:3])
        used_m, used_e = set(), set()
        for _, _, _, m, e in cand:
            if m.id in used_m or e.id in used_e:
                continue
            used_m.add(m.id)
            used_e.add(e.id)
            ev += 1
            rule, why = rule_of(m, e)
            out.append(_head_diff("head-missing", X, m, None, rule, why, ev))
            out.append(_head_diff("head-extra", X, None, e, rule, why, ev))
        m_left[:] = [m for m in m_left if m.id not in used_m]
        e_left[:] = [e for e in e_left if e.id not in used_e]

    def near(m: _H, e: _H, slack: int) -> bool:
        w = X.window_of_read_column(e.ref.column)
        return w.start - slack <= m.ref.column <= w.stop - 1 + slack

    def place_of(h: _H):
        return h.key[1]

    # 0. the same pitch on the same pentagrama read under another clef (a wrong clef moves every place)
    pair_up(
        lambda m, e: m.ref.staff == e.ref.staff
        and X.head_name(X.T, m) == X.head_name(X.R, e)
        and X.t_clef[m.id] != X.r_clef[e.id]
        and near(m, e, 1),
        lambda m, e: abs(m.ref.column - X.window_of_read_column(e.ref.column).start),
        lambda m, e: (
            "3/7 clef cascade: heads read under another clef",
            f"{X.head_name(X.T, m)} read with clef {X.r_clef[e.id]} instead of {X.t_clef[m.id]}",
        ),
        "clef",
    )

    # 1. the same place on the same pentagrama read in another column
    pair_up(
        lambda m, e: m.key == e.key and near(m, e, 6),
        lambda m, e: abs(m.ref.column - X.window_of_read_column(e.ref.column).start),
        lambda m, e: (
            "4 column: head moved to another column",
            f"the same place {m.ref.text} read in read column {e.ref.column}, truth column {m.ref.column}",
        ),
        "col",
    )

    # 2. the same pitch name on another pentagrama (the head went to the other hand, or the ctx names other pentagramas)
    def other_staff(m, e):
        return (
            m.ref.staff != e.ref.staff
            and X.head_name(X.T, m) == X.head_name(X.R, e)
            and near(m, e, 1)
        )

    def staff_rule(m, e):
        if m.ref.staff not in X.r_staves or e.ref.staff not in X.t_staves or max(len(X.t_staves), len(X.r_staves)) >= 3:
            return (
                "3 ctx staves: names of the pentagramas (U L X)",
                f"{X.head_name(X.T, m)} truth {m.ref.staff} / read {e.ref.staff}; truth ctx {sorted(X.t_staves)}, read ctx {sorted(X.r_staves)}",
            )
        return (
            "9 pentagrama of a ledger-line head",
            f"{X.head_name(X.T, m)} read on {e.ref.staff} instead of {m.ref.staff}",
        )

    pair_up(
        other_staff,
        lambda m, e: abs(m.ref.column - X.window_of_read_column(e.ref.column).start),
        staff_rule,
        "staff",
    )

    # 3. the same pentagrama, another place: a head read at the wrong height
    def wrong_place(m, e):
        if m.ref.staff != e.ref.staff or not near(m, e, 1):
            return False
        pm, pe = place_of(m), place_of(e)
        return isinstance(pm, int) and isinstance(pe, int) and abs(pm - pe) <= 7

    def height_rule(m, e):
        pm, pe = place_of(m), place_of(e)
        dist = abs(pm - pe)
        if X.t_clef[m.id] != X.r_clef[e.id]:
            return (
                "3/7 clef cascade: heads read under another clef",
                f"{m.ref.text} read with clef {X.r_clef[e.id]} instead of {X.t_clef[m.id]}: place {pm} -> {pe}",
            )
        d = f"place {pm} -> {pe} ({m.ref.text} -> {e.ref.text})"
        lo, hi = min(pm, pe), max(pm, pe)
        if dist == 7:
            return "4.1 pitch: octave off", d
        if dist > 2:
            return "4.1 pitch: other distance", d + ("; on ledger lines" if lo < -1 or hi > 9 else "")
        if lo < -1 or hi > 9:
            return "4.1 ledger lines", d
        return "4.1 pitch: 1-2 steps off (inside the pentagrama)", d

    pair_up(
        wrong_place,
        lambda m, e: (abs(place_of(m) - place_of(e)), abs(m.ref.column - X.window_of_read_column(e.ref.column).start)),
        height_rule,
        "height",
    )

    for m in m_left:
        ev += 1
        rule, why = _missing_rule(X, m)
        out.append(_head_diff("head-missing", X, m, None, rule, why, ev))
    for e in e_left:
        ev += 1
        rule, why = _extra_rule(X, e)
        out.append(_head_diff("head-extra", X, None, e, rule, why, ev))
    return out


def _head_diff(kind: str, X: _Ctx, th: _H | None, rh: _H | None, rule: str, why: str, event: int) -> Diff:
    if th is not None and rh is None:
        near = X.R.col_lines.get(X.aligned.get(th.ref.column, -1), "")
    elif rh is not None and th is None:
        near = X.T.col_lines.get(X.window_of_read_column(rh.ref.column).start, "")
    else:
        near = ""
    return Diff(
        kind,
        rule,
        why,
        (th or rh).ref.staff,
        unit_text(X.T, th) if th else "",
        unit_text(X.R, rh) if rh else "",
        th.ref.column if th else "",
        rh.ref.column if rh else "",
        (th.ref.line or "") if th else "",
        (rh.ref.line or "") if rh else "",
        near or "",
        event,
    )


def _staff_clef_differs(X: _Ctx, staff: str) -> bool:
    t = {st.name: st.clef for st in X.c.truth.staves}
    r = {st.name: st.clef for st in X.c.read.staves}
    return staff in t and staff in r and t[staff] != r[staff]


def _missing_rule(X: _Ctx, m: _H) -> tuple[str, str]:
    tk = (m.ref.column, m.ref.staff, m.ref.unit)
    tu = X.T.units[tk]
    if m.ref.staff not in X.r_staves:
        return "3 ctx staves: names of the pentagramas (U L X)", f"the truth pentagrama {m.ref.staff} is not in the read ctx {sorted(X.r_staves)}"
    if X.t_clef[m.id] != X.r_clef_at_staff(m.ref.staff) and _staff_clef_differs(X, m.ref.staff):
        return "3/7 clef cascade: heads read under another clef", f"the ctx clef of {m.ref.staff} differs: truth {X.t_clef[m.id]}"
    mates = [X.T.heads[i] for i in X.T.unit_heads[tk] if i != m.id]
    if tu.size in ("gr", "gr/", "sm"):
        return "4.1 small notes gr/sm missed", f"the truth unit is {tu.size}"
    if any(x.id in X.t_matched for x in mates):
        near_second = any(
            isinstance(x.key[1], int) and isinstance(m.key[1], int) and abs(x.key[1] - m.key[1]) == 1 for x in mates
        )
        return "4.1 chord: head missed / seconds", "a head of a chord of which others were read" + ("; a second" if near_second else "")
    if m.ref.staff in ("X", "Y"):
        return "3 third pentagrama (X): part missed", f"a head of the pentagrama {m.ref.staff} was not read"
    sib = [
        (ui, u)
        for (ci, st, ui), u in X.T.units.items()
        if ci == m.ref.column and st == m.ref.staff and ui != m.ref.unit
    ]
    if any(any(i in X.t_matched for i in X.T.unit_heads[(m.ref.column, m.ref.staff, ui)]) for ui, _ in sib):
        return "4 two voices (units of one part)", "another unit of the same part was read, this one was not"
    if m.ref.column in X.aligned:
        if any(h.ref.staff == m.ref.staff and h.id in X.t_matched for h in X.T.by_col.get(m.ref.column, [])):
            return "unknown", "a head of the part was read in the same column by another route"
        if m.ref.staff in ("X", "Y"):
            return "3 third pentagrama (X): part missed", f"the part of the pentagrama {m.ref.staff} was not read in an aligned column"
        return "4 column: part or column missed", "the column is aligned but this pentagrama's part was not read"
    return "4 column: part or column missed", "the whole column has no partner in the reading"


def _extra_rule(X: _Ctx, e: _H) -> tuple[str, str]:
    u = X.R.units[(e.ref.column, e.ref.staff, e.ref.unit)]
    if e.ref.staff not in X.t_staves:
        return "3 ctx staves: names of the pentagramas (U L X)", f"the read pentagrama {e.ref.staff} is not in the truth ctx {sorted(X.t_staves)}"
    if _staff_clef_differs(X, e.ref.staff):
        return "3/7 clef cascade: heads read under another clef", f"the ctx clef of {e.ref.staff} differs: read {X.r_clef[e.id]}"
    w = X.window_of_read_column(e.ref.column)
    tcols = range(w.start - 1, w.stop + 1)
    same_key = [h for h in X.truth_heads_in(tcols, e.ref.staff) if h.key == e.key]
    twin = [  # the same head in another unit of this read column
        h for h in X.R.by_col.get(e.ref.column, []) if h.ref.staff == e.ref.staff and h.key == e.key and h.id != e.id
    ]
    if twin:
        twin_units = [X.R.units[(h.ref.column, h.ref.staff, h.ref.unit)] for h in twin]
        in_w = [h for h in same_key if h.ref.column in w]
        if any(len(h.stems) > 1 for h in in_w):
            return (
                "5.4 two stems: `=` not used (head written twice)",
                f"the truth head {in_w[0].ref.text} has two stems (`=`); the read wrote it as a second head",
            )
        if any((t.grupo is None) != (u.grupo is None) for t in twin_units):
            return (
                "4.1 stem to a grupo + another stem: ignored stem written",
                f"{e.ref.text}: the read has the head once in a grupo and once with a plain stem or gancho",
            )
        return (
            "4 same note printed twice (head in two units)",
            f"the read has {e.ref.text} in two units of one column; the truth has it once",
        )
    if same_key:
        return "4 column: head in two columns", f"the truth has {same_key[0].ref.text} in the neighbour column"
    if u.size in ("gr", "gr/", "sm"):
        return "4.1 small notes gr/sm invented", f"the read unit is {u.size}"
    rk = (e.ref.column, e.ref.staff, e.ref.unit)
    mates = [X.R.heads[i] for i in X.R.unit_heads[rk] if i != e.id]
    if any(x.id in X.r_matched for x in mates):
        sec = any(isinstance(x.key[1], int) and isinstance(e.key[1], int) and abs(x.key[1] - e.key[1]) == 1 for x in mates)
        return "4.1 chord: head invented / seconds", "an extra head in a chord whose other heads were read" + ("; a second" if sec else "")
    near_t = [
        h
        for h in X.truth_heads_in(range(w.start - 1, w.stop + 1), e.ref.staff)
        if isinstance(h.key[1], int) and isinstance(e.key[1], int) and abs(h.key[1] - e.key[1]) <= 3
    ]
    if not near_t:
        return "9 invented head (text / fingering / other mark)", "no truth head on this pentagrama near it"
    return "unknown", "truth heads stand near it but none explains it"


# ---- marks


def _mark_diff(X: _Ctx, it) -> Diff:
    ref = it.truth or it.read
    kind = it.kind
    gap = lambda r: r.gaps[0] if r is not None and r.gaps else ""  # noqa: E731
    d = Diff(
        kind,
        staff=ref.staff or "",
        truth_text=it.truth.text if it.truth else "",
        read_text=it.read.text if it.read else "",
        truth_column=gap(it.truth),
        read_column=gap(it.read),
        truth_line=(it.truth.lines[0] if it.truth and it.truth.lines else "") or "",
        read_line=(it.read.lines[0] if it.read and it.read.lines else "") or "",
        detail=f"{it.state}: {it.reason or ''}".strip(),
    )
    n_t, n_r = X.n_t, len(X.c.read.columns)
    if it.state == "missing" and it.truth is not None and it.truth.gaps and it.truth.gaps[0] == 0 and kind in ("clef", "key", "bar"):
        d.event = "header"  # the marks of the first compas of the linea omitted together
    if kind == "bar":
        if it.state == "extra":
            g = it.read.gaps[0]
            d.rule = "7 bar: left-edge bar written" if g == 0 else "7 bar: bar invented"
            d.why = f"extra bar at gap {g} of {n_r} columns"
        elif it.state == "missing":
            g = it.truth.gaps[0]
            d.rule = (
                "7 bar: repeat-start after the clefs missed" if g == 0 and (it.truth.text or "").startswith("bar repeat-start")
                else "7 bar: closing bar missed" if g >= n_t else "7 bar: bar missed in the middle"
            )
            d.why = f"missing bar at gap {g} of {n_t} columns"
        else:
            d.rule, d.why = "7 bar: bar moved", f"bar moved from gap {gap(it.truth)} to {gap(it.read)}"
    elif kind in ("clef", "key"):
        start = (it.truth or it.read).gaps[0] == 0
        if it.state == "missing":
            d.rule = f"7 {kind}: {'clef at the start of the line' if kind == 'clef' else 'armadura at the start of the line'}" if start else (
                "7 clef: clef change" if kind == "clef" else "7 key: armadura change"
            )
            d.why = f"mark missing {'at the start' if start else 'mid-crop'}"
        else:
            d.rule = "7 clef: clef invented / wrong" if kind == "clef" else "7 key: key invented / wrong"
            d.why = f"mark {it.state}"
    elif kind == "octava":
        d.rule = "7 octava invented (fingering 15 / 8)" if it.state == "extra" else "7 octava"
        d.why = f"octava line {it.state}"
    else:
        d.rule, d.why = "unknown", f"{kind} {it.state}"
    return d


# ---------------------------------------------------------------- the runs


def crops_of(split_file: Path, split: str) -> list[str]:
    with open(split_file, encoding="utf-8", newline="") as f:
        names = [r["crop"] for r in csv.DictReader(f) if r["split"] == split]
    return sorted(c for c in names if (SAMPLES / "ann" / f"{c}.ann").is_file())


COLUMNS = (
    "run", "crop", "kind", "rule", "why", "staff", "truth_text", "read_text", "truth_column", "read_column",
    "truth_line", "read_line", "near_line", "event", "detail",
)


def run_rows(run: str) -> tuple[list[dict], dict]:
    """The rows of one run and its figures: crops with an answer, crops with a critical difference, n_critical per the metric."""
    folder, split_file, split = RUN_DEFS[run]
    rows: list[dict] = []
    done = with_crit = n_crit = n_rows = 0
    for crop in crops_of(split_file, split):
        p = folder / f"{crop}.ann"
        if not p.is_file():
            continue
        done += 1
        truth = (SAMPLES / "ann" / f"{crop}.ann").read_text(encoding="utf-8")
        text = p.read_text(encoding="utf-8")
        diffs = classify(truth, text)
        n_crit += compare(truth, text).n_critical
        if diffs:
            with_crit += 1
        for d in diffs:
            r = {"run": run, "crop": crop, **{k: getattr(d, k) for k in COLUMNS if hasattr(d, k)}}
            r["event"] = f"{crop}#{d.event}"
            rows.append(r)
        n_rows += len(diffs)
    return rows, {"crops": done, "crops_critical": with_crit, "n_critical": n_crit, "rows": n_rows}


def write_rows(run: str, rows: list[dict], out: Path) -> None:
    with open(out / f"{run}.rows.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, COLUMNS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


# ---------------------------------------------------------------- the report


def _table(head: list[str], rows: list[list]) -> list[str]:
    out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    return out + ["| " + " | ".join(str(x) for x in r) + " |" for r in rows]


def rule_table(rows: list[dict]) -> tuple[list[list], int]:
    """[rule, rows, events, crops, rows in the biggest crop, share] ordered by rows."""
    n = len(rows)
    by = collections.defaultdict(list)
    for r in rows:
        by[r["rule"]].append(r)
    table = []
    for rule, rs in by.items():
        per_crop = collections.Counter((r["run"], r["crop"]) for r in rs)
        table.append(
            [rule, len(rs), len({(r["run"], r["crop"], r["event"]) for r in rs}), len(per_crop), max(per_crop.values()), f"{100 * len(rs) / max(n, 1):.1f} %"]
        )
    table.sort(key=lambda x: (-x[1], x[0]))
    return table, n


def events_of(rows: list[dict]) -> collections.Counter:
    ev: dict[str, set] = collections.defaultdict(set)
    for r in rows:
        ev[r["rule"]].add((r["run"], r["crop"], r["event"]))
    return collections.Counter({k: len(v) for k, v in ev.items()})


def check_sample(rows: list[dict], seed: int, n: int = 15) -> list[dict]:
    pool = sorted(rows, key=lambda r: (r["run"], r["crop"], str(r["event"]), r["kind"], str(r["truth_line"]), str(r["read_line"])))
    return random.Random(seed).sample(pool, min(n, len(pool)))


def context_lines(run: str, crop: str, side: str, line, radius: int = 2) -> str:
    """The lines of the truth or the reading around a source line, for the check."""
    if line in ("", None):
        return "(no line)"
    line = str(line)
    folder = RUN_DEFS[run][0]
    p = SAMPLES / "ann" / f"{crop}.ann" if side == "truth" else folder / f"{crop}.ann"
    lines = p.read_text(encoding="utf-8").splitlines()
    i = int(line) - 1
    return "\n".join(f"{'>' if j == i else ' '} {j + 1}: {lines[j]}" for j in range(max(0, i - radius), min(len(lines), i + radius + 1)))


# One warning an LLM can read in a prompt for each rule: what goes wrong, and how to look.
WARNINGS: dict[str, str] = {
    "4.1 stem to a grupo + another stem: ignored stem written": "A note that hangs on a grupo and also has a stem with a gancho or a plain stem is ONE note: write it once, as a note of the grupo with the grupo's figure; never add the other stem as a second unit with the same head.",
    "5.4 two stems: `=` not used (head written twice)": "When one head has two stems that both end on grupos (one up, one down), write the head once and the second stem as `=E5`; never write the same head twice as a new head.",
    "5.4 two stems: second stem lost or added (figure)": "On a head with two stems the figure sounds for the longer stem: check each head for a second stem (a negra or blanca under a grupo of semicorcheas, or a second grupo) before choosing its figure.",
    "4 same note printed twice (head in two units)": "Two heads of the same height printed side by side (a blanca beside a negra, voices that share a note) are ONE note, written once with the shorter figure; do not write it in two units.",
    "4.1 ledger lines": "On ledger lines, count each ledger line from the pentagrama outwards and test each head alone: a head crossed by a ledger line in its middle is ON that line; a head sitting on top of it or hanging under it is in the space. Enlarge the image.",
    "5.1 figure: counts of lineas gruesas": "For a note in a grupo, count the lineas gruesas that touch its stem: 1 corchea, 2 semicorchea, 3 fusa, 4 semifusa; count them on the left and the right of each stem, also at the notes with a short line or a sub-grupo, not from the rhythm.",
    "4.1 pitch: 1-2 steps off (inside the pentagrama)": "Read each head against the line that crosses it, not against the music: a head on a line has the line through its middle, a head in a space sits between two lines; recheck the chord heads one by one with the clef in force.",
    "3 ctx clef": "Copy the clefs of the ctx line exactly as given; read each pentagrama with the clef of its ctx and change only at a clef printed in the crop.",
    "3 ctx key": "Copy the armadura of the ctx line as given; do not recount it from the first notes.",
    "7 clef: clef at the start of the line": "The first compas of a linea shows its clefs and armadura as marks: write `clef U treble`, `clef L bass` and `key ..` before the first column when they are printed in the crop.",
    "7 key: armadura at the start of the line": "The first compas of a linea shows its armadura: write the `key` mark after the clefs when it is printed in the crop.",
    "7 bar: repeat-start after the clefs missed": "A repeat sign (two dots) printed after the clefs at the start of a linea is written as `bar repeat-start`.",
    "3 third pentagrama (X): part missed": "In a linea of three pentagramas of one size all three are played: read every pentagrama in every column and write its part (`U:` `L:` `X:`).",
    "3 ctx staves: names of the pentagramas (U L X)": "Name the pentagramas of the ctx top to bottom (U, L, X); a head belongs to the pentagrama whose ledger lines it continues, and three pentagramas of one size are U L X.",
    "4.1 sign: sign on the wrong head of the chord": "In a chord, find which head each printed sign stands in front of: the sign is at the height of its head, not of the neighbour; write it on that head only.",
    "4.1 sign: printed sign missed": "Look in front of every head for a printed sign (also a becuadro and a sign between two chord heads) and write it; a missed sign changes the note.",
    "4.1 sign: sign kind confused": "Tell the signs by their strokes: sostenido has two rising strokes, becuadro has the right stroke going down from the upper bar, bemol is a loop; doble sostenido is an x.",
    "4.1 sign: armadura given as printed": "Never write a sign that comes from the armadura or an earlier note of the compas: only a sign printed just before the head is written.",
    "4.1 sign: from an earlier note": "Never write a sign that comes from an earlier note of the compas: only a sign printed just before this head is written.",
    "4.1 sign: invented sign": "Write a sign only when it is printed just before the head; a slur, a stem or a ledger line is not a sign.",
    "4 column: part or column missed": "After writing a column, check each pentagrama: every head printed on that vertical line must be in its part; do not skip a whole column.",
    "9 pentagrama of a ledger-line head": "A head on ledger lines belongs to the pentagrama that its ledger lines continue, also when it is nearer the other one.",
    "4 column: head moved to another column": "Put each head in the column of the vertical line where it stands; heads of two pentagramas that overlap by more than half the narrower head are one column.",
    "3/7 clef cascade: heads read under another clef": "Read every head with the clef in force at that point; a clef printed inside the crop changes the notes after it.",
    "4.1 pitch: other distance": "A head must be placed by its line or space; recheck any head that your reading puts three or more steps from the printed place.",
    "4.1 pitch: octave off": "Check the octave of each head with the clef in force; an octava line moves the sound, not the written place.",
    "4.1 puntillo: puntillo missed": "A dot to the right of a head is a puntillo and goes in the figure (`4.`, `8.`); look for it after every head, also in chords.",
    "4.1 puntillo: picado read as puntillo": "A dot above or below a head is a picado and is not written; a puntillo is the dot to the RIGHT of the head.",
    "4.1 puntillo: puntillo of the ignored stem": "When a head takes the figure of its grupo and its other stem is ignored, the puntillo of the ignored stem is not written (the puntillo of the grupo's own note is).",
    "4.1 chord: head missed / seconds": "Count the heads of each chord one by one; a segunda puts one head on the other side of the stem, so a chord with a second has both heads.",
    "4.1 chord: head invented / seconds": "Heads on the same side of a stem are a third or more apart; a chord with seconds on one side has an invented head.",
    "9 invented head (text / fingering / other mark)": "A letter, a number, a fingering digit, a silencio or a symbol is never a head.",
    "7 key: key invented / wrong": "Write a `key` mark only for an armadura printed in the crop; otherwise the ctx key stands.",
    "7 octava invented (fingering 15 / 8)": "An octava is the text 8, 15 followed by a dashed or dotted line; a '15' or '8' with no line is fingering, not an octava.",
    "7 octava": "Write the octava line with the right kind (8va, 8vb, 15ma, 15mb) and its start and end.",
    "7 clef: clef invented / wrong": "Write a `clef` mark only for a clef printed in the crop, with its right kind.",
    "7 bar: bar missed in the middle": "Write every bar line of the crop between the columns where it stands.",
    "7 bar: closing bar missed": "Write the bar line that closes the last compas of the crop.",
    "7 bar: bar invented": "Write only the bar lines printed in the crop; the one at the left edge is not written.",
    "7 bar: left-edge bar written": "The bar line at the left edge of the crop is not written.",
    "4.1 figure: ganchos": "Count the ganchos of a stem with no grupo: 1 corchea, 2 semicorchea, 3 fusa.",
    "4.1 figure: hollow vs filled head": "Hollow head with a stem is a blanca (2), filled with a stem a negra (4), no stem a redonda (1); a hollow head on a grupo is drawn filled with the figure of the grupo.",
    "4 figure: redonda in a chord with a stem": "A redonda printed in a chord that has a stem is a unit of its own with figure 1: a stem never holds a redonda.",
    "4.1 figure: figure of the other voice / stem": "With two voices in one pentagrama, give each unit the figure of its own stem, not of the other voice.",
    "4.1 figure: stem on a grupo (grupo missed)": "A stem that ends on a grupo takes the figure of its lineas gruesas, also when the head is hollow; look for the beam before reading a figure.",
    "4.1 figure: grupo invented": "Join notes in a grupo only when a linea gruesa joins their stems.",
    "4 two voices (units of one part)": "Two voices in one pentagrama are two units of one column; write both, each with its own heads.",
    "4.1 small notes gr/sm missed": "Measure small heads against the normal ones and write them with gr, gr/ or sm; do not skip them.",
    "4.1 small notes gr/sm invented": "Only a clearly small head is gr or sm; a normal head is never gr.",
    "unknown": "(no warning)",
}


def top_patterns(rows: list[dict], k: int = 5) -> list[tuple[str, int, int, dict]]:
    """(rule, events, rows, example row) of the k most common patterns by events (not `unknown`); the example is the first by run order and crop."""
    ev = events_of(rows)
    by = collections.defaultdict(list)
    for r in rows:
        by[r["rule"]].append(r)
    order = sorted((x for x in ev if x != "unknown"), key=lambda r: (-ev[r], -len(by[r]), r))[:k]
    out = []
    for rule in order:
        cands = [r for r in by[rule] if (r["truth_text"] or r["read_text"]) and r["kind"] not in ("ctx-clef", "ctx-key")] or by[rule]
        both = [r for r in cands if r["truth_text"] and r["read_text"]]
        cands = both or cands
        out.append((rule, ev[rule], len(by[rule]), sorted(cands, key=lambda r: (r["run"] != "sol-v6-dev", r["run"], r["crop"], str(r["event"])))[0]))
    return out


def line_text(run: str, crop: str, side: str, line) -> str:
    if line in ("", None):
        return ""
    p = SAMPLES / "ann" / f"{crop}.ann" if side == "truth" else RUN_DEFS[run][0] / f"{crop}.ann"
    lines = p.read_text(encoding="utf-8").splitlines()
    return lines[int(line) - 1].strip() if 0 < int(line) <= len(lines) else ""


def example_text(r: dict) -> str:
    """One real example: the crop, the truth line and the reading line of the difference."""
    if r["kind"] in ("ctx-clef", "ctx-key"):
        return f"`{r['crop']}`: {r['detail']}"
    run, crop = r["run"], r["crop"]
    tl = r["truth_line"] or (r["near_line"] if r["kind"] == "head-extra" else "")
    rl = r["read_line"] or (r["near_line"] if r["kind"] == "head-missing" else "")
    t, rd = line_text(run, crop, "truth", tl), line_text(run, crop, "read", rl)
    out = f"`{crop}` ({run}), truth line {tl or '-'} `{t or '-'}` vs read line {rl or '-'} `{rd or '-'}`"
    return out + (f"; {r['why']}" if r["why"] else "")


def report(per_run: dict[str, tuple[list[dict], dict]], out: Path, seed: int) -> str:
    L = [
        "# Rules of the .ann format ranked by the critical errors they cause (task 3.1.3.1)",
        "",
        "Written by `lab/llmview/rules_rank.py` (no LLM: code heuristics on the truth and the reading). Re-run it when a run grows:",
        "`PYTHONPATH=ocr taskset -c 16-31 uv run python -m lab.llmview.rules_rank` from `aitu-backend/`.",
        "",
        "- A row is one critical difference as the metric counts it (`Comparison.n_critical`): a head missing or extra, a sign, a figure or a puntillos wrong on a head,",
        "  a bar, a clef, an armadura or an octava line missing, extra or moved, the clef or the armadura of the ctx line. The sum of the rows of a run equals the `n_critical` of its metric (checked below).",
        "  Adorno (`gr`), size, tremolo, tie, grupo, column shifts, trinos and tuplet numbers are minor in the metric and are not rows.",
        "- An event groups what is one mistake: a head read at the wrong height is two rows (a head missing + a head extra), the heads of one unit with a wrong figure are one event, the marks of the first compas of a linea omitted together (clefs, key, repeat-start) are one event.",
        "- A rule is the part of `08-annotation-format.md` whose text the reading most likely broke. The classifier is a set of heuristics, not a judge: see the check at the end and its limits.",
        "",
        "## Per-run totals",
        "",
    ]
    L += _table(
        ["run", "answers read", "crops with a critical row", "critical rows (metric n_critical)", "rows classified", "unknown rows"],
        [
            [r, s["crops"], s["crops_critical"], s["n_critical"], s["rows"], sum(1 for x in rs if x["rule"] == "unknown")]
            for r, (rs, s) in per_run.items()
        ],
    )
    L.append("")
    head = ["rule", "critical rows", "events", "crops", "rows in the biggest crop", "share"]
    for run, (rs, s) in per_run.items():
        L += [f"## {run}", f"{s['crops']} answers, {s['rows']} critical rows in {s['crops_critical']} crops.", ""]
        t, n = rule_table(rs)
        L += _table(head, t) + [""]
    comb_runs = [r for r in COMBINED if r in per_run]
    comb = [x for r in comb_runs for x in per_run[r][0]]
    L += [f"## Combined ranking ({', '.join(comb_runs)})", ""]
    t, n = rule_table(comb)
    L += _table(["#"] + head, [[i + 1, *row] for i, row in enumerate(t)]) + [""]
    L += ["What the first rules of the ranking say in the format:", ""]
    L += [f"- `{rule}`: {RULES.get(rule, '')}" for rule, *_ in t[:12]]
    L.append("")
    L += ["### By kind of difference (combined)", ""]
    kinds = collections.Counter(r["kind"] for r in comb)
    L += _table(["kind", "rows", "share"], [[k, v, f"{100 * v / max(n, 1):.1f} %"] for k, v in kinds.most_common()]) + [""]
    sect = collections.Counter(r["rule"].split()[0].split("/")[0].split(".")[0] for r in comb)
    L += ["### By section of the format (combined; the first number of the rule id)", ""]
    L += _table(["section", "rows", "share"], [[k, v, f"{100 * v / max(n, 1):.1f} %"] for k, v in sorted(sect.items(), key=lambda kv: -kv[1])]) + [""]
    # the check
    allrows = [x for r in per_run for x in per_run[r][0]]
    sample = check_sample(allrows, seed)
    chk = out / "check.md"
    L += [f"## Check of the classifier (15 rows, seed {seed})", ""]
    if chk.is_file():
        L += [chk.read_text(encoding="utf-8").strip(), ""]
    else:
        L += ["(no hand check written yet: `--dump-check` prints the 15 rows to look at)", ""]
    # top 5
    top_runs = [r for r in TOP5_RUNS if r in per_run]
    L += [f"## Top 5 errors as text ({' + '.join(top_runs)}, by events)", ""]
    for i, (rule, e, nrows, ex) in enumerate(top_patterns([x for r in top_runs for x in per_run[r][0]]), 1):
        split = ", ".join(
            f"{r} {len({(x['crop'], x['event']) for x in per_run[r][0] if x['rule'] == rule})}" for r in top_runs
        )
        L += [f"{i}. **{rule}** ({e} events, {nrows} rows; events by run: {split}). Warning: {WARNINGS.get(rule, '')}", f"   Example: {example_text(ex)}.", ""]
    ok = all(s["rows"] == s["n_critical"] for _, s in per_run.values())
    L += ["## Check that the rows are the metric's critical differences", "", f"rows == `n_critical` in every run: {ok}.", ""]
    return "\n".join(L) + "\n", sample


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--run", action="append", choices=sorted(RUN_DEFS), help="only these runs (default: all four)")
    ap.add_argument("--check-seed", type=int, default=SEED)
    ap.add_argument("--dump-check", action="store_true", help="print the 15 check rows with their context and exit")
    a = ap.parse_args(argv)
    a.out.mkdir(parents=True, exist_ok=True)
    per_run: dict[str, tuple[list[dict], dict]] = {}
    for run in a.run or list(RUN_DEFS):
        rows, stats = run_rows(run)
        write_rows(run, rows, a.out)
        per_run[run] = (rows, stats)
        print(run, stats, file=sys.stderr)
    if a.dump_check:
        allrows = [x for r in per_run for x in per_run[r][0]]
        for i, r in enumerate(check_sample(allrows, a.check_seed), 1):
            print(f"=== {i}. {r['run']} {r['crop']} [{r['kind']}] rule={r['rule']}\n    why: {r['why']}\n    truth: {r['truth_text']}  | read: {r['read_text']}")
            tl, rl = r["truth_line"] or (r["near_line"] if r["kind"] == "head-extra" else ""), r["read_line"] or (r["near_line"] if r["kind"] == "head-missing" else "")
            print("  truth lines:\n" + context_lines(r["run"], r["crop"], "truth", tl))
            print("  read lines:\n" + context_lines(r["run"], r["crop"], "read", rl))
        return 0
    text, sample = report(per_run, a.out, a.check_seed)
    (a.out / "ranking.md").write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
