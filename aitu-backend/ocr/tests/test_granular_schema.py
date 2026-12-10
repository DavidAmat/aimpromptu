import copy
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from lab.granular import schema
from lab.granular.schema import load_categories, validate_file, validate_sample

OCR = Path(__file__).resolve().parents[1]
README = OCR / "dataset" / "granular" / "README.md"


def good():
    return {
        "id": "crop-a#figuras-sueltas-1", "categoria": "figuras-sueltas", "subgrupo": "negra",
        "rasgos": ["palo-arriba"], "crop": "crop-a", "tile": "crop-a#figuras-sueltas-1.png",
        "tile_box": [100, 50, 200, 150],
        "boxes": [
            {"label": "cabeza", "x0": 10, "y0": 60, "x1": 30, "y1": 75, "main": True, "pentagrama": "U"},
            {"label": "palo", "x0": 28, "y0": 5, "x1": 32, "y1": 70, "main": True},
            {"label": "cabeza", "x0": 60, "y0": 20, "x1": 80.5, "y1": 40, "main": False},
        ],
        "source": "auto", "status": "auto", "split": None,
    }


def errs_with(**changes):
    d = good()
    d.update(changes)
    return validate_sample(d)


def test_good_sample():
    assert validate_sample(good()) == []


def test_optional_fields_and_split_values():
    d = good()
    d.update(fields={"figure": 4}, unknown_inside=2, note="x", split="val", source="haiku", status="to-review")
    assert validate_sample(d) == []
    d["unknown_inside"] = {"cabeza": 1}
    assert validate_sample(d) == []


def test_missing_and_unknown_fields():
    d = good()
    del d["tile_box"]
    assert any("missing fields: tile_box" in e for e in validate_sample(d))
    d = good()
    d["extra"] = 1
    assert any("unknown fields: extra" in e for e in validate_sample(d))
    assert validate_sample([]) == ["sample is not an object"]


def test_categoria_and_subgrupo():
    assert any("categoria" in e for e in errs_with(categoria="nope"))
    assert any("subgrupo" in e for e in errs_with(subgrupo="redonda-o-blanca"))  # a silencios subgrupo
    assert any("subgrupo" in e for e in errs_with(subgrupo=None))


def test_rasgos():
    assert any("not allowed" in e for e in errs_with(rasgos=["con-silencio"]))
    assert any("repeated" in e for e in errs_with(rasgos=["palo-arriba", "palo-arriba"]))
    assert any("rasgos" in e for e in errs_with(rasgos="palo-arriba"))
    assert errs_with(rasgos=[]) == []


@pytest.mark.parametrize("field,value", [("source", "gpt"), ("status", "done"), ("split", "dev"), ("tile", ""), ("crop", 3)])
def test_enum_and_string_fields(field, value):
    assert errs_with(**{field: value})


def test_tile_box():
    for tb in ([1, 2, 3], [0, 0, 10.5, 10], [0, 0, 0, 10], [0, 5, 10, 5], "abcd", [True, 0, 4, 4]):
        assert any("tile_box" in e for e in errs_with(tile_box=tb)), tb


def test_box_label_and_coordinates():
    for change in ({"label": "silencio"}, {"label": None}):
        d = good()
        d["boxes"][0].update(change)
        assert any("label" in e for e in validate_sample(d))
    # tile is 100 x 100
    for change in ({"x1": 100.5}, {"x0": -1}, {"y1": 101}, {"x0": 30}, {"y0": 75}, {"x0": "3"}, {"x1": None}):
        d = good()
        d["boxes"][0].update(change)
        assert validate_sample(d), change
    d = good()
    d["boxes"][0].update(x0=0, y0=0, x1=100, y1=100)
    assert validate_sample(d) == []
    d = good()
    del d["boxes"][0]["y1"]
    assert validate_sample(d)


def test_box_not_object_and_boxes_not_list():
    d = good()
    d["boxes"].append("x")
    assert any("not an object" in e for e in validate_sample(d))
    assert any("boxes" in e for e in errs_with(boxes={}))


def test_main():
    d = good()
    for b in d["boxes"]:
        b["main"] = False
    assert any("no box with main true" in e for e in validate_sample(d))
    d = good()
    d["boxes"] = []
    assert any("no box with main true" in e for e in validate_sample(d))
    d = good()
    d["boxes"][0]["main"] = "yes"
    assert any("main must be" in e for e in validate_sample(d))
    d = good()
    for b in d["boxes"]:
        del b["main"]
    assert any("no box with main true" in e for e in validate_sample(d))


