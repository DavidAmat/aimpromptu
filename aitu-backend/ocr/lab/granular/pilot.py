"""Phase 3B.1.4: the Haiku pilot on grupos (25 tiles). This script calls no LLM.

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m lab.granular.pilot prepare
    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m lab.granular.pilot score [--answers DIR] [--out DIR]
    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m lab.granular.pilot selftest
    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m lab.granular.pilot rebox

``prepare`` picks 25 grupos of train crops (about 12 matcher failures, about 13 full records with hard cases; seeded), cuts two PNGs per pick
in ``/mnt/ssd2/aimpromptu/ocr/granular/pilots/grupos/`` (``<n>.png`` clean, ``<n>.num.png`` 2x with the OCR stems numbered), and writes
``picks.json`` (the truth of each pick: never given to Haiku), ``batches`` (``lab/granular/pilot_batches.json``) and the list of picks with
the reason of each one (``dataset/granular/pilots/grupos-picks.md``). The prompt is ``pilot_prompt_grupos.md``.

``score`` reads ``pilots/grupos/answers/*.json`` (one file per batch: a JSON list of answers) and writes ``pilots/grupos/score.md`` and
``dataset/granular/pilots/grupos.jsonl`` (one line per pick; the format of README section 6 / plan 2.4 plus ``compare``; id
``<crop>#grupos-<900 + n>``).

The truth of the main grupo:

- a full record: its OCR stems (numbered in the tile) and the figure of each member;
- a failure (the matcher found no stem or head for some member): the number of members and their figures, read from the ``.ann``.

A pick is right when Haiku's main grupo has the same members (the same stem numbers; for a failure only the same count) and the same
figures in the same order.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import re
import shutil
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

import cv2
import numpy as np

from lab.granular import match as M

OCR = Path(__file__).resolve().parents[2]
SAMPLES = OCR / "dataset" / "samples"
ROOT = M.ROOT
PIL_DIR = ROOT / "pilots" / "grupos"
ANSWERS = PIL_DIR / "answers"
DS_DIR = OCR / "dataset" / "granular" / "pilots"
PROMPT = Path(__file__).with_name("pilot_prompt_grupos.md")
BATCHES = Path(__file__).with_name("pilot_batches.json")
SP = M.SP
SEED = 20261209
N_BATCHES = 3
MAX_W, MAX_H = 780, 780  # tile size (px): the 2x tile stays under about 1560 px on each side
FIG_NAME = {8: "corchea", 16: "semicorchea", 32: "fusa", 64: "semifusa", 4: "negra", 2: "blanca", 1: "redonda"}
# (BGR) colours of the numbered stems: dark enough to read on white, distinct from black ink
COLORS = [(40, 40, 230), (200, 90, 0), (0, 150, 0), (0, 130, 255), (170, 0, 170), (160, 160, 0)]

# quotas: (name, wanted) in the order of selection; a failure quota is "fail:<reason>[:filter]", a full one "full:<filter>"
QUOTAS = [
    ("fail:stem-missing:entre-manos", 1),
    ("fail:stem-missing:fusas", 1),
    ("fail:stem-missing", 4),
    ("fail:head-missing", 3),
    ("fail:stem-partial", 3),
    ("full:merged-silencio", 2),
    ("full:merged", 1),
    ("full:split", 2),
    ("full:entre-manos", 2),
    ("full:palos-arriba-y-abajo", 2),
    ("full:steep", 2),
    ("full:fusas", 2),
]


# ------------------------------------------------------------------------------------------------ the pool


def crops_meta() -> dict[str, dict]:
    return {r["id"]: r for r in map(json.loads, open(SAMPLES / "crops.jsonl"))}


def train_crops() -> set[str]:
    return {r["crop"] for r in csv.DictReader(open(SAMPLES / "splits-3.1.csv")) if r["split"] == "train"}


def silencios_of(cid: str) -> list[dict]:
    p = ROOT / "match" / "marks" / f"{cid}.json"
    if not p.is_file():
        return []
    return [r for r in json.loads(p.read_text()) if r["categoria"] == "silencios"]


def truth_of_failure(f: dict) -> dict | None:
    """The members of the failed grupo from the .ann: figures in column order, staves, subgrupo."""
    t = M.load_truth(f["crop"])
    if t is None:
        return None
    gid = int(f["key"].rsplit(":b", 1)[1])
    ms = [tu for tu in t.units if tu.unit.grupo == gid and not M._is_gr(tu.unit)]
    if not ms or gid not in t.positions:
        return None
    pos = t.positions[gid]
    figs = [p.units[0][1].figure for p in pos]
    return {"figures": figs, "staves": [n for n in t.names if n in {tu.staff for tu in ms}], "n": len(figs)}


def slope_of(ocr: dict, stems: list[int]) -> float:
    """|slope| of the line through the first and the last stem tip of a grupo."""
    ss = sorted((ocr["stems"][i] for i in stems), key=lambda s: s["x"])
    if len(ss) < 2 or ss[-1]["x"] - ss[0]["x"] < 1:
        return 0.0
    return abs(ss[-1]["tip"] - ss[0]["tip"]) / (ss[-1]["x"] - ss[0]["x"])


def build_pool(seed_rng: random.Random) -> list[dict]:
    """Every candidate pick of the train crops, each with its tags and its truth."""
    meta, train = crops_meta(), train_crops()
    cands: list[dict] = []
    for line in open(M.OUT_FAIL):
        f = json.loads(line)
        if f.get("split") != "train" or f["categoria"] != "grupos" or f["crop"] not in train:
            continue
        if f["reason"] not in ("stem-missing", "head-missing", "stem-partial") or not f.get("region"):
            continue
        tr = truth_of_failure(f)
        if tr is None or not (2 <= tr["n"] <= 12):
            continue
        tags = {f"fail:{f['reason']}"}
        if len(tr["staves"]) >= 2:
            tags.add("entre-manos")
        if all(x in (32, 64) or x == 16 for x in tr["figures"]) and any(x in (32, 64) for x in tr["figures"]):
            tags.add("fusas")
        cands.append({"case": "failure", "crop": f["crop"], "key": f["key"], "subgrupo": f["subgrupo"], "reason": f["reason"], "region": f["region"],
                      "staves": tr["staves"], "figures": tr["figures"], "n": tr["n"], "tags": tags, "rasgos": [], "parts": f["parts"], "detail": f["detail"],
                      "pdf": meta[f["crop"]]["pdf"]})
    rec_cache: dict[str, list] = {}
    for p in sorted((ROOT / "match" / "units").glob("*.json")):
        cid = p.stem
        if cid not in train or cid not in meta:
            continue
        recs = [r for r in json.loads(p.read_text()) if r["categoria"] == "grupos"]
        if not recs:
            continue
        ocr = M.load_ocr(cid)
        if ocr is None:
            continue
        rest = None
        for r in recs:
            fl = r["fields"]
            if len(fl["figures"]) != len(fl["stems"]) or len(fl["stems"]) < 2:
                continue
            gbox = next(pt["box"] for pt in r["parts"] if pt["label"] == "grupo")
            tags = {"full"}
            og = fl["ocr_grupo"]
            if og == "split":
                tags.add("full:split")
            if og == "merged":
                tags.add("full:merged")
                if rest is None:
                    rest = silencios_of(cid)
                xs = sorted(ocr["stems"][i]["x"] for i in fl["stems"])
                for e in fl.get("ocr_extra_stems", []):
                    ex = ocr["stems"][e]["x"]
                    a, b = (xs[-1], ex) if ex > xs[-1] else (ex, xs[0]) if ex < xs[0] else (None, None)
                    if a is None:
                        continue
                    if any(r2["staves"][0] in r["staves"] and a < (r2["parts"][0]["box"][0] + r2["parts"][0]["box"][2]) / 2 < b for r2 in rest):
                        tags.add("full:merged-silencio")
            if "entre-manos" in r["rasgos"]:
                tags.add("full:entre-manos")
            if "palos-arriba-y-abajo" in r["rasgos"]:
                tags.add("full:palos-arriba-y-abajo")
            if r["subgrupo"] == "fusas-y-semifusas":
                tags.add("full:fusas")
            sl = slope_of(ocr, fl["stems"])
            if sl >= 0.2:
                tags.add("full:steep")
            cands.append({"case": "full", "crop": cid, "key": r["key"], "subgrupo": r["subgrupo"], "reason": og, "region": gbox, "staves": r["staves"],
                          "figures": fl["figures"], "n": len(fl["figures"]), "ocr_stems": fl["stems"], "tags": tags, "rasgos": r["rasgos"],
                          "parts": r["parts"], "slope": round(sl, 2), "ocr_grupo": og, "pdf": meta[cid]["pdf"]})
    for c in cands:
        c["_k"] = seed_rng.random()
    cands.sort(key=lambda c: (c["crop"], c["key"]))
    return cands


def tile_of(cand: dict, ocr: dict) -> list[int]:
    """The tile box (crop px, ints): the region + 2 staff spaces (4 in y for a failure, whose stems are unknown), the whole pentagrama(s) in height."""
    x0, y0, x1, y1 = cand["region"]
    ypad = (4.0 if cand["case"] == "failure" else 2.0) * SP
    tx0, tx1, ty0, ty1 = x0 - 2 * SP, x1 + 2 * SP, y0 - ypad, y1 + ypad
    for st in ocr["staffs"]:
        if st["name"] in cand["staves"]:
            ys = [ln[1] for ln in st["lines"]]
            ty0, ty1 = min(ty0, min(ys) - 0.5 * SP), max(ty1, max(ys) + 0.5 * SP)
    return [int(max(0, tx0)), int(max(0, ty0)), int(min(ocr["W"], tx1)), int(min(ocr["H"], ty1))]


def stems_in_tile(ocr: dict, tb: list[int]) -> list[int]:
    """The OCR stems drawn in the tile, left to right (ties: top first): the number of a stem is its place + 1 in this list."""
    out = [i for i, s in enumerate(ocr["stems"]) if tb[0] <= s["x"] < tb[2] and min(s["y1"], tb[3]) - max(s["y0"], tb[1]) >= SP]
    return sorted(out, key=lambda i: (round(ocr["stems"][i]["x"]), ocr["stems"][i]["y0"]))


def pick_ok(cand: dict, ocr: dict) -> bool:
    tb = tile_of(cand, ocr)
    if tb[2] - tb[0] > MAX_W or tb[3] - tb[1] > MAX_H or tb[2] - tb[0] < 3 * SP:
        return False
    if cand["case"] == "full":
        nums = stems_in_tile(ocr, tb)
        return all(i in nums for i in cand["ocr_stems"])
    return True


def select(cands: list[dict], rng: random.Random) -> list[dict]:
    """Quota by quota, the unused PDF first, then the unused crop, then the seeded random order."""
    picked: list[dict] = []
    used_crop: Counter = Counter()
    used_pdf: Counter = Counter()
    used_sub: Counter = Counter()
    for q, want in QUOTAS:
        kind, *rest = q.split(":")
        if kind == "fail":
            tag = "fail:" + rest[0]
            extra = rest[1] if len(rest) > 1 else None
            pool = [c for c in cands if c["case"] == "failure" and tag in c["tags"] and (extra is None or extra in c["tags"])]
        else:
            tag = q
            pool = [c for c in cands if c["case"] == "full" and tag in c["tags"]]
        for _ in range(want):
            avail = [c for c in pool if c["crop"] not in used_crop and not any(c is p for p in picked)]
            avail = [c for c in avail if pick_ok(c, M.load_ocr(c["crop"]))]
            if not avail:
                print(f"warning: quota {q}: no candidate left", file=sys.stderr)
                break
            avail.sort(key=lambda c: (used_pdf[c["pdf"]], used_sub[c["subgrupo"]], c["_k"]))
            c = avail[0]
            c["pick_reason"] = q
            picked.append(c)
            used_crop[c["crop"]] += 1
            used_pdf[c["pdf"]] += 1
            used_sub[c["subgrupo"]] += 1
    return picked


# ------------------------------------------------------------------------------------------------ the tiles


def draw_numbered(clean: np.ndarray, ocr: dict, tb: list[int], nums: list[int], centre_x: float | None) -> np.ndarray:
    """The tile 2x with every OCR stem of ``nums`` as a thin coloured line and its number in a small box beyond its tip."""
    k = 2
    big = cv2.resize(clean, None, fx=k, fy=k, interpolation=cv2.INTER_CUBIC)
    H, W = big.shape[:2]
    font, scale, th = cv2.FONT_HERSHEY_DUPLEX, 0.75, 2
    placed: list[tuple[int, int, int, int]] = []
    for n, si in enumerate(nums, 1):
        s = ocr["stems"][si]
        col = COLORS[(n - 1) % len(COLORS)]
        x = int(round((s["x"] - tb[0]) * k))
        ya = int(round((max(s["y0"], tb[1]) - tb[1]) * k))
        yb = int(round((min(s["y1"], tb[3]) - tb[1]) * k))
        cv2.line(big, (x, ya), (x, yb), col, 2, cv2.LINE_AA)
        (tw, thh), base = cv2.getTextSize(str(n), font, scale, th)
        bw, bh = tw + 10, thh + 10
        tip = (s["tip"] - tb[1]) * k
        up = s["up"]
        by0 = tip - bh - 2 if up else tip + 2
        bx0 = x - bw // 2
        for _ in range(8):  # a box that touches another one moves away from the tip along the stem direction
            if any(not (bx0 + bw < p[0] or bx0 > p[2] or by0 + bh < p[1] or by0 > p[3]) for p in placed):
                by0 += -(bh + 3) if up else (bh + 3)
            else:
                break
        bx0 = int(min(max(bx0, 0), W - bw))
        by0 = int(min(max(by0, 0), H - bh))
        placed.append((bx0, by0, bx0 + bw, by0 + bh))
        cv2.rectangle(big, (bx0, by0), (bx0 + bw, by0 + bh), (255, 255, 255), -1)
        cv2.rectangle(big, (bx0, by0), (bx0 + bw, by0 + bh), col, 2)
        cv2.putText(big, str(n), (bx0 + 5, by0 + bh - 5 - base // 2), font, scale, col, th, cv2.LINE_AA)
    if centre_x is not None:  # a small triangle at the top and at the bottom edge, in the middle of the main grupo
        cx = int(round((centre_x - tb[0]) * k))
        m = (255, 0, 255)
        cv2.fillPoly(big, [np.array([[cx - 9, 0], [cx + 9, 0], [cx, 14]])], m)
        cv2.fillPoly(big, [np.array([[cx - 9, H - 1], [cx + 9, H - 1], [cx, H - 15]])], m)
    return big


def cut_tile(cand: dict, n: int) -> dict:
    ocr = M.load_ocr(cand["crop"])
    tb = tile_of(cand, ocr)
    img = cv2.imread(str(M.CROPS / ocr["image"]), cv2.IMREAD_COLOR)
    clean = img[tb[1]:tb[3], tb[0]:tb[2]].copy()
    nums = stems_in_tile(ocr, tb)
    x0, _, x1, _ = cand["region"]
    cv2.imwrite(str(PIL_DIR / f"{n}.png"), clean)
    cv2.imwrite(str(PIL_DIR / f"{n}.num.png"), draw_numbered(clean, ocr, tb, nums, (x0 + x1) / 2))
    number_of = {si: i + 1 for i, si in enumerate(nums)}
    return {"tile_box": tb, "numbered": {str(number_of[si]): si for si in nums}, "number_of": number_of, "size": [clean.shape[1], clean.shape[0]]}


# ------------------------------------------------------------------------------------------------ text of a reading


def fig_text(figs: list) -> str:
    return ", ".join(FIG_NAME.get(f, str(f)) if isinstance(f, int) else str(f) for f in figs)


def reading_text(stems: list, figs: list, with_stems: bool = True) -> str:
    s = f"{len(figs)} notas: {fig_text(figs)}"
    if with_stems:
        s += "; palos " + ",".join(str(x) for x in stems)
    return s


# ------------------------------------------------------------------------------------------------ prepare


def to_tile_boxes(parts: list[dict], tb: list[int], region: list[float]) -> list[dict]:
    """The parts of the main grupo in tile px (clipped to the tile), every one ``main``; a ``grupo`` box from the region when the record has none."""
    W, H = tb[2] - tb[0], tb[3] - tb[1]
    out = []
    parts = list(parts)
    if not any(p["label"] == "grupo" for p in parts):
        parts = [{"label": "grupo", "box": region}] + parts
    for p in parts:
        x0, y0, x1, y1 = p["box"]
        x0, x1 = max(0.0, x0 - tb[0]), min(float(W), x1 - tb[0])
        y0, y1 = max(0.0, y0 - tb[1]), min(float(H), y1 - tb[1])
        if x1 - x0 < 1 or y1 - y0 < 1:
            continue
        b = {"label": p["label"], "x0": round(x0, 1), "y0": round(y0, 1), "x1": round(x1, 1), "y1": round(y1, 1), "main": True}
        if "level" in p:
            b["level"] = p["level"]
        out.append(b)
    return out


def prepare() -> None:
    rng = random.Random(SEED)
    cands = build_pool(rng)
    print(f"pool: {sum(c['case'] == 'failure' for c in cands)} failures, {sum(c['case'] == 'full' for c in cands)} full records")
    picked = select(cands, rng)
    rng.shuffle(picked)  # the order hides the case
    if PIL_DIR.exists():
        for f in PIL_DIR.glob("*.png"):
            f.unlink()
    PIL_DIR.mkdir(parents=True, exist_ok=True)
    ANSWERS.mkdir(exist_ok=True)
    DS_DIR.mkdir(parents=True, exist_ok=True)
    picks = []
    for n, c in enumerate(picked, 1):
        info = cut_tile(c, n)
        tb = info["tile_box"]
        if c["case"] == "full":
            truth_stems = sorted(info["number_of"][si] for si in c["ocr_stems"])
            by_stem = {info["number_of"][si]: f for si, f in zip(c["ocr_stems"], c["figures"])}
            truth_figs = [by_stem[k] for k in truth_stems]
        else:
            truth_stems, truth_figs = None, c["figures"]
        picks.append({
            "n": n, "crop": c["crop"], "key": c["key"], "pdf": c["pdf"], "case": c["case"], "reason": c["reason"], "pick_reason": c["pick_reason"],
            "subgrupo": c["subgrupo"], "rasgos": c["rasgos"], "staves": c["staves"], "tile_box": tb, "tile_size": info["size"],
            "truth_stems": truth_stems, "truth_figures": truth_figs, "n_members": len(truth_figs), "numbered": info["numbered"],
            "boxes": to_tile_boxes(c["parts"], tb, c["region"]), "slope": c.get("slope"), "detail": c.get("detail", ""),
        })
    (PIL_DIR / "picks.json").write_text(json.dumps(picks, indent=1))
    # batches: tile n goes to batch (n - 1) % 3 (the order of the picks is shuffled, so each batch mixes the cases)
    batches = []
    for b in range(N_BATCHES):
        ns = [p["n"] for p in picks if (p["n"] - 1) % N_BATCHES == b]
        batches.append({"batch": b + 1, "answers_file": str(ANSWERS / f"batch-{b + 1}.json"),
                        "tiles": [{"tile": n, "clean": str(PIL_DIR / f"{n}.png"), "numbered": str(PIL_DIR / f"{n}.num.png")} for n in ns]})
    BATCHES.write_text(json.dumps({"prompt": str(PROMPT), "answer_format": "a JSON list, one object per tile, in the file `answers_file`", "batches": batches}, indent=1))
    lines = ["# Pilot grupos (3B.1.4): the 25 picks", "",
             f"Seed {SEED}, train crops only. Truth: `full` = the OCR stems of the matcher's record; `failure` = members and figures from the `.ann` (stems unknown).", "",
             "| n | crop | case | reason | subgrupo | rasgos | pick | members | figures | tile px |", "|---|---|---|---|---|---|---|---|---|---|"]
    for p in picks:
        lines.append(f"| {p['n']} | {p['crop']} | {p['case']} | {p['reason']} | {p['subgrupo']} | {', '.join(p['rasgos']) or '-'} | {p['pick_reason']}"
                     f"{' (slope ' + str(p['slope']) + ')' if p['pick_reason'] == 'full:steep' else ''} | {p['n_members']} | {fig_text(p['truth_figures'])} | "
                     f"{p['tile_size'][0]}x{p['tile_size'][1]} |")
    (DS_DIR / "grupos-picks.md").write_text("\n".join(lines) + "\n")
    print("picks:", Counter(f"{p['case']}:{p['reason']}" for p in picks))
    print("pdfs:", len({p['pdf'] for p in picks}), "crops:", len({p['crop'] for p in picks}))
    print(f"wrote {len(picks)} tiles in {PIL_DIR}, {BATCHES}, {DS_DIR / 'grupos-picks.md'}")


# ------------------------------------------------------------------------------------------------ score


def _loads(text: str):
    t = text.strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", t, re.S)
    if m:
        t = m.group(1).strip()
    return json.loads(t)


def read_answers(adir: Path) -> dict[int, dict]:
    """tile number -> its answer (a later file or a later item wins)."""
    out: dict[int, dict] = {}
    for p in sorted(adir.glob("*.json")):
        try:
            data = _loads(p.read_text())
        except ValueError as e:
            print(f"warning: {p.name} is not JSON ({e})", file=sys.stderr)
            continue
        if isinstance(data, dict):
            data = data.get("answers", [data])
        for a in data if isinstance(data, list) else []:
            if isinstance(a, dict) and isinstance(a.get("tile"), (int, str)) and str(a["tile"]).isdigit():
                out[int(a["tile"])] = a
    return out


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def main_grupo(a: dict | None) -> dict | None:
    """Haiku's main grupo: grupos[main], or the only grupo when it gave one."""
    if not a or not isinstance(a.get("grupos"), list) or not a["grupos"]:
        return None
    gs = [g for g in a["grupos"] if isinstance(g, dict)]
    if not gs:
        return None
    i = _int(a.get("main"))
    if i is None or not (0 <= i < len(gs)):
        return gs[0] if len(gs) == 1 else None
    return gs[i]


