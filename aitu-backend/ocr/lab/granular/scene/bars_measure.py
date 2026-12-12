"""3B.3.1: how often is the Phase 1 segmenter wrong about the bar lines (and their kind), against the human truth?

The OCR has no bar-line detector of its own: the bar lines of a crop come from the segmenter (``Linea.compases[i].left/right``).
A missing bar line is a critical error of the final annotation, so this measures the segmenter's bars on the allowed
granular crops (``val``, ``train``; never ``test``) against the ``bar`` marks of each crop's truth ``.ann``.

Method
------
Truth side. The ``bar`` marks of ``dataset/samples/ann/<crop>.ann`` in the order of the file. Each has its kind (``bar`` is
``normal``; ``double``, ``final``, ``repeat-start``, ``repeat-end``, ``repeat-both``), its place in the column sequence
(``col``: how many columns come before it) and ``adj`` (it follows another bar with no column between: two bar marks in a
row, which is a truth convention question, see "Doubtful").

Segmenter side, the bars that the truth WRITES for the crop (08-annotation-format.md section 7, "Which bar lines"). The crop is
the segmenter's compases ``a..b`` of one linea (always contiguous), so its bars are: the left bar of ``a``, the bars between
the compases (the ``right`` of ``a .. b-1``) and the right bar of ``b``. The format writes every bar line from the first note
to the bar line that closes the last compas, and not the one at the left edge (it closes the compas before):
  * inner bars and the right bar of ``b``: written (kind ``normal``, ``double``, ``final``, ``repeat-*``);
  * the right bar of ``b`` with kind ``none`` (``cont_next``: the linea ends with no bar line, the compas goes on in the next
    linea): nothing written, and the truth has no closing bar either (it only says ``# unsure`` in a comment);
  * the left bar of ``a``: written only when it is a ``repeat-start`` (the format: "a sign printed after the clefs at the start of
    a linea (a repeat start) is written"); ``start`` (the system line), ``none``, ``normal``, ``double``, ``final``,
    ``repeat-end`` and ``repeat-both`` at the left edge are not written. ``cont_prev`` (the compas began on the linea before)
    leaves no mark in the truth: the format has no way to say it, so it is only counted, never a disagreement.

Matching. The truth has columns and no x, the segmenter has x and no columns, so "at the same place" is decided by the order: the
two lists of bars are aligned in order (an edit alignment: same kind 0, other kind 1, a bar with no partner 1). The crop is
cut at the segmenter's own bars, so every segmenter bar is at the edge of the crop or between two compases of it; a truth bar
inside the crop with no segmenter bar for it is a ``missing`` one (two compases merged: the segmenter did not see the bar), and
a segmenter bar with no truth bar is an ``extra`` one (a compas split in two). With equal counts the pairs are taken in order
(a missing and an extra bar in the same crop would cancel out, which this cannot see: the truth has no x to tell it); with
different counts the alignment is the cheapest one, ties broken by pairing from the right (the right edge is a bar of both).
``ambiguous`` in a disagreement says that another equally cheap alignment would give another count of wrong kinds.
Counts: ``right`` (same kind), ``wrong_kind`` (paired, other kind: ``truth->segmenter``), ``missing``, ``extra``.

Doubtful. A truth that writes two ``bar`` marks with no column between them (``adj``) is not clear: it can be a double bar written
as two (debussy p0103 l5 c2), or ``repeat-end``, a ``key`` change and ``repeat-start`` (mozart sonatas p0122 l5 c4-5: the format has
``repeat-both`` for one bar line with dots on both sides). The disagreements of such a crop say ``doubtful``; the ``lenient``
counts collapse each run of adjacent truth bars into one bar (``repeat-end`` + ``repeat-start`` is ``repeat-both``, otherwise the
first bar that is not ``normal``) before the matching.
A segmenter ``repeat-start`` that CLOSES a compas (inner or right bar: ``|:`` printed at the end of the compas, its dots belong
to the next one) is also doubtful: the truth is not consistent, val chopin minor_works p0036 l3 c3 writes ``bar`` (normal) and
train chopin minor_works p0005 l6 c1-2 writes ``bar repeat-start``.

Proof: ``selfcheck`` (run on every crop of the split, in the JSON as ``selfcheck``): the truth against itself gives 0 errors;
a bar removed from the segmenter side is 1 ``missing``, a kind changed is 1 ``wrong_kind``, a bar added is 1 ``extra``.

Never opens ``test``: ``crops_of`` gives only crops of its split and ``split in ("val", "train")`` is asserted.

Run (CPU only)::

    cd aitu-backend && PYTHONPATH=ocr OMP_NUM_THREADS=2 taskset -c 16-22 .venv/bin/python -m lab.granular.scene.bars_measure val train
"""
from __future__ import annotations

