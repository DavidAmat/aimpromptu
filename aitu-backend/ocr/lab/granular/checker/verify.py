"""Phase 3B.3.4: a second, narrow, unbiased look at each risky correction of a checker run.

    cd aitu-backend && PYTHONPATH=ocr taskset -c 29-31 uv run python -m lab.granular.checker.verify --set real --run sonnet-v2 [--jobs 3]

Why: on the real readings Sonnet's corrections of op `sign` and the `add` ones were as often wrong as right (it reads small naturals as flats
and the reverse); figure, place and remove were good. So every `sign` and every `add` correction gets ONE call of its own (model `sonnet`):
a zoomed piece of the crop around the head it names, that head in a red box, and a question that never says what the first call proposed.
The other corrections pass unchanged.

Reads   <ROOT>/answers/<set>/<run>/<crop>.json                       (`run` = <model>-<variant>)
        <ROOT>/inputs/<set>/<variant>/<crop>/{boxes.json, ids.json, proposed.ann}
        /mnt/ssd2/aimpromptu/ocr/crops/dataset/<crop>.png            (24 px per staff space)
Writes  <ROOT>/answers/<set>/<model>ver-<variant>/<crop>.json        the same form, `answer.corrections` = the accepted ones, plus `verify`
        <ROOT>/verify/<set>/<variant>/<crop>/<n>-<kind>-<head>.png   the images asked (n = index of the correction)
and one line per call in <ROOT>/calls.jsonl (tag `verify/<set>/<run>/<crop>/<n>`).

The accept rules (the verifier's JSON against the correction):
- `sign`: its `accidental` maps to the correction's `to` (none -> "none", sharp "#", flat "b", natural "n", double-sharp "x", double-flat "bb").
- `add` chord: its `heads` has the position of the new note relative to the red head (both places with the clef in force), and the proposed
  unit has no head there.
- `add` column / after: `unboxed` is true and `offset` equals the same difference of places; a note put on the other pentagrama than the
  red head's cannot be asked this way and is rejected.
- anything else, or an answer that is not the JSON asked after one repair call: rejected. A call that fails (network, quota) is not an answer:
  the crop is left not done (nothing written) and a rerun asks it again.
A rerun skips the crops whose output file exists. Crops with nothing to verify are copied as they are.
"""

from __future__ import annotations

import argparse
import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np

from aitu_ocr.annotation import Head, parse, place, placed_heads

from . import run as runmod
from .score import _inputs_dir

ROOT = runmod.ROOT
LOG = runmod.LOG
CROPS = Path("/mnt/ssd2/aimpromptu/ocr/crops/dataset")
MODEL = "sonnet"
SS = 24  # px per staff space of the crops
SCALE = 3
LEFT, RIGHT, RIGHT_WIDE = 4.5, 1.5, 4.0  # staff spaces left / right of the box (right: widened for column and after)
ABOVE_SIGN, ABOVE_ADD = 2.5, 3.0  # staff spaces above and below the box
RED = (0, 0, 255)  # BGR
RED_PX = 2

ACCIDENTALS = {"none": None, "sharp": "#", "flat": "b", "natural": "n", "double-sharp": "x", "double-flat": "bb"}

Q_SIGN = (
    "In this zoomed piece of a printed piano score, look at the notehead in the red box. Which accidental is printed immediately to its left, "
    "at the height of that head (on the same line or space)? Accidentals further left belong to other notes. "
    "The shapes: sharp: two vertical and two slanted thick strokes; flat: one vertical stroke with a round belly at its bottom right; "
    "natural: two vertical strokes, the left one going up and the right one going down, joined by two slanted bars. "
    'Answer JSON only: {"accidental": "none"|"sharp"|"flat"|"natural"|"double-sharp"|"double-flat"}'
)
Q_CHORD = (
    "Look at the stem of the notehead in the red box. List every notehead on that same stem (filled or hollow), from lowest to highest, as "
    "positions relative to the red head: 0 is the red head, +1 one line-or-space higher, -1 lower. "
    'Answer JSON only: {"heads": [ ... ]}'
)
Q_COLUMN = (
    "Right of the notehead in the red box, within the image, is there a notehead that has no red box, of the same staff? "
    'Answer JSON {"unboxed": true|false, "offset": <its position relative to the red head: lines-or-spaces up (+) or down (-)> or null}'
)
QUESTIONS = {"sign": Q_SIGN, "add-chord": Q_CHORD, "add-column": Q_COLUMN, "add-after": Q_COLUMN}