def judge(p: dict, a: dict | None) -> dict:
    """{"members": bool, "figures": bool, "right": bool, "haiku_stems": list, "haiku_figures": list, "why": str}"""
    g = main_grupo(a)
    if g is None:
        return {"members": False, "figures": False, "right": False, "haiku_stems": [], "haiku_figures": [], "why": "no answer" if a is None else "no main grupo"}
    stems = g.get("stems") if isinstance(g.get("stems"), list) else []
    figs = [_int(f) for f in g.get("figures", [])] if isinstance(g.get("figures"), list) else []
    if p["case"] == "full":
        nums = [_int(s) if not (isinstance(s, str) and s.strip().lower() == "x") else None for s in stems]
        members = None not in nums and sorted(nums) == p["truth_stems"]
        if members and len(figs) == len(nums):
            by = dict(zip(nums, figs))
            figures = [by[k] for k in p["truth_stems"]] == p["truth_figures"]
        else:
            figures = False
    else:
        members = len(stems) == p["n_members"]
        figures = figs == p["truth_figures"]
    return {"members": members, "figures": figures, "right": members and figures, "haiku_stems": stems, "haiku_figures": figs, "why": ""}


def truth_text(p: dict) -> str:
    if p["case"] == "full":
        return reading_text(p["truth_stems"], p["truth_figures"])
    return f"{p['n_members']} notas: {fig_text(p['truth_figures'])}; palos sin verdad (la OCR no los dio todos)"


