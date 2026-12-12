"""The scene as the reader sees it: load, check, and small geometry helpers (no reader logic here).

The contract is `lab/granular/scene/README.md` section 3. `check_scene` is run on every perfect scene
(`perfect.py`) and may be run on a real one.
"""

from __future__ import annotations

import json
from pathlib import Path

TOP_LISTS = (
    "staffs",
    "compases",
    "bars",
    "heads",
    "grupos",
    "figuras",
    "adornos",
    "orphans",
    "silencios",
    "alteraciones",
    "puntillos",
    "numeros",
    "claves",
    "armaduras",
    "octavas",
    "trinos",
)
OWNERS = ("grupo", "figura", "adorno", "orphan")
SIGN_KINDS = ("sostenido", "bemol", "becuadro", "doble-sostenido", "doble-bemol")
SILENCIO_KINDS = ("redonda-o-blanca", "negra", "corchea", "semicorchea", "fusa-o-mas-corta")
BOX_TOL = 1.0  # pixels a box may stick out of the image


def load(path) -> dict:
    return json.loads(Path(path).read_text())


# ------------------------------------------------------------------ geometry


def staff_y(scene: dict, pentagrama: int, x: float, line: int) -> float:
    """The y of staff line `line` (0 = top line .. 4 = bottom line) of `pentagrama` at pixel `x`.

    `staffs[].lines` are samples `[x, y0, y1, y2, y3, y4]` (every 32 px); linear between samples, extended
    linearly beyond the first and the last."""
    rows = scene["staffs"][pentagrama]["lines"]
    if len(rows) == 1:
        return float(rows[0][1 + line])
    if x <= rows[0][0]:
        a, b = rows[0], rows[1]
    elif x >= rows[-1][0]:
        a, b = rows[-2], rows[-1]
    else:
        lo, hi = 0, len(rows) - 1
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if rows[mid][0] <= x:
                lo = mid
            else:
                hi = mid
        a, b = rows[lo], rows[hi]
    dx = b[0] - a[0]
    t = 0.0 if dx == 0 else (x - a[0]) / dx
    return a[1 + line] + t * (b[1 + line] - a[1 + line])


def staff_space(scene: dict, pentagrama: int, x: float) -> float:
    """The distance between two staff lines of `pentagrama` at `x`."""
    return (staff_y(scene, pentagrama, x, 4) - staff_y(scene, pentagrama, x, 0)) / 4.0


def place_y(scene: dict, pentagrama: int, x: float, place: int) -> float:
    """The y of a place (half spaces from the bottom line, 0 = bottom line, 8 = top line) at `x`."""
    bottom = staff_y(scene, pentagrama, x, 4)
    return bottom - place * staff_space(scene, pentagrama, x) / 2.0


