# Copied from aitu-backend/ocr/lab/granular/fix/grupos/posthoc.py by ocr/lab/export_app.py (lab commit f63f284e9400). Do not edit: change the lab and copy again.
"""Fix grupos (3B.4.4), post hoc on the scenes (scene JSON in -> scene JSON out): the heads that a grupo's palos serve but the detectors left out (a faint or missing palo) go into the grupo.

- ``chord`` (Rule 6): an orphan head stacked on / served by the palo of a member of a grupo is a head of that member (``geom.chord_target``).
- ``join`` (Rule 5): a candidate unit (orphans, filled figuras of figure 4 or 8) between two members of a grupo, alone in its pentagrama at that x, becomes a new member whose palo is inferred from the beam and the head (``geom.join_target``).

    cd aitu-backend && PYTHONPATH=ocr:src CUDA_VISIBLE_DEVICES= taskset -c 24-25 .venv/bin/python -m aitu_backend.ocr.granular.fix.grupos.posthoc --split val --src <scene root> --out <trial folder> [--off join,chord]

Writes ``<out>/lineas-<split>``, ``crops-<split>`` (cut again with the source index's shifts), ``index-<split>.json`` and ``fix-grupos-changes-<split>.json``. Refuses the shared scene folders and the source.
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
import time
from pathlib import Path

import cv2

from ...scene import assemble as A
from ...scene import crop as C
from . import geom as G

VERSION = "fix-grupos-1"
ON = {"join": True, "chord": True, "extend": True, "share": True, "bridge": True}
FIGURE = {1: 8, 2: 16, 3: 32, 4: 64}
REFUSED = [C.ROOT, C.ROOT / "full", C.ROOT / "base4"]


def _grow(g: dict, box) -> None:
    b = g["box"]
    g["box"] = [round(min(b[0], box[0]), 1), round(min(b[1], box[1]), 1), round(max(b[2], box[2]), 1), round(max(b[3], box[3]), 1)]


def _refresh(s: dict, g: dict, hbi: dict) -> None:
    """pentagramas of the grupo from its heads"""
    g["pentagramas"] = sorted({hbi[i]["pentagrama"] for m in g["members"] for i in m["heads"] if i in hbi and hbi[i]["pentagrama"] is not None})


def _own(s: dict, hbi: dict, ids, g: dict) -> None:
    for i in ids:
        h = hbi[i]
        h["owner"], h["of"], h["why"] = "grupo", g["id"], None
    s["orphans"] = [i for i in s["orphans"] if i not in set(ids)]


def _chord_pass(s: dict, img, changes: list) -> int:
    n = 0
    while True:
        hbi = G.heads_by_id(s)
        done = False
        for h in sorted((h for h in s["heads"] if h["owner"] == "orphan"), key=lambda h: G.ctr(h["box"])[0]):
            t = G.chord_target(s, h, img, hbi)
            if t is None:
                continue
            g, k, why = t
            m = g["members"][k]
            m["heads"] = sorted(m["heads"] + [h["id"]], key=lambda i: G.ctr(hbi[i]["box"])[1])
            hy = G.ctr(h["box"])[1]
            p = m["palo"]
            m["palo"] = [p[0], min(p[1], hy), p[2], max(p[3], hy)]
            m["inferred_heads"] = list(m.get("inferred_heads", [])) + [h["id"]]
            _own(s, hbi, [h["id"]], g)
            _grow(g, h["box"])
            _grow(g, m["palo"])
            for nu in s["numeros"]:
                if nu.get("grupo") == g["id"] and k in nu.get("members", []):
                    nu["heads"] = list(nu["heads"]) + [h["id"]]
            _refresh(s, g, hbi)
            changes.append({"rule": "chord", "grupo": g["id"], "member": k, "heads": [h["id"]], "from": "orphan", "by": why, "_m": m})
            n += 1
            done = True
            break  # the member changed: look again
        if not done:
            return n


def _join_one(s: dict, u: dict, tgt) -> dict:
    g, idx, n, up = tgt
    hbi = G.heads_by_id(s)
    L, R = G.neighbours(g, u["x"], u["pentagrama"], hbi, y=float(sum(G.ctr(hbi[i]["box"])[1] for i in u["heads"]) / len(u["heads"])))
    iL, iR = g["members"].index(L), g["members"].index(R)
    px = G.new_palo_x(u, hbi, up)
    _, in_up, in_dn, out_up, out_dn = G.beam_at(g, px) or G.beam_at(g, u["x"])
    ys = [G.ctr(hbi[i]["box"])[1] for i in u["heads"]]
    if up:
        palo, tip = [px - 2, out_up, px + 2, max(ys)], [px, out_up]
    else:
        palo, tip = [px - 2, min(ys), px + 2, out_dn], [px, out_dn]
    m = {"palo": [round(v, 1) for v in palo], "up": up, "tip": [round(v, 1) for v in tip], "heads": list(u["heads"]), "left": n, "right": n,
         "figure": FIGURE.get(n, 64), "score": min(L["score"], R["score"]), "inferred": "join"}
    g["members"].insert(idx, m)
    _own(s, hbi, u["heads"], g)
    if u["figura"] is not None:
        s["figuras"] = [f for f in s["figuras"] if f["id"] != u["figura"]]
    _grow(g, m["palo"])
    for i in u["heads"]:
        _grow(g, hbi[i]["box"])
    _refresh(s, g, hbi)
    sh = lambda i: i + 1 if i >= idx else i  # noqa: E731
    for nu in s["numeros"]:
        if nu.get("grupo") != g["id"]:
            continue
        ms = [sh(i) for i in nu.get("members", [])]
        br = nu.get("bracket")
        if (sh(iL) in ms and sh(iR) in ms) or (br and br[0] - 0.5 * G.SP <= px <= br[2] + 0.5 * G.SP):
            ms.append(idx)
            nu["heads"] = list(nu["heads"]) + list(u["heads"])
        nu["members"] = sorted(set(ms))
    return {"rule": "join", "grupo": g["id"], "member": idx, "heads": list(u["heads"]), "from": f"figura {u['figura']}" if u["figura"] else "orphan", "_m": m}


def _extend_one(s: dict, u: dict, t: dict) -> dict:
    """the unit becomes the new end member of grupo t["g"]: palo from the outer beam to the farthest head, beams counted in the ink, polys for the beams that go on, the old end member's facing count"""
    g, idx, up, px, side = t["g"], t["idx"], t["up"], t["px"], t["side"]
    line, E = t["line"], t["E"]
    hbi = G.heads_by_id(s)
    ys = [G.ctr(hbi[i]["box"])[1] for i in u["heads"]]
    yo = G._y_out(line, px)
    palo, tip = ([px - 2, yo, px + 2, max(ys)], [px, yo]) if up else ([px - 2, min(ys), px + 2, yo], [px, yo])
    n = t["n"]
    m = {"palo": [round(v, 1) for v in palo], "up": up, "tip": [round(v, 1) for v in tip], "heads": list(u["heads"]), "left": n if side == "right" else 0, "right": n if side == "left" else 0,
         "figure": FIGURE.get(n, 64), "score": t["N"]["score"] if t["N"]["score"] < E["score"] else E["score"], "inferred": "extend"}
    # polys of the beams that go on: the runs measured near the new palo, along the slope of the beam
    xa, xb = (E["palo"][0], px + 2) if side == "right" else (px - 2, E["palo"][2])
    n_polys = len(g["polys"])
    for k, (top, bot) in enumerate(t["runs"]):
        f = lambda x: line[3] * (x - t["x_run"])  # noqa: E731
        g["polys"].append({"level": k + 1, "stub": k + 1 > t["end_count"], "points": [[round(xa, 1), round(top + f(xa), 1)], [round(xb, 1), round(top + f(xb), 1)], [round(xb, 1), round(bot + f(xb), 1)], [round(xa, 1), round(bot + f(xa), 1)]]})
    iE = g["members"].index(E)
    if side == "right":
        E["right"] = t["end_count"]
    else:
        E["left"] = t["end_count"]
    g["members"].insert(idx, m)
    _own(s, hbi, u["heads"], g)
    if u["figura"] is not None:
        s["figuras"] = [f for f in s["figuras"] if f["id"] != u["figura"]]
    _grow(g, m["palo"])
    for i in u["heads"]:
        _grow(g, hbi[i]["box"])
    for poly in g["polys"][n_polys:]:
        _grow(g, [min(p[0] for p in poly["points"]), min(p[1] for p in poly["points"]), max(p[0] for p in poly["points"]), max(p[1] for p in poly["points"])])
    _refresh(s, g, hbi)
    sh = lambda i: i + 1 if i >= idx else i  # noqa: E731
    for nu in s["numeros"]:
        if nu.get("grupo") != g["id"]:
            continue
        ms = [sh(i) for i in nu.get("members", [])]
        br = nu.get("bracket")
        if br and br[0] - 0.5 * G.SP <= px <= br[2] + 0.5 * G.SP and sh(iE) in ms:
            ms.append(idx)
            nu["heads"] = list(nu["heads"]) + list(u["heads"])
        nu["members"] = sorted(set(ms))
    return {"rule": "extend", "grupo": g["id"], "member": idx, "heads": list(u["heads"]), "from": f"figura {u['figura']}" if u["figura"] else "orphan", "side": side, "beams": n, "_m": m}