def haiku_text(j: dict, a: dict | None) -> str:
    if j["why"]:
        return j["why"]
    return reading_text(j["haiku_stems"], j["haiku_figures"]) + (f" (unsure: {a['unsure']})" if a and a.get("unsure") else "")


def score(adir: Path = ANSWERS, out_pil: Path = PIL_DIR, out_ds: Path = DS_DIR) -> tuple[int, int]:
    picks = json.loads((PIL_DIR / "picks.json").read_text())
    answers = read_answers(adir)
    rows, lines = [], []
    for p in picks:
        a = answers.get(p["n"])
        j = judge(p, a)
        rows.append((p, a, j))
        cmp = {"truth": truth_text(p), "haiku": haiku_text(j, a), "agree": j["right"]}
        d = {
            "id": f"{p['crop']}#grupos-{900 + p['n']}", "categoria": "grupos", "subgrupo": p["subgrupo"], "rasgos": p["rasgos"], "crop": p["crop"],
            "tile": f"pilots/grupos/{p['n']}.png", "tile_box": p["tile_box"], "boxes": p["boxes"], "source": "haiku", "status": "to-review",
            "split": None, "fields": {"pilot": p["n"], "case": p["case"], "reason": p["reason"], "members": p["n_members"], "figures": p["truth_figures"]},
            "note": f"pilot G1 pick {p['n']} ({p['pick_reason']})", "compare": cmp,
        }
        lines.append(json.dumps(d, ensure_ascii=False))
    n_ok = sum(j["right"] for _, _, j in rows)
    n_mem = sum(j["members"] for _, _, j in rows)
    n_fig = sum(j["figures"] for _, _, j in rows)
    out_pil.mkdir(parents=True, exist_ok=True)
    out_ds.mkdir(parents=True, exist_ok=True)
    md = [f"# Haiku pilot on grupos: {n_ok}/{len(picks)} right ({100 * n_ok / len(picks):.0f} %)", "",
          f"Membership right {n_mem}/{len(picks)}, figures right {n_fig}/{len(picks)}. G1 rule: right in at least 9 of 10 cases.", ""]
    for case in ("failure", "full"):
        sub = [(p, j) for p, _, j in rows if p["case"] == case]
        if sub:
            md.append(f"- {case}: {sum(j['right'] for _, j in sub)}/{len(sub)}")
    md += ["", "| pick | crop | case | truth | haiku | right |", "|---|---|---|---|---|---|"]
    for p, a, j in rows:
        md.append(f"| {p['n']} | {p['crop']} | {p['case']} ({p['reason']}) | {truth_text(p)} | {haiku_text(j, a)} | {'yes' if j['right'] else 'NO'} |")
    (out_pil / "score.md").write_text("\n".join(md) + "\n")
    (out_ds / "grupos.jsonl").write_text("\n".join(lines) + "\n")
    print(f"{n_ok}/{len(picks)} right (members {n_mem}, figures {n_fig}); wrote {out_pil / 'score.md'} and {out_ds / 'grupos.jsonl'}")
    return n_ok, len(picks)


