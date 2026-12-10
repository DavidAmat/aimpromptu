"""Phase 3B.1 pilots with the vision LLM GPT-6.2 Sol (effort low) through the Codex CLI (``lab/llm/codex_vision.py``).

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 uv run python -m lab.granular.sol meter
    ... sol a-run [--batches 1 2 3]     pilot A: the 25 grupo tiles of the Haiku pilot, 3 calls (one per batch of 8-9 tile pairs)
    ... sol a-score                     score.md + dataset/granular/pilots/grupos-sol.jsonl, tiles copied to pilots/grupos-sol/
    ... sol b-prepare                   pilot B: 30 silencio candidates (6 per kind_guess, over different PDFs, seeded), tiles, manifest
    ... sol b-run                       the calls (3 batches of 10 tiles)
    ... sol b-score                     dataset/granular/pilots/silencios.jsonl
    ... sol cost                        calls, tokens, seconds from the log, and the meter now

Every run reads the meter first and stops sending calls when the 5-hour window (``primary.used_percent``) reaches 60 % (also when the weekly
window reaches 85 %). The calls go to ``/mnt/ssd2/aimpromptu/ocr/granular/pilots/sol/calls.jsonl``. No other model is used.
"""

from __future__ import annotations

import argparse
import json
import random
import shutil
import sys
from pathlib import Path

import cv2
import numpy as np

from lab.llm import codex_vision as cv

OCR = Path(__file__).resolve().parents[2]
ROOT = Path("/mnt/ssd2/aimpromptu/ocr/granular")
PILOTS = ROOT / "pilots"
A_SRC = PILOTS / "grupos"
A_DIR = PILOTS / "grupos-sol"
B_DIR = PILOTS / "silencios"
LOG = PILOTS / "sol" / "calls.jsonl"
DS = OCR / "dataset" / "granular" / "pilots"
HERE = Path(__file__).parent
A_PROMPT = HERE / "pilot_prompt_grupos.md"
A_BATCHES = HERE / "pilot_batches.json"
B_PROMPT = HERE / "sol_prompt_silencios.md"
CROPS_IMG = Path("/mnt/ssd2/aimpromptu/ocr/crops/dataset")
MAX_5H = 60  # percent of the 5-hour window: stop
MAX_WEEK = 85
SEED = 20261209
SP = 24.0
QUE = ("silencio", "ligadura", "otro")
KINDS = ["redonda-o-blanca", "negra", "corchea", "semicorchea", "fusa-o-mas-corta"]
SCRATCH = Path("/tmp/claude-1000/s/703767768754/scratchpad/sol")


# ------------------------------------------------------------------------------------------------ meter and calls


def meter_over(m: dict | None) -> str:
    """'' when the meter is below the limits, else the reason to stop (an unreadable meter stops too)."""
    if not m or not m.get("primary"):
        return "meter unreadable"
    p = m["primary"]["used_percent"]
    w = (m.get("secondary") or {}).get("used_percent", 0)
    if p >= MAX_5H:
        return f"5-hour window at {p} % (limit {MAX_5H})"
    if w >= MAX_WEEK:
        return f"weekly window at {w} % (limit {MAX_WEEK})"
    return ""


def stop_fn(r: dict) -> bool:
    why = meter_over(r.get("rate_limits")) if r.get("rate_limits") and "error" not in r["rate_limits"] else ""
    if why:
        print("STOP:", why, flush=True)
    return bool(why) or bool(r.get("quota"))


def run_jobs(jobs: list[dict], parallel: int = 3) -> list[dict | None]:
    m = cv.usage_meter()
    print("meter before:", json.dumps(m), flush=True)
    why = meter_over(m)
    if why:
        sys.exit("not starting: " + why)
    LOG.parent.mkdir(parents=True, exist_ok=True)
    return cv.run_many(jobs, max_parallel=parallel, budget=len(jobs), stop=stop_fn)


