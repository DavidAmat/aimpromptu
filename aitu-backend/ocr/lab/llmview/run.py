"""Run the one-image variants of subphase 3.1.3 (Sol low through `codex exec`): B (the `.ann` of v6), C (the view), D (the edit list).

    PYTHONPATH=ocr taskset -c 16-31 uv run python -m lab.llmview.run --variant B16 --crops /mnt/ssd2/aimpromptu/ocr/runs/phase31/llmview/dev60.txt \
        --out /mnt/ssd2/aimpromptu/ocr/runs/phase31/llmview/B16 [--jobs 1] [--budget 70] [--split dev] [--errors errors.txt] [--dry-run]
    ... --dry-run   builds every image and prompt under <out>/_inputs/ and writes manifest.json, makes NO call (meter not read)

Variants: B<S> / C<S> / D<S>, S = px per staff space (24 = the crop as rendered): B24, B16, C16, D16 ... (see `lab.llmview.inputs`). `--errors F` appends the
text of F as a "common errors" section to the prompt of any variant.
Answers: `<out>/<crop>.ann` (B: the cleaned answer; C: `from_view(view, ctx, geo, bar_kinds)`; D: `edits.apply(base, answer)` then `from_view`; then
`lab.llmview.post.post` = dedupe + the clef and key marks of a línea start, unless `--no-post`; the converted answer before post is `<out>/_pre/<crop>.ann`), the raw final
answer `<out>/_raw/<crop>.txt` (+ `<crop>.first.txt` when a repair call was made), the first converted answer `<out>/_first/<crop>.ann`, calls
`<out>/calls.jsonl` (tags `<variant>:<crop>`, `<variant>:<crop>:repair`, as `lab.llm.trials`, so `lab.llm.trials_score --root <parent> --crops F --split dev|val`
reads the folder). One repair call per crop whose answer fails the parser, the validator or the converter (the error text goes into the prompt).
Calls stop at the meter (5-hour or weekly window at --limit-percent) and after a quota error; a rerun skips the crops that have an `.ann`.
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import time
from pathlib import Path

from lab.llmview import inputs as I
from lab.llmview.post import post

MODEL, EFFORT = "gpt-6.2-sol", "low"
LIMIT_PERCENT = 80
V6_MANIFEST = I.RUNS / "phase31" / "trials" / "v6" / "_inputs" / "manifest.json"
TOKEN_PX = 780  # one image token per ~780 px (3.1.2: 565x539 -> 418 tokens)


# ------------------------------------------------------------------------------------------------ answers


def clean_answer(text: str) -> str:
    """The text of a final message: code fences and blank edges removed (as `lab.llm.trials.clean_answer`)."""
    lines = [l for l in text.strip().splitlines() if not l.strip().startswith("```")]
    return "\n".join(lines).strip() + ("\n" if lines else "")


def ann_problems(text: str) -> list[str]:
    from lab.mixed.run import problems

    return problems(text) if text.strip() else ["error parse: empty"]


def convert(kind: str, answer: str, inp: dict) -> tuple[str, list[str]]:
    """(the `.ann` text, the problems) of an answer of the variant. A conversion error gives ("", [its text])."""
    if kind == "B":
        return answer, ann_problems(answer)
    from lab.llmview import view

    try:
        if kind == "D":
            from lab.llmview import edits

            base = inp["base_view"]
            text = edits.apply(base, answer)
        else:
            if not answer.strip():
                return "", ["error: empty answer"]
            text = answer
        # the segmenter's bar kinds go to the bars of the view in order, only when the counts line up (as `baseline07_segcut._give_bar_kinds`)
        n_bars = sum(1 for l in text.splitlines() if re.match(r"\s*bar\b", l))
        kinds = inp["bar_kinds"] if n_bars == len(inp["bar_kinds"]) else None
        ann = view.from_view(text, inp["row"]["ctx"], geo=inp["geo"], bar_kinds=kinds)
    except Exception as e:  # ViewError, EditError (and anything a converter raises on an odd answer)
        name = type(e).__name__
        return "", [f"error {'edit' if kind == 'D' else 'view'} ({name}): {e}"]
    return ann, ann_problems(ann)


def repair_prompt(kind: str, prompt: str, errors: list[str], previous: str) -> str:
    prev = previous if previous.strip() else "(no answer was returned)"
    what = {"B": "annotation", "C": "view", "D": "list of edits"}[kind]
    again = {"B": "answer with the corrected FULL annotation (same rules, same output: only the annotation text)",
             "C": "answer with the corrected FULL view (same rules, same output: only the view text, no header)",
             "D": "answer with the corrected FULL list of edits (same rules; the numbers still refer to the base reading; only the edits)"}[kind]
    return (prompt + f"\n## Repair\nYour previous answer (below) is not a valid {what}. Errors found by the checker:\n" + "\n".join(errors[:20])
            + f"\n\nYour previous answer:\n{prev}\n\nLook at the image again and {again}.\n")


# ------------------------------------------------------------------------------------------------ meter


def meter_stop(limit: float = LIMIT_PERCENT) -> str | None:
    """None when the plan has room; else why not (reading the meter is no model call)."""
    from lab.llm import codex_vision

    m = codex_vision.usage_meter()
    if not m:
        return "the usage meter gave no answer"
    if m.get("error"):
        return f"the usage meter failed: {m['error']}"
    for key, name in (("primary", "5-hour"), ("secondary", "weekly")):
        w = m.get(key)
        if w and w.get("used_percent") is not None and w["used_percent"] >= limit:
            return f"{name} window at {w['used_percent']} % (limit {limit})"
    return None


def result_stop(r: dict | None, limit: float = LIMIT_PERCENT) -> bool:
    """After a call: a quota error, or the meter reading the call took is at the limit."""
    if not r:
        return False
    if r.get("quota"):
        return True
    rl = r.get("rate_limits") or {}
    for key in ("primary", "secondary"):
        w = rl.get(key) if isinstance(rl, dict) else None
        if w and (w.get("used_percent") or 0) >= limit:
            return True
    return False


# ------------------------------------------------------------------------------------------------ dry run


def est_tokens(size: tuple[int, int]) -> int:
    return round(size[0] * size[1] / TOKEN_PX)


def v6_rows(cids: list[str]) -> list[dict]:
    if not V6_MANIFEST.is_file():
        return []
    want = set(cids)
    return [r for r in json.loads(V6_MANIFEST.read_text()) if r["tag"].split(":", 1)[-1] in want]


def summarize(rows: list[dict], v6: list[dict]) -> dict:
    med = statistics.median
    out = {"crops": len(rows), "image_px_median": med(r["w"] * r["h"] for r in rows) if rows else None,
           "image_tokens_median": med(r["image_tokens"] for r in rows) if rows else None,
           "prompt_chars_median": med(r["prompt_chars"] for r in rows) if rows else None,
           "width_line": sum(1 for r in rows if r["width_line"]), "no_width_line": sum(1 for r in rows if not r["width_line"])}
    if v6:
        out["v6"] = {"crops": len(v6), "image_tokens_median": med(r["est_image_tokens"] for r in v6), "prompt_chars_median": med(r["prompt_chars"] for r in v6),
                     "image_px_median": med(sum(w * h for _n, w, h in r["images"]) for r in v6)}
    return out


def debug_draw(geo_text: str, image: Path, dst: Path, zoom: int = 3) -> int:
    """Draw the HEADS and STAVES of a geometry TEXT on the image (zoomed) to see that the numbers fall on the print. Returns the number of heads drawn."""
    from PIL import Image, ImageDraw

    im = Image.open(image).convert("RGB")
    im = im.resize((im.width * zoom, im.height * zoom), Image.LANCZOS)
    dr = ImageDraw.Draw(im, "RGBA")
    W = im.width // zoom
    n = 0
    bw = bh = 0.0
    for line in geo_text.splitlines():
        m = re.match(r"HEADS .*box (\d+)x(\d+) around", line)
        if m:
            bw, bh = int(m.group(1)), int(m.group(2))
        m = re.match(r"([A-Za-z0-9]+): (\d+) (\d+) (\d+) (\d+) (\d+) \| (\d+) (\d+) (\d+) (\d+) (\d+)$", line)
        if m:  # a staff: y of the five lines at x=0 and at x=W
            v = [int(x) for x in m.groups()[1:]]
            for i in range(5):
                dr.line([(0, v[i] * zoom), (W * zoom, v[5 + i] * zoom)], fill=(0, 170, 200, 200), width=1)
            continue
        m = re.match(r"(h|e)(\d+) \S+ (\d+),(\d+) s(-?\d+) ", line)
        if m and bw:
            x, y = int(m.group(3)), int(m.group(4))
            small = " small" in line or " grace" in line
            w, h = (bw * 0.75, bh * 0.75) if small else (bw, bh)
            dr.rectangle([(x - w / 2) * zoom, (y - h / 2) * zoom, (x + w / 2) * zoom, (y + h / 2) * zoom], outline=(255, 0, 0, 255), width=2)
            dr.ellipse([x * zoom - 2, y * zoom - 2, x * zoom + 2, y * zoom + 2], fill=(255, 0, 0, 255))
            n += 1
    dst.parent.mkdir(parents=True, exist_ok=True)
    im.save(dst)
    return n


def dry_run(variant: str, cids: list[str], out: Path, split: str | None, errors: str | None, ann_dir: Path | None, dets_dir: Path | None) -> int:
    inputs = out / "_inputs"
    rows, skipped = [], []
    first = None
    for cid in cids:
        try:
            inp = I.build(cid, variant, inputs, split, ann_dir, dets_dir, errors, need_views=False)
        except I.MissingInput as e:
            skipped.append(f"{cid}: {e}")
            continue
        w, h = inp["size"]
        rows.append({"crop": cid, "w": w, "h": h, "image_tokens": est_tokens(inp["size"]), "prompt_chars": len(inp["prompt"]), "width_line": inp["width_line"],
                     "views_missing": inp["views_missing"]})
        first = first or inp
    summ = summarize(rows, v6_rows([r["crop"] for r in rows]))
    summ["skipped"] = skipped
    summ["views_missing"] = any(r["views_missing"] for r in rows)
    (inputs).mkdir(parents=True, exist_ok=True)
    (inputs / "manifest.json").write_text(json.dumps({"variant": variant, "summary": summ, "crops": rows}, indent=1, default=str))
    if first is not None:
        n = debug_draw(first["geo_text"], first["image"], out / f"_debug_{first['cid']}.png")
        summ["debug_heads_drawn"] = n
    print(json.dumps(summ, indent=1, default=str))
    return 0


# ------------------------------------------------------------------------------------------------ the run


def run_variant(variant: str, cids: list[str], out: Path, budget: int, split: str | None, errors: str | None, ann_dir: Path | None, dets_dir: Path | None,
                limit: float = LIMIT_PERCENT, jobs: int = 1, effort: str = EFFORT, model: str = MODEL, do_post: bool = True) -> dict:
    from lab.llm import codex_vision

    kind, _S = I.parse_variant(variant)
    out.mkdir(parents=True, exist_ok=True)
    for sub in ("_first", "_raw", "_pre") if do_post else ("_first", "_raw"):
        (out / sub).mkdir(exist_ok=True)
    log = out / "calls.jsonl"
    todo = [c for c in cids if not (out / f"{c}.ann").is_file()]
    built: dict[str, dict] = {}
    skipped: list[str] = []
    for cid in todo:
        try:
            inp = I.build(cid, variant, out / "_inputs", split, ann_dir, dets_dir, errors, need_views=True)
        except I.MissingInput as e:
            skipped.append(f"{cid}: {e}")
            continue
        if kind == "D":  # the base view without numbers: what `edits.apply` edits
            from lab.llmview.view import to_view

            inp["base_view"] = to_view(inp["e00c"]) if inp["e00c"] != I.NO_READING else ""
        built[cid] = inp
    todo = [c for c in todo if c in built]
    jlist = [dict(prompt=built[c]["prompt"], images=[built[c]["image"]], model=model, effort=effort, log=log, tag=f"{variant}:{c}") for c in todo]
    results = codex_vision.run_many(jlist, max_parallel=jobs, budget=budget, stop=lambda r: result_stop(r, limit)) if jlist else []
    made = sum(1 for r in results if r is not None)
    stopped = "a call hit the quota or a meter reading at the limit" if any(result_stop(r, limit) for r in results if r) else None
    answers: dict[str, str] = {}  # the raw final answer
    anns: dict[str, str] = {}
    errs: dict[str, list[str]] = {}
    ran = [c for c, r in zip(todo, results) if r is not None]
    for cid, r in zip(todo, results):
        if r is None:
            continue
        raw = clean_answer(r.get("text", "")) if r.get("ok") and r.get("text", "").strip() else ""
        answers[cid] = raw
        anns[cid], errs[cid] = convert(kind, raw, built[cid]) if raw.strip() else ("", ["error: no answer returned"])
        (out / "_first" / f"{cid}.ann").write_text(anns[cid])
        (out / "_raw" / f"{cid}.first.txt").write_text(raw)
    bad = [c for c in ran if errs[c]]
    repairs = 0
    if bad and not stopped:
        rjobs = [dict(prompt=repair_prompt(kind, built[c]["prompt"], errs[c], answers.get(c, "")), images=[built[c]["image"]], model=model, effort=effort, log=log,
                      tag=f"{variant}:{c}:repair") for c in bad]
        rres = codex_vision.run_many(rjobs, max_parallel=jobs, budget=max(0, budget - made), stop=lambda r: result_stop(r, limit))
        for cid, r in zip(bad, rres):
            if r is None:
                continue
            repairs += 1
            if result_stop(r, limit):
                stopped = "a call hit the quota or a meter reading at the limit"
            raw2 = clean_answer(r.get("text", "")) if r.get("ok") and r.get("text", "").strip() else ""
            ann2, e2 = convert(kind, raw2, built[cid]) if raw2.strip() else ("", ["error: no answer returned"])
            if not e2 or len(e2) < len(errs[cid]):  # repaired, or at least better (as lab.llm.trials)
                answers[cid], anns[cid], errs[cid] = raw2, ann2, e2
        made += repairs
    for cid in ran:
        (out / "_raw" / f"{cid}.txt").write_text(answers.get(cid, ""))
        if not stopped or not errs[cid]:  # when stopped an invalid answer is not final: a rerun does the crop again
            final = anns.get(cid, "")
            if do_post:
                (out / "_pre" / f"{cid}.ann").write_text(final)
                if final.strip():
                    final = post(final, cid)
            (out / f"{cid}.ann").write_text(final)
    summary = {"variant": variant, "crops": len(todo), "calls": made, "repair_calls": repairs, "still_invalid": sorted(c for c in ran if errs[c]),
               "not_run": sorted(c for c in todo if c not in ran), "skipped_inputs": skipped, "stopped": stopped, "at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    (out / "_summary.json").write_text(json.dumps(summary, indent=1))
    return summary


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--variant", required=True, help="B<S>, C<S> or D<S>: S px per staff space (B24, B16, C16, D16 ...)")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--crops", type=Path, default=I.LLMVIEW / "dev60.txt")
    ap.add_argument("--split", choices=("dev", "val"), help="where the e00c readings (hints) come from; default: the split of each crop")
    ap.add_argument("--jobs", type=int, default=1, help="calls at once (1 = one by one; at most 3)")
    ap.add_argument("--effort", default=EFFORT)
    ap.add_argument("--budget", type=int, default=70, help="most calls (first calls and repairs together)")
    ap.add_argument("--limit-percent", type=float, default=LIMIT_PERCENT)
    ap.add_argument("--errors", type=Path, help="a text file appended to the prompt as a 'common errors' section")
    ap.add_argument("--ann-dir", type=Path, help="e00c readings folder (default per split)")
    ap.add_argument("--dets-dir", type=Path, help="D2 detections folder (default: runs/phase31/trials/dets-d2)")
    ap.add_argument("--no-post", action="store_true", help="write the converted answers as they are (no dedupe, no clef/key marks of a línea start)")
    ap.add_argument("--dry-run", action="store_true", help="build every image and prompt under <out>/_inputs/, make no call")
    a = ap.parse_args(argv)
    kind, _ = I.parse_variant(a.variant)
    cids = I.read_list(a.crops)
    errors = a.errors.read_text() if a.errors else None
    if a.dry_run:
        return dry_run(a.variant, cids, a.out, a.split, errors, a.ann_dir, a.dets_dir)
    if kind in "CD":
        try:
            I.view_modules(True)
        except ImportError as e:
            print(f"STOP: variant {a.variant} needs lab.llmview.view / lab.llmview.edits ({e})", file=sys.stderr)
            return 2
    why = meter_stop(a.limit_percent)
    if why:
        print(f"STOP before {a.variant}: {why}", file=sys.stderr)
        return 3
    s = run_variant(a.variant, cids, a.out, a.budget, a.split, errors, a.ann_dir, a.dets_dir, a.limit_percent, max(1, a.jobs), a.effort, do_post=not a.no_post)
    print(json.dumps(s))
    return 4 if s["stopped"] else 0


if __name__ == "__main__":
    sys.exit(main())
