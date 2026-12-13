"""3B.4.13 the switches of the sign assignment (``Reader.signs()`` of ``lab/granular/reader/read.py``) and part (C2) of the ornament step (``fix/ornament/step.py``, ``Cfg.c_tall``).

Every switch is OFF by default and the reading with all of them off is scene-7's. Small hand-built scenes (no image of a page, no model; CPU), plus the identity on a few real gval crops when the scene-7
folders exist, and the rule checks of ``fix/signs/rules.py``."""
from __future__ import annotations

import sys
from dataclasses import replace
from pathlib import Path

import cv2
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lab.granular.fix.ornament import arpegio2  # noqa: E402
from lab.granular.fix.ornament import step as ST  # noqa: E402
from lab.granular.fix.signs import rules as SR  # noqa: E402
from lab.granular.reader import read as R  # noqa: E402
from test_granular_reader_read import SB, lines, rd  # noqa: E402

SWITCHES = ("SIGN_OTHER_PENT", "SIGN_NO_BAR", "SIGN_NOHEAD_FAR", "SIGN_OVERLAP", "FLAT_BOWL", "SIGN_GAP_COST", "SIGN_TOUCH")
VALUES = ("SIGN_OTHER_GAP_SS", "SIGN_OTHER_DY_SS", "SIGN_BAR_TOL_SS", "SIGN_NOHEAD_GAP_SS", "SIGN_CHAIN_LINK_SS", "SIGN_CHAIN_DY_SS", "SIGN_CHAIN_END_SS", "SIGN_OVERLAP_MIN_SS", "FLAT_BOWL_SS",
          "SIGN_GAP_W", "SIGN_TOUCH_GAP_SS", "SIGN_TOUCH_DY_SS")


@pytest.fixture(autouse=True)
def _restore():
    old = {k: getattr(R, k) for k in SWITCHES + VALUES}
    yield
    for k, v in old.items():
        setattr(R, k, v)


def al(sb, kind, box, pent=0, head=None, score=0.9, id_=None):
    sb.sc["alteraciones"].append({"id": id_ or sb._id("al"), "box": list(box), "kind": kind, "small": False, "parens": False, "pentagrama": pent, "place": 0, "head": head, "score": score})


def sign_box(sb, hid, gap, dy=0.0, w=14, h=60):
    """a sign box that ends `gap` px left of the head's box, centred `dy` px below the head's centre"""
    b = sb.hbox(hid)
    cy = (b[1] + b[3]) / 2 + dy
    return [b[0] - gap - w, cy - h / 2, b[0] - gap, cy + h / 2]


def test_every_switch_is_off_by_default():
    assert all(getattr(R, k) is False for k in SWITCHES)


# ------------------------------------------------------------------------------------------------ SIGN_OTHER_PENT


def other_pent_scene(gap=9, dy=0.0, own_head=False):
    sb = SB()
    h = sb.head(600, 3, pent=0)  # a head of the upper staff (E5 ... placed on the line scene)
    al(sb, "sostenido", sign_box(sb, h, gap, dy), pent=1)  # the sign was counted in the lower pentagrama
    if own_head:  # it has a head of its own at its right in its own pentagrama
        sb.head(700, 5, pent=1)
    return sb


def test_other_pent_off_the_sign_is_lost():
    assert lines(other_pent_scene()) == ["U: A4:4"]


def test_other_pent_on_a_tight_sign_takes_the_head_of_the_neighbouring_pentagrama():
    R.SIGN_OTHER_PENT = True
    assert lines(other_pent_scene()) == ["U: #A4:4"]


def test_other_pent_on_a_far_or_high_sign_stays_alone():
    R.SIGN_OTHER_PENT = True
    assert lines(other_pent_scene(gap=40)) == ["U: A4:4"]  # 1.7 spaces
    assert lines(other_pent_scene(dy=20)) == ["U: A4:4"]  # 0.8 space off in height


def test_other_pent_on_a_sign_with_a_head_in_its_own_pentagrama_keeps_it():
    sb = SB()
    sb.head(600, 3, pent=0)
    h1 = sb.head(600, 3, pent=1)
    al(sb, "sostenido", sign_box(sb, h1, 6), pent=1)
    sb.sc["heads"][0]["box"] = [sb.hbox(h1)[0], sb.hbox(h1)[1], sb.hbox(h1)[2], sb.hbox(h1)[3]]  # the same box: tight for both
    R.SIGN_OTHER_PENT = True
    out = " ".join(lines(sb))
    assert "#" in out and "#A4" not in out  # its own head has it; the tight head of the other staff has not


