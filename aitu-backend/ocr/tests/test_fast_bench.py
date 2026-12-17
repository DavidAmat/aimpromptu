"""The speed bench (09 task 1.1): the JSON is well formed and agrees with the PDFs of the corpus. No segmentation is run."""

import json
from pathlib import Path

import pymupdf
import pytest

BENCH = Path(__file__).resolve().parents[3] / "context/implementations/09-ocr-fast/09-speed-bench.json"
NAMED = {
    "Chopin/archive/chopin_op2_variations.pdf": {9, 10, 11},
    "Chopin/nocturnes/nocturne_op9_no2.pdf": {1, 2},
    "Schubert/impromptus_moments_musicals.pdf": {6, 7},
}


@pytest.fixture(scope="module")
def bench():
    d = json.loads(BENCH.read_text())
    if not Path(d["root"]).exists():
        pytest.skip("the corpus is not mounted")
    return d


def count(root, rel):
    with pymupdf.open(Path(root) / rel) as d:
        return len(d)


def test_shape(bench):
    assert bench["version"] == 1 and isinstance(bench["seed"], int) and bench["written"]
    assert 35 <= len(bench["pages"]) <= 45
    for p in bench["pages"]:
        assert set(p) >= {"pdf", "page", "composer", "lineas", "staffs", "density", "class", "why"}
        assert p["class"] in ("light", "medium", "dense") and p["lineas"] >= 1 and p["page"] >= 1
        assert p["pdf"].split("/")[0] == p["composer"]
    assert len({(p["pdf"], p["page"]) for p in bench["pages"]}) == len(bench["pages"])
    s = bench["summary"]
    assert s["pages"] == len(bench["pages"]) and s["lineas"] == sum(p["lineas"] for p in bench["pages"])
    assert s["pdfs"] == len({p["pdf"] for p in bench["pages"]})


def test_pdfs_and_composers(bench):
    root = Path(bench["root"])
    assert len({p["pdf"] for p in bench["pages"]}) >= 8
    folders = {d.name for d in root.iterdir() if d.is_dir() and not d.name.startswith(".")}
    assert folders == {p["composer"] for p in bench["pages"]}
    assert {"light", "medium", "dense"} <= {p["class"] for p in bench["pages"]}


def test_named_pages(bench):
    have = {}
    for p in bench["pages"]:
        have.setdefault(p["pdf"], set()).add(p["page"])
    for pdf, pages in NAMED.items():
        assert pages <= have.get(pdf, set()), pdf
    assert sum(1 for p in bench["pages"] if p["why"].startswith("named set")) == 7


def test_page_numbers_exist(bench):
    counts = {}
    for p in bench["pages"]:
        n = counts.setdefault(p["pdf"], count(bench["root"], p["pdf"]))
        assert 1 <= p["page"] <= n, (p["pdf"], p["page"], n)


def test_test150(bench):
    t = bench["test150"]
    n = count(bench["root"], t["pdf"])
    assert n == t["pages"]
    assert 140 <= n <= 170 or "EXCEPTION" in t["why"]
    assert not t["pdf"].startswith("Chopin/") or "/archive/" in t["pdf"]  # not a one-work Chopin file
