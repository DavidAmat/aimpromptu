"""The línea-start claves step (``lab.granular.fix.frame.claves``): real scene-7 gtrain líneas, read only; CPU only."""

import copy
import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from lab.granular.det.claves import rules as R
from lab.granular.fix.frame import claves as CL
from lab.granular.scene.ledger_posthoc import staffs_of

ROOT = Path("/mnt/ssd2/aimpromptu/ocr/granular/scene7/gtrain/scenes/lineas-train")
RACH = "rachmaninoff__piano_concerto_no3__p0021__l5"  # both clefs of the línea start dropped, the key's flats 'unanchored'
BRACE = "mozart__sonatas__p0038__l3"  # a brace dropped 'before-the-pentagrama': stays dropped
PLAIN = "beethoven__piano-compositions-i__p0095__l1"  # no such drop

pytestmark = pytest.mark.skipif(not ROOT.is_dir(), reason="scene-7 data not mounted")


def _load(name):
    return json.loads((ROOT / f"{name}.json").read_text()), cv2.imread(str(ROOT / f"{name}.png"), cv2.IMREAD_GRAYSCALE)


def test_switch_off_returns_the_scene_unchanged():
    sc, img = _load(RACH)
    old = CL.ON
    try:
        CL.ON = False
        out, info = CL.apply(sc, img)
    finally:
        CL.ON = old
    assert out is sc and info == {}


def test_rules_switch_is_off_by_default():
    assert R.BEFORE_RIGHT is None
    cols = np.tile(np.array([[100.0], [124.0], [148.0], [172.0], [196.0]], "float32"), (1, 400))
    cols[:, :40] = np.nan
    st = R.Staff(cols)  # x0 = 40
    assert "before-the-pentagrama" in R.check_clave_place([26.0, 70.0, 97.0, 260.0], "clave-de-sol", st)
    R.BEFORE_RIGHT = 1.5
    try:
        assert "before-the-pentagrama" not in R.check_clave_place([26.0, 70.0, 97.0, 260.0], "clave-de-sol", st)
        assert "before-the-pentagrama" in R.check_clave_place([20.0, 70.0, 54.0, 260.0], "clave-de-sol", st)  # a brace: its right edge is before the staff
    finally:
        R.BEFORE_RIGHT = None


def test_real_linea_is_restored_with_the_right_kinds_and_the_input_is_kept():
    sc, img = _load(RACH)
    before = copy.deepcopy(sc)
    out, info = CL.apply(sc, img)
    assert sc == before  # the input is never changed
    assert R.BEFORE_RIGHT is None  # the rules switch is put back
    new = [c for c in out["claves"] if c["box"][0] < 120]
    assert sorted((c["kind"], c["pentagrama"]) for c in new) == [("clave-de-sol", 0), ("clave-de-sol", 1)]
    arms = [a for a in out["armaduras"] if a["box"][0] < 200]
    assert sorted((a["kind"], a["count"], a["pentagrama"]) for a in arms) == [("bemoles", 1, 0), ("bemoles", 1, 1)]
    assert [c["id"] for c in out["claves"]] == [f"c{i}" for i in range(len(out["claves"]))]
    assert not [d for d in out["dropped"] if d["detector"] == "claves" and d["box"][0] < 200]  # their drops are gone
    # the key's flats were read as the alteraciones of the first notes: they are gone from there
    assert not [a for a in out["alteraciones"] if a["box"][0] < 140]
    assert {d["why"] for d in out["dropped"] if d["item"] == "alteracion" and d["box"][0] < 140} == {"armadura"}
    assert info["claves"] and info["armaduras"]


def test_a_brace_stays_dropped_and_no_network_runs():
    sc, img = _load(BRACE)
    assert CL.candidates(sc, staffs_of(sc, img.shape[1])) == []
    out, info = CL.apply(sc, img)
    assert out is sc and info == {}


def test_a_linea_without_such_a_drop_is_unchanged():
    sc, img = _load(PLAIN)
    out, info = CL.apply(sc, img)
    assert out is sc and info == {}
