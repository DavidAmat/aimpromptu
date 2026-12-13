"""The rule checks of the sign family (3B.4.13) for ``lab/granular/rules/run.py`` (``rules/README.md`` section 1).

A sign written on a head of the reading (``#``, ``b``, ``n``, ``x``, ``bb`` in the ``.ann``; ``boxes["heads"]`` names the head) must come from an alteración of the scene. The *sources* of a head are the
alteraciones of the scene whose text is the head's sign and that stand at its left as the reader allows (gap from the sign's right edge to the head's left edge -0.3 .. 4 staff spaces, centre within a space of the
head's centre, a flat's centre half a space lower as the reader does), or that the scene gave to this head (``alteracion["head"]``). Three rules, all about what the code wrote, never about the truth:

- ``sign-across-bar``: the nearest source (smallest gap, in the head's pentagrama) stands across a bar line of the scene (a bar's x between its right edge and the head's left edge): a sign never crosses a bar.
- ``sign-on-overlapped-head``: the only source (in the head's pentagrama; a source that the scene gave to another head is not one) overlaps the head's box by more than ``OVERLAP_PX`` px (it stands on the head, not before it).
- ``sign-without-ink``: the head has no source at all, in any pentagrama (a sign written where the scene has no alteración at its left within the reader's window).

``scene`` is the crop scene (crop pixels, as ``boxes``). Nothing of it is changed.
"""

from __future__ import annotations

from aitu_ocr.annotation import parse

SP = 24.0
GAP = (-0.3, 4.0)  # the reader's window (read.SIGN_GAP_SS)
DY = 1.0  # read.SIGN_DY_SS
FLAT_RISE = 0.55  # read.FLAT_RISE_SS
OVERLAP_PX = 4.0  # "a few px": a sign whose right edge is this far inside the head's box stands on it
SIGN_OF = {"sostenido": "#", "bemol": "b", "becuadro": "n", "doble-sostenido": "x", "doble-bemol": "bb"}

RULES = {
    "sign-across-bar": "a sign is written on a head whose nearest source alteración stands across a bar line",
    "sign-on-overlapped-head": "a sign is written on a head that its only source alteración overlaps (the sign stands on the head)",
    "sign-without-ink": "a sign is written on a head with no alteración of the scene at its left within the reader's window",
}


def _scene_head(scene: dict, h: dict) -> dict | None:
    for s in scene.get("heads") or []:
        if s.get("id") == h.get("id"):
            return s
    hb = h.get("box")
    if not hb:
        return None
    best, bo = None, 0.0
    for s in scene.get("heads") or []:
        b = s.get("box")
        if not b:
            continue
        o = max(0.0, min(hb[2], b[2]) - max(hb[0], b[0])) * max(0.0, min(hb[3], b[3]) - max(hb[1], b[1]))
        if o > bo:
            best, bo = s, o
    return best


def sources(scene: dict, hbox, hid, sign: str) -> list[tuple[float, dict]]:
    """[(gap in px, alteración)] of the alteraciones of the scene that could be the source of ``sign`` on the head (any pentagrama), nearest first"""
    out = []
    for a in scene.get("alteraciones") or []:
        b = a.get("box")
        if not b or SIGN_OF.get(a.get("kind")) != sign:
            continue
        gap = hbox[0] - b[2]
        cy = 0.5 * (b[1] + b[3])
        hcy = 0.5 * (hbox[1] + hbox[3])
        dy = min(abs(hcy - cy), abs(hcy - cy - FLAT_RISE * SP) if sign in ("b", "bb") else 1e9)
        near = GAP[0] * SP <= gap <= GAP[1] * SP and dy <= DY * SP
        if near or (hid is not None and a.get("head") == hid):
            out.append((gap, a))
    out.sort(key=lambda t: abs(t[0]))
    return out


def _bar_between(scene: dict, x0: float, x1: float) -> bool:
    return any(x0 < float(b.get("x", -1e9)) < x1 for b in scene.get("bars") or [])


def check(scene: dict, reading: str, boxes: dict | None) -> list[dict]:
    if not boxes:
        return []
    try:
        ann = parse(reading)
    except Exception:  # noqa: BLE001 - a reading that does not parse has no sign to check
        return []
    signs = {}
    for col in ann.columns:
        for part, us in col.parts.items():
            for k, u in enumerate(us):
                for j, h in enumerate(u.heads):
                    signs[(col.line - 1, part, k, j)] = h.sign
    out = []
    for h in boxes.get("heads") or []:
        hb = h.get("box")
        sign = signs.get((h.get("line"), h.get("part"), h.get("unit"), h.get("head")))
        if not hb or not sign:
            continue
        sh = _scene_head(scene, h)
        pent = sh.get("pentagrama") if sh else None
        src = sources(scene, hb, h.get("id"), sign)
        base = {"box": [round(v, 1) for v in hb], "line": h.get("line"), "head": h.get("id")}
        if not src:
            out.append({"rule": "sign-without-ink", "detail": f"{sign} on {h.get('id')} {h.get('name')}: no alteración at its left", **base})
            continue
        own = [(g, a) for g, a in src if pent is None or a.get("pentagrama") == pent]
        if not own:
            continue  # a source of another pentagrama only (ledger lines between two staffs): not one of these rules
        own = [(g, a) for g, a in own if a.get("head") in (None, h.get("id"))] or own  # a sign the scene gave to another head is a weaker source
        g, a = own[0]
        if _bar_between(scene, a["box"][2], hb[0]):
            out.append({"rule": "sign-across-bar", "detail": f"{sign} on {h.get('id')} {h.get('name')}: {a.get('id')} stands across a bar line ({g / SP:.2f} spaces)", "alteracion": a.get("id"), **base})
        if len(own) == 1 and a["box"][2] - hb[0] > OVERLAP_PX:
            out.append({"rule": "sign-on-overlapped-head", "detail": f"{sign} on {h.get('id')} {h.get('name')}: {a.get('id')} overlaps its box by {-g:.1f} px", "alteracion": a.get("id"), **base})
    return out
