"""Every adorno head of the línea scenes of a split, matched to the perfect scene (the truth with real boxes) of its crop: is it a printed nota de adorno (``adorno``), a
normal-or-``sm`` note (``normal``), or nothing at all (``none``: invented)? With the features a filter may use. Granular val / train only (the perfect scenes).

    PYTHONPATH=. ../.venv/bin/python -m lab.granular.fix.adornos.inventory --split val --scene-root <root> --out <file.jsonl>"""
from __future__ import annotations
import argparse, json
from pathlib import Path
import numpy as np

DATA = Path("/mnt/ssd2/aimpromptu/ocr/granular")
SP = 24.0


def ctr(b): return 0.5 * (b[0] + b[2]), 0.5 * (b[1] + b[3])


def inter(a, b): return max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))


def area(b): return max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])


def features(sc: dict, a: dict, hid: str) -> dict:
    H = {h["id"]: h for h in sc["heads"]}; h = H[hid]; hb = h["box"]; cx, cy = ctr(hb)
    m = next(m for m in a["members"] if hid in m["heads"])
    f = {"score": h["score"], "a_score": a["score"], "w": hb[2] - hb[0], "h": hb[3] - hb[1], "kind": a["kind"], "n_heads": sum(len(mm["heads"]) for mm in a["members"]),
         "palo": m.get("palo") is not None, "figure": m.get("figure"), "slash": a.get("slash"), "pent": a.get("pentagrama"), "place": h["place"]}
    # the palo of the adorno is a palo of a normal note (a grupo member or a figura): x within 6 px, overlap in y
    shared = None
    if m.get("palo"):
        p = m["palo"]; px = 0.5 * (p[0] + p[2])
        for g in sc["grupos"]:
            for mm in g["members"]:
                q = mm["palo"]; qx = 0.5 * (q[0] + q[2])
                if abs(px - qx) <= 6 and min(p[3], q[3]) - max(p[1], q[1]) > 0.3 * (p[3] - p[1]): shared = "grupo"
        for fg in sc["figuras"]:
            q = fg.get("palo")
            if q and abs(px - 0.5 * (q[0] + q[2])) <= 6 and min(p[3], q[3]) - max(p[1], q[1]) > 0.3 * (p[3] - p[1]): shared = shared or "figura"
        f["palo_len"] = round((p[3] - p[1]) / SP, 2)
    f["palo_shared"] = shared
    # the head inside a grupo's box (on its beams), a silencio, an alteración, a numero, a clave, a normal head close by
    f["in_grupo_box"] = any(inter(hb, g["box"]) > 0.5 * area(hb) for g in sc["grupos"])
    f["on_silencio"] = max([inter(hb, s["box"]) / max(area(hb), 1) for s in sc["silencios"]] + [0])
    f["on_alteracion"] = max([inter(hb, s["box"]) / max(area(hb), 1) for s in sc["alteraciones"]] + [0])
    f["on_numero"] = max([inter(hb, s["box"]) / max(area(hb), 1) for s in sc.get("numeros", [])] + [0])
    f["on_dropped"] = sorted({d.get("why") or "" for d in sc.get("dropped", []) if d.get("box") and inter(hb, d["box"]) > 0.4 * area(hb) and d.get("item") != "head"})
    nh = [x for x in sc["heads"] if not x["small"] and x["id"] != hid]
    f["near_normal"] = round(min([np.hypot(*(np.subtract(ctr(x["box"]), (cx, cy)))) for x in nh] + [999]) / SP, 2)
    # beams of grupos: the head box touches a poly of a grupo (thick ink of another unit)
    f["on_beam"] = False
    for g in sc["grupos"]:
        for pl in g.get("polys", []):
            pts = np.array(pl["points"]); bb = [pts[:, 0].min(), pts[:, 1].min(), pts[:, 0].max(), pts[:, 1].max()]
            if inter(hb, [bb[0], bb[1] - 4, bb[2], bb[3] + 4]) > 0.2 * area(hb): f["on_beam"] = True
    return f


def run(split: str, root: Path) -> list[dict]:
    idx = json.loads((root / f"index-{split}.json").read_text())["crops"]; rows = []
    cache = {}
    for crop, e in sorted(idx.items()):
        pf = DATA / "reader" / "perfect" / f"{crop}.scene.json"; of = DATA / "ocr" / f"{crop}.json"
        if not pf.is_file(): continue
        P = json.loads(pf.read_text()); xr = json.loads(of.read_text()).get("xr") if of.is_file() else None
        if e["linea"] not in cache: cache = {e["linea"]: json.loads((root / f"lineas-{split}" / f"{e['linea']}.json").read_text())}
        sc = cache[e["linea"]]; dx, dy = e["shift"]; bx = e["box"]
        PH = P["heads"]; pown = {h["id"]: h for h in PH}
        for a in sc["adornos"]:
            for m in a["members"]:
                for hid in m["heads"]:
                    h = next(x for x in sc["heads"] if x["id"] == hid); cx, cy = ctr(h["box"]); qx, qy = cx - dx, cy - dy
                    if not (bx[0] <= cx <= bx[2] and bx[1] <= cy <= bx[3]): continue
                    if xr and not (xr[0] <= qx <= xr[1]): continue
                    best = min(PH, key=lambda t: np.hypot(ctr(t["box"])[0] - qx, ctr(t["box"])[1] - qy), default=None)
                    d = np.hypot(ctr(best["box"])[0] - qx, ctr(best["box"])[1] - qy) / SP if best else 99
                    lab = "none" if d > 0.6 else ("adorno" if best["owner"] == "adorno" else "normal")
                    rows.append({"crop": crop, "linea": e["linea"], "head": hid, "adorno": a["id"], "label": lab, "dist": round(d, 2), "truth_small": bool(best and best.get("small")),
                                 "complete": bool(P.get("perfect", {}).get("complete")), **features(sc, a, hid)})
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(); ap.add_argument("--split", required=True, choices=("val", "train")); ap.add_argument("--scene-root", required=True); ap.add_argument("--out", required=True)
    a = ap.parse_args(argv); rows = run(a.split, Path(a.scene_root))
    Path(a.out).write_text("".join(json.dumps(r) + "\n" for r in rows))
    from collections import Counter
    print(a.split, len(rows), Counter(r["label"] for r in rows))


if __name__ == "__main__":
    main()
