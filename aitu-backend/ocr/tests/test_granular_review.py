"""The server of the granular review page (lab/granular/review.py): the set JSON, the tiles and the marks."""
import json
import shutil
import threading
import urllib.parse
import urllib.error
import urllib.request
from pathlib import Path

import pytest
from PIL import Image

from lab.granular import review

REAL = Path(review.DEFAULT_DATA)
CATS = ["figuras-sueltas", "grupos", "silencios"]
SUBS = {"figuras-sueltas": "negra", "grupos": "2-corcheas", "silencios": "negra"}


def make_sample(i, source="auto", compare=None):
    cat = CATS[i % 3]
    s = {
        "id": f"crop{i // 3}#{cat}-{i}", "categoria": cat, "subgrupo": SUBS[cat], "rasgos": ["con-puntillo"] if i % 2 else [],
        "crop": f"crop{i // 3}", "tile": f"t{i}.png", "tile_box": [0, 0, 120, 60],
        "boxes": [{"label": "cabeza", "x0": 10, "y0": 10, "x1": 30, "y1": 30, "main": True},
                  {"label": "linea-gruesa", "x0": 40, "y0": 10, "x1": 100, "y1": 30, "level": 1, "slope": -0.2}],
        "source": source, "status": "to-review" if source == "haiku" else "auto", "split": ["train", "val", "test"][i % 3],
    }
    if compare:
        s["compare"] = compare
    return s


@pytest.fixture
def env(tmp_path):
    data, tiles = tmp_path / "data", tmp_path / "tiles"
    (data / "pilots").mkdir(parents=True)
    (tiles / "tiles").mkdir(parents=True)
    (tiles / "pilots" / "pil").mkdir(parents=True)
    shutil.copy(REAL / "categories.yaml", data / "categories.yaml")
    rows = [make_sample(i, "haiku" if i in (5, 11, 17) else "auto") for i in range(20)]
    (data / "samples.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    for r in rows:
        Image.new("RGB", (120, 60), "white").save(tiles / "tiles" / r["tile"])
    pil = [make_sample(i, "haiku", {"truth": "a b", "haiku": "a c", "agree": False}) for i in range(3)]
    (data / "pilots" / "pil.jsonl").write_text("".join(json.dumps(r) + "\n" for r in pil), encoding="utf-8")
    for r in pil:
        Image.new("RGB", (120, 60), "grey").save(tiles / "pilots" / "pil" / r["tile"])
    store = review.Store(data, tiles)
    srv = review.make_server(store, "127.0.0.1", 0)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    yield f"http://127.0.0.1:{srv.server_address[1]}", store, rows
    srv.shutdown()
    srv.server_close()


def get(url):
    with urllib.request.urlopen(url) as r:
        return r.status, r.headers.get("Content-Type"), r.read()


def post(url, body):
    req = urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def lines(path):
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


def test_page_and_statics(env):
    base, _, _ = env
    status, ctype, body = get(base + "/")
    assert status == 200 and ctype.startswith("text/html") and b"Granular" in body
    assert get(base + "/review.js")[0] == 200 and get(base + "/review.css")[0] == 200


def test_set_json_order_and_content(env):
    base, _, rows = env
    d = json.loads(get(base + "/api/set")[2])
    ids = [s["id"] for s in d["samples"]]
    assert sorted(ids) == sorted(r["id"] for r in rows)
    haiku = {r["id"] for r in rows if r["source"] == "haiku"}
    assert set(ids[:3]) == haiku                                   # haiku first
    assert ids == [s["id"] for s in json.loads(get(base + "/api/set")[2])["samples"]]  # stable between reloads
    assert d["labels"]["cabeza"].startswith("#") and d["marks"] == {}
    assert {c["slug"] for c in d["categorias"]} >= set(CATS)
    assert d["sets"] == ["main", "pil"]
    assert d["samples"][-1]["boxes"][1]["slope"] == -0.2           # fields pass through untouched


def test_order_does_not_depend_on_file_order(env):
    base, store, rows = env
    first = [s["id"] for s in json.loads(get(base + "/api/set")[2])["samples"]]
    (store.data / "samples.jsonl").write_text("".join(json.dumps(r) + "\n" for r in reversed(rows)), encoding="utf-8")
    assert [s["id"] for s in json.loads(get(base + "/api/set")[2])["samples"]] == first


def test_pilot_set_with_compare(env):
    base, _, _ = env
    d = json.loads(get(base + "/api/set?set=pil")[2])
    assert len(d["samples"]) == 3 and d["samples"][0]["compare"]["agree"] is False
    sid = d["samples"][0]["id"]
    status, ctype, body = get(base + "/tile?set=pil&id=" + urllib.parse.quote(sid))
    assert status == 200 and ctype == "image/png" and body[:4] == b"\x89PNG"
    assert Image.open(__import__("io").BytesIO(body)).getpixel((0, 0)) == (128, 128, 128)   # the pilot folder, not tiles/


def test_unknown_set_and_tile(env):
    base, _, rows = env
    for url in ("/api/set?set=nope", "/api/set?set=..%2Fx", "/tile?set=main&id=nope"):
        with pytest.raises(urllib.error.HTTPError) as e:
            get(base + url)
        assert e.value.code == 404


def test_main_tile_with_hash_in_id(env):
    base, _, rows = env
    status, ctype, body = get(base + "/tile?set=main&id=" + urllib.parse.quote(rows[0]["id"]))
    assert status == 200 and body[:4] == b"\x89PNG"


def test_marks_append_and_last_state(env):
    base, store, rows = env
    sid = rows[3]["id"]
    assert post(base + "/api/mark", {"set": "main", "id": sid, "mark": "wrong"})[0] == 200
    assert post(base + "/api/mark", {"set": "main", "id": sid, "mark": "wrong", "comment": " falta un puntillo "})[0] == 200
    other = rows[4]["id"]
    post(base + "/api/mark", {"set": "main", "id": other, "mark": "wrong", "comment": "x"})
    post(base + "/api/mark", {"set": "main", "id": other, "mark": "clear"})
    got = lines(store.reviews)
    assert [(g["set"], g["id"], g["mark"], g["comment"]) for g in got] == [
        ("main", sid, "wrong", ""), ("main", sid, "wrong", "falta un puntillo"), ("main", other, "wrong", "x"),
        ("main", other, "clear", "")]
    assert all(g["ts"] for g in got)
    marks = json.loads(get(base + "/api/set")[2])["marks"]
    assert list(marks) == [sid] and marks[sid]["comment"] == "falta un puntillo"   # last state; cleared one gone
    assert json.loads(get(base + "/api/set?set=pil")[2])["marks"] == {}             # marks are per set


def test_bad_marks_rejected_and_nothing_written(env):
    base, store, rows = env
    sid = rows[0]["id"]
    for body in ({"set": "main", "id": sid, "mark": "bien"}, {"set": "main", "id": "nope", "mark": "wrong"},
                 {"set": "zzz", "id": sid, "mark": "wrong"}, {"set": "main", "id": sid, "mark": "wrong", "comment": 3}):
        assert post(base + "/api/mark", body)[0] in (400, 404)
    assert not store.reviews.exists()


def test_samples_never_written(env):
    base, store, rows = env
    before = (store.data / "samples.jsonl").read_bytes()
    post(base + "/api/mark", {"set": "main", "id": rows[0]["id"], "mark": "wrong", "comment": "c"})
    assert (store.data / "samples.jsonl").read_bytes() == before
