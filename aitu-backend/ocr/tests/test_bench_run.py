"""The dataset reader and the benchmark runner on a tiny made-up dataset (no images), counted by hand."""

import csv
import json

import pytest

from aitu_ocr.dataset import DatasetError, load
from lab import bench, ocrs

CTX = "ctx U=treble L=bass key=0"
W = f"ann 1\n{CTX}\n"
# c1: 11 heads and 2 bar lines (13 items).
C1 = W + """U: E5:8 up b1 L: C3,G3:4
U: F5:8 up b1
U: G5:4 L: E3:4
bar
U: ~G5:8. dn b2 L: C3:2
U: A5:16 dn b2
U: #F5:4 L: D3:4
bar
"""
C2 = W + "key 2b\nU: B4:4 L: C3:4\nbar\n"  # 2 heads, an armadura, a bar (4 items)
C3 = (
    W + "U: C5:8 up b1 t1=3 L: C3:4\nU: E5:8 up b1 t1=3\nU: G5:8 up b1 t1=3\nbar\n"
)  # 4 heads, a number, a bar
C4 = W + "U: B4:8 gr/\nU: C5:4 L: C3:4\nU: D5:4 sm L: G2:4\nbar\n"  # 5 heads, a bar
TRUTH = {"c1": C1, "c2": C2, "c3": C3, "c4": C4}  # c5 has no ground truth
SPLITS = {"c1": "test", "c2": "test", "c3": "test", "c4": "train", "c5": "train"}
SAMPLES = [
    ("s1", "c1", "grupos", "corcheas"),
    ("s2", "c2", "armaduras", "cambios"),
    ("s3", "c3", "grupos", "corcheas"),
    ("s4", "c1", "figuras", "negras"),  # one crop in two samples
    ("s5", "c4", "figuras", "blancas"),
    ("s6", "c9", "figuras", "blancas"),  # no such crop
    ("s7", "c5", "figuras", "blancas"),  # its crop has no ground truth
]
# Readings of the OCR `folder`: c1 a head moved one step, c2 another armadura, c3 the parts out of order (it does not
# validate, but it means the same), c4 nothing.
READ = {
    "c1": C1.replace("U: F5:8 up b1", "U: G5:8 up b1"),
    "c2": C2.replace("key 2b", "key 3b"),
    "c3": C3.replace("U: C5:8 up b1 t1=3 L: C3:4", "L: C3:4 U: C5:8 up b1 t1=3"),
}


def crop(cid: str) -> dict:
    return {
        "id": cid,
        "pdf": "made-up.pdf",
        "page": 1,
        "dpi": 300,
        "box": [0, 0, 10, 10],
        "linea_box": [0, 0, 20, 10],
        "linea": 1,
        "compases": [1],
        "ctx": CTX,
        "image": f"{cid}.png",
        "linea_image": f"{cid}.linea.png",
    }


@pytest.fixture
def dataset(tmp_path):
    folder = tmp_path / "ds"
    (folder / "ann").mkdir(parents=True)
    (folder / "crops.jsonl").write_text("".join(json.dumps(crop(c)) + "\n" for c in SPLITS))
    (folder / "samples.jsonl").write_text(
        "".join(
            json.dumps({"id": i, "crop": c, "section": s, "subsection": ss, "shows": "x"}) + "\n"
            for i, c, s, ss in SAMPLES
        )
    )
    for cid, text in TRUTH.items():
        (folder / "ann" / f"{cid}.ann").write_text(text)
    (folder / "splits.csv").write_text(
        "crop,split\n" + "".join(f"{c},{s}\n" for c, s in SPLITS.items())
    )
    reads = tmp_path / "reads"
    reads.mkdir()
    for cid, text in READ.items():
        (reads / f"{cid}.ann").write_text(text)
    return folder


def go(dataset, tmp_path, ocr, split="all", **kw):
    return bench.run(
        ocr, split, dataset=dataset, images=tmp_path / "img", runs=tmp_path / "runs", **kw
    )


def test_load_and_the_split_filter(dataset):
    ds = load(dataset)
    assert list(ds.crops) == ["c1", "c2", "c3", "c4"]
    assert [s.id for s in ds.samples] == ["s1", "s2", "s3", "s4", "s5"]
    assert (ds.skipped_crops, ds.skipped_samples) == (1, 2)
    assert any("c5" in w and "no ground truth" in w for w in ds.warnings)
    assert any("s6" in w and "no crop c9" in w for w in ds.warnings)
    test = load(dataset, split="test")
    assert list(test.crops) == ["c1", "c2", "c3"] and [s.id for s in test.samples] == [
        "s1",
        "s2",
        "s3",
        "s4",
    ]
    assert (test.skipped_crops, test.skipped_samples) == (0, 1)
    train = load(dataset, split="train")
    assert list(train.crops) == ["c4"]
    assert (train.skipped_crops, train.skipped_samples) == (1, 2)  # s6 has no crop in any split
    (dataset / "splits.csv").unlink()
    assert {c.split for c in load(dataset, split="all").crops.values()} == {"all"}


