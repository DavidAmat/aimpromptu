"""The gate G6 page (3B.4.11, texts in Spanish), served by the G4 server on port 8104 (``runs/g6-final/g4/index.html``): the readings of round 2 on gval and pdev under the original, the user's G5 crops first.

    cd aitu-backend && PYTHONPATH=ocr:src CUDA_VISIBLE_DEVICES= OMP_NUM_THREADS=4 taskset -c 24-29 .venv/bin/python -m lab.granular.final5.page [--attribute] [--no-build]

Readings: the budget run a pasajes val run would make (``final5/<set>/scene7/budget/ncalls<=50/``: scene-7 reader, the stored checker answers only on the crops of the <=50-call choice, both guards, same-head); a crop
that folder lacks falls back to ``final5/<set>/scene7/nochecker/`` (counted). Boxes (``.boxes.json``) come from the stage whose ``.ann`` equals the crop's reading. A crop in both sets once (gval's reading).
Drawn with ``drawing.CLEF_PLACE = True`` (clef changes at their printed place), ``layout`` and ``original_above`` (``full.g4.build``). Order: the crops the user marked on ``g5-final`` (in the order of the marks), then
errors first as g4 does. Tags (``crop_tags``, stored readings only; the truths of gval / pdev, tuning sets, only for ``mejor`` / ``peor``): ``comentado en G5``; where the reading differs from the G5 one
(``final4/<set>/final``) the step of round 2 that changed it, from the trials of ``attribution`` (each scene-7 step alone and the chain without it, on the changed crops only, scene-6 scenes in, CPU) or the subgrupos
guard (``stages.json``: a correction the guard refused), ``corregido por la IA`` (the checker changed the reading), else ``otro cambio``; ``mejor que G5`` / ``peor que G5`` by critical rows; the set.
Data: ``/mnt/ssd2/aimpromptu/ocr/granular/final5/g6-readings/``, ``g6-tags.json``, ``<set>/scene7/attrib/<trial>/``. No LLM call, no pval, no gtest.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

from .. import final4
from ..final4 import tags as TG4
from . import OUT, SETS, crops_of, run_dir

RUNS = Path("/mnt/ssd2/aimpromptu/ocr/runs")
NAME = "g6-final"
TITLE = "G6: el OCR nuevo después de la ronda 2, en pasajes de granular val y de pasajes dev"
REVIEWS = Path("/mnt/ssd2/aimpromptu/ocr/granular/full/g4-reviews.jsonl")
SCENE6 = Path("/mnt/ssd2/aimpromptu/ocr/granular/scene6")
SCENE7 = Path("/mnt/ssd2/aimpromptu/ocr/granular/scene7")
BUDGET = "ncalls<=50"
G5_PAGE = "g5-final"
STEPS = ("subgrupos", "adornozoom", "heads", "ornament")
STEP_TAG = {"subgrupos": "subgrupos", "adornozoom": "zoom", "heads": "acordes", "ornament": "ornamentos"}
INTRO = ("Qué mirar: arriba el pasaje original y debajo el dibujo de la lectura, a la misma escala (rojo = error crítico, naranja = menor; solo importa el rojo). "
         "Primero van los pasajes que comentaste en G5, luego los que tienen errores; los botones filtran por lo que cambió respecto a G5. Marca «mal» lo que siga mal.")
LABELS = [("comentado", "comentado en G5"), ("subgrupos", "subgrupos"), ("zoom", "notas de adorno con zoom"), ("acordes", "acordes y segundas"), ("ornamentos", "alteraciones de ornamentos"),
          ("ia", "corregido por la IA"), ("otro", "otro cambio"), ("mejor", "mejor que G5"), ("peor", "peor que G5"), ("gval", "granular val"), ("pdev", "pasajes dev")]


# ---- the readings -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------

def _read(p: Path) -> str | None:
    return p.read_text() if p.is_file() else None


def budget_dir(set_name: str) -> Path:
    return run_dir(set_name, "scene7") / "budget" / BUDGET


def reading_sources(set_name: str) -> dict[str, tuple[str, Path]]:
    """``{crop: (stage, .ann path)}``: the budget folder's reading, or ``nochecker`` for a crop the folder lacks"""
    b, n = budget_dir(set_name), run_dir(set_name, "scene7") / "nochecker"
    return {c: (("budget", b / f"{c}.ann") if (b / f"{c}.ann").is_file() else ("nochecker", n / f"{c}.ann")) for c in crops_of(set_name)}