import itertools
import json
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from aitu_ocr.annotation import Column, Mark, parse

OUT = Path("/mnt/ssd2/aimpromptu/ocr/granular/scene")
ANN_DIR = Path(__file__).resolve().parents[3] / "dataset" / "samples" / "ann"
VERSION = "bars-measure-1"
KINDS = ("normal", "double", "final", "repeat-start", "repeat-end", "repeat-both")


@dataclass
class TBar:
    kind: str
    col: int  # columns before it
    adj: bool = False  # follows another bar mark with no column between
    line: int | None = None


@dataclass
class SBar:
    kind: str
    where: str  # "left", "inner<i>" (after the i-th compas of the crop, from 1), "right"
    x: float | None = None


# ------------------------------------------------------------------------------------------------ the truth


def truth_bars(ann) -> list[TBar]:
    out: list[TBar] = []
    col = 0
    for ln in ann.lines:
        if isinstance(ln, Column):
            col += 1
        elif isinstance(ln, Mark) and ln.kind == "bar":
            out.append(TBar(ln.value or "normal", col, bool(out) and out[-1].col == col, ln.line))
    return out


def truth_closes(ann) -> bool:
    """True when the truth ends with a bar line (a bar mark with no column after it)."""
    last_col = max((i for i, ln in enumerate(ann.lines) if isinstance(ln, Column)), default=-1)
    return any(isinstance(ln, Mark) and ln.kind == "bar" for ln in ann.lines[last_col + 1:])


def collapse(bars: list[TBar]) -> list[TBar]:
    """Lenient reading: a run of adjacent truth bars is one bar."""
    runs: list[list[TBar]] = []
    for b in bars:
        if runs and b.adj:
            runs[-1].append(b)
        else:
            runs.append([b])
    res = []
    for run in runs:
        if len(run) == 1:
            res.append(run[0])
            continue
        kinds = [b.kind for b in run]
        k = "repeat-both" if kinds == ["repeat-end", "repeat-start"] else next((x for x in kinds if x != "normal"), "normal")
        res.append(TBar(k, run[0].col, False, run[0].line))
    return res


# ------------------------------------------------------------------------------------------------ the segmenter


def seg_bars(compases: list) -> tuple[list[SBar], dict]:
    """The bars the truth writes for the segmenter's compases of a crop (contiguous, left to right), and facts."""
    first, last = compases[0], compases[-1]
    out: list[SBar] = []
    if first.left.kind == "repeat-start":
        out.append(SBar("repeat-start", "left", first.left.x))
    for i, c in enumerate(compases[:-1], 1):
        out.append(SBar(c.right.kind if c.right.kind != "none" else "normal", f"inner{i}", c.right.x))
    cont_next = last.right.kind == "none"
    if not cont_next:
        out.append(SBar(last.right.kind, "right", last.right.x))
    facts = {"left_kind": first.left.kind, "cont_prev": bool(first.cont_prev), "cont_next": bool(last.cont_next or cont_next),
             "right_kind": last.right.kind, "n_compases": len(compases)}
    return out, facts


# ------------------------------------------------------------------------------------------------ matching


def _cost(a: str, b: str) -> int:
    return 0 if a == b else 1


def align(t: list[str], s: list[str]) -> tuple[list[tuple[int | None, int | None]], bool]:
    """Cheapest in-order alignment of two kind lists -> ([(i or None, j or None)], ambiguous).
    Ties: the gaps as far left as possible (the pairs are taken from the right). ambiguous: another cheapest alignment has
    another number of wrong kinds."""
    n, m = len(t), len(s)

    @lru_cache(maxsize=None)
    def best(i: int, j: int) -> int:  # cheapest cost of t[i:], s[j:]
        if i == n:
            return m - j
        if j == m:
            return n - i
        return min(_cost(t[i], s[j]) + best(i + 1, j + 1), 1 + best(i + 1, j), 1 + best(i, j + 1))

    def all_opt(i: int, j: int):
        if i == n and j == m:
            yield []
            return
        c = best(i, j)
        if i < n and j < m and _cost(t[i], s[j]) + best(i + 1, j + 1) == c:
            for rest in all_opt(i + 1, j + 1):
                yield [(i, j)] + rest
        if i < n and 1 + best(i + 1, j) == c:
            for rest in all_opt(i + 1, j):
                yield [(i, None)] + rest
        if j < m and 1 + best(i, j + 1) == c:
            for rest in all_opt(i, j + 1):
                yield [(None, j)] + rest

    opts = list(itertools.islice(all_opt(0, 0), 5000))

    def key(al):  # the positions of the gaps in the alignment: the leftmost first
        return [k for k, (a, b) in enumerate(al) if a is None or b is None]

    chosen = min(opts, key=key)
    wrong = {sum(1 for a, b in al if a is not None and b is not None and t[a] != s[b]) for al in opts}
    return chosen, len(wrong) > 1


