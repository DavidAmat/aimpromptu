"""scene_diff and the causes of the differences (lab/granular/reader/causes.py); the draw of a run."""

import copy
import json
from pathlib import Path

import pytest

DATA = Path("/mnt/ssd2/aimpromptu/ocr/granular")
pytestmark = pytest.mark.skipif(not (DATA / "match").exists(), reason="/mnt/ssd2 granular data absent")

from lab.granular.reader import causes as C  # noqa: E402
from lab.granular.reader import draw as D  # noqa: E402
from lab.granular.reader import measure as M  # noqa: E402
from lab.granular.reader import perfect as P  # noqa: E402


@pytest.fixture(scope="module")
def scenes():
    ids = P.crops_of("train")
    return {c: P.perfect_scene(c) for c in ids[:: len(ids) // 25][:25]}


def test_perfect_against_itself_has_no_difference(scenes):
    for c, sc in scenes.items():
        d = C.scene_diff(sc, sc)
        assert C.n_differences(d) == 0, c


def test_a_changed_real_scene_is_seen(scenes):
    sc = next(s for s in scenes.values() if len(s["heads"]) > 4 and s["alteraciones"] and s["bars"])
    # a head missing
    real = copy.deepcopy(sc)
    gone = real["heads"].pop(0)["id"]
    d = C.scene_diff(real, sc)
    assert d["heads"][gone]["real"] is None
    # a sign that goes to another head
    real = copy.deepcopy(sc)
    real["alteraciones"][0]["head"] = None
    d = C.scene_diff(real, sc)
    assert any("sign" in h["fields"] for h in d["heads"].values())
    # a bar that moved 1 space
    real = copy.deepcopy(sc)
    real["bars"][-1]["x"] += 30
    d = C.scene_diff(real, sc)
    assert len(d["bars"]["extra"]) == 1 and len(d["bars"]["p2r"]) == len(sc["bars"]) - 1


def _row(kind, **kw):
    r = {"crop": "x", "complete": 1, "severity": "critical", "kind": kind, "truth_line": "", "read_line": "", "detail": ""}
    r.update(kw)
    return r


def test_head_causes(scenes):
    sc = next(s for s in scenes.values() if len(s["heads"]) > 4 and not any(h.get("est") for h in s["heads"]) and s["perfect"]["complete"])
    ht = sc["perfect"]["head_truth"]
    h = sc["heads"][1]
    t = ht[h["id"]]
    row = _row("head:missing", truth_line=t["line"] + 1, _t_staff=t["part"], _t_place=h["place"])
    # the real scene is the perfect one: the reader's fault
    assert C.Causes(sc, sc, None).of(row)[0] == "reader"
    # the real scene lacks the head: the detector's
    real = copy.deepcopy(sc)
    real["heads"] = [x for x in real["heads"] if x["id"] != h["id"]]
    for f in real["figuras"]:
        f["heads"] = [x for x in f["heads"] if x != h["id"]]
    assert C.Causes(real, sc, None).of(row)[0] == "detector"
    # a head with an estimated box: neither can be told
    est = copy.deepcopy(sc)
    est["heads"][1]["est"] = True
    assert C.Causes(real, est, None).of(row)[0] == "perfect-est"
    # a tie has no detector
    assert C.Causes(sc, sc, None).of(_row("head:tie", truth_line=t["line"] + 1, _t_staff=t["part"], _t_place=h["place"]))[0] == "no-detector"


def test_bar_cause_is_the_segmenter(scenes):
    sc = next(s for s in scenes.values() if any(m["kind"] == "bar" for m in s["perfect"]["marks"]))
    m = next(m for m in sc["perfect"]["marks"] if m["kind"] == "bar")
    row = _row("bar:missing", truth_line=m["line"])
    assert C.Causes(sc, sc, None).of(row)[0] == "reader"
    real = copy.deepcopy(sc)
    real["bars"][m["index"]]["x"] += 60
    assert C.Causes(real, sc, None).of(row)[0] == "segmenter"


def test_causes_in_a_perfect_run_and_draw(tmp_path):
    ids = P.crops_of("train")
    crops = ids[:: len(ids) // 6][:6]

    def reader(scene, ctx, lo, hi):
        from aitu_ocr.annotation import parse

        ann = parse((P.ANN / f"{scene['image']['id']}.ann").read_text())
        unit = next(iter(ann.columns[0].parts.values()))[0]
        unit.figure = 8 if unit.figure != 8 else 4
        unit.grupo = None
        unit.counts = None
        return ann, {"heads": [], "marks": []}

    s = M.run(crops, scenes=str(tmp_path / "perfect"), name="c", reader=reader, split="train", out_root=tmp_path / "runs")
    assert s["differences"] > 0
    assert set(s["causes"]) <= {"reader", "perfect-est", "detector", "segmenter", "no-detector", "unknown"}
    assert s["causes"].get("detector", 0) == 0  # real = perfect: no detector cause
    import csv

    rows = list(csv.DictReader(open(tmp_path / "runs" / "c" / "causes.csv")))
    assert rows and set(rows[0]) >= {"cause", "why", "kind", "severity"}
    summary = json.loads((tmp_path / "runs" / "c" / "summary.json").read_text())
    path = D.draw_crop("c", crops[0], summary, tmp_path / "runs" / "c" / "draw")
    assert path.exists() and path.stat().st_size > 1000


def test_missing_real_scenes_are_counted(tmp_path, monkeypatch):
    monkeypatch.setattr(M, "_index", lambda split, root=None: {"crops": {}})
    crops = P.crops_of("val")[:3]
    s = M.run(crops, scenes="real", name="m", reader=lambda *a: None, split="val", out_root=tmp_path / "runs")
    assert s["missing_scenes"] == 3 and s["crops"] == 0


def test_extra_head_cause(scenes):
    sc = next(s for s in scenes.values() if len(s["heads"]) > 4 and not any(h.get("est") for h in s["heads"]) and s["perfect"]["complete"])
    h = sc["heads"][1]
    part = sc["perfect"]["head_truth"][h["id"]]["part"]
    row = _row("head:extra", read_line=5, _r_staff=part, _r_name="C4")

    def boxes_of(head):
        return {"heads": [{"line": 4, "part": part, "name": "C4", "box": head["box"], "id": head["id"]}]}

    # the read head is a real head that matches a perfect head at the same place: the reader wrote it twice
    assert C.Causes(sc, sc, boxes_of(h)).of(row)[0] == "reader"
    # the real scene put the head on another place than the perfect one: the scene's fault
    real = copy.deepcopy(sc)
    rh = real["heads"][1]
    rh["place"] += 1
    rh["box"] = [rh["box"][0], rh["box"][1] - 10, rh["box"][2], rh["box"][3] - 10]
    assert C.Causes(real, sc, boxes_of(rh)).of(row) == ("detector", "real head on another place than the perfect one")
    # a real head with no perfect partner
    real = copy.deepcopy(sc)
    rh = real["heads"][1]
    rh["box"] = [v + 200 if i % 2 == 0 else v for i, v in enumerate(rh["box"])]
    assert C.Causes(real, sc, boxes_of(rh)).of(row)[0] == "detector"
