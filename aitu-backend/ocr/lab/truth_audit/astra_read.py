"""Blind readings of crops by a GPT-6 model through `codex exec`, with no tools (plan 3.1, task 3.1.1.2).

Codex cannot start its own sandbox inside the session's sandbox (`bwrap: setting up uid map: Permission denied`), so the
reader gets no shell: every image is made beforehand and attached (`-i`): a grid of the crop (pixel labels), zoom
tiles (each pentagrama, in overlapping parts, scale 3, with their pixel box), the context strip and the línea. The
measured staff lines (`images.lines`) go in the text. The prompt is the format part of the Phase 3 transcriber
(`lab/prompts/transcriber.md`, from "## The format" to the end). No truth is shown.

The answer (one ```text block) is written to `<out>/<crop>/read.ann` and checked with `gold.py check`; when it fails,
one repair call gets the errors. Tokens of each call: `<out>/<crop>/call.json` and `<out>/calls.jsonl`. Calls go through `lab.llm.codex_vision.call`
(3.1.2's runner: the client context cut to about 1.1 k tokens); the run stops at the first quota error.

    PYTHONPATH=ocr:src .venv/bin/python -m lab.truth_audit.astra_read --crops audit80.txt \
        --out /mnt/ssd2/aimpromptu/ocr/runs/phase3.1/truth-audit/astra [--workers 4] [--model gpt-6.2-astra] [--effort high]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np

OCR = Path(__file__).resolve().parents[2]
BACKEND = OCR.parent
SAMPLES = OCR / "dataset" / "samples"
CROPS = Path("/mnt/ssd2/aimpromptu/ocr/crops/dataset")
PY = [str(BACKEND / ".venv" / "bin" / "python")]
ENV = {**os.environ, "PYTHONPATH": "ocr:src", "CUDA_VISIBLE_DEVICES": "", "PYTHONDONTWRITEBYTECODE": "1"}

HEADER = """You write the annotation (`.ann`) of one crop of a printed piano score: every notehead, its grupos and the marks,
as printed. Your text becomes a ground truth, so it must be exactly right. You have no tools: every image you need is
attached, in this order:

{images}

CTX (the given context line; check its clefs against the línea and count the armadura in both pentagramas): {ctx}
FIRST: {first} (yes = the crop is the first compás of its línea and shows the clefs and the armadura)

The staff lines measured by a program on the crop (y in pixels of the crop; a head's place is decided by its centre y
against these numbers):
{lines}

Work in this order: (1) check the context line; (2) list for yourself, pentagrama by pentagrama, left to right, every
head with its x and y, its place, its stem and where the stem ends, every grupo with the líneas gruesas on each side of
every stem, every sign, dot, small head, digit, clef, bar line, octava line, trino, and every silencio (so that none is
read as a note); use the zoom tiles for every chord, ledger line, sign, grupo end and small head; (3) write the
annotation; (4) read it again against the crop, column by column, with the check list below.

Your final answer is ONLY the annotation, in one ```text block, starting with `ann 1` and the ctx line. If a part
cannot be read, still write your best reading and put a comment line `# unsure: <what>` at that place.

The format follows (the words of the format, then the check list and two examples).

