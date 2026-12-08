"""The anatomy of the red: every difference between a truth and a reading as one row, with a kind and a proposed severity.

    PYTHONPATH=ocr:src python -m lab.truth_audit.anatomy --run mixed-try2-hints-val --run e00c-val-w4b \
        --out /mnt/ssd2/aimpromptu/ocr/runs/phase3.1/anatomy/

`--run NAME` reads the folder `<runs>/NAME/val/ann/<crop>.ann` (`--run truth-self` compares each truth with itself: the
proof of the tool). Writes, in `--out`: `<run>.diffs.csv`, `<run>.crops.csv`, `summary.md`, `anatomy60.txt`, `audit80.txt`.

Severity (proposed): `critical` changes what is played; `minor` is only the drawing (or, for a grupo, the cascade of the
metric). The comparison is `aitu_ocr.metrics.compare.compare` (not changed here). On top of it:

- a **column shift**: an unmatched truth head and an unmatched read head with the same staff and place whose read column
  lies between the read columns aligned with the truth columns before and after the truth head's column (both ends
  included, the column aligned with the truth head's own column excluded) are paired one to one and reported as one
  `column / split-or-merge` row (the order of the notes does not change); their field differences are still reported;
- `grupo` rows get one subkind: figure-also-wrong, membership, own-unit, own-counts, own-stem, cascade (always minor).
"""

from __future__ import annotations

import argparse
import collections
import csv
import json
import random
from dataclasses import dataclass, field
from pathlib import Path

from aitu_ocr.metrics.compare import Comparison, HeadRef, _Side, compare
from aitu_ocr.metrics.scores import accuracy_strict as accuracy

ROOT = Path(__file__).resolve().parents[2]
SAMPLES = ROOT / "dataset" / "samples"
RUNS = Path("/mnt/ssd2/aimpromptu/ocr/runs")
SEED = 20261207
ADORNO = ("gr", "gr/")
COLUMNS = (
    "crop", "kind", "subkind", "severity", "staff", "truth_text", "read_text", "truth_column", "read_column", "detail",
)
HEAD_KINDS = ("head-missing", "head-extra", "column", "sign", "figure", "puntillos", "tie", "size", "grupo")


@dataclass
class Row:
    crop: str
    kind: str
    subkind: str
    severity: str
    staff: str | None = None
    truth_text: str = ""
    read_text: str = ""
    truth_column: int | str = ""
    read_column: int | str = ""
    detail: str = ""

    def as_list(self) -> list:
        return [getattr(self, c) for c in COLUMNS]


@dataclass
class Stats:
    """Counts of the heads of one crop (for the share of heads wrong only by grupo)."""

    heads_truth: int = 0
    heads_wrong: int = 0  # not right (missing or with a field wrong)
    only_grupo: int = 0
    only_grupo_by: collections.Counter = field(default_factory=collections.Counter)
    column_pairs: int = 0


# ---------------------------------------------------------------- texts


def _unit_text(S: _Side, ref: HeadRef) -> str:
    unit = S.units[(ref.column, ref.staff, ref.unit)]
    s = f"{ref.text}:{unit.figure}{'.' * unit.dots}"
    if unit.size:
        s += f" {unit.size}"
    if unit.stem:
        s += f" {unit.stem}"
    if unit.grupo is not None:
        s += f" b{unit.grupo}" + (f"={unit.counts[0]}/{unit.counts[1]}" if unit.counts else "")
    return s


def _size_kind(a: str | None, b: str | None) -> tuple[str, str]:
    if (a in ADORNO) != (b in ADORNO):
        return "adorno-vs-normal", "critical"
    if a in ADORNO and b in ADORNO:
        return "gr-vs-gr/", "minor"
    return "sm-vs-normal", "minor"


# ---------------------------------------------------------------- one crop


