"""The /errores page (lab.review): the crops of review2.csv, their state badge and the filter by group."""

import json

import pytest
from fastapi.testclient import TestClient

from lab.review import data, server

ANN = "ann 1\nctx U=treble L=bass key=0\nU: E5:4 up\nbar\n"
NEW = ANN.replace("E5", "F5")


class FakeDrawer:
    def draw(self, ann, version=None):
        return {"svg": "", "error": "", "problems": [], "px_per_space": 10.0}

    def space(self, image, version=None):
        return None


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(data, "ONTOLOGY", tmp_path / "ontology.yaml")
    monkeypatch.setattr(data, "engine_version", lambda: "test")
    folder, images = tmp_path / "ds", tmp_path / "imgs"
    (folder / "ann").mkdir(parents=True)
    images.mkdir()
    crops = ["c-fixed", "c-same", "c-gone", "c-rej", "c-new", "c-odd"]
    (folder / "crops.jsonl").write_text("".join(json.dumps({"id": c, "pdf": "pdf"}) + "\n" for c in crops))
    samples = [{"id": f"{c}#a", "crop": c, "section": "figuras", "subsection": "negras", "shows": "x",
                "status": "rejected" if c == "c-rej" else "accepted"} for c in crops]
    (folder / "samples.jsonl").write_text("".join(json.dumps(o) + "\n" for o in samples))
    for c in crops:
        if c != "c-gone":
            (folder / "ann" / f"{c}.ann").write_text(NEW if c == "c-fixed" else ANN)
    reviews = tmp_path / "reviews.jsonl"
    old = [{"time": "2026-12-04T11:00:30+01:00", "dataset": "t", "sample": f"{c}#a", "crop": c,
            "ann_sha1": data.sha1(ANN), "verdict": "mal", "note": ""} for c in crops]
    old.append({"time": "2026-12-04T18:00:00+01:00", "dataset": "t", "sample": "c-same#a", "crop": "c-same",
                "ann_sha1": data.sha1(ANN), "verdict": "bien", "note": ""})
    reviews.write_text("".join(json.dumps(o) + "\n" for o in old))
    csv_path = tmp_path / "review2.csv"
    csv_path.write_text(
        "crop,group,time,note\n"
        'c-fixed,armaduras,2026-12-04T11:00,"nota del usuario\ncon dos líneas"\n'
        "c-same,armaduras,2026-12-04T11:00,sigue igual\n"
        "c-gone,quitar,2026-12-04T11:00,sin anotación\n"
        "c-rej,quitar,2026-12-04T11:00,rechazada\n"
        "c-new,grupo-raro,2026-12-04T11:00,otra\n"
        "c-odd,render-espaciado,2026-12-04T11:00,dibujo\n")
    before = tmp_path / "before"
    (before / "armaduras" / "before").mkdir(parents=True)
    (before / "armaduras" / "before" / "c-fixed.ann").write_text(ANN)
    app = server.App([data.Dataset("t", folder, images)], reviews, tmp_path / "cache")
    app.drawer = FakeDrawer()
    app.errores_csv, app.errores_before = csv_path, before
    return TestClient(server.create(app)), reviews


def test_groups_in_order_and_notes(env):
    client, _ = env
    r = client.get("/errores")
    assert r.status_code == 200
    t = r.text
    assert "Errores de la revisión" in t and "6 crops" in t
    titles = ["Espaciado y notas de adorno (dibujo)", "Armaduras", "Muestras quitadas", "grupo-raro"]
    pos = [t.index(f'<h2>{x} ') for x in titles]
    assert pos == sorted(pos)
    assert 'href="?g=armaduras"' in t and "Armaduras (2)" in t
    assert "Tu nota" in t and "con dos líneas" in t
    assert 'href="/errores"' in client.get("/").text


def test_badges(env):
    client, reviews = env
    t = client.get("/errores").text
    blocks = {b.split("<")[0]: b for b in t.split('<p class="sid">')[1:]}
    assert 'chip corregido">corregido' in blocks["c-fixed"]
    assert "sin cambios" in blocks["c-same"] and "revisado de nuevo: bien" in blocks["c-same"]
    assert "sin cambios" in blocks["c-new"]
    assert t.count("quitado</span>") == 2  # no .ann, and every sample rejected
    assert t.count("revisado de nuevo") == 1
    assert "Anotación anterior" in t and "-U: E5:4 up" in t.replace("<span class=\"diff-del\">", "")


def test_filter_and_verdict(env):
    client, reviews = env
    t = client.get("/errores?g=armaduras").text
    assert t.count('class="card"') == 2 and "c-gone" not in t and "Muestras quitadas" not in t.split("</header>")[1]
    n = len(reviews.read_text().splitlines())
    r = client.post("/api/verdict-crop", json={"dataset": "t", "crop": "c-fixed", "verdict": "bien"})
    assert r.status_code == 200
    assert len(reviews.read_text().splitlines()) == n + 1
    assert "revisado de nuevo: bien" in client.get("/errores?g=armaduras").text