def boxes_for(set_name: str, crop: str, text: str) -> Path | None:
    """the ``.boxes.json`` of the stage of ``scene7`` whose ``.ann`` equals ``text`` (final first: the boxes of a checker correction are remade there), else None"""
    for stage in ("final", "nochecker", "reader"):
        d = run_dir(set_name, "scene7") / stage
        if _read(d / f"{crop}.ann") == text and (d / f"{crop}.boxes.json").is_file():
            return d / f"{crop}.boxes.json"
    return None


def merged_readings() -> tuple[Path, dict]:
    """``final5/g6-readings/``: the readings of both sets (a crop of both sets: gval's); -> (folder, {"owner", "fallback", "no_boxes", "both_sets", "both_sets_readings_differ"})"""
    dst = OUT / "g6-readings"
    if dst.exists():
        shutil.rmtree(dst)
    dst.mkdir(parents=True)
    owner: dict[str, str] = {}
    fallback, no_boxes, differ = [], [], []
    for s in SETS:
        for c, (stage, p) in reading_sources(s).items():
            text = _read(p)
            if text is None:
                raise FileNotFoundError(f"no reading for {c} in {s}: {p}")
            if c in owner:
                if text != (dst / f"{c}.ann").read_text():
                    differ.append(c)
                continue
            owner[c] = s
            if stage != "budget":
                fallback.append(c)
            (dst / f"{c}.ann").write_text(text)
            bx = boxes_for(s, c, text)
            if bx is None:
                no_boxes.append(c)
            else:
                shutil.copyfile(bx, dst / f"{c}.boxes.json")
    return dst, {"owner": owner, "fallback": fallback, "no_boxes": no_boxes, "both_sets": sorted(set(crops_of("gval")) & set(crops_of("pdev"))), "both_sets_readings_differ": differ}


# ---- the user's marks of G5 ------------------------------------------------------------------------------------------------------------------------------------------------------------------------

def marked_crops(path: Path = REVIEWS, page: str = G5_PAGE) -> list[str]:
    """the crops the user marked or commented on ``page``, in the order of their first record"""
    out: list[str] = []
    for line in path.read_text().splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        if r.get("page") == page and r.get("crop") not in out and (r.get("verdict") or r.get("comment")):
            out.append(r["crop"])
    return out


def order_items(items: list[dict], marked: list[str]) -> list[dict]:
    """the marked crops first (in the order of the marks), then the others as g4 sorts them (critical rows, minor rows, id); ``items`` come from g4.build in that order already"""
    by_id = {d["id"]: d for d in items}
    first = [by_id[c] for c in marked if c in by_id]
    rest = sorted((d for d in items if d["id"] not in set(marked)), key=lambda d: (-d["critical"], -d["minor"], d["id"]))
    return first + rest


# ---- attribution of the changes to the steps of round 2 ---------------------------------------------------------------------------------------------------------------------

def attrib_dir(set_name: str, trial: str) -> Path:
    return run_dir(set_name, "scene7") / "attrib" / trial


def changed_by_reader(set_name: str) -> list[str]:
    """the crops whose scene-7 reading differs from scene-6's (before any checker)"""
    return [c for c in crops_of(set_name) if _read(SCENE6 / set_name / "reader" / f"{c}.ann") != _read(SCENE7 / set_name / "reader" / f"{c}.ann")]


