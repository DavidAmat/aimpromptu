"""full/final.py on hand-made annotations: the checker's corrections, then the same-head fix; nothing here reads the data of /mnt/ssd2."""

import json

from aitu_ocr.annotation import parse
from lab.granular.checker import inputs as inp
from lab.granular.full import final

# a head written twice in one unit: `same-head`, fixed by removing the second one
TWICE = "ann 1\nctx U=treble L=bass key=0\nU: C4,C4:4 L: C3:4\nU: E4:4\nbar\n"
ONCE = "ann 1\nctx U=treble L=bass key=0\nU: C4:4 L: C3:4\nU: E4:4\nbar\n"
# the truth has E4 at the second column; the reading has D4
WRONG = "ann 1\nctx U=treble L=bass key=0\nU: C4:4 L: C3:4\nU: D4:4\nbar\n"


def test_samehead():
    assert final.samehead(TWICE) == (ONCE, 1)
    assert final.samehead(ONCE) == (ONCE, 0)
    assert final.samehead("not an annotation") == ("not an annotation", 0)


def _inputs(root, name, crop, text):
    d = root / "inputs" / name / "v2" / crop
    d.mkdir(parents=True)
    (d / "proposed.ann").write_text(text)
    _, ids = inp.listing(parse(text))
    (d / "ids.json").write_text(json.dumps(ids))
    return ids


def test_stages(tmp_path):
    base = tmp_path / "full"
    checker = tmp_path / "checker"
    reader = base / "gval" / "reader"
    reader.mkdir(parents=True)
    for crop, text in (("a", TWICE), ("b", WRONG), ("c", ONCE), ("d", ONCE)):
        (reader / f"{crop}.ann").write_text(text)
    ids = _inputs(checker, "gval-t", "b", WRONG)
    h = next(k for k, v in ids.items() if v["column"] == 1 and v["pentagrama"] == "U")
    _inputs(checker, "gval-t", "c", ONCE)  # an input with no answer file
    ans = checker / "answers" / "gval-t" / "best-v2"
    ans.mkdir(parents=True)
    (ans / "b.json").write_text(json.dumps({"answer": {"corrections": [{"op": "place", "head": h, "to": "E4"}]}}))
    st = final.run("gval", "best-v2", "gval-t", root=base, checker_root=checker)
    g = base / "gval"
    assert (g / "reader+samehead" / "a.ann").read_text() == ONCE  # same-head alone on the reader's text
    assert (g / "checker" / "a.ann").read_text() == TWICE  # no inputs for it: the reader's text
    assert (g / "final" / "a.ann").read_text() == ONCE  # ... then the same-head fix
    assert (g / "checker" / "b.ann").read_text() == ONCE  # the correction applied
    assert (g / "final" / "b.ann").read_text() == ONCE
    assert (g / "checker" / "c.ann").read_text() == ONCE and (g / "final" / "c.ann").read_text() == ONCE
    assert st["no_inputs"] == ["a", "d"] and st["no_answer"] == ["c"]
    assert st["checker_changed"] == 1 and st["corrections_applied"] == 1 and st["corrections_refused"] == 0
    assert st["samehead_fixes_reader"] == 1 and st["samehead_fixes_final"] == 1 and st["samehead_crops_final"] == 1
    assert json.loads((g / "final.json").read_text())["run"] == "best-v2"


def test_samehead_only_without_a_run(tmp_path):
    reader = tmp_path / "gval" / "reader"
    reader.mkdir(parents=True)
    (reader / "a.ann").write_text(TWICE)
    final.run("gval", None, root=tmp_path)
    assert (tmp_path / "gval" / "reader+samehead" / "a.ann").read_text() == ONCE
    assert not (tmp_path / "gval" / "final").exists()
