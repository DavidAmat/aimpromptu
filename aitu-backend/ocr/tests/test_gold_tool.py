"""The gold set tool (ocr/lab/gold.py) on a temporary root, without PDFs: merge, check, diff, canon, score, zoom."""

import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest

LAB = Path(__file__).resolve().parents[1] / "lab"
spec = importlib.util.spec_from_file_location("gold", LAB / "gold.py")
gold = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gold)

TRUTH = """ann 1
ctx U=treble L=bass key=0
U: E5:8 up b1 L: C3,G3:4
U: F5:8 up b1
U: G5:4 L: E3:4
bar
"""
# F5 -> #F5 (sign), and an extra head; the bar line missing
READ = """ann 1
ctx U=treble L=bass key=0
U: E5:8 up b1 L: C3,G3:4
U: #F5:8 up b1
U: G5:4 L: E3:4
L: A3:4
"""
# the same content written in another order of the parts
SAME = """ann 1
ctx U=treble L=bass key=0
L: C3,G3:4 U: E5:8 up b1
U: F5:8 up b1
L: E3:4 U: G5:4
bar
"""


def run(capsys, *argv):
    code = gold.main([str(a) for a in argv])
    return code, capsys.readouterr().out


def proposal(cid, finder, section, sub, also=(), linea=1, compases=(1,), composer="Chopin"):
    return {"id": cid, "pdf": "p", "page": 1, "linea": linea, "compases": list(compases), "box": [0, 0, 1, 1],
            "linea_box": [0, 0, 2, 1], "space": 5.0, "dpi": 288, "ctx": "ctx U=treble L=bass key=0",
            "image": f"{cid}.png", "linea_image": f"{cid}.linea.png", "print": "x", "composer": composer,
            "section": section, "subsection": sub, "also": list(also), "shows": "s", "finder": finder}


def write_jsonl(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))


def test_merge(tmp_path, capsys):
    root, out = tmp_path / "root", tmp_path / "gold"
    write_jsonl(root / "proposals" / "a.jsonl", [
        proposal("c1", "a", "figuras", "negras", also=["grupos/corcheas"]),
        proposal("c2", "a", "figuras", "acordes", compases=(1, 2)),
    ])
    write_jsonl(root / "proposals" / "b.jsonl", [
        proposal("c1", "b", "figuras", "blancas"),  # the same crop, another case
        proposal("c1", "b", "figuras", "negras"),  # the same sample again: one sample
        proposal("c3", "b", "grupos", "corcheas", linea=2, composer="Brahms"),
    ])
    (out / "ann").mkdir(parents=True)
    (out / "ann" / "keep.ann").write_text("x")
    code, text = run(capsys, "merge", "--root", root, "--out", out)
    assert code == 0, text
    crops = [json.loads(x) for x in (out / "crops.jsonl").read_text().splitlines()]
    samples = [json.loads(x) for x in (out / "samples.jsonl").read_text().splitlines()]
    assert [c["id"] for c in crops] == ["c1", "c2", "c3"]
    assert crops[0]["finders"] == ["a", "b"]
    assert {s["id"] for s in samples} == {"c1#negras", "c1#corcheas", "c1#blancas", "c2#acordes", "c3#corcheas"}
    s = {x["id"]: x for x in samples}
    assert s["c1#corcheas"]["section"] == "grupos" and s["c1#blancas"]["finder"] == "b"
    assert (out / "ann" / "keep.ann").read_text() == "x"
    assert "crops 3  samples 5" in text
    assert "overlapping crop pairs (same línea) 1" in text  # c1 (1) and c2 (1-2) on línea 1
    assert "Brahms" in text
    # the dataset loader reads what merge wrote
    from aitu_ocr.dataset import load

    (out / "ann" / "c1.ann").write_text(TRUTH)
    ds = load(out)
    assert list(ds.crops) == ["c1"] and len(ds.samples) == 3


def test_check(tmp_path, capsys):
    good, bad = tmp_path / "good.ann", tmp_path / "bad.ann"
    good.write_text(TRUTH)
    bad.write_text("ann 1\nctx U=treble L=bass key=0\nU: H5:4\nU: E5:3\n")
    code, text = run(capsys, "check", good, bad)
    assert code == 1
    assert f"{good}: ok" in text
    assert text.count(f"{bad}:") >= 2  # both wrong lines, in one call
    code, text = run(capsys, "check", good)
    assert code == 0 and "ok" in text


