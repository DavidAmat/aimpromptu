"""Format of one line of samples.jsonl (the rules: dataset/granular/README.md, plan 08-plan-phase-3B.md 2.4).

    from lab.granular.schema import load_categories, validate_sample, validate_file
    validate_sample(d) -> list of error strings (empty = valid)
    validate_file(path) -> {"n", "by_categoria", "by_subgrupo", "errors", "duplicates"}
    python -m lab.granular.schema <samples.jsonl>   (exit 1 on any error)
"""
import json
import re
import sys
from collections import Counter
from functools import lru_cache
from pathlib import Path

CATEGORIES_PATH = Path(__file__).resolve().parents[2] / "dataset" / "granular" / "categories.yaml"

REQUIRED = ("id", "categoria", "subgrupo", "rasgos", "crop", "tile", "tile_box", "boxes", "source", "status", "split")
OPTIONAL = ("fields", "unknown_inside", "note", "compare")
SOURCES = ("auto", "haiku", "user")
STATUSES = ("auto", "to-review", "accepted", "rejected")
SPLITS = ("train", "val", "test")


@lru_cache(maxsize=None)
def _load(path):
    import yaml
    with open(path, encoding="utf-8") as f:
        raw = yaml.safe_load(f)
    cats = {}
    for c in raw["categorias"]:
        cats[c["slug"]] = {
            "name": c["name"],
            "subgrupos": {s["slug"]: s["name"] for s in c["subgrupos"]},
            "rasgos": {r["slug"]: r["name"] for r in c["rasgos"]},
            "labels": list(c["labels"]),
        }
    return {"categorias": cats, "label_colors": {x["slug"]: x["color"] for x in raw["labels"]}}


def load_categories(path=None):
    """{"categorias": {slug: {name, subgrupos: {slug: name}, rasgos: {slug: name}, labels: [slug]}},
        "label_colors": {label: "#rrggbb"}}"""
    return _load(str(path or CATEGORIES_PATH))


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _check_boxes(d, cat, tile_w, tile_h, errs):
    boxes = d["boxes"]
    if not isinstance(boxes, list):
        errs.append("boxes: not a list")
        return
    n_main = 0
    for i, b in enumerate(boxes):
        p = f"boxes[{i}]"
        if not isinstance(b, dict):
            errs.append(f"{p}: not an object")
            continue
        label = b.get("label")
        if label not in cat["labels"]:
            errs.append(f"{p}: label {label!r} not in the label set of {d['categoria']}")
        coords = {k: b.get(k) for k in ("x0", "y0", "x1", "y1")}
        if not all(_is_num(v) for v in coords.values()):
            errs.append(f"{p}: x0, y0, x1, y1 must be numbers")
        else:
            if tile_w is not None and not (0 <= coords["x0"] < coords["x1"] <= tile_w):
                errs.append(f"{p}: x range {coords['x0']}..{coords['x1']} not inside 0..{tile_w}")
            if tile_h is not None and not (0 <= coords["y0"] < coords["y1"] <= tile_h):
                errs.append(f"{p}: y range {coords['y0']}..{coords['y1']} not inside 0..{tile_h}")
            if tile_w is None and not coords["x0"] < coords["x1"]:
                errs.append(f"{p}: x0 must be below x1")
            if tile_h is None and not coords["y0"] < coords["y1"]:
                errs.append(f"{p}: y0 must be below y1")
        if "main" in b:
            if not isinstance(b["main"], bool):
                errs.append(f"{p}: main must be true or false")
            elif b["main"]:
                n_main += 1
        if "level" in b:
            if label != "linea-gruesa":
                errs.append(f"{p}: level only on linea-gruesa")
            elif not _is_int(b["level"]) or b["level"] < 1:
                errs.append(f"{p}: level must be an int >= 1")
        if "polys" in b:  # the bars and stubs of a linea-gruesa box as shapes (grupos.py), tile px
            if label != "linea-gruesa":
                errs.append(f"{p}: polys only on linea-gruesa")
            for j, q in enumerate(b["polys"] if isinstance(b["polys"], list) else [None]):
                ok = isinstance(q, dict) and _is_int(q.get("level")) and q["level"] >= 1 and isinstance(q.get("stub"), bool)
                pts = q.get("points") if isinstance(q, dict) else None
                if not ok or not isinstance(pts, list) or len(pts) != 4 or not all(isinstance(c, list) and len(c) == 2 and all(_is_num(v) for v in c) for c in pts):
                    errs.append(f"{p}: polys[{j}] must be {{level, stub, points: 4 x [x, y]}}")
    if n_main == 0:
        errs.append("boxes: no box with main true")