# ------------------------------------------------------------------------------------------------ rebox


def rebox(out_ds: Path = DS_DIR) -> dict:
    """Rewrite the boxes of ``pilots/grupos.jsonl`` with today's rules (README section 7): the matcher is run again on each pick's crop (stems
    found on the ink, ONE línea gruesa box per grupo) and, where the grupo is now a full record, its boxes are measured on the ink as ``tiles.py``
    does and shifted to the tile of the pick; where it still fails, the parts that were found plus the region are drawn as before. The tiles
    (PNG), the picks, the ``compare`` texts and everything else of each line stay as they were. Calls no LLM."""
    from lab.granular import tiles as T

    picks = {p["n"]: p for p in json.loads((PIL_DIR / "picks.json").read_text())}
    path = out_ds / "grupos.jsonl"
    rows = [json.loads(x) for x in path.read_text().splitlines() if x.strip()]
    cache: dict[str, tuple] = {}
    summary = {}
    for d in rows:
        n = d["fields"]["pilot"]
        p = picks[n]
        cid = p["crop"]
        if cid not in cache:
            cache[cid] = M.match_units(cid)
        recs, fails = cache[cid]
        tb = p["tile_box"]
        W, H = tb[2] - tb[0], tb[3] - tb[1]
        rec = next((r for r in recs if r["key"] == p["key"] and r["categoria"] == "grupos"), None)
        if rec is not None:
            cr = T.Crop(cid)
            m = T.Measurer(cr)
            r = m.measure(rec)
            boxes = []
            for q in r["parts"]:
                x0, y0, x1, y1 = q["box"]
                x0, x1 = max(0.0, x0 - tb[0]), min(float(W), x1 - tb[0])
                y0, y1 = max(0.0, y0 - tb[1]), min(float(H), y1 - tb[1])
                if x1 - x0 < 1 or y1 - y0 < 1:
                    continue
                boxes.append({"label": q["label"], "x0": round(x0, 1), "y0": round(y0, 1), "x1": round(x1, 1), "y1": round(y1, 1), "main": True, "ink": q["ink"]})
            d["boxes"] = boxes
            d["fields"]["now"] = "full"
            d["fields"]["case_before"] = p["case"]
            d["fields"]["ink_stems"] = rec["fields"].get("ink_stems", 0)
            d["fields"]["beam_stubs"] = {"expected": r["info"]["stubs_expected"], "seen": r["info"]["stubs_expected"] - r["info"]["stubs_missing"]}
            summary[n] = ("full", rec["fields"].get("ink_stems", 0))
        else:
            f = next((f for f in fails if f["key"] == p["key"]), None)
            if f is not None and f.get("region"):
                d["boxes"] = to_tile_boxes(f["parts"], tb, f["region"])
                d["fields"]["now"] = "failure:" + f["reason"]
                summary[n] = ("failure", f["reason"])
            else:
                summary[n] = ("none", "")
    path.write_text("\n".join(json.dumps(d, ensure_ascii=False) for d in rows) + "\n")
    print(f"rewrote the boxes of {len(rows)} picks in {path}: {dict(Counter(v[0] for v in summary.values()))}")
    return summary