def analyse(crop: str, truth: str, read: str) -> tuple[list[Row], Stats, dict]:
    """Every difference of one crop as rows, the head counts, and `info` (the comparison and the strict accuracy)."""
    c = compare(truth, read)
    strict = accuracy(c)
    info = {"strict": strict, "comparison": c}
    if c.unreadable:
        return [Row(crop, "unreadable", "", "critical", detail=c.read_error or "")], Stats(heads_truth=len(c.heads)), info
    T, R = _Side(c.truth), _Side(c.read)
    tid = {(h.ref.column, h.ref.staff, h.ref.unit, h.ref.head): h.id for h in T.heads}
    rid = {(h.ref.column, h.ref.staff, h.ref.unit, h.ref.head): h.id for h in R.heads}

    def rkey(r: HeadRef) -> int:
        return rid[(r.column, r.staff, r.unit, r.head)]

    hmap: dict[int, int] = {}  # matched by the metric
    for h in c.heads:
        if h.read is not None:
            hmap[tid[(h.truth.column, h.truth.staff, h.truth.unit, h.truth.head)]] = rkey(h.read)
    matched_r = set(hmap.values())
    un_t = [h.id for h in T.heads if h.id not in hmap]
    un_r = [h.id for h in R.heads if h.id not in matched_r]

    # ---- the column shift
    pairs = c.pairs
    t_cols = [t for t, _ in pairs]
    aligned = dict(pairs)
    shift: dict[int, int] = {}
    used_r: set[int] = set()
    for t in un_t:
        th = T.heads[t]
        tc = th.ref.column
        before = [r for tt, r in pairs if tt < tc]
        after = [r for tt, r in pairs if tt > tc]
        lo = before[-1] if before else -1
        hi = after[0] if after else 10**9
        base = aligned.get(tc, lo if before else hi if after else 0)
        best = None
        for r in un_r:
            rh = R.heads[r]
            if r in used_r or rh.key != th.key or rh.ref.staff != th.ref.staff:
                continue
            rc = rh.ref.column
            if not (lo <= rc <= hi) or rc == aligned.get(tc):
                continue
            cost = (abs(rc - base), -_like(th, rh), rc)
            if best is None or cost < best[0]:
                best = (cost, r)
        if best is not None:
            shift[t] = best[1]
            used_r.add(best[1])
    ext = dict(hmap)
    ext.update(shift)
    stats = Stats(heads_truth=len(T.heads), column_pairs=len(shift))
    rows: list[Row] = []

    def head_row(kind, sub, sev, th: _H, rh: _H | None, detail="") -> Row:
        return Row(
            crop, kind, sub, sev, th.ref.staff if th else rh.ref.staff,
            _unit_text(T, th.ref) if th else "", _unit_text(R, rh.ref) if rh else "",
            th.ref.column if th else "", rh.ref.column if rh else "", detail,
        )

    def field_rows(th, rh, fields: list[str], only: bool) -> None:
        tu, ru = th.unit, rh.unit
        for f in fields:
            if f == "sign":
                rows.append(head_row("sign", "", "critical", th, rh, f"sign {th.sign or '-'} -> {rh.sign or '-'}"))
            elif f == "figure":
                rows.append(head_row("figure", "", "critical", th, rh, f"figure {tu.figure} -> {ru.figure}"))
            elif f == "puntillos":
                rows.append(head_row("puntillos", "", "critical", th, rh, f"puntillos {tu.dots} -> {ru.dots}"))
            elif f == "tie":
                rows.append(head_row("tie", "", "minor", th, rh, f"tie {th.tie} -> {rh.tie}"))
            elif f == "size":
                sub, sev = _size_kind(tu.size, ru.size)
                rows.append(head_row("size", sub, sev, th, rh, f"size {tu.size or '-'} -> {ru.size or '-'}"))

    # ---- missing, extra, column shifts
    for t in un_t:
        th = T.heads[t]
        if t in shift:
            rh = R.heads[shift[t]]
            rows.append(
                head_row(
                    "column", "split-or-merge", "minor", th, rh,
                    f"column {th.ref.column} -> {rh.ref.column} (lines {th.ref.line} / {rh.ref.line})",
                )
            )
            stats.heads_wrong += 1
            fields = [
                f for f, diff in (
                    ("sign", th.sign != rh.sign), ("figure", th.unit.figure != rh.unit.figure),
                    ("puntillos", th.unit.dots != rh.unit.dots), ("size", th.unit.size != rh.unit.size),
                    ("tie", th.tie != rh.tie),
                ) if diff
            ]
            field_rows(th, rh, fields, False)
        else:
            stats.heads_wrong += 1
            rows.append(head_row("head-missing", "", "critical", th, None, f"line {th.ref.line}"))
    for r in un_r:
        if r not in used_r:
            rh = R.heads[r]
            rows.append(head_row("head-extra", "", "critical", None, rh, f"line {rh.ref.line}"))

    # ---- matched heads
    res_by_t = {tid[(h.truth.column, h.truth.staff, h.truth.unit, h.truth.head)]: h for h in c.heads}
    for t, r in hmap.items():
        res = res_by_t[t]
        if not res.fields:
            continue
        th, rh = T.heads[t], R.heads[r]
        stats.heads_wrong += 1
        field_rows(th, rh, [f for f in res.fields if f != "grupo"], False)
        if "grupo" in res.fields:
            sub, detail = _grupo_kind(T, R, th, rh, ext, res.fields)
            rows.append(head_row("grupo", sub, "minor", th, rh, detail))
            if res.fields == ["grupo"]:
                stats.only_grupo += 1
                stats.only_grupo_by[sub] += 1

    rows.extend(_mark_rows(crop, c))
    return rows, stats, info