def test_diff(tmp_path, capsys):
    a, b, c = tmp_path / "a.ann", tmp_path / "b.ann", tmp_path / "c.ann"
    a.write_text(TRUTH)
    b.write_text(READ)
    c.write_text(SAME)
    code, text = run(capsys, "diff", a, c)
    assert code == 0 and text.strip() == "agree"
    code, text = run(capsys, "diff", a, b)
    assert code == 0
    assert "accuracy 0.000" in text
    assert "F5" in text and "sign" in text
    assert "extra head" in text and "A3" in text
    assert "`bar`: missing in b" in text
    (tmp_path / "n.ann").write_text("nonsense\n")
    code, text = run(capsys, "diff", a, tmp_path / "n.ann")
    assert code == 0 and "does not parse" in text
    code, text = run(capsys, "diff", tmp_path / "n.ann", a)
    assert code == 1 and text.startswith("error:")


def test_canon(tmp_path, capsys):
    a, out = tmp_path / "a.ann", tmp_path / "out" / "a.ann"
    a.write_text(SAME)
    code, _ = run(capsys, "canon", a, out)
    assert code == 0
    t = tmp_path / "t.ann"
    t.write_text(TRUTH)
    run(capsys, "canon", t, tmp_path / "t2.ann")
    assert out.read_text() == (tmp_path / "t2.ann").read_text()


def test_score(tmp_path, capsys):
    truth, read, root = tmp_path / "truth", tmp_path / "read", tmp_path / "root"
    truth.mkdir()
    read.mkdir()
    (truth / "c1.ann").write_text(TRUTH)
    (truth / "c2.ann").write_text(TRUTH)
    (truth / "c3.ann").write_text(TRUTH)
    (read / "c1.ann").write_text(SAME)  # right
    (read / "c2.ann").write_text(READ)  # wrong; c3 missing = empty
    samples = tmp_path / "samples.jsonl"
    write_jsonl(samples, [
        {"id": "c1#negras", "crop": "c1", "section": "figuras", "subsection": "negras"},
        {"id": "c2#negras", "crop": "c2", "section": "figuras", "subsection": "negras"},
        {"id": "c3#corcheas", "crop": "c3", "section": "grupos", "subsection": "corcheas"},
    ])
    code, text = run(capsys, "score", "--root", root, "--truth", truth, "--read", read, "--samples", samples,
                     "--name", "t")
    assert code == 0, text
    assert "1 readings missing" in text
    data = json.loads((root / "scores" / "t.json").read_text())
    assert data["global"]["samples"] == 3
    assert data["global"]["accuracy"] == pytest.approx(1 / 3)
    assert data["sections"]["grupos"]["accuracy (notas)"] == 0.0
    assert data["subsections"]["figuras"]["negras"]["accuracy"] == 0.5
    assert "  negras" in text
    code, text = run(capsys, "score", "--root", root, "--truth", truth, "--read", read)
    assert code == 0 and "global" in text and (root / "scores" / "read.json").is_file()


def test_zoom(tmp_path, capsys):
    import cv2

    img = np.zeros((100, 200), np.uint8)
    p = tmp_path / "i.png"
    cv2.imwrite(str(p), img)
    code, text = run(capsys, "zoom", p, "0", "0", "0.5", "0.5", "--scale", "2", "--out", tmp_path / "z.png")
    assert code == 0
    assert cv2.imread(str(tmp_path / "z.png")).shape[:2] == (100, 200)
    code, text = run(capsys, "zoom", p, "--grid", "2x1", "--out", tmp_path / "g")
    assert code == 0 and len(text.strip().splitlines()) == 2
    assert (tmp_path / "g_r1c1.png").is_file() and (tmp_path / "g_r1c2.png").is_file()
    code, text = run(capsys, "zoom", p, "0.5", "0", "0.2", "1", "--out", tmp_path / "x.png")
    assert code == 1 and text.startswith("error:")


def test_errors_are_one_line(tmp_path, capsys):
    with pytest.raises(SystemExit) as e:
        gold.main(["nope"])
    assert e.value.code == 1
    assert capsys.readouterr().out.count("\n") == 1
    code, text = run(capsys, "check", tmp_path / "missing.ann")
    assert code == 1


def test_ctx_check():
    assert gold._check_ctx("U=treble L=bass key=2b", ["U", "L"]) == "ctx U=treble L=bass key=2b"
    with pytest.raises(gold.GoldError, match="names 2 pentagramas .* has 3"):
        gold._check_ctx("ctx U=treble L=bass key=2b", ["U", "L", "X"])
    with pytest.raises(gold.GoldError, match="does not parse"):
        gold._check_ctx("ctx U=treble L=bass", ["U", "L"])
    assert gold._parse_compases("3") == [3] and gold._parse_compases("3-5") == [3, 4, 5]
    with pytest.raises(gold.GoldError):
        gold._parse_compases("4-3")
