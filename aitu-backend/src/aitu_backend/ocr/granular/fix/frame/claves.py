# Copied from aitu-backend/ocr/lab/granular/fix/frame/claves.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""The claves and the armadura printed at the START of a línea that the claves detector dropped -> restored (3B.4.14, post hoc ``scene JSON in -> scene JSON out``).

``det/claves/rules.check_clave_place`` drops a clave 'before-the-pentagrama' when its centre is less than one space right of the staff's ``x0``. When the segmenter began the staff right of the clef's
left edge (gtrain rachmaninoff pc_no3 p0021 l5: x0 40, the clefs at 26..97), BOTH clefs of the línea start are dropped; the armadura then has no clave before it (``rules.anchored``) and its signs are dropped
'unanchored' (``dropped`` holds the sign boxes with no kind) and the Alteraciones detector read them as the alteraciones of the first notes. The reader then writes no ``clef U treble`` / ``key 1b`` at the
línea start (it even took the later clefs for the first ones). A BRACE (a tall thin stroke left of the staff; mozart sonatas p0038 l3, schumman works p0095 l5, klavierstucke p0073 l3) is dropped by the same
rule and must stay dropped.

The step: a clave dropped with ``rule == 'before-the-pentagrama'`` alone (nothing else wrong: no 'too-small') whose RIGHT edge reaches ``RIGHT`` spaces over the staff's ``x0`` is a clave that starts at the
línea's edge, not a brace (a brace ends before the staff's first line starts). Only such a línea is read again: the claves detector (the scene's own runs, CPU) with
``det.claves.rules.BEFORE_RIGHT = RIGHT`` (the rule's switch, off by default: a brace never reaches into the staff), and what the second read gives is merged in:
  * a clave of the second read that is one of those dropped boxes (IoU >= 0.5) and scores >= 0.4 (the scene's threshold) is added to ``claves`` (ids ``c0..`` by x again), its drop removed;
  * an armadura of the second read that holds a sign the scene dropped 'unanchored' (IoU >= 0.5 with its box) replaces the scene's armaduras it overlaps in that pentagrama; those drops are removed;
  * an alteración of the scene that overlaps a restored armadura's sign (``conflicts.is_armadura_sign``) is no alteración: it goes to ``dropped`` with why 'armadura', as ``assemble`` does.
A línea with no such drop is returned as it is (no network run). ``ON = False`` returns the scene unchanged; the input is never changed; what was restored is in ``info`` and
``scene["params"]["claves_restored"]``.
"""

from __future__ import annotations

import copy

ON = True
RIGHT = 1.5  # spaces: a dropped clave reaching this far over the staff's x0 is no brace
DEVICE = "cpu"
RUN = "r3,r4"  # assemble.RUNS["claves"]
THR_CLAVE = 0.4  # assemble.THR["claves"]
THR_ARM = 0.4  # assemble.THR["armaduras"]
SAME = 0.5  # IoU of a box of the second read with a dropped one

_DET: dict = {}


def _iou(a, b) -> float:
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    i = w * h
    return i / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - i)


def _detector():
    if DEVICE not in _DET:
        from ...det.claves.predict import Detector  # noqa: PLC0415 (torch only when a línea needs it)

        _DET[DEVICE] = Detector(RUN, DEVICE)
    return _DET[DEVICE]


def candidates(scene: dict, staffs) -> list[dict]:
    """the entries of ``scene["dropped"]`` that are a clave dropped only for standing 'before-the-pentagrama' and that reach ``RIGHT`` spaces over the staff's x0"""
    out = []
    for d in scene.get("dropped") or []:
        if d.get("detector") != "claves" or d.get("item") != "clave" or d.get("why") != "before-the-pentagrama" or not d.get("box"):
            continue
        b = d["box"]
        cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        best = None
        for st in staffs:
            if st.x0 - 8 <= cx <= st.x1 + 8:
                t, bt = st.top(cx), st.bot(cx)
                dist = 0.0 if t <= cy <= bt else min(abs(cy - t), abs(cy - bt))
                if dist <= 3.5 * (bt - t) / 4 and (best is None or dist < best[0]):
                    best = (dist, st)
        if best is not None and b[2] >= best[1].x0 + RIGHT * max(1.0, best[1].sp(cx)):
            out.append(d)
    return out


def apply(scene: dict, img=None, on: bool | None = None):
    if not (ON if on is None else on) or img is None:
        return scene, {}
    from ...scene.ledger_posthoc import staffs_of  # noqa: PLC0415

    staffs = staffs_of(scene, img.shape[1])
    cand = candidates(scene, staffs)
    if not cand:
        return scene, {}
    from ...det.claves import rules as R  # noqa: PLC0415
    from ...scene import conflicts as K  # noqa: PLC0415

    old = R.BEFORE_RIGHT
    R.BEFORE_RIGHT = RIGHT
    try:
        det = _detector().detect(img, staffs)
    finally:
        R.BEFORE_RIGHT = old
    s = copy.deepcopy(scene)
    cand = candidates(s, staffs)  # the entries of the copy (the ones removed from its ``dropped`` below)
    done_drops: list = []
    added_claves = []
    for c in det["claves"]:
        if c["score"] < THR_CLAVE:
            continue
        dd = next((d for d in cand if _iou(d["box"], c["box"]) >= SAME), None)
        if dd is None or any(q.get("pentagrama") == c["pentagrama"] and _iou(q["box"], c["box"]) >= 0.3 for q in s["claves"]):
            continue
        added_claves.append({"id": "", "box": c["box"], "kind": c["kind"], "small": bool(c.get("small", False)), "pentagrama": c.get("pentagrama"), "score": round(float(c["score"]), 4)})
        done_drops.append(dd)
    if not added_claves:
        return scene, {}
    s["claves"] = sorted(s["claves"] + added_claves, key=lambda c: c["box"][0])
    for n, c in enumerate(s["claves"]):
        c["id"] = f"c{n}"
    pents = {c["pentagrama"] for c in added_claves}
    # the armaduras that the clave anchors: those of the second read that hold a sign the scene dropped 'unanchored'
    unanch = [d for d in s["dropped"] if d.get("detector") == "claves" and d.get("item") == "signo" and d.get("why") == "unanchored" and d.get("box")]
    added_arms = []
    for a in det["armaduras"]:
        if a["score"] < THR_ARM or a.get("pentagrama") not in pents:
            continue
        hit = [d for d in unanch if any(_iou(d["box"], sg["box"]) >= SAME for sg in a["signs"])]
        if not hit:
            continue
        s["armaduras"] = [q for q in s["armaduras"] if not (q.get("pentagrama") == a.get("pentagrama") and _iou(q["box"], a["box"]) > 0)]
        s["armaduras"].append({"box": a["box"], "kind": a["kind"], "count": a.get("count"), "signs": [{"box": sg["box"], "kind": sg["kind"]} for sg in a["signs"]],
                               "pentagrama": a.get("pentagrama"), "score": round(float(a["score"]), 4)})
        added_arms.append(a)
        done_drops += hit
    s["armaduras"].sort(key=lambda q: q["box"][0])
    gone = {id(d) for d in done_drops}
    s["dropped"] = [d for d in s["dropped"] if id(d) not in gone]
    sign_boxes = [sg["box"] for a in added_arms for sg in a["signs"]] + [a["box"] for a in added_arms]
    alts, moved = [], []
    for al in s["alteraciones"]:
        if sign_boxes and K.is_armadura_sign(al["box"], sign_boxes):
            s["dropped"].append({"detector": "scene", "item": "alteracion", "why": "armadura", "box": al["box"], "score": al.get("score")})
            moved.append(al.get("id"))
        else:
            alts.append(al)
    s["alteraciones"] = alts
    info = {"claves": [(c["kind"], c["pentagrama"], c["box"]) for c in added_claves], "armaduras": [(a["kind"], a["count"], a["pentagrama"], a["box"]) for a in added_arms], "alteraciones_dropped": moved}
    s["params"] = dict(s.get("params") or {}, claves_restored=info)
    return s, info
