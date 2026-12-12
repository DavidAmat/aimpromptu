"""The perfect scenes of the reader (lab/granular/reader/perfect.py, scene.py): train crops of the match folder only."""

import copy
import json
from pathlib import Path

import pytest

from aitu_ocr.annotation import parse

DATA = Path("/mnt/ssd2/aimpromptu/ocr/granular")
pytestmark = pytest.mark.skipif(not (DATA / "match").exists(), reason="/mnt/ssd2 granular data absent")

from lab.granular.reader import perfect as P  # noqa: E402
from lab.granular.reader import scene as S  # noqa: E402

N_CROPS = 30
FORBIDDEN_KEYS = {"column", "col", "ci", "b", "bid", "b_id", "unit", "truth", "ann_line", "t", "tid"}


@pytest.fixture(scope="module")
def crops():
    ids = P.crops_of("train")
    assert len(ids) == 642
    return ids[:: max(1, len(ids) // N_CROPS)][:N_CROPS]


@pytest.fixture(scope="module")
def scenes(crops):
    return {c: P.perfect_scene(c) for c in crops}


def keys_of(o, out=None):
    out = set() if out is None else out
    if isinstance(o, dict):
        for k, v in o.items():
            out.add(k)
            keys_of(v, out)
    elif isinstance(o, list):
        for v in o:
            keys_of(v, out)
    return out


def test_split_guard():
    with pytest.raises(PermissionError):
        P.perfect_scene("no_such_pdf__p0001__l1__c1")
    assert len(P.crops_of("val")) == 190


def test_every_scene_passes_check_scene(scenes):
    for c, sc in scenes.items():
        assert S.check_scene(sc) == [], c


def test_selftest_names(scenes):
    for c, sc in scenes.items():
        assert P.selftest(sc, c) == [], c


def test_counts_follow_the_truth(scenes):
    for c, sc in scenes.items():
        ann = parse((P.ANN / f"{c}.ann").read_text())
        heads = [h for col in ann.columns for us in col.parts.values() for u in us for h in u.heads if not h.again]
        assert len(sc["heads"]) == len(heads), c
        signs = [h for h in heads if h.sign]
        assert len(sc["alteraciones"]) == len(signs), c
        marks = [m for m in ann.lines if not hasattr(m, "parts")]
        assert len(sc["claves"]) == sum(m.kind == "clef" for m in marks), c
        assert len(sc["armaduras"]) == sum(m.kind == "key" for m in marks) * len(ann.staves), c
        assert len(sc["trinos"]) == sum(1 for col in ann.columns for us in col.parts.values() for u in us if u.trill), c
        # one bar of the scene per truth bar, plus the left edge bar and the bars no truth line claims
        assert len(sc["bars"]) >= sum(m.kind == "bar" for m in marks) + 1, c
        assert [s["small"] for s in sc["staffs"]] == [s.small for s in ann.staves], c


def test_no_truth_index_outside_the_perfect_block(scenes):
    for c, sc in scenes.items():
        body = {k: v for k, v in sc.items() if k != "perfect"}
        assert not (keys_of(body) & FORBIDDEN_KEYS), (c, keys_of(body) & FORBIDDEN_KEYS)
        assert "perfect" in sc and sc["perfect"]["crop"] == c
        # heads are listed by x, as a detector would give them, not in the order of the truth
        xs = [(h["box"][0] + h["box"][2]) / 2 for h in sc["heads"]]
        assert xs == sorted(xs), c
        assert [h["id"] for h in sc["heads"]] == [f"h{i}" for i in range(len(sc["heads"]))]
        assert sc["image"]["kind"] == "crop" and sc["image"]["shift"] == [0, 0]
        assert json.loads(json.dumps(sc)) == sc


def test_estimated_boxes_are_flagged(scenes):
    n_est = 0
    for c, sc in scenes.items():
        p = sc["perfect"]
        est_heads = [h for h in sc["heads"] if h.get("est")]
        assert p["heads_est"] == len(est_heads)
        n_est += len(est_heads)
        assert p["complete"] == (not any(p["est"].values()))
        if est_heads:
            assert not p["complete"]
    assert any(sc["perfect"]["complete"] for sc in scenes.values())


def test_staff_helpers(scenes):
    sc = next(iter(scenes.values()))
    st = sc["staffs"][0]
    x0, x1 = st["lines"][0][0], st["lines"][-1][0]
    for line in range(5):
        assert S.staff_y(sc, 0, x0, line) == pytest.approx(st["lines"][0][1 + line])
        mid = (st["lines"][0][0] + st["lines"][1][0]) / 2
        assert S.staff_y(sc, 0, mid, line) == pytest.approx((st["lines"][0][1 + line] + st["lines"][1][1 + line]) / 2)
        assert S.staff_y(sc, 0, x1 + 50, line) > 0
    assert S.staff_y(sc, 0, x0, 0) < S.staff_y(sc, 0, x0, 4)
    sp = S.staff_space(sc, 0, x0)
    assert S.place_y(sc, 0, x0, 0) == pytest.approx(S.staff_y(sc, 0, x0, 4))
    assert S.place_y(sc, 0, x0, 8) == pytest.approx(S.staff_y(sc, 0, x0, 0))
    assert S.place_y(sc, 0, x0, 1) == pytest.approx(S.staff_y(sc, 0, x0, 4) - sp / 2)


def test_check_scene_finds_faults(scenes):
    sc = next(s for s in scenes.values() if len(s["heads"]) > 3 and s["figuras"])
    assert S.check_scene(sc) == []

    bad = copy.deepcopy(sc)
    bad["figuras"][0]["heads"].append("h_nope")
    assert any("unknown head id" in e for e in S.check_scene(bad))

    bad = copy.deepcopy(sc)
    hid = bad["figuras"][0]["heads"][0]
    bad["orphans"].append(hid)  # in two owners
    assert any(hid in e for e in S.check_scene(bad))

    bad = copy.deepcopy(sc)
    bad["heads"][0]["pentagrama"] = 9
    assert any("pentagrama" in e for e in S.check_scene(bad))

    bad = copy.deepcopy(sc)
    bad["heads"][0]["box"] = [-50, 0, 10, 10]
    assert any("outside the image" in e for e in S.check_scene(bad))

    bad = copy.deepcopy(sc)
    bad["heads"][1]["id"] = bad["heads"][0]["id"]
    assert any("duplicated" in e for e in S.check_scene(bad))

    bad = copy.deepcopy(sc)
    del bad["bars"]
    assert any("bars" in e for e in S.check_scene(bad))


def test_head_in_two_grupos_is_allowed():
    sc = {
        "image": {"kind": "crop", "id": "x", "size": [200, 200]},
        "staffs": [{"index": 0, "small": False, "lines": [[0, 10, 20, 30, 40, 50]]}],
        "compases": [], "bars": [], "orphans": [], "silencios": [], "alteraciones": [], "puntillos": [], "numeros": [],
        "claves": [], "armaduras": [], "octavas": [], "trinos": [], "figuras": [], "adornos": [],
        "heads": [{"id": "h0", "box": [10, 10, 40, 34], "pentagrama": 0, "place": 4, "hollow": False, "small": False, "owner": "grupo", "of": "g0"}],
        "grupos": [
            {"id": f"g{i}", "box": [0, 0, 50, 50], "pentagramas": [0],
             "members": [{"palo": None, "up": bool(i), "heads": ["h0"], "left": 0, "right": 1, "figure": 8}]}
            for i in range(2)
        ],
    }
    assert S.check_scene(sc) == []
    sc["grupos"][1]["id"] = "g0"
    assert S.check_scene(sc) != []


def test_octava_number_is_the_digit_not_a_piece_of_the_line():
    """The matcher's `numero` was sometimes a piece of the dashed line (debussy p0412 l4 c2: 40 x 10 px, inside the line)."""
    c = "debussy__full_works__p0412__l4__c2"
    if c not in P.crops_of("train"):
        pytest.skip("crop not in train")
    sc = P.perfect_scene(c)
    o = sc["octavas"][0]
    n = o["numero"]
    assert n[3] - n[1] > 25 and n[2] - n[0] < 60 and n[2] <= o["linea"][0] + 3
    assert o["x0"] == n[0]
    assert any("moved by the ink" in x for x in sc["perfect"]["notes"])


def test_marks_provenance(scenes):
    for c, sc in scenes.items():
        for m in sc["perfect"]["marks"]:
            assert isinstance(m["line"], int) and m["kind"] in ("bar", "clef", "key", "octava", "rest")
            if "list" in m:
                assert 0 <= m["index"] < len(sc[m["list"]])
