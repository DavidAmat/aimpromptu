"""G4 page of Phase 3B.3.5 on three crops of granular val: the files, the order (errors first), the numbers."""

import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from aitu_ocr.metrics import ACCURACY, INTRA, NOTAS, aggregate, compare
from lab.granular.full import g4, g4_server

READINGS = Path("/mnt/ssd2/aimpromptu/ocr/granular/reader/real")
# right crop, minor-only crop, crop with critical differences (in this order on purpose)
IDS = [
    "schumman__piano_works_4__p0083__l6__c1",
    "chopin__archive__preludes__p0055__l6__c3",
    "rachmaninoff__piano_concerto_no3__p0008__l5__c4",
]

pytestmark = pytest.mark.skipif(not READINGS.is_dir(), reason="the readings of granular val are not here")


def test_g4_three_crops(tmp_path):
    ids_file = tmp_path / "ids.txt"
    ids_file.write_text("\n".join(IDS) + "\n")
    out = tmp_path / "g4"
    assert g4.main(["--readings", str(READINGS), "--crops", str(ids_file), "--out", str(out), "--title", "T"]) == 0

    assert (out / "index.html").is_file() and (out / "data.json").is_file()
    for cid in IDS:
        assert (out / "svg" / f"{cid}.svg").read_text().startswith("<svg")
    page = (out / "index.html").read_text()
    assert "con errores críticos" in page and "todos" in page and "<dialog" in page
    assert "marcados" in page and "comentario" in page and "window.G4_IMAGES || D.images" in page

    data = json.loads((out / "data.json").read_text())
    order = [d["id"] for d in data["crops"]]
    assert order == IDS[::-1]  # critical first, then minor only, then right
    assert [d["critical"] > 0 for d in data["crops"]] == [True, False, False]
    assert data["crops"][1]["minor"] > 0 and data["crops"][2]["minor"] == 0

    rows = []
    for cid in IDS:
        truth = (g4.DEFAULT_TRUTHS / f"{cid}.ann").read_text()
        rows.append((cid, "all", "all", compare(truth, (READINGS / f"{cid}.ann").read_text())))
    glob = aggregate(rows)["global"]
    n = data["numbers"]
    assert (n["accuracy"], n["intra"], n["notas"]) == (glob[ACCURACY], glob[INTRA], glob[NOTAS])
    assert data["counts"]["crops"] == 3 and data["counts"]["right"] == 1 and data["counts"]["with_critical"] == 1
    assert data["counts"]["critical"] == glob["critical"] == sum(d["critical"] for d in data["crops"])


def _get(url):
    try:
        with urllib.request.urlopen(url) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def _post(url, obj):
    req = urllib.request.Request(url, json.dumps(obj).encode(), {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def test_g4_server_marks(tmp_path):
    ids_file = tmp_path / "ids.txt"
    ids_file.write_text("\n".join(IDS) + "\n")
    runs, crops, reviews = tmp_path / "runs", tmp_path / "crops", tmp_path / "out" / "reviews.jsonl"
    crops.mkdir()
    (crops / "a.png").write_bytes(b"\x89PNG fake")
    (crops / "a.linea.png").write_bytes(b"\x89PNG fake2")
    (tmp_path / "secret.png").write_bytes(b"secret")
    g4.main(["--readings", str(READINGS), "--crops", str(ids_file), "--out", str(runs / "r1" / "g4"), "--title", "Uno"])
    srv = g4_server.make_server(g4_server.Store(runs, crops, reviews), "127.0.0.1", 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        code, body = _get(base + "/")
        assert code == 200 and b'href="/r1/"' in body and "Uno".encode() in body
        code, body = _get(base + "/r1/")
        assert code == 200 and b'window.G4_IMAGES="/crops/dataset"' in body and b"<dialog" in body
        assert _get(base + f"/r1/svg/{IDS[0]}.svg")[0] == 200
        assert _get(base + "/crops/dataset/a.png") == (200, b"\x89PNG fake")
        assert _get(base + "/crops/dataset/a.linea.png")[0] == 200
        assert _get(base + "/r1/marks") == (200, b"{}")

        cid = IDS[2]
        code, res = _post(base + "/r1/mark", {"crop": cid, "verdict": "mal", "comment": ""})
        assert code == 200 and res["ok"]
        assert _post(base + "/r1/mark", {"crop": cid, "verdict": "mal", "comment": " sobra una nota "})[0] == 200
        assert json.loads(_get(base + "/r1/marks")[1]) == {cid: {"verdict": "mal", "comment": "sobra una nota"}}
        lines = [json.loads(x) for x in reviews.read_text().splitlines()]
        assert [set(x) for x in lines] == [{"page", "crop", "verdict", "comment", "time"}] * 2
        assert lines[1]["page"] == "r1" and lines[1]["crop"] == cid
        # a comment alone stays; clearing both removes the crop
        _post(base + "/r1/mark", {"crop": IDS[0], "verdict": "", "comment": "ok"})
        assert json.loads(_get(base + "/r1/marks")[1])[IDS[0]] == {"verdict": "", "comment": "ok"}
        _post(base + "/r1/mark", {"crop": cid, "verdict": "", "comment": ""})
        assert list(json.loads(_get(base + "/r1/marks")[1])) == [IDS[0]]

        # refused: bad crop, bad verdict, bad page
        assert _post(base + "/r1/mark", {"crop": "nope", "verdict": "mal", "comment": ""})[0] == 404
        assert _post(base + "/r1/mark", {"crop": cid, "verdict": "bad", "comment": ""})[0] == 400
        assert _post(base + "/zz/mark", {"crop": cid, "verdict": "mal", "comment": ""})[0] == 404
        # no path escape
        for path in ("/crops/dataset/../secret.png", "/crops/dataset/%2e%2e/secret.png", "/crops/dataset/..%2fsecret.png",
                     "/crops/dataset/sub/a.png", "/crops/dataset/a.txt", "/r1/../secret.png", "/r1/%2e%2e/secret.png",
                     "/r1/..%2fsecret.png", "/%2e%2e/secret.png"):
            code, body = _get(base + path)
            assert code == 404 and b"secret" not in body, path
    finally:
        srv.shutdown()
