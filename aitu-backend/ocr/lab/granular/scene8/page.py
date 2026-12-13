"""The gate G7 page (3B.4.15, texts in Spanish), served by the G4 server on port 8104 (``runs/g7-final/g4/index.html``): the readings of round 3 (scene-8, reader only, no checker) on gval and pdev under the original.

    cd aitu-backend && PYTHONPATH=ocr:src CUDA_VISIBLE_DEVICES= OMP_NUM_THREADS=4 taskset -c 24-29 .venv/bin/python -m lab.granular.scene8.page

Readings: ``scene8/<set>/final/reader/`` (``.ann`` + ``.boxes.json``); a crop in both sets once (gval's reading). Drawn with ``drawing.CLEF_PLACE = True``, ``layout`` and ``original_above`` (``full.g4.build``).
Order (``order_items``): the crops that changed against scene-7 (worse first, then better, then other changes), then the other crops with errors (critical, minor rows, id as g4 does), then the rest.
Tags (``crop_tags``, stored readings only; the truths of gval / pdev, tuning sets, only for ``mejor`` / ``peor``): for a crop whose scene-8 reading differs from scene-7's, each family whose reading alone
(``fix/figuras/final``, ``fix/frame/trials/<set>/frame-1``, ``fix/signs/trials/<set>/all``) differs from scene-7's (none: ``otro``); ``mejor`` / ``peor`` by critical rows against scene-7; ``dudosa`` (the truths that write the dot
of an ignored stem, format 4.1, and the editorial flat in brackets); the set. No LLM call, no pval, no gtest.
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

from ..final4 import tags as TG4
from ..final5 import OUT as OUT5
from ..final5 import SETS, crops_of

GRANULAR = Path("/mnt/ssd2/aimpromptu/ocr/granular")
RUNS = Path("/mnt/ssd2/aimpromptu/ocr/runs")
NAME = "g7-final"
OUT = GRANULAR / "scene8" / "g7"
TITLE = "G7: el OCR nuevo después de la ronda 3, en pasajes de granular val y de pasajes dev"
INTRO = ("Qué mirar: arriba el pasaje original y debajo el dibujo de la lectura, a la misma escala (rojo = error crítico, naranja = menor; solo importa el rojo). "
         "Primero van los pasajes que cambiaron en esta ronda (los peores, luego los mejores), después los que tienen errores; los botones filtran por lo que cambió. "
         "Estas lecturas son sin el revisor de IA. Marca «mal» lo que siga mal.")
#: the families of round 3: tag key -> the folder of its reading alone (``{set}`` filled in), against scene-7's reader
FAMILIES = {"figuras": "fix/figuras/final/{set}/reader", "marco": "fix/frame/trials/{set}/frame-1/reader", "signos": "fix/signs/trials/{set}/all/reader"}
LABELS = [("figuras", "figuras"), ("marco", "cabezas y marco"), ("signos", "puntillos y alteraciones"), ("otro", "otro cambio"), ("mejor", "mejor que antes"), ("peor", "peor que antes"),
          ("dudosa", "verdad dudosa"), ("gval", "granular val"), ("pdev", "pasajes dev")]
#: truths that write the dot of an ignored stem (format 4.1 says it is not written), and an editorial flat in brackets above the note: the truth is doubtful
DOUBTFUL = ("beethoven__sonatas_32__p0216__l9__c1", "beethoven__sonatas_32__p0218__l2__c3", "chopin__archive__piano_concerto_1__p0011__l1__c3", "mozart__klavierstucke__p0028__l5__c4")


def reader_dir(set_name: str, stage: str = "final") -> Path:
    return GRANULAR / "scene8" / set_name / stage / "reader"


def scene7_dir(set_name: str) -> Path:
    return GRANULAR / "scene7" / set_name / "reader"


def family_dir(set_name: str, fam: str) -> Path:
    return GRANULAR / FAMILIES[fam].format(set=set_name)


def _read(p: Path) -> str | None:
    return p.read_text() if p.is_file() else None


def families_changed(set_name: str, crop: str, s7: str | None = None) -> list[str]:
    """the families whose reading alone differs from scene-7's for ``crop``, in the order of ``FAMILIES``"""
    s7 = _read(scene7_dir(set_name) / f"{crop}.ann") if s7 is None else s7
    return [f for f in FAMILIES if _read(family_dir(set_name, f) / f"{crop}.ann") not in (None, s7)]


# ---- the readings ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------

