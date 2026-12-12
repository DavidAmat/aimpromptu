"""The chain of 3B.4.7 (``lab/granular/scene6/``): switches, order, the slot of the pentagramas step, identity, the input never changed; on real base4 lines when the base is there (CPU only)."""
import copy
import json
from pathlib import Path

import pytest

from lab.granular.scene6 import chain as CH
from lab.granular.scene6 import run as R

BASE = Path("/mnt/ssd2/aimpromptu/ocr/granular/base4")
needs_base = pytest.mark.skipif(not (BASE / "gval" / "scenes").exists(), reason="base4 absent")


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.setattr(CH, "STEPS", None)
    monkeypatch.setattr(CH, "TIMING", {})


def test_default_steps_and_switches(monkeypatch):
    assert CH.steps_now() == ["grupos", "zoom", "adornos", "parity"]  # pentagramas is off
    monkeypatch.setitem(CH.ON, "zoom", False)
    assert CH.steps_now() == ["grupos", "adornos", "parity"]
    assert CH.steps_now(["zoom", "grupos"]) == ["zoom", "grupos"]  # an explicit order wins
    assert CH.steps_now("adornos,parity") == ["adornos", "parity"]
    assert CH.steps_now([]) == []
    CH.configure("parity,grupos")
    assert CH.steps_now() == ["parity", "grupos"]


def test_bad_steps():
    for bad in (["nope"], ["grupos", "grupos"], "zoom,zoom"):
        with pytest.raises(ValueError):
            CH.steps_now(bad)


def test_order_is_the_given_order_and_input_untouched(monkeypatch):
    calls = []

    def mk(name):
        def f(scene, img):
            calls.append(name)
            s = copy.deepcopy(scene)
            s.setdefault("seen", []).append(name)
            return s, {"n": [1, 2]}
        return f

    for n in CH.NAMES:
        monkeypatch.setitem(CH.FUNCS, n, mk(n))
    sc = {"heads": []}
    ref = copy.deepcopy(sc)
    s, info = CH.apply(sc, None, steps=["zoom", "grupos", "adornos", "parity"])
    assert calls == ["zoom", "grupos", "adornos", "parity"] and s["seen"] == calls
    assert sc == ref and info["zoom"] == {"n": 2}  # a list is counted in the line's info
    assert set(CH.TIMING) == {"zoom", "grupos", "adornos", "parity"}


def test_identity_is_a_copy():
    sc = {"heads": [{"id": "h0"}], "x": [1]}
    s, info = CH.apply(sc, None, steps=[])
    assert s == sc and s is not sc and s["heads"] is not sc["heads"] and info == {}


def test_pentagramas_slot_is_off_and_refuses_without_a_function(monkeypatch):
    assert "pentagramas" not in CH.steps_now()
    with pytest.raises(NotImplementedError):
        CH.apply({"heads": []}, None, steps=["pentagramas"])
    monkeypatch.setattr(CH, "PENTAGRAMAS", lambda s, i: dict(s, staffs_fixed=True))
    s, _ = CH.apply({"heads": []}, None, steps=["pentagramas"])
    assert s["staffs_fixed"]


def test_trial_dir(tmp_path):
    assert R.trial_dir(tmp_path, "gval", "x") == tmp_path / "trials" / "gval" / "x"


@needs_base
def test_real_lines_chain_without_zoom_changes_nothing_that_breaks(monkeypatch):
    import cv2
    from lab.granular.scene import assemble as A

    d = BASE / "gval" / "scenes" / "lineas-val"
    names = sorted(p.stem for p in d.glob("*.json"))[:12]
    for n in names:
        sc = json.loads((d / f"{n}.json").read_text())
        img = cv2.imread(str(d / f"{n}.png"), cv2.IMREAD_GRAYSCALE)
        ref = copy.deepcopy(sc)
        s0, _ = CH.apply(sc, img, steps=[])
        assert s0 == sc
        s, info = CH.apply(sc, img, steps=["grupos", "adornos", "parity"])
        assert sc == ref  # the input is never changed
        assert not A.check_scene(s)
        assert set(info) == {"grupos", "adornos", "parity"}


@needs_base
def test_pent_scenes_root_is_symlinks(tmp_path):
    r = R.pent_scenes("gval", tmp_path)
    assert (r / "index-val.json").is_file() and (r / "lineas-val").is_dir() and (r / "crops-val").is_dir()
    assert R.pent_scenes("gval", tmp_path) == r  # twice: no error
