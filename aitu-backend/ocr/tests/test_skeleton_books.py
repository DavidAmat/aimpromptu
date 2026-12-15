"""books.json and chopin_onework.json (09 task 3.1) obey the rules; no segmentation is run."""

import json
from pathlib import Path

import pytest

from lab.skeleton import books as B

DATA = Path(__file__).resolve().parents[1] / "dataset" / "skeleton"


@pytest.fixture(scope="module")
def doc():
    return json.loads((DATA / "books.json").read_text())


def test_rules_hold(doc):
    assert B.validate(doc) == []


def test_every_pdf_exists_with_the_listed_pages(doc):
    pymupdf = pytest.importorskip("pymupdf")
    if not B.PARTITURAS.exists():
        pytest.skip("no corpus on this machine")
    for b in doc["books"] + [doc["timing_only"]]:
        with pymupdf.open(B.PARTITURAS / b["pdf"]) as d:
            assert len(d) == b["pages"], b["pdf"]


def test_splits_and_former_heldout_books(doc):
    assert {b["split"] for b in doc["books"]} == {"dev", "blind"}
    former = {b["pdf"] for b in doc["books"] if b.get("was_heldout")}
    assert former == B.WAS_HELDOUT and len(former) == 6
    assert all(b["split"] == "dev" for b in doc["books"] if b.get("was_heldout"))
    t = doc["totals"]
    assert t["pages"] == sum(b["pages"] for b in doc["books"]) == t["dev"] + t["blind"]
    assert t["was_heldout"] == sum(b["pages"] for b in doc["books"] if b.get("was_heldout"))


def test_blind_books(doc):
    blind = [b for b in doc["books"] if b["split"] == "blind"]
    dev = {b["pdf"] for b in doc["books"] if b["split"] == "dev"}
    assert len(blind) == 5
    assert 700 <= sum(b["pages"] for b in blind) <= 950
    assert len({b["pdf"].split("/")[0] for b in blind}) >= 4
    assert {"mixed-volume", "variations", "multi-movement", "collection"} <= {b["kind"] for b in blind}
    assert not {b["pdf"] for b in blind} & dev
    # a scan or file of a dev book is never a blind book (same file, other copy of the series volume)
    for b in blind:
        assert b["pdf"] not in B.WAS_HELDOUT


def test_composers_have_several_books(doc):
    comps = {}
    for b in doc["books"]:
        comps.setdefault(b["pdf"].split("/")[0], []).append(b["split"])
    for c in ("Chopin", "Liszt", "Mozart", "Rachmaninoff", "Schubert"):
        assert len(comps[c]) >= 2


def test_validate_catches_broken_lists(doc):
    bad = json.loads(json.dumps(doc))
    bad["books"] = bad["books"][:10]
    assert B.validate(bad)
    bad = json.loads(json.dumps(doc))
    bad["books"][0]["pages"] = 400
    assert any("at most 350" in e for e in B.validate(bad))
    bad = json.loads(json.dumps(doc))
    for b in bad["books"]:
        if b["pdf"].startswith("Schubert/Klav"):
            b.pop("was_heldout")
    assert any("was held out" in e for e in B.validate(bad))
    bad = json.loads(json.dumps(doc))
    bad["books"][0]["split"] = "heldout"
    assert any("split 'heldout'" in e for e in B.validate(bad))
    bad = json.loads(json.dumps(doc))
    [b for b in bad["books"] if b["split"] == "blind"][0]["split"] = "dev"
    assert any("blind books" in e for e in B.validate(bad))
    bad = json.loads(json.dumps(doc))
    bad["books"] = [b for b in bad["books"] if not b["pdf"].startswith("Liszt")]
    assert any("Liszt" in e for e in B.validate(bad))


def test_debussy_is_the_timing_book_only(doc):
    assert doc["timing_only"]["pdf"] == "Debussy/full_works.pdf"
    assert all(not b["pdf"].startswith("Debussy") for b in doc["books"])


@pytest.mark.parametrize("name,want", [
    ("Chopin/nocturnes/nocturne_op9_no2.pdf", {"genre": "nocturne", "opus": 9, "number": 2, "catalogue": None}),
    ("Chopin/mazurkas/mazurka_op6_no1.pdf", {"genre": "mazurka", "opus": 6, "number": 1}),
    ("Chopin/mazurkas/mazurka_b134.pdf", {"genre": "mazurka", "opus": None, "catalogue": "B. 134"}),
    ("Chopin/etudes/etude_b130_no2.pdf", {"genre": "etude", "catalogue": "B. 130", "number": 2}),
    ("Chopin/waltzes/waltz_op69_no1_bis.pdf", {"genre": "waltz", "opus": 69, "number": 1, "variant": "bis"}),
    ("Chopin/ballades/ballade_op23.pdf", {"genre": "ballade", "opus": 23, "number": None}),
])
def test_onework_names_parse(name, want):
    got = B.parse_onework(name)
    assert got is not None
    for k, v in want.items():
        assert got[k] == v


@pytest.mark.parametrize("name", ["Chopin/archive/nocturnes.pdf", "Chopin/archive/mazurkas.pdf", "Chopin/preludes/op28.pdf",
                                  "Chopin/nocturnes/nocturnes.pdf", "Chopin/archive/Feuille_d_Album.pdf",
                                  "Chopin/archive/piano_concerto_2.pdf.pdf"])
def test_names_that_may_hold_several_works_are_excluded(name):
    assert B.parse_onework(name) is None


def test_onework_file(doc):
    d = json.loads((DATA / "chopin_onework.json").read_text())
    assert d["count"] == len(d["files"]) > 150
    assert all(f["pdf"].startswith("Chopin/") for f in d["files"])
    assert all(f["opus"] is not None or f["catalogue"] for f in d["files"])
    books = {b["pdf"] for b in doc["books"]}
    assert not books & {f["pdf"] for f in d["files"]}