def merged_readings() -> tuple[Path, dict]:
    """``scene8/g7/readings/``: the scene-8 readings of both sets (a crop of both sets: gval's); -> (folder, {"owner", "no_boxes", "both_sets", "both_sets_readings_differ"})"""
    dst = OUT / "readings"
    if dst.exists():
        shutil.rmtree(dst)
    dst.mkdir(parents=True)
    owner: dict[str, str] = {}
    no_boxes, differ = [], []
    for s in SETS:
        src = reader_dir(s)
        for c in crops_of(s):
            text = _read(src / f"{c}.ann")
            if text is None:
                raise FileNotFoundError(f"no scene-8 reading for {c} in {s}")
            if c in owner:
                if text != (dst / f"{c}.ann").read_text():
                    differ.append(c)
                continue
            owner[c] = s
            (dst / f"{c}.ann").write_text(text)
            if (src / f"{c}.boxes.json").is_file():
                shutil.copyfile(src / f"{c}.boxes.json", dst / f"{c}.boxes.json")
            else:
                no_boxes.append(c)
    return dst, {"owner": owner, "no_boxes": no_boxes, "both_sets": sorted(set(crops_of("gval")) & set(crops_of("pdev"))), "both_sets_readings_differ": differ}


# ---- tags and order ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------

def crop_tags(*, changed: bool, fams: list[str], crit7: int | None, crit8: int | None, doubtful: bool, set_names: list[str]) -> list[str]:
    """the keys of ``LABELS`` of one crop: a family tag per family in ``fams`` (``otro`` when the reading changed and no family alone did), ``mejor`` / ``peor`` by critical rows, ``dudosa``, the sets"""
    keys: list[str] = []
    if changed:
        keys += [f for f in FAMILIES if f in fams] or ["otro"]
        if crit7 is not None and crit8 is not None:
            if crit8 < crit7:
                keys.append("mejor")
            elif crit8 > crit7:
                keys.append("peor")
    if doubtful:
        keys.append("dudosa")
    return keys + set_names


def order_items(items: list[dict], tags: dict[str, list[str]]) -> list[dict]:
    """changed against scene-7 first (``peor``, then ``mejor``, then the other changes), each group by critical rows, minor rows, id; then the others as g4 sorts them (critical, minor, id)"""
    def group(d: dict) -> int:
        ks = tags.get(d["id"], [])
        if "peor" in ks:
            return 0
        if "mejor" in ks:
            return 1
        return 2 if any(k in ks for k in ("figuras", "marco", "signos", "otro")) else 3
    return sorted(items, key=lambda d: (group(d), -d["critical"], -d["minor"], d["id"]))


def tag_file(owner: dict[str, str]) -> tuple[dict, dict]:
    """-> (the tags file of ``g4.build``, details per crop for the report)"""
    crit7 = {s: TG4.critical_per_crop(s, scene7_dir(s)) for s in SETS}
    crit8 = {s: TG4.critical_per_crop(s, reader_dir(s)) for s in SETS}
    both = set(crops_of("gval")) & set(crops_of("pdev"))
    crops: dict[str, list[str]] = {}
    why: dict[str, dict] = {}
    for c, s in owner.items():
        s7, s8 = _read(scene7_dir(s) / f"{c}.ann"), _read(reader_dir(s) / f"{c}.ann")
        fams = families_changed(s, c, s7)
        crops[c] = crop_tags(changed=s7 != s8, fams=fams, crit7=crit7[s][c], crit8=crit8[s][c], doubtful=c in DOUBTFUL, set_names=[s] + (["pdev"] if c in both else []))
        why[c] = {"set": s, "fams": fams, "crit7": crit7[s][c], "crit8": crit8[s][c], "changed": s7 != s8}
    labels = [[k, v] for k, v in LABELS if any(k in ks for ks in crops.values())]
    return {"intro": INTRO, "labels": labels, "crops": crops}, why


# ---- the page ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------

def _reorder(out: Path, tags: dict[str, list[str]]) -> None:
    """``g4.build`` sorts errors first; put the changed crops in front in ``data.json`` and in the data blob of ``index.html``"""
    dj = out / "data.json"
    old_blob = dj.read_text(encoding="utf-8").rstrip("\n")
    data = json.loads(old_blob)
    data["crops"] = order_items(data["crops"], tags)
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

    OUT.mkdir(parents=True, exist_ok=True)
    readings, info = merged_readings()
    tags, why = tag_file(info["owner"])
    (OUT / "g7-tags.json").write_text(json.dumps({"tags": tags, "why": why}, ensure_ascii=False, indent=1))
    drawing.CLEF_PLACE = True
    out = RUNS / name / "g4"
    d = g4.build(readings, out, TITLE, sorted(info["owner"]), layout=True, original_above=True, tags=tags)
    _reorder(out, tags["crops"])
    d["info"] = {k: v for k, v in info.items() if k != "owner"} | {"crops": len(info["owner"])}
    d["tag_counts"] = {k: sum(1 for ks in tags["crops"].values() if k in ks) for k, _ in tags["labels"]}
    d["out"] = str(out)
    return d


def main(argv=None) -> int:
    d = build()
    print(json.dumps({"numbers": d["numbers"], "counts": d["counts"], "tags": d["tag_counts"], "info": {k: (len(v) if isinstance(v, list) else v) for k, v in d["info"].items()}, "warnings": len(d["warnings"]), "out": d["out"]}, ensure_ascii=False))
    for w in d["warnings"][:20]:
        print("warning:", w, file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
