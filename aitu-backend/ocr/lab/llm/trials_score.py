"""Score the answers of the trials of `lab.llm.trials`: the metrics on the crops of the list only, and the tokens and seconds per crop.

    PYTHONPATH=ocr taskset -c 16-31 uv run python -m lab.llm.trials_score --root /mnt/ssd2/aimpromptu/ocr/runs/phase31/trials --out table.md
    ... --prove [--csv <samples.csv of the e00c run on dev>]     the proof: the e00c answers of the crops, scored here, against the rows of the bench

The metrics are computed with the functions the bench uses (`aitu_ocr.metrics`: `compare`, `aggregate`, `metrics`; `lab.bench` does
`compare(truth, text or "")` per crop and `aggregate` over the samples), so a change of the metric rule shows in a rerun and nowhere else needs an edit.
Every folder under ``--root`` that holds `<crop>.ann` files is one variant; ``--baseline`` adds the hint reader's own answers as the first row.

From `<variant>/calls.jsonl` (written by `lab.llm.codex_vision`): input, cached, output and reasoning tokens and seconds, summed over the calls of a crop
(a call of v5 serves four crops: its numbers are split evenly over them), and the calls per crop (a v5 call counts 1/4 for each of its crops).
The per-crop means divide by the number of crops of the list.
"""

from __future__ import annotations

import argparse
import csv
import fnmatch
import json
import sys
from collections import defaultdict
from pathlib import Path

from aitu_ocr.annotation import parse, validate
from aitu_ocr.dataset import load
from aitu_ocr.metrics import ACCURACY, ACCURACY_STRICT, ALL_METRICS, INTRA, INTRA_STRICT, NOTAS, NOTAS_PLACE, aggregate, compare, metrics

HERE = Path(__file__).parent
ROOT = HERE.parents[1]
DATASET = ROOT / "dataset" / "samples"
SPLITS = DATASET / "splits-3.1.csv"
CROPS20 = HERE / "trials" / "crops20.txt"
TRIALS = Path("/mnt/ssd2/aimpromptu/ocr/runs/phase31/trials")
E00C_DEV = Path("/mnt/ssd2/aimpromptu/ocr/runs/phase31-e00c-dev-m31b/dev")  # its ann/ and samples.csv: the e00c reader on dev with the severity metrics
TOKENS = ("input_tokens", "cached_input_tokens", "output_tokens", "reasoning_output_tokens")


def read_crops(path: Path) -> list[str]:
    return [l.strip() for l in path.read_text().splitlines() if l.strip()]


def evaluate(ann_dir: Path, crops: list[str], dataset: Path = DATASET, splits: Path = SPLITS, split: str = "dev") -> dict:
    """The comparisons of the crops against their truths (`compare(truth, text or "")` as the bench does), the sample rows and the aggregate."""
    ds = load(dataset, split=split, splits=splits)
    missing = [c for c in crops if c not in ds.crops]
    if missing:
        raise SystemExit(f"crops not in the split {split} with a truth: {missing}")
    comps, problems, texts = {}, {}, {}
    for c in crops:
        p = Path(ann_dir) / f"{c}.ann"
        text = p.read_text(encoding="utf-8") if p.is_file() else None
        texts[c] = text
        comps[c] = compare(ds.truth(c), text or "")
        problems[c] = [] if comps[c].unreadable else [str(x) for x in validate(parse(text or "")) if x.level == "error"]
    keep = set(crops)
    samples = [s for s in ds.samples if s.crop in keep]
    rows = [(s.id, s.section, s.subsection, comps[s.crop]) for s in samples]
    return {"comps": comps, "problems": problems, "texts": texts, "samples": samples, "rows": rows, "agg": aggregate(rows)}


def fully_right(ev: dict) -> tuple[int, int]:
    """Crops with the main `accuracy` 1 (no critical difference), and crops with the strict one 1 (nothing different at all)."""
    cs = ev["comps"].values()
    return sum(int(metrics(c)[ACCURACY]) for c in cs), sum(int(metrics(c)[ACCURACY_STRICT]) for c in cs)


