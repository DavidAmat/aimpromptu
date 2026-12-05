"""m5: a judge on the disagreements of two readings (try 2 = A, m3 = B) of the mixed reader; one gpt-6.2-sol-medium call per disagreeing crop.

    PYTHONPATH=ocr:src python -m lab.mixed.judge --crops <list> --a <dir A> --b <dir B> --out <folder> [--jobs 3] [--budget 80]

Agreeing crops (`gold.diff_lines` says agree) take A's text; the others get one judge call (+ repair as in run.py). Writes ``<out>/<crop>.ann``,
``<out>/calls.jsonl`` (seconds, usage per call), ``<out>/agree.txt`` and ``<out>/disagree.txt``.
"""

from __future__ import annotations

import argparse
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from lab.mixed import hints as H
from lab.mixed import run as R

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent))
import gold  # noqa: E402


def judge_prompt(row: dict, out: Path, a: str, b: str, lines: list[str], ann_dir: Path) -> str:
    cid = row["id"]
    im, text = H.hint(row, (ann_dir / f"{cid}.ann").read_text())
    hp = out / "_hints" / f"{cid}.hint.png"
    hp.parent.mkdir(parents=True, exist_ok=True)
    im.save(hp)
    (out / "_texts").mkdir(exist_ok=True)
    (out / "_texts" / f"{cid}.A.ann").write_text(a)
    (out / "_texts" / f"{cid}.B.ann").write_text(b)
    return ((HERE / "judge_prompt.md").read_text() + "\n## This crop\n"
            f"Context line (copy it as line 2): {row['ctx']}\n"
            f"- CLEAN CROP: {H.IMAGES / row['image']}\n"
            f"- HINT IMAGE (2x, the OCR findings drawn light on the crop): {hp}\n"
            f"- LINEA IMAGE (the whole system, for clefs and key at its left end): {H.IMAGES / row['linea_image']}\n"
            f"- Reading A: {out / '_texts' / (cid + '.A.ann')}\n- Reading B: {out / '_texts' / (cid + '.B.ann')}\n"
            "\n### Reading A\n" + a + "\n### Reading B\n" + b + "\n### Differences (a = A, b = B)\n" + "\n".join(lines)
            + f"\n\nWrite the final annotation to: {out / (cid + '.ann')}\n")


def one(row: dict, out: Path, a: str, b: str, lines: list[str], ann_dir: Path, budget: int) -> None:
    cid = row["id"]
    target = out / f"{cid}.ann"
    prompt = judge_prompt(row, out, a, b, lines, ann_dir)
    work = out / "_work" / cid
    work.mkdir(parents=True, exist_ok=True)
    (out / "_logs").mkdir(exist_ok=True)
    text = None
    for attempt in (1, 2):
        text = R.call(prompt, work, out / "_logs" / f"{cid}.{attempt}.log", target, out, cid, attempt, False, budget)
        if text is not None:
            break
    if text is None:
        target.write_text(a)  # the judge failed twice: fall back to A (counted in calls.jsonl, ok=false)
        return
    errs = R.problems(text)
    if errs:
        (out / "_logs" / f"{cid}.first.ann").write_text(text)
        fix = (prompt + "\n## Repair\nYour previous answer (below) is not a valid annotation. Errors found by the checker:\n" + "\n".join(errs[:20])
               + "\n\nYour previous answer:\n" + text + f"\n\nLook at the images again and write the corrected FULL annotation to {target}.\n")
        text2 = R.call(fix, work, out / "_logs" / f"{cid}.repair.log", target, out, cid, 3, True, budget)
        if text2 is not None and not R.problems(text2):
            return
        target.write_text(text2 if text2 is not None and len(R.problems(text2)) < len(errs) else text)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--crops", type=Path, required=True)
    ap.add_argument("--a", type=Path, required=True)
    ap.add_argument("--b", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--model", default="gpt-6.2-sol-medium")
    ap.add_argument("--jobs", type=int, default=3)
    ap.add_argument("--budget", type=int, default=80)
    x = ap.parse_args()
    R.MODEL = x.model
    x.out.mkdir(parents=True, exist_ok=True)
    agree, todo = [], []
    for cid in [l.strip() for l in x.crops.read_text().splitlines() if l.strip()]:
        a, b = (x.a / f"{cid}.ann").read_text(), (x.b / f"{cid}.ann").read_text()
        try:
            ok, lines = gold.diff_lines(a, b)
        except Exception as e:  # a reading that does not parse: judge it
            ok, lines = False, [f"error comparing: {e}"]
        if ok:
            agree.append(cid)
            (x.out / f"{cid}.ann").write_text(a)
        else:
            todo.append((cid, a, b, lines))
    (x.out / "agree.txt").write_text("\n".join(agree) + "\n")
    (x.out / "disagree.txt").write_text("\n".join(t[0] for t in todo) + "\n")
    todo = [t for t in todo if not (x.out / f"{t[0]}.ann").is_file()]
    with ThreadPoolExecutor(min(x.jobs, 3)) as ex:
        list(ex.map(lambda t: one(H.crop_row(t[0]), x.out, t[1], t[2], t[3], x.a, x.budget), todo))


if __name__ == "__main__":
    main()