_NOTE = re.compile(r"^(bb|b|n|#|x)?([A-G])(\d)$")


# ---------------------------------------------------------------------------------------------------------------- what to verify


def kind_of(correction) -> str | None:
    """'sign', 'add-chord', 'add-column', 'add-after', or None for a correction that passes unchanged."""
    if not isinstance(correction, dict):
        return None
    if correction.get("op") == "sign":
        return "sign"
    if correction.get("op") == "add":
        w = correction.get("where")
        return f"add-{w}" if w in ("chord", "column", "after") else "add-chord"  # an odd `where` is refused later by corrections.apply
    return None


def head_id(correction: dict, kind: str) -> str | None:
    v = correction.get("head" if kind == "sign" else "beside")
    return v.strip().lower() if isinstance(v, str) else None


def find_box(boxes: dict, addr: dict) -> list | None:
    """The box (crop pixels) of the head `addr` ({line, pentagrama, unit, head}) in a boxes.json, or None."""
    for h in boxes.get("heads", []):
        if (h.get("line"), h.get("part"), h.get("unit"), h.get("head")) == (addr.get("line"), addr.get("pentagrama"), addr.get("unit"), addr.get("head")):
            return h.get("box")
    return None


# ---------------------------------------------------------------------------------------------------------------- the image


def window(box: list, kind: str) -> tuple[int, int, int, int]:
    """(x0, y0, x1, y1) in crop pixels (may lie outside the crop): 4.5 staff spaces left of the box, 1.5 right (4 for column / after),
    2.5 above and below (3 for add)."""
    right = RIGHT_WIDE if kind in ("add-column", "add-after") else RIGHT
    v = ABOVE_SIGN if kind == "sign" else ABOVE_ADD
    x0, y0, x1, y1 = box
    return (round(x0 - LEFT * SS), round(y0 - v * SS), round(x1 + right * SS), round(y1 + v * SS))


def cut(crop_png: Path, box: list, kind: str, out: Path) -> dict:
    """Cut the window of `box` from the crop (white where it lies outside), scale x3 (INTER_CUBIC), draw the box as a 2 px red rectangle, write
    `out`. -> {"image": path, "size": [w, h], "box": [x0, y0, x1, y1] in the saved image}."""
    img = cv2.imread(str(crop_png), cv2.IMREAD_COLOR)
    if img is None:
        raise FileNotFoundError(crop_png)
    h, w = img.shape[:2]
    x0, y0, x1, y1 = window(box, kind)
    patch = np.full((y1 - y0, x1 - x0, 3), 255, np.uint8)
    sx0, sy0, sx1, sy1 = max(x0, 0), max(y0, 0), min(x1, w), min(y1, h)
    if sx1 > sx0 and sy1 > sy0:
        patch[sy0 - y0:sy1 - y0, sx0 - x0:sx1 - x0] = img[sy0:sy1, sx0:sx1]
    big = cv2.resize(patch, None, fx=SCALE, fy=SCALE, interpolation=cv2.INTER_CUBIC)
    bx0, by0 = round((box[0] - x0) * SCALE), round((box[1] - y0) * SCALE)
    bx1, by1 = round((box[2] - x0) * SCALE), round((box[3] - y0) * SCALE)
    cv2.rectangle(big, (bx0, by0), (bx1, by1), RED, RED_PX)
    out.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out), big)
    return {"image": str(out), "size": [big.shape[1], big.shape[0]], "box": [bx0, by0, bx1, by1]}