# ------------------------------------------------------------------------------------------------ SIGN_NO_BAR


def bar_scene():
    sb = SB()
    h = sb.head(900, 4)
    al(sb, "bemol", sign_box(sb, h, 80, 13), head=h)  # 3.3 spaces left of the head, a bar line between
    sb.bar(830)
    return sb


def test_no_bar_off_the_sign_crosses_the_bar_on_it_does_not():
    off = [x for x in lines(bar_scene()) if x.startswith("U:")]
    assert off and off[0].startswith("U: b")  # the sign is written on the head across the bar
    R.SIGN_NO_BAR = True
    on = [x for x in lines(bar_scene()) if x.startswith("U:")]
    assert on and not on[0].startswith("U: b")


def test_no_bar_on_a_bar_on_the_other_side_is_no_obstacle():
    sb = SB()
    h = sb.head(900, 4)
    al(sb, "bemol", sign_box(sb, h, 20, 13), head=h)
    sb.bar(700)  # left of the sign
    off = lines(sb)
    R.SIGN_NO_BAR = True
    assert lines(sb) == off


# ------------------------------------------------------------------------------------------------ SIGN_NOHEAD_FAR


def far_scene(chain=False):
    sb = SB()
    h = sb.head(900, 4)
    al(sb, "sostenido", sign_box(sb, h, 84, 0), head=None)  # 3.5 spaces away, no head from the scene
    if chain:  # a staggered chord: a middle sign 1 space right of it, and the last one touching the head
        far = sb.sc["alteraciones"][0]["box"]
        mid = [far[2] + 20, far[1] + 10, far[2] + 34, far[3] + 10]
        al(sb, "sostenido", mid, head=None)
        last = sign_box(sb, h, 10, 22)
        last[0] = mid[2] + 18
        al(sb, "sostenido", last, head=h)
    return sb


def test_nohead_far_off_a_far_sign_with_no_head_is_written():
    assert "#" in " ".join(lines(far_scene()))


def test_nohead_far_on_a_lone_far_sign_is_not_written():
    R.SIGN_NOHEAD_FAR = True
    assert "#" not in " ".join(lines(far_scene()))


def test_nohead_far_on_a_chain_of_signs_to_the_head_is_a_staggered_chord():
    R.SIGN_NOHEAD_FAR = True
    sb = far_scene(chain=True)
    R.SIGN_NOHEAD_FAR = False
    off = lines(sb)
    R.SIGN_NOHEAD_FAR = True
    assert lines(sb) == off


def test_nohead_far_on_a_near_sign_with_no_head_is_unchanged():
    sb = SB()
    h = sb.head(900, 4)
    al(sb, "sostenido", sign_box(sb, h, 12, 0), head=None)
    off = lines(sb)
    R.SIGN_NOHEAD_FAR = True
    assert lines(sb) == off and "#" in off[0]


# ------------------------------------------------------------------------------------------------ SIGN_OVERLAP


def overlap_scene():
    sb = SB()
    h1 = sb.head(600, 4)  # the scene gives the sign to h1, whose box it overlaps by 6 px
    h2 = sb.head(680, 4)  # the head it belongs to: 2.3 spaces right
    al(sb, "sostenido", sign_box(sb, h1, -6, 0), head=h1)
    return sb, h1, h2


def test_overlap_off_the_sign_goes_to_the_head_it_overlaps():
    sb, _, _ = overlap_scene()
    assert [x for x in lines(sb) if "#" in x] and lines(sb)[0].startswith("U: #")


def test_overlap_on_the_sign_goes_to_the_next_head():
    sb, _, _ = overlap_scene()
    R.SIGN_OVERLAP = True
    assert lines(sb) == ["U: B4:4", "U: #B4:4"]


def test_overlap_on_a_touching_sign_stays():
    sb = SB()
    h1 = sb.head(600, 4)
    al(sb, "sostenido", sign_box(sb, h1, -2, 0), head=h1)  # 2 px inside the box: ink noise
    off = lines(sb)
    R.SIGN_OVERLAP = True
    assert lines(sb) == off


# ------------------------------------------------------------------------------------------------ FLAT_BOWL, SIGN_GAP_COST, SIGN_TOUCH


def test_flat_bowl_takes_the_height_from_the_bottom_of_the_box():
    sb = SB()
    h_low = sb.head(600, 3)
    h_high = sb.head(640, 5)
    b = sb.hbox(h_low)
    # a very tall flat box (4 spaces): its centre + rise is nearer h_high, its bowl (0.7 space above the bottom) is at h_low's height
    bottom = (b[1] + b[3]) / 2 + 0.7 * 24
    al(sb, "bemol", [b[0] - 30, bottom - 96, b[0] - 16, bottom], head=None)
    off = lines(sb)
    R.FLAT_BOWL = True
    on = lines(sb)
    assert off != on