# ------------------------------------------------------------------------------------------------ self test


def fake_answers(picks: list[dict], wrong: set[int]) -> list[dict]:
    """Answers made from the truth; the picks in ``wrong`` get one error (alternating a bad figure and a missing stem)."""
    out = []
    for p in picks:
        if p["case"] == "full":
            stems, figs = list(p["truth_stems"]), list(p["truth_figures"])
        else:
            stems, figs = ["x"] * p["n_members"], list(p["truth_figures"])
        if p["n"] in wrong:
            if p["n"] % 2:
                figs[0] = 8 if figs[0] != 8 else 16
            else:
                stems, figs = stems[:-1], figs[:-1]
        # a decoy grupo first for the odd tiles: "main" must point at the right one
        g = {"stems": stems, "figures": figs}
        if p["n"] % 2:
            out.append({"tile": p["n"], "grupos": [{"stems": [99], "figures": [8]}, g], "main": 1, "unsure": ""})
        else:
            out.append({"tile": p["n"], "grupos": [g], "main": 0, "unsure": "fake"})
    return out


def selftest() -> None:
    picks = json.loads((PIL_DIR / "picks.json").read_text())
    tmp = Path(tempfile.mkdtemp(prefix="pilot-selftest-", dir="/tmp/claude-1000/s/703767768754/scratchpad/pilot"))
    try:
        for name, wrong, want in (("truth", set(), 25), ("3 errors", {3, 8, 17}, 22)):
            adir = tmp / "answers"
            shutil.rmtree(adir, ignore_errors=True)
            adir.mkdir()
            ans = fake_answers(picks, wrong)
            k = len(ans) // 3
            for b in range(3):  # three files, as the batches
                (adir / f"batch-{b + 1}.json").write_text(json.dumps(ans[b * k:(b + 1) * k] if b < 2 else ans[2 * k:]))
            got, tot = score(adir, tmp / f"out-{len(wrong)}" / "pil", tmp / f"out-{len(wrong)}" / "ds")
            assert (got, tot) == (want, 25), f"{name}: {got}/{tot}, wanted {want}/25"
            print(f"selftest {name}: {got}/{tot} as wanted")
    finally:
        print(f"(outputs of the selftest: {tmp})")


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("prepare")
    s = sub.add_parser("score")
    s.add_argument("--answers", default=str(ANSWERS))
    s.add_argument("--out", default=None, help="write score.md and grupos.jsonl in this directory instead of the real places")
    sub.add_parser("selftest")
    sub.add_parser("rebox")
    a = ap.parse_args()
    if a.cmd == "rebox":
        rebox()
    elif a.cmd == "prepare":
        prepare()
    elif a.cmd == "score":
        out = Path(a.out) if a.out else None
        score(Path(a.answers), out or PIL_DIR, out or DS_DIR)
    else:
        selftest()


if __name__ == "__main__":
    main()