def write_answer(path: Path, res: dict | None) -> bool:
    """Save the model's JSON in ``path`` (and the raw text next to it); False when there is no usable JSON."""
    if not res or not res.get("text"):
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = path.with_suffix(".raw.txt")
    raw.write_text(res["text"])
    try:
        data = _loads(res["text"])
    except ValueError as e:
        print(f"{path.name}: the answer is not JSON ({e}); raw text in {raw.name}", flush=True)
        return False
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n")
    return True


def _loads(text: str):
    import re

    t = text.strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", t, re.S)
    if m:
        t = m.group(1).strip()
    return json.loads(t)


def read_answers(adir: Path) -> dict[int, dict]:
    out: dict[int, dict] = {}
    for p in sorted(adir.glob("*.json")):
        data = _loads(p.read_text())
        if isinstance(data, dict):
            data = data.get("answers", [data])
        for a in data:
            if isinstance(a, dict) and str(a.get("tile", "")).isdigit():
                out[int(a["tile"])] = a
    return out


def manifest(items: list[tuple[int, list[str]]]) -> str:
    """The list of images of one call, so that the model can tell which tile an image is (the files have no name for it)."""
    lines = ["", "Images of this call, in the order you receive them:"]
    k = 0
    for n, kinds in items:
        for kind in kinds:
            k += 1
            lines.append(f"- image {k}: tile {n}, {kind}")
    lines.append(f"There are {k} images and {len(items)} tiles; answer every tile.")
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------------------------------------ pilot A: grupos


def a_jobs(batches: list[int]) -> list[tuple[int, Path, dict]]:
    spec = json.loads(A_BATCHES.read_text())
    prompt = A_PROMPT.read_text()
    out = []
    for b in spec["batches"]:
        if b["batch"] not in batches:
            continue
        items = [(t["tile"], ["clean (n.png)", "numbered (n.num.png, 2x, stem numbers drawn)"]) for t in b["tiles"]]
        images = [Path(p) for t in b["tiles"] for p in (t["clean"], t["numbered"])]
        job = dict(prompt=prompt + manifest(items), images=images, log=LOG, tag=f"grupos-batch-{b['batch']}")
        out.append((b["batch"], A_DIR / "answers" / f"batch-{b['batch']}.json", job))
    return out


def a_run(batches: list[int]) -> None:
    todo = a_jobs(batches)
    # the first call alone (cost per call is read before the others go), the rest 2 at a time
    first = run_jobs([todo[0][2]], 1)
    results = {todo[0][0]: first[0]}
    if first[0] and first[0].get("rate_limits"):
        print("meter after the first call:", json.dumps(first[0]["rate_limits"]), flush=True)
    if len(todo) > 1 and not (first[0] is None or stop_fn(first[0])):
        rest = run_jobs([t[2] for t in todo[1:]], 2)
        results.update({t[0]: r for t, r in zip(todo[1:], rest)})
    for k, path, _ in todo:
        r = results.get(k)
        ok = write_answer(path, r)
        print(f"batch {k}: ok={ok} seconds={r and r.get('seconds')} usage={r and r.get('usage')}", flush=True)