"""

REPAIR = """Your annotation below does not pass the validator. Fix every error (a warning stays only when the print really
shows that case) and answer again with ONLY the whole corrected annotation in one ```text block.

Validator output:
{errors}

Your annotation:
```text
{ann}
```"""


def crop_rows() -> dict[str, dict]:
    return {r["id"]: r for r in map(json.loads, open(SAMPLES / "crops.jsonl"))}


def format_part() -> str:
    text = (OCR / "lab" / "prompts" / "transcriber.md").read_text()
    return text[text.index("## The format"):]


def rgb(src: Path, dst: Path) -> Path:
    img = cv2.imread(str(src), cv2.IMREAD_COLOR)
    cv2.imwrite(str(dst), img)
    return dst


def run_images(*args: str) -> dict:
    p = subprocess.run(PY + ["-m", "lab.prompts.images", *args], cwd=BACKEND, env=ENV, capture_output=True, text=True)
    return json.loads(p.stdout.strip().splitlines()[-1])


def make_images(row: dict, work: Path) -> tuple[list[tuple[Path, str]], dict]:
    crop = CROPS / row["image"]
    imgs: list[tuple[Path, str]] = []
    run_images("grid", str(crop), str(work / "grid.png"))
    imgs.append((work / "grid.png", "the crop with a dotted grid; the labels are pixels of the crop"))
    lines = run_images("lines", str(crop), "--ctx", row["ctx"])
    h, w = cv2.imread(str(crop), cv2.IMREAD_GRAYSCALE).shape
    staffs = [p["lines_y"] for p in lines.get("pentagramas", [])]
    names = [p.get("name", f"pentagrama {k + 1}") for k, p in enumerate(lines.get("pentagramas", []))]
    parts = max(1, int(np.ceil(w / 260)))
    step = w / parts
    for k, ys in enumerate(staffs):
        sp = (ys[-1] - ys[0]) / 4
        top = ys[0] - 5 * sp if k == 0 else max(ys[0] - 5 * sp, (staffs[k - 1][-1] + ys[0]) / 2)
        bot = ys[-1] + 5 * sp if k == len(staffs) - 1 else min(ys[-1] + 5 * sp, (ys[-1] + staffs[k + 1][0]) / 2)
        for j in range(parts):
            x0, x1 = max(0, j * step - 30), min(w, (j + 1) * step + 30)
            out = work / f"zoom-{k + 1}-{j + 1}.png"
            r = run_images("zoom", str(crop), str(x0), str(max(0, top)), str(x1), str(min(h, bot)), str(out), "--scale", "3")
            imgs.append((out, f"zoom x3 of pentagrama {names[k]}, crop box x {r['box'][0]}-{r['box'][2]}, y {r['box'][1]}-{r['box'][3]}"))
    if not staffs:  # no lines found: two halves of the whole crop
        for j in range(2):
            out = work / f"zoom-0-{j + 1}.png"
            r = run_images("zoom", str(crop), str(j * w / 2 - 20), "0", str((j + 1) * w / 2 + 20), str(h), str(out), "--scale", "2")
            imgs.append((out, f"zoom x2, crop box x {r['box'][0]}-{r['box'][2]}"))
    imgs.append((rgb(CROPS / row["context_image"], work / "context.png"), "CONTEXT: the start of the línea (clefs, armadura)"))
    imgs.append((rgb(CROPS / row["linea_image"], work / "linea.png"), "LINEA: the whole línea, the crop framed in green"))
    return imgs, lines


QUOTA = {"hit": False}


def codex(prompt: str, images: list[Path], d: Path, tag: str, model: str, effort: str) -> tuple[str, dict]:
    """One call through the runner of 3.1.2 (`lab.llm.codex_vision.call`, every cut of the client context on)."""
    from lab.llm.codex_vision import call

    r = call(prompt, images, model=model, effort=effort, log=d.parent / "calls-codex.jsonl", tag=f"{d.name}:{tag}", timeout=1800)
    (d / f"{tag}.last.txt").write_text(r.get("text") or "")
    if r.get("quota"):
        QUOTA["hit"] = True
    return r.get("text") or "", {"rc": r.get("rc"), "seconds": r.get("seconds"), "ok": r.get("ok"), "quota": r.get("quota"),
                                 **(r.get("usage") or {}), "rate_limits": r.get("rate_limits")}


def extract(text: str) -> str | None:
    m = re.findall(r"```(?:text)?\n(.*?)```", text, re.S)
    body = m[-1] if m else text
    return body.strip() + "\n" if body.strip().startswith("ann 1") else None


def check(path: Path) -> tuple[bool, str]:
    p = subprocess.run(PY + ["ocr/lab/gold.py", "check", str(path)], cwd=BACKEND, env=ENV, capture_output=True, text=True)
    out = (p.stdout + p.stderr).strip()
    return out.endswith(": ok"), out


def read_one(crop: str, row: dict, out: Path, model: str, effort: str) -> dict:
    d = out / crop
    work = d / "work"
    work.mkdir(parents=True, exist_ok=True)
    ann = d / "read.ann"
    if ann.is_file() and ann.stat().st_size > 0:
        return {"crop": crop, "skipped": True}
    if QUOTA["hit"]:
        return {"crop": crop, "skipped": True, "reason": "quota"}
    imgs, lines = make_images(row, work)
    listing = "\n".join(f"{i + 1}. {desc}" for i, (_, desc) in enumerate(imgs))
    lines_txt = json.dumps({k: lines[k] for k in ("pentagramas", "warnings", "note") if k in lines})
    prompt = HEADER.format(images=listing, ctx=row["ctx"], first="yes" if row["compases"][0] == 1 else "no",
                           lines=lines_txt) + format_part()
    calls = []
    text, u = codex(prompt, [p for p, _ in imgs], d, "read", model, effort)
    calls.append(u)
    body = extract(text)
    ok, msg = False, "no ```text block starting with `ann 1`"
    if body:
        ann.write_text(body)
        ok, msg = check(ann)
    if not ok and not QUOTA["hit"]:
        text2, u2 = codex(REPAIR.format(errors=msg, ann=body or text), [], d, "repair", model, effort)
        calls.append(u2)
        body2 = extract(text2)
        if body2:
            ann.write_text(body2)
            ok, msg = check(ann)
    res = {"crop": crop, "model": model, "effort": effort, "valid": ok, "check": msg[-300:], "calls": calls,
           "images": len(imgs)}
    (d / "call.json").write_text(json.dumps(res))
    return res


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--crops", required=True, help="file: one crop id per line (the last word before any #)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--model", default="gpt-6.2-astra")
    ap.add_argument("--effort", default="high")
    a = ap.parse_args()
    ids = [ln.split("#")[0].split()[-1] for ln in open(a.crops) if ln.split("#")[0].strip()]
    rows = crop_rows()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(a.workers) as ex:
        for res in ex.map(lambda c: read_one(c, rows[c], out, a.model, a.effort), ids):
            print(json.dumps(res), flush=True)
            with open(out / "calls.jsonl", "a") as f:
                f.write(json.dumps(res) + "\n")


if __name__ == "__main__":
    main()
