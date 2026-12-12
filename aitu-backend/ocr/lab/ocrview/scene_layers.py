"""3B.3.1.4: the scene layers of the OCR viewer (one layer per new detector, read from the crop scenes of ``lab/granular/scene``).

No detector runs here and nothing is recomputed: the crop scenes (``/mnt/ssd2/aimpromptu/ocr/granular/scene/crops-<split>/<crop>.json``,
in crop pixels, see ``lab/granular/scene/README.md``) are read and each one becomes the draw list of the page. The old build (``build.py``,
which needs the D3L cache and the 07 page cache) is not run again.

    cd aitu-backend && PYTHONPATH=ocr OMP_NUM_THREADS=2 taskset -c 16-22 .venv/bin/python -m lab.ocrview.scene_layers [--splits val] [--png CROP DIR]

Writes next to the built viewer (``/mnt/ssd2/aimpromptu/ocr/runs/ocrview/``) and never touches ``all.json``:
- ``scene.json``: ``{crop id: {"version", "size", "layers": {layer key: [item, ...]}, "counts", "bad_refs"}}`` (the crops of the viewer that have a scene);
- ``extra.json``: the granular val crops the viewer did not have (pasajes ``train``), in the format of ``all.json`` (their OCR of today is
  ``granular/ocr/<crop>.json``, made by ``lab/granular/run_ocr.py``), with ``gv: true``; their ``masks/`` are copied;
- ``index.html`` (the page, which reads both files when they exist).
Crops of the pasajes ``val`` and ``test`` splits (``dataset/samples/splits-3.1.csv``) never get layers: they are refused here.

Item of a layer (every coordinate in crop pixels): ``{"id", "box", "tag", "tip", "parts": [{"box", "kind", "tag", "tip"}], "polys": [[[x, y], ...]],
"path": [[x, y], ...], "links": [{"from": [x, y], "to": [x, y], "to_id", "kind"}]}``. A link always ends on the centre of an existing box of the same
scene (``bad_refs`` lists the references that point to nothing; they are not drawn).
"""

from __future__ import annotations

import argparse
import csv
import json
import shutil
import sys
from pathlib import Path

OCR = Path(__file__).resolve().parents[2]
SAMPLES = OCR / "dataset" / "samples"
GRAN = Path("/mnt/ssd2/aimpromptu/ocr/granular")
SCENE = GRAN / "scene"
OUT = Path("/mnt/ssd2/aimpromptu/ocr/runs/ocrview")
CROPS = Path("/mnt/ssd2/aimpromptu/ocr/crops/dataset")
ALLOWED = ("train", "dev")  # the pasajes splits (splits-3.1.csv) whose crops may get a scene; val and test never

# layer key -> (name, colour, why); the order is the order of the page
LAYERS = [
    ("s_grupos", "Grupos", "#e53935", "Líneas gruesas (rojo), palos y cabezas del grupo"),
    ("s_figuras", "Figuras sueltas", "#1e88e5", "Cabeza(s), palo y gancho de una figura que no está en un grupo"),
    ("s_adornos", "Notas de adorno", "#8e24aa", "Figuras y grupos de adorno, con sus cabezas"),
    ("s_silencios", "Silencios", "#00897b", "Silencio y su puntillo"),
    ("s_alteraciones", "Alteraciones", "#f57c00", "Signo y línea fina a su cabeza"),
    ("s_puntillos", "Puntillos", "#212121", "Puntillo y línea fina a su cabeza o silencio"),
    ("s_numeros", "Números", "#00acc1", "Número, su corchete y las cabezas que cubre"),
    ("s_claves", "Claves", "#3949ab", "Claves de sol y de fa"),
    ("s_armaduras", "Armaduras", "#6d4c41", "Armadura y sus signos"),
    ("s_octavas", "Octavas", "#7cb342", "Número y línea de la octava"),
    ("s_trinos", "Trinos", "#d81b60", "Trino, su onda y su cabeza"),
    ("s_orphans", "Huérfanas", "#ff00cc", "Cabezas que ningún detector se llevó: hay que mirarlas"),
    ("s_dropped", "Descartadas", "#9e9e9e", "Lo que un detector o un conflicto quitó (por qué, al pasar el ratón)"),
]
SIGN = {"sostenido": "♯", "bemol": "♭", "becuadro": "♮", "doble-sostenido": "𝄪", "doble-bemol": "𝄫"}
SIL = {"corchea": "corchea", "semicorchea": "semicorchea", "negra": "negra", "redonda-o-blanca": "redonda/blanca", "fusa-o-mas-corta": "fusa+"}


