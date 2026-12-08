"""The free check: a code-only test of the durations of a crop's annotation (subphase 3.1.4).

`check(ann_text, crop_id) -> CheckResult` says one of three things:

- `ok=False`: a contradiction that no silencio can explain. `reasons` has one short line per rule that fired, with the compás
  and the lines of the annotation, for an LLM to act on (the repair call of 3.1.5).
- `ok=True, unknown=True`: nothing contradicts, but the durations are odd in a way that a silencio that the annotation leaves out
  (the format makes them optional) or a metre that the check cannot know may explain. `weak` has the lines. It is no proof either way.
- `ok=True, unknown=False`: nothing odd found. This is NOT a proof that the crop is right: signs, the heads of a chord, marks and a
  note that is missing inside a voice with silencios do not change the durations.

Code only: no image, no model, no GPU. The second pass (`aitu_ocr.second_pass`) puts every column of a compás in time from the
figures, the puntillos, the printed numbers and the grupos; the rules read that timeline and the annotation.

Rules that make a failure (STRONG):
- `overlap`: a note is still sounding when the next note of its voice starts (the note before it in its grupo, or the earlier
  note of the same pentagrama and stem side, ends after the column): a figure or puntillo too long, or a column too early;
- `annotation`: the validator of the format refuses a grupo (its figure and its líneas gruesas disagree, mixed stems...);
- `empty-staff`: the context names a pentagrama `X`/`Y` (the third pentagrama of the piano, an ossia) and the crop has no note in it;
- `metre-over`: with a metre given (`metre`, negras), a pentagrama adds up to more than the compás.

Rules that make `unknown` (WEAK; a hidden silencio or an unnumbered tuplet explains them):
- `conflict`: the second pass cannot place a column because its grupos and the notes before it end at different times;
- `grid`: the compás does not last a whole number of corcheas;
- `grupo`: the stems of a grupo with no printed number add up to a length that is not a whole number of corcheas;
- `metre-short`: with a metre given, no pentagrama fills the compás (not tested in the first compás of a línea 1: anacrusis).

Rule measured and left OFF: `staffs` (two pentagramas end at different times): a hand that rests is the usual reason.

The segmenter's `time_sig` is only a flag (a time signature is printed in the context zone); its value is not in the data, so by
itself the check does not know the metre. `infer_metres` votes one from the other crops of the same print; the dataset is too
sparse to measure it (summary.md), the metre rules are measured with the metre of the truth as an upper bound.
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

from aitu_ocr.annotation import AnnError, parse, resolve, validate
from aitu_ocr.annotation.model import Annotation
from aitu_ocr.second_pass.model import Problem
from aitu_ocr.second_pass.timing import onsets
from aitu_ocr.second_pass.walk import Walk

ZERO = Fraction(0)
STRONG = ("annotation", "empty-staff", "overlap", "metre-over")
WEAK = ("conflict", "grid", "grupo", "metre-short")
OFF = ("staffs",)
RULES = STRONG + WEAK + OFF
STAFF_SLACK = ZERO  # `staffs` (off): a pentagrama that ends this much (negras) before another one is not a failure


@dataclass
class CheckResult:
    ok: bool
    reasons: list[str] = field(default_factory=list)  # why it fails (strong rules)
    unknown: bool = False  # ok, but weak rules fired: no proof either way
    rules: list[str] = field(default_factory=list)  # the rules of the reasons, then of the weak lines
    weak: list[str] = field(default_factory=list)  # the lines of the weak rules (also when it fails)


@dataclass
class Signal:
    rule: str
    compas: int | None  # 1-based, None for the whole crop
    lines: tuple[int, int]
    text: str


@dataclass
class Compas:
    index: int  # 1-based
    start: Fraction
    end: Fraction
    fill: dict[str, Fraction]  # pentagrama -> where its last note ends, from the start of the compás
    cols: list
    lines: tuple[int, int]
    conflicts: list[Problem]

    @property
    def length(self) -> Fraction:
        return self.end - self.start


def q(x: Fraction) -> str:
    """Negras: `3`, `3/2`, `7/4`."""
    return str(x) if x.denominator != 1 else str(x.numerator)


# ------------------------------------------------------------------ the timeline


def analyse(ann: Annotation) -> tuple[list[Compas], Walk, list[Problem]]:
    problems: list[Problem] = []
    walk = Walk(problems)
    walk.run([(0, ann)])
    ends = onsets(walk.cols, walk.compases, walk.grupo_positions, problems)
    small = {s.name for s in ann.staves if s.small}
    names = [s.name for s in ann.staves if s.name not in small]
    out: list[Compas] = []
    start = ZERO
    for k, end in enumerate(ends):
        cols = [c for c in walk.cols if c.compas == k and c.t is not None and not c.grace]
        fill: dict[str, Fraction] = {}
        for c in cols:
            if c.rest is not None:  # a column of silencios: every pentagrama rests there
                for s in names:
                    fill[s] = max(fill.get(s, ZERO), c.t + c.rest - start)
                continue
            for u in c.units:
                if not u.grace and u.staff not in small:
                    fill[u.staff] = max(fill.get(u.staff, ZERO), u.end - start)
        lines = [c.line for c in cols if c.line]
        first, last = (min(lines), max(lines)) if lines else (0, 0)
        conflicts = [p for p in problems if p.kind == "time-conflict" and first <= (p.line or -1) <= last]
        if cols:
            out.append(Compas(len(out) + 1, start, end, fill, cols, (first, last), conflicts))
        start = end
    return out, walk, problems


# ------------------------------------------------------------------ the rules


def _span(c: Compas) -> str:
    a, b = c.lines
    return f"line {a}" if a == b else f"lines {a}-{b}"


def rule_annotation(ann, compases, walk, metre):
    out = []
    for p in validate(ann):
        if p.level == "error" and p.code in ("grupo-figure", "grupo-counts", "grupo-stem", "grupo-single"):
            out.append(Signal("annotation", None, (p.line or 0, p.line or 0), f"line {p.line}: {p.message}"))
    return out


def rule_conflict(ann, compases, walk, metre):
    out = []
    for c in compases:
        for p in c.conflicts:
            why = p.message.split(": the column is put")[0]
            out.append(
                Signal(
                    "conflict",
                    c.index,
                    (p.line or 0, p.line or 0),
                    f"line {p.line} (compás {c.index}): the durations around this column disagree: {why} "
                    "(negras from the start of the crop); check the figures, puntillos and numbers there",
                )
            )
    return out


def rule_staffs(ann, compases, walk, metre):
    out = []
    for c in compases:
        if len(c.fill) < 2:
            continue
        hi = max(c.fill.values())
        for s, v in c.fill.items():
            if hi - v > STAFF_SLACK:
                top = max(c.fill, key=c.fill.get)
                out.append(
                    Signal(
                        "staffs",
                        c.index,
                        c.lines,
                        f"compás {c.index} ({_span(c)}): {s} adds up to {q(v)} negras and {top} to {q(hi)}; "
                        f"one of them has a wrong figure or puntillo, or a column is missing or extra",
                    )
                )
                break
    return out


def rule_grid(ann, compases, walk, metre):
    out = []
    for c in compases:
        if (c.length * 2).denominator != 1:
            out.append(
                Signal(
                    "grid",
                    c.index,
                    c.lines,
                    f"compás {c.index} ({_span(c)}) lasts {q(c.length)} negras, not a whole number of corcheas; "
                    "check the figures, the puntillos and the printed numbers",
                )
            )
    return out


def rule_grupo(ann, compases, walk, metre):
    out = []
    by_beam: dict[int, list] = walk.grupo_positions
    for beam, stems in by_beam.items():
        total = sum((s[0].dur for s in stems), ZERO)
        if (total * 2).denominator != 1 and not any(u.tuplet for s in stems for u in s):
            lines = [s[0].col.line for s in stems if s[0].col.line]
            out.append(
                Signal(
                    "grupo",
                    None,
                    (min(lines, default=0), max(lines, default=0)),
                    f"lines {min(lines, default=0)}-{max(lines, default=0)}: the grupo adds up to {q(total)} negras, "
                    "not a whole number of corcheas; check its figures and puntillos",
                )
            )
    return out


def rule_empty_staff(ann, compases, walk, metre):
    """A pentagrama of the third kind (`X`, `Y`: the third pentagrama of the piano, an ossia) that the context names and that has
    no note in the whole crop: a reader that does not know that pentagrama leaves it empty. A hand (`U`, `L`) may rest a whole
    compás, so those are not tested."""
    used = {st for col in ann.columns for st in col.parts}
    out = []
    for s in ann.staves:
        if s.name in ("X", "Y") and s.name not in used and ann.columns:
            out.append(
                Signal(
                    "empty-staff",
                    None,
                    (0, 0),
                    f"the context names the pentagrama {s.name} and the crop has no note in it; read it again "
                    f"(its notes are written as `{s.name}: ...`)",
                )
            )
    return out


def rule_overlap(ann, compases, walk, metre):
    """A note that is still sounding when the next note of its voice starts: its grupo before it or the earlier note of the
    same pentagrama and stem side ends after the column of the note. No silencio can explain it."""
    out = []
    for c in compases:
        for col in c.cols:
            if col.rest is not None:
                continue
            for u in col.units:
                if u.grace or u.staff not in c.fill:
                    continue
                late = None
                if u.beam is not None:
                    stems = walk.grupo_positions[u.beam]
                    k = next(i for i, s in enumerate(stems) if u in s)
                    if k > 0 and stems[k - 1][0].col.t is not None:
                        e = stems[k - 1][0].end
                        if e > col.t:
                            late = e
                if late is None and u.unit.stem is not None:
                    for e_col in reversed(c.cols):
                        if e_col.t is None or e_col.t >= col.t or e_col.rest is not None:
                            continue
                        same = [v for v in e_col.units if v.staff == u.staff and not v.grace and v.unit.stem == u.unit.stem]
                        if same:
                            e = min(v.end for v in same)
                            if e > col.t:
                                late = e
                            break
                if late is not None:
                    out.append(
                        Signal(
                            "overlap",
                            c.index,
                            (col.line or 0, col.line or 0),
                            f"line {col.line} (compás {c.index}): {u.staff} starts at {q(col.t - c.start)} but the note before it "
                            f"in its grupo or voice lasts until {q(late - c.start)} (negras from the start of the compás)",
                        )
                    )
    return out


def rule_metre_over(ann, compases, walk, metre):
    if metre is None:
        return []
    out = []
    for c in compases:
        if max(c.fill.values(), default=ZERO) > metre:
            top = max(c.fill, key=c.fill.get)
            out.append(
                Signal(
                    "metre-over",
                    c.index,
                    c.lines,
                    f"compás {c.index} ({_span(c)}): {top} adds up to {q(c.fill[top])} negras, more than the {q(metre)} "
                    "of the compás",
                )
            )
    return out


def rule_metre_short(ann, compases, walk, metre):
    if metre is None:
        return []
    out = []
    for c in compases:
        if c.fill and max(c.fill.values()) < metre:
            out.append(
                Signal(
                    "metre-short",
                    c.index,
                    c.lines,
                    f"compás {c.index} ({_span(c)}): its notes add up to {q(max(c.fill.values()))} negras, less than the "
                    f"{q(metre)} of the compás",
                )
            )
    return out


RULE_FUNCS = {
    "annotation": rule_annotation,
    "conflict": rule_conflict,
    "staffs": rule_staffs,
    "grid": rule_grid,
    "grupo": rule_grupo,
    "empty-staff": rule_empty_staff,
    "overlap": rule_overlap,
    "metre-over": rule_metre_over,
    "metre-short": rule_metre_short,
}


def signals(ann_text: str, metre: Fraction | None = None) -> tuple[list[Signal] | None, str | None]:
    """Every signal of every rule (enabled or not), or (None, the parse error)."""
    try:
        ann = resolve(parse(ann_text))
    except AnnError as exc:
        return None, str(exc)
    compases, walk, _ = analyse(ann)
    out: list[Signal] = []
    for name in RULES:
        out.extend(RULE_FUNCS[name](ann, compases, walk, metre))
    return out, None


def parse_crop_id(crop_id: str) -> tuple[str, int, int, list[int]] | None:
    """`<pdf>__p0148__l4__c7` or `...__c1-2` -> (pdf, page, linea, compases); None when it does not look like one."""
    m = re.match(r"^(.*)__p(\d+)__l(\d+)__c(\d+)(?:-(\d+))?$", crop_id)
    if not m:
        return None
    a, b = int(m.group(4)), int(m.group(5) or m.group(4))
    return m.group(1), int(m.group(2)), int(m.group(3)), list(range(a, b + 1))


def clean_compases(ann_text: str) -> list[Fraction]:
    """The lengths of the compases of one annotation that look like a full compás: two or more pentagramas that end together,
    a whole number of corcheas, no overlap or conflict in the crop. These are the votes for the metre."""
    sigs, err = signals(ann_text)
    if sigs is None or any(x.rule in ("overlap", "conflict", "annotation") for x in sigs):
        return []
    compases, _, _ = analyse(resolve(parse(ann_text)))
    return [
        c.length
        for c in compases
        if len(c.fill) >= 2 and len(set(c.fill.values())) == 1 and (c.length * 2).denominator == 1
    ]


def infer_metres(
    texts: dict[str, str],
    extra: dict[str, str] | None = None,
    window: int = 2,
    min_votes: int = 3,
    min_share: float = 0.6,
) -> dict[str, Fraction]:
    """The metre (negras per compás) of each crop by vote: the clean compases of the OTHER crops of the same print within
    `window` pages. `extra` are more annotations to vote with (crops of the same pieces read before). A crop with too few votes
    or no clear winner is left out (the metre is unknown)."""
    votes: dict[str, list[tuple[int, int, Fraction]]] = defaultdict(list)  # pdf -> (page, tag, length)
    for tag, group in enumerate((texts, extra or {})):
        for cid, text in group.items():
            info = parse_crop_id(cid)
            if info is None:
                continue
            try:
                lens = clean_compases(text)
            except Exception:
                continue
            for ln in lens:
                votes[info[0]].append((info[1], hash(cid), ln))
    out: dict[str, Fraction] = {}
    for cid in texts:
        info = parse_crop_id(cid)
        if info is None:
            continue
        pdf, page = info[0], info[1]
        c = Counter(ln for pg, h, ln in votes[pdf] if abs(pg - page) <= window and h != hash(cid))
        n = sum(c.values())
        if n < min_votes:
            continue
        best, k = c.most_common(1)[0]
        if k / n >= min_share:
            out[cid] = best
    return out


def check(
    ann_text: str,
    crop_id: str | None = None,
    metre: Fraction | None = None,
    weak_fails: bool = False,
    rules: tuple[str, ...] | None = None,
) -> CheckResult:
    """The free check of one annotation. `metre`: the length of a compás in negras when known (None: unknown); `weak_fails`:
    count the weak rules as failures; `rules`: only these rules (for measuring)."""
    sigs, err = signals(ann_text, metre)
    if sigs is None:
        return CheckResult(False, [f"the annotation does not parse: {err}"], False, ["parse"])
    info = parse_crop_id(crop_id) if crop_id else None
    if info is not None and info[2] == 1 and 1 in info[3]:  # the first compás of a línea 1: it may be an anacrusis
        sigs = [x for x in sigs if not (x.rule == "metre-short" and x.compas == 1)]
    use = set(STRONG + WEAK) if rules is None else set(rules)
    sigs = [x for x in sigs if x.rule in use]
    strong = [x for x in sigs if x.rule in STRONG or (weak_fails and x.rule in WEAK) or x.rule in OFF]
    weak = [x for x in sigs if x.rule in WEAK]
    return CheckResult(
        ok=not strong,
        reasons=[x.text for x in strong],
        unknown=bool(weak) and not strong,
        rules=[x.rule for x in strong] + [x.rule for x in weak if x not in strong],
        weak=[x.text for x in weak],
    )


# ------------------------------------------------------------------ measuring on a run folder

OCR = Path(__file__).resolve().parents[2]
SAMPLES = OCR / "dataset" / "samples"
RUNS = Path("/mnt/ssd2/aimpromptu/ocr/runs")
#: reading name -> (folder of the `<crop id>.ann` files, split)
READINGS = {
    "truth-dev": (SAMPLES / "ann", "dev"),
    "truth-val": (SAMPLES / "ann", "val"),
    "e00c-dev": (RUNS / "phase31-e00c-dev/dev/ann", "dev"),
    "e00c-val": (RUNS / "e00c-val-w4b/val/ann", "val"),
    "try2-val": (RUNS / "mixed-try2-hints-val/val/ann", "val"),
}
KINDS = ("figure", "missing unit", "missing head", "extra unit", "extra head", "sign", "other")
TIMING_KINDS = ("figure", "missing unit", "extra unit")


def critical_kinds(truth_text: str, read_text: str) -> Counter:
    """The kinds of the critical differences of a reading (metrics `compare`, severity rule of 3.1.1): `figure` (figure or
    puntillos), `missing unit` / `missing head` (every head of a truth unit missing / some heads of a chord), `extra unit` /
    `extra head` likewise, `sign`, `other` (a mark, the context, a nota de adorno, an unreadable reading)."""
    from aitu_ocr.metrics import compare

    c = compare(truth_text, read_text)
    k: Counter = Counter()
    units: dict[tuple, list] = defaultdict(list)
    for h in c.heads:
        units[(h.truth.column, h.truth.staff, h.truth.unit)].append(h)
    for hs in units.values():
        miss = [h for h in hs if h.partner is None]
        if miss:
            k["missing unit" if len(miss) == len(hs) else "missing head"] += len(miss)
        for h in hs:
            if h.partner is not None:
                for kind in h.critical:
                    k["figure" if kind in ("figure", "puntillos") else "sign" if kind == "sign" else "other"] += 1
    extra: Counter = Counter()
    for h in c.extra_heads_critical:
        extra[(h.column, h.staff, h.unit)] += 1
    for key, n in extra.items():
        size = len(c.read.columns[key[0]].parts[key[1]][key[2]].heads)
        k["extra unit" if n >= size else "extra head"] += n
    k["other"] += sum(1 for i in c.items if i.severity == "critical")
    k["other"] += int(c.context_clef_differs) + int(c.context_key_differs) + int(c.unreadable)
    return +k


def _splits(path: Path) -> dict[str, str]:
    with open(path, newline="") as f:
        return {r["crop"]: r["split"] for r in csv.DictReader(f)}


def run_reading(
    ann_dir: Path,
    split: str,
    truth_dir: Path = SAMPLES / "ann",
    splits_csv: Path = SAMPLES / "splits-3.1.csv",
    metre_mode: str = "none",
    vote_extra_dir: Path | None = None,
    is_truth: bool = False,
) -> list[dict]:
    """The check on every crop of `split` that the folder has (and that has a truth). One dict per crop."""
    if split not in ("dev", "val"):
        raise SystemExit("only the splits dev and val are read (never test)")
    splits = _splits(splits_csv)
    texts: dict[str, str] = {}
    for cid, sp in splits.items():
        if sp != split:
            continue
        a, t = ann_dir / f"{cid}.ann", truth_dir / f"{cid}.ann"
        if a.is_file() and t.is_file():
            texts[cid] = a.read_text(encoding="utf-8")
    metres: dict[str, Fraction] = {}
    if metre_mode == "oracle":  # an upper bound: the length of the first compás of the truth
        for cid in texts:
            try:
                cs, _, _ = analyse(resolve(parse((truth_dir / f"{cid}.ann").read_text(encoding="utf-8"))))
            except AnnError:
                continue
            if cs:
                metres[cid] = cs[0].length
    elif metre_mode == "vote":
        extra = {}
        if vote_extra_dir is not None:
            extra = {p.stem: p.read_text(encoding="utf-8") for p in sorted(Path(vote_extra_dir).glob("*.ann"))}
        metres = infer_metres(texts, extra)
    rows = []
    for cid, text in texts.items():
        r = check(text, cid, metres.get(cid))
        weak_rules = sorted({x for x in r.rules if x in WEAK})
        strong_rules = sorted({x for x in r.rules if x not in WEAK})
        row = {
            "crop": cid,
            "ok": int(r.ok),
            "unknown": int(r.unknown),
            "tier": "fail" if not r.ok else "unknown" if r.unknown else "ok",
            "metre": str(metres[cid]) if cid in metres else "",
            "strong_rules": " ".join(strong_rules),
            "weak_rules": " ".join(weak_rules),
            "reasons": " | ".join(r.reasons or r.weak),
        }
        if is_truth:
            row.update(has_critical=0, critical_kinds="")
        else:
            try:
                k = critical_kinds((truth_dir / f"{cid}.ann").read_text(encoding="utf-8"), text)
            except Exception as exc:  # a reading that breaks the metric is a critical error
                k = Counter({"other": 1})
            row.update(has_critical=int(bool(k)), critical_kinds=" ".join(sorted(k)))
        rows.append(row)
    return rows


FIELDS = ("crop", "ok", "unknown", "tier", "has_critical", "critical_kinds", "strong_rules", "weak_rules", "metre", "reasons")


def write_csv(rows: list[dict], path: Path) -> None:
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, FIELDS)
        w.writeheader()
        w.writerows(rows)


def _pct(a: int, b: int) -> str:
    return f"{a}/{b} = {100 * a / b:.0f}%" if b else "-"


def table(name: str, rows: list[dict]) -> str:
    """The markdown table of one reading: the tiers, the recall by kind, the false alarms."""
    n = len(rows)
    tiers = Counter(r["tier"] for r in rows)
    crit = [r for r in rows if r["has_critical"]]
    right = [r for r in rows if not r["has_critical"]]
    out = [f"### {name}: {n} crops, {len(crit)} with a critical error", ""]
    if not crit:  # a truth: every flag is a false alarm or a truth error
        out.append(f"fail {tiers['fail']} ({_pct(tiers['fail'], n)}), unknown {tiers['unknown']} ({_pct(tiers['unknown'], n)}), "
                   f"ok {tiers['ok']}.")
        return "\n".join(out) + "\n"
    f_in = lambda rs, t: sum(1 for r in rs if r["tier"] in t)  # noqa: E731
    out += [
        "| | crops | fail | unknown | ok |",
        "|---|---|---|---|---|",
        f"| all | {n} | {tiers['fail']} | {tiers['unknown']} | {tiers['ok']} |",
        f"| with a critical error | {len(crit)} | {f_in(crit, ('fail',))} | {f_in(crit, ('unknown',))} | {f_in(crit, ('ok',))} |",
        f"| no critical error | {len(right)} | {f_in(right, ('fail',))} | {f_in(right, ('unknown',))} | {f_in(right, ('ok',))} |",
        "",
        f"- recall (critical crops that fail): {_pct(f_in(crit, ('fail',)), len(crit))}; "
        f"that fail or are unknown: {_pct(f_in(crit, ('fail', 'unknown')), len(crit))}",
        f"- false alarm rate (right crops that fail): {_pct(f_in(right, ('fail',)), len(right))}; "
        f"unknown: {_pct(f_in(right, ('unknown',)), len(right))}; share unknown over all crops: {_pct(tiers['unknown'], n)}",
        f"- crops with a critical error among the `ok` crops: {_pct(f_in(crit, ('ok',)), tiers['ok'])} "
        f"(among `fail`: {_pct(f_in(crit, ('fail',)), tiers['fail'])})",
        "",
        "| critical kind of the crop | crops | fail | fail or unknown |",
        "|---|---|---|---|",
    ]
    for kind in KINDS:
        rs = [r for r in crit if kind in _kinds(r)]
        out.append(f"| {kind} | {len(rs)} | {_pct(f_in(rs, ('fail',)), len(rs))} | {_pct(f_in(rs, ('fail', 'unknown')), len(rs))} |")
    rs = [r for r in crit if any(k in TIMING_KINDS for k in _kinds(r))]
    out.append(f"| any of figure, missing unit, extra unit | {len(rs)} | {_pct(f_in(rs, ('fail',)), len(rs))} | {_pct(f_in(rs, ('fail', 'unknown')), len(rs))} |")
    return "\n".join(out) + "\n"


def _kinds(r: dict) -> list[str]:
    s = r["critical_kinds"]
    return [k for k in KINDS if k in s]


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="The free check of the durations of a run folder (3.1.4)")
    ap.add_argument("--ann-dir", type=Path, help="folder with <crop id>.ann files")
    ap.add_argument("--split", choices=("dev", "val"))
    ap.add_argument("--out", type=Path, help="CSV to write (one row per crop)")
    ap.add_argument("--truth-dir", type=Path, default=SAMPLES / "ann")
    ap.add_argument("--splits", type=Path, default=SAMPLES / "splits-3.1.csv")
    ap.add_argument("--metre", choices=("none", "oracle", "vote"), default="none")
    ap.add_argument("--vote-extra-dir", type=Path)
    ap.add_argument("--truth", action="store_true", help="the folder is the ground truth itself")
    ap.add_argument("--all", type=Path, metavar="OUT_DIR", help="every reading of READINGS: CSVs and tables.md in OUT_DIR")
    ap.add_argument("--rules", help="space separated rules (default: the strong and the weak ones)")
    a = ap.parse_args(argv)
    if a.all:
        a.all.mkdir(parents=True, exist_ok=True)
        md = []
        for name, (d, sp) in READINGS.items():
            rows = run_reading(d, sp, a.truth_dir, a.splits, a.metre, a.vote_extra_dir, is_truth=name.startswith("truth"))
            suffix = "" if a.metre == "none" else f"-metre-{a.metre}"
            write_csv(rows, a.all / f"{name}{suffix}.csv")
            md.append(table(name, rows))
        (a.all / f"tables{'' if a.metre == 'none' else '-metre-' + a.metre}.md").write_text("\n".join(md), encoding="utf-8")
        print("\n".join(md))
        return
    if not (a.ann_dir and a.split and a.out):
        ap.error("--ann-dir, --split and --out are needed (or --all)")
    rows = run_reading(a.ann_dir, a.split, a.truth_dir, a.splits, a.metre, a.vote_extra_dir, is_truth=a.truth)
    write_csv(rows, a.out)
    print(table(a.ann_dir.name, rows))


if __name__ == "__main__":
    main(sys.argv[1:])