# ---------------------------------------------------------------------------------------------------------------- places


def _int(v):
    """An int from 3, 3.0, '+3', '-1'; else None (a bool is not a number here)."""
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    if isinstance(v, float) and v == int(v):
        return int(v)
    if isinstance(v, str) and re.fullmatch(r"\s*[+-]?\d+\s*", v):
        return int(v)
    return None


def _placed(ann, addr: dict):
    """The PlacedHead of the id's address in the annotation, or None."""
    for ph in placed_heads(ann):
        if ph.column != addr["column"] or ph.staff != addr["pentagrama"] or ph.unit_index != addr["unit"]:
            continue
        if 0 <= addr["head"] < len(ph.unit.heads) and ph.head is ph.unit.heads[addr["head"]]:
            return ph
    return None


def new_note_place(correction: dict, ann, addr: dict) -> tuple[int | None, int | None, str]:
    """(place of the new note, place of the red head, reason when None): both with the clef in force at the red head."""
    ph = _placed(ann, addr)
    if ph is None or ph.place is None or ph.clef is None:
        return None, None, "the red head has no place or clef in the proposed text"
    m = _NOTE.match(str(correction.get("note", "")).strip())
    if not m:
        return None, ph.place, f"note {correction.get('note')!r} is not a note name"
    return place(Head(m.group(2), int(m.group(3))), ph.clef), ph.place, ""


# ---------------------------------------------------------------------------------------------------------------- decisions


def check_shape(kind: str, ans) -> str:
    """'' when the verifier's JSON has the shape asked for `kind`, else the reason (sent back in the repair call)."""
    if not isinstance(ans, dict):
        return "Your answer was not a JSON object"
    if kind == "sign":
        return "" if ans.get("accidental") in ACCIDENTALS else 'the "accidental" is not one of none, sharp, flat, natural, double-sharp, double-flat'
    if kind == "add-chord":
        h = ans.get("heads")
        return "" if isinstance(h, list) and all(_int(x) is not None for x in h) else 'the "heads" is not a list of whole numbers'
    if not isinstance(ans.get("unboxed"), bool):
        return 'the "unboxed" is not true or false'
    if ans["unboxed"] and _int(ans.get("offset")) is None:
        return 'the "offset" is not a whole number'
    return ""


def decide(kind: str, correction: dict, ans: dict, ann, addr: dict) -> tuple[bool, str]:
    """(accepted, reason) of the verifier's JSON `ans` (shape already checked) for the correction."""
    if kind == "sign":
        got = ACCIDENTALS[ans["accidental"]]
        want = correction.get("to")
        want = None if want in (None, "none") else want
        return (got == want, f"verifier sees {ans['accidental']}, correction says {want or 'none'}")
    note_place, head_place, why = new_note_place(correction, ann, addr)
    if note_place is None:
        return False, why
    diff = note_place - head_place
    if kind == "add-chord":
        ph = _placed(ann, addr)
        if any(place(h, ph.clef) == note_place for h in ph.unit.heads):
            return False, "the proposed unit already has a head there"
        heads = [_int(x) for x in ans["heads"]]
        return (diff in heads, f"verifier lists {heads}, the new note is at {diff:+d}")
    if correction.get("staff") != addr["pentagrama"]:
        return False, f"the new note is on {correction.get('staff')}, the red head on {addr['pentagrama']}: not asked this way"
    off = _int(ans.get("offset"))
    return (bool(ans["unboxed"]) and off == diff, f"verifier: unboxed {ans['unboxed']}, offset {off}, the new note is at {diff:+d}")


# ---------------------------------------------------------------------------------------------------------------- one crop


class Totals:
    def __init__(self):
        self.lock = threading.Lock()
        self.verified = self.accepted = self.rejected = self.calls = self.errors = 0
        self.seconds = 0.0


