"""Phase 3B.3.4: one narrow question per sure doubt of the rule checker (the form that keeps the right notes right).

    cd aitu-backend && PYTHONPATH=ocr taskset -c 29-31 uv run python -m lab.granular.checker.doubt_ask --set real [--jobs 3]

Why: listing the sure doubts inside the full-crop prompt (variant v3) made Sonnet change right figures. Here every sure doubt of the
proposed reading (`lab.granular.checks.doubts.doubts`, `sure` true and `column` not null) gets ONE call of its own: the whole crop and the
patch image(s) that show the notes of the doubt, the listing of the same compás and pentagrama only, the doubt's `why`, the rule's guess
(the doubt's `fix`, in words, "may be wrong"), and the closed list of corrections of `prompt_v2.md` restricted to the heads of the question
(template `prompt_doubt.md`).

Reads   <ROOT>/inputs/<set>/v2/<crop>/{proposed.ann, ids.json, images.json, prompt.txt}   (made by inputs.py; the images are not redrawn)
        <ROOT>/answers/<set>/sonnet-v2/<crop>.json                                         (the full-crop pass, for the plus run)
Writes  <ROOT>/answers/<set>/sonnetdoubt-v2/<crop>.json   the corrections of the doubt calls only (a later correction on a head already
                                                          corrected is dropped); field `doubts`: per doubt {doubt, images, prompt, text, corrections}
        <ROOT>/answers/<set>/sonnetplus-v2/<crop>.json    the corrections of sonnet-v2 followed by those of the doubt calls, first per head wins
        <ROOT>/doubt/<set>/<crop>/<i>.txt                 the prompt of each call; the log of the calls: <ROOT>/calls.jsonl, tag doubt/<set>/<crop>/<i>
The answer files have the form of run.py's, so `score.py` reads them. At most 3 calls at once; one repair call when the answer is not JSON with
a list `corrections` or names an id that is not in the question; a rerun skips the crops done (a crop with a failed call is not written).
"""

from __future__ import annotations

import argparse
import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from lab.granular.checks.doubts import doubts as find_doubts

from . import run as runmod

ROOT = runmod.ROOT
LOG = runmod.LOG
HERE = Path(__file__).resolve().parent
TEMPLATE = HERE / "prompt_doubt.md"
VARIANT = "v2"
MODEL = "sonnet"
RUN_DOUBT = "sonnetdoubt-v2"
RUN_PLUS = "sonnetplus-v2"
RUN_FULL = "sonnet-v2"

_LINE = re.compile(r"^(h\d+)\s+bar\s+(\d+)\s+(\S+)\s+(.*?)\s*\[image (\d+)\]\s*$")


# ------------------------------------------------------------------------------------------------ the doubts and the question


def sure_doubts(ann_text: str) -> list[dict]:
    """The doubts that are asked: sure, and about a column (a whole-compás doubt has no heads to point at)."""
    return [d for d in find_doubts(ann_text) if d.get("sure") and d.get("column") is not None]


def parse_listing(prompt: str) -> dict[str, dict]:
    """{id: {"bar", "staff", "rest", "image"}} from the listing lines of a `prompt.txt` (each ends with `[image n]`)."""
    out: dict[str, dict] = {}
    for ln in prompt.splitlines():
        m = _LINE.match(ln)
        if m:
            out[m.group(1)] = {"bar": int(m.group(2)), "staff": m.group(3), "rest": m.group(4), "image": int(m.group(5))}
    return out


def ctx_line(prompt: str) -> str:
    return next((ln for ln in prompt.splitlines() if ln.startswith("Clefs at the left edge")), "")


def heads_at(ids: dict, column: int, staff: str | None) -> list[str]:
    """The ids of the heads of a column and pentagrama (every pentagrama when `staff` is None), in listing order."""
    return [h for h, v in ids.items() if v["column"] == column and (staff is None or v["pentagrama"] == staff)]


def unit_id(ids: dict, column, staff, unit) -> str | None:
    return next((h for h, v in ids.items() if v["column"] == column and v["pentagrama"] == staff and v["unit"] == unit), None)


def head_id(ids: dict, e: dict) -> str | None:
    """The id of the head an edit of a fix names (the first head of the unit when it names only a unit)."""
    if "head" in e and isinstance(e.get("head"), int):
        h = next((k for k, v in ids.items() if (v["column"], v["pentagrama"], v["unit"], v["head"]) ==
                  (e.get("column"), e.get("pentagrama"), e.get("unit"), e["head"])), None)
        if h:
            return h
    if e.get("column") is not None and e.get("pentagrama") is not None and e.get("unit") is not None:
        return unit_id(ids, e["column"], e["pentagrama"], e["unit"])
    return None