def compare(tbars: list[TBar], sbars: list[SBar]) -> dict:
    """Disagreements and counts of one crop. ``rows``: one dict per disagreement (type: wrong_kind, missing, extra)."""
    al, amb = align([b.kind for b in tbars], [b.kind for b in sbars])
    right = 0
    rows = []
    for i, j in al:
        if i is not None and j is not None:
            if tbars[i].kind == sbars[j].kind:
                right += 1
            else:
                rows.append({"type": "wrong_kind", "truth": tbars[i].kind, "seg": sbars[j].kind, "where": sbars[j].where,
                             "truth_col": tbars[i].col, "adj": tbars[i].adj, "ambiguous": amb})
        elif i is not None:
            rows.append({"type": "missing", "truth": tbars[i].kind, "seg": None, "where": f"after column {tbars[i].col}",
                         "truth_col": tbars[i].col, "adj": tbars[i].adj, "ambiguous": amb})
        else:
            rows.append({"type": "extra", "truth": None, "seg": sbars[j].kind, "where": sbars[j].where, "truth_col": None,
                         "adj": False, "ambiguous": amb})
    return {"right": right, "rows": rows, "n_truth": len(tbars), "n_seg": len(sbars)}


# ------------------------------------------------------------------------------------------------ the corpus


def _tally(results: list[dict]) -> dict:
    """Counts from the per-crop results (each has ``n_truth``, ``n_seg``, ``right``, ``rows``)."""
    c: Counter = Counter()
    wrong: Counter = Counter()
    per_truth: dict = defaultdict(Counter)
    per_seg: dict = defaultdict(Counter)
    for r in results:
        c["crops"] += 1
        c["truth_bars"] += r["n_truth"]
        c["seg_bars"] += r["n_seg"]
        c["right"] += r["right"]
        if r["rows"]:
            c["crops_with_error"] += 1
        for row in r["rows"]:
            c[row["type"]] += 1
            if row["type"] == "wrong_kind":
                wrong[f"{row['truth']}->{row['seg']}"] += 1
                per_truth[row["truth"]]["wrong_kind"] += 1
                per_seg[row["seg"]]["wrong_kind"] += 1
            elif row["type"] == "missing":
                per_truth[row["truth"]]["missing"] += 1
            else:
                per_seg[row["seg"]]["extra"] += 1
        for k in r.get("truth_kinds", []):
            per_truth[k]["truth"] += 1
        for k in r.get("seg_kinds", []):
            per_seg[k]["seg"] += 1
    for d in per_truth.values():
        d["right"] = d["truth"] - d["wrong_kind"] - d["missing"]
    for d in per_seg.values():
        d["right"] = d["seg"] - d["wrong_kind"] - d["extra"]
    t = c["truth_bars"]
    out = {k: c[k] for k in ("crops", "crops_with_error", "truth_bars", "seg_bars", "right", "wrong_kind", "missing", "extra")}
    out["wrong_kind_by_kind"] = dict(sorted(wrong.items(), key=lambda kv: -kv[1]))
    out["per_truth_kind"] = {k: dict(per_truth[k]) for k in KINDS if k in per_truth}
    out["per_seg_kind"] = {k: dict(per_seg[k]) for k in KINDS if k in per_seg}
    out["recall"] = round(c["right"] / t, 4) if t else None  # truth bars found with the right kind
    out["bar_found"] = round((c["right"] + c["wrong_kind"]) / t, 4) if t else None  # truth bars with a segmenter bar, any kind
    out["precision"] = round(c["right"] / c["seg_bars"], 4) if c["seg_bars"] else None
    return out


def measure_crop(cid: str, ann, compases: list, lenient: bool = False) -> dict:
    tb = truth_bars(ann)
    if lenient:
        tb = collapse(tb)
    sb, facts = seg_bars(compases)
    r = compare(tb, sb)
    r.update(crop=cid, truth_kinds=[b.kind for b in tb], seg_kinds=[b.kind for b in sb], facts=facts,
             truth_closes=truth_closes(ann), truth_adj=any(b.adj for b in truth_bars(ann)))
    for row in r["rows"]:
        row["crop"] = cid
        row["doubtful"] = bool(row["adj"] or r["truth_adj"] or (row["seg"] == "repeat-start" and row["where"] != "left"))
        row["cont_next"] = facts["cont_next"]
        row["detail"] = _detail(row, facts, r)
    return r


