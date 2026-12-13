"""Choose at most N crops for the LLM checker by code, from facts that need no truth (no LLM call here).

    cd aitu-backend && PYTHONPATH=ocr:src taskset -c 24-29 .venv/bin/python -m lab.granular.final5.choose --set gval --readings DIR --n 50 [--scenes DIR] [--rules violations.jsonl] [--out DIR] [--max-calls N]

The need of a crop (its reading is the one the checker would be asked on): the sum of

- ``W_DOUBT`` for each **sure doubt** of the reader's text (``lab.granular.checks.doubts``, ``sure`` and a column: exactly the doubts ``checker.doubt_ask`` asks, one call each);
- ``W_RULE`` for each **critical rule violation** of ``lab.granular.rules.run`` on the reading (every rule but the drawing rules ``rendering-*``: a rendering error is not a reading error);
- ``W_LOW`` for each **low detector score** among the scene's heads and grupo members the reading uses (score below ``LOW``; ``W_LOW2`` more below ``LOW2``), at most ``LOW_CAP`` a crop;
- ``W_SIZE`` times log2 of the number of heads (a longer crop has more places to be wrong: a tie-break, it never picks a crop alone).

Crops with no sure doubt, no rule violation and no low score are never chosen (so the list may be shorter than N). The list is ranked by need, ties by the crop id; each entry carries its reason. The truth is
never read. Crops of ``fix.crops.filter.bad_crops()`` are left out. Calls a chosen crop costs in a ``best-v2`` run: 1 full call + 1 per sure doubt (+ about ``VERIFY_RATE`` of verify calls a crop).
Writes ``<out>/choose-<n>.json`` and ``.md`` (default out: the folder of the readings' run, ``final5/<set>/<name>/``).
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

from ..checks.doubts import doubts as find_doubts
from ..fix.crops.filter import bad_crops
from ..rules import run as R
from . import OUT, SPLIT, input_name

W_DOUBT, W_RULE, W_LOW, W_LOW2, W_SIZE = 3.0, 4.0, 1.0, 1.0, 0.25
LOW, LOW2, LOW_CAP = 0.6, 0.5, 4
VERIFY_RATE = 0.06  # verify calls a crop in the stored runs (gval 12 / 190)
SPLITS = {**SPLIT, "pval": "pval"}


def sure_doubts(text: str) -> list[dict]:
    """the sure doubts about a column (what ``doubt_ask.sure_doubts`` asks)"""
    return [d for d in find_doubts(text) if d.get("sure") and d.get("column") is not None]


def low_scores(boxes: dict, scene: dict) -> list[tuple[str, float]]:
    """[(what, score)] of the scene's heads (by the reading's box ids) and grupo members holding those heads whose detector score is under ``LOW``"""
    ids = {h["id"] for h in boxes.get("heads", []) if h.get("id") is not None}
    out = []
    for h in scene.get("heads", []):
        if h["id"] in ids and h.get("score") is not None and h["score"] < LOW:
            out.append((f"head {h['id']}", float(h["score"])))
    for g in scene.get("grupos", []):
        for m in g["members"]:
            if m.get("score") is not None and m["score"] < LOW and ids & set(m["heads"]):
                out.append((f"{g['id']} member {'+'.join(m['heads'])}", float(m["score"])))
    return out


def critical_rules(violations: list[dict]) -> list[dict]:
    return [v for v in violations if not str(v.get("rule", "")).startswith("rendering-")]


def need(text: str, boxes: dict, scene: dict, violations: list[dict]) -> dict:
    """the facts and the score of one crop: ``{"need", "doubts": [kind], "rules": [rule], "low": [(what, score)], "heads", "reason"}``"""
    ds = sure_doubts(text)
    rv = critical_rules(violations)
    lows = low_scores(boxes, scene)
    n_low = min(len(lows), LOW_CAP)
    pts_low = sum(W_LOW + (W_LOW2 if s < LOW2 else 0.0) for _, s in sorted(lows, key=lambda x: x[1])[:n_low])
    heads = len(boxes.get("heads", []))
    facts = W_DOUBT * len(ds) + W_RULE * len(rv) + pts_low
    parts = []
    if ds:
        parts.append(f"{len(ds)} sure doubt{'s' if len(ds) > 1 else ''} ({', '.join(sorted({d['kind'] for d in ds}))})")
    if rv:
        parts.append(f"{len(rv)} critical rule violation{'s' if len(rv) > 1 else ''} ({', '.join(sorted({v['rule'] for v in rv}))})")
    if lows:
        parts.append(f"{len(lows)} low detector score{'s' if len(lows) > 1 else ''} (min {min(s for _, s in lows):.2f})")
    return {"need": round(facts + (W_SIZE * math.log2(heads + 1) if facts else 0.0), 3), "facts": round(facts, 3), "doubts": [d["kind"] for d in ds], "rules": [v["rule"] for v in rv], "low": lows, "heads": heads,
            "reason": "; ".join(parts) or "no need"}


def calls_of(row: dict) -> float:
    """expected calls of a ``best-v2`` run on this crop: 1 full + 1 per sure doubt + the verify rate"""
    return 1 + len(row["doubts"]) + VERIFY_RATE


def choose(rows: dict[str, dict], n: int, max_calls: float | None = None) -> list[str]:
    """the crops with a need above 0 by decreasing need (ties by crop id), at most ``n``, and while the expected calls fit ``max_calls``"""
    ranked = sorted((c for c, r in rows.items() if r["facts"] > 0), key=lambda c: (-rows[c]["need"], c))
    out, calls = [], 0.0
    for c in ranked:
        if len(out) >= n:
            break
        if max_calls is not None and calls + calls_of(rows[c]) > max_calls:
            continue
        out.append(c)
        calls += calls_of(rows[c])
    return out


def load_violations(path: Path) -> dict[str, list[dict]]:
    by: dict[str, list[dict]] = {}
    if Path(path).is_file():
        for line in open(path):
            if line.strip():
                v = json.loads(line)
                by.setdefault(v["crop"], []).append(v)
    return by


def facts_of_set(set_name: str, readings: Path, scenes: Path, crops: list[str] | None = None, violations: dict | None = None) -> dict[str, dict]:
    """``need`` of every crop of the readings (the crops with a reading and a box file, bad crops left out). ``violations`` None: the rules are run on the readings"""
    from ..final4.stages import SceneCache

    readings, scenes = Path(readings), Path(scenes)
    split = SPLITS[set_name]
    crops = sorted(set(crops if crops is not None else (p.name[: -len(".boxes.json")] for p in readings.glob("*.boxes.json"))) - bad_crops())
    if violations is None:
        mods, _ = R.discover()
        violations = {}
        for v in R.run_rules(crops, split, scenes, readings, mods, set_name)["violations"]:
            violations.setdefault(v["crop"], []).append(v)
    cache = SceneCache(scenes, split)
    rows = {}
    for c in crops:
        boxes = json.loads((readings / f"{c}.boxes.json").read_text())
        scene, _ = cache.get(c)
        rows[c] = need((readings / f"{c}.ann").read_text(), boxes, scene, violations.get(c, []))
    return rows


def write(rows: dict, chosen: list[str], out: Path, n: int, set_name: str, readings: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    doubts_calls = sum(len(rows[c]["doubts"]) for c in chosen)
    rec = {"set": set_name, "readings": str(readings), "n": n, "chosen": [{"crop": c, "rank": i + 1, **{k: rows[c][k] for k in ("need", "reason", "doubts", "rules", "heads")}} for i, c in enumerate(chosen)],
           "crops_with_need": sum(1 for r in rows.values() if r["facts"] > 0), "crops": len(rows),
           "expected_calls": {"full": len(chosen), "doubt": doubts_calls, "verify (estimate)": round(VERIFY_RATE * len(chosen), 1), "total": round(len(chosen) + doubts_calls + VERIFY_RATE * len(chosen), 1)},
           "weights": {"doubt": W_DOUBT, "rule": W_RULE, "low": W_LOW, "low2": W_LOW2, "size": W_SIZE, "LOW": LOW, "LOW2": LOW2, "LOW_CAP": LOW_CAP}}
    (out / f"choose-{n}.json").write_text(json.dumps(rec, indent=1, ensure_ascii=False))
    L = [f"# choose {set_name}: {len(chosen)} of {len(rows)} crops (n = {n}), {rec['crops_with_need']} crops with some need", "",
         f"Expected calls of a best-v2 run on them: {rec['expected_calls']}", "", "| # | crop | need | reason |", "|---|---|---|---|"]
    L += [f"| {i + 1} | `{c}` | {rows[c]['need']:.2f} | {rows[c]['reason']} |" for i, c in enumerate(chosen)]
    (out / f"choose-{n}.md").write_text("\n".join(L) + "\n")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--set", required=True, dest="set_name", choices=sorted(SPLITS))
    ap.add_argument("--readings", required=True)
    ap.add_argument("--scenes", default=None, help="the scene root of the readings (default: <readings>/../scenes)")
    ap.add_argument("--n", type=int, default=50)
    ap.add_argument("--max-calls", type=float, default=None, help="also stop when the expected calls (1 + sure doubts + verify rate a crop) would pass this")
    ap.add_argument("--rules", default=None, help="a violations.jsonl of the readings (default: run the rules)")
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    readings = Path(a.readings)
    scenes = Path(a.scenes) if a.scenes else readings.parent / "scenes"
    rows = facts_of_set(a.set_name, readings, scenes, violations=load_violations(Path(a.rules)) if a.rules else None)
    chosen = choose(rows, a.n, a.max_calls)
    out = Path(a.out) if a.out else OUT / a.set_name / input_name(readings)
    write(rows, chosen, out, a.n, a.set_name, readings)
    print((out / f"choose-{a.n}.md").read_text())
    return 0


if __name__ == "__main__":
    sys.exit(main())
