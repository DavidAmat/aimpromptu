"""The rule check of the heads family (3B.4.10): the user's hard rule 10 of round 2, "two heads of a second in a chord are two heads", as code for ``lab/granular/rules/run.py`` (``rules/README.md`` section 1).

Computed on the crop scene (``scene``: crop pixels; one chord = a grupo member (one stem), a figura or an adorno member, as ``fix/heads/step.units_of``) and, for the reading, on ``boxes["heads"]``:

- ``second-one-place``: two heads of a chord stand a second apart in the print (side by side, centres half a space apart: ``step.seconds``) and the scene gives them the SAME place. The reader writes a note
  once, so the reading loses a head: the violation says in ``lost`` whether a head of the pair is missing from the reading's boxes (the reading wrote one of the two ids only, or none of them);
- ``second-wrong-step``: the same pair whose places differ by two or more (or the lower one is the higher): a second is one step;
- ``head-box-two-heads``: a head box (not small) at least ``BOX_TALL`` spaces tall, which holds two heads: a head is one space and a bit, two heads a second apart 1.5 and more. Scene-6 has none (the boxes stop at 1.54);
  the rule watches a future step that merges or splits boxes.

Nothing of ``scene`` is changed; the truth is never used.
"""

from __future__ import annotations

from . import step as ST

SP = 24.0
BOX_TALL = 1.6  # a head box this tall (spaces) is more than one head

RULES = {
    "second-one-place": "two heads of a second in a chord read at one place (the reader writes one note)",
    "second-wrong-step": "two heads of a second in a chord whose places are not one step apart",
    "head-box-two-heads": f"a head box at least {BOX_TALL} spaces tall holds two heads",
}


def check(scene: dict, reading: str, boxes: dict | None) -> list[dict]:
    out = []
    ids = {h["id"] for h in (boxes or {}).get("heads", [])} if boxes else None
    # a pair of the scene: a head of the reading is a head id of the boxes (the reader writes the ids of the heads it wrote)
    for kind, uid, up, lo, dx, dy in ST.seconds(scene):
        dp = up["place"] - lo["place"]
        if dp == 1:
            continue
        lost = None if ids is None else sum(1 for h in (up, lo) if h["id"] not in ids)
        rule = "second-one-place" if dp == 0 else "second-wrong-step"
        out.append({"rule": rule, "detail": f"{kind} {uid}: heads {up['id']} (place {up['place']}) and {lo['id']} (place {lo['place']}) are a second apart in the print (dx {dx} spaces, dy {dy} half spaces)"
                    + ("" if lost is None else f"; the reading lost {lost} of the two"),
                    "box": [min(up["box"][0], lo["box"][0]), min(up["box"][1], lo["box"][1]), max(up["box"][2], lo["box"][2]), max(up["box"][3], lo["box"][3])],
                    "heads": [up["id"], lo["id"]], "places": [up["place"], lo["place"]], "lost": lost})
    for h in scene.get("heads", []):
        b = h["box"]
        if not h.get("small") and (b[3] - b[1]) / SP >= BOX_TALL:
            out.append({"rule": "head-box-two-heads", "detail": f"head {h['id']} box is {(b[3] - b[1]) / SP:.2f} spaces tall", "box": list(b), "heads": [h["id"]]})
    return out