def _detail(row: dict, facts: dict, r: dict) -> str:
    s = {"wrong_kind": f"truth {row['truth']}, segmenter {row['seg']} ({row['where']})",
         "missing": f"truth has a {row['truth']} bar {row['where']}, the segmenter has none for it",
         "extra": f"segmenter has a {row['seg']} bar ({row['where']}), the truth has none for it"}[row["type"]]
    s += f"; truth bars {r['truth_kinds']} vs segmenter {r['seg_kinds']}"
    if facts["cont_next"]:
        s += "; segmenter: cont_next (no right bar)"
    return s


def selfcheck(results: list[dict]) -> dict:
    """The truth against itself (0 errors) and planted changes (counted), on the truth bars of every measured crop."""
    out = Counter()
    for r in results:
        tb = [TBar(k, i) for i, k in enumerate(r["truth_kinds"])]
        same = [SBar(b.kind, "x") for b in tb]
        out["crops"] += 1
        out["self_errors"] += len(compare(tb, same)["rows"])
        if tb:
            out["plant_removed_expected"] += 1
            out["plant_removed_counted"] += [x["type"] for x in compare(tb, same[:-1])["rows"]] == ["missing"]
            other = "double" if same[0].kind != "double" else "normal"
            ch = [SBar(other, "x")] + same[1:]
            out["plant_kind_expected"] += 1
            out["plant_kind_counted"] += [x["type"] for x in compare(tb, ch)["rows"]] == ["wrong_kind"]
        out["plant_extra_expected"] += 1
        out["plant_extra_counted"] += [x["type"] for x in compare(tb, same + [SBar("normal", "x")])["rows"]] == ["extra"]
    return dict(out)


def run(split: str, out_dir: Path = OUT) -> dict:
    assert split in ("val", "train"), "never test"
    from lab.granular import tiles as T
    from lab.granular.det.silencios.known import crops_of
    from aitu_ocr.segment import load_page

    rows = T._crop_rows()
    pages: dict = {}
    strict, lenient = [], []
    skipped = []
    cont: Counter = Counter()
    for cid in crops_of(split):
        p = ANN_DIR / f"{cid}.ann"
        if not p.is_file():
            skipped.append((cid, "no .ann"))
            continue
        r = rows[cid]
        key = (r["pdf"], r["page"])
        if key not in pages:
            pages[key] = load_page(*key)
        ln = next((x for x in pages[key].lineas if x.index == r["linea"]), None)
        cps = [c for c in (ln.compases if ln else []) if c.index in r["compases"]]
        if len(cps) != len(r["compases"]):
            skipped.append((cid, "compases not in the segmenter page"))
            continue
        ann = parse(p.read_text())
        a = measure_crop(cid, ann, cps)
        strict.append(a)
        lenient.append(measure_crop(cid, ann, cps, lenient=True))
        f = a["facts"]
        cont["cont_prev"] += f["cont_prev"]
        cont["cont_next_seg"] += f["cont_next"]
        cont["truth_open"] += not a["truth_closes"]
        cont["cont_next_and_truth_open"] += f["cont_next"] and not a["truth_closes"]
        cont["cont_next_but_truth_closes"] += f["cont_next"] and a["truth_closes"]
        cont["bar_but_truth_open"] += (not f["cont_next"]) and not a["truth_closes"]
        cont["left_" + f["left_kind"]] += 1
    res = {"split": split, "version": VERSION, "skipped": skipped, "strict": _tally(strict), "lenient": _tally(lenient),
           "cont": dict(cont), "selfcheck": selfcheck(strict), "doubtful_crops": sorted(a["crop"] for a in strict if a["truth_adj"]),
           "disagreements": [row for a in strict for row in a["rows"]]}
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / f"bars-{split}.json").write_text(json.dumps(res, indent=1, ensure_ascii=False))
    return res


def show(res: dict) -> None:
    for name in ("strict", "lenient"):
        t = res[name]
        print(f"[{res['split']} {name}] crops {t['crops']} (with an error {t['crops_with_error']}); truth bars {t['truth_bars']}, "
              f"segmenter bars {t['seg_bars']}: right {t['right']}, wrong kind {t['wrong_kind']} {t['wrong_kind_by_kind']}, "
              f"missing {t['missing']}, extra {t['extra']}; recall {t['recall']}, found(any kind) {t['bar_found']}, precision {t['precision']}")
        print("   per truth kind:", t["per_truth_kind"])
    print("   selfcheck:", res["selfcheck"])
    print("   cont:", res["cont"], "skipped:", len(res["skipped"]), "doubtful crops:", len(res["doubtful_crops"]))


if __name__ == "__main__":
    for sp in sys.argv[1:] or ["val", "train"]:
        show(run(sp))