def _extend_pass(s: dict, img, changes: list) -> int:
    n = 0
    while img is not None:
        cache: dict = {}
        hbi = G.heads_by_id(s)
        for u in G.candidate_units(s):
            t = G.extend_target(s, u, img, hbi, cache)
            if t is not None:
                changes.append(_extend_one(s, u, t))
                n += 1
                break
        else:
            return n
    return n


def _share_pass(s: dict, changes: list) -> int:
    """a member with no heads whose palo serves the heads of a member of the other direction holds them too (``shared_heads``; the owner of the heads stays); the reader writes them with ``=``"""
    n = 0
    for g, k, ids, src in G.share_targets(s):
        m = g["members"][k]
        m["heads"] = list(ids)
        m["shared_heads"] = list(ids)
        for nu in s["numeros"]:
            if nu.get("grupo") == g["id"] and k in nu.get("members", []):
                nu["heads"] = list(nu["heads"]) + list(ids)
        changes.append({"rule": "share", "grupo": g["id"], "member": k, "heads": list(ids), "from": f"member {src[0]}.{src[1]}", "_m": m})
        n += len(ids)
    return n


def _bridge_one(s: dict, t: dict) -> dict:
    """a new member in the grupo of N at M's x: the chord's second palo (heads shared with M), the beam piece as polys, the counts by the ink; N's facing count"""
    g, N, M, idx, up, x, ye, step, n = t["g"], t["N"], t["M"], t["idx"], t["up"], t["x"], t["y_end"], t["dir"], t["n"]
    hbi = G.heads_by_id(s)
    ys = [G.ctr(hbi[i]["box"])[1] for i in t["heads"]]
    palo, tip = ([x - 2, ye, x + 2, max(ys)], [x, ye]) if up else ([x - 2, min(ys), x + 2, ye], [x, ye])
    m = {"palo": [round(v, 1) for v in palo], "up": up, "tip": [round(v, 1) for v in tip], "heads": list(t["heads"]), "left": n if step < 0 else 0, "right": n if step > 0 else 0,
         "figure": FIGURE.get(n, 64), "score": min(N["score"], M["score"]), "inferred": "bridge", "shared_heads": list(t["heads"])}
    xN = t["xN"]
    xa, xb = (x - 2, xN + 2) if step > 0 else (xN - 2, x + 2)
    n_polys = len(g["polys"])
    for k, (top, bot) in enumerate(t["runs"]):
        f = lambda xp: t["slope"] * (xp - t["x_in"])  # noqa: E731
        g["polys"].append({"level": k + 1, "stub": k + 1 > t["n_mid"], "points": [[round(xa, 1), round(top + f(xa), 1)], [round(xb, 1), round(top + f(xb), 1)], [round(xb, 1), round(bot + f(xb), 1)], [round(xa, 1), round(bot + f(xa), 1)]]})
    if step > 0:
        N["left"] = max(N.get("left", 0), t["n_mid"])
    else:
        N["right"] = max(N.get("right", 0), t["n_mid"])
    g["members"].insert(idx, m)
    _grow(g, m["palo"])
    for poly in g["polys"][n_polys:]:
        _grow(g, [min(p[0] for p in poly["points"]), min(p[1] for p in poly["points"]), max(p[0] for p in poly["points"]), max(p[1] for p in poly["points"])])
    _refresh(s, g, hbi)
    for nu in s["numeros"]:
        if nu.get("grupo") == g["id"]:
            nu["members"] = sorted(i + 1 if i >= idx else i for i in nu.get("members", []))
    return {"rule": "bridge", "grupo": g["id"], "member": idx, "heads": list(t["heads"]), "from": f"member {t['M_g']['id']}.{t['M_g']['members'].index(M)}", "beams": n, "_m": m}