def fix_ids(fix: list[dict] | None, ids: dict) -> list[str]:
    out: list[str] = []
    for e in fix or []:
        h = head_id(ids, e)
        if h and h not in out:
            out.append(h)
    return out


def describe_fix(fix: list[dict] | None, ids: dict) -> str:
    """The doubt's fix in words ("set the puntillos of h19 to 0"); '' when there is none."""
    parts = []
    for e in fix or []:
        op, h = e.get("op"), head_id(ids, e)
        who = h or f"the unit {e.get('unit')} of staff {e.get('pentagrama')} at column {e.get('column')}"
        to = e.get("to")
        if op == "figure":
            parts.append(f"set the figure of the stem of {who} to {to}")
        elif op == "dots":
            parts.append(f"set the puntillos (augmentation dots) of the stem of {who} to {to}")
        elif op == "place":
            parts.append(f"move {who} to {to}")
        elif op == "sign":
            parts.append(f"set the sign of {who} to {to if to else 'none'}")
        elif op == "remove-head":
            parts.append(f"remove {who}")
        elif op == "again":
            parts.append(f"write {who} as the second stem of the same head written before it")
        elif op == "add-head":
            parts.append(f"add the head {e.get('head')} to the stem of {who}")
        else:
            parts.append(f"edit '{op}' " + json.dumps({k: v for k, v in e.items() if k != "op"}, ensure_ascii=False))
    return "; ".join(parts)


def listing_for(listed: list[str], lines: dict, ids: dict, image_no: dict[int, int]) -> str:
    """The listing lines of `listed`, with their column and the image numbers of THIS question (1 = whole crop, then the patches)."""
    out = []
    for h in listed:
        li = lines[h]
        out.append(f"{h}  bar {li['bar']}  col {ids[h]['column']}  {li['staff']}  {li['rest']}  [image {image_no[li['image']]}]")
    return "\n".join(out)


def build_question(doubt: dict, prompt: str, images: list[str], ids: dict, template: str | None = None) -> dict | None:
    """The question of one doubt: {"prompt", "images", "named", "listed"}; None when the doubt names no head of the listing."""
    template = template if template is not None else TEMPLATE.read_text()
    lines = parse_listing(prompt)
    named = [h for h in heads_at(ids, doubt["column"], doubt.get("pentagrama")) if h in lines]
    if not named:
        return None
    bar = lines[named[0]]["bar"]
    staff = doubt.get("pentagrama")
    gu = describe_fix(doubt.get("fix"), ids)
    extra = fix_ids(doubt.get("fix"), ids)
    listed = [h for h in ids if h in lines and ((lines[h]["bar"] == bar and (staff is None or lines[h]["staff"] == staff)) or h in extra or h in named)]
    used = sorted({1} | {lines[h]["image"] for h in listed})
    image_no = {old: k + 1 for k, old in enumerate(used)}
    n_patch = len(used) - 1
    where = f"of the staff {staff} of this bar" if staff else "of this bar"
    if n_patch == 0:
        patch_images = "- (no zoomed patch)"
    elif n_patch == 1:
        patch_images = f"- Image 2 is a zoomed patch {where}."
    else:
        patch_images = f"- Images {', '.join(str(k) for k in range(2, len(used) + 1))} are zoomed patches {where}."
    guess = (f"The rule's guess, which may be wrong: {gu}." if gu else "The rule has no guess of its own: look at the notes yourself.")
    text = (template.replace("{patch_images}", patch_images).replace("{ctx}", ctx_line(prompt)).replace("{bar}", str(bar))
            .replace("{staff}", staff or "(both)").replace("{listing}", listing_for(listed, lines, ids, image_no))
            .replace("{why}", doubt["why"]).replace("{heads}", ", ".join(named)).replace("{guess}", guess))
    return {"prompt": text, "images": [images[o - 1] for o in used], "named": named, "listed": listed}


# ------------------------------------------------------------------------------------------------ the call and its answer


def problem(ans, allowed) -> str:
    """'' when the answer is JSON with a list `corrections` that names only ids of the question, else the line sent back."""
    if ans is None:
        return "Your answer was not JSON"
    if not runmod.has_corrections(ans):
        return 'Your answer was not a JSON object {"corrections": [...]} with a list of corrections'
    bad = []
    for c in ans["corrections"]:
        for k in ("head", "beside"):
            v = c.get(k)
            if v is not None and v not in allowed and str(v) not in bad:
                bad.append(str(v))
    return ("These ids are not in this question (name only " + ", ".join(sorted(allowed, key=lambda h: int(h[1:]))) + "): " + ", ".join(bad)) if bad else ""


