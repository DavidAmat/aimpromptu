"""The dataset folder tool (ocr/lab/samples.py) on a temporary folder: made-up rows, no PDF rendering."""

import importlib.util
import json
from pathlib import Path

import pytest

LAB = Path(__file__).resolve().parents[1] / "lab"
spec = importlib.util.spec_from_file_location("samples_tool", LAB / "samples.py")
st = importlib.util.module_from_spec(spec)
spec.loader.exec_module(st)

ANN = "ann 1\nctx U=treble L=bass key=0\nU: E5:4 up\nbar\n"
PDF = "beethoven__sonatas_32"
CROP = f"{PDF}__p0001__l1__c1"
SUBS = ["figuras/negras", "figuras/acordes", "grupos/corcheas"]


def sample(sub, compases=(1,), pdf=PDF):
    sec, slug = sub.split("/")
    a, b = compases[0], compases[-1]
    crop = f"{pdf}__p0001__l1__c{a}" + (f"-{b}" if b != a else "")
    return {"id": f"{crop}#{slug}", "crop": crop, "pdf_id": pdf, "page": 1, "linea": 1, "compases": list(compases),
            "section": sec, "subsection": slug, "ctx": "ctx U=treble L=bass key=0", "shows": "two negras and a chord",
            "confidence": "high", "seg_version": "seg-2", "proposed_by": ""}


@pytest.fixture
def env(tmp_path, monkeypatch):
    """A dataset folder; `check` returns the samples of the file (a JSON list under `samples`), `cut_images` makes a row."""
    def fake_check(data, wanted=None):
        errs = [f"error: no subsection {s!r}" for s in data.get("bad", [])]
        return errs, data.get("samples", [])

    def fake_cut(s, images):
        return {"id": s["crop"], "pdf": s["pdf_id"], "page": 1, "dpi": 400, "box": [1, 2, 3, 4], "linea_box": [0, 2, 9, 4],
                "linea": 1, "compases": s["compases"], "ctx": s["ctx"], "image": s["crop"] + ".png",
                "linea_image": s["crop"] + ".linea.png", "pdf_id": s["pdf_id"], "seg_version": "seg-2",
                "box_pt": [1.0, 2.0, 3.0, 4.0], "px_per_space": 24.0, "synthetic": False,
                "context_image": s["crop"] + ".ctx.png"}

    import lab.prompts.check_proposals as cp

    monkeypatch.setattr(cp, "check", fake_check)
    monkeypatch.setattr(st, "cut_images", fake_cut)
    ds, imgs = tmp_path / "ds", tmp_path / "imgs"

    def run(*argv):
        return st.main(["--dataset", str(ds), "--images", str(imgs), *map(str, argv)])

    def finder(name, samples, **extra):
        f = tmp_path / name
        f.write_text(json.dumps({"samples": samples, **extra}))
        return f

    return run, finder, ds, tmp_path


def rows(ds, name):
    return [json.loads(x) for x in (ds / name).read_text().splitlines()]


def test_add_is_idempotent_and_writes_rows(env, capsys):
    run, finder, ds, _ = env
    f = finder("f.json", [sample(s) for s in SUBS])
    assert run("add", "--finder-json", f, "--by", "opus") == 0
    assert run("add", "--finder-json", f, "--by", "opus") == 0
    assert len(rows(ds, "crops.jsonl")) == 1
    ss = rows(ds, "samples.jsonl")
    assert [s["status"] for s in ss] == ["proposed"] * 3
    assert ss[0]["proposed_by"] == "opus" and ss[0]["id"] == f"{CROP}#negras"
    assert "added 0 crops, 0 samples" in capsys.readouterr().out


def test_add_keeps_only_yes_verdicts_and_only_crops(env):
    run, finder, ds, tmp = env
    f = finder("f.json", [sample("figuras/negras"), sample("figuras/acordes"), sample("grupos/corcheas", (2, 3))])
    line = f"{PDF}__p0001__l1"
    v = tmp / "v.json"
    v.write_text(json.dumps([{"linea": line, "verdicts": [
        {"key": "c1|figuras/negras", "visible": "yes"}, {"key": "c1|figuras/acordes", "visible": "unsure"},
        {"key": "c2-3|grupos/corcheas", "visible": "yes"}]}]))
    only = tmp / "only.json"
    only.write_text(json.dumps([{"linea": line, "compases": [1]}]))
    assert run("add", "--finder-json", f, "--verdicts", v, "--only-crops", only) == 0
    assert [s["id"] for s in rows(ds, "samples.jsonl")] == [f"{CROP}#negras"]


def test_verdict_key_reads_a_slip_of_three_numbers():
    assert st.parse_key("c2-3-4|a/b") == ((2, 3, 4), "a/b")
    assert st.parse_key("c5|a/b") == ((5,), "a/b")


def test_add_refuses_a_file_with_an_error(env, capsys):
    run, finder, ds, _ = env
    good, bad = finder("g.json", [sample("figuras/negras")]), finder("b.json", [sample("figuras/acordes")], bad=["x/y"])
    assert run("add", "--finder-json", bad, good) == 1
    assert len(rows(ds, "samples.jsonl")) == 1
    assert "refused" in capsys.readouterr().out


def test_aliases_apply():
    onto = {"aliases": {"densidad/arpegio-y-alteraciones": "densidad/mucha-notacion-antes-de-una-nota"}}
    assert st.apply_alias(onto, "arpegio-y-alteraciones") == "densidad/mucha-notacion-antes-de-una-nota"
    assert st.apply_alias(onto, "figuras/negras") == "figuras/negras"
    data = st.alias_data({"proposals": [{"subsections": ["densidad/arpegio-y-alteraciones"]}]}, onto)
    assert data["proposals"][0]["subsections"] == ["densidad/mucha-notacion-antes-de-una-nota"]