def _bridge_pass(s: dict, img, changes: list) -> int:
    n = 0
    while img is not None:
        ts = G.bridge_targets(s, img)
        if not ts:
            return n
        changes.append(_bridge_one(s, ts[0]))
        n += 1
    return n


def _join_pass(s: dict, changes: list) -> int:
    n = 0
    while True:
        for u in G.candidate_units(s):  # by x: left to right
            tgt = G.join_target(s, u)
            if tgt is not None:
                changes.append(_join_one(s, u, tgt))
                n += 1
                break
        else:
            return n


def apply(scene: dict, img=None, on: dict | None = None):
    """-> (the scene with the grupos fix applied, the changes [{"rule", "grupo", "member", "heads", "from"}]); the input is never changed.
    Order: chord (orphans to existing members), join (units between members -> new members, left to right), chord again (orphans next to the new members)."""
    sw = dict(ON, **(on or {}))
    s = copy.deepcopy(scene)
    changes: list = []
    if sw["share"]:
        _share_pass(s, changes)
    if sw["chord"]:
        _chord_pass(s, img, changes)
    moved = 0
    while True:  # a join can open a gap for an extension and the other way round
        k = (_join_pass(s, changes) if sw["join"] else 0) + (_extend_pass(s, img, changes) if sw["extend"] else 0)
        moved += k
        if not k:
            break
    if moved and sw["chord"]:
        _chord_pass(s, img, changes)
    if sw["bridge"] and _bridge_pass(s, img, changes) and sw["chord"]:
        _chord_pass(s, img, changes)  # the orphans of a chord next to the new palo
    if changes:
        for c in changes:  # the member's index now (later inserts shift it)
            g = next(g for g in s["grupos"] if g["id"] == c["grupo"])
            mm = c.pop("_m")
            c["member"] = next(k for k, m in enumerate(g["members"]) if m is mm)
        s["params"] = dict(s.get("params") or {}, fix_grupos={"version": VERSION, "changes": changes})
    return s, changes


