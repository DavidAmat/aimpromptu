"""The measure of the musical checks (Phase 3B.3.3): false alarms on the truths, recall on the planted errors, the fixes.

    PYTHONPATH=ocr:src python -m lab.granular.checks.measure --split train|val [--limit N]

Writes ``measure-<split>.md`` (tables) and ``measure-<split>.json`` (the numbers) in ``data.OUT_DIR``. Counting rules (also in the md):

- **False alarm share** of a kind: the compases of the truths where the kind fires at least once, over all compases of the truths
  (``doubts.compases``). A doubt with ``compas`` null counts as one fire of its crop (as ``doubts.measure``), the denominator staying the
  compases. Also the share of crops where the kind fires at all.
- **New doubt**: a (kind, compas) of the doubts of the planted text that the truth's doubts of the same crop do not have. For the
  ``bar`` kind the truth's compás numbers are first moved to the planted numbering (a lost bar merges compas k and k+1; an added one
  splits k). A doubt with compas null is new when its kind has no null-compas doubt on the truth.
- **Found** by a kind: a new doubt of that kind in the compás of the record (for ``bar``: the record's compas and the one after it), or a
  new doubt of that kind with compas null. **Pinned**: found by a doubt whose column is within 1 of the record's column and whose pentagrama
  is the record's (a constraint that the record does not have, column or pentagrama null, is not applied; a doubt with that field null
  does not pin when the record has it).
- **Sure** kinds: ``KINDS_SURE``, the kinds whose false alarm share on the train truths is at most 2 % (the val run reads them from
  ``measure-train.json``).
- **Fix** of a doubt on a planted text: right when ``canonical(apply(planted, fix))`` is the truth's, wrong otherwise, refused on EditError.
  On a truth, every doubt with a fix is a break when applying it changes the canonical form (no-ops and refusals are counted apart).
  Precision = right / (right + wrong + breaks).
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import traceback
from collections import Counter, defaultdict
from typing import Any

from aitu_ocr.annotation import canonical, parse

from . import doubts as dmod
from .data import OUT_DIR, crops, truth
from .edits import EditError, apply
from .plant import FREQ, KINDS as PLANT_KINDS

SURE_MAX_SHARE = 0.02
FIX_AUTO_MIN_PRECISION = 0.99
FIX_AUTO_MIN_RIGHT = 30
_CHECK_NAMES = {c.__name__ for c in dmod.CHECKS}


# ------------------------------------------------------------------ one text


def run_doubts(text: str) -> tuple[list[dict], dict | None]:
    """(doubts, crash): ``doubts(text, strict=True)``; when a check raises, the crash (``{"check", "error"}``) and the doubts of the
    other checks (non strict) so that the case is not lost."""
    try:
        return dmod.doubts(text, strict=True), None
    except Exception as e:  # a bug of a check: counted, never hidden
        check = "doubts"
        for fr in reversed(traceback.extract_tb(e.__traceback__)):
            if fr.name in _CHECK_NAMES:
                check = fr.name
                break
        return dmod.doubts(text), {"check": check, "error": f"{type(e).__name__}: {e}"[:200]}


def canon(text: str):
    return canonical(parse(text))


def fix_result(text: str, fix: list[dict], truth_canon) -> str:
    """"right" (the result has the truth's canonical form), "wrong", "refused" (EditError) or "same" (the fix changed nothing)."""
    try:
        new = apply(text, fix)
    except EditError:
        return "refused"
    c = canon(new)
    if c == truth_canon:
        return "right"
    return "same" if c == canon(text) else "wrong"


# ------------------------------------------------------------------ found / new / pinned


def _moved(truth_set: set[tuple[str, Any]], rec: dict) -> set[tuple[str, Any]]:
    """The (kind, compas) pairs of the truth in the compás numbering of the planted text."""
    if rec["kind"] != "bar" or rec.get("compas") is None:
        return truth_set
    k = rec["compas"]
    out = set()
    for kind, c in truth_set:
        if c is None:
            out.add((kind, c))
        elif rec["variant"] == "lost":  # compas k and k+1 are one compas k; the next ones move down
            out.add((kind, c if c <= k else c - 1))
        else:  # added: compas k is split in k and k+1; the next ones move up
            if c <= k:
                out.add((kind, c))
            if c >= k:
                out.add((kind, c + 1))
    return out


def zone(rec: dict) -> set[int] | None:
    c = rec.get("compas")
    if c is None:
        return None
    return {c, c + 1} if rec["kind"] == "bar" else {c}


def score_case(truth_doubts: list[dict], planted_doubts: list[dict], rec: dict) -> dict:
    """``{"found": set of kinds, "pinned": set of kinds}`` for one planted error."""
    old = _moved({(d["kind"], d["compas"]) for d in truth_doubts}, rec)
    z = zone(rec)
    found: set[str] = set()
    pinned: set[str] = set()
    for d in planted_doubts:
        if (d["kind"], d["compas"]) in old:
            continue
        if d["compas"] is not None and z is not None and d["compas"] not in z:
            continue
        found.add(d["kind"])
        col, pent = rec.get("column"), rec.get("pentagrama")
        if col is not None and (d["column"] is None or abs(d["column"] - col) > 1):
            continue
        if pent is not None and d["pentagrama"] != pent:
            continue
        pinned.add(d["kind"])
    return {"found": found, "pinned": pinned}


# ------------------------------------------------------------------ the run


def _read(split: str) -> list[dict]:
    path = OUT_DIR / f"planted-{split}.jsonl"
    return [json.loads(line) for line in open(path, encoding="utf-8")]


def _read_mixed(split: str) -> list[dict]:
    path = OUT_DIR / f"planted-mixed-{split}.jsonl"
    return [json.loads(line) for line in open(path, encoding="utf-8")]


def _pct(a: int, b: int) -> float:
    return a / b if b else 0.0


def measure(split: str, limit: int | None = None, sure: set[str] | None = None, log=None) -> dict:
    """The whole measure of one split (a dict, JSON-able). ``sure``: the sure kinds (None: from the train truths when ``split`` is train,
    else read from ``measure-train.json``)."""
    t0 = time.time()
    names = crops(split)
    if limit:
        names = names[:limit]
    keep = set(names)
    crashes: dict[str, list[dict]] = defaultdict(list)
    crash_n: Counter = Counter()

    def crash(where: str, crop: str, info: dict | None) -> None:
        if info:
            crash_n[where + ":" + info["check"]] += 1
            if len(crashes[where + ":" + info["check"]]) < 10:
                crashes[where + ":" + info["check"]].append({"crop": crop, **info})

    # ---- the truths
    tdoubts: dict[str, list[dict]] = {}
    tcanon: dict[str, Any] = {}
    n_compases = 0
    fires: dict[str, set] = defaultdict(set)
    crop_fires: dict[str, set] = defaultdict(set)
    breaks: Counter = Counter()
    truth_fix_refused: Counter = Counter()
    truth_fix_same: Counter = Counter()
    truth_fix_n: Counter = Counter()
    for i, crop in enumerate(names):
        text = truth(crop)
        n_compases += len(dmod.compases(text))
        ds, info = run_doubts(text)
        crash("truth", crop, info)
        tdoubts[crop] = ds
        tcanon[crop] = canon(text)
        for d in ds:
            fires[d["kind"]].add((crop, d["compas"]))
            crop_fires[d["kind"]].add(crop)
            if d["fix"]:
                truth_fix_n[d["kind"]] += 1
                r = fix_result(text, d["fix"], None)
                if r == "refused":
                    truth_fix_refused[d["kind"]] += 1
                elif r == "same":
                    truth_fix_same[d["kind"]] += 1
                else:
                    breaks[d["kind"]] += 1
        if log and (i + 1) % 100 == 0:
            log(f"truths {i + 1}/{len(names)} {time.time() - t0:.0f}s")
    kinds = list(dmod.KINDS)
    false_alarm = {
        k: {
            "fires": len(fires.get(k, ())),
            "share": _pct(len(fires.get(k, ())), n_compases),
            "crops": len(crop_fires.get(k, ())),
            "crop_share": _pct(len(crop_fires.get(k, ())), len(names)),
        }
        for k in kinds
    }
    if sure is None:
        if split == "train":
            sure = {k for k in kinds if false_alarm[k]["share"] <= SURE_MAX_SHARE}
        else:
            sure = set(json.loads((OUT_DIR / "measure-train.json").read_text())["kinds_sure"])

    # ---- the planted sets
    cases: list[dict] = []  # per planted case: kind, variant, mixed, found, pinned
    fix_rows: dict[str, Counter] = defaultdict(Counter)
    for set_name, rows in (("planted", _read(split)), ("mixed", _read_mixed(split))):
        for j, row in enumerate(rows):
            crop = row["crop"]
            if crop not in keep:
                continue
            rec = row["record"]
            ds, info = run_doubts(row["planted"])
            crash(set_name, crop, info)
            sc = score_case(tdoubts[crop], ds, rec)
            cases.append({"set": set_name, "kind": rec["kind"], "variant": rec["variant"], **sc})
            if set_name == "planted":
                for d in ds:
                    if d["fix"]:
                        fix_rows[d["kind"]][fix_result(row["planted"], d["fix"], tcanon[crop])] += 1
            if log and (j + 1) % 500 == 0:
                log(f"{set_name} {j + 1}/{len(rows)} {time.time() - t0:.0f}s")

    # ---- recall
    def agg(sel: list[dict]) -> dict:
        n = len(sel)
        per = Counter()
        for c in sel:
            per.update(c["found"])
        return {
            "n": n,
            "any": _pct(sum(1 for c in sel if c["found"]), n),
            "sure": _pct(sum(1 for c in sel if c["found"] & sure), n),
            "pinned_any": _pct(sum(1 for c in sel if c["pinned"]), n),
            "pinned_sure": _pct(sum(1 for c in sel if c["pinned"] & sure), n),
            "per_kind": {k: _pct(v, n) for k, v in sorted(per.items())},
        }

    recall: dict[str, dict] = {}
    for set_name in ("planted", "mixed"):
        part = [c for c in cases if c["set"] == set_name]
        rows: dict[str, dict] = {}
        for pk in PLANT_KINDS:
            sel = [c for c in part if c["kind"] == pk]
            if not sel:
                continue
            rows[pk] = agg(sel)
            for v in sorted({c["variant"] for c in sel}):
                rows[f"{pk}/{v}"] = agg([c for c in sel if c["variant"] == v])
        rows["_all"] = agg(part)
        w = {pk: FREQ[pk] for pk in PLANT_KINDS if pk in rows}
        tot = sum(w.values())
        rows["_freq_weighted"] = {
            m: sum(w[pk] * rows[pk][m] for pk in w) / tot if tot else 0.0 for m in ("any", "sure", "pinned_any", "pinned_sure")
        }
        recall[set_name] = rows

    # ---- found but not sure: the gain in FREQ-weighted recall if a kind became sure (cases it finds that no sure kind finds)
    part = [c for c in cases if c["set"] == "planted"]
    n_by = Counter(c["kind"] for c in part)
    wtot = sum(FREQ[k] for k in n_by)
    gain: dict[str, dict] = {}
    for k in kinds:
        if k in sure:
            continue
        only = [c for c in part if k in c["found"] and not c["found"] & sure]
        if not only:
            continue
        by = Counter(c["kind"] for c in only)
        gain[k] = {
            "cases": len(only),
            "weighted_gain": sum(FREQ[pk] * by[pk] / n_by[pk] for pk in by) / wtot,
            "false_alarm_share": false_alarm[k]["share"],
        }
    top = sorted(gain.items(), key=lambda kv: -kv[1]["weighted_gain"])[:10]

    # ---- fixes
    fixes: dict[str, dict] = {}
    for k in kinds:
        r = fix_rows.get(k, Counter())
        if not (r or truth_fix_n.get(k)):
            continue
        right, wrong, refused = r["right"], r["wrong"] + r["same"], r["refused"]
        b = breaks.get(k, 0)
        fixes[k] = {
            "right": right,
            "wrong": wrong,
            "refused": refused,
            "truth_doubts_with_fix": truth_fix_n.get(k, 0),
            "breaks": b,
            "truth_noop": truth_fix_same.get(k, 0),
            "truth_refused": truth_fix_refused.get(k, 0),
            "precision": _pct(right, right + wrong + b) if right + wrong + b else None,
        }
    fix_auto = sorted(k for k, f in fixes.items() if f["precision"] is not None and f["precision"] >= FIX_AUTO_MIN_PRECISION and f["right"] >= FIX_AUTO_MIN_RIGHT)

    return {
        "split": split,
        "crops": len(names),
        "compases": n_compases,
        "seconds": round(time.time() - t0, 1),
        "false_alarm": false_alarm,
        "kinds_sure": sorted(sure),
        "recall": recall,
        "found_not_sure": [{"kind": k, **v} for k, v in top],
        "fixes": fixes,
        "fix_auto": fix_auto,
        "crashes": {"count": dict(crash_n), "examples": dict(crashes)},
    }


# ------------------------------------------------------------------ the report


def _p(x: float | None, d: int = 1) -> str:
    return "-" if x is None else f"{100 * x:.{d}f}"


def report(m: dict, train: dict | None = None) -> str:
    """The md of a measure; ``train``: the measure of train when ``m`` is val (side by side false alarms)."""
    L: list[str] = []
    L.append(f"# Measure of the musical checks, {m['split']}")
    L.append("")
    L.append(f"{m['crops']} truth crops, {m['compases']} compases, run time {m['seconds']} s. Counting rules: see the docstring of `lab/granular/checks/measure.py`.")
    L.append("A false alarm share is (compases of the truths where the kind fires) / (all compases); a doubt with compas null counts as one fire of its crop (denominator unchanged).")
    L.append("")
    L.append("## Crashes (`doubts(strict=True)`)")
    cr = m["crashes"]
    if not cr["count"]:
        L.append("none")
    for k, n in sorted(cr["count"].items()):
        L.append(f"- {k}: {n}")
        for e in cr["examples"][k]:
            L.append(f"    - {e['crop']}: {e['error']}")
    L.append("")
    L.append("## 1. False alarms on the truths (%)")
    L.append("")
    head = "| kind | fires | compases % | crops % |" + (" train compases % |" if train else "") + " sure |"
    L.append(head)
    L.append("|" + "---|" * (head.count("|") - 1))
    for k, v in m["false_alarm"].items():
        row = f"| {k} | {v['fires']} | {_p(v['share'], 2)} | {_p(v['crop_share'])} |"
        if train:
            row += f" {_p(train['false_alarm'][k]['share'], 2)} |"
        L.append(row + (" yes |" if k in m["kinds_sure"] else " |"))
    L.append("")
    L.append(f"Proposed `KINDS_SURE` (train false alarm share <= {_p(SURE_MAX_SHARE, 0)} %): {', '.join(m['kinds_sure']) or 'none'}")
    L.append("")
    for set_name, title in (("planted", "2. What it finds, one planted error per (crop, kind)"), ("mixed", "2b. The mixed set (one error per crop drawn by FREQ)")):
        rows = m["recall"][set_name]
        used = sorted({k for r in rows.values() if "per_kind" in r for k in r["per_kind"]}, key=lambda k: dmod.KINDS.index(k))
        L.append(f"## {title}")
        L.append("Recall % (found = a new doubt in the compás); sure = only the kinds of `KINDS_SURE`; pinned = within 1 column and the same pentagrama. Right of the bar: found rate per doubt kind.")
        L.append("")
        head = "| planted | n | any | sure | pinned any | pinned sure | " + " | ".join(used) + " |"
        L.append(head)
        L.append("|" + "---|" * (head.count("|") - 1))
        for name, r in rows.items():
            if name.startswith("_"):
                continue
            ind = "&nbsp;&nbsp;" if "/" in name else ""
            L.append(
                f"| {ind}{name} | {r['n']} | {_p(r['any'])} | {_p(r['sure'])} | {_p(r['pinned_any'])} | {_p(r['pinned_sure'])} | "
                + " | ".join(_p(r["per_kind"].get(k)) if k in r["per_kind"] else "" for k in used)
                + " |"
            )
        a, w = rows["_all"], rows["_freq_weighted"]
        L.append(f"| all (unweighted) | {a['n']} | {_p(a['any'])} | {_p(a['sure'])} | {_p(a['pinned_any'])} | {_p(a['pinned_sure'])} |" + " |" * len(used))
        L.append(f"| **FREQ-weighted** | | {_p(w['any'])} | {_p(w['sure'])} | {_p(w['pinned_any'])} | {_p(w['pinned_sure'])} |" + " |" * len(used))
        L.append("")
    L.append("## 3. Sure kinds: val false alarm share held out" if m["split"] == "val" else "## 3. Sure kinds")
    L.append("")
    L.append("| kind | " + ("train % | " if train else "") + "this split % |")
    L.append("|---|---|" + ("---|" if train else ""))
    for k in m["kinds_sure"]:
        L.append(f"| {k} | " + (f"{_p(train['false_alarm'][k]['share'], 2)} | " if train else "") + f"{_p(m['false_alarm'][k]['share'], 2)} |")
    L.append("")
    L.append("## 4. Fixes (on `planted-<split>`; breaks on the truths)")
    L.append("")
    L.append("| kind | right | wrong | refused | truth doubts with fix | breaks | truth no-op | truth refused | precision % |")
    L.append("|---|---|---|---|---|---|---|---|---|")
    for k, f in m["fixes"].items():
        L.append(f"| {k} | {f['right']} | {f['wrong']} | {f['refused']} | {f['truth_doubts_with_fix']} | {f['breaks']} | {f['truth_noop']} | {f['truth_refused']} | {_p(f['precision'])} |")
    L.append("")
    L.append(f"Proposed `FIX_AUTO` (precision >= {_p(FIX_AUTO_MIN_PRECISION, 0)} % and >= {FIX_AUTO_MIN_RIGHT} right): {', '.join(m['fix_auto']) or 'none'}")
    L.append("(`wrong` includes a fix that changed nothing. Right/wrong are counted on every doubt with a fix of the planted texts, also the ones the truth has too.)")
    L.append("")
    L.append("## 5. Top 10 found but not sure")
    L.append("Cases of the planted set that this kind finds and no sure kind finds, as a FREQ-weighted recall gain, and the false alarm share to lower.")
    L.append("")
    L.append("| kind | cases | weighted gain % | false alarm % |")
    L.append("|---|---|---|---|")
    for g in m["found_not_sure"]:
        L.append(f"| {g['kind']} | {g['cases']} | {_p(g['weighted_gain'])} | {_p(g['false_alarm_share'], 2)} |")
    return "\n".join(L) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m lab.granular.checks.measure", description=__doc__.split("\n")[0])
    ap.add_argument("--split", required=True, choices=["train", "val"])
    ap.add_argument("--limit", type=int, default=None, help="only the first N crops (a quick look; the files are then suffixed -limitN)")
    ap.add_argument("--sure-from-doubts", action="store_true",
                    help="count as sure the kinds of doubts.KINDS_SURE (the set chosen), not the ones the 2 %% rule proposes")
    a = ap.parse_args(argv)
    sure = None
    if a.sure_from_doubts:
        from lab.granular.checks.doubts import KINDS_SURE

        sure = set(KINDS_SURE)
    m = measure(a.split, a.limit, sure=sure, log=lambda s: print(s, flush=True))
    train = None
    if a.split == "val" and (OUT_DIR / "measure-train.json").exists():
        train = json.loads((OUT_DIR / "measure-train.json").read_text())
    suffix = f"-limit{a.limit}" if a.limit else ""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / f"measure-{a.split}{suffix}.json").write_text(json.dumps(m, indent=1, sort_keys=True))
    md = report(m, train)
    (OUT_DIR / f"measure-{a.split}{suffix}.md").write_text(md)
    print(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