def test_accept_reject_cycle(env, capsys):
    run, finder, ds, tmp = env
    run("add", "--finder-json", finder("f.json", [sample(s) for s in SUBS]))
    ann = tmp / "a.ann"
    ann.write_text(ANN)
    assert run("accept", CROP, ann, "--gt", "2 agree") == 0
    assert (ds / "ann" / f"{CROP}.ann").read_text() == ANN
    assert {s["status"] for s in rows(ds, "samples.jsonl")} == {"accepted"}
    assert rows(ds, "samples.jsonl")[0]["gt"] == "2 agree"
    assert run("reject", f"{CROP}#acordes", "--why", "not visible") == 0
    assert (ds / "ann" / f"{CROP}.ann").is_file()
    assert sorted(s["status"] for s in rows(ds, "samples.jsonl")) == ["accepted", "accepted", "rejected"]
    assert run("reject", CROP, "--why", "bad crop") == 0
    assert not (ds / "ann" / f"{CROP}.ann").exists()
    assert run("reject", "nosuch", "--why", "x") == 1


def test_accept_refuses_invalid_ann_and_unknown_crop(env, tmp_path):
    run, finder, ds, tmp = env
    run("add", "--finder-json", finder("f.json", [sample("figuras/negras")]))
    bad = tmp / "bad.ann"
    bad.write_text("ann 1\nctx U=treble L=bass key=0\nU: zz\n")
    assert run("accept", CROP, bad, "--gt", "x") == 1
    assert not (ds / "ann").exists()
    ann = tmp / "a.ann"
    ann.write_text(ANN)
    assert run("accept", "nosuch", ann, "--gt", "x") == 1


def test_accept_ctx_mismatch_warns_then_fixes(env, capsys):
    run, finder, ds, tmp = env
    run("add", "--finder-json", finder("f.json", [sample("figuras/negras")]))
    ann = tmp / "a.ann"
    ann.write_text(ANN.replace("key=0", "key=2b"))
    capsys.readouterr()
    assert run("accept", CROP, ann, "--gt", "x") == 0
    assert "warning: the ctx" in capsys.readouterr().out
    assert rows(ds, "crops.jsonl")[0]["ctx"].endswith("key=0")
    assert run("accept", CROP, ann, "--gt", "x", "--fix-ctx") == 0
    assert rows(ds, "crops.jsonl")[0]["ctx"].endswith("key=2b")


def test_status_and_wanted(env, capsys, monkeypatch):
    run, finder, ds, tmp = env
    onto = {"subs": {"figuras/negras": 2, "figuras/acordes": 1, "grupos/corcheas": 10}, "aliases": {}, "test_min": 1}
    monkeypatch.setattr(st, "load_ontology", lambda path=st.ONTOLOGY: onto)
    monkeypatch.setattr(st, "test_pdf_ids", lambda path=st.TEST_PDFS: {"testpdf"})
    run("add", "--finder-json", finder("f.json", [sample("figuras/negras"), sample("figuras/acordes"),
                                                    sample("figuras/negras", (2,), pdf="testpdf")]))
    ann = tmp / "a.ann"
    ann.write_text(ANN)
    run("accept", CROP, ann, "--gt", "x")
    capsys.readouterr()
    assert run("wanted") == 0
    assert capsys.readouterr().out.strip() == "grupos/corcheas"  # negras 2 of 2, acordes 1 of 1
    assert run("wanted", "--split", "nontest") == 0
    assert capsys.readouterr().out.strip() == "figuras/negras,grupos/corcheas"
    assert run("wanted", "--split", "test") == 0
    assert capsys.readouterr().out.strip() == "figuras/acordes,grupos/corcheas"
    assert run("status", "--split", "nontest") == 0
    out = capsys.readouterr().out
    assert "figuras/negras\t0\t1\t2\t1\t1" in out and "figuras/acordes\t0\t1\t1\t0\t0" in out
    assert "samples: 1 proposed, 2 accepted, 0 rejected" in out
    assert "test crops: 2 subsections below 1" in out


def test_tag_adds_derived_samples(env, capsys):
    run, finder, ds, tmp = env
    other = f"{PDF}__p0001__l1__c2"
    run("add", "--finder-json", finder("f.json", [sample("figuras/negras"), sample("figuras/acordes", (2,))]))
    ann = tmp / "a.ann"
    ann.write_text(ANN)
    run("accept", CROP, ann, "--gt", "2 agree")
    d = tmp / "d.jsonl"
    d.write_text("\n".join(json.dumps(x) for x in [
        {"cid": CROP, "subs": ["figuras/negras", "figuras/redondas", "octavas/8vb"]},
        {"cid": other, "subs": ["figuras/redondas"]},
        {"cid": "nosuch", "subs": ["figuras/redondas"]}]))
    assert run("tag", d, "--only", "figuras/redondas,figuras/negras") == 0
    by = {s["id"]: s for s in rows(ds, "samples.jsonl")}
    assert len(by) == 4  # negras already there; 8vb not in --only
    assert by[f"{CROP}#redondas"]["status"] == "accepted"
    assert by[f"{CROP}#redondas"]["gt"].startswith("2 agree")
    assert by[f"{other}#redondas"]["status"] == "proposed"
    assert "1 lines without a crop row" in capsys.readouterr().out
    assert run("tag", d) == 0  # idempotent, adds 8vb only
    assert len(rows(ds, "samples.jsonl")) == 5
    d.write_text(json.dumps({"cid": CROP, "subs": ["figuras/nosuch"]}))
    assert run("tag", d) == 1