def ctr(box) -> list[float]:
    return [round((box[0] + box[2]) / 2, 1), round((box[1] + box[3]) / 2, 1)]


class Builder:
    """The layers of one crop scene. ``boxes`` = every drawable box of the scene by id (heads, silencios...), the targets of the links."""

    def __init__(self, scene: dict):
        self.s = scene
        self.layers: dict[str, list] = {k: [] for k, *_ in LAYERS}
        self.bad: list[str] = []
        self.boxes: dict[str, list[float]] = {}
        for k in ("heads", "silencios"):
            for it in scene.get(k, []):
                self.boxes[it["id"]] = it["box"]

    def link(self, src_box, target_id: str, kind: str, why: str):
        """A thin line from a box to the centre of the box ``target_id``; ``None`` (and a bad ref) when the target does not exist."""
        b = self.boxes.get(target_id) if target_id is not None else None
        if b is None:
            self.bad.append(f"{why}: {target_id}")
            return None
        return {"from": ctr(src_box), "to": ctr(b), "to_id": target_id, "kind": kind}

    def part(self, box, kind, tag="", tip=""):
        return {"box": [round(float(v), 1) for v in box], "kind": kind, "tag": tag, "tip": tip}

    def item(self, layer, id_, box, tag, tip, parts=(), polys=(), path=(), links=()):
        self.layers[layer].append({"id": id_, "box": [round(float(v), 1) for v in box], "tag": tag, "tip": tip, "parts": list(parts),
                                   "polys": [[[round(float(x), 1), round(float(y), 1)] for x, y in p] for p in polys],
                                   "path": [[round(float(x), 1), round(float(y), 1)] for x, y in path], "links": [lk for lk in links if lk]})

    def head_part(self, h):
        return self.part(h["box"], "head", str(h["place"]), f"cabeza {h['id']} · pentagrama {h['pentagrama']} · posición {h['place']}"
                         + (" · hueca" if h.get("hollow") else "") + (" · pequeña" if h.get("small") else "") + f" · score {h.get('score')}")

    def build(self) -> dict:
        s = self.s
        heads = {h["id"]: h for h in s.get("heads", [])}
        by_owner: dict[str, list] = {}
        for h in heads.values():
            by_owner.setdefault(h.get("of") or "", []).append(h)
        used = set()

        def owned(of_id):
            hs = by_owner.get(of_id, [])
            used.update(h["id"] for h in hs)
            return hs

        for g in s.get("grupos", []):
            hs = owned(g["id"])
            parts = [self.part(m["palo"], "palo", "", f"palo {'arriba' if m['up'] else 'abajo'} · {m.get('figure')}") for m in g["members"]]
            parts += [self.head_part(h) for h in hs]
            figs = sorted({m.get("figure") for m in g["members"] if m.get("figure")})
            self.item("s_grupos", g["id"], g["box"], "grupo " + "/".join(map(str, figs)) if figs else "grupo",
                      f"Grupo {g['id']}: {len(g['members'])} palos, {len(hs)} cabezas, score {g['score']}", parts, polys=[p["points"] for p in g["polys"]])
        for f in s.get("figuras", []):
            hs = owned(f["id"])
            parts = [self.head_part(h) for h in hs]
            if f.get("palo"):
                parts.append(self.part(f["palo"], "palo", "", "palo"))
            if f.get("gancho"):
                parts.append(self.part(f["gancho"], "gancho", "", "gancho"))
            self.item("s_figuras", f["id"], f["box"], f"fig {f['figure']}", f"Figura {f['id']} ({f.get('subgrupo')}): {len(hs)} cabezas, score {f['score']}", parts)
        for a in s.get("adornos", []):
            hs = owned(a["id"])
            parts = [self.head_part(h) for h in hs]
            parts += [self.part(m["palo"], "palo", "", "palo") for m in a["members"] if m.get("palo")]
            self.item("s_adornos", a["id"], a["box"], "adorno", f"Nota de adorno {a['id']} ({a['kind']}{', con raya' if a.get('slash') else ''}), score {a['score']}",
                      parts, polys=[p["points"] for p in a.get("polys", [])])
        for sl in s.get("silencios", []):
            parts = [self.part(sl["puntillo"], "puntillo", "", "puntillo del silencio")] if sl.get("puntillo") else []
            self.item("s_silencios", sl["id"], sl["box"], SIL.get(sl["kind"], sl["kind"]), f"Silencio {sl['id']}: {sl['kind']}, score {sl['score']}", parts)
        for al in s.get("alteraciones", []):
            lk = self.link(al["box"], al.get("head"), "head", f"alteración {al['id']} -> head") if al.get("head") else None
            self.item("s_alteraciones", al["id"], al["box"], SIGN.get(al["kind"], al["kind"]),
                      f"Alteración {al['id']}: {al['kind']}{' (pequeña)' if al.get('small') else ''}, score {al['score']}" + ("" if lk else " · sin cabeza"), links=[lk])
        for i, p in enumerate(s.get("puntillos", [])):
            tid = p.get("head") if p["of"] == "nota" else p.get("silencio")
            lk = self.link(p["box"], tid, p["of"], f"puntillo {i} -> {p['of']}") if tid else None
            self.item("s_puntillos", f"p{i}", p["box"], "•" if p.get("order", 1) == 1 else "••", f"Puntillo de {p['of']} (orden {p.get('order')}), score {p['score']}"
                      + ("" if lk else " · sin dueño"), links=[lk])
        for i, n in enumerate(s.get("numeros", [])):
            ids = n.get("heads")
            how = ""
            if ids is None:  # the scene of today has no covered heads yet: those of the grupo under the bracket, else the n nearest palos
                ids, how = self.covered(n), " (cabezas deducidas aquí)"
            parts = [self.part(n["bracket"], "bracket", "", "corchete")] if n.get("bracket") else []
            links = [self.link(n["box"], hid, "head", f"número {i} -> head") for hid in ids]
            self.item("s_numeros", f"n{i}", n["box"], str(n["n"]), f"Número {n['n']}: cubre {len(ids)} cabezas{how}, score {n['score']}", parts, links=links)
        for c in s.get("claves", []):
            self.item("s_claves", c["id"], c["box"], "sol" if c["kind"] == "clave-de-sol" else "fa", f"Clave {c['id']}: {c['kind']}{' pequeña' if c.get('small') else ''}, score {c['score']}")
        for i, a in enumerate(s.get("armaduras", [])):
            mark = "♯" if a["kind"] == "sostenidos" else "♭" if a["kind"] == "bemoles" else "♮"
            parts = [self.part(x["box"], "sign", "", x["kind"]) for x in a["signs"]]
            self.item("s_armaduras", f"k{i}", a["box"], f"{a['count']}{mark}", f"Armadura {a['kind']} ({a['count']} signos), score {a['score']}", parts)
        for i, o in enumerate(s.get("octavas", [])):
            parts = [self.part(o["numero"], "numero", "", "número de la octava")] if o.get("numero") else []
            self.item("s_octavas", f"o{i}", o["linea"], o["kind"], f"Octava {o['kind']} ({o['side']}): "
                      f"{'con' if o['has_start'] else 'sin'} inicio, {'con' if o['has_end'] else 'sin'} final, score {o['score']}", parts, path=o["line"])
        for i, t in enumerate(s.get("trinos", [])):
            parts = [self.part(t["wave"], "wave", "", "onda")] if t.get("wave") else []
            if t.get("alteracion"):
                parts.append(self.part(t["alteracion"]["box"], "sign", "", t["alteracion"]["kind"]))
            lk = self.link(t["box"], t["head"], "head", f"trino {i} -> head") if t.get("head") else None
            self.item("s_trinos", f"t{i}", t["box"], t["kind"].replace("zigzag", "~"), f"Trino {t['kind']}, score {t['score']}", parts, links=[lk])
        for hid in s.get("orphans", []):
            h = heads.get(hid)
            if h is None:
                self.bad.append(f"orphan {hid}: no head")
                continue
            used.add(hid)
            self.item("s_orphans", hid, h["box"], "huérfana", f"Cabeza {hid} sin dueño: pentagrama {h['pentagrama']}, posición {h['place']}, score {h.get('score')}")
        for h in heads.values():  # a head whose owner is not in the scene: it is drawn as an orphan and the break is told
            if h["id"] not in used:
                self.bad.append(f"head {h['id']}: owner {h.get('owner')} {h.get('of')} not in the scene")
                self.item("s_orphans", h["id"], h["box"], "?", f"Cabeza {h['id']}: su dueño {h.get('of')} no está en la escena")
        for i, d in enumerate(s.get("dropped", [])):
            self.item("s_dropped", f"d{i}", d["box"], d["detector"][:4], f"Descartado por {d['detector']} ({d['item']}): {d['why']}, score {d.get('score')}")
        return {"version": s.get("version"), "size": s["image"]["size"], "layers": self.layers, "counts": {k: len(v) for k, v in self.layers.items()}, "bad_refs": self.bad}

    def covered(self, n) -> list[str]:
        """The heads a number covers, when the scene does not say: the members of its grupo whose palo lies under the bracket (+- 12 px), else the n nearest."""
        g = next((g for g in self.s.get("grupos", []) if g["id"] == n.get("grupo")), None)
        if g is None:
            return []
        cx = (n["box"][0] + n["box"][2]) / 2
        mem = g["members"]
        if n.get("bracket"):
            b = n["bracket"]
            sel = [m for m in mem if b[0] - 12 <= (m["palo"][0] + m["palo"][2]) / 2 <= b[2] + 12]
        else:
            sel = []
        if not sel:
            sel = sorted(mem, key=lambda m: abs((m["palo"][0] + m["palo"][2]) / 2 - cx))[: n["n"]]
        return [h for m in sel for h in m["heads"]]