def test_broken_files_give_clear_errors(dataset):
    (dataset / "samples.jsonl").write_text('{"id": "s1", "crop": "c1"}\n')
    with pytest.raises(
        DatasetError, match="samples.jsonl:1: the fields section, subsection are missing"
    ):
        load(dataset)
    (dataset / "crops.jsonl").write_text("not json\n")
    with pytest.raises(DatasetError, match="crops.jsonl:1: not a JSON object"):
        load(dataset)


def test_truth_scores_one_everywhere(dataset, tmp_path):
    s = go(dataset, tmp_path, "truth")
    one = {"accuracy": 1.0, "accuracy (intra-muestra)": 1.0, "accuracy (notas)": 1.0}
    assert {k: s["global"][k] for k in one} == one
    for sc in list(s["sections"].values()) + [
        x for d in s["subsections"].values() for x in d.values()
    ]:
        assert {k: sc[k] for k in one} == one
    assert s["counts"]["unreadable"] == s["counts"]["invalid"] == 0


def test_empty_scores_zero_where_there_are_items(dataset, tmp_path):
    s = go(dataset, tmp_path, "empty")
    g = s["global"]
    assert g["accuracy"] == g["accuracy (notas)"] == g["accuracy (intra-muestra, strict)"] == 0
    # intra counts a missing tuplet number (minor) as right: a little above 0
    assert 0 < g["accuracy (intra-muestra)"] < 0.1
    rows = list(csv.DictReader((tmp_path / "runs/empty/all/samples.csv").open()))
    assert all(float(r["accuracy (intra-muestra, strict)"]) == 0 and r["items_right"] == "0" for r in rows)
    assert (tmp_path / "runs/empty/all/ann/c1.ann").read_text() == W


def test_folder_run_gives_the_numbers_counted_by_hand(dataset, tmp_path):
    s = go(dataset, tmp_path, "folder", run_name="old", ann_dir=tmp_path / "reads")
    # strict, s1, s4: c1 -> 0, 11/14, 10/12; s2: c2 -> 0, 3/4, 2/2; s3: c3 -> 1, 1, 4/4; s5: c4 unreadable -> 0, 0, 0/5
    # critical only: c1 -> 0, 12/14 (E5's grupo is minor), 10/12; the others as strict
    g = s["global"]
    assert g["samples"] == 5
    assert g["accuracy"] == g["accuracy (strict)"] == pytest.approx(1 / 5)
    assert g["accuracy (intra-muestra, strict)"] == pytest.approx(
        (11 / 14 + 3 / 4 + 1 + 11 / 14 + 0) / 5
    )
    assert g["accuracy (intra-muestra)"] == pytest.approx((12 / 14 + 3 / 4 + 1 + 12 / 14 + 0) / 5)
    assert g["accuracy (notas)"] == pytest.approx((10 + 2 + 4 + 10 + 0) / (12 + 2 + 4 + 12 + 5))
    assert g["accuracy (notas, place)"] == g["accuracy (notas)"]
    # critical: c1 twice (F5 missing, G5 extra), c2 (the armadura), c4 unreadable (5 heads and the bar missing); minor:
    # the grupo of the E5 unit of c1, twice
    assert (g["critical"], g["minor"]) == (2 + 2 + 1 + 6, 2)
    grupos = s["sections"]["grupos"]
    assert (grupos["accuracy"], grupos["samples"]) == (0.5, 2)
    assert grupos["accuracy (intra-muestra, strict)"] == pytest.approx((11 / 14 + 1) / 2)
    assert grupos["accuracy (intra-muestra)"] == pytest.approx((12 / 14 + 1) / 2)
    assert grupos["accuracy (notas)"] == pytest.approx(14 / 16)
    assert s["sections"]["figuras"]["accuracy (notas)"] == pytest.approx(10 / 17)
    assert s["subsections"]["armaduras"]["cambios"]["accuracy (intra-muestra)"] == pytest.approx(
        0.75
    )
    c = s["counts"]
    assert (c["samples"], c["crops"], c["readings_missing"], c["unreadable"], c["invalid"]) == (
        5,
        4,
        1,
        1,
        1,
    )
    assert (c["skipped_crops"], c["skipped_samples"]) == (1, 2)
    assert [(a, b) for a, b, _ in bench.worst_subsections(s)] == [
        ("figuras", "blancas"),
        ("armaduras", "cambios"),
        ("figuras", "negras"),
        ("grupos", "corcheas"),
    ]


