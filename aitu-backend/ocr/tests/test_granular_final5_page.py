"""final5/page.py (the G6 page): the order (the user's G5 crops first, then errors first), the tags of a crop (hand-made data), the reading's fallback and the blob reorder; CPU, no LLM, no pval / gtest."""

import json

from lab.granular.final5 import page as P


def test_marked_crops_order_and_page(tmp_path):
    f = tmp_path / "r.jsonl"
    rows = [{"page": "g5-final", "crop": "b", "verdict": "", "comment": "x"}, {"page": "other", "crop": "z", "verdict": "bad", "comment": ""},
            {"page": "g5-final", "crop": "a", "verdict": "bad", "comment": ""}, {"page": "g5-final", "crop": "b", "verdict": "", "comment": "again"},
            {"page": "g5-final", "crop": "c", "verdict": "", "comment": ""}]
    f.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    assert P.marked_crops(f) == ["b", "a"]  # order of the first mark; a record with no verdict and no comment is no mark; another page is ignored


def test_order_items():
    items = [{"id": "e1", "critical": 3, "minor": 0}, {"id": "e2", "critical": 1, "minor": 5}, {"id": "ok", "critical": 0, "minor": 0}, {"id": "m1", "critical": 0, "minor": 2}, {"id": "u1", "critical": 0, "minor": 0}]
    ids = [d["id"] for d in P.order_items(items, ["u1", "e2", "gone"])]
    assert ids == ["u1", "e2", "e1", "m1", "ok"]  # marked in the order of the marks, then critical, then minor, then id


def test_tags_of_a_known_crop():
    # rachmaninoff sonatas p0107 l3 c3 (the user's G5 crop; the heads step made it right): comentado + acordes + mejor + the set
    k = P.crop_tags(g5="A", g6="B", nochecker="B", steps=["heads"], sub_refused=False, scene_changed=True, marked=True, set_names=["gval"], crit5=2, crit6=0)
    assert k == ["comentado", "acordes", "mejor", "gval"]
    # the guard refused a figure correction: subgrupos; the checker is not what changed the reading now
    k = P.crop_tags(g5="A", g6="R", nochecker="R", steps=[], sub_refused=True, scene_changed=False, marked=True, set_names=["gval"], crit5=1, crit6=0)
    assert k == ["comentado", "subgrupos", "mejor", "gval"]
    # a reading that changed with no step and no guard: otro cambio; worse
    k = P.crop_tags(g5="A", g6="B", nochecker="B", steps=[], sub_refused=False, scene_changed=False, marked=False, set_names=["gval", "pdev"], crit5=0, crit6=1)
    assert k == ["otro", "peor", "gval", "pdev"]
    # the checker changed it and a zoom step too
    k = P.crop_tags(g5="A", g6="C", nochecker="B", steps=["adornozoom", "ornament"], sub_refused=False, scene_changed=True, marked=False, set_names=["pdev"], crit5=2, crit6=2)
    assert k == ["zoom", "ornamentos", "ia", "pdev"]
    # same reading as G5: no change tag, no better / worse
    assert P.crop_tags(g5="A", g6="A", nochecker="B", steps=["heads"], sub_refused=True, scene_changed=True, marked=False, set_names=["gval"], crit5=1, crit6=0) == ["gval"]


def test_labels_are_spanish_and_unique():
    keys = [k for k, _ in P.LABELS]
    assert len(keys) == len(set(keys)) and set(P.STEP_TAG.values()) <= set(keys)
    assert dict(P.LABELS)["comentado"] == "comentado en G5" and dict(P.LABELS)["peor"] == "peor que G5"


def test_reading_sources_fallback(tmp_path, monkeypatch):
    for s, crops in (("gval", ["x", "y"]), ("pdev", [])):
        monkeypatch.setattr(P, "run_dir", lambda set_name, name, t=tmp_path: t / set_name / name)
    monkeypatch.setattr(P, "crops_of", lambda s: ["x", "y"] if s == "gval" else [])
    (tmp_path / "gval" / "scene7" / "budget" / P.BUDGET).mkdir(parents=True)
    (tmp_path / "gval" / "scene7" / "nochecker").mkdir(parents=True)
    (tmp_path / "gval" / "scene7" / "budget" / P.BUDGET / "x.ann").write_text("B")
    (tmp_path / "gval" / "scene7" / "nochecker" / "y.ann").write_text("N")
    src = P.reading_sources("gval")
    assert src["x"][0] == "budget" and src["y"][0] == "nochecker" and src["y"][1].read_text() == "N"


def test_reorder_blob(tmp_path):
    data = {"title": "t</b>", "crops": [{"id": "a", "critical": 2, "minor": 0}, {"id": "b", "critical": 0, "minor": 0}, {"id": "c", "critical": 1, "minor": 0}]}
    blob = json.dumps(data, ensure_ascii=False)
    (tmp_path / "data.json").write_text(blob + "\n")
    (tmp_path / "index.html").write_text("<script>const D=" + blob.replace("</", "<\\/") + ";</script>")
    P._reorder(tmp_path, ["b"])
    new = json.loads((tmp_path / "data.json").read_text())
    assert [d["id"] for d in new["crops"]] == ["b", "a", "c"] and new["title"] == "t</b>"
    assert json.dumps(new, ensure_ascii=False).replace("</", "<\\/") in (tmp_path / "index.html").read_text()
