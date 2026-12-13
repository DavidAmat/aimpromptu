"""The stages of a set from any folder of readings and the STORED checker answers (code only, no LLM call).

    cd aitu-backend && PYTHONPATH=ocr:src CUDA_VISIBLE_DEVICES= OMP_NUM_THREADS=4 taskset -c 24-29 .venv/bin/python -m lab.granular.final5.stages --set gval --readings /mnt/ssd2/aimpromptu/ocr/granular/scene6/gval/reader \\
        [--scenes DIR] [--name scene6] [--subgrupos on|off]

Per crop: the stored answer of ``final4`` (``checker/answers/f4-<set>/best-v2`` with its inputs ``checker/inputs/f4-<set>/v2/<crop>/``) is used only when the reading it was asked on equals the new reading
(same text, same head ids in the box file); otherwise the crop is ``stale``: no checker, the reader's reading goes to the same-head fix. Stages written to ``final5/<set>/<name>/<stage>/<crop>.{ann,boxes.json}``:

  reader              the readings given (copied)
  nochecker           reader + same-head fix
  checker             the policy's kinds (default "c": every kind but ``sign``) applied, minus the corrections the place guard refuses (``fix.place.guard``)
  checker+subgrupos   the same minus the figure corrections the subgrupos guard refuses (``fix.subgrupos.guard``)
  final-off / final-on  ``checker`` / ``checker+subgrupos`` then the same-head fix (last)
  final               the one the switch ``--subgrupos`` says (default on)

and ``stages.json``: per crop the stale reason, every correction with its op, effect alone against the truth (fix / break / none / refused: for the tables only, never for a choice), the refusals of each guard.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

from ..checker import boxmap as BX
from ..checker import corrections as corr_mod
from ..checker import score as SC
from ..checker.score import _answer_corrections
from ..checker.sets import ROOT as CHECKER
from ..final4.stages import SceneCache
from ..fix.place.guard import guard as place_guard
from ..fix.subgrupos.guard import guard as sub_guard
from ..full import sets as full_sets
from ..full.final import samehead
from . import OCR_DIR, OPS_C, RUN, SPLIT, INPUTS_NAME, check_set, crops_of, input_name, run_dir

TRUTHS = full_sets.ANN
STAGES = ("reader", "nochecker", "checker", "checker+subgrupos", "final-off", "final-on", "final")


def head_signature(boxes: dict) -> list:
    """the head ids of a box file: (line, part, unit, head, id) of every head, in file order"""
    return [[h.get("line"), h.get("part"), h.get("unit"), h.get("head"), h.get("id")] for h in boxes.get("heads", [])]


def stored(set_name: str, crop: str, checker_root: Path = CHECKER, variant: str = "v2", run: str = RUN) -> dict | None:
    """the stored inputs and answer of a crop of final4: {"proposed", "ids", "boxes", "answer"|None}; None when the crop has no stored inputs"""
    name = INPUTS_NAME[check_set(set_name)]
    d = checker_root / "inputs" / name / variant / crop
    if not (d / "ids.json").is_file():
        return None
    ans = checker_root / "answers" / name / run / f"{crop}.json"
    return {"proposed": (d / "proposed.ann").read_text(), "ids": json.loads((d / "ids.json").read_text()), "boxes": json.loads((d / "boxes.json").read_text()),
            "answer": json.loads(ans.read_text()) if ans.is_file() else None}


def stale_reason(text: str, boxes: dict, st: dict | None) -> str | None:
    """why the stored answer does not hold for this reading: ``no inputs``, ``text`` (the text differs) or ``boxes`` (same text, other head ids); None = it holds. A crop with no stored answer is not stale (``no answer`` is told apart)"""
    if st is None:
        return "no inputs"
    if st["proposed"] != text:
        return "text"
    if head_signature(st["boxes"]) != head_signature(boxes):
        return "boxes"
    return None


def apply_policy(text: str, st: dict, boxes: dict, scene: dict, img, ops=OPS_C, subgrupos: bool = True) -> dict:
    """the corrections of a non-stale crop through the policy: {"all": [dict corrections], "kept": by kind, "place_refused": [i], "sub_refused": [i], "checker": text, "checker+subgrupos": text}
    (indices into ``all``); the texts are the reading with the kept corrections applied (before the same-head fix)"""
    cs = [c for c in (_answer_corrections(st["answer"]) if st["answer"] else []) if isinstance(c, dict)]
    ids, proposed = st["ids"], st["proposed"]
    keep = [i for i, c in enumerate(cs) if c.get("op") in ops]
    place_ref = {i for i in keep if place_guard([cs[i]], ids, boxes, scene, img)[1]}
    k1 = [i for i in keep if i not in place_ref]
    sub_ref: set[int] = set()
    if subgrupos and k1:
        _, refused = sub_guard([cs[i] for i in k1], ids, boxes, scene, img, text=proposed)  # the refused come back as copies with ``why_refused``
        sub_ref = {i for i in k1 if any(_same(cs[i], r_) for r_ in refused)}
    k2 = [i for i in k1 if i not in sub_ref]
    t1 = corr_mod.apply(proposed, ids, [cs[i] for i in k1])[0] if k1 else proposed
    t2 = corr_mod.apply(proposed, ids, [cs[i] for i in k2])[0] if k2 else proposed
    return {"all": cs, "kept_ops": keep, "place_refused": sorted(place_ref), "sub_refused": sorted(sub_ref), "checker": t1, "checker+subgrupos": t2}


def _same(c: dict, r: dict) -> bool:
    return all(r.get(k) == v for k, v in c.items())


def crop_texts(text: str, boxes: dict, st: dict | None, scene: dict, img, ops=OPS_C, subgrupos: bool = True) -> dict:
    """every stage's text of one crop (no truth): ``stale`` (reason or None), ``nochecker``, ``checker``, ``checker+subgrupos``, ``final-off``, ``final-on``, ``plan`` (``apply_policy`` or None)"""
    stale = stale_reason(text, boxes, st)
    nochecker, nfix = samehead(text)
    out = {"stale": stale, "no_answer": stale is None and st["answer"] is None, "nochecker": nochecker, "plan": None, "samehead_fixes": {"nochecker": nfix}}
    if stale is None and st["answer"] is not None:
        plan = apply_policy(text, st, boxes, scene, img, ops, subgrupos)
        out["plan"] = plan
        out["checker"], out["checker+subgrupos"] = plan["checker"], plan["checker+subgrupos"]
    else:
        out["checker"] = out["checker+subgrupos"] = text
    out["final-off"], out["samehead_fixes"]["final-off"] = samehead(out["checker"])
    out["final-on"], out["samehead_fixes"]["final-on"] = samehead(out["checker+subgrupos"])
    return out


