"""final4/policy.py: which stored corrections a policy keeps (hand-made annotation; no data of /mnt/ssd2)."""

import json

from aitu_ocr.annotation import parse
from lab.granular.checker import inputs as inp
from lab.granular.final4 import policy as P

WRONG = "ann 1\nctx U=treble L=bass key=0\nU: C4:4 L: C3:4\nU: D4:4\nbar\n"
FIXED = WRONG.replace("D4:4", "E4:4")
FIG = WRONG.replace("C4:4", "C4:8")


def _rec():
    _, ids = inp.listing(parse(WRONG))
    h = lambda col: next(k for k, v in ids.items() if v["column"] == col and v["pentagrama"] == "U")
    cs = [{"op": "place", "head": h(1), "to": "E4"}, {"op": "figure", "head": h(0), "to": "8"}]
    return {"reader": WRONG, "proposed": WRONG, "ids": ids, "cs": cs, "refused": {0}, "effect": ["fix", "none"]}


def test_text_of():
    r = _rec()
    assert P.text_of(r, {"place", "figure"}, False) == FIXED.replace("C4:4", "C4:8")
    assert P.text_of(r, {"place"}, False) == FIXED  # no figure corrections
    assert P.text_of(r, {"place", "figure"}, True) == FIG  # the guard refused the place correction
    assert P.text_of(r, set(), False) == WRONG  # nothing kept: the reader's text
    t = P.kind_table({"x": r})
    assert t["place"]["fix"] == 1 and t["figure"]["none"] == 1
