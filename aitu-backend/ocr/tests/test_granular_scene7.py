"""The chain of 3B.4.11 (``lab/granular/scene7/``): switches, order, identity, the input never changed; on real scene-6 lines when they are there (CPU only, the adorno zoom off or stubbed)."""
import copy
import json
from pathlib import Path

import pytest

from lab.granular.scene7 import chain as CH
from lab.granular.scene7 import run as R

S6 = Path("/mnt/ssd2/aimpromptu/ocr/granular/scene6")
needs_s6 = pytest.mark.skipif(not (S6 / "gval" / "scenes").exists(), reason="scene6 absent")


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.setattr(CH, "STEPS", None)
    monkeypatch.setattr(CH, "TIMING", {})


def test_default_steps_and_switches(monkeypatch):
    assert CH.steps_now() == ["subgrupos", "adornozoom", "heads", "ornament"]
    monkeypatch.setitem(CH.ON, "adornozoom", False)
    assert CH.steps_now() == ["subgrupos", "heads", "ornament"]
    assert CH.steps_now(["heads", "adornozoom"]) == ["heads", "adornozoom"]  # an explicit order wins
    assert CH.steps_now("ornament") == ["ornament"]
    assert CH.steps_now([]) == []
    CH.configure("ornament,subgrupos")
    assert CH.steps_now() == ["ornament", "subgrupos"]
    CH.configure("")
    assert CH.steps_now() == []


def test_bad_steps():
    for bad in (["nope"], ["heads", "heads"], "adornozoom,adornozoom", ["grupos"]):
        with pytest.raises(ValueError):
            CH.steps_now(bad)


def test_order_is_the_given_order_and_input_untouched(monkeypatch):
    calls = []

    def mk(name):
        def f(scene, img):
            calls.append(name)
            s = copy.deepcopy(scene)
            s.setdefault("seen", []).append(name)
            return s, {"n": [1, 2], "k": 3}
        return f

    for n in CH.NAMES:
        monkeypatch.setitem(CH.FUNCS, n, mk(n))
    sc = {"heads": []}
    ref = copy.deepcopy(sc)
    s, info = CH.apply(sc, None, steps=["heads", "adornozoom", "subgrupos", "ornament"])
    assert calls == ["heads", "adornozoom", "subgrupos", "ornament"] and s["seen"] == calls
    assert sc == ref and info["heads"] == {"n": 2, "k": 3}  # a list is counted in the line's info
    assert set(CH.TIMING) == set(CH.NAMES)


def test_identity_is_a_copy_and_a_step_that_returns_its_input_is_copied():
    sc = {"heads": [{"id": "h0"}], "x": [1]}
    s, info = CH.apply(sc, None, steps=[])
    assert s == sc and s is not sc and s["heads"] is not sc["heads"] and info == {}


def test_empty_report_is_left_out_of_info(monkeypatch):
    monkeypatch.setitem(CH.FUNCS, "heads", lambda scene, img: (scene, {}))
    s, info = CH.apply({"heads": []}, None, steps=["heads"])
    assert info == {} and s == {"heads": []}


def test_trial_dir(tmp_path):
    assert R.trial_dir(tmp_path, "gval", "final") == tmp_path / "gval"
    assert R.trial_dir(tmp_path, "gval", "x") == tmp_path / "trials" / "gval" / "x"


def test_clef_place_switch():
    from aitu_ocr import drawing as D

    old = D.CLEF_PLACE
    try:
        R.clef_place(True)
        assert D.CLEF_PLACE is True
    finally:
        D.CLEF_PLACE = old


@needs_s6
def test_real_lines_no_zoom_equal_the_single_steps_and_do_not_break(monkeypatch):
    import cv2
    from lab.granular.fix.heads import chain as HC
    from lab.granular.fix.subgrupos import step as SS
    from lab.granular.scene import assemble as A

    d = S6 / "gval" / "scenes" / "lineas-val"
    names = sorted(p.stem for p in d.glob("*.json"))[:15]
    for n in names:
        sc = json.loads((d / f"{n}.json").read_text())
        img = cv2.imread(str(d / f"{n}.png"), cv2.IMREAD_GRAYSCALE)
        ref = copy.deepcopy(sc)
        s0, _ = CH.apply(sc, img, steps=[])
        assert s0 == sc  # all off = scene-6
        s, info = CH.apply(sc, img, steps=["subgrupos", "heads", "ornament"])
        assert sc == ref  # the input is never changed
        assert not A.check_scene(s)
        want, _ = HC.apply(SS.apply(sc, img)[0], img)  # the same steps written by hand
        assert s == want