def box_center(box) -> tuple[float, float]:
    return (box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0


# ------------------------------------------------------------------ the check


def _is_num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _is_box(v) -> bool:
    return isinstance(v, (list, tuple)) and len(v) == 4 and all(_is_num(t) for t in v) and v[0] <= v[2] and v[1] <= v[3]


def check_scene(scene: dict) -> list[str]:
    """The faults of a scene against the contract, as a list of texts (empty when it is fine).

    Checks: the fields present and typed; ids unique; every head in exactly one owner (a grupo member, a figura, an
    adorno member or the orphans) except a head in two grupo members; every referenced id exists; every pentagrama
    index valid; every box a well formed box inside the image."""
    errs: list[str] = []

    def err(msg):
        if len(errs) < 200:
            errs.append(msg)

    if not isinstance(scene, dict):
        return ["scene is not an object"]
    image = scene.get("image")
    if not isinstance(image, dict):
        return ["image missing"]
    size = image.get("size")
    if not (isinstance(size, (list, tuple)) and len(size) == 2 and all(_is_num(v) and v > 0 for v in size)):
        return ["image.size is not [w, h]"]
    for k in ("kind", "id"):
        if k not in image:
            err(f"image.{k} missing")
    if image.get("kind") not in ("linea", "crop"):
        err("image.kind is not linea or crop")
    W, H = size
    for name in TOP_LISTS:
        if not isinstance(scene.get(name), list):
            err(f"{name} missing or not a list")
    if errs:
        return errs

    def inside(label, box):
        if not _is_box(box):
            err(f"{label}: bad box {box!r}")
            return
        if box[0] < -BOX_TOL or box[1] < -BOX_TOL or box[2] > W + BOX_TOL or box[3] > H + BOX_TOL:
            err(f"{label}: box {box} outside the image {W}x{H}")

    def opt_box(label, box):
        if box is not None:
            inside(label, box)

    # staffs
    nst = len(scene["staffs"])
    if nst == 0:
        err("no staffs")
    for i, st in enumerate(scene["staffs"]):
        if st.get("index") != i:
            err(f"staffs[{i}].index is {st.get('index')!r}")
        lines = st.get("lines")
        if not (isinstance(lines, list) and lines and all(isinstance(r, list) and len(r) == 6 and all(_is_num(v) for v in r) for r in lines)):
            err(f"staffs[{i}].lines is not [[x, y0..y4], ...]")
        elif any(not (r[1] < r[2] < r[3] < r[4] < r[5]) for r in lines):
            err(f"staffs[{i}].lines not increasing top to bottom")
        if not isinstance(st.get("small"), bool):
            err(f"staffs[{i}].small is not a bool")

    def pent(label, p):
        if not (isinstance(p, int) and not isinstance(p, bool) and 0 <= p < nst):
            err(f"{label}: pentagrama {p!r} invalid")

    # bars and compases
    for i, b in enumerate(scene["bars"]):
        if not _is_num(b.get("x")):
            err(f"bars[{i}].x missing")
        if not isinstance(b.get("kind"), str):
            err(f"bars[{i}].kind missing")
    nb = len(scene["bars"])
    for i, c in enumerate(scene["compases"]):
        for k in ("x0", "x1"):
            if not _is_num(c.get(k)):
                err(f"compases[{i}].{k} missing")
        for k in ("left", "right"):
            if not (isinstance(c.get(k), int) and 0 <= c[k] < nb):
                err(f"compases[{i}].{k} is not a bar index")

    # heads
    heads = {}
    for i, h in enumerate(scene["heads"]):
        hid = h.get("id")
        if not isinstance(hid, str) or hid in heads:
            err(f"heads[{i}]: id {hid!r} missing or duplicated")
            continue
        heads[hid] = h
        inside(f"head {hid}", h.get("box"))
        pent(f"head {hid}", h.get("pentagrama"))
        if not (isinstance(h.get("place"), int) and not isinstance(h.get("place"), bool)):
            err(f"head {hid}: place is not an int")
        if h.get("hollow") not in (True, False, None):
            err(f"head {hid}: hollow is not a bool or null")
        if not isinstance(h.get("small"), bool):
            err(f"head {hid}: small is not a bool")
        if h.get("owner") not in OWNERS:
            err(f"head {hid}: owner {h.get('owner')!r}")

    def ids_of(label, v, kind_list):
        out = []
        for item in v:
            if item not in kind_list:
                err(f"{label}: unknown head id {item!r}")
            else:
                out.append(item)
        return out

    refs: dict[str, list[tuple[str, str]]] = {hid: [] for hid in heads}
    seen_ids: dict[str, set] = {}

    def uniq(listname, items):
        s = seen_ids.setdefault(listname, set())
        for it in items:
            iid = it.get("id")
            if not isinstance(iid, str) or iid in s:
                err(f"{listname}: id {iid!r} missing or duplicated")
            s.add(iid)

    # grupos
    uniq("grupos", scene["grupos"])
    for g in scene["grupos"]:
        gid = g.get("id")
        inside(f"grupo {gid}", g.get("box"))
        if not (isinstance(g.get("members"), list) and g["members"]):
            err(f"grupo {gid}: no members")
            continue
        for p in g.get("pentagramas", []):
            pent(f"grupo {gid}", p)
        for mi, m in enumerate(g["members"]):
            lab = f"grupo {gid} member {mi}"
            opt_box(lab + " palo", m.get("palo"))
            if not isinstance(m.get("up"), bool):
                err(f"{lab}: up is not a bool")
            if m.get("figure") not in (8, 16, 32, 64):
                err(f"{lab}: figure {m.get('figure')!r}")
            if not (isinstance(m.get("heads"), list) and m["heads"]):
                err(f"{lab}: no heads")
                continue
            for hid in ids_of(lab, m["heads"], heads):
                refs[hid].append(("grupo", gid))
    # figuras
    uniq("figuras", scene["figuras"])
    for f in scene["figuras"]:
        fid = f.get("id")
        inside(f"figura {fid}", f.get("box"))
        opt_box(f"figura {fid} palo", f.get("palo"))
        pent(f"figura {fid}", f.get("pentagrama"))
        if f.get("figure") not in (1, 2, 4, 8, 16, 32, 64):
            err(f"figura {fid}: figure {f.get('figure')!r}")
        if not (isinstance(f.get("heads"), list) and f["heads"]):
            err(f"figura {fid}: no heads")
            continue
        for hid in ids_of(f"figura {fid}", f["heads"], heads):
            refs[hid].append(("figura", fid))
    # adornos
    uniq("adornos", scene["adornos"])
    for a in scene["adornos"]:
        aid = a.get("id")
        inside(f"adorno {aid}", a.get("box"))
        pent(f"adorno {aid}", a.get("pentagrama"))
        if a.get("kind") not in ("figura", "grupo"):
            err(f"adorno {aid}: kind {a.get('kind')!r}")
        if not (isinstance(a.get("members"), list) and a["members"]):
            err(f"adorno {aid}: no members")
            continue
        for mi, m in enumerate(a["members"]):
            lab = f"adorno {aid} member {mi}"
            opt_box(lab + " palo", m.get("palo"))
            if not (isinstance(m.get("heads"), list) and m["heads"]):
                err(f"{lab}: no heads")
                continue
            for hid in ids_of(lab, m["heads"], heads):
                refs[hid].append(("adorno", aid))
    # orphans
    for hid in ids_of("orphans", scene["orphans"], heads):
        refs[hid].append(("orphan", hid))

    for hid, r in refs.items():
        owner = heads[hid].get("owner")
        if len(r) == 0:
            err(f"head {hid} has no owner")
        elif len(r) == 1:
            if r[0][0] != owner:
                err(f"head {hid}: owner {owner!r} but it is in {r[0]}")
        elif len(r) == 2 and r[0][0] == "grupo" and r[1][0] == "grupo" and r[0][1] != r[1][1]:
            pass  # a head on two stems of two grupos (the `=` of the format)
        else:
            err(f"head {hid} is in {len(r)} owners: {r}")
        of = heads[hid].get("of")
        if owner != "orphan" and of is not None and of not in {x[1] for x in r}:
            err(f"head {hid}: of {of!r} is not among its owners {r}")

    # the other lists
    uniq("silencios", scene["silencios"])
    sil_ids = {s["id"] for s in scene["silencios"] if "id" in s}
    for s in scene["silencios"]:
        inside(f"silencio {s.get('id')}", s.get("box"))
        opt_box(f"silencio {s.get('id')} puntillo", s.get("puntillo"))
        pent(f"silencio {s.get('id')}", s.get("pentagrama"))
        if s.get("kind") not in SILENCIO_KINDS:
            err(f"silencio {s.get('id')}: kind {s.get('kind')!r}")
    uniq("alteraciones", scene["alteraciones"])
    for a in scene["alteraciones"]:
        lab = f"alteracion {a.get('id')}"
        inside(lab, a.get("box"))
        pent(lab, a.get("pentagrama"))
        if a.get("kind") not in SIGN_KINDS:
            err(f"{lab}: kind {a.get('kind')!r}")
        if a.get("head") is not None and a["head"] not in heads:
            err(f"{lab}: head {a['head']!r} unknown")
    for i, p in enumerate(scene["puntillos"]):
        lab = f"puntillos[{i}]"
        inside(lab, p.get("box"))
        pent(lab, p.get("pentagrama"))
        if p.get("order") not in (1, 2):
            err(f"{lab}: order {p.get('order')!r}")
        if p.get("of") not in ("nota", "silencio"):
            err(f"{lab}: of {p.get('of')!r}")
        if p.get("head") is not None and p["head"] not in heads:
            err(f"{lab}: head {p['head']!r} unknown")
        if p.get("silencio") is not None and p["silencio"] not in sil_ids:
            err(f"{lab}: silencio {p['silencio']!r} unknown")
    grupo_ids = {g["id"] for g in scene["grupos"] if "id" in g} | {a["id"] for a in scene["adornos"] if "id" in a}
    for i, n in enumerate(scene["numeros"]):
        lab = f"numeros[{i}]"
        inside(lab, n.get("box"))
        opt_box(lab + " bracket", n.get("bracket"))
        pent(lab, n.get("pentagrama"))
        if not isinstance(n.get("n"), int):
            err(f"{lab}: n is not an int")
        if n.get("grupo") is not None and n["grupo"] not in grupo_ids:
            err(f"{lab}: grupo {n['grupo']!r} unknown")
    uniq("claves", scene["claves"])
    for c in scene["claves"]:
        inside(f"clave {c.get('id')}", c.get("box"))
        pent(f"clave {c.get('id')}", c.get("pentagrama"))
        if c.get("kind") not in ("clave-de-sol", "clave-de-fa"):
            err(f"clave {c.get('id')}: kind {c.get('kind')!r}")
    for i, a in enumerate(scene["armaduras"]):
        lab = f"armaduras[{i}]"
        inside(lab, a.get("box"))
        pent(lab, a.get("pentagrama"))
        if a.get("kind") not in ("sostenidos", "bemoles", "becuadros"):
            err(f"{lab}: kind {a.get('kind')!r}")
        if not isinstance(a.get("count"), int):
            err(f"{lab}: count is not an int")
        for sg in a.get("signs", []) or []:
            inside(lab + " sign", sg.get("box"))
    for i, o in enumerate(scene["octavas"]):
        lab = f"octavas[{i}]"
        pent(lab, o.get("pentagrama"))
        if o.get("kind") not in ("8va", "8vb", "15ma", "15mb"):
            err(f"{lab}: kind {o.get('kind')!r}")
        if not (_is_num(o.get("x0")) and _is_num(o.get("x1")) and o["x0"] <= o["x1"]):
            err(f"{lab}: x0, x1 missing")
        for k in ("has_start", "has_end"):
            if not isinstance(o.get(k), bool):
                err(f"{lab}: {k} is not a bool")
        opt_box(lab + " numero", o.get("numero"))
        opt_box(lab + " linea", o.get("linea"))
    for i, t in enumerate(scene["trinos"]):
        lab = f"trinos[{i}]"
        inside(lab, t.get("box"))
        opt_box(lab + " wave", t.get("wave"))
        pent(lab, t.get("pentagrama"))
        if t.get("kind") not in ("tr", "zigzag", "tr-zigzag"):
            err(f"{lab}: kind {t.get('kind')!r}")
        if t.get("head") is not None and t["head"] not in heads:
            err(f"{lab}: head {t['head']!r} unknown")
        if t.get("alteracion") is not None:
            inside(lab + " alteracion", t["alteracion"].get("box"))
    return errs
