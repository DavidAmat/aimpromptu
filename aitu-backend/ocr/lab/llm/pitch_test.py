"""Pitch test: why does a vision model misread pitches, and does a better prompt fix it? 20 dev crops, the first 3 note columns of EVERY staff of the crop
(letter + octave, key not applied), truth from the `.ann`.

    PYTHONPATH=ocr taskset -c 16-31 uv run python -m lab.llm.pitch_test --model opencode-go/gpt-6-luna --prompts P0 P1 P2 P3 [--budget 90]
    ... --score-only      score what is on disk and write the report

Prompts (the clean crop is the only image):
  P0  the pixel prompt of `opencode_checks.py` made to ask every staff (no clef, no method)
  P1  P0 + an explicit method (find the clef, number the lines, count each head's staff step from the bottom line, count ledger lines, chords bottom to top)
  P2  P1 + the STAVES and HEADS lines of the geometry text (staff line y at both edges, head centres and staff steps; the e00c pitch is taken out)
  P3  P2 with the e00c pitch left in the HEADS lines (how much the model copies the hints)
Answers `<out>/<model>/<P>/<crop>.txt`, calls in `<out>/<model>/<P>/calls.jsonl`, report `<out>/<model>/report.md` + `report.json`.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

from lab.llm import go_cost, opencode_vision as ov
from lab.llm import trials as T
from lab.llm.opencode_checks import PIXEL_PROMPT

OUT = Path("/mnt/ssd2/aimpromptu/ocr/runs/phase31/trials/pitch")
LETTERS = "CDEFGAB"
BOTTOM = {"treble": ("E", 4), "bass": ("G", 2), "alto": ("F", 3), "tenor": ("D", 3)}  # the note on the bottom line
N_COLS = 3


def step(p: str) -> int:
    return int(p[-1]) * 7 + LETTERS.index(p[0])


def staves_of(cid: str) -> dict[str, str]:
    """{staff name: clef at the left edge} from the ctx line of the crop."""
    from aitu_ocr.annotation import parse

    return {s.name: s.clef for s in parse(f"ann 1\n{T.crop_row(cid)['ctx'].strip()}\n").staves}


def truth(cid: str) -> dict[str, list[list[str]]]:
    """{staff: first 3 units that have heads, each as the sorted list of 'C4'-style pitches (accidentals dropped)} from the truth `.ann`."""
    from aitu_ocr.annotation import parse

    ann = parse((T.DATASET / "ann" / f"{cid}.ann").read_text())
    out: dict[str, list[list[str]]] = {s: [] for s in staves_of(cid)}
    for ln in ann.lines:
        parts = getattr(ln, "parts", None)
        if not parts:
            continue
        for name, units in parts.items():
            for u in units:
                if u.heads and len(out[name]) < N_COLS:
                    out[name].append(sorted((h.name for h in u.heads), key=step))
    return out


METHOD = (
    "\n\nMethod (follow it for every staff):\n"
    "1. Find the clef of the staff at its left end (treble, bass, alto or tenor) and note which note sits on its BOTTOM line "
    "(treble: E4, bass: G2, alto: F3, tenor: D3). The key signature is ignored.\n"
    "2. Number the five lines from the bottom: line 1 (bottom) ... line 5 (top). Each line and each space is one step; the bottom line is step 0, the space above it "
    "step 1, line 2 step 2, ... the top line step 8. Below the staff the steps are negative, above the top line 9, 10, ...\n"
    "3. For each note head, count its step from the bottom line: say whether it is on a line or in a space, and count the ledger lines above or below the staff "
    "(a head on or between ledger lines is counted with them; every ledger line is one more line, two steps).\n"
    "4. Name the pitch: start from the bottom-line note and go up by that many letter steps (the letters go C D E F G A B, then the octave number rises after B).\n"
    "5. A chord is several heads on one stem: list EVERY head of the chord, from the lowest to the highest; heads can sit on both sides of the stem when they are a second apart.\n"
    "6. Count the columns of each staff separately from the left, one per rhythmic event; a rest is not a column; a grace note (small head) counts as a column.\n"
)


def base_prompt(cid: str) -> str:
    names = list(staves_of(cid))
    p = PIXEL_PROMPT.split("\n", 1)
    first = (f"The image is a short fragment of a printed piano score with {len(names)} staves, from the top: {', '.join(names)}. "
             "For EACH staff, name the pitch of each of its first three note columns, from the left, as note letter and octave number (scientific pitch notation, "
             "middle C = C4), reading the clef and the ledger lines but NOT applying the key signature or any accidental. If a column is a chord, give all its "
             "pitches from low to high separated by commas; a grace note counts as a column; a rest is not a column. If a staff has fewer than three note columns "
             "in the crop, give the ones it has. Answer exactly in this form and nothing else:\n")
    fmt = "\n".join(f"{n}{k}: <pitches>" for n in names for k in range(1, N_COLS + 1))
    return first + fmt


def geometry_lines(cid: str, keep_pitch: bool) -> str:
    from lab.llm import geom

    t = geom.geometry_text(T.crop_row(cid))
    out, take = [], False
    for ln in t.splitlines():
        if ln.startswith(("STAVES", "HEADS")):
            take = True
        elif ln.startswith(("BARS", "LEDGERS", "STEMS", "BEAMS", "SIGNS", "DOTS", "DIGITS", "OTHER")):
            take = False
        if ln.startswith("GEOMETRY"):
            out.append(ln)
        elif take and not ln.startswith("NOTE:"):
            if ln.startswith(("h", "e")) and not keep_pitch:
                ln = re.sub(r"^(\S+ \S+ \S+ \S+) \S+", r"\1", ln)  # id staff x,y step [pitch removed]
            out.append(ln if keep_pitch or not ln.startswith("HEADS") else ln.replace("x,y step pitch;", "x,y step;"))
    return "\n".join(out)


def unsure_free(t: str) -> str:
    return re.sub(r" unsure\([^)]*\)", "", t)


def prompt(cid: str, which: str) -> str:
    p = base_prompt(cid)
    if which == "P0":
        return p
    p += METHOD
    if which == "P1":
        return p
    geo = unsure_free(geometry_lines(cid, keep_pitch=(which == "P3")))
    p += ("\nThe programmatic OCR measured this crop (it can be wrong or incomplete; the image decides). Coordinates are pixels of the image at 1x, origin top left, y downward. "
          "CAUTION: the `step` of a head in this listing counts from the TOP line (step 0 = top line, 1 = the space below it, ... 8 = the bottom line, negative above the staff, "
          "9 and more below it), the opposite of the method above: the step from the bottom line is 8 - step. Use the listing with the clef to check each head you read.\n" + geo + "\n")
    return p


def parse_answer(text: str, names: list[str]) -> dict[str, list[list[str]]]:
    out: dict[str, list[list[str]]] = {n: [[] for _ in range(N_COLS)] for n in names}
    for ln in text.splitlines():
        m = re.match(r"^\W*([A-Za-z]+)\s*([1-3])\s*:\s*(.*)$", ln.strip())
        if not m or m.group(1) not in out:
            continue
        ps = re.findall(r"([A-G])\s*[#b♯♭]*\s*(-?\d)", m.group(3))
        out[m.group(1)][int(m.group(2)) - 1] = sorted((f"{l}{o}" for l, o in ps), key=step)
    return out


def classify(tr: list[str], an: list[str], clef: str) -> list[str]:
    """Error kinds of one column (empty when right). Heads are paired lowest to lowest when the counts agree."""
    if tr == an:
        return []
    if not an:
        return ["no answer"]
    kinds = []
    if len(an) < len(tr):
        kinds.append("missing chord head")
    elif len(an) > len(tr):
        kinds.append("extra head")
    pair = list(zip(tr, an)) if len(tr) == len(an) else [(t, a) for t, a in zip(tr, an)]
    diffs = [step(a) - step(t) for t, a in pair]
    if len(tr) == len(an) and len(set(diffs)) == 1:
        d = diffs[0]
        kinds.append("one step off" if abs(d) == 1 else "octave" if d % 7 == 0 else "clef (treble read as bass or reverse)" if abs(d) in (12, 5) else f"constant shift of {d} steps")
        return kinds
    for (t, a), d in zip(pair, diffs):
        if d == 0:
            continue
        kind = "one step off" if abs(d) == 1 else "two steps off" if abs(d) == 2 else "octave" if d % 7 == 0 else f"{abs(d)} steps off"
        bl, bo = BOTTOM.get(clef, BOTTOM["treble"])
        place = step(t) - (int(bo) * 7 + LETTERS.index(bl))
        if place < -1 or place > 9:
            kind += " (ledger-line head)"
        kinds.append(kind)
    return kinds


def score_prompt(model_dir: Path, which: str, cids: list[str]) -> dict:
    d = model_dir / which
    asked = right = cols = cols_right = answered = 0
    kinds: Counter = Counter()
    per_crop = {}
    for cid in cids:
        f = d / f"{cid}.txt"
        if not f.is_file():
            continue
        answered += 1
        tr, clefs = truth(cid), staves_of(cid)
        an = parse_answer(f.read_text(), list(tr))
        c_asked = c_right = 0
        for name, columns in tr.items():
            for k, col in enumerate(columns):
                cols += 1
                a = an[name][k]
                ks = classify(col, a, clefs[name])
                cols_right += not ks
                kinds.update(ks)
                n_ok = sum((Counter(col) & Counter(a)).values())
                asked += len(col)
                right += n_ok
                c_asked += len(col)
                c_right += n_ok
        per_crop[cid] = (c_right, c_asked)
    return {"prompt": which, "crops": answered, "heads_asked": asked, "heads_right": right, "columns": cols, "columns_right": cols_right, "kinds": dict(kinds.most_common()), "per_crop": per_crop}


def usage_of(d: Path) -> dict:
    t = Counter()
    n = 0
    f = d / "calls.jsonl"
    if f.is_file():
        for l in f.read_text().splitlines():
            r = json.loads(l)
            n += 1
            t["usd"] += r.get("cost_usd", 0)
            t["sec"] += r.get("seconds", 0)
            for k, v in (r.get("raw_tokens") or {}).items():
                t[k] += v
    return {"calls": n, **{k: round(v, 5) for k, v in t.items()}}


def report(model_dir: Path, prompts: list[str], cids: list[str]) -> str:
    rows = [score_prompt(model_dir, p, cids) for p in prompts]
    L = ["| prompt | crops | heads right / asked | columns right / asked | calls | in tok | out | reasoning | s/call | $ |", "|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        u = usage_of(model_dir / r["prompt"])
        n = max(u["calls"], 1)
        L.append(f"| {r['prompt']} | {r['crops']} | {r['heads_right']} / {r['heads_asked']} | {r['columns_right']} / {r['columns']} | {u['calls']} | "
                 f"{round((u.get('input', 0) + u.get('cache_read', 0) + u.get('cache_write', 0)) / n)} | {round(u.get('output', 0) / n)} | {round(u.get('reasoning', 0) / n)} | {u.get('sec', 0) / n:.1f} | {u['usd']:.3f} |")
    L.append("")
    for r in rows:
        L.append(f"{r['prompt']} error kinds (columns): " + (", ".join(f"{k} {v}" for k, v in r["kinds"].items()) or "none"))
    (model_dir / "report.md").write_text("\n".join(L) + "\n")
    (model_dir / "report.json").write_text(json.dumps(rows, indent=1))
    return "\n".join(L)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", default="opencode-go/gpt-6-luna")
    ap.add_argument("--prompts", nargs="+", default=["P0", "P1", "P2", "P3"])
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--budget", type=int, default=90)
    ap.add_argument("--score-only", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    cids = T.read_crops()
    mdir = a.out / go_cost.short(a.model)
    if not a.score_only:
        why = go_cost.window_stop(a.model)
        if why:
            print("STOP:", why, file=sys.stderr)
            return 3
        jobs, tags = [], []
        for which in a.prompts:
            for cid in cids:
                d = mdir / which
                d.mkdir(parents=True, exist_ok=True)
                if (d / f"{cid}.txt").is_file():
                    continue
                p = prompt(cid, which)
                (d / f"{cid}.prompt.txt").write_text(p)
                jobs.append(dict(prompt=p, images=[T.IMAGES / T.crop_row(cid)["image"]], model=a.model, log=d / "calls.jsonl", tag=f"{which}:{cid}"))
                tags.append((which, cid))
        if a.dry_run:
            print(len(jobs), "calls; prompt chars", min(len(j["prompt"]) for j in jobs), max(len(j["prompt"]) for j in jobs))
            return 0
        res = ov.run_many(jobs, max_parallel=3, budget=a.budget, stop=lambda r: bool(go_cost.error_stop(r) or (r and r.get("model") and go_cost.window_stop(r["model"]))))
        for (which, cid), r in zip(tags, res):
            if r is not None and r.get("ok"):
                (mdir / which / f"{cid}.txt").write_text(r["text"])
        print(f"{sum(r is not None for r in res)} calls made of {len(jobs)}; stopped: {go_cost.window_stop(a.model) or 'no'}")
    print(report(mdir, a.prompts, cids))
    return 0


if __name__ == "__main__":
    sys.exit(main())