def _repair_prompt(question: str, text: str, why: str) -> str:
    return f"{question}\n\n---\nYour answer was:\n{text}\n\n{why}. Answer again, with JSON only, no other text, in the form asked."


def verify_one(ask, kind: str, correction: dict, image: Path, ann, addr: dict, tag: str, log: Path) -> dict:
    """The calls (one, plus one repair) and the verdict of one correction. `error` is set when a call failed (not an answer)."""
    q = QUESTIONS[kind]
    texts, calls, ans, why, err = [], [], None, "", None
    prompt = q
    for attempt in range(2):
        r = ask(MODEL, prompt, [image], tag + ("#repair" if attempt else ""), log)
        calls.append({"seconds": r.get("seconds"), "usage": r.get("usage") or {}, "ok": bool(r.get("ok")), "kind": "verify"})
        if not r.get("ok"):
            err = r.get("error") or "call failed"
            break
        texts.append(r.get("text") or "")
        ans = runmod.parse(texts[-1])
        why = "Your answer was not JSON" if ans is None else check_shape(kind, ans)
        if not why:
            break
        prompt = _repair_prompt(q, texts[-1], why)
    item = {"correction": correction, "kind": kind, "image": str(image), "text": texts[-1] if texts else "", "calls": len(calls)}
    if len(texts) > 1:
        item["first_text"] = texts[0]
    if err:
        item.update(verdict="error", reason=err)
    elif why:
        item.update(verdict="reject", reason=f"no valid answer: {why}")
    else:
        ok, reason = decide(kind, correction, ans, ann, addr)
        item.update(verdict="accept" if ok else "reject", reason=reason, parsed=ans)
    item["_calls"] = calls
    return item


def out_path(root: Path, set_: str, run: str, crop: str) -> Path:
    model, _, variant = run.partition("-")
    return root / "answers" / set_ / f"{model}ver-{variant}" / f"{crop}.json"


def is_done(path: Path) -> bool:
    try:
        return "verify" in json.loads(path.read_text())
    except (OSError, ValueError):
        return False


def verify_crop(set_: str, run: str, variant: str, crop: str, ask=runmod.ask, root: Path = ROOT, crops: Path = CROPS, log: Path | None = None,
                totals: Totals | None = None) -> dict:
    """Verify one crop and write its output file. -> {crop, items, wrote}. A call that failed leaves the crop not written."""
    totals = totals or Totals()
    log = log or root / "calls.jsonl"
    rec = json.loads((root / "answers" / set_ / run / f"{crop}.json").read_text())
    ans = rec.get("answer")
    corrections = list(ans["corrections"]) if isinstance(ans, dict) and isinstance(ans.get("corrections"), list) else []
    todo = [(i, kind_of(c)) for i, c in enumerate(corrections) if kind_of(c)]
    out = dict(rec)
    out["calls"] = list(rec.get("calls") or [])
    out["model"] = rec.get("model", run.partition("-")[0]) + "ver"
    out["verify"] = []
    path = out_path(root, set_, run, crop)
    if not todo:
        return _write(path, out, [], {"crop": crop, "items": [], "wrote": True})
    inp = root / "inputs" / set_ / variant / crop
    ids = json.loads((inp / "ids.json").read_text())
    boxes = json.loads((inp / "boxes.json").read_text())
    ann = parse((inp / "proposed.ann").read_text())
    imgdir = root / "verify" / set_ / variant / crop
    items, verdicts = [], {}
    for i, kind in todo:
        c = corrections[i]
        key = head_id(c, kind)
        info = ids.get(key) if key else None
        item = {"correction": c, "kind": kind, "image": None, "text": "", "calls": 0}
        try:
            addr = {"line": int(info["line"]), "column": int(info["column"]), "pentagrama": str(info["pentagrama"]), "unit": int(info["unit"]),
                    "head": int(info["head"])}
        except (KeyError, TypeError, ValueError):
            addr = None
        box = find_box(boxes, addr) if addr else None
        if addr is None:
            item.update(verdict="reject", reason=f"unknown id {key!r}")
        elif box is None:
            item.update(verdict="reject", reason=f"{key} has no box in boxes.json")
        else:
            image = imgdir / f"{i}-{kind}-{key}.png"
            cut(crops / f"{crop}.png", box, kind, image)
            item = verify_one(ask, kind, c, image, ann, addr, f"verify/{set_}/{run}/{crop}/{i}", log)
        items.append(item)
        verdicts[i] = item
    failed = any(it["verdict"] == "error" for it in items)
    with totals.lock:
        for it in items:
            for cl in it.pop("_calls", []):
                totals.calls += 1
                totals.seconds += cl.get("seconds") or 0.0
                out["calls"].append(cl)
            if not failed:
                totals.verified += 1
                totals.accepted += it["verdict"] == "accept"
                totals.rejected += it["verdict"] == "reject"
        totals.errors += failed
    if failed:
        return {"crop": crop, "items": items, "wrote": False}
    kept = [c for i, c in enumerate(corrections) if i not in verdicts or verdicts[i]["verdict"] == "accept"]
    out["answer"] = {**ans, "corrections": kept}
    return _write(path, out, items, {"crop": crop, "items": items, "wrote": True})


