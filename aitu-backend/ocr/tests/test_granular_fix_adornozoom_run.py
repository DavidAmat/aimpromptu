"""3B.4.9: the rule ``adorno-gancho`` on hand-written readings, and the runner ``fix/adornos/zrun.py`` with the identity step on two gval líneas (CPU only)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from lab.granular.fix.adornos import rules as R
from lab.granular.fix.adornos import zrun as Z

SCENE6 = Path("/mnt/ssd2/aimpromptu/ocr/granular/scene6")


def _scene():
    return {"heads": [], "adornos": [], "silencios": [], "puntillos": [], "grupos": [], "figuras": [], "orphans": [], "alteraciones": [], "trinos": [], "numeros": [],
            "dropped": [], "params": {}, "image": {"size": [100, 100]}}


def reading(*units: str) -> str:
    return "ann 1\nctx U=treble key=0\n" + "".join(f"U: {u}\n" for u in units)


def gancho(*units: str) -> list[dict]:
    return [v for v in R.check(_scene(), reading(*units), None) if v["rule"] == "adorno-gancho"]


def test_rule_registered():
    assert "adorno-gancho" in R.RULES and R.RULES["adorno-gancho"]


def test_negra_adorno_with_palo_is_a_violation():
    v = gancho("F4:4 up gr/")
    assert len(v) == 1 and v[0]["line"] is not None and "no gancho" in v[0]["detail"] and "F4" in v[0]["detail"]
    assert len(gancho("F4:4 dn gr")) == 1


def test_corchea_adorno_is_fine():
    assert gancho("F4:8 up gr/") == [] and gancho("F4:16 dn gr") == []


def test_adorno_in_a_grupo_is_fine():
    assert gancho("F4:4 up b1 gr") == [] and gancho("F4:8 up b1 gr", "G4:4 up b1 gr") == []


def test_small_and_normal_notes_are_fine():
    assert gancho("F4:4 up sm") == [] and gancho("F4:4 up") == []
    assert gancho("F4:2 gr") == []   # no palo: not this rule


def test_runner_refuses_a_forbidden_out(tmp_path):
    for bad in ("scene6", "base4", "full", "final4", "scene"):
        with pytest.raises(SystemExit):
            Z._refuse(tmp_path / bad / "gval" / "x")
    Z._refuse(tmp_path / "trials" / "gval" / "x")


def test_timed_summary():
    t = Z.Timed(lambda s, i: (s, {"ran": True, "seconds": 0.5}), ["a", "b"])
    t({}, None)
    t2 = Z.Timed(lambda s, i: (s, {}), ["a"])
    t2({}, None)
    s = t.summary()
    assert s["lineas_stepped"] == 1 and s["lineas_ran"] == 1 and s["info_seconds_mean_ran_s"] == 0.5
    assert t2.summary()["lineas_ran"] == 0


@pytest.mark.skipif(not (SCENE6 / "gval" / "scenes").is_dir(), reason="scene-6 data not on this machine")
def test_identity_on_two_gval_lineas(tmp_path):
    split = "val"
    idx = json.loads((SCENE6 / "gval" / "scenes" / f"index-{split}.json").read_text())
    names = idx["lineas"][:2]
    r = Z.run("gval", "identity-test", Z.identity, set(names), rules=True, root=tmp_path)
    out = Path(r["out"])
    assert out.parent.parent == tmp_path
    assert (out / "measure.md").is_file() and (out / "measure.json").is_file()
    assert r["step"]["changed"] == 0
    assert r["same_readings"]["files_different"] == 0 and r["same_readings"]["files_missing_on_one_side"] == 0 and r["same_readings"]["files_equal"] > 0
    c = r["compare"]
    assert c["critical_new"] == c["critical_base"] and not c["better"] and not c["worse"]
    assert r["family"]["before"] == r["family"]["after"] and not r["family"]["better"] and not r["family"]["worse"]
    assert r["timing"]["lineas_stepped"] == 2 and r["timing"]["lineas_ran"] == 0
    assert any(x["rule"] == "adorno-gancho" for x in r["rules"]["rows"]) and r["rules"]["errors"] == 0
    # the scene-6 reading of the stepped crops is read again from the copied scene and equals the original byte for byte
    crops = [c_ for c_, v in idx["crops"].items() if v["linea"] in names]
    assert crops
    for c_ in crops:
        assert (out / "reader" / f"{c_}.ann").read_bytes() == (SCENE6 / "gval" / "reader" / f"{c_}.ann").read_bytes()
