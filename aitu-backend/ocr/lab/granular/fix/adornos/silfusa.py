"""The silencio detector on fusa-or-shorter silencios, read from the scenes (the línea scene cut to each crop): recall against the known silencios of ``det/silencios/known.py``
(the granular samples' boxes, the labels of ``match/silencio-labels.jsonl``, Sol's and the user's labels), precision of the scene's fusa predictions, and the adorno heads that stand on a
known silencio or on a predicted one.

    PYTHONPATH=. ../.venv/bin/python -m lab.granular.fix.adornos.silfusa --scenes <scene root> --split val [--out f.json]

A known silencio is ``found`` when a scene silencio has IoU >= 0.5 with it (any kind; ``right`` = also the same kind). A known silencio's kind: the sample's subgrupo, else the label. Fusa = ``fusa-o-mas-corta``."""
from __future__ import annotations
import argparse, json
from collections import Counter
from pathlib import Path
from ...det.silencios import known as K

FUSA = "fusa-o-mas-corta"


def iou(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0])); iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1])); i = ix * iy
    u = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - i
    return i / u if u > 0 else 0.0


def known_sil(cid: str) -> list[dict]:
    """every silencio known in the crop with a kind: samples (main or not; kind from the labels when not main) and labels with a kind"""
    k = K.known(cid); out = []
    labs = [(r["box"], r.get("label")) for r in K.labels_by_crop().get(cid, []) + K.extra_labels().get(cid, []) if r.get("label") and r.get("label") not in ("ligadura", "otro")]
    for s in k["sil"]:
        kind = s["kind"] or next((l for b, l in labs if iou(b, s["box"]) >= 0.5), None)
        out.append({"box": s["box"], "kind": kind})
    for b, l in labs:
        if l in K_KINDS and not any(iou(b, o["box"]) >= 0.5 for o in out): out.append({"box": b, "kind": l})
    return out


K_KINDS = ("redonda-o-blanca", "negra", "corchea", "semicorchea", FUSA)


def run(root: Path, split: str) -> dict:
    from ...reader import measure as M
    idx = json.loads((root / f"index-{split}.json").read_text())["crops"]; n = Counter(); miss, wrong, on = [], [], []
    for cid in sorted(idx):
        try: cs = M.real_inputs(cid, split, root)["crop_scene"]
        except Exception: n["no_scene"] += 1; continue
        ks = known_sil(cid); pred = cs.get("silencios", []); negs = K.known(cid)["neg"]
        for t in ks:
            if t["kind"] != FUSA: continue
            n["fusa_known"] += 1
            best = max(pred, key=lambda p: iou(p["box"], t["box"]), default=None)
            if best is not None and iou(best["box"], t["box"]) >= 0.5:
                n["fusa_found"] += 1
                if best["kind"] == FUSA: n["fusa_right"] += 1
                else: wrong.append({"crop": cid, "box": t["box"], "pred": best["kind"]})
            else: miss.append({"crop": cid, "box": t["box"]})
        for p in pred:
            if p["kind"] != FUSA: continue
            n["fusa_pred"] += 1
            if any(iou(p["box"], t["box"]) >= 0.5 and t["kind"] == FUSA for t in ks): n["fusa_pred_right"] += 1
            elif any(iou(p["box"], t["box"]) >= 0.5 for t in ks): n["fusa_pred_wrong_kind"] += 1
            elif any(iou(p["box"], g["box"]) >= 0.3 and not g.get("weak") for g in negs): n["fusa_pred_error"] += 1
            else: n["fusa_pred_unknown"] += 1
        H = {h["id"]: h for h in cs["heads"]}
        for a in cs.get("adornos", []):
            for m in a["members"]:
                for hid in m["heads"]:
                    hb = H[hid]["box"]
                    for t in ks + [{"box": p["box"], "kind": "pred:" + p["kind"]} for p in pred]:
                        b = t["box"]; ix = max(0.0, min(hb[2], b[2]) - max(hb[0], b[0])) * max(0.0, min(hb[3], b[3]) - max(hb[1], b[1]))
                        if ix > 0.3 * (hb[2] - hb[0]) * (hb[3] - hb[1]): on.append({"crop": cid, "head": hid, "on": t["kind"]}); break
    r = {"counts": dict(n), "recall": round(n["fusa_right"] / max(n["fusa_known"], 1), 3), "found": round(n["fusa_found"] / max(n["fusa_known"], 1), 3),
         "precision_known": round(n["fusa_pred_right"] / max(n["fusa_pred_right"] + n["fusa_pred_error"] + n["fusa_pred_wrong_kind"], 1), 3), "missed": miss, "wrong_kind": wrong, "adorno_on_silencio": on}
    return r


def main(argv=None):
    ap = argparse.ArgumentParser(); ap.add_argument("--scenes", required=True); ap.add_argument("--split", required=True); ap.add_argument("--out", default="")
    a = ap.parse_args(argv); r = run(Path(a.scenes), a.split)
    if a.out: Path(a.out).write_text(json.dumps(r, indent=1))
    print(json.dumps({k: v for k, v in r.items() if k not in ("missed", "wrong_kind")}, indent=0)[:1500]); print("missed", r["missed"][:10]); print("wrong", r["wrong_kind"][:10])


if __name__ == "__main__":
    main()