def ask_doubt(ask, q: dict, tag: str, log: Path) -> dict:
    """One question and, if needed, one repair call. -> {ok, text, corrections, dropped, calls, repair}. ok False: the first call failed
    (network, quota): nothing to keep. Corrections that name an id outside the question (after the repair) are dropped."""
    images = [Path(p) for p in q["images"]]
    allowed = set(q["listed"])
    r = ask(MODEL, q["prompt"], images, tag, log)
    calls = [runmod._call_rec(r)]
    if not r.get("ok"):
        return {"ok": False, "text": r.get("text") or "", "corrections": [], "dropped": [], "calls": calls, "repair": False, "error": r.get("error")}
    texts = [r.get("text") or ""]
    answers = [runmod.parse(texts[0])]
    why = problem(answers[0], allowed)
    repair = False
    if why:
        r2 = ask(MODEL, runmod.repair_prompt(q["prompt"], texts[0], why), images, tag + "#repair", log)
        repair = True
        calls.append(runmod._call_rec(r2))
        if r2.get("ok"):
            texts.append(r2.get("text") or "")
            answers.append(runmod.parse(texts[-1]))
    k = max((i for i, a in enumerate(answers) if runmod.has_corrections(a)), default=None)
    cs = list(answers[k]["corrections"]) if k is not None else []
    keep = [c for c in cs if all(c.get(f) is None or c.get(f) in allowed for f in ("head", "beside"))]
    return {"ok": True, "text": texts[k if k is not None else -1], "corrections": keep, "dropped": [c for c in cs if c not in keep],
            "calls": calls, "repair": repair, "parsed": k is not None}


# ------------------------------------------------------------------------------------------------ merging


def correction_key(c: dict):
    """What a correction is about: its head; an `add`, the head it is beside, where and the staff."""
    if c.get("op") == "add":
        return ("add", c.get("beside"), c.get("where"), c.get("staff"))
    return ("head", c.get("head"))


def merge(*lists: list[dict]) -> list[dict]:
    """The corrections of the lists in order; a correction on a head (or an add beside a head) already corrected is dropped."""
    seen, out = set(), []
    for lst in lists:
        for c in lst:
            k = correction_key(c)
            if k not in seen:
                seen.add(k)
                out.append(c)
    return out


# ------------------------------------------------------------------------------------------------ a crop and a set


def answer_file(root: Path, set_: str, run: str, crop: str) -> Path:
    return runmod.answer_path(root, set_, run.split("-")[0], run.split("-", 1)[1], crop)


def _write(path: Path, rec: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rec, ensure_ascii=False, indent=1) + "\n")


def crop_doubts(set_: str, crop: str, ask, root: Path, log: Path, template: str | None = None) -> dict | None:
    """Ask every sure doubt of a crop. -> the sonnetdoubt record, or None when a call failed (the crop is then left not done)."""
    d = root / "inputs" / set_ / VARIANT / crop
    ann_text = (d / "proposed.ann").read_text()
    prompt = (d / "prompt.txt").read_text()
    images = json.loads((d / "images.json").read_text())
    ids = json.loads((d / "ids.json").read_text())
    items, calls, texts, corrections = [], [], [], []
    for i, dbt in enumerate(sure_doubts(ann_text)):
        q = build_question(dbt, prompt, images, ids, template)
        item = {"doubt": dbt, "images": [], "prompt": None, "text": "", "corrections": []}
        if q is None:
            item["skipped"] = "the doubt names no head of the listing"
            items.append(item)
            continue
        p = root / "doubt" / set_ / crop / f"{i}.txt"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(q["prompt"])
        res = ask_doubt(ask, q, f"doubt/{set_}/{crop}/{i}", log)
        calls += res["calls"]
        if not res["ok"]:
            return None
        item.update(images=q["images"], prompt=str(p), text=res["text"], corrections=res["corrections"], named=q["named"], repair=res["repair"],
                    parsed=res["parsed"])
        if res["dropped"]:
            item["dropped"] = res["dropped"]
        items.append(item)
        texts.append(res["text"])
        corrections = merge(corrections, res["corrections"])
    ans = {"corrections": corrections}
    return {"crop": crop, "model": MODEL + "doubt", "variant": VARIANT, "text": json.dumps(ans, ensure_ascii=False), "answer": ans, "calls": calls,
            "repair": any(it.get("repair") for it in items), "doubts": items}