def test_level_only_on_linea_gruesa():
    d = good()
    d["categoria"], d["subgrupo"], d["rasgos"] = "grupos", "2-corcheas", []
    d["id"] = "crop-a#grupos-1"
    d["boxes"].append({"label": "linea-gruesa", "x0": 10, "y0": 5, "x1": 60, "y1": 12, "level": 2, "main": True})
    assert validate_sample(d) == []
    d["boxes"][-1]["level"] = 0
    assert any("level" in e for e in validate_sample(d))
    d["boxes"][-1]["level"] = 1.5
    assert any("level" in e for e in validate_sample(d))
    d["boxes"][-1]["level"] = 1
    d["boxes"][0]["level"] = 1
    assert any("only on linea-gruesa" in e for e in validate_sample(d))


def test_id():
    for bad in ("crop-a#figuras-sueltas-0", "crop-a#figuras-sueltas-x", "crop-b#figuras-sueltas-1",
                "crop-a#grupos-1", "crop-a#figuras-sueltas-01", "crop-a-figuras-sueltas-1", 5):
        assert any("id" in e for e in errs_with(id=bad)), bad
    assert errs_with(id="crop-a#figuras-sueltas-12") == []
    # a crop name with special characters
    d = good()
    d["crop"] = "a.b(1)#x"
    d["id"] = "a.b(1)#x#figuras-sueltas-3"
    assert validate_sample(d) == []


def test_bad_optional_types():
    assert errs_with(fields=[1])
    assert errs_with(unknown_inside=-1)
    assert errs_with(unknown_inside="2")
    assert errs_with(note=3)


def test_validate_file(tmp_path):
    a = good()
    b = good()
    b["id"] = "crop-a#figuras-sueltas-2"
    b["subgrupo"] = "acorde"
    bad = copy.deepcopy(good())
    bad["id"] = "crop-a#figuras-sueltas-3"
    bad["source"] = "x"
    dup = copy.deepcopy(a)
    p = tmp_path / "samples.jsonl"
    p.write_text("\n".join([json.dumps(x) for x in (a, b, bad, dup)] + ["", "{not json"]) + "\n")
    r = validate_file(p)
    assert r["n"] == 5
    assert r["by_categoria"] == {"figuras-sueltas": 4}
    assert r["by_subgrupo"] == {"figuras-sueltas/negra": 3, "figuras-sueltas/acorde": 1}
    assert r["duplicates"] == ["crop-a#figuras-sueltas-1"]
    assert list(r["errors"]) == ["crop-a#figuras-sueltas-3", "line 6"]


def test_cli(tmp_path):
    p = tmp_path / "s.jsonl"
    p.write_text(json.dumps(good()) + "\n")
    cmd = [sys.executable, "-m", "lab.granular.schema", str(p)]
    r = subprocess.run(cmd, cwd=OCR, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "figuras-sueltas: 1" in r.stdout and "negra: 1" in r.stdout
    d = good()
    d["status"] = "bad"
    p.write_text(json.dumps(d) + "\n")
    r = subprocess.run(cmd, cwd=OCR, capture_output=True, text=True)
    assert r.returncode == 1
    assert "ERROR crop-a#figuras-sueltas-1" in r.stdout


# --- categories.yaml against README section 2 ---

def readme_table():
    text = README.read_text(encoding="utf-8")
    sec = text.split("## 2.", 1)[1].split("\n## 3.", 1)[0]
    rows = {}
    for line in sec.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if line.startswith("| `") and len(cells) == 3:
            rows[cells[0].strip("`")] = [re.findall(r"`([^`]+)`", c) for c in cells[1:]]
    sec_rasgos = re.search(r"Rasgo slugs.*?\n\n", sec, re.S).group(0)
    return rows, set(re.findall(r"`([^`]+)`", sec_rasgos))


def test_yaml_matches_readme():
    rows, rasgos = readme_table()
    cats = load_categories()["categorias"]
    assert len(rows) == 10
    assert set(cats) == set(rows)
    for slug, (subs, labels) in rows.items():
        assert list(cats[slug]["subgrupos"]) == subs, slug
        assert cats[slug]["labels"] == labels, slug
    used = set()
    for c in cats.values():
        used |= set(c["rasgos"])
    assert used == rasgos


def test_yaml_names_and_colors():
    data = load_categories()
    for slug, c in data["categorias"].items():
        assert c["name"] and all(c["subgrupos"].values()) and all(c["rasgos"].values()), slug
    assert data["categorias"]["figuras-sueltas"]["name"] == "Figuras sueltas"
    assert data["categorias"]["puntillos"]["name"] == "Puntillos"
    colors = data["label_colors"]
    all_labels = {l for c in data["categorias"].values() for l in c["labels"]}
    assert set(colors) == all_labels
    assert all(re.fullmatch(r"#[0-9a-f]{6}", v) for v in colors.values())
    assert len(set(colors.values())) == len(colors)
