"""The gate G8 page (3B.4.18, texts in Spanish), served by the G4 server on port 8104 (``runs/g8-final/g4/index.html``): the readings of round 4 (scene-9 = scene-8 + the small-notes
chain of 3B.4.16 + the stem-side columns of 3B.4.17, reader only, no checker) on gval and pdev under the original, measured with the G7 rules (no ligadura rows, a hollow head in a grupo
is the grupo figure, a puntillo is minor).

    cd aitu-backend && PYTHONPATH=ocr:src CUDA_VISIBLE_DEVICES= OMP_NUM_THREADS=4 taskset -c 24-29 .venv/bin/python -m lab.granular.scene9.page

Readings: ``round4/scene9/<set>/final/reader/``. Drawn with ``drawing.CLEF_PLACE``, ``layout``, ``original_above`` and the drawing switches of 3B.4.17 (``fix.columns.flags``, drawing part).
Order and tags as G7 (``scene8.page``), against scene-8: a family tag when that family's reading alone differs from scene-8's (``pequenas``: ``fix/small/trials/<set>/final``;
``columnas``: ``fix/columns/trials/<set>/final``), ``mejor`` / ``peor`` by critical rows, ``dudosa``, the set. No LLM call, no pval, no gtest.
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

from ..final4 import tags as TG4
from ..final5 import SETS, crops_of
from ..scene8 import page as P8

GRANULAR = P8.GRANULAR
RUNS = P8.RUNS
NAME = "g8-final"
ROUND4 = GRANULAR / "round4"
OUT = ROUND4 / "g8"
TITLE = "G8: el OCR nuevo después de la ronda 4, en pasajes de granular val y de pasajes dev"
INTRO = ("Qué mirar: arriba el pasaje original y debajo el dibujo de la lectura, a la misma escala. Primero van los pasajes que cambiaron en esta ronda (los peores, luego los mejores); "
         "los botones filtran por lo que cambió. Estas lecturas son sin el revisor de IA. Marca «mal» lo que siga mal.\n"
         "Rojo = error crítico (una nota que falta, sobra o está en otra altura; una alteración, figura, clave o armadura mal; una octava que falta o sobra; una barra de compás que falta, sobra o está en otro sitio). "
         "Naranja = error menor (puntillo, tamaño de nota, nota de adorno, columna, plicas, trémolo, tipo de barra, octava desplazada, número de grupo irregular). "
         "Un grupo con otras barras sale solo en la lista, sin color, porque no cambia ninguna nota. No es error y no se marca: las ligaduras y una blanca dentro de un grupo de corcheas o menos (se escribe rellena).")
FAMILIES = {"pequenas": "fix/small/trials/{set}/final/reader", "columnas": "fix/columns/trials/{set}/final/reader"}
LABELS = [("pequenas", "notas pequeñas"), ("columnas", "alineación"), ("otro", "otro cambio"), ("mejor", "mejor que antes"), ("peor", "peor que antes"),
          ("dudosa", "verdad dudosa"), ("gval", "granular val"), ("pdev", "pasajes dev")]
DOUBTFUL = P8.DOUBTFUL


def reader_dir(set_name: str) -> Path:
    return ROUND4 / "scene9" / set_name / "final" / "reader"


def base_dir(set_name: str) -> Path:
    return P8.reader_dir(set_name)


def _read(p: Path) -> str | None:
    return p.read_text() if p.is_file() else None


def families_changed(set_name: str, crop: str, base: str | None) -> list[str]:
    return [f for f, d in FAMILIES.items() if _read(GRANULAR / d.format(set=set_name) / f"{crop}.ann") not in (None, base)]


def merged_readings() -> tuple[Path, dict]:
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
                raise FileNotFoundError(f"no scene-9 reading for {c} in {s}")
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


def crop_tags(*, changed: bool, fams: list[str], crit_base: int | None, crit_new: int | None, doubtful: bool, set_names: list[str]) -> list[str]:
    keys: list[str] = []
    if changed:
        keys += [f for f in FAMILIES if f in fams] or ["otro"]
        if crit_base is not None and crit_new is not None:
            if crit_new < crit_base:
                keys.append("mejor")
            elif crit_new > crit_base:
                keys.append("peor")
    if doubtful:
        keys.append("dudosa")
    return keys + set_names


def order_items(items: list[dict], tags: dict[str, list[str]]) -> list[dict]:
    def group(d: dict) -> int:
        ks = tags.get(d["id"], [])
        if "peor" in ks:
            return 0
        if "mejor" in ks:
            return 1
        return 2 if any(k in ks for k in (*FAMILIES, "otro")) else 3
    return sorted(items, key=lambda d: (group(d), -d["critical"], -d["minor"], d["id"]))


def tag_file(owner: dict[str, str]) -> tuple[dict, dict]:
    cb = {s: TG4.critical_per_crop(s, base_dir(s)) for s in SETS}
    cn = {s: TG4.critical_per_crop(s, reader_dir(s)) for s in SETS}
    both = set(crops_of("gval")) & set(crops_of("pdev"))
    crops: dict[str, list[str]] = {}
    why: dict[str, dict] = {}
    for c, s in owner.items():
        b, n = _read(base_dir(s) / f"{c}.ann"), _read(reader_dir(s) / f"{c}.ann")
        fams = families_changed(s, c, b)
        crops[c] = crop_tags(changed=b != n, fams=fams, crit_base=cb[s][c], crit_new=cn[s][c], doubtful=c in DOUBTFUL, set_names=[s] + (["pdev"] if c in both else []))
        why[c] = {"set": s, "fams": fams, "crit8": cb[s][c], "crit9": cn[s][c], "changed": b != n}
    labels = [[k, v] for k, v in LABELS if any(k in ks for ks in crops.values())]
    return {"intro": INTRO, "labels": labels, "crops": crops}, why


def _reorder(out: Path, tags: dict[str, list[str]]) -> None:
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

    from ..fix.columns import flags as CF
    from ..full import g4

    OUT.mkdir(parents=True, exist_ok=True)
    readings, info = merged_readings()
    tags, why = tag_file(info["owner"])
    (OUT / "g8-tags.json").write_text(json.dumps({"tags": tags, "why": why}, ensure_ascii=False, indent=1))
    drawing.CLEF_PLACE = True
    CF.set_flags(True, reader=False, drawing=True)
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
