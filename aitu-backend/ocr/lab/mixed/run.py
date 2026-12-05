"""Run the mixed reader: one cursor-agent call (gpt-6.2-sol-low) per crop, at most 3 at the same time.

    PYTHONPATH=ocr python -m lab.mixed.run --crops <list.txt> --out <folder> [--no-hints] [--ann-dir <e00b ann>] [--jobs 3] [--budget 50]

Writes ``<out>/<crop>.ann`` (empty after two failures), ``<out>/calls.jsonl`` (seconds, usage, exit code per call), logs under ``<out>/_logs/``.
Hints mode gives the clean crop, the hint image, the línea image and the hint text; ``--no-hints`` only the clean crop and the línea image.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from lab.mixed import hints as H

HERE = Path(__file__).parent
MODEL = "gpt-6.2-sol-low"
E00B = Path("/mnt/ssd2/aimpromptu/ocr/runs/e00c-val-w4b/val/ann")  # the hints of try 2 (e00c; try 1 used e00b)
lock = threading.Lock()
calls_made = 0


def build_prompt(row: dict, out: Path, with_hints: bool, ann_dir: Path, dets: Path | None = None) -> str:
    cid = row["id"]
    clean, linea = H.IMAGES / row["image"], H.IMAGES / row["linea_image"]
    p = ann_dir / f"{cid}.ann"
    ann = p.read_text() if p.is_file() else "(the reader gave no reading)"
    parts = [(HERE / "prompt.md").read_text() + ((HERE / "prompt_m4_extra.md").read_text() if dets else ""), "\n## This crop\n", f"Context line (copy it as line 2): {row['ctx']}\n"]
    parts.append(f"- CLEAN CROP (the print to read): {clean}\n")
    if with_hints:
        if dets:
            from lab.mixed import hints2

            im, text = hints2.hint(row, ann, json.loads((dets / f"{cid}.json").read_text()))
        else:
            im, text = H.hint(row, ann)
        hp = out / "_hints" / f"{cid}.hint.png"
        hp.parent.mkdir(parents=True, exist_ok=True)
        im.save(hp)
        (out / "_hints" / f"{cid}.hint.txt").write_text(text)
        parts.append(f"- HINT IMAGE (the same crop at 2x scale with the reader's findings drawn on it; the drawing is light, the print is under it): {hp}\n")
    parts.append(f"- LINEA IMAGE (the whole system the crop is cut from, to see the clefs and the key signature at its left end): {linea}\n")
    if with_hints:
        parts.append("\n### Hints (text)\n" + text + "\n")
    parts.append(f"\nWrite the final annotation to: {out / (cid + '.ann')}\n")
    return "".join(parts)


def problems(text: str) -> list[str]:
    """Parser errors and validator errors (not warnings), as `lab/gold.py check` prints them."""
    from aitu_ocr.annotation import parse_all, validate

    ann, errors = parse_all(text)
    out = [f"line {e.line}: error parse: {e}" for e in errors]
    if errors or ann is None:
        return out or ["error parse: empty"]
    return [f"line {p.line if p.line is not None else '?'}: error {p.code}: {p.message}" for p in validate(ann) if p.level == "error"]


def call(prompt: str, work: Path, log: Path, target: Path, out: Path, cid: str, attempt: int, repair: bool, budget: int) -> str | None:
    """One cursor-agent call; returns the text written to ``target`` (None if nothing), logs the call."""
    global calls_made
    with lock:
        if calls_made >= budget:
            raise SystemExit("call budget used")
        calls_made += 1
    target.unlink(missing_ok=True)
    t0 = time.time()
    with open(log, "w") as fh:
        try:
            rc = subprocess.run(
                ["cursor-agent", "-p", "--force", "--trust", "--output-format", "stream-json", "--model", MODEL,
                 "--workspace", str(work), prompt],
                stdin=subprocess.DEVNULL, stdout=fh, stderr=subprocess.STDOUT, timeout=420, cwd=work,
            ).returncode
        except subprocess.TimeoutExpired:
            rc = -9
    secs = time.time() - t0
    usage = None
    quota = False
    for line in log.read_text(errors="replace").splitlines():
        if "quota" in line.lower() or "usage limit" in line.lower():
            quota = True
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        if ev.get("type") == "result" and ev.get("usage"):
            usage = ev["usage"]
    text = target.read_text() if target.is_file() else None
    ok = bool(text and text.strip().startswith("ann 1"))
    with lock, open(out / "calls.jsonl", "a") as f:
        f.write(json.dumps({"crop": cid, "attempt": attempt, "repair": repair, "seconds": round(secs, 1), "rc": rc, "ok": ok,
                            "quota": quota, "usage": usage}) + "\n")
    return text if ok else None


def one_call(row: dict, out: Path, with_hints: bool, ann_dir: Path, budget: int, dets: Path | None = None) -> None:
    cid = row["id"]
    target = out / f"{cid}.ann"
    prompt = build_prompt(row, out, with_hints, ann_dir, dets)
    work = out / "_work" / cid
    work.mkdir(parents=True, exist_ok=True)
    (out / "_logs").mkdir(exist_ok=True)
    text = None
    for attempt in (1, 2):  # a call that wrote nothing is tried once more
        text = call(prompt, work, out / "_logs" / f"{cid}.{attempt}.log", target, out, cid, attempt, False, budget)
        if text is not None:
            break
    if text is None:
        target.write_text("")
        return
    errs = problems(text)
    if errs:  # one repair call: the same images, the answer and the exact errors
        first = out / "_logs" / f"{cid}.first.ann"
        first.write_text(text)
        fix = (prompt + "\n## Repair\nYour previous answer (below) is not a valid annotation. Errors found by the checker:\n"
               + "\n".join(errs[:20]) + "\n\nYour previous answer:\n" + text
               + f"\n\nLook at the images again and write the corrected FULL annotation to {target} (same rules, same output).\n")
        text2 = call(fix, work, out / "_logs" / f"{cid}.repair.log", target, out, cid, 3, True, budget)
        if text2 is not None and not problems(text2):
            return  # repaired: target holds it
        better = text2 if text2 is not None and len(problems(text2)) < len(errs) else text
        target.write_text(better)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--crops", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--no-hints", action="store_true")
    ap.add_argument("--ann-dir", type=Path, default=E00B)
    ap.add_argument("--model", default=MODEL, help="cursor-agent model, e.g. gpt-6.2-sol-medium")
    ap.add_argument("--dets", type=Path, default=None, help="m4: folder of the e05 detections JSON (uses lab.mixed.hints2)")
    ap.add_argument("--jobs", type=int, default=3)
    ap.add_argument("--budget", type=int, default=50, help="most calls in this run")
    a = ap.parse_args()
    globals()["MODEL"] = a.model
    a.out.mkdir(parents=True, exist_ok=True)
    ids = [l.strip() for l in a.crops.read_text().splitlines() if l.strip()]
    todo = [H.crop_row(i) for i in ids if not (a.out / f"{i}.ann").is_file()]
    with ThreadPoolExecutor(min(a.jobs, 3)) as ex:
        list(ex.map(lambda r: one_call(r, a.out, not a.no_hints, a.ann_dir, a.budget, a.dets), todo))


if __name__ == "__main__":
    main()