def test_the_files_written(dataset, tmp_path):
    go(dataset, tmp_path, "folder", run_name="old", ann_dir=tmp_path / "reads")
    out = tmp_path / "runs/old/all"
    assert sorted(p.name for p in (out / "ann").iterdir()) == ["c1.ann", "c2.ann", "c3.ann"]
    assert (out / "ann/c3.ann").read_text() == READ["c3"]  # as given
    saved = json.loads((out / "metrics.json").read_text())
    assert saved["ocr"] == "folder" and saved["run"] == "old" and saved["split"] == "all"
    assert set(saved) >= {"global", "sections", "subsections", "counts", "seconds_per_crop"}
    rows = list(csv.DictReader((out / "samples.csv").open()))
    assert [r["sample"] for r in rows] == ["s1", "s2", "s3", "s4", "s5"]
    s1 = rows[0]
    assert (s1["crop"], s1["section"], s1["subsection"]) == ("c1", "grupos", "corcheas")
    assert (s1["heads_truth"], s1["heads_extra"], s1["heads_right_place"]) == ("11", "1", "10")
    assert (s1["items_truth"], s1["items_extra"], s1["items_right"]) == ("13", "1", "11")
    assert float(s1["accuracy (intra-muestra, strict)"]) == pytest.approx(11 / 14, abs=1e-6)
    assert float(s1["accuracy (intra-muestra)"]) == pytest.approx(12 / 14, abs=1e-6)
    assert (s1["heads_right_notas"], s1["heads_critical_extra"]) == ("10", "1")
    assert (s1["items_critical_truth"], s1["items_critical_extra"]) == ("12", "1")
    assert (s1["n_critical"], s1["n_minor"]) == ("2", "1")  # F5 missing, G5 extra; the grupo of E5
    assert (rows[4]["unreadable"], rows[2]["invalid"], rows[2]["accuracy"]) == ("1", "1", "1.0")


def test_the_page_shows_the_worst_subsection_first(dataset, tmp_path):
    go(dataset, tmp_path, "folder", run_name="old", ann_dir=tmp_path / "reads")
    page = (tmp_path / "runs/old/all/report.html").read_text()
    order = [
        page.index(f'id="s-{a}--{b}"')
        for a, b in [
            ("figuras", "blancas"),
            ("armaduras", "cambios"),
            ("figuras", "negras"),
            ("grupos", "corcheas"),
        ]
    ]
    assert order == sorted(order)
    for word in [
        "accuracy (intra-muestra)",
        "accuracy (notas)",
        "sección",
        "subsección",
        "muestra",
        "pasaje",
        "anotación correcta",
        "lectura del OCR",
    ]:
        assert word in page
    assert "<script" not in page
    assert 'src="../../../img/c1.png"' in page
    assert "falta la nota F5" in page and "sobra la nota G5" in page
    assert "`key 3b` en lugar de `key 2b`" in page
    assert "el OCR no dio lectura" in page and "la lectura no valida" in page
    # severity: the wrong items with their severity, critical first; the strict numbers in a smaller line
    assert "[crítico]" in page and "[menor]" in page and 'class="strict"' in page and "estricta" in page
    assert "el grupo de la unidad U" in page
    assert page.index("falta la nota F5") < page.index("el grupo de la unidad U")  # critical first
    assert '<span class="bad">  4  U: G5:8 up b1</span>' in page  # the wrong line of the reading
    assert '<span class="bad">  4  U: F5:8 up b1</span>' in page  # ...and of the ground truth


def test_limit_and_split(dataset, tmp_path):
    s = go(dataset, tmp_path, "truth", split="test", limit=1)
    assert (s["counts"]["crops"], s["counts"]["samples"]) == (1, 2)
    assert (tmp_path / "runs/truth/test/report.html").is_file()


def test_the_registry_and_the_command_line(dataset, tmp_path, capsys):
    assert {"truth", "empty", "folder"} <= set(ocrs.names())
    with pytest.raises(SystemExit, match="no OCR `nope`"):
        ocrs.get("nope")
    with pytest.raises(SystemExit, match="--ann-dir"):
        go(dataset, tmp_path, "folder")
    code = bench.main(
        [
            "--ocr",
            "empty",
            "--split",
            "test",
            "--dataset",
            str(dataset),
            "--images",
            str(tmp_path),
            "--runs",
            str(tmp_path / "r"),
        ]
    )
    out = capsys.readouterr().out
    assert code == 0 and out.startswith("global: accuracy 0.000")
    assert "armaduras / cambios" in out and str(tmp_path / "r/empty/test/report.html") in out
