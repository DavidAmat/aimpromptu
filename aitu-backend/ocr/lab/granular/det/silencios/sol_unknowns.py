"""Round 4: GPT-6.2 Sol (low, through codex) labels the UNKNOWN predictions of the detector (silencios the labels of ``match/`` do not know).

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m lab.granular.det.silencios.sol_unknowns prepare --name val --unknowns U.jsonl --split val
    ... run --name val [--max-calls 10]      # 10 tiles per call, through ``lab/granular/sol.py`` (same prompt, same meter: stops at 60 % of the 5-hour window)
    ... apply                                # merges every answered set into /mnt/ssd2/aimpromptu/ocr/granular/det/silencios/new-labels.jsonl

The tile and the red rectangle are those of ``sol.cut_b``; the rectangle is the detector's box. A total cap of 30 calls over all sets (``sol/calls-used.json``).
new-labels.jsonl: {crop, box, pred_kind, score, split, label (kind or null), que, unsure, name}. ``known.py`` reads it (silencio -> a known silencio with
that kind and box; ligadura / otro -> a known negative; an unsure silencio -> neutral). The dataset ``dataset/granular/`` and ``match/silencio-labels.jsonl`` are not touched."""
from __future__ import annotations
import argparse, json, sys, threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import cv2, numpy as np
from ... import sol as S
from ....llm import codex_vision as cv

ROOT = S.ROOT / "det" / "silencios" / "sol"
LABELS = S.ROOT / "det" / "silencios" / "new-labels.jsonl"
CALLS = ROOT / "calls-used.json"
LOG = ROOT / "calls.jsonl"
CAP = 30


def used() -> int:
    return json.load(open(CALLS))["calls"] if CALLS.is_file() else 0


def staff_of(ocr: dict, box) -> str:
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    best = None
    for s in ocr["staffs"]:
        ys = [(l[1] + l[3]) / 2 for l in s["lines"]]
        d = abs(cy - (ys[0] + ys[-1]) / 2)
        if best is None or d < best[0]:
            best = (d, s["name"])
    return best[1]


def prepare(a):
    D = ROOT / a.name; (D / "tiles").mkdir(parents=True, exist_ok=True)
    U = [json.loads(l) for l in open(a.unknowns)]
    U = [u for u in U if u["score"] >= a.min_score]
    U.sort(key=lambda u: -u["score"]); U = U[:a.limit] if a.limit else U
    crops = S.crops_index(); meta = []; cache = {}
    for i, u in enumerate(U, 1):
        c = u["crop"]
        if c not in cache:
            cache.clear(); cache[c] = (json.load(open(S.ROOT / "ocr" / f"{c}.json")), cv2.imread(str(S.CROPS_IMG / crops[c]["image"]), cv2.IMREAD_COLOR))
        ocr, img = cache[c]
        cand = {"crop": c, "key": f"u{i}", "kind_guess": u["kind"], "pdf": c.split("__p")[0], "split": a.split, "box": u["box"], "staff": staff_of(ocr, u["box"]), "fields": {}}
        m = S.cut_b(cand, i, ocr, img, D / "tiles"); m["score"] = u["score"]; meta.append(m)
    (D / "cands.json").write_text(json.dumps(meta))
    print(f"{len(meta)} unknown tiles of '{a.name}' in {D} ({(len(meta) + 9) // 10} calls)")


