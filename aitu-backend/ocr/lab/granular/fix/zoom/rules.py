"""The rule checks of the zoom family (3B.4.3: dense passages, small notes with many líneas gruesas), for ``lab/granular/rules/run.py`` (``rules/README.md`` section 1).

``check(scene, reading, boxes)``: the rules run on the línea scene (``scene["_linea"]``) and keep the grupos (and adorno grupos) whose box centre lies in the crop's box (``scene["_box"]``); a violation's
``box`` is in the crop's pixels. Nothing is changed. The truth is never used.

- ``zoom-dup-member``: two members of grupos or adorno grupos with the same palo (centres within 6 px, vertical overlap >= 60 % of the shorter): a duplicate the merge of the tiles' overlap did not resolve.
- ``zoom-beam-pair``: two neighbour members of one grupo whose facing counts of líneas gruesas disagree (``right`` of the first != ``left`` of the second) with no stub (a short línea gruesa) of the
  grupo between their palos, or with no línea gruesa at all between them: the beams between two palos of a grupo are the same beams seen from both sides, so one of the two counts is wrong
  (the fault of the user's words: "fusas read as semicorcheas", "no entiendes los grupos o subgrupos dentro de las notas de adorno").
- ``zoom-figure-count``: a member whose ``figure`` is not the figure of max(left, right) (8, 16, 32, 64 for 1 to 4).
- ``zoom-box-outside``: a palo or head box of a member outside the línea image (a box mapped back from a tile wrongly).
"""

from __future__ import annotations

RULES = {
    "zoom-dup-member": "two grupo members with the same palo (a duplicate of the tiles' overlap)",
    "zoom-beam-pair": "two neighbour members of a grupo whose facing counts of líneas gruesas disagree with no stub between them",
    "zoom-figure-count": "a member whose figure is not that of max(left, right)",
    "zoom-box-outside": "a palo of a member outside the línea image",
}

FIG = {1: 8, 2: 16, 3: 32, 4: 64}
MATCH_DX = 6.0
MATCH_OV = 0.6


def _cx(b):
    return 0.5 * (b[0] + b[2])


def _units(lin: dict):
    """(kind, item) for every grupo and every adorno of kind grupo of the línea"""
    for g in lin.get("grupos", []):
        yield "grupo", g
    for a in lin.get("adornos", []):
        if a.get("kind") == "grupo" and len(a.get("members", [])) >= 2:
            yield "adorno", a


def _in_box(b, box) -> bool:
    x, y = _cx(b), 0.5 * (b[1] + b[3])
    return box[0] <= x <= box[2] and box[1] <= y <= box[3]


def _to_crop(b, shift):
    return [round(b[0] - shift[0], 1), round(b[1] - shift[1], 1), round(b[2] - shift[0], 1), round(b[3] - shift[1], 1)]


def _same_palo(p, q) -> bool:
    if abs(_cx(p) - _cx(q)) > MATCH_DX:
        return False
    ov = min(p[3], q[3]) - max(p[1], q[1])
    short = min(p[3] - p[1], q[3] - q[1])
    return short > 0 and ov >= MATCH_OV * short


def _stub_between(item: dict, xa: float, xb: float) -> bool:
    for pl in item.get("polys", []) or []:
        if not pl.get("stub"):
            continue
        xs = [p[0] for p in pl.get("points", [])]
        if xs and min(xs) < xb and max(xs) > xa:
            return True
    return False


def check(scene: dict, reading: str, boxes: dict | None) -> list[dict]:
    lin = scene.get("_linea") or scene
    box = scene.get("_box") or [0, 0, *lin["image"]["size"]]
    shift = scene.get("_shift") or [0, 0]
    W, H = lin["image"]["size"]
    out: list[dict] = []
    units = [(k, it) for k, it in _units(lin) if _in_box(it["box"], box)]
    mems = [(it["id"], i, m) for _, it in units for i, m in enumerate(it["members"]) if m.get("palo")]
    for a in range(len(mems)):
        for b in range(a + 1, len(mems)):
            if mems[a][0] == mems[b][0] and mems[a][1] == mems[b][1]:
                continue
            if _same_palo(mems[a][2]["palo"], mems[b][2]["palo"]):
                out.append({"rule": "zoom-dup-member", "detail": f"{mems[a][0]}[{mems[a][1]}] and {mems[b][0]}[{mems[b][1]}] share a palo", "box": _to_crop(mems[a][2]["palo"], shift)})
    for kind, it in units:
        ms = it["members"]
        for i, m in enumerate(ms):
            l, r = m.get("left") or 0, m.get("right") or 0
            if max(l, r) in FIG and m.get("figure") != FIG[max(l, r)]:
                out.append({"rule": "zoom-figure-count", "detail": f"{kind} {it['id']} member {i}: {l}/{r} but figure {m.get('figure')}", "box": _to_crop(m["palo"], shift) if m.get("palo") else None})
            p = m.get("palo")
            if p and (p[0] < -2 or p[1] < -2 or p[2] > W + 2 or p[3] > H + 2):
                out.append({"rule": "zoom-box-outside", "detail": f"{kind} {it['id']} member {i}: palo {p} outside {W}x{H}"})
        for i in range(len(ms) - 1):
            a, b = ms[i], ms[i + 1]
            ra, lb = a.get("right") or 0, b.get("left") or 0
            if ra == lb and ra > 0:
                continue
            if not (a.get("palo") and b.get("palo")):
                continue
            xa, xb = _cx(a["palo"]), _cx(b["palo"])
            if min(ra, lb) > 0 and _stub_between(it, xa, xb):
                continue
            x0, x1 = min(a["palo"][0], b["palo"][0]), max(a["palo"][2], b["palo"][2])
            y0, y1 = min(a["palo"][1], b["palo"][1]), max(a["palo"][3], b["palo"][3])
            out.append({"rule": "zoom-beam-pair", "detail": f"{kind} {it['id']} members {i}/{i + 1}: right {ra} vs left {lb}", "box": _to_crop([x0, y0, x1, y1], shift)})
    return out