def test_gap_cost_makes_the_head_the_sign_touches_win_a_second():
    sb = SB()
    near = sb.head(600, 4)
    far = sb.head(660, 4)
    del far
    b = sb.hbox(near)
    cy = (b[1] + b[3]) / 2
    # the near head is 4 px higher than the sign's centre, the far one (2.5 spaces right) level with it
    sb.sc["heads"][0]["box"] = [b[0], b[1] - 4, b[2], b[3] - 4]
    al(sb, "sostenido", [b[0] - 20, cy - 30, b[0] - 6, cy + 30], head=None)
    off = lines(sb)
    R.SIGN_GAP_COST = True
    on = lines(sb)
    assert off != on and off[0] == "U: B4:4" and on[0] == "U: #B4:4"


def test_touch_makes_the_touching_head_win_over_a_far_given_one():
    sb = SB()
    a = sb.head(600, 5)  # touching, half a space higher than the sign
    c = sb.head(640, 4)  # the head the scene gave: 1.5 spaces away, level
    b = sb.hbox(a)
    cy = (sb.hbox(c)[1] + sb.hbox(c)[3]) / 2
    al(sb, "sostenido", [b[0] - 20, cy - 30, b[0] - 6, cy + 30], head=c)
    off = lines(sb)
    R.SIGN_TOUCH = True
    on = lines(sb)
    assert off != on and on[0].startswith("U: #")


# ------------------------------------------------------------------------------------------------ the identity with every switch off, on real gval crops

GVAL = Path("/mnt/ssd2/aimpromptu/ocr/granular/scene7/gval")


@pytest.mark.skipif(not (GVAL / "reader").is_dir(), reason="scene-7 gval readings not present")
def test_all_switches_off_the_readings_are_scene_7s(tmp_path):
    from lab.granular.base4 import SCENE_SPLIT
    from lab.granular.full import read as FR

    crops = sorted(p.name[: -len(".ann")] for p in (GVAL / "reader").glob("*.ann"))[::38][:8]
    for c in crops:
        FR.read_crop((c, SCENE_SPLIT["gval"], str(GVAL / "scenes"), str(tmp_path)))
        assert (tmp_path / f"{c}.ann").read_text() == (GVAL / "reader" / f"{c}.ann").read_text(), c


# ------------------------------------------------------------------------------------------------ the rule checks


def rule_names(sb, reading_lines=None):
    ann, boxes = rd(sb)
    from aitu_ocr.annotation import write

    return sorted(v["rule"] for v in SR.check(sb.sc, write(ann), boxes))


def test_rule_sign_on_overlapped_head():
    sb = SB()
    h1 = sb.head(600, 4)
    al(sb, "sostenido", sign_box(sb, h1, -8, 0), head=h1)  # 8 px inside the head's box, the only source
    assert rule_names(sb) == ["sign-on-overlapped-head"]


def test_rule_sign_across_bar():
    sb = bar_scene()
    assert rule_names(sb) == ["sign-across-bar"]


def test_rule_sign_without_ink_and_a_clean_sign():
    sb = SB()
    h = sb.head(600, 4)
    al(sb, "sostenido", sign_box(sb, h, 8, 0), head=h)
    assert rule_names(sb) == []
    # the same reading against a scene with no alteración at all
    ann, boxes = rd(sb)
    from aitu_ocr.annotation import write

    bare = {**sb.sc, "alteraciones": []}
    assert [v["rule"] for v in SR.check(bare, write(ann), boxes)] == ["sign-without-ink"]


# ------------------------------------------------------------------------------------------------ ornament C2 (arpegio)


def blank(w=400, h=500):
    return np.full((h, w), 255, np.uint8)


def wave(img, x, y0, y1, thick=8):
    ys = np.arange(y0, y1)
    pts = np.stack([x + 4 * np.sin(ys / 7.0), ys], 1).astype(np.int32)
    cv2.polylines(img, [pts.reshape(-1, 1, 2)], False, 0, thick)


def asc(box, kind="sostenido", score=0.43):
    return {"id": "al0", "box": list(box), "kind": kind, "small": False, "parens": False, "pentagrama": 0, "place": 4, "head": None, "score": score}