def _like(t, r) -> int:
    return sum((t.sign == r.sign, t.unit.figure == r.unit.figure, t.unit.dots == r.unit.dots,
                t.unit.size == r.unit.size, t.tie == r.tie, t.unit.stem == r.unit.stem))


def _grupo_heads(S: _Side, groups: set[int]) -> set[int]:
    return {h for g in groups for u in S.grupos.get(g, []) for h in u[0]}


def _grupo_kind(T: _Side, R: _Side, th, rh, ext: dict[int, int], fields: list[str]) -> tuple[str, str]:
    """The one subkind of a head whose `grupo` field is wrong, and a detail."""
    if "figure" in fields or "puntillos" in fields:
        return "figure-also-wrong", "the head's figure or puntillos is wrong too"
    s_t = _grupo_heads(T, T.head_grupos.get(th.id, set()))
    s_r = _grupo_heads(R, R.head_grupos.get(rh.id, set()))
    mapped = {ext[x] for x in s_t if x in ext}
    only_t = [x for x in s_t if x not in ext or ext[x] not in s_r]
    only_r = [y for y in s_r if y not in mapped]
    if only_t or only_r:
        return "membership", f"{len(only_t)} heads only in the truth grupo, {len(only_r)} only in the read grupo ({len(s_t)} / {len(s_r)} heads)"
    tu = T.units[(th.ref.column, th.ref.staff, th.ref.unit)]
    ru = R.units[(rh.ref.column, rh.ref.staff, rh.ref.unit)]
    t_unit = {ext.get(x) for x in T.unit_heads[(th.ref.column, th.ref.staff, th.ref.unit)]}
    r_unit = set(R.unit_heads[(rh.ref.column, rh.ref.staff, rh.ref.unit)])
    if t_unit != r_unit:
        return "own-unit", "the heads of its own unit are not the same (a stem split or merged)"
    if tu.counts != ru.counts:
        extra = f"; stem {tu.stem} -> {ru.stem}" if tu.stem != ru.stem else ""
        return "own-counts", f"counts {tu.counts} -> {ru.counts}{extra}"
    if tu.stem != ru.stem:
        return "own-stem", f"stem {tu.stem} -> {ru.stem}"
    return "cascade", "its own unit is right; another unit of its grupo is wrong"


# ---------------------------------------------------------------- mark items


def _mark_rows(crop: str, c: Comparison) -> list[Row]:
    rows: list[Row] = []
    for it in c.items:
        if it.state == "right":
            continue
        ref = it.truth or it.read
        reason = it.reason or ""
        sub, sev = it.state, "critical"
        if it.kind == "bar":
            if it.state == "wrong":
                if reason.startswith("moved"):
                    sub, sev = "moved", "critical"
                else:
                    sub, sev = "bar-kind", "minor"
        elif it.kind == "trino":
            if it.state == "wrong":
                if "the sign" in reason:
                    sub, sev = "wrong-sign", "critical"
                elif "instead of" in reason:
                    sub, sev = "wrong-kind", "minor"
                else:
                    sub, sev = "zzend", "minor"
        elif it.kind == "zzend":
            sev = "minor"
        elif it.kind == "number":
            if it.state == "wrong":
                sub = "covers" if "the number" not in reason else "wrong-n"
        gap = lambda x: x.gaps[0] if x is not None and x.gaps else ""  # noqa: E731
        rows.append(
            Row(
                crop, it.kind, sub, sev, ref.staff,
                it.truth.text if it.truth else "", it.read.text if it.read else "",
                gap(it.truth), gap(it.read), reason,
            )
        )
    return rows


