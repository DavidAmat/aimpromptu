"""full/g4.py tags (3B.4.7): off by default (no ``--tags``: no tag in the data or the page); with them every crop carries its keys, the page an intro line and one filter button per label."""

import json
from pathlib import Path

import pytest

from lab.granular.full import g4

READINGS = Path("/mnt/ssd2/aimpromptu/ocr/granular/final4/gval/reader")
IDS = ["schumman__piano_works_4__p0083__l6__c1", "rachmaninoff__piano_concerto_no3__p0008__l5__c4"]

pytestmark = pytest.mark.skipif(not (READINGS / f"{IDS[0]}.ann").is_file(), reason="the readings of the final run are not here")


def _build(tmp_path, tags):
    ids = tmp_path / "ids.txt"
    ids.write_text("\n".join(IDS) + "\n")
    out = tmp_path / "g4"
    args = ["--readings", str(READINGS), "--crops", str(ids), "--out", str(out), "--title", "T"]
    if tags is not None:
        tf = tmp_path / "tags.json"
        tf.write_text(json.dumps(tags, ensure_ascii=False))
        args += ["--tags", str(tf)]
    assert g4.main(args) == 0
    return out, json.loads((out / "data.json").read_text()), (out / "index.html").read_text()


def test_default_has_no_tags(tmp_path):
    _, data, page = _build(tmp_path, None)
    assert "tags" not in data and all("tags" not in d for d in data["crops"]) and "intro" not in data
    assert "tagbar" not in page and "TAGS" not in page and "Filtrar" not in page


def test_tags(tmp_path):
    tags = {"intro": "Qué mirar: algo.", "labels": [["zoom", "zoom en pasajes densos"], ["grupos", "grupos y palos"]], "crops": {IDS[0]: ["zoom"], IDS[1]: ["zoom", "grupos"]}}
    _, data, page = _build(tmp_path, tags)
    assert data["tags"] == [["zoom", "zoom en pasajes densos"], ["grupos", "grupos y palos"]] and data["intro"] == "Qué mirar: algo."
    assert {d["id"]: d["tags"] for d in data["crops"]} == {IDS[0]: ["zoom"], IDS[1]: ["zoom", "grupos"]}
    assert "tagbar" in page and "Filtrar por lo que cambió" in page and 'setFilter = function' in page
    # the base page is the same text, the tags only add a style block and a script
    (tmp_path / "p").mkdir()
    _, _, plain = _build(tmp_path / "p", None)
    assert page.count("<script>") == plain.count("<script>") + 1


def test_a_crop_without_tags_gets_an_empty_list(tmp_path):
    _, data, _ = _build(tmp_path, {"labels": [["zoom", "z"]], "crops": {IDS[0]: ["zoom"]}})
    assert {d["id"]: d["tags"] for d in data["crops"]} == {IDS[0]: ["zoom"], IDS[1]: []}