def sc2(a):
    return {"image": {"id": "x"}, "heads": [], "alteraciones": [a], "trinos": [], "dropped": [], "params": {}, "grupos": [], "figuras": [], "adornos": [], "puntillos": [], "numeros": [], "silencios": [],
            "claves": [], "armaduras": []}


def test_c2_is_off_by_default():
    assert ST.Cfg().c_tall is False


def test_c2_a_solid_wavy_line_through_a_low_score_sign_is_an_arpegio():
    img = blank()
    wave(img, 100, 100, 230)
    a = asc([92, 150, 108, 200])
    assert ST.arpegio(sc2(a), ST.Ink(img), a) is None  # the default test: the ink is one 5-space column, not thin fragments
    r = ST.arpegio(sc2(a), ST.Ink(img), a, replace(ST.Cfg(), c_tall=True))
    assert r and r["solid"] and r["span"] >= 4.0
    new, info = arpegio2.apply(sc2(a), img)
    assert new["alteraciones"] == [] and new["dropped"][-1]["why"] == "arpegio"


def test_c2_a_sure_sign_or_a_stem_is_no_arpegio():
    img = blank()
    wave(img, 100, 100, 230)
    sure = asc([92, 150, 108, 200], score=0.9)
    assert ST.arpegio(sc2(sure), ST.Ink(img), sure, replace(ST.Cfg(), c_tall=True)) is None
    img2 = blank()
    cv2.line(img2, (100, 100), (100, 230), 0, 3)  # a stem: 3 px wide
    a = asc([92, 150, 108, 200])
    assert ST.arpegio(sc2(a), ST.Ink(img2), a, replace(ST.Cfg(), c_tall=True)) is None


def test_c2_a_long_run_of_thin_curls_wider_than_a_sign_limit():
    img = blank(400, 560)
    for k in range(10):
        y = 40 + k * 46
        cv2.ellipse(img, (100, y + 17), (8, 17), 0, 0, 360, 0, -1)  # 16 x 35 px curls, 11 px apart
    a = asc([91, 132, 109, 216])  # 0.75 space wide: over the default limit
    assert ST.arpegio(sc2(a), ST.Ink(img), a) is None
    r = ST.arpegio(sc2(a), ST.Ink(img), a, replace(ST.Cfg(), c_tall=True))
    assert r and not r.get("solid") and r["span"] >= 9


def test_c2_two_stacked_signs_are_no_arpegio():
    img = blank()
    for y0 in (100, 175):  # two sign-sized pieces (2.5 spaces) stacked: a chord's naturals
        cv2.rectangle(img, (93, y0), (107, y0 + 60), 0, -1)
    a = asc([91, 175, 109, 235], kind="becuadro")
    assert ST.arpegio(sc2(a), ST.Ink(img), a, replace(ST.Cfg(), c_tall=True)) is None


# ------------------------------------------------------------------ BAR_REPEAT_START (asked by 3B.4.14 through the orchestrator)

_S7 = Path("/mnt/ssd2/aimpromptu/ocr/granular/scene7/gtrain")
_REP = "schubert__klavierstucke_ii__p0099__l5__c1"


@pytest.mark.skipif(not (_S7 / "scenes" / "index-train.json").is_file(), reason="scene-7 data not here")
def test_bar_repeat_start_real_crop():
    """a crop that starts the línea with a repeat-start bar after the clefs and the key writes `bar repeat-start` with the switch on; off = scene-7's reading"""
    import json

    from aitu_ocr.annotation import write
    from lab.granular.reader import perfect as P

    idx = json.loads((_S7 / "scenes" / "index-train.json").read_text())["crops"][_REP]
    lin = json.loads((_S7 / "scenes" / "lineas-train" / f"{idx['linea']}.json").read_text())
    ctx = P._crops()[_REP]["ctx"]
    lo, hi = R.crop_bounds(lin, idx["box"])
    old = R.BAR_REPEAT_START
    try:
        R.BAR_REPEAT_START = False
        off = write(R.read(lin, ctx, lo, hi)[0])
        R.BAR_REPEAT_START = True
        on = write(R.read(lin, ctx, lo, hi)[0])
    finally:
        R.BAR_REPEAT_START = old
    assert off == (_S7 / "reader" / f"{_REP}.ann").read_text()
    assert "bar repeat-start" not in off
    lines_on = [x for x in on.splitlines() if x and not x.startswith(("ann", "ctx"))]
    first_col = next(i for i, x in enumerate(lines_on) if ":" in x)
    assert "bar repeat-start" in lines_on[:first_col]
    assert on.replace("bar repeat-start\n", "", 1) == off