# ---------------------------------------------------------------- the runs


def val_crops() -> list[str]:
    out = []
    for r in csv.DictReader(open(SAMPLES / "splits.csv")):
        if r["split"] == "val" and (SAMPLES / "ann" / f"{r['crop']}.ann").is_file():
            out.append(r["crop"])
    return sorted(out)


def crop_sections() -> dict[str, list[tuple[str, str]]]:
    """crop -> [(section, subsection)] in the order of samples.jsonl (all the samples, accepted or not)."""
    out: dict[str, list[tuple[str, str]]] = {}
    for line in open(SAMPLES / "samples.jsonl"):
        s = json.loads(line)
        out.setdefault(s["crop"], []).append((s["section"], s["subsection"]))
    return out


def reading(run: str, crop: str, truth: str) -> tuple[str, bool]:
    """(text, missing). A missing reading is an empty reading (the context of the truth, no lines)."""
    if run == "truth-self":
        return truth, False
    p = RUNS / run / "val" / "ann" / f"{crop}.ann"
    if p.is_file():
        return p.read_text(encoding="utf-8"), False
    return "\n".join(truth.splitlines()[:2]) + "\n", True


def analyse_run(run: str, crops: list[str]):
    """{crop: (rows, stats, info)} and the number of missing readings."""
    out = {}
    missing = 0
    for crop in crops:
        truth = (SAMPLES / "ann" / f"{crop}.ann").read_text(encoding="utf-8")
        text, gone = reading(run, crop, truth)
        missing += gone
        out[crop] = analyse(crop, truth, text)
    return out, missing


def crop_class(rows: list[Row]) -> str:
    if any(r.severity == "critical" for r in rows):
        return "critical"
    return "minor-only" if rows else "right"