def layers_for(scene: dict) -> dict:
    """The draw lists of one crop scene (coordinates in crop pixels)."""
    return Builder(scene).build()


def pasajes_split() -> dict:
    return {r["crop"]: r["split"] for r in csv.DictReader(open(SAMPLES / "splits-3.1.csv"))}


def extra_entry(cid: str, samples: dict, split: str) -> dict | None:
    """A granular val crop the viewer did not have: its OCR of today (``granular/ocr``), in the format of ``all.json``."""
    p = GRAN / "ocr" / f"{cid}.json"
    if not p.is_file():
        return None
    d = json.loads(p.read_text())
    d.pop("beam_mask", None)
    d.pop("stem_mask", None)
    d["samples"] = samples.get(cid, [])
    ann = SAMPLES / "ann" / f"{cid}.ann"
    d["truth"] = ann.read_text() if ann.is_file() else None
    d["extra"], d["no_anatomy"] = True, True  # no errors measured for these crops (the badges say so)
    return d


def draw_png(cid: str, sc: dict, path: Path, only: tuple = (), scale: float = 1.0) -> None:
    """The layers of a crop over its image, as the page draws them (3 px lines), for the checks."""
    import cv2

    img = cv2.imread(str(CROPS / f"{cid}.png"))
    if img is None:
        raise FileNotFoundError(cid)
    cols = {k: tuple(int(c[i:i + 2], 16) for i in (5, 3, 1)) for k, _, c, _ in LAYERS}  # BGR
    P = lambda v: (int(round(v[0])), int(round(v[1])))  # noqa: E731
    for k, items in sc["layers"].items():
        if only and k not in only:
            continue
        c = cols[k]
        for it in items:
            for poly in it["polys"]:
                cv2.polylines(img, [__import__("numpy").array(poly, int)], True, c, 3)
            for p in it["parts"]:
                b = p["box"]
                cv2.rectangle(img, P(b[:2]), P(b[2:]), c, 3 if p["kind"] == "head" else 1)
            if it["path"]:
                cv2.polylines(img, [__import__("numpy").array(it["path"], int)], False, c, 3)
            b = it["box"]
            if not it["polys"] and not it["path"] and k not in ("s_grupos", "s_figuras", "s_adornos"):
                cv2.rectangle(img, P(b[:2]), P(b[2:]), c, 3)
            for lk in it["links"]:
                cv2.line(img, P(lk["from"]), P(lk["to"]), c, 1)
            if k in ("s_orphans", "s_numeros", "s_alteraciones", "s_silencios", "s_claves", "s_armaduras", "s_octavas", "s_trinos", "s_puntillos"):
                cv2.putText(img, it["tag"].translate(str.maketrans("♯♭♮𝄪𝄫•~", "#bnxB*~")).encode("ascii", "replace").decode(), (int(b[0]), max(int(b[1]) - 4, 12)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, c, 1)
    if scale != 1.0:
        img = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    cv2.imwrite(str(path), img)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--splits", default="val", help="granular splits whose crop scenes are read (val; train when it exists)")
    ap.add_argument("--png", nargs=2, metavar=("CROP", "DIR"), help="also draw this crop to DIR/<crop>.scene.png")
    a = ap.parse_args()
    if "test" in a.splits.split(","):
        sys.exit("test scenes are made only by 3B.3.5")
    psplit = pasajes_split()
    viewer = {c["id"]: c for c in json.loads((OUT / "index.json").read_text())}
    allj = {d["id"]: d for d in json.loads((OUT / "all.json").read_text())}
    samples: dict[str, list] = {}
    for line in open(SAMPLES / "samples.jsonl"):
        r = json.loads(line)
        if r.get("status", "accepted") == "accepted":
            samples.setdefault(r["crop"], []).append({"section": r["section"], "sub": r["subsection"], "shows": r.get("shows", "")})
    scene_out: dict[str, dict] = {}
    extra: list[dict] = []
    skipped: list[str] = []
    for split in a.splits.split(","):
        for p in sorted((SCENE / f"crops-{split}").glob("*.json")):
            cid = p.stem
            if psplit.get(cid) not in ALLOWED:
                skipped.append(f"{cid}: pasajes split {psplit.get(cid)} (no scene layers)")
                continue
            try:
                sc = json.loads(p.read_text())
            except json.JSONDecodeError:
                skipped.append(f"{cid}: scene file unreadable (being written?)")
                continue
            if sc.get("image", {}).get("kind") != "crop" or sc["image"].get("id") != cid:
                skipped.append(f"{cid}: not a crop scene of this crop")
                continue
            base = allj.get(cid) if cid in viewer else extra_entry(cid, samples, psplit[cid])
            if base is None:
                skipped.append(f"{cid}: no OCR of today for it")
                continue
            if [base["W"], base["H"]] != sc["image"]["size"]:
                skipped.append(f"{cid}: scene size {sc['image']['size']} != crop {base['W']}x{base['H']}")
                continue
            scene_out[cid] = layers_for(sc)
            if cid not in viewer:
                extra.append(base)
                for kind in ("beam", "stem"):
                    src = GRAN / "ocr" / "masks" / f"{cid}.{kind}.png"
                    if src.is_file():
                        shutil.copy(src, OUT / "masks" / src.name)
    for name, obj in (("scene.json", scene_out), ("extra.json", extra)):
        tmp = OUT / (name + ".tmp")
        tmp.write_text(json.dumps(obj, separators=(",", ":"), ensure_ascii=False))
        tmp.replace(OUT / name)
    shutil.copy(Path(__file__).with_name("index.html"), OUT / "index.html")
    bad = {c: v["bad_refs"] for c, v in scene_out.items() if v["bad_refs"]}
    tot: dict[str, int] = {}
    for v in scene_out.values():
        for k, n in v["counts"].items():
            tot[k] = tot.get(k, 0) + n
    print(f"scene layers: {len(scene_out)} crops ({len(scene_out) - len(extra)} of the viewer, {len(extra)} added); {len(skipped)} skipped; "
          f"{sum(len(v) for v in bad.values())} bad refs in {len(bad)} crops", file=sys.stderr)
    print("items per layer:", tot, file=sys.stderr)
    for s in skipped[:20]:
        print("skipped", s, file=sys.stderr)
    for c, v in list(bad.items())[:10]:
        print("bad refs", c, v[:3], file=sys.stderr)
    if a.png:
        cid, d = a.png
        Path(d).mkdir(parents=True, exist_ok=True)
        draw_png(cid, scene_out[cid], Path(d) / f"{cid}.scene.png")


if __name__ == "__main__":
    main()
