"""Step 6 of the final run: the gate G5 pages (texts in Spanish), served by the G4 server on port 8104 (``runs/<name>/g4/index.html``).

    cd aitu-backend && PYTHONPATH=ocr:src taskset -c 20-27 .venv/bin/python -m lab.granular.final4.page [--final | --crops]

``--final``  ``runs/g5-final/g4/``: the crops of gval and pdev (a crop in both sets once, with gval's reading), the final readings drawn with ``full.g4 --layout --original-above`` (the original above, the new drawing below at the
             same scale), errors first, a filter and a chip for each kind of fault where the crop changed against base4 (``tags.py``), the set of each crop. The readings folder is ``final4/g5-readings/``.
``--crops``  ``runs/g5-crops/g4/``: the crops of ``fix.crops.filter.bad_crops()`` with the cut edge marked (``fix.crops.page.mark``), titled "Crops mal cortados: el borde corta un pentagrama".
"""

from __future__ import annotations

import argparse
import csv
import html
import json
import re
import shutil
import sys
from pathlib import Path

import cv2

from ..fix.crops import filter as CF
from ..fix.crops import flag as CFL
from ..fix.crops import page as CP
from ..full import g4
from . import OUT, SETS, crops_of, set_dir
from . import tags as TG

RUNS = Path("/mnt/ssd2/aimpromptu/ocr/runs")
FINAL_NAME, CROPS_NAME = "g5-final", "g5-crops"
FINAL_TITLE = "G5: el resultado final del OCR nuevo, en pasajes de granular val y de pasajes dev"
INTRO = ("Qué mirar: arriba está el pasaje original y debajo el dibujo de la lectura, a la misma escala y con las notas en su sitio; los pasajes con errores van primero (rojo = crítico, naranja = menor). "
         "Los botones de abajo muestran los pasajes que cambiaron respecto a la versión anterior (base4) por cada tipo de fallo: mira si el cambio es bueno y marca «mal» lo que siga mal.")
FILTER_LABEL = "Filtrar por lo que cambió"


def merged_readings(stage: str = "final") -> tuple[Path, dict]:
    """``final4/g5-readings/``: the readings of the stage of both sets (a crop of both sets: gval's); returns (folder, info)"""
    dst = OUT / "g5-readings"
    if dst.exists():
        shutil.rmtree(dst)
    dst.mkdir(parents=True)
    owner: dict[str, str] = {}
    differ = []
    for s in SETS:
        src = set_dir(s) / stage
        for c in crops_of(s):
            if c in owner:
                if (src / f"{c}.ann").read_text() != (dst / f"{c}.ann").read_text():
                    differ.append(c)
                continue
            owner[c] = s
            for ext in (".ann", ".boxes.json"):
                if (src / f"{c}{ext}").is_file():
                    shutil.copyfile(src / f"{c}{ext}", dst / f"{c}{ext}")
    return dst, {"owner": owner, "both_sets": sorted(c for c in crops_of("pdev") if c in set(crops_of("gval"))), "both_sets_readings_differ": differ}


def tag_file(owner: dict[str, str], stage: str = "final") -> dict:
    per = {s: TG.kinds(s, stage) for s in SETS}
    crops: dict[str, list[str]] = {}
    for c, s in owner.items():
        keys = list(per[s][c])
        both = c in per["gval"] and c in per["pdev"]
        if both:  # in both sets: the kinds of either, and both set tags
            keys += [k for k in per["pdev"][c] if k not in keys]
        keys += [t for t in SETS if t == s or (both and t in per and c in per[t])]
        crops[c] = keys
    return {"intro": INTRO, "labels": [[k, v] for k, v in TG.LABELS if any(k in ks for ks in crops.values())], "crops": crops}


def build_final(stage: str = "final", name: str = FINAL_NAME) -> dict:
    readings, info = merged_readings(stage)
    tags = tag_file(info["owner"], stage)
    (OUT / "g5-tags.json").write_text(json.dumps(tags, ensure_ascii=False, indent=1))
    out = RUNS / name / "g4"
    ids = sorted(info["owner"])
    d = g4.build(readings, out, FINAL_TITLE, ids, layout=True, original_above=True, tags=tags)
    d["info"] = {k: v for k, v in info.items() if k != "owner"}
    d["tag_counts"] = {k: sum(1 for ks in tags["crops"].values() if k in ks) for k, _ in tags["labels"]}
    return d


