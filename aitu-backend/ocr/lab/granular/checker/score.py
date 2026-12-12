"""The score of the checker (Phase 3B.3.4): README.md section 6.

Against the truth, with ``aitu_ocr.metrics.compare`` (critical differences only): per crop ``before`` = critical differences of
the proposed annotation, ``after`` = of the corrected one; per correction its effect alone (applied alone to the proposed
text): ``fix`` (critical count down), ``break`` (up), ``none`` or ``refused``.

    score_crop(truth_text, proposed_text, ids, corrections) -> dict
    score_set(rows) -> dict            (rows = score_crop results, optionally with "crop", "section", "subsection", "usage")
    markdown(summary, title) -> str

CLI (from aitu-backend/, PYTHONPATH=ocr):

    python -m lab.granular.checker.score --set p30 --runs sol-v1 sonnet-v1

reads ``/mnt/ssd2/aimpromptu/ocr/granular/checker/{answers/<set>/<run>/<crop>.json, inputs/<set>/<variant>/<crop>/{proposed.ann,
ids.json}}`` and the truth ``ocr/dataset/samples/ann/<crop>.ann``; writes ``score/<set>.md`` and ``score/<set>.json``.
A run is ``<model>-<variant>``; the variant is the longest suffix after a hyphen that has an inputs folder.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from aitu_ocr.metrics import ACCURACY, INTRA, NOTAS, aggregate, compare, metrics

from . import corrections as corr_mod

ROOT = Path("/mnt/ssd2/aimpromptu/ocr/granular/checker")
ANN_DIR = Path(__file__).resolve().parents[3] / "dataset" / "samples" / "ann"
MAIN = (ACCURACY, INTRA, NOTAS)
EFFECTS = ("fix", "break", "none", "refused")


def _main_metrics(c) -> dict:
    m = metrics(c)
    return {k: m[k] for k in MAIN}


def score_crop(truth_text: str, proposed_text: str, ids: dict, corrections: list | None) -> dict:
    """One crop. Keys: ``before``, ``after`` (critical counts), ``metrics_before``, ``metrics_after`` (the three main
    metrics), ``corrections`` (per correction in the order given: ``index``, ``correction``, ``effect``, ``reason`` for a
    refused one, ``critical`` = the critical count of the proposed text with that correction alone), ``n_applied``,
    ``n_refused``, ``new_text`` (all accepted corrections together), and ``_cmp_before`` / ``_cmp_after`` (the
    ``Comparison`` objects, for ``score_set``; drop the keys starting with ``_`` before dumping to JSON)."""
    corrections = list(corrections or [])
    c0 = compare(truth_text, proposed_text)
    before = c0.n_critical

    per = []
    for i, corr in enumerate(corrections):
        new, applied, refused = corr_mod.apply(proposed_text, ids, [corr])
        if refused or not applied:
            per.append({"index": i, "correction": corr, "effect": "refused",
                        "reason": refused[0]["reason"] if refused else "not applied"})
            continue
        n = compare(truth_text, new).n_critical
        per.append({"index": i, "correction": corr, "effect": "fix" if n < before else "break" if n > before else "none",
                    "critical": n})

    new_text, applied, refused = corr_mod.apply(proposed_text, ids, corrections)
    c1 = c0 if new_text == proposed_text else compare(truth_text, new_text)
    return {
        "before": before,
        "after": c1.n_critical,
        "metrics_before": _main_metrics(c0),
        "metrics_after": _main_metrics(c1),
        "corrections": per,
        "n_applied": len(applied),
        "n_refused": len(refused),
        "new_text": new_text,
        "_cmp_before": c0,
        "_cmp_after": c1,
    }


def _usage_of(calls) -> dict:
    """calls (a list of {"usage": {...}, "seconds": s}, or a count) -> {"calls", "seconds", "tokens": {name: sum}}."""
    if isinstance(calls, int):
        return {"calls": calls, "seconds": 0.0, "tokens": {}}
    out = {"calls": 0, "seconds": 0.0, "tokens": {}}
    for c in calls or []:
        if not isinstance(c, dict):
            continue
        out["calls"] += 1
        out["seconds"] += float(c.get("seconds") or 0)
        for k, v in (c.get("usage") or {}).items():
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                out["tokens"][k] = out["tokens"].get(k, 0) + v
    return out


def score_set(rows: list[dict]) -> dict:
    """Totals over the crops of a set and a run.

    rows: ``score_crop`` results, each optionally with ``crop``, ``section``, ``subsection`` (default ``"all"``) and ``usage``
    (``calls``, ``seconds``, ``tokens``: from ``_usage_of``). Keys of the result: ``crops``; ``with_errors`` (crops with
    ``before`` > 0); ``fixed`` (``before`` > 0 and ``after`` == 0: a planted error gone); ``broken_clean`` (``before`` == 0 and
    ``after`` > 0); ``by_effect`` (corrections by effect alone); ``better`` / ``worse`` / ``same`` (crops by ``after`` against
    ``before``); ``critical_before`` / ``critical_after``; ``metrics_before`` / ``metrics_after`` (``aggregate`` global of the
    pooled comparisons: the three main metrics, ``critical``, ``minor``); ``calls``, ``seconds``, ``tokens``; ``kept``
    (fixes > breaks); the rows without their comparisons (``crops_detail``)."""
    rows = list(rows)
    by_effect = {e: 0 for e in EFFECTS}
    for r in rows:
        for c in r["corrections"]:
            by_effect[c["effect"]] += 1
    tokens: dict = {}
    calls, seconds = 0, 0.0
    for r in rows:
        u = r.get("usage")
        if u:
            calls += u.get("calls", 0)
            seconds += u.get("seconds", 0.0)
            for k, v in u.get("tokens", {}).items():
                tokens[k] = tokens.get(k, 0) + v

    def ag(key):
        return aggregate((r.get("crop", str(i)), r.get("section", "all"), r.get("subsection", "all"), r[key])
                         for i, r in enumerate(rows))["global"]

    mb, ma = ag("_cmp_before"), ag("_cmp_after")
    detail = []
    for r in rows:
        d = {k: v for k, v in r.items() if not k.startswith("_")}
        detail.append(d)
    return {
        "crops": len(rows),
        "with_errors": sum(r["before"] > 0 for r in rows),
        "fixed": sum(r["before"] > 0 and r["after"] == 0 for r in rows),
        "broken_clean": sum(r["before"] == 0 and r["after"] > 0 for r in rows),
        "by_effect": by_effect,
        "better": sum(r["after"] < r["before"] for r in rows),
        "worse": sum(r["after"] > r["before"] for r in rows),
        "same": sum(r["after"] == r["before"] for r in rows),
        "critical_before": sum(r["before"] for r in rows),
        "critical_after": sum(r["after"] for r in rows),
        "metrics_before": mb,
        "metrics_after": ma,
        "calls": calls,
        "seconds": round(seconds, 1),
        "tokens": tokens,
        "kept": by_effect["fix"] > by_effect["break"],
        "crops_detail": detail,
    }


def markdown(summaries: dict[str, dict], title: str = "Checker score") -> str:
    """A markdown table, one column per run (``{run name: score_set(...)}``)."""
    runs = list(summaries)
    lines = [f"# {title}", "", "| | " + " | ".join(runs) + " |", "|---|" + "---|" * len(runs)]

    def row(label, fn):
        lines.append(f"| {label} | " + " | ".join(fn(summaries[r]) for r in runs) + " |")

    row("crops", lambda s: str(s["crops"]))
    row("crops with an error / planted errors fixed (after 0)", lambda s: f"{s['with_errors']} / {s['fixed']}")
    row("clean crops broken (before 0, after > 0)", lambda s: str(s["broken_clean"]))
    for e in EFFECTS:
        row(f"corrections {e}", lambda s, e=e: str(s["by_effect"][e]))
    row("crops better / worse / same", lambda s: f"{s['better']} / {s['worse']} / {s['same']}")
    row("critical differences before -> after", lambda s: f"{s['critical_before']} -> {s['critical_after']}")
    for m in MAIN:
        row(m, lambda s, m=m: f"{s['metrics_before'][m]:.3f} -> {s['metrics_after'][m]:.3f}")
    row("fixes > breaks", lambda s: "yes" if s["kept"] else "no")
    row("calls", lambda s: str(s["calls"]))
    row("seconds", lambda s: f"{s['seconds']:.0f}")
    row("tokens in / out", lambda s: f"{s['tokens'].get('input_tokens', 0)} / {s['tokens'].get('output_tokens', 0)}")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------------------------------------------- CLI


def _inputs_dir(root: Path, set_name: str, run: str) -> Path | None:
    parts = run.split("-")
    for i in range(len(parts) - 1, 0, -1):
        d = root / "inputs" / set_name / "-".join(parts[i:])
        if d.is_dir():
            return d
    return None


def _answer_corrections(rec: dict | None) -> list:
    ans = (rec or {}).get("answer")
    if isinstance(ans, str):
        try:
            ans = json.loads(ans)
        except ValueError:
            ans = None
    if not isinstance(ans, dict) or not isinstance(ans.get("corrections"), list):
        return []
    return ans["corrections"]


def score_run(set_name: str, run: str, root: Path = ROOT, ann_dir: Path = ANN_DIR) -> dict:
    inputs = _inputs_dir(root, set_name, run)
    if inputs is None:
        raise SystemExit(f"no inputs folder for run {run!r} under {root / 'inputs' / set_name}")
    rows, missing = [], []
    for d in sorted(p for p in inputs.iterdir() if p.is_dir()):
        crop = d.name
        f = root / "answers" / set_name / run / f"{crop}.json"
        rec = json.loads(f.read_text()) if f.exists() else None
        if rec is None:
            missing.append(crop)
        truth = (ann_dir / f"{crop}.ann").read_text()
        proposed = (d / "proposed.ann").read_text()
        ids = json.loads((d / "ids.json").read_text())
        r = score_crop(truth, proposed, ids, _answer_corrections(rec))
        r["crop"] = crop
        r["usage"] = _usage_of((rec or {}).get("calls"))
        r["answered"] = rec is not None and isinstance(rec.get("answer"), dict)
        rows.append(r)
    s = score_set(rows)
    s["missing_answers"] = missing
    s["unanswered"] = [r["crop"] for r in rows if not r["answered"]]
    return s


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--set", required=True, dest="set_name")
    ap.add_argument("--runs", nargs="+", required=True, help="<model>-<variant> names under answers/<set>/")
    ap.add_argument("--root", default=str(ROOT))
    args = ap.parse_args(argv)
    root = Path(args.root)
    summaries = {run: score_run(args.set_name, run, root) for run in args.runs}
    out = root / "score"
    out.mkdir(parents=True, exist_ok=True)
    md = markdown(summaries, f"Checker score: {args.set_name}")
    for run, s in summaries.items():
        if s["missing_answers"]:
            md += f"\n{run}: no answer file for {len(s['missing_answers'])} crops ({', '.join(s['missing_answers'][:5])}...)\n"
    (out / f"{args.set_name}.md").write_text(md)
    (out / f"{args.set_name}.json").write_text(json.dumps(summaries, indent=1, ensure_ascii=False))
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