def run(split: str, src: Path, out: Path, on: dict | None = None, only: set | None = None) -> dict:
    out = Path(out)
    if any(out.resolve() == Path(p).resolve() for p in REFUSED + [Path(src)]):
        raise SystemExit("refused: the shared (or source) scenes are not written here")
    idx = json.loads((Path(src) / f"index-{split}.json").read_text())
    ld, cd = out / f"lineas-{split}", out / f"crops-{split}"
    ld.mkdir(parents=True, exist_ok=True)
    cd.mkdir(parents=True, exist_ok=True)
    index = {"lineas": [], "crops": idx["crops"], "version": idx.get("version", A.VERSION), "written": time.strftime("%Y-%m-%d %H:%M:%S")}
    by_linea: dict = {}
    for c, v in idx["crops"].items():
        by_linea.setdefault(v["linea"], []).append(c)
    per_rule: dict = {"join": 0, "chord": 0, "extend": 0, "share": 0, "bridge": 0}
    all_changes, problems = {}, []
    for name in idx["lineas"]:
        if only is not None and name not in only:
            continue
        p = C.linea_path(split, name, Path(src))
        sc = json.loads(p.read_text())
        img = cv2.imread(str(p.with_suffix(".png")), cv2.IMREAD_GRAYSCALE)
        new, ch = apply(sc, img, on)
        shared = {i for g in new["grupos"] for m in g["members"] for i in m.get("shared_heads", [])}
        bad = [b for b in A.check_scene(new) if b not in set(A.check_scene(sc)) and not (b.startswith("head ") and " held by " in b and b.split()[1] in shared)]  # a shared head is held by two members on purpose
        if bad:
            problems.append((name, bad[:5]))
        C.write_scene(new, ld / f"{name}.json", img)
        index["lineas"].append(name)
        if ch:
            all_changes[name] = ch
            for c in ch:
                per_rule[c["rule"]] += len(c["heads"])
        for c in by_linea.get(name, []):
            v = idx["crops"][c]
            old = json.loads((Path(src) / f"crops-{split}" / f"{c}.json").read_text())["image"]
            cs = C.cut_scene(new, c, v["shift"], old["size"], old.get("box_pt"), v.get("ncc"))
            C.write_scene(cs, cd / f"{c}.json")
    (out / f"index-{split}.json").write_text(json.dumps(index))
    return {"lineas": len(index["lineas"]), "per_rule": per_rule, "changes": all_changes, "problems": problems}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--split", default="val", choices=C.SPLITS)
    ap.add_argument("--src", default=str(C.ROOT))
    ap.add_argument("--out", required=True)
    ap.add_argument("--off", default="", help="rules to switch off, comma separated: join,extend,chord,share,bridge")
    a = ap.parse_args(argv)
    off = {x.strip() for x in a.off.split(",") if x.strip()}
    if off - set(ON):
        raise SystemExit(f"unknown rule(s) {sorted(off - set(ON))}")
    t0 = time.perf_counter()
    r = run(a.split, Path(a.src), Path(a.out), {k: False for k in off})
    (Path(a.out) / f"fix-grupos-changes-{a.split}.json").write_text(json.dumps(r["changes"], indent=1))
    print(f"{r['lineas']} líneas, heads moved: join {r['per_rule']['join']}, extend {r['per_rule']['extend']}, share {r['per_rule']['share']}, bridge {r['per_rule']['bridge']}, chord {r['per_rule']['chord']} in {len(r['changes'])} líneas, {time.perf_counter() - t0:.1f}s; problems: {len(r['problems'])}")
    for p in r["problems"][:10]:
        print("  problem", p)
    return 0


if __name__ == "__main__":
    sys.exit(main())
