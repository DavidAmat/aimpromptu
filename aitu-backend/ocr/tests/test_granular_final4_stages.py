"""final4/stages.py on hand-made annotations: the four stages, the effect of each correction alone, the guard's refusals, the boxes of a changed crop (nothing here reads the data of /mnt/ssd2)."""

import json

from aitu_ocr.annotation import parse
from lab.granular.checker import inputs as inp
from lab.granular.final4 import stages as S

TRUTH = "ann 1\nctx U=treble L=bass key=0\nU: C4:4 L: C3:4\nU: E4:4\nbar\n"
WRONG = "ann 1\nctx U=treble L=bass key=0\nU: C4:4 L: C3:4\nU: D4:4\nbar\n"  # D4 for E4
TWICE = "ann 1\nctx U=treble L=bass key=0\nU: C4,C4:4 L: C3:4\nU: E4:4\nbar\n"  # a head written twice: same-head


class FakeScenes:
    def __init__(self, *a):
        pass

    def get(self, crop):
        return {"heads": [], "staffs": []}, None


def _setup(tmp_path, monkeypatch, texts):
    base, checker, truths = tmp_path / "final4" / "gval", tmp_path / "checker", tmp_path / "truths"
    (base / "reader").mkdir(parents=True)
    truths.mkdir()
    monkeypatch.setattr(S, "set_dir", lambda s: base)
    monkeypatch.setattr(S, "crops_of", lambda s: list(texts))
    monkeypatch.setattr(S, "SceneCache", FakeScenes)
    monkeypatch.setattr(S.BM, "boxmap", lambda t, ocr: {"crop": None, "heads": [], "marks": [], "made": True})
    monkeypatch.setattr(S, "OCR_DIR", {"gval": tmp_path / "ocr"})
    (tmp_path / "ocr").mkdir()
    ids = {}
    for crop, (text, truth) in texts.items():
        (base / "reader" / f"{crop}.ann").write_text(text)
        (base / "reader" / f"{crop}.boxes.json").write_text(json.dumps({"heads": [], "marks": [], "reader": True}))
        (truths / f"{crop}.ann").write_text(truth)
        (tmp_path / "ocr" / f"{crop}.json").write_text("{}")
        d = checker / "inputs" / S.INPUTS_NAME["gval"] / "v2" / crop
        d.mkdir(parents=True)
        (d / "proposed.ann").write_text(text)
        (d / "boxes.json").write_text(json.dumps({"heads": [], "marks": []}))
        _, ids[crop] = inp.listing(parse(text))
        (d / "ids.json").write_text(json.dumps(ids[crop]))
    return base, checker, truths, ids


def _answer(checker, crop, corrections):
    d = checker / "answers" / S.INPUTS_NAME["gval"] / S.RUN
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{crop}.json").write_text(json.dumps({"answer": {"corrections": corrections}}))


def _head(ids, column, staff="U"):
    return next(k for k, v in ids.items() if v["column"] == column and v["pentagrama"] == staff)


def test_stages(tmp_path, monkeypatch):
    base, checker, truths, ids = _setup(tmp_path, monkeypatch, {"a": (WRONG, TRUTH), "b": (TRUTH, TRUTH), "c": (TWICE, TRUTH), "d": (TRUTH, TRUTH)})
    _answer(checker, "a", [{"op": "place", "head": _head(ids["a"], 1), "to": "E4"}])  # fixes
    _answer(checker, "b", [{"op": "place", "head": _head(ids["b"], 1), "to": "D4"}])  # breaks
    _answer(checker, "d", [])
    # no answer for c: it has inputs only
    real_guard = S.guard

    def fake_guard(cs, ids_, boxes, scene, img=None):  # refuses the place corrections to D4 (the break of b)
        return [c for c in cs if c.get("to") != "D4"], [c for c in cs if c.get("to") == "D4"]

    monkeypatch.setattr(S, "guard", fake_guard)
    st = S.make("gval", truths, checker)
    monkeypatch.setattr(S, "guard", real_guard)
    assert st["no_inputs"] == [] and st["no_answer"] == ["c"]
    t = lambda stage, c: (base / stage / f"{c}.ann").read_text()
    assert t("checker", "a") == TRUTH and t("checker+guard", "a") == TRUTH and t("final", "a") == TRUTH  # fixed by the checker, kept by the guard
    assert t("checker", "b").endswith("U: D4:4\nbar\n") and t("checker+guard", "b") == TRUTH and t("final", "b") == TRUTH  # broken by the checker, refused by the guard
    assert t("checker", "c") == TWICE and t("checker+guard", "c") == TWICE and t("final", "c") == TRUTH  # only the same-head fix, last
    assert t("final", "d") == TRUTH
    pc = st["per_crop"]
    assert [(c["effect"], c["guard_refused"]) for c in pc["a"]["corrections"]] == [("fix", False)]
    assert [(c["effect"], c["guard_refused"]) for c in pc["b"]["corrections"]] == [("break", True)]
    assert st["corrections"] == {"total": 2, "applied": 2, "refused_by_apply": 0, "guard_refused": 1}
    assert st["samehead_fixes"] == 1 and st["samehead_crops"] == 1
    assert pc["a"]["changed"] == {"checker": True, "checker+guard": True, "final": True} and pc["b"]["changed"] == {"checker": True, "checker+guard": False, "final": False}
    # boxes: the reader's file for an unchanged text, a fresh one (boxmap) for a changed text
    bx = lambda stage, c: json.loads((base / stage / f"{c}.boxes.json").read_text())
    assert bx("final", "d").get("reader") and bx("checker+guard", "b").get("reader") and bx("checker", "b").get("made") and bx("final", "a").get("made")
    assert st["boxes_remade"] == {"checker": 2, "checker+guard": 1, "final": 2}
    assert json.loads((base / "stages.json").read_text())["set"] == "gval"