def a_score() -> None:
    try:
        from lab.granular import pilot as P
    except Exception as e:  # pilot.py is being edited by someone else: the scoring logic is small, but say so
        sys.exit(f"cannot import lab.granular.pilot ({e!r}); copy judge/read_answers into sol.py")
    picks = json.loads((A_SRC / "picks.json").read_text())
    answers = read_answers(A_DIR / "answers")
    haiku_lines = {}
    for line in (DS / "grupos.jsonl").read_text().splitlines():
        if line.strip():
            d = json.loads(line)
            haiku_lines[d["fields"]["pilot"]] = d
    hk_answers = read_answers(A_SRC / "answers")
    rows, lines = [], []
    for p in picks:
        a = answers.get(p["n"])
        j = P.judge(p, a)
        jh = P.judge(p, hk_answers.get(p["n"]))
        rows.append((p, a, j, jh))
        d = dict(haiku_lines[p["n"]])
        d["compare"] = {"truth": P.truth_text(p), "haiku": "Sol: " + P.haiku_text(j, a), "agree": j["right"]}
        d["note"] = f"pilot A Sol pick {p['n']} ({p['pick_reason']})"
        d["source"] = "haiku"  # the schema allows only auto/haiku/user: "haiku" stands for "an LLM"
        lines.append(json.dumps(d, ensure_ascii=False))
    n = len(picks)
    n_ok = sum(j["right"] for _, _, j, _ in rows)
    n_mem = sum(j["members"] for _, _, j, _ in rows)
    n_fig = sum(j["figures"] for _, _, j, _ in rows)
    h_ok = sum(jh["right"] for *_, jh in rows)
    md = [f"# Sol (gpt-6.2-sol, effort low) pilot on grupos: {n_ok}/{n} right ({100 * n_ok / n:.0f} %)", "",
          f"Membership right {n_mem}/{n}, figures right {n_fig}/{n}. G1 rule: right in at least 9 of 10 cases. Haiku on the same tiles: {h_ok}/{n}.", ""]
    for case in ("failure", "full"):
        sub = [(p, j, jh) for p, _, j, jh in rows if p["case"] == case]
        if sub:
            md.append(f"- {case}: Sol {sum(j['right'] for _, j, _ in sub)}/{len(sub)}, Haiku {sum(jh['right'] for *_, jh in sub)}/{len(sub)}")
    md += ["", "| pick | crop | case | truth | sol | right | haiku right |", "|---|---|---|---|---|---|---|"]
    for p, a, j, jh in rows:
        md.append(f"| {p['n']} | {p['crop']} | {p['case']} ({p['reason']}) | {P.truth_text(p)} | {P.haiku_text(j, a)} | "
                  f"{'yes' if j['right'] else 'NO'} | {'yes' if jh['right'] else 'NO'} |")
    A_DIR.mkdir(parents=True, exist_ok=True)
    DS.mkdir(parents=True, exist_ok=True)
    (A_DIR / "score.md").write_text("\n".join(md) + "\n")
    (DS / "grupos-sol.jsonl").write_text("\n".join(lines) + "\n")
    for p in picks:  # the review page looks for <tiles root>/pilots/<set>/<basename of tile>
        shutil.copyfile(A_SRC / f"{p['n']}.png", A_DIR / f"{p['n']}.png")
    print(f"Sol {n_ok}/{n} right (members {n_mem}, figures {n_fig}); Haiku {h_ok}/{n}; wrote {A_DIR / 'score.md'} and {DS / 'grupos-sol.jsonl'}")


# ------------------------------------------------------------------------------------------------ pilot B: silencios


def crops_index() -> dict[str, dict]:
    return {json.loads(l)["id"]: json.loads(l) for l in (OCR / "dataset" / "samples" / "crops.jsonl").read_text().splitlines() if l.strip()}


def candidates() -> list[dict]:
    """Every candidate of the pick lists: {crop, key, kind_guess, pdf, box (crop px), staff}."""
    out, seen = [], set()
    for split in ("train", "dev"):
        for line in (ROOT / "match" / f"silencio-pick-{split}.jsonl").read_text().splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            if (r["crop"], r["key"]) in seen:
                continue
            seen.add((r["crop"], r["key"]))
            mp = ROOT / "match" / "marks" / f"{r['crop']}.json"
            if not mp.is_file():
                continue
            rec = next((x for x in json.loads(mp.read_text()) if x["key"] == r["key"] and x["categoria"] == "silencios" and x["match"] == "candidate"), None)
            if rec is None or not rec["parts"] or rec["parts"][0]["label"] != "silencio":
                continue
            if not (CROPS_IMG / f"{r['crop']}.png").is_file():
                continue
            out.append({"crop": r["crop"], "key": r["key"], "kind_guess": rec["fields"].get("kind_guess", r["kind_guess"]), "split": split,
                        "pdf": r["crop"].split("__p")[0], "box": rec["parts"][0]["box"], "staff": rec["parts"][0].get("staff") or rec["staves"][0],
                        "fields": rec["fields"]})
    return out