def validate_sample(d, categories=None):
    """Errors of one samples.jsonl line (a dict). Empty list = valid."""
    if not isinstance(d, dict):
        return ["sample is not an object"]
    cats = (categories or load_categories())["categorias"]
    errs = []
    missing = [k for k in REQUIRED if k not in d]
    if missing:
        errs.append("missing fields: " + ", ".join(missing))
    extra = [k for k in d if k not in REQUIRED and k not in OPTIONAL]
    if extra:
        errs.append("unknown fields: " + ", ".join(sorted(extra)))

    categoria, subgrupo = d.get("categoria"), d.get("subgrupo")
    cat = cats.get(categoria) if isinstance(categoria, str) else None
    if "categoria" in d and cat is None:
        errs.append(f"categoria {categoria!r} unknown")
    if cat is not None and "subgrupo" in d and subgrupo not in cat["subgrupos"]:
        errs.append(f"subgrupo {subgrupo!r} not a subgrupo of {categoria}")

    if "rasgos" in d:
        r = d["rasgos"]
        if not isinstance(r, list) or not all(isinstance(x, str) for x in r):
            errs.append("rasgos: not a list of strings")
        else:
            if len(set(r)) != len(r):
                errs.append("rasgos: repeated rasgo")
            if cat is not None:
                for x in r:
                    if x not in cat["rasgos"]:
                        errs.append(f"rasgo {x!r} not allowed for {categoria}")

    crop = d.get("crop")
    if "crop" in d and (not isinstance(crop, str) or not crop):
        errs.append("crop: not a non-empty string")
    if "tile" in d and (not isinstance(d["tile"], str) or not d["tile"]):
        errs.append("tile: not a non-empty string")
    if "id" in d:
        if not isinstance(d["id"], str):
            errs.append("id: not a string")
        elif isinstance(crop, str) and isinstance(categoria, str):
            m = re.fullmatch(re.escape(f"{crop}#{categoria}-") + r"([1-9][0-9]*)", d["id"])
            if not m:
                errs.append(f"id {d['id']!r} is not <crop>#<categoria>-<n> (n >= 1)")

    if "source" in d and d["source"] not in SOURCES:
        errs.append(f"source {d['source']!r} not in {'/'.join(SOURCES)}")
    if "status" in d and d["status"] not in STATUSES:
        errs.append(f"status {d['status']!r} not in {'/'.join(STATUSES)}")
    if "split" in d and d["split"] is not None and d["split"] not in SPLITS:
        errs.append(f"split {d['split']!r} not in {'/'.join(SPLITS)} or null")

    tile_w = tile_h = None
    if "tile_box" in d:
        tb = d["tile_box"]
        if not (isinstance(tb, (list, tuple)) and len(tb) == 4 and all(_is_int(v) for v in tb)):
            errs.append("tile_box: not 4 ints")
        elif not (tb[0] < tb[2] and tb[1] < tb[3]):
            errs.append("tile_box: need x0 < x1 and y0 < y1")
        else:
            tile_w, tile_h = tb[2] - tb[0], tb[3] - tb[1]

    if "boxes" in d and cat is not None:
        _check_boxes(d, cat, tile_w, tile_h, errs)

    if "fields" in d and not isinstance(d["fields"], dict):
        errs.append("fields: not an object")
    if "unknown_inside" in d:
        u = d["unknown_inside"]
        ok = (_is_int(u) and u >= 0) or (isinstance(u, dict) and all(_is_int(v) and v >= 0 for v in u.values()))
        if not ok:
            errs.append("unknown_inside: not an int >= 0 or a {label: count} object")
    if "note" in d and not isinstance(d["note"], str):
        errs.append("note: not a string")
    return errs


def validate_file(path, categories=None):
    """Validate every line of a samples.jsonl.

    Returns {"n": lines read, "by_categoria": {cat: n}, "by_subgrupo": {"cat/sub": n},
             "errors": {id or "line N": [messages]}, "duplicates": [ids]}."""
    cats = categories or load_categories()
    n, by_cat, by_sub, errors, seen, dups = 0, Counter(), Counter(), {}, set(), []
    with open(path, encoding="utf-8") as f:
        for lineno, line in enumerate(f, 1):
            if not line.strip():
                continue
            n += 1
            try:
                d = json.loads(line)
            except ValueError as e:
                errors[f"line {lineno}"] = [f"not JSON: {e}"]
                continue
            sid = d.get("id") if isinstance(d, dict) and isinstance(d.get("id"), str) else f"line {lineno}"
            errs = validate_sample(d, cats)
            if sid in seen:
                dups.append(sid)
            seen.add(sid)
            if errs:
                errors.setdefault(sid, []).extend(errs)
            if isinstance(d, dict):
                by_cat[str(d.get("categoria"))] += 1
                by_sub[f"{d.get('categoria')}/{d.get('subgrupo')}"] += 1
    return {"n": n, "by_categoria": dict(by_cat), "by_subgrupo": dict(by_sub), "errors": errors,
            "duplicates": sorted(set(dups))}


def main(argv):
    if len(argv) != 2:
        print("usage: python -m lab.granular.schema <samples.jsonl>")
        return 2
    r = validate_file(argv[1])
    print(f"{r['n']} samples")
    last = None
    for key, k in sorted(r["by_subgrupo"].items()):
        cat = key.split("/")[0]
        if cat != last:
            print(f"{cat}: {r['by_categoria'][cat]}")
            last = cat
        print(f"  {key.split('/', 1)[1]}: {k}")
    for sid, errs in r["errors"].items():
        for e in errs:
            print(f"ERROR {sid}: {e}")
    for sid in r["duplicates"]:
        print(f"ERROR {sid}: duplicate id")
    bad = len(r["errors"]) + len(r["duplicates"])
    print(f"{len(r['errors'])} samples with errors, {len(r['duplicates'])} duplicate ids")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