def call_stats(log: Path, crops: list[str]) -> dict | None:
    """Tokens, seconds and calls per crop from a calls.jsonl; tags are `<variant>:<crop>[:repair]` or `<variant>:<crop>+<crop>+...` (v5)."""
    if not Path(log).is_file():
        return None
    per: dict[str, dict[str, float]] = {c: defaultdict(float) for c in crops}
    n_lines = n_failed = 0
    for line in Path(log).read_text().splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        n_lines += 1
        n_failed += 0 if r.get("ok") else 1
        body = r.get("tag", "").split(":", 1)[1] if ":" in r.get("tag", "") else ""
        body = body[: -len(":repair")] if body.endswith(":repair") else body
        ids = [i for i in body.split("+") if i in per]
        if not ids:
            continue
        u = r.get("usage") or {}
        usd = r.get("cost_usd")
        if usd is None and r.get("raw_tokens"):
            from lab.llm.go_cost import cost_usd

            usd = cost_usd(r.get("model", ""), r["raw_tokens"])  # logs written before the cost was logged
        for i in ids:
            per[i]["cost_usd"] += (usd or 0) / len(ids)
            per[i]["calls"] += 1 / len(ids)
            per[i]["seconds"] += r.get("seconds", 0) / len(ids)
            for k in TOKENS:
                per[i][k] += u.get(k, 0) / len(ids)
    n = max(len(crops), 1)
    tot = {k: sum(p[k] for p in per.values()) for k in ("calls", "seconds", "cost_usd", *TOKENS)}
    return {"per_crop": {c: dict(p) for c, p in per.items()}, "mean": {k: v / n for k, v in tot.items()}, "total": tot, "log_lines": n_lines, "failed_calls": n_failed}


def prove(ann_dir: Path, csv_path: Path, crops: list[str], **kw) -> list[str]:
    """Score `ann_dir` on `crops` and compare every sample row with the bench's `samples.csv`; returns the lines of the differences (empty: all match)."""
    ev = evaluate(ann_dir, crops, **kw)
    with open(csv_path, encoding="utf-8", newline="") as f:
        rows = {r["sample"]: r for r in csv.DictReader(f)}
    diffs: list[str] = []
    checked = 0
    for s in ev["samples"]:
        r = rows.get(s.id)
        if r is None:
            diffs.append(f"{s.id}: not in {csv_path.name}")
            continue
        c = ev["comps"][s.crop]
        mine = dict(metrics(c))
        for k in r:
            if k in mine:
                val = mine[k]
            elif k == "unreadable":
                val = int(c.unreadable)
            elif k == "invalid":
                val = int(bool(ev["problems"][s.crop]))
            elif k in ("sample", "crop", "section", "subsection"):
                continue
            elif hasattr(c, k):
                val = getattr(c, k)
            else:
                diffs.append(f"{s.id}: column {k} of the csv is not computed here")
                continue
            checked += 1
            if abs(float(r[k]) - float(val)) > 1e-5:
                diffs.append(f"{s.id}: {k}: csv {r[k]} here {val}")
    print(f"proof: {len(ev['samples'])} samples of {len(crops)} crops, {checked} values compared, {len(diffs)} differences")
    return diffs


def fmt(x: float, nd: int = 3) -> str:
    return f"{x:.{nd}f}"


def row_of(name: str, ev: dict, cs: dict | None, n_crops: int) -> list[str]:
    g = ev["agg"]["global"]
    fr, frs = fully_right(ev)
    out = [name, f"{sum(1 for t in ev['texts'].values() if t)}/{n_crops}", str(g["samples"])]
    out += [fmt(g[k]) for k in (ACCURACY, INTRA, NOTAS, ACCURACY_STRICT, INTRA_STRICT, NOTAS_PLACE)]
    out += [str(g["critical"]), str(g["minor"]), f"{fr}/{n_crops}", f"{frs}/{n_crops}", str(sum(1 for p in ev["problems"].values() if p))]
    if cs:
        m = cs["mean"]
        out += [str(round(m["input_tokens"])), str(round(m["cached_input_tokens"])), str(round(m["output_tokens"])), str(round(m["reasoning_output_tokens"])),
                fmt(m["seconds"], 1), fmt(m["calls"], 2), fmt(m["cost_usd"], 4), fmt(cs["total"]["cost_usd"], 3)]
    else:
        out += ["-"] * 8
    return out


HEADER = ["variant", "answers", "samples", "accuracy", "intra-muestra", "notas", "strict acc", "strict intra", "notas place", "critical", "minor",
          "crops right (no critical)", "crops right (strict)", "invalid", "in tok/crop", "cached", "out", "reasoning", "s/crop", "calls/crop", "$/crop", "$ total"]


def table(rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(HEADER) + " |", "|" + "|".join("---" for _ in HEADER) + "|"]
    lines += ["| " + " | ".join(r) + " |" for r in rows]
    return "\n".join(lines) + "\n"


CSV_COLS = ["crop", "variant", "model", "n_critical", "accuracy", "accuracy_strict", "intra", "notas", "invalid", "e00c_heads", "d2_heads", "units", "beam_groups",
            "pentagramas", "signs", "digits", "width_spaces", "geom_chars", "in_tok", "out_tok", "reasoning_tok", "seconds", "calls", "cost_usd"]