def _write(folder: Path, crop: str, text: str, boxes: dict) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{crop}.ann").write_text(text)
    (folder / f"{crop}.boxes.json").write_text(json.dumps(boxes, ensure_ascii=False) + "\n")


def make(set_name: str, readings: Path, scenes: Path, name: str | None = None, subgrupos: bool = True, ops=OPS_C, truths: Path = TRUTHS, checker_root: Path = CHECKER,
         crops: list[str] | None = None, out: Path | None = None, run: str = RUN) -> dict:
    set_name = check_set(set_name)
    readings, scenes = Path(readings), Path(scenes)
    base = Path(out) if out else run_dir(set_name, name or input_name(readings))
    cache = SceneCache(scenes, SPLIT[set_name])
    crops = list(crops if crops is not None else crops_of(set_name))
    res = {"set": set_name, "readings": str(readings), "scenes": str(scenes), "subgrupos_guard": subgrupos, "run": run, "ops": sorted(ops), "crops": len(crops), "stale": {}, "no_answer": [], "no_reading": [],
           "boxes_remade": {s: 0 for s in STAGES[1:]}, "per_crop": {}}
    ocr_cache: dict = {}
    for crop in crops:
        ap, bp = readings / f"{crop}.ann", readings / f"{crop}.boxes.json"
        if not ap.is_file() or not bp.is_file():
            res["no_reading"].append(crop)
            continue
        text, boxes = ap.read_text(), json.loads(bp.read_text())
        st = stored(set_name, crop, checker_root, run=run)
        scene, img = cache.get(crop)
        ct = crop_texts(text, boxes, st, scene, img, ops, subgrupos)
        if ct["stale"]:
            res["stale"][crop] = ct["stale"]
        if ct["no_answer"]:
            res["no_answer"].append(crop)
        rec: dict = {"stale": ct["stale"], "no_answer": ct["no_answer"], "samehead_fixes": ct["samehead_fixes"], "corrections": []}
        if ct["plan"] is not None:
            plan = ct["plan"]
            per = SC.score_crop((truths / f"{crop}.ann").read_text(), st["proposed"], st["ids"], plan["all"])  # the effect of each correction alone (for the tables only)
            for p in per["corrections"]:
                i = p["index"]
                rec["corrections"].append({"correction": p["correction"], "op": p["correction"].get("op"), "effect": p["effect"], "kept_op": i in plan["kept_ops"],
                                           "place_refused": i in plan["place_refused"], "sub_refused": i in plan["sub_refused"]})
        finals = {"final": ct["final-on"] if subgrupos else ct["final-off"]}
        for stage, t in (("reader", text), ("nochecker", ct["nochecker"]), ("checker", ct["checker"]), ("checker+subgrupos", ct["checker+subgrupos"]), ("final-off", ct["final-off"]),
                         ("final-on", ct["final-on"]), ("final", finals["final"])):
            if t == text:
                b = boxes
            else:
                ocr_cache.setdefault(crop, json.loads((OCR_DIR[set_name] / f"{crop}.json").read_text()))
                b = BX.boxmap(t, ocr_cache[crop])
                b["crop"] = crop
                res["boxes_remade"][stage] += 1
            _write(base / stage, crop, t, b)
        rec["changed"] = {s: (ct[s] != text) for s in ("nochecker", "checker", "checker+subgrupos", "final-off", "final-on")}
        res["per_crop"][crop] = rec
        ocr_cache.pop(crop, None)
    base.mkdir(parents=True, exist_ok=True)
    (base / "stages.json").write_text(json.dumps(res, indent=1, ensure_ascii=False))
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--set", required=True, dest="set_name")
    ap.add_argument("--readings", required=True)
    ap.add_argument("--scenes", default=None, help="the scene root of the readings (default: <readings>/../scenes)")
    ap.add_argument("--name", default=None, help="the input name (default: scene6 for .../scene6/<set>/reader)")
    ap.add_argument("--subgrupos", choices=("on", "off"), default="on")
    ap.add_argument("--run", default=RUN, help="the stored answers: best-v2 (full + verify + doubt calls, default) or sonnet-v2 (the full call only)")
    ap.add_argument("--ops", default=",".join(OPS_C), help="the correction kinds kept (policy c: add,figure,place,remove)")
    a = ap.parse_args(argv)
    readings = Path(a.readings)
    scenes = Path(a.scenes) if a.scenes else readings.parent / "scenes"
    r = make(a.set_name, readings, scenes, a.name, a.subgrupos == "on", tuple(x for x in a.ops.split(",") if x), run=a.run)
    print(json.dumps({k: (len(v) if isinstance(v, (list, dict)) else v) for k, v in r.items() if k != "per_crop"}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