def _write(path: Path, out: dict, items: list, result: dict) -> dict:
    out["verify"] = items
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    return result


# ---------------------------------------------------------------------------------------------------------------- a set


def run_set(set_: str, run: str, jobs: int = runmod.MAX_PARALLEL, ask=runmod.ask, root: Path = ROOT, crops: Path = CROPS, say=print,
            only: list[str] | None = None) -> dict:
    inputs = _inputs_dir(root, set_, run)
    if inputs is None:
        raise SystemExit(f"no inputs folder for run {run!r} under {root / 'inputs' / set_}")
    variant = inputs.name
    names = sorted(p.stem for p in (root / "answers" / set_ / run).glob("*.json"))
    if only is not None:
        names = [n for n in names if n in only]
    todo = [c for c in names if not is_done(out_path(root, set_, run, c))]
    totals = Totals()
    t0 = time.time()

    def one(crop: str):
        r = verify_crop(set_, run, variant, crop, ask, root, crops, None, totals)
        if r["items"]:
            say(f"{crop}\t" + "; ".join(f"{it['kind']} {head_id(it['correction'], it['kind'])}: {it['verdict']} ({it.get('reason', '')})" for it in r["items"])
                + ("" if r["wrote"] else "\tNOT WRITTEN (a call failed: rerun)"))
        return r

    with ThreadPoolExecutor(max(1, min(jobs, runmod.MAX_PARALLEL))) as ex:
        results = list(ex.map(one, todo))
    out = {"crops": len(names), "skipped": len(names) - len(todo), "copied": sum(1 for r in results if r["wrote"] and not r["items"]),
           "verified": totals.verified, "accepted": totals.accepted, "rejected": totals.rejected, "errors": totals.errors,
           "calls": totals.calls, "seconds": round(totals.seconds, 1), "wall": round(time.time() - t0, 1)}
    say(f"TOTAL {set_} {run}: crops {out['crops']} (already done {out['skipped']}, copied unchanged {out['copied']}); verified {out['verified']}, "
        f"accepted {out['accepted']}, rejected {out['rejected']}, crops with a failed call {out['errors']}; calls {out['calls']}; "
        f"call-seconds {out['seconds']}; wall {out['wall']}s")
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--set", required=True, dest="set_name")
    ap.add_argument("--run", required=True, help="<model>-<variant>, e.g. sonnet-v2")
    ap.add_argument("--jobs", type=int, default=runmod.MAX_PARALLEL, help="parallel calls, capped at 3")
    a = ap.parse_args(argv)
    run_set(a.set_name, a.run, a.jobs)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