def complexity(cid: str) -> dict:
    """Measures of a crop from the OCR alone (no truth): heads of e00c and of D2, units, beam groups, pentagramas, signs, digits, width in staff spaces, length of the geometry text."""
    from lab.llm import geom as G
    from lab.llm import trials as T

    row = T.crop_row(cid)
    g = G.build(row)
    units = {id(h.unit) for h in g.heads if h.unit is not None}
    groups = {h.unit.get("beam") for h in g.heads if h.unit is not None and h.unit.get("beam") is not None}
    dets = G.load_dets(cid)
    return {"e00c_heads": sum(1 for h in g.heads if not h.extra), "d2_heads": sum(1 for d in dets["heads"] if d["score"] >= G.THR_HEAD), "units": len(units),
            "beam_groups": len(groups), "pentagramas": len(g.staves), "signs": sum(1 for d in dets["signs"] if d["score"] >= G.THR_SIGN),
            "digits": sum(1 for d in dets["digits"] if d["score"] >= G.THR_DIGIT), "width_spaces": round(g.W / g.sp, 1), "geom_chars": len(G.render(g))}


def crop_rows(name: str, model: str, ev: dict, cs: dict | None, cx: dict[str, dict]) -> list[dict]:
    out = []
    for c, comp in ev["comps"].items():
        m = metrics(comp)
        r = {"crop": c, "variant": name, "model": model, "n_critical": comp.n_critical, "accuracy": m[ACCURACY], "accuracy_strict": m[ACCURACY_STRICT], "intra": round(m[INTRA], 4),
             "notas": round(m[NOTAS], 4), "invalid": int(bool(ev["problems"][c])), **cx[c]}
        p = (cs or {}).get("per_crop", {}).get(c)
        if p:
            r.update(in_tok=round(p.get("input_tokens", 0)), out_tok=round(p.get("output_tokens", 0)), reasoning_tok=round(p.get("reasoning_output_tokens", 0)),
                     seconds=round(p.get("seconds", 0), 1), calls=round(p.get("calls", 0), 2), cost_usd=round(p.get("cost_usd", 0), 5))
        out.append(r)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=Path, default=TRIALS, help="folder with one folder per variant")
    ap.add_argument("--crops", type=Path, default=CROPS20)
    ap.add_argument("--dataset", type=Path, default=DATASET)
    ap.add_argument("--splits", type=Path, default=SPLITS)
    ap.add_argument("--split", default="dev")
    ap.add_argument("--baseline", type=Path, default=E00C_DEV / "ann", help="answers of the hint reader (first row); '' for none")
    ap.add_argument("--out", type=Path, help="write the markdown table here too")
    ap.add_argument("--match", help="comma-separated glob patterns: only the variant folders whose name matches (default: all)")
    ap.add_argument("--per-crop-csv", type=Path, help="write one row per crop and variant (metrics, complexity of the crop from the OCR alone, tokens, seconds, $)")
    ap.add_argument("--prove", action="store_true", help="score --baseline and compare with --csv; exit 1 on any difference")
    ap.add_argument("--csv", type=Path, default=E00C_DEV / "samples.csv")
    a = ap.parse_args(argv)
    crops = read_crops(a.crops)
    kw = dict(dataset=a.dataset, splits=a.splits, split=a.split)
    if a.prove:
        d = prove(a.baseline, a.csv, crops, **kw)
        print("\n".join(d) if d else "every number matches")
        return 1 if d else 0
    rows, per_crop = [], []
    cx = {c: complexity(c) for c in crops} if a.per_crop_csv else {}
    if str(a.baseline):
        ev = evaluate(a.baseline, crops, **kw)
        rows.append(row_of("e00c (the hints)", ev, None, len(crops)))
        if a.per_crop_csv:
            per_crop += crop_rows("e00c", "e00c", ev, None, cx)
    pats = [x.strip() for x in a.match.split(",")] if a.match else None
    for d in sorted(p for p in a.root.iterdir() if p.is_dir() and not p.name.startswith("_")) if a.root.is_dir() else []:
        if not any(d.glob("*.ann")) or (pats and not any(fnmatch.fnmatch(d.name, x) for x in pats)):
            continue
        ev, cs = evaluate(d, crops, **kw), call_stats(d / "calls.jsonl", crops)
        rows.append(row_of(d.name, ev, cs, len(crops)))
        if a.per_crop_csv:
            model = ""
            if (d / "calls.jsonl").is_file():
                model = next((json.loads(l).get("model", "") for l in (d / "calls.jsonl").read_text().splitlines() if l.strip()), "")
            per_crop += crop_rows(d.name, model, ev, cs, cx)
    if a.per_crop_csv:
        a.per_crop_csv.parent.mkdir(parents=True, exist_ok=True)
        with open(a.per_crop_csv, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, CSV_COLS, restval="")
            w.writeheader()
            w.writerows(per_crop)
    text = table(rows)
    print(text)
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