def build_crops(name: str = CROPS_NAME) -> dict:
    out = RUNS / name / "g4"
    for sub in ("b", "l"):
        (out / sub).mkdir(parents=True, exist_ok=True)
    raw = json.loads((CFL.DATA / "flags.json").read_text())
    bad = sorted(CF.bad_crops())
    rows = {(r["crop"], r["what"]): r for r in csv.DictReader(open(CFL.CSV)) if r["crop"] in bad}
    cards = []
    for (cid, what), r in sorted(rows.items()):
        if what not in CF.DEFAULT_KINDS:
            continue
        flags = [f for f in raw[cid]["flags"] if f["kind"] == what]
        im = cv2.imread(str(CFL.CROPS / f"{cid}.png"))
        cv2.imwrite(str(out / "b" / f"{cid}.png"), CP.mark(im, [f["box"] for f in flags], r["edge"]))
        lin = CFL.CROPS / f"{cid}.linea.png"
        if lin.is_file():
            shutil.copyfile(lin, out / "l" / lin.name)
        cards.append({"crop": cid, "split": r["split"], "what": what, "edge": r["edge"], "confidence": r["confidence"], "note": flags[0].get("note", ""), "linea": lin.is_file()})
    title = "Crops mal cortados: el borde corta un pentagrama"
    edge_es = {"top": "arriba", "bottom": "abajo"}
    conf_es = {"high": "alta", "medium": "media", "low": "baja"}
    split_es = {"val": "pasajes val", "dev": "pasajes dev", "train": "pasajes train", "test": "pasajes test"}

    def note_es(n: str) -> str:
        m = re.match(r"(\d+) of 5 lines inside, (\d+) spaces long", n)
        return f"{m.group(1)} de 5 líneas dentro, {m.group(2)} espacios de largo" if m else n
    page = [f"<!doctype html><html lang=es><meta charset=utf-8><meta name=viewport content='width=device-width, initial-scale=1'><title>{html.escape(title)}</title>",
            "<style>body{font:14px system-ui,sans-serif;margin:0;background:#f3f3f3;color:#111}header{padding:14px 20px;background:#fff;border-bottom:1px solid #ccc}h1{font-size:20px;margin:0 0 6px}"
            "p{margin:4px 0;max-width:1200px}.g{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;padding:14px 20px}.c{background:#fff;border:1px solid #ccc;border-radius:4px;padding:6px}"
            ".f{height:420px;display:flex;align-items:center;justify-content:center;background:#fafafa}.f a{display:flex;align-items:center;justify-content:center;width:100%;height:100%}.f img{max-width:100%;max-height:100%;object-fit:contain}.t{padding:6px 2px 0;font-weight:600}small{color:#555;font-weight:400}"
            "a{color:#06c}.red{color:#d00}</style>",
            f"<header><h1>{html.escape(title)}</h1>"
            f"<p>Qué mirar: en cada pasaje, la barra <span class=red>roja</span> está en el borde donde el recorte corta un pentagrama (el recuadro naranja marca las líneas del pentagrama cortado). "
            f"Son {len(cards)} pasajes que se quitan de las medidas; haz clic para verlos grandes.</p></header><div class=g>"]
    for c in cards:
        extra = f" &middot; <a href='l/{html.escape(c['crop'])}.linea.png' target=_blank>la línea entera</a>" if c["linea"] else ""
        page.append(f"<div class=c><div class=f><a href='b/{html.escape(c['crop'])}.png' target=_blank><img loading=lazy src='b/{html.escape(c['crop'])}.png' alt=''></a></div>"
                    f"<div class=t>{html.escape(c['crop'])}</div><small>borde de {edge_es.get(c['edge'], c['edge'])}: {html.escape(note_es(c['note']))} &middot; {html.escape(split_es.get(c['split'], c['split']))} &middot; confianza {conf_es.get(c['confidence'], c['confidence'])}{extra}</small></div>")
    page.append("</div></html>")
    (out / "index.html").write_text("\n".join(page), encoding="utf-8")
    (out / "data.json").write_text(json.dumps({"title": title, "crops": cards}, ensure_ascii=False) + "\n")
    return {"cards": len(cards), "crops": [c["crop"] for c in cards], "out": str(out)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--final", action="store_true")
    ap.add_argument("--crops", action="store_true")
    a = ap.parse_args(argv)
    if a.final:
        d = build_final()
        print(json.dumps({"numbers": d["numbers"], "counts": d["counts"], "tags": d["tag_counts"], "info": d["info"], "warnings": len(d["warnings"])}, ensure_ascii=False))
        for w in d["warnings"][:20]:
            print("warning:", w, file=sys.stderr)
    if a.crops:
        print(json.dumps(build_crops(), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