def attribution_trials(set_name: str, again: bool = False, workers: int = 1) -> dict:
    """each scene-7 step alone (``alone-<step>``) and the chain without it (``without-<step>``), run from the scene-6 scenes on the lineas of the crops that changed only (CPU); -> {trial: n crops}"""
    from ..base4 import SCENE_SPLIT
    from ..base4 import posthoc as PH
    from ..base4 import read as BR
    from ..scene7 import chain

    crops = changed_by_reader(set_name)
    sp = SCENE_SPLIT[set_name]
    idx = json.loads((SCENE6 / set_name / "scenes" / f"index-{sp}.json").read_text())["crops"]
    lineas = {idx[c]["linea"] for c in crops}
    chain.configure(device="cpu")
    done = {}
    for kind in ("alone", "without"):
        for step in STEPS:
            steps = [step] if kind == "alone" else [s for s in STEPS if s != step]
            d = attrib_dir(set_name, f"{kind}-{step}")
            if (d / "reader").is_dir() and not again and all((d / "reader" / f"{c}.ann").is_file() for c in crops):
                done[f"{kind}-{step}"] = len(crops)
                continue
            if d.exists():
                shutil.rmtree(d)
            PH.apply_step(set_name, lambda s, i, st=steps: chain.apply(s, i, steps=st), d / "scenes", src=SCENE6 / set_name / "scenes", only=lineas)
            BR.read_set(set_name, d / "scenes", d / "reader", crops=crops, workers=workers)
            done[f"{kind}-{step}"] = len(crops)
    return done


def step_changes(set_name: str, crop: str) -> list[str]:
    """the steps (``STEPS``) that change ``crop`` against scene-6 when alone, or whose removal from the chain changes the scene-7 reading; [] when the reading did not change or no trial says"""
    r6, r7 = _read(SCENE6 / set_name / "reader" / f"{crop}.ann"), _read(SCENE7 / set_name / "reader" / f"{crop}.ann")
    if r6 == r7:
        return []
    out = []
    for step in STEPS:
        alone, without = _read(attrib_dir(set_name, f"alone-{step}") / "reader" / f"{crop}.ann"), _read(attrib_dir(set_name, f"without-{step}") / "reader" / f"{crop}.ann")
        if (alone is not None and alone != r6) or (without is not None and without != r7):
            out.append(step)
    return out


# ---- tags ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------

def crop_tags(*, g5: str | None, g6: str | None, nochecker: str | None, steps: list[str], sub_refused: bool, scene_changed: bool, marked: bool, set_names: list[str], crit5: int | None = None, crit6: int | None = None) -> list[str]:
    """the keys of ``LABELS`` of one crop, from stored data: ``g5`` / ``g6`` the readings of G5 and G6, ``nochecker`` the scene-7 reading before the checker, ``steps`` the steps that changed the scene-7 reading,
    ``sub_refused`` a checker correction of the crop that the subgrupos guard refuses, ``scene_changed`` scene-7's reading differs from scene-6's. A change tag only when g6 differs from g5."""
    keys = ["comentado"] if marked else []
    if g6 != g5:
        ch: list[str] = [STEP_TAG[s] for s in STEPS if s in steps]
        if sub_refused and "subgrupos" not in ch:
            ch.insert(0, "subgrupos")
        if g6 != nochecker:
            ch.append("ia")
        keys += ch or ["otro"]
        if crit5 is not None and crit6 is not None:
            if crit6 < crit5:
                keys.append("mejor")
            elif crit6 > crit5:
                keys.append("peor")
    keys += set_names
    return keys