def write_run(run: str, res: dict, secs: dict, out: Path) -> None:
    with open(out / f"{run}.diffs.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(COLUMNS)
        for crop in sorted(res):
            for r in res[crop][0]:
                w.writerow(r.as_list())
    with open(out / f"{run}.crops.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["crop", "sections", "subsections", "strict_right", "critical_errors", "minor_errors", "class"])
        for crop in sorted(res):
            rows, _, info = res[crop]
            ss = secs.get(crop, [])
            sections = list(dict.fromkeys(s for s, _ in ss))
            subs = list(dict.fromkeys(f"{s}/{ss_}" for s, ss_ in ss))
            w.writerow([
                crop, "|".join(sections), "|".join(subs), info["strict"],
                sum(r.severity == "critical" for r in rows), sum(r.severity == "minor" for r in rows), crop_class(rows),
            ])


# ---------------------------------------------------------------- the lists


def pick_anatomy(run: str, res: dict, secs: dict, n: int = 30) -> list[str]:
    """Crops with a difference, worst subsections first, one per subsection round robin."""
    path = RUNS / run / "val" / "metrics.json"
    acc: dict[tuple[str, str], float] = {}
    if path.is_file():
        for s, d in json.loads(path.read_text())["subsections"].items():
            for ss, v in d.items():
                acc[(s, ss)] = v["accuracy"]
    pools: dict[tuple[str, str], list[str]] = {}
    for crop in sorted(res):
        if not res[crop][0]:
            continue
        for key in dict.fromkeys(secs.get(crop, [])):
            pools.setdefault(key, []).append(crop)
    order = sorted(pools, key=lambda k: (acc.get(k, 1.0), k))
    rng = random.Random(f"{SEED}-{run}")
    picked: list[str] = []
    while len(picked) < n and any(pools[k] for k in order):
        for k in order:
            pool = [x for x in pools[k] if x not in picked]
            pools[k] = pool
            if pool and len(picked) < n:
                picked.append(rng.choice(pool))
    return picked


def pick_audit(res: dict, secs: dict, crops: list[str], total: int = 80) -> list[tuple[str, str]]:
    """[(crop, tag)]: every critical crop, then the others stratified by the first section."""
    critical = [c for c in crops if crop_class(res[c][0]) == "critical"]
    out = [(c, "# critical") for c in critical]
    if len(critical) >= total:
        return out
    fill = total - len(critical)
    rest = [c for c in crops if c not in set(critical)]
    by_sec: dict[str, list[str]] = {}
    for c in rest:
        by_sec.setdefault(secs[c][0][0], []).append(c)
    names = sorted(by_sec)
    fill = min(fill, len(rest))
    ideal = {s: fill * len(by_sec[s]) / len(rest) for s in names}
    if fill < len(names):  # fewer places than sections: one each for the largest sections
        top = sorted(names, key=lambda s: (-len(by_sec[s]), s))[:fill]
        q = {s: int(s in top) for s in names}
    else:
        q = {s: min(len(by_sec[s]), max(1, int(ideal[s]))) for s in names}
    while sum(q.values()) < fill:
        s = max((s for s in names if q[s] < len(by_sec[s])), key=lambda s: (ideal[s] - q[s], len(by_sec[s])))
        q[s] += 1
    while sum(q.values()) > fill:
        s = max((s for s in names if q[s] > 1), key=lambda s: (q[s] - ideal[s], q[s]))
        q[s] -= 1
    rng = random.Random(f"{SEED}-audit")
    for s in names:
        for c in sorted(rng.sample(sorted(by_sec[s]), q[s])) if q[s] else []:
            out.append((c, f"# fill {s}"))
    return out


# ---------------------------------------------------------------- summary


def _table(rows: list[list], head: list[str]) -> list[str]:
    out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    out += ["| " + " | ".join(str(x) for x in r) + " |" for r in rows]
    return out + [""]


def summarise(run: str, res: dict, secs: dict, missing: int) -> tuple[list[str], dict]:
    crops = sorted(res)
    kinds: dict[tuple[str, str, str], list[int]] = {}
    crop_sets: dict[tuple[str, str, str], set[str]] = collections.defaultdict(set)
    for crop in crops:
        for r in res[crop][0]:
            k = (r.kind, r.subkind, r.severity)
            kinds.setdefault(k, [0])[0] += 1
            crop_sets[k].add(crop)
    classes = collections.Counter(crop_class(res[c][0]) for c in crops)
    st = Stats()
    for c in crops:
        s = res[c][1]
        st.heads_truth += s.heads_truth
        st.heads_wrong += s.heads_wrong
        st.only_grupo += s.only_grupo
        st.only_grupo_by.update(s.only_grupo_by)
        st.column_pairs += s.column_pairs
    head_rows = [r for c in crops for r in res[c][0] if r.kind in HEAD_KINDS]
    cascade_rows = [r for r in head_rows if r.kind == "grupo" and r.subkind == "cascade"]
    strict = sum(res[c][2]["strict"] for c in crops)
    inconsistent = [c for c in crops if (not res[c][0]) != bool(res[c][2]["strict"])]
    L = [f"## {run}", "", f"{len(crops)} val crops; strictly right (current accuracy over the crop) {strict}; missing readings {missing}.", ""]
    L += _table([[k, classes[k]] for k in ("right", "minor-only", "critical")], ["class", "crops"])
    order = sorted(kinds.items(), key=lambda kv: (-len(crop_sets[kv[0]]), -kv[1][0]))
    L += _table(
        [[k[0], k[1] or "-", k[2], v[0], len(crop_sets[k])] for k, v in order],
        ["kind", "subkind", "severity", "rows", "crops"],
    )
    og = st.only_grupo
    L += [
        f"- truth heads: {st.heads_truth}; not right (missing or any field wrong, a column shift counts): {st.heads_wrong}.",
        f"- truth heads wrong ONLY by `grupo`: {og} ({100 * og / max(st.heads_truth, 1):.1f} % of the truth heads, "
        f"{100 * og / max(st.heads_wrong, 1):.1f} % of the not right heads); by subkind: "
        + ", ".join(f"{k} {v}" for k, v in st.only_grupo_by.most_common())
        + f"; cascade {st.only_grupo_by['cascade']} ({100 * st.only_grupo_by['cascade'] / max(og, 1):.0f} % of them).",
        f"- cascade rows over all non-right head rows ({len(head_rows)}): {len(cascade_rows)} ({100 * len(cascade_rows) / max(len(head_rows), 1):.1f} %).",
        f"- column-shift pairs: {st.column_pairs}.",
    ]
    if inconsistent:
        L.append(f"- WARNING: {len(inconsistent)} crops where `strict_right` and `no rows` disagree: {', '.join(inconsistent[:5])}")
    L.append("")
    sec = collections.defaultdict(collections.Counter)
    for c in crops:
        for s in dict.fromkeys(s for s, _ in secs[c]):
            sec[s][crop_class(res[c][0])] += 1
    L += ["Crops per section and class (a crop counts in every section of its samples, so the sections add up to more than the crops):", ""]
    L += _table(
        [[s, sec[s]["right"], sec[s]["minor-only"], sec[s]["critical"], sum(sec[s].values())] for s in sorted(sec)],
        ["section", "right", "minor-only", "critical", "crops"],
    )
    return L, {"classes": classes, "kinds": {k: (v[0], len(crop_sets[k])) for k, v in kinds.items()}, "stats": st,
               "cls": {c: crop_class(res[c][0]) for c in crops}}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", action="append", required=True, help="run name (or truth-self); repeatable")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--audit-run", default="mixed-try2-hints-val")
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    crops = val_crops()
    secs = crop_sections()
    summary = ["# Anatomy of the red on val", "",
               "Rows = differences between a truth and a reading, by kind with a proposed severity (`critical`: changes what is played; `minor`: the drawing only, or the cascade of the metric). Written by `lab/truth_audit/anatomy.py`.", ""]
    per_run: dict[str, dict] = {}
    results: dict[str, dict] = {}
    lists: dict[str, list[str]] = {}
    for run in a.run:
        res, missing = analyse_run(run, crops)
        results[run] = res
        write_run(run, res, secs, a.out)
        L, info = summarise(run, res, secs, missing)
        summary += L
        per_run[run] = info
        print(run, dict(info["classes"]))
        if run != "truth-self":
            lists[run] = [f"{run} {c}" for c in pick_anatomy(run, res, secs)]
    real = [r for r in a.run if r != "truth-self"]
    if real:
        lines = [
            f"# rule: for each run ({', '.join(real)}) 30 crops with at least one difference; the subsections (section/subsection of the crop's samples) ordered by that run's subsection accuracy ascending (metrics.json); one random crop per subsection round robin (random.Random('{SEED}-<run>')) until 30; a crop already picked is not picked again in its run"
        ]
        for r in real:
            lines += lists[r]
        (a.out / "anatomy60.txt").write_text("\n".join(lines) + "\n")
    if a.audit_run in results:
        picks = pick_audit(results[a.audit_run], secs, crops)
        n_crit = sum(t == "# critical" for _, t in picks)
        head = [f"# rule: every val crop that {a.audit_run} gets `critical` ({n_crit}), then up to 80 in all with the other val crops stratified by the first section of the crop in samples.jsonl (proportional to the crops of each section not yet picked, at least one per section), seed {SEED}"]
        if n_crit >= 80:
            head.append(f"# the critical crops are {n_crit}, 80 or more: only they are listed; the orchestrator decides")
        (a.out / "audit80.txt").write_text("\n".join(head + [f"{c} {t}" for c, t in picks]) + "\n")
    # comparison of the first two real runs
    if len(real) >= 2:
        x, y = real[0], real[1]
        summary += [f"## Comparison {x} vs {y}", ""]
        cx, cy = per_run[x]["cls"], per_run[y]["cls"]
        cross = collections.Counter((cx[c], cy[c]) for c in crops)
        names = ("right", "minor-only", "critical")
        summary += [f"Crops by class: rows {x}, columns {y}.", ""]
        summary += _table([[n] + [cross[(n, m)] for m in names] for n in names], [x + " \\ " + y, *names])
        keys = sorted(set(per_run[x]["kinds"]) | set(per_run[y]["kinds"]), key=lambda k: -(per_run[x]["kinds"].get(k, (0, 0))[0] + per_run[y]["kinds"].get(k, (0, 0))[0]))
        summary += _table(
            [[k[0], k[1] or "-", k[2], *per_run[x]["kinds"].get(k, (0, 0)), *per_run[y]["kinds"].get(k, (0, 0))] for k in keys],
            ["kind", "subkind", "severity", f"{x} rows", f"{x} crops", f"{y} rows", f"{y} crops"],
        )
    (a.out / "summary.md").write_text("\n".join(summary) + "\n")


if __name__ == "__main__":
    main()