def run(a):
    D = ROOT / a.name; meta = json.load(open(D / "cands.json"))
    done = {}
    if (D / "answers.jsonl").is_file():
        for l in open(D / "answers.jsonl"):
            d = json.loads(l); done[d["n"]] = d
    todo = [m for m in meta if m["n"] not in done]
    batches = [todo[i:i + 10] for i in range(0, len(todo), 10)]
    left = CAP - used(); batches = batches[:min(left, a.max_calls)]
    print(f"{len(meta)} tiles, {len(done)} answered, {len(batches)} calls now (used {used()} of {CAP})", flush=True)
    if not batches:
        return
    m0 = cv.usage_meter(); print("meter before:", json.dumps(m0), flush=True)
    why = S.meter_over(m0)
    if why: sys.exit("not starting: " + why)
    prompt = S.B_PROMPT.read_text(); lock = threading.Lock(); state = {"stop": False}
    LOG.parent.mkdir(parents=True, exist_ok=True)

    def one(b):
        with lock:
            if state["stop"] or used() >= CAP: return
            CALLS.write_text(json.dumps({"calls": used() + 1}))
        items = [(j, ["clean tile (1x)", "same tile 2x with the candidate in a red rectangle"]) for j in range(1, len(b) + 1)]
        images = [D / "tiles" / f"{m['n']}{s}.png" for m in b for s in ("", ".box")]
        r = cv.call(prompt + S.manifest(items), images, log=LOG, tag=f"silencios-unknowns-{a.name}-{b[0]['n']}")
        try:
            data = S._loads(r["text"]) if r.get("text") else []
            by = {int(x["tile"]): x for x in data if isinstance(x, dict) and str(x.get("tile", "")).isdigit()}
        except ValueError:
            by = {}
        lines = []
        for j, m in enumerate(b, 1):
            x = by.get(j)
            if x is not None and x.get("que") in S.QUE:
                lines.append(json.dumps({"n": m["n"], "sol": {k: x.get(k) for k in ("que", "silencio", "kind", "puntillo", "unsure")}}, ensure_ascii=False))
        with lock:
            open(D / "answers.jsonl", "a").write("".join(l + "\n" for l in lines)); rl = r.get("rate_limits")
            if (rl and "error" not in rl and S.meter_over(rl)) or r.get("quota"):
                state["stop"] = True; print("STOP:", S.meter_over(rl) if rl and "error" not in rl else "quota", flush=True)
            print(f"call: {len(lines)}/{len(b)} answered, {r['seconds']} s, 5h {((rl or {}).get('primary') or {}).get('used_percent')} %", flush=True)

    with ThreadPoolExecutor(3) as ex:
        list(ex.map(one, batches))
    print("calls used", used(), "meter now", json.dumps(cv.usage_meter()))


def apply(a):
    out = []
    for D in sorted(ROOT.glob("*/")):
        if not (D / "cands.json").is_file() or not (D / "answers.jsonl").is_file():
            continue
        meta = {m["n"]: m for m in json.load(open(D / "cands.json"))}
        for l in open(D / "answers.jsonl"):
            d = json.loads(l); m = meta[d["n"]]; sol = d["sol"]; que = sol.get("que")
            kind = sol.get("kind") if sol.get("kind") in S.KINDS else None
            lab = kind if que == "silencio" and kind else None
            out.append({"crop": m["crop"], "box": [m["box_in_tile"][0] + m["tile_box"][0], m["box_in_tile"][1] + m["tile_box"][1], m["box_in_tile"][2] + m["tile_box"][0], m["box_in_tile"][3] + m["tile_box"][1]],
                        "pred_kind": m["kind_guess"], "score": m["score"], "split": m["split"], "label": lab, "que": que, "what": "ligadura" if que == "ligadura" else "otro",
                        "unsure": (sol.get("unsure") or "").strip(), "name": D.name})
    LABELS.parent.mkdir(parents=True, exist_ok=True)
    with open(LABELS, "w") as f:
        for r in out: f.write(json.dumps(r) + "\n")
    from collections import Counter
    print(len(out), "labels", dict(Counter((r["split"], r["que"], r["label"]) for r in out)))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("prepare"); p.add_argument("--name", required=True); p.add_argument("--unknowns", required=True); p.add_argument("--split", required=True)
    p.add_argument("--min-score", type=float, default=0.0); p.add_argument("--limit", type=int, default=0)
    r = sp.add_parser("run"); r.add_argument("--name", required=True); r.add_argument("--max-calls", type=int, default=CAP)
    sp.add_parser("apply")
    a = ap.parse_args(); {"prepare": prepare, "run": run, "apply": apply}[a.cmd](a)
