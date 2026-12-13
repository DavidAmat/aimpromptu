"""3B.4.13 small alteraciones step (``lab.granular.fix.signs.small``): the geometry on made-up scenes (candidates, the choice of the kind, the size range, the rule checks), the switch off, the input never
changed, and a real scene-7 gval línea with no candidate left byte-identical (CPU only; the network is replaced by made-up reads in the made-up scenes)."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from lab.granular.fix.signs import small as S

S7 = Path("/mnt/ssd2/aimpromptu/ocr/granular/scene7")
SP = 24.0
Y0 = 100.0


def staff(index=0, y0=Y0, x1=800.0):
    ys = [y0 + SP * k for k in range(5)]
    return {"index": index, "role": "single", "x0": 0.0, "x1": x1, "lines": [[0.0] + ys, [x1] + ys]}


def head(i, x, cy, pent=0, w=20.0):
    return {"id": i, "box": [x, cy - 8, x + w, cy + 8], "pentagrama": pent, "place": 4, "hollow": False, "small": True, "score": 0.9, "owner": "grupo", "of": "g0", "why": None}


def drop(box, score=0.7, why="size", detector="alteraciones"):
    return {"detector": detector, "item": "alteracion", "why": why, "box": list(box), "score": score}


def alt(i, box, kind="sostenido", hid=None):
    return {"id": i, "box": list(box), "kind": kind, "small": False, "parens": False, "pentagrama": 0, "place": 4, "head": hid, "score": 0.9}


def scene(**kw):
    s = {"version": "t", "staffs": [staff()], "heads": [], "alteraciones": [], "armaduras": [], "dropped": [], "params": {}}
    s.update(kw)
    return s


def image(box=None, W=800, H=400):
    """white page, five staff lines (3 px), a black blob where the sign is"""
    img = np.full((H, W), 255, np.uint8)
    for k in range(5):
        y = int(Y0 + SP * k)
        img[y - 1 : y + 2, :] = 0
    if box is not None:
        x0, y0, x1, y1 = (int(round(v)) for v in box)
        img[y0:y1, x0:x1] = 0
    return img


# the sign sits left of the head at y 148 (the middle line is 148): a small sharp 14 x 28 px
BOX = [300.0, 134.0, 314.0, 162.0]
HEAD = head("h0", 320.0, 148.0)


def staffs_of(sc):
    return S._staffs(sc, 800)


# ------------------------------------------------------------------------------------------------------------------------------ candidates


def test_candidate_left_of_a_head():
    sc = scene(heads=[HEAD], dropped=[drop(BOX)])
    c = S.candidates(sc, staffs_of(sc))
    assert [(x["drop"], x["head"], x["pent"]) for x in c] == [(0, "h0", 0)]


@pytest.mark.parametrize("why,detector", [("on-armadura", "alteraciones"), ("empty", "alteraciones"), ("size", "figuras")])
def test_only_size_drops_of_the_alteraciones_detector(why, detector):
    sc = scene(heads=[HEAD], dropped=[drop(BOX, why=why, detector=detector)])
    assert S.candidates(sc, staffs_of(sc)) == []


def test_head_too_far_or_too_low_or_signed():
    far = scene(heads=[head("h0", 360.0, 148.0)], dropped=[drop(BOX)])
    assert S.candidates(far, staffs_of(far)) == []  # (360 - 314) / 24 = 1.9 spaces
    low = scene(heads=[head("h0", 320.0, 190.0)], dropped=[drop(BOX)])
    assert S.candidates(low, staffs_of(low)) == []
    behind = scene(heads=[head("h0", 280.0, 148.0)], dropped=[drop(BOX)])
    assert S.candidates(behind, staffs_of(behind)) == []  # the head is at the left of the box
    signed = scene(heads=[HEAD], alteraciones=[alt("al0", [200, 134, 214, 162], hid="h0")], dropped=[drop(BOX)])
    assert S.candidates(signed, staffs_of(signed)) == []


def test_a_kept_sign_on_the_box_blocks_it():
    sc = scene(heads=[HEAD], alteraciones=[alt("al0", [298, 130, 316, 166])], dropped=[drop(BOX)])
    assert S.candidates(sc, staffs_of(sc)) == []


def test_one_candidate_a_head_the_best_score():
    sc = scene(heads=[HEAD], dropped=[drop([296, 134, 308, 162], 0.3), drop(BOX, 0.8)])
    c = S.candidates(sc, staffs_of(sc))
    assert len(c) == 1 and c[0]["drop"] == 1


def test_low_scores_are_not_read():
    sc = scene(heads=[HEAD], dropped=[drop(BOX, 0.01)])
    assert S.candidates(sc, staffs_of(sc)) == []


# ------------------------------------------------------------------------------------------------------------------------------ the kind


def rd(z, kind, score, box=BOX):
    return {"zoom": z, "kind": kind, "score": score, "box": list(box)}


def test_choose_needs_score_and_votes():
    assert S.choose([rd(1.35, "sostenido", 0.8), rd(1.7, "sostenido", 0.4)])[0] == "sostenido"
    assert S.choose([rd(1.35, "sostenido", 0.8), rd(1.7, "sostenido", 0.1)]) is None  # one vote
    assert S.choose([rd(1.35, "sostenido", 0.45), rd(1.7, "sostenido", 0.4), rd(2.0, "sostenido", 0.35)]) is None  # best score under min_score
    assert S.choose([]) is None


def test_choose_takes_the_kind_with_the_best_summed_score():
    reads = [rd(1.35, "sostenido", 0.6), rd(1.7, "sostenido", 0.4), rd(1.35, "becuadro", 0.9), rd(1.7, "becuadro", 0.31), rd(2.0, "becuadro", 0.31)]
    kind, score, box, votes = S.choose(reads)
    assert kind == "becuadro" and score == 0.9 and votes == 3


# ------------------------------------------------------------------------------------------------------------------------------ size and rules


def test_small_size_range():
    sp = SP
    assert S.fits([0, 0, 14, 28], "sostenido", sp)  # 0.58 x 1.17 spaces: a small sharp
    assert not S.fits([0, 0, 14, 28], "sostenido", sp, S.Cfg(size_lo=0.9))
    assert not S.fits([0, 0, 6, 28], "sostenido", sp)  # a stem (0.25 spaces wide)
    assert not S.fits([0, 0, 14, 12], "sostenido", sp)  # too short
    assert not S.fits([0, 0, 60, 28], "sostenido", sp)  # two signs wide


def test_check_accepts_a_small_sharp_and_gives_its_place():
    sc = scene(heads=[HEAD])
    img = image(BOX)
    st = staffs_of(sc)
    from lab.granular.det.alteraciones import rules as R

    nl = R.nl_of(img, st)[0]
    why, it = S.check(BOX, "sostenido", st, nl, 400, 800, [], [])
    assert why is None and it["pentagrama"] == 0 and isinstance(it["place"], int)


def test_check_refuses_empty_armadura_and_duplicates():
    sc = scene(heads=[HEAD])
    st = staffs_of(sc)
    from lab.granular.det.alteraciones import rules as R

    nl = R.nl_of(image(BOX), st)[0]
    assert S.check([500, 134, 514, 162], "sostenido", st, nl, 400, 800, [], [])[0] == "empty"
    assert S.check(BOX, "sostenido", st, nl, 400, 800, [], [{"box": [290, 120, 330, 175]}])[0] == "on-armadura"
    assert S.check(BOX, "sostenido", st, nl, 400, 800, [{"box": [299, 133, 315, 163], "kind": "sostenido"}], [])[0] == "duplicate"


# ------------------------------------------------------------------------------------------------------------------------------ the step


@pytest.fixture
def fake_reads(monkeypatch):
    def make(reads):
        monkeypatch.setattr(S, "read_tile", lambda img, box, run, cfg=S.CFG: list(reads))

    return make


def test_restores_a_small_sharp(fake_reads):
    fake_reads([rd(1.35, "sostenido", 0.85), rd(1.7, "sostenido", 0.5)])
    sc = scene(heads=[HEAD], dropped=[drop(BOX), drop([10, 10, 20, 20], 0.9, why="empty")], alteraciones=[alt("al3", [100, 130, 124, 190])])
    before = copy.deepcopy(sc)
    new, info = S.apply(sc, image(BOX))
    assert sc == before  # the input is never changed
    assert new is not sc and len(new["alteraciones"]) == 2
    a = new["alteraciones"][-1]
    assert (a["kind"], a["head"], a["small"], a["restored"], a["id"]) == ("sostenido", "h0", True, "small-size", "al4")
    assert a["pentagrama"] == 0 and isinstance(a["place"], int) and a["box"] == BOX
    assert [d["why"] for d in new["dropped"]] == ["empty"]  # the restored box left the dropped list
    assert new["params"]["signs_small"][0]["result"] == "restored" and len(info["restored"]) == 1


def test_no_kind_keeps_the_scene(fake_reads):
    fake_reads([rd(1.35, "sostenido", 0.2)])
    sc = scene(heads=[HEAD], dropped=[drop(BOX)])
    new, info = S.apply(sc, image(BOX))
    assert new is sc and info["read"][0]["result"] == "no-kind"


def test_a_stem_is_not_restored(fake_reads):
    stem = [310.0, 120.0, 316.0, 170.0]
    fake_reads([rd(1.35, "becuadro", 0.7, stem), rd(1.7, "becuadro", 0.7, stem)])
    sc = scene(heads=[HEAD], dropped=[drop(stem)])
    new, info = S.apply(sc, image(stem))
    assert new is sc and info["read"][0]["result"] == "rule:size"


def test_off_returns_the_scene(fake_reads):
    fake_reads([rd(1.35, "sostenido", 0.85), rd(1.7, "sostenido", 0.5)])
    sc = scene(heads=[HEAD], dropped=[drop(BOX)])
    assert S.apply(sc, image(BOX), on=False) == (sc, {})
    old = S.ON
    try:
        S.ON = False
        out, info = S.apply(sc, image(BOX))
        assert out is sc and info == {}
    finally:
        S.ON = old
    assert S.apply(sc, image(BOX), cfg=S.Cfg(on=False)) == (sc, {})


def test_no_candidate_never_reads_the_network(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("the network ran")

    monkeypatch.setattr(S, "read_tile", boom)
    sc = scene(heads=[HEAD], dropped=[drop(BOX, why="empty")])
    new, info = S.apply(sc, image(BOX))
    assert new is sc and info == {}


# ------------------------------------------------------------------------------------------------------------------------------ a real scene


def test_real_gval_linea_without_candidate_is_identical():
    d = S7 / "gval" / "scenes" / "lineas-val"
    name = "beethoven__piano-compositions-i__p0050__l5"
    if not (d / f"{name}.json").is_file():
        pytest.skip("scene-7 gval is not here")
    sc = json.loads((d / f"{name}.json").read_text())
    img = cv2.imread(str(d / f"{name}.png"), cv2.IMREAD_GRAYSCALE)
    assert not S.candidates(sc, S._staffs(sc, img.shape[1]))
    before = json.dumps(sc)
    new, info = S.apply(sc, img)
    assert new is sc and info == {} and json.dumps(new) == before