def tag_file(owner: dict[str, str], marked: list[str]) -> tuple[dict, dict]:
    """-> (the tags file of ``g4.build``, details per crop for the report: why each tag)"""
    crit5 = {s: TG4.critical_per_crop(s, final4.set_dir(s) / "final") for s in SETS}
    crit6 = {s: TG4.critical_per_crop(s, budget_dir(s)) for s in SETS}
    stages = {s: json.loads((run_dir(s, "scene7") / "stages.json").read_text())["per_crop"] for s in SETS}
    crops: dict[str, list[str]] = {}
    why: dict[str, dict] = {}
    both = set(crops_of("gval")) & set(crops_of("pdev"))
    for c, s in owner.items():
        g5 = _read(final4.set_dir(s) / "final" / f"{c}.ann")
        g6 = _read(budget_dir(s) / f"{c}.ann")
        steps = step_changes(s, c)
        sub = any(x.get("sub_refused") for x in stages[s][c]["corrections"])
        names = [s] + (["pdev"] if c in both else [])
        crops[c] = crop_tags(g5=g5, g6=g6, nochecker=_read(run_dir(s, "scene7") / "nochecker" / f"{c}.ann"), steps=steps, sub_refused=sub, scene_changed=bool(steps), marked=c in marked,
                             set_names=names, crit5=crit5[s][c], crit6=crit6[s][c])
        why[c] = {"set": s, "steps": steps, "sub_refused": sub, "crit5": crit5[s][c], "crit6": crit6[s][c], "differs": g5 != g6}
    labels = [[k, v] for k, v in LABELS if any(k in ks for ks in crops.values())]
    return {"intro": INTRO, "labels": labels, "crops": crops}, why


# ---- the page ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------

def _reorder(out: Path, marked: list[str]) -> None:
    """``g4.build`` sorts errors first; put the marked crops in front of them in ``data.json`` and in the data blob of ``index.html``"""
    dj = out / "data.json"
    old_blob = dj.read_text(encoding="utf-8").rstrip("\n")
    data = json.loads(old_blob)
    data["crops"] = order_items(data["crops"], marked)
    new_blob = json.dumps(data, ensure_ascii=False)
    html_p = out / "index.html"
    page = html_p.read_text(encoding="utf-8")
    old_esc = old_blob.replace("</", "<\\/")
    if page.count(old_esc) != 1:
        raise RuntimeError("the data blob of index.html was not found once: not reordered")
    html_p.write_text(page.replace(old_esc, new_blob.replace("</", "<\\/")), encoding="utf-8")
    dj.write_text(new_blob + "\n", encoding="utf-8")


def build(name: str = NAME) -> dict:
    from aitu_ocr import drawing

    from ..full import g4

    readings, info = merged_readings()
    marked = [c for c in marked_crops() if c in info["owner"]]
    tags, why = tag_file(info["owner"], marked)
    (OUT / "g6-tags.json").write_text(json.dumps({"tags": tags, "why": why, "marked": marked}, ensure_ascii=False, indent=1))
    drawing.CLEF_PLACE = True
    out = RUNS / name / "g4"
    d = g4.build(readings, out, TITLE, sorted(info["owner"]), layout=True, original_above=True, tags=tags)
    _reorder(out, marked)
    d["info"] = {k: v for k, v in info.items() if k != "owner"} | {"marked": marked, "crops": len(info["owner"])}
    d["tag_counts"] = {k: sum(1 for ks in tags["crops"].values() if k in ks) for k, _ in tags["labels"]}
    d["out"] = str(out)
    return d


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--attribute", action="store_true", help="run the attribution trials again (default: the ones missing)")
    ap.add_argument("--no-build", action="store_true", help="only the attribution trials")
    a = ap.parse_args(argv)
    for s in SETS:  # the trials that exist are kept (--attribute: run again)
        print(s, attribution_trials(s, again=a.attribute))
    if not a.no_build:
        d = build()
        print(json.dumps({"numbers": d["numbers"], "counts": d["counts"], "tags": d["tag_counts"], "info": {k: (len(v) if isinstance(v, list) and k != "marked" else v) for k, v in d["info"].items()}, "warnings": len(d["warnings"]), "out": d["out"]}, ensure_ascii=False))
        for w in d["warnings"][:20]:
            print("warning:", w, file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