def select_b(cands: list[dict], rng: random.Random, per_kind: int = 6) -> list[dict]:
    """6 per kind_guess; inside a kind one candidate per PDF first, PDFs not yet used by another kind first; seeded."""
    picks: list[dict] = []
    used_pdfs: set[str] = set()
    for kind in KINDS:
        pool = [c for c in cands if c["kind_guess"] == kind]
        rng.shuffle(pool)
        chosen: list[dict] = []
        for fresh in (True, False):  # first PDFs unused so far, then PDFs used by another kind, then repeats
            for c in pool:
                if len(chosen) >= per_kind:
                    break
                if c in chosen:
                    continue
                if c["pdf"] in {x["pdf"] for x in chosen}:
                    continue
                if fresh and c["pdf"] in used_pdfs:
                    continue
                chosen.append(c)
        for c in pool:  # still short: repeat a PDF, never a crop
            if len(chosen) >= per_kind:
                break
            if c not in chosen and c["crop"] not in {x["crop"] for x in chosen}:
                chosen.append(c)
        used_pdfs |= {c["pdf"] for c in chosen}
        picks += chosen
    rng.shuffle(picks)  # the tile number carries no information about the kind
    return picks


def cut_b(c: dict, n: int, ocr: dict, img: np.ndarray, out: Path | None = None) -> dict:
    out = out or B_DIR
    H, W = img.shape[:2]
    st = next(s for s in ocr["staffs"] if s["name"] == c["staff"])
    ys = [(l[1] + l[3]) / 2 for l in st["lines"]]
    sp = (ys[-1] - ys[0]) / 4
    bx0, by0, bx1, by1 = c["box"]
    x0 = max(0, int(np.floor(bx0 - 2 * sp)))
    x1 = min(W, int(np.ceil(bx1 + 2 * sp)))
    y0 = max(0, int(np.floor(min(ys[0] - 2 * sp, by0 - sp))))
    y1 = min(H, int(np.ceil(max(ys[-1] + 2 * sp, by1 + sp))))
    tile = img[y0:y1, x0:x1].copy()
    out.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out / f"{n}.png"), tile)
    big = cv2.resize(tile, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    if big.ndim == 2:
        big = cv2.cvtColor(big, cv2.COLOR_GRAY2BGR)
    pad = 3
    p0 = (int(round((bx0 - x0) * 2)) - pad, int(round((by0 - y0) * 2)) - pad)
    p1 = (int(round((bx1 - x0) * 2)) + pad, int(round((by1 - y0) * 2)) + pad)
    cv2.rectangle(big, p0, p1, (0, 0, 255), 1)  # thin red rectangle just outside the candidate's box
    cv2.imwrite(str(out / f"{n}.box.png"), big)
    return {"n": n, "crop": c["crop"], "key": c["key"], "kind_guess": c["kind_guess"], "pdf": c["pdf"], "split": c["split"], "staff": c["staff"],
            "tile_box": [x0, y0, x1, y1], "box_in_tile": [round(bx0 - x0, 1), round(by0 - y0, 1), round(bx1 - x0, 1), round(by1 - y0, 1)],
            "size": [x1 - x0, y1 - y0], "fields": c["fields"]}


def b_prepare() -> None:
    cands = candidates()
    rng = random.Random(SEED)
    picks = select_b(cands, rng)
    crops = crops_index()
    meta = []
    for n, c in enumerate(picks, 1):
        ocr = json.loads((ROOT / "ocr" / f"{c['crop']}.json").read_text())
        img = cv2.imread(str(CROPS_IMG / crops[c["crop"]]["image"]), cv2.IMREAD_COLOR)
        meta.append(cut_b(c, n, ocr, img))
    B_DIR.mkdir(parents=True, exist_ok=True)
    (B_DIR / "picks.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False))
    batches = [meta[i:i + 10] for i in range(0, len(meta), 10)]
    (B_DIR / "batches.json").write_text(json.dumps([[m["n"] for m in b] for b in batches]))
    from collections import Counter
    print(f"{len(meta)} tiles in {B_DIR}; kinds {dict(Counter(m['kind_guess'] for m in meta))}; PDFs {len({m['pdf'] for m in meta})}")


def b_run() -> None:
    meta = json.loads((B_DIR / "picks.json").read_text())
    batches = json.loads((B_DIR / "batches.json").read_text())
    prompt = B_PROMPT.read_text()
    jobs = []
    for k, ns in enumerate(batches, 1):
        items = [(n, ["clean tile (1x)", "same tile 2x with the candidate in a red rectangle"]) for n in ns]
        images = [B_DIR / f"{n}{s}.png" for n in ns for s in ("", ".box")]
        jobs.append(dict(prompt=prompt + manifest(items), images=images, log=LOG, tag=f"silencios-batch-{k}"))
    first = run_jobs(jobs[:1], 1)
    results = [first[0]]
    if first[0] and first[0].get("rate_limits"):
        print("meter after the first call:", json.dumps(first[0]["rate_limits"]), flush=True)
    if len(jobs) > 1 and first[0] is not None and not stop_fn(first[0]):
        results += run_jobs(jobs[1:], 2)
    else:
        results += [None] * (len(jobs) - 1)
    for k, r in enumerate(results, 1):
        ok = write_answer(B_DIR / "answers" / f"batch-{k}.json", r)
        print(f"batch {k}: ok={ok} seconds={r and r.get('seconds')} usage={r and r.get('usage')}", flush=True)


def sol_text(a: dict | None) -> str:
    if not a:
        return "Sol: sin respuesta"
    sil = a.get("silencio") is True
    t = "Sol: silencio sí" if sil else "Sol: no es silencio"
    if sil:
        t += f", {a.get('kind')}, puntillo {'sí' if a.get('puntillo') else 'no'}"
    if a.get("unsure"):
        t += f" (unsure: {a['unsure']})"
    return t


def b_score() -> None:
    meta = json.loads((B_DIR / "picks.json").read_text())
    answers = read_answers(B_DIR / "answers")
    lines, rows = [], []
    for m in meta:
        a = answers.get(m["n"])
        sil = bool(a) and a.get("silencio") is True
        kind = a.get("kind") if a else None
        agree = sil and kind == m["kind_guess"]
        sub = kind if sil and kind in KINDS else m["kind_guess"]
        bx = m["box_in_tile"]
        d = {"id": f"{m['crop']}#silencios-{900 + m['n']}", "categoria": "silencios", "subgrupo": sub, "rasgos": [], "crop": m["crop"],
             "tile": f"pilots/silencios/{m['n']}.png", "tile_box": m["tile_box"],
             "boxes": [{"label": "silencio", "x0": bx[0], "y0": bx[1], "x1": bx[2], "y1": bx[3], "main": True}],
             "source": "haiku", "status": "to-review", "split": None,  # source "haiku" = an LLM (the schema has only auto/haiku/user)
             "fields": {"pilot": m["n"], "kind_guess": m["kind_guess"], "staff": m["staff"], "sol": a, "model": "gpt-6.2-sol low"},
             "note": f"pilot B Sol pick {m['n']}" + ("" if sil else " (Sol: not a rest: subgrupo = the code's kind_guess)"),
             "compare": {"truth": f"código: {m['kind_guess']}", "haiku": sol_text(a), "agree": bool(agree)}}
        lines.append(json.dumps(d, ensure_ascii=False))
        rows.append((m, a, sil, agree))
    DS.mkdir(parents=True, exist_ok=True)
    (DS / "silencios.jsonl").write_text("\n".join(lines) + "\n")
    n_sil = sum(s for _, _, s, _ in rows)
    n_agree = sum(g for *_, g in rows)
    md = [f"# Sol (low) on 30 silencio candidates: {n_sil} called silencio, {n_agree} agree with the code's kind_guess", "",
          "| tile | crop | code | sol | agree |", "|---|---|---|---|---|"]
    for m, a, s, g in rows:
        md.append(f"| {m['n']} | {m['crop']} {m['key']} | {m['kind_guess']} | {sol_text(a)} | {'yes' if g else 'NO'} |")
    (B_DIR / "score.md").write_text("\n".join(md) + "\n")
    print(f"{len(rows)} candidates: Sol says silencio {n_sil}, agrees with kind_guess {n_agree}; wrote {DS / 'silencios.jsonl'}")
    for m, a, s, g in rows:
        if not g:
            print(f"  disagree: tile {m['n']} {m['crop']} {m['key']} code={m['kind_guess']} {sol_text(a)}")


# ------------------------------------------------------------------------------------------------ all candidates (train + dev)

ALL_DIR = PILOTS / "silencios-all"
ALL_LOG = PILOTS / "sol" / "calls-all.jsonl"
LABELS = ROOT / "match" / "silencio-labels.jsonl"


def all_prepare() -> None:
    """Freeze the list of every silencio candidate of ``match/marks`` (cands.json) and cut its two tiles (``<i>.png``, ``<i>.box.png``)."""
    crops = crops_index()
    cands, skipped = [], []
    for mp in sorted((ROOT / "match" / "marks").glob("*.json")):
        crop = mp.stem
        recs = [r for r in json.loads(mp.read_text()) if r.get("categoria") == "silencios" and r.get("match") == "candidate"]
        for r in recs:
            if not r.get("parts") or r["parts"][0]["label"] != "silencio":
                continue
            if crop not in crops or not (ROOT / "ocr" / f"{crop}.json").is_file() or not (CROPS_IMG / crops[crop]["image"]).is_file():
                skipped.append((crop, r["key"]))
                continue
            cands.append({"crop": crop, "key": r["key"], "kind_guess": r["fields"].get("kind_guess"), "split": None,
                          "pdf": crop.split("__p")[0], "box": r["parts"][0]["box"], "staff": r["parts"][0].get("staff") or r["staves"][0],
                          "fields": r["fields"]})
    ALL_DIR.mkdir(parents=True, exist_ok=True)
    cache: dict[str, tuple] = {}
    meta = []
    for i, c in enumerate(cands, 1):
        if c["crop"] not in cache:
            cache.clear()
            cache[c["crop"]] = (json.loads((ROOT / "ocr" / f"{c['crop']}.json").read_text()),
                                cv2.imread(str(CROPS_IMG / crops[c["crop"]]["image"]), cv2.IMREAD_COLOR))
        ocr, img = cache[c["crop"]]
        meta.append(cut_b(c, i, ocr, img, ALL_DIR / "tiles"))
    (ALL_DIR / "cands.json").write_text(json.dumps(meta, ensure_ascii=False))
    from collections import Counter
    print(f"{len(meta)} candidates, {len(skipped)} skipped (no crop image or OCR json: {skipped[:5]}); kind_guess {dict(Counter(m['kind_guess'] for m in meta))}")


def _answered() -> dict[str, dict]:
    f = ALL_DIR / "answers.jsonl"
    out = {}
    if f.is_file():
        for line in f.read_text().splitlines():
            if line.strip():
                d = json.loads(line)
                out[f"{d['crop']}|{d['key']}"] = d
    return out


def all_run(per_call: int = 10, parallel: int = 3, limit: int | None = None) -> None:
    import threading
    from concurrent.futures import ThreadPoolExecutor

    meta = json.loads((ALL_DIR / "cands.json").read_text())
    done = _answered()
    # not answered yet, or answered "not a silencio" with the old prompt (no `que`): ask again so that `que` is known; silencio answers stand
    todo = [m for m in meta if (d := done.get(f"{m['crop']}|{m['key']}")) is None or (d["sol"].get("silencio") is not True and "que" not in d["sol"])]
    if limit:
        todo = todo[:limit * per_call]
    batches = [todo[i:i + per_call] for i in range(0, len(todo), per_call)]
    print(f"{len(meta)} candidates, {len(done)} answered, {len(todo)} to do in {len(batches)} calls", flush=True)
    m0 = cv.usage_meter()
    print("meter before:", json.dumps(m0), flush=True)
    why = meter_over(m0)
    if why:
        sys.exit("not starting: " + why)
    prompt = B_PROMPT.read_text()
    lock, state = threading.Lock(), {"stop": False, "calls": 0, "got": 0, "last": None}

    def one(k_b):
        k, b = k_b
        with lock:
            if state["stop"]:
                return
        items = [(j, ["clean tile (1x)", "same tile 2x with the candidate in a red rectangle"]) for j in range(1, len(b) + 1)]
        images = [ALL_DIR / "tiles" / f"{m['n']}{s}.png" for m in b for s in ("", ".box")]
        r = cv.call(prompt + manifest(items), images, log=ALL_LOG, tag=f"silencios-all-{b[0]['n']}-{b[-1]['n']}")
        got = 0
        try:
            data = _loads(r["text"]) if r.get("text") else []
            by = {int(a["tile"]): a for a in data if isinstance(a, dict) and str(a.get("tile", "")).isdigit()}
        except ValueError:
            by = {}
        lines = []
        for j, m in enumerate(b, 1):
            a = by.get(j)
            if a is not None and a.get("que") in QUE:
                sol = {k2: a.get(k2) for k2 in ("que", "silencio", "kind", "puntillo", "unsure")}
                sol["silencio"] = a["que"] == "silencio"
                if not sol["silencio"]:
                    sol["kind"] = None
                lines.append(json.dumps({"crop": m["crop"], "key": m["key"], "n": m["n"], "sol": sol}, ensure_ascii=False))
                got += 1
        with lock:
            with open(ALL_DIR / "answers.jsonl", "a") as f:
                f.write("".join(l + "\n" for l in lines))
            state["calls"] += 1
            state["got"] += got
            rl = r.get("rate_limits")
            state["last"] = rl
            if (rl and "error" not in rl and meter_over(rl)) or r.get("quota"):
                state["stop"] = True
                print("STOP:", meter_over(rl) if rl and "error" not in rl else "quota", flush=True)
            print(f"call {state['calls']}/{len(batches)}: {got}/{len(b)} answered, {r['seconds']} s, ok={r['ok']}, "
                  f"5h {((rl or {}).get('primary') or {}).get('used_percent')} % week {((rl or {}).get('secondary') or {}).get('used_percent')} %", flush=True)

    ALL_LOG.parent.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(parallel) as ex:
        list(ex.map(one, enumerate(batches)))
    print(f"calls {state['calls']}, answered {state['got']}; meter now:", json.dumps(cv.usage_meter()), flush=True)


def que_of(sol: dict) -> str:
    """what the object is; answers of the first prompt have no `que`: silencio true -> "silencio", else unknown (asked again)"""
    return sol.get("que") or ("silencio" if sol.get("silencio") is True else "otro?")


def label_of(kind_guess: str | None, sol: dict) -> tuple[str | None, str]:
    """The orchestrator's rule: (label, status). silencio: kind == kind_guess and sure -> auto, else to-review with Sol's kind;
    ligadura -> auto, label "ligadura" (a hard negative of its own); otro -> rejected."""
    que = que_of(sol)
    if que == "ligadura":
        return "ligadura", "auto"
    if que != "silencio":
        return None, "rejected"
    kind = sol.get("kind") if sol.get("kind") in KINDS else None
    if kind == kind_guess and not (sol.get("unsure") or "").strip():
        return kind, "auto"
    return kind, "to-review"


def all_score() -> None:
    from collections import Counter

    meta = json.loads((ALL_DIR / "cands.json").read_text())
    done = _answered()
    lines, by_status, by_label, by_que = [], Counter(), Counter(), Counter()
    for m in meta:
        d = done.get(f"{m['crop']}|{m['key']}")
        if d is None:
            continue
        label, status = label_of(m["kind_guess"], d["sol"])
        by_status[status] += 1
        by_label[label] += 1
        by_que[que_of(d["sol"])] += 1
        lines.append(json.dumps({"crop": m["crop"], "key": m["key"], "box": _box(m), "kind_guess": m["kind_guess"], "que": que_of(d["sol"]),
                                 "sol": d["sol"], "label": label, "status": status}, ensure_ascii=False))
    LABELS.write_text("\n".join(lines) + ("\n" if lines else ""))
    print(f"{len(lines)} of {len(meta)} candidates labelled -> {LABELS}\nque {dict(by_que)}\nstatus {dict(by_status)}\nlabel {dict(by_label)}")
    agree = sum(1 for l in map(json.loads, lines) if l["sol"].get("silencio") and l["sol"].get("kind") == l["kind_guess"])
    print(f"Sol silencio and kind == kind_guess: {agree}; Sol no silencio: {sum(1 for l in map(json.loads, lines) if not l['sol'].get('silencio'))}")


def _box(m: dict) -> list[float]:
    x0, y0 = m["tile_box"][:2]
    b = m["box_in_tile"]
    return [round(b[0] + x0, 1), round(b[1] + y0, 1), round(b[2] + x0, 1), round(b[3] + y0, 1)]


# ------------------------------------------------------------------------------------------------ cost


def cost(log: Path = LOG) -> None:
    recs = [json.loads(l) for l in log.read_text().splitlines() if l.strip()]
    tot = {k: sum(r["usage"].get(k, 0) for r in recs) for k in ("input_tokens", "cached_input_tokens", "output_tokens", "reasoning_output_tokens")}
    print(f"{len(recs)} calls, ok {sum(r['ok'] for r in recs)}, tokens {tot}")
    for r in recs:
        rl = r.get("rate_limits") or {}
        print(f"  {r['tag']}: {r['seconds']} s, {len(r['images'])} images, usage {r['usage']}, 5h after {(rl.get('primary') or {}).get('used_percent')} %, "
              f"week {(rl.get('secondary') or {}).get('used_percent')} %")
    print("meter now:", json.dumps(cv.usage_meter()))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("meter")
    r = sub.add_parser("a-run")
    r.add_argument("--batches", type=int, nargs="+", default=[1, 2, 3])
    sub.add_parser("a-score")
    sub.add_parser("b-prepare")
    sub.add_parser("b-run")
    sub.add_parser("b-score")
    sub.add_parser("all-prepare")
    r2 = sub.add_parser("all-run")
    r2.add_argument("--limit", type=int, default=None, help="only this many calls (a trial)")
    sub.add_parser("all-score")
    c = sub.add_parser("cost")
    c.add_argument("--log", type=Path, default=LOG)
    a = ap.parse_args()
    if a.cmd == "meter":
        print(json.dumps(cv.usage_meter(), indent=1))
    elif a.cmd == "a-run":
        a_run(a.batches)
    elif a.cmd == "a-score":
        a_score()
    elif a.cmd == "b-prepare":
        b_prepare()
    elif a.cmd == "b-run":
        b_run()
    elif a.cmd == "b-score":
        b_score()
    elif a.cmd == "all-prepare":
        all_prepare()
    elif a.cmd == "all-run":
        all_run(limit=a.limit)
    elif a.cmd == "all-score":
        all_score()
    else:
        cost(a.log)


if __name__ == "__main__":
    main()
