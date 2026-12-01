"""The per-crop review page (lab.review /compases) and the per-crop verdict, on a temporary dataset and reviews file."""

import json

import pytest
from fastapi.testclient import TestClient

from lab.review import data, server

ANN = "ann 1\nctx U=treble L=bass key=0\nU: E5:4 up\nbar\n"


class FakeDrawer:
    def draw(self, ann, version=None):
        return {"svg": "", "error": "", "problems": [], "px_per_space": 10.0}

    def space(self, image, version=None):
        return None


env_backup = [None]


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(data, "ONTOLOGY", tmp_path / "ontology.yaml")
    monkeypatch.setattr(data, "engine_version", lambda: "test")
    folder, images = tmp_path / "ds", tmp_path / "imgs"
    (folder / "ann").mkdir(parents=True)
    images.mkdir()
    n_crops = 45
    crops, samples = [], []
    for i in range(n_crops):
        c = f"pdf__p1__l1__c{i}"
        crops.append({"id": c, "pdf": "pdf", "page": 1, "linea": 1, "compases": [i]})
        (folder / "ann" / f"{c}.ann").write_text(ANN)
        for sec, sub in (("figuras", "negras"), ("grupos", "corcheas")):
            samples.append({"id": f"{c}#{sub}", "crop": c, "section": sec, "subsection": sub, "shows": "x"})
    (folder / "crops.jsonl").write_text("".join(json.dumps(o) + "\n" for o in crops))
    (folder / "samples.jsonl").write_text("".join(json.dumps(o) + "\n" for o in samples))
    reviews = tmp_path / "reviews.jsonl"
    backup = tmp_path / "backup" / "reviews-backup.jsonl"
    app = server.App([data.Dataset("t", folder, images)], reviews, tmp_path / "cache", backup)
    app.drawer = FakeDrawer()
    env_backup[0] = backup
    return TestClient(server.create(app)), folder, reviews


def lines(path):
    return [json.loads(x) for x in path.read_text().splitlines()] if path.is_file() else []


def test_pages_and_pagination(env):
    client, _, _ = env
    assert "Revisar por compás" in client.get("/").text
    r1, r2 = client.get("/compases"), client.get("/compases?p=2")
    assert r1.status_code == r2.status_code == 200
    assert r1.text.count('class="card"') == 40 and r2.text.count('class="card"') == 5
    assert "página 1 de 2" in r1.text and "página 2 de 2" in r2.text
    assert "figuras/negras" in r1.text and "grupos/corcheas" in r1.text


def test_review_first_order_and_reason(env):
    client, folder, _ = env
    (folder / "review-first.txt").write_text("pdf__p1__l1__c44\tdudas del comprobador\nnope\npdf__p1__l1__c3\n")
    text = client.get("/compases").text
    assert text.index("pdf__p1__l1__c44") < text.index("pdf__p1__l1__c3") < text.index("pdf__p1__l1__c0")
    assert "dudas del comprobador" in text


def test_crop_verdict_writes_a_line_per_sample(env):
    client, _, reviews = env
    crop = "pdf__p1__l1__c2"
    res = client.post("/api/verdict-crop", json={"dataset": "t", "crop": crop, "verdict": "mal", "note": "n"})
    assert res.status_code == 200 and res.json()["status"] == "mal"
    got = lines(reviews)
    assert sorted(o["sample"] for o in got) == [f"{crop}#corcheas", f"{crop}#negras"]
    assert all(o["verdict"] == "mal" and o["note"] == "n" and o["crop"] == crop and o["dataset"] == "t" for o in got)
    assert client.get("/compases?estado=mal").text.count('class="card"') == 1
    assert client.get("/compases?estado=sin-revisar&p=2").text.count('class="card"') == 4
    # a sample's card shows the verdict of the crop
    page = client.get("/s/figuras/negras").text
    assert "compás revisado: mal — n" in page
    # a later bien on one sample only: the crop is still mal through the other sample
    client.post("/api/verdict", json={"dataset": "t", "sample": f"{crop}#negras", "verdict": "bien"})
    assert client.get("/compases?estado=mal").text.count('class="card"') == 1
    client.post("/api/verdict-crop", json={"dataset": "t", "crop": crop, "verdict": "bien"})
    assert client.get("/compases?estado=bien").text.count('class="card"') == 1


def test_bad_crop_verdict(env):
    client, _, reviews = env
    assert client.post("/api/verdict-crop", json={"dataset": "t", "crop": "zzz", "verdict": "bien"}).status_code == 404
    assert client.post("/api/verdict-crop", json={"dataset": "t", "crop": "pdf__p1__l1__c1",
                                                  "verdict": "x"}).status_code == 400
    assert lines(reviews) == []


def test_backup_gets_every_line_and_reviews_is_only_appended(env):
    client, _, reviews = env
    crop = "pdf__p1__l1__c5"
    client.post("/api/verdict-crop", json={"dataset": "t", "crop": crop, "verdict": "mal", "note": "uno"})
    before = reviews.read_text()
    client.post("/api/verdict-crop", json={"dataset": "t", "crop": "pdf__p1__l1__c6", "verdict": "bien"})
    assert reviews.read_text().startswith(before)
    assert env_backup[0].read_text() == reviews.read_text()
    assert len(lines(env_backup[0])) == 4


def test_saved_verdict_shows_when_the_page_is_opened_again(env):
    client, _, _ = env
    crop = "pdf__p1__l1__c7"
    note = "la blanca está en el compás equivocado\ny falta la ligadura"
    client.post("/api/verdict-crop", json={"dataset": "t", "crop": crop, "verdict": "mal", "note": note})
    text = client.get("/compases?estado=mal").text
    assert "Guardado ✓" in text and "la blanca está en el compás equivocado" in text
    assert 'data-status="mal"' in text
    # the form is pre-filled with the note to edit it
    assert f'<textarea rows="3">{note}</textarea>' in text
    assert "En esta página: 1 revisados de 1" in text
    # a "bien" is recorded and shown
    client.post("/api/verdict-crop", json={"dataset": "t", "crop": "pdf__p1__l1__c8", "verdict": "bien"})
    assert "En esta página: 2 revisados de 40" in client.get("/compases").text


def test_rest_button_and_save_all_hooks(env):
    client, _, _ = env
    text = client.get("/compases").text
    assert "Marcar como bien los no revisados de esta página" in text and 'id="bien-rest"' in text
    js = client.get("/static/review.js").text
    assert "Guardar todo" in js and "localStorage" in js


def test_api_reviews_returns_latest(env):
    client, _, _ = env
    assert client.get("/api/reviews").json() == []
    crop = "pdf__p1__l1__c9"
    client.post("/api/verdict-crop", json={"dataset": "t", "crop": crop, "verdict": "mal", "note": "a"})
    client.post("/api/verdict-crop", json={"dataset": "t", "crop": crop, "verdict": "mal", "note": "b"})
    got = client.get("/api/reviews").json()
    assert len(got) == 2 and {o["note"] for o in got} == {"b"} and {o["crop"] for o in got} == {crop}