def plus_record(doubt_rec: dict, full_rec: dict) -> dict:
    full = (full_rec.get("answer") or {}).get("corrections") if isinstance(full_rec.get("answer"), dict) else None
    ans = {"corrections": merge(list(full or []), doubt_rec["answer"]["corrections"])}
    return {"crop": doubt_rec["crop"], "model": MODEL + "plus", "variant": VARIANT, "text": json.dumps(ans, ensure_ascii=False), "answer": ans,
            "calls": list(full_rec.get("calls") or []) + list(doubt_rec["calls"]), "repair": bool(full_rec.get("repair")) or doubt_rec["repair"],
            "doubts": doubt_rec["doubts"]}


def one_crop(set_: str, crop: str, ask, root: Path, log: Path, template: str | None = None) -> dict:
    """Do a crop (both outputs). -> {crop, done (skipped), failed, record, plus}."""
    pd, pp = answer_file(root, set_, RUN_DOUBT, crop), answer_file(root, set_, RUN_PLUS, crop)
    full_path = answer_file(root, set_, RUN_FULL, crop)
    done = runmod.is_answered(pd)
    if done and (runmod.is_answered(pp) or not full_path.is_file()):
        return {"crop": crop, "done": True, "failed": False, "record": json.loads(pd.read_text()), "plus": None}
    if done:
        rec = json.loads(pd.read_text())
    else:
        rec = crop_doubts(set_, crop, ask, root, log, template)
        if rec is None:
            return {"crop": crop, "done": False, "failed": True, "record": None, "plus": None}
        _write(pd, rec)
    plus = None
    if full_path.is_file():
        plus = plus_record(rec, json.loads(full_path.read_text()))
        _write(pp, plus)
    return {"crop": crop, "done": False, "failed": False, "record": rec, "plus": plus}


def crops_of(root: Path, set_: str) -> list[str]:
    return sorted(p.name for p in (root / "inputs" / set_ / VARIANT).iterdir() if (p / "prompt.txt").is_file())


def run_set(set_: str, jobs: int = runmod.MAX_PARALLEL, ask=runmod.ask, root: Path = ROOT, say=print, crops: list[str] | None = None) -> dict:
    log = root / "calls.jsonl"
    names = crops if crops is not None else crops_of(root, set_)
    t0 = time.time()
    lock = threading.Lock()

    def one(crop: str):
        r = one_crop(set_, crop, ask, root, log)
        with lock:
            if r["done"]:
                say(f"{crop}\tdone before")
            elif r["failed"]:
                say(f"{crop}\tNOT WRITTEN (a call failed: rerun)")
            else:
                its = r["record"]["doubts"]
                if not its:
                    say(f"{crop}\tno sure doubt with a column")
                for it in its:
                    dd = it["doubt"]
                    what = ", ".join(f"{c.get('op')} {c.get('head') or c.get('beside')}" + (f" -> {c['to']}" if c.get("to") else "") for c in it["corrections"])
                    say(f"{crop}\t{dd['kind']} col {dd['column']} {dd['pentagrama']}"
                        + (f"\tSKIPPED ({it['skipped']})" if it.get("skipped") else f"\t{len(it['corrections'])} corrections" + (f": {what}" if what else "")
                           + ("\t(repair)" if it.get("repair") else "")))
        return r

    with ThreadPoolExecutor(max(1, min(jobs, runmod.MAX_PARALLEL))) as ex:
        results = list(ex.map(one, names))
    asked = [it for r in results if r["record"] and not r["done"] for it in r["record"]["doubts"] if not it.get("skipped")]
    out = {"crops": len(names), "skipped": sum(r["done"] for r in results), "failed": sum(r["failed"] for r in results), "doubts_asked": len(asked),
           "corrections": sum(len(it["corrections"]) for it in asked), "repairs": sum(1 for it in asked if it.get("repair")),
           "calls": sum(len(r["record"]["calls"]) for r in results if r["record"] and not r["done"]),
           "by_kind": {}, "wall": round(time.time() - t0, 1)}
    for it in asked:
        k = it["doubt"]["kind"]
        out["by_kind"][k] = out["by_kind"].get(k, 0) + 1
    say(f"TOTAL {set_}: crops {out['crops']} (done before {out['skipped']}, failed {out['failed']}); doubts asked {out['doubts_asked']}; "
        f"calls {out['calls']}; repairs {out['repairs']}; corrections {out['corrections']}; wall {out['wall']}s; by kind {json.dumps(out['by_kind'])}")
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--set", required=True, dest="set_name")
    ap.add_argument("--jobs", type=int, default=runmod.MAX_PARALLEL, help="parallel calls, capped at 3")
    ap.add_argument("--root", default=str(ROOT))
    a = ap.parse_args(argv)
    run_set(a.set_name, a.jobs, root=Path(a.root))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
