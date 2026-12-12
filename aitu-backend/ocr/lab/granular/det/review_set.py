"""A review set of the page of ``lab/granular/review.py`` made from the predictions of a Grupos detector and the errors of its measure.

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m lab.granular.det.review_set --pred DIR --errors errors.jsonl --name NAME [--split val] [--ok 12]

Writes ``dataset/granular/pilots/<name>.jsonl`` and the tiles in ``/mnt/ssd2/aimpromptu/ocr/granular/pilots/<name>/``. The page serves it as
``?set=<name>`` (the running server on port 8103 reads the file at each request: nothing is restarted). ``--delete`` removes both.

The boxes of a sample are the PREDICTED ones, in tile pixels: every predicted grupo (score >= the threshold of the measure) as a ``grupo`` box with its
``palo`` boxes, its ``cabeza`` boxes and its ``linea-gruesa`` box with the ``polys`` of the prediction; the grupos that share a palo with the main grupo of
the tile are ``main`` (drawn firm), the others dashed; the palos of the ``palos`` list that belong to no grupo are dashed too. The tiles with an error
come first (the optional ``order`` field of the sample, respected by ``review.order_key``), by kind of error, then ``--ok`` tiles that are right. Each
sample has a short comment in Spanish in ``compare`` (the page shows ``verdad`` and ``IA``: here the truth and the detector) and in ``note``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path

from lab.granular.det import measure_grupos as MG

OCR = Path(__file__).resolve().parents[3]
DATA = OCR / "dataset" / "granular"
TILES = Path("/mnt/ssd2/aimpromptu/ocr/granular")
FIG_NAME = {8: "corchea", 16: "semicorchea", 32: "fusa", 64: "semifusa"}
RANK = {k: i for i, k in enumerate(("nothing", "split", "joined", "wrong-members", "palo-missing", "palo-extra", "wrong-figure", "extra-grupo"))}


def plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def figs_text(figs) -> str:
    return " ".join(FIG_NAME.get(f, str(f)) for f in figs)


def comment_of(row: dict) -> str:
    """The short Spanish comment of an error row of ``errors.jsonl``."""
    k, d = row["kind"], row.get("detail") or {}
    if k == "nothing":
        return "no se encontró el grupo"
    if k == "palo-missing":
        n = d.get("missing", 1)
        return "falta un palo" if n == 1 else f"faltan {n} palos"
    if k == "palo-extra":
        n = d.get("extra", 1)
        return "sobra un palo" if n == 1 else f"sobran {n} palos"
    if k == "joined":
        return f"unido a otro grupo ({plural(d.get('extra', 1), 'palo de más', 'palos de más')})"
    if k == "split":
        return f"partido en {d.get('pieces', 2)} grupos"
    if k == "wrong-members":
        return f"{'falta' if d.get('missing', 1) == 1 else 'faltan'} {plural(d.get('missing', 1), 'palo', 'palos')} y {'sobra' if d.get('extra', 1) == 1 else 'sobran'} {plural(d.get('extra', 1), 'palo', 'palos')}"
    if k == "wrong-figure":
        parts = []
        for f in d.get("figures", []):
            parts.append(f"palo {f['member']}: {FIG_NAME.get(f['expected'], f['expected'])} leída como {FIG_NAME.get(f['got'], f['got'])}")
        return "; ".join(parts) or "figura mal leída"
    if k == "extra-grupo":
        return {"figura": "grupo de más sobre una figura suelta", "main-extra": "grupo repetido o de más sobre este grupo", "known-grupo": "grupo mal formado junto a otro conocido"}.get(
            row.get("on"), "grupo de más")
    if k == "unknown-grupo":
        return "grupo que la verdad no conoce"
    return k


def shown_boxes(pred: dict, sample: dict, thr: float, det_thr: float) -> tuple[list[dict], list[dict]]:
    """(boxes of the sample, the kept predicted grupos as viewed): the predicted boxes in tile pixels."""
    main = MG.main_truth(sample)
    kept = [MG.grupo_view(g) for g in pred.get("grupos", []) if g.get("score", 0.0) >= thr and len(g.get("members", [])) >= 2]
    w, h = MG.sample_tile(sample)
    out, in_grupo = [], []
    r = lambda b: [round(float(v), 1) for v in b]  # noqa: E731
    for g in kept:
        is_main = bool(MG.match_palos(g["palos"], main["palos"]))
        raw = g["raw"]
        for m in sorted(raw["members"], key=lambda m: MG.cx(m["palo"])):
            in_grupo.append(m["palo"])
            b = MG.clip(m["palo"], w, h)
            out.append({"label": "palo", "x0": b[0], "y0": b[1], "x1": b[2], "y1": b[3], "main": is_main, "ink": True})
            for hb in m.get("heads", []):
                c = MG.clip(hb, w, h)
                if c[2] > c[0] and c[3] > c[1]:
                    out.append({"label": "cabeza", "x0": c[0], "y0": c[1], "x1": c[2], "y1": c[3], "main": is_main, "ink": True})
        gb = raw.get("box") or [min(m["palo"][0] for m in raw["members"]), min(m["palo"][1] for m in raw["members"]), max(m["palo"][2] for m in raw["members"]),
                                max(m["palo"][3] for m in raw["members"])]
        gb = MG.clip(gb, w, h)
        out.append({"label": "grupo", "x0": gb[0], "y0": gb[1], "x1": gb[2], "y1": gb[3], "main": is_main, "ink": True})
        if g["polys"]:
            pb = MG.poly_box(g["polys"])
            lg = {"label": "linea-gruesa", "x0": pb[0], "y0": pb[1], "x1": pb[2], "y1": pb[3], "main": is_main, "ink": True,
                  "polys": [{"level": p.get("level", 1), "stub": bool(p.get("stub", False)), "points": [r(q) for q in p["points"]]} for p in raw["polys"] if p.get("points")]}
            out.append(lg)
    for p in pred.get("palos", []):
        if p.get("score", 1.0) < det_thr:
            continue
        if any(MG.member_ok(p["box"], q) for q in in_grupo):
            continue
        b = MG.clip(p["box"], w, h)
        if b[2] > b[0] and b[3] > b[1]:
            out.append({"label": "palo", "x0": b[0], "y0": b[1], "x1": b[2], "y1": b[3], "main": False, "ink": True})
    for b in out:
        for k in ("x0", "y0", "x1", "y1"):
            b[k] = round(float(b[k]), 1)
    return out, kept


def build(pred_dir: Path, errors: Path, name: str, split: str = "val", n_ok: int = 12, thr: float | None = None, det_thr: float = 0.5, data: Path = DATA, tiles: Path = TILES,
          tile_src: Path | None = None, samples: list[dict] | None = None) -> dict:
    """Write the set. -> {"n", "errors", "ok", "path"}."""
    samples = samples if samples is not None else MG.load_samples(split)
    by = {s["id"]: s for s in samples}
    rows = [json.loads(x) for x in Path(errors).read_text().splitlines() if x.strip()]
    if thr is None:
        thr = rows[0]["thr"] if rows else 0.5
    err_of: dict[str, list[dict]] = {}
    for r in rows:
        if r["kind"] != "unknown-grupo" and r["id"] in by:
            err_of.setdefault(r["id"], []).append(r)
    ids_err = sorted(err_of, key=lambda i: (min(RANK.get(r["kind"], 99) for r in err_of[i]), i))
    ids_ok = sorted((s["id"] for s in samples if s["id"] not in err_of), key=lambda i: hashlib.sha1(("review-set-" + i).encode()).hexdigest())[:n_ok]
    out_dir = Path(tiles) / "pilots" / name
    out_dir.mkdir(parents=True, exist_ok=True)
    (Path(data) / "pilots").mkdir(parents=True, exist_ok=True)
    src = Path(tile_src) if tile_src else Path(tiles) / "tiles"
    lines, order = [], 0
    for sid in ids_err + ids_ok:
        s = by[sid]
        pred = json.loads((Path(pred_dir) / f"{sid}.json").read_text()) if (Path(pred_dir) / f"{sid}.json").is_file() else {}
        boxes, kept = shown_boxes(pred, s, thr, det_thr)
        t = src / s["tile"]
        if not t.is_file():
            print(f"no tile {t}: skipped", file=sys.stderr)
            continue
        shutil.copyfile(t, out_dir / s["tile"])
        es = err_of.get(sid, [])
        main = [e for e in es if e["kind"] != "extra-grupo"]
        comments = [comment_of(e) for e in main] + [comment_of(e) for e in es if e["kind"] == "extra-grupo"]
        truth = f"{plural(len(s['fields']['figures']), 'palo', 'palos')}: {figs_text(s['fields']['figures'])}"
        gi = main[0].get("predicted_grupo") if main else None
        got = "ningún grupo" if not kept else (f"{len(kept[gi]['palos'])} palos: {figs_text(kept[gi]['figures'])}" if gi is not None and gi < len(kept) else plural(len(kept), "grupo", "grupos"))
        agree = not es
        cmp_ = {"truth": truth, "haiku": got + (" · " + "; ".join(comments) if comments else " · correcto"), "agree": agree}
        d = {"id": sid, "categoria": "grupos", "subgrupo": s["subgrupo"], "rasgos": s["rasgos"], "crop": s["crop"], "tile": s["tile"], "tile_box": s["tile_box"], "boxes": boxes,
             "source": "auto", "status": "auto", "split": s["split"], "order": order, "compare": cmp_,
             "fields": {"kind": main[0]["kind"] if main else ("extra-grupo" if es else None), "errors": [e["kind"] for e in es], "detector": Path(pred_dir).parent.name, "thr": thr},
             "note": "; ".join(comments) if comments else "correcto"}
        lines.append(json.dumps(d, ensure_ascii=False))
        order += 1
    path = Path(data) / "pilots" / f"{name}.jsonl"
    path.write_text("\n".join(lines) + ("\n" if lines else ""))
    return {"n": len(lines), "errors": len(ids_err), "ok": len(lines) - len(ids_err), "path": str(path), "tiles": str(out_dir)}


def delete(name: str, data: Path = DATA, tiles: Path = TILES) -> None:
    (Path(data) / "pilots" / f"{name}.jsonl").unlink(missing_ok=True)
    shutil.rmtree(Path(tiles) / "pilots" / name, ignore_errors=True)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="A review set of the predictions of a Grupos detector")
    ap.add_argument("--pred", type=Path)
    ap.add_argument("--errors", type=Path)
    ap.add_argument("--name", required=True)
    ap.add_argument("--split", default="val", choices=("train", "val"))
    ap.add_argument("--ok", type=int, default=12, help="how many right tiles to add after the errors")
    ap.add_argument("--thr", type=float, default=None)
    ap.add_argument("--delete", action="store_true", help="remove the set and its tiles")
    a = ap.parse_args(argv)
    if a.delete:
        delete(a.name)
        print(f"deleted the set {a.name}")
        return 0
    if not a.pred or not a.errors:
        ap.error("--pred and --errors are needed")
    res = build(a.pred, a.errors, a.name, a.split, a.ok, a.thr)
    print(f"{res['n']} tiles ({res['errors']} with an error, {res['ok']} right) -> {res['path']}; tiles in {res['tiles']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
