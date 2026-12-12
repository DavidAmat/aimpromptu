"""The second look at the risky corrections (lab/granular/checker/verify.py), with a fake model: no model call is made here."""

from __future__ import annotations

import json
import threading
from pathlib import Path

import cv2
import numpy as np

from aitu_ocr.annotation import parse

from lab.granular.checker import verify as vf

CROP = "c1"
ANN = "ann 1\nctx U=treble L=bass key=0\nU: E4:4 L: C3:4\nU: G4,B4:4\n"
IDS = {  # h1 E4 (place 0), h2 C3 (bass: place 3), h3 G4 (place 2), h4 B4 (place 4)
    "h1": {"column": 0, "pentagrama": "U", "unit": 0, "head": 0, "line": 2},
    "h2": {"column": 0, "pentagrama": "L", "unit": 0, "head": 0, "line": 2},
    "h3": {"column": 1, "pentagrama": "U", "unit": 0, "head": 0, "line": 3},
    "h4": {"column": 1, "pentagrama": "U", "unit": 0, "head": 1, "line": 3},
}
BOX = [150.0, 120.0, 184.0, 150.0]
BOXES = {"crop": CROP, "heads": [
    {"line": 2, "part": "U", "unit": 0, "head": 0, "box": BOX},
    {"line": 2, "part": "L", "unit": 0, "head": 0, "box": [150.0, 220.0, 184.0, 250.0]},
    {"line": 3, "part": "U", "unit": 0, "head": 0, "box": [250.0, 100.0, 284.0, 130.0]},
    {"line": 3, "part": "U", "unit": 0, "head": 1, "box": [250.0, 80.0, 284.0, 110.0]},
]}

SIGN = {"op": "sign", "head": "h1", "to": "b", "why": "SECRET-WHY"}
FIG = {"op": "figure", "head": "h2", "to": "8"}


def acc(a: str) -> str:
    return json.dumps({"accidental": a})


class Fake:
    """texts: the successive replies; ok False for a failed call."""

    def __init__(self, texts, ok=True):
        self.texts, self.ok = list(texts), ok
        self.calls: list[tuple] = []
        self.lock = threading.Lock()

    def __call__(self, model, prompt, images, tag, log=None):
        with self.lock:
            self.calls.append((model, prompt, [str(i) for i in images], tag))
            n = len(self.calls)
        text = self.texts[min(n - 1, len(self.texts) - 1)]
        return {"text": text, "seconds": 2.0, "usage": {"input_tokens": 7}, "ok": self.ok, "error": None if self.ok else "boom"}


def setup(tmp_path: Path, corrections: list, ann: str = ANN, crop: str = CROP) -> tuple[Path, Path]:
    root, crops = tmp_path / "root", tmp_path / "crops"
    crops.mkdir(parents=True)
    img = np.full((400, 600), 255, np.uint8)
    img[130:140, 160:175] = 0
    cv2.imwrite(str(crops / f"{crop}.png"), img)
    d = root / "inputs" / "s" / "v1" / crop
    d.mkdir(parents=True)
    (d / "ids.json").write_text(json.dumps(IDS))
    (d / "boxes.json").write_text(json.dumps(BOXES))
    (d / "proposed.ann").write_text(ann)
    a = root / "answers" / "s" / "sonnet-v1"
    a.mkdir(parents=True)
    rec = {"crop": crop, "model": "sonnet", "variant": "v1", "text": "t", "answer": {"corrections": corrections},
           "calls": [{"seconds": 1.0, "usage": {}, "ok": True}], "repair": False}
    (a / f"{crop}.json").write_text(json.dumps(rec))
    return root, crops


def run_one(tmp_path, corrections, texts, ann: str = ANN, ok=True):
    root, crops = setup(tmp_path, corrections, ann)
    fake = Fake(texts, ok)
    r = vf.verify_crop("s", "sonnet-v1", "v1", CROP, fake, root, crops)
    return r, fake, root, crops


def written(root: Path) -> dict:
    return json.loads((root / "answers" / "s" / "sonnetver-v1" / f"{CROP}.json").read_text())


# ------------------------------------------------------------------------------------------------------------- the image


def test_cut_size_and_red_box(tmp_path):
    crop = tmp_path / "a.png"
    img = np.full((400, 600), 255, np.uint8)
    cv2.imwrite(str(crop), img)
    r = vf.cut(crop, BOX, "sign", tmp_path / "o" / "sign.png")
    out = cv2.imread(r["image"])
    # 4.5 + 1.5 staff spaces around a 34 x 30 box; 2.5 above and below; x3
    assert out.shape[:2] == ((30 + 5 * 24) * 3, (34 + 6 * 24) * 3) and r["size"] == [out.shape[1], out.shape[0]]
    red = np.all(out == (0, 0, 255), axis=2)
    ys, xs = np.nonzero(red)
    assert red.sum() > 0
    assert xs.min() >= r["box"][0] - 1 and xs.max() <= r["box"][2] + 1 and ys.min() >= r["box"][1] - 1 and ys.max() <= r["box"][3] + 1
    assert r["box"] == [4.5 * 24 * 3, 2.5 * 24 * 3, (4.5 * 24 + 34) * 3, (2.5 * 24 + 30) * 3]
    inner = out[r["box"][1] + 4:r["box"][3] - 3, r["box"][0] + 4:r["box"][2] - 3]
    assert not np.all(inner == (0, 0, 255), axis=2).any()  # the inside is not red: only the 2 px outline is
    other = out.copy()
    other[red] = 255
    assert np.all(other == 255)  # nothing else was drawn: the rest is the (white) crop


def test_cut_widths_per_kind_and_padding(tmp_path):
    crop = tmp_path / "a.png"
    cv2.imwrite(str(crop), np.full((400, 600), 255, np.uint8))
    sign = vf.cut(crop, BOX, "sign", tmp_path / "s.png")["size"]
    chord = vf.cut(crop, BOX, "add-chord", tmp_path / "c.png")["size"]
    col = vf.cut(crop, BOX, "add-column", tmp_path / "k.png")["size"]
    aft = vf.cut(crop, BOX, "add-after", tmp_path / "f.png")["size"]
    assert sign[0] == chord[0] == (34 + 6 * 24) * 3
    assert col[0] == aft[0] == (34 + 8.5 * 24) * 3  # 4 staff spaces right of the box
    assert sign[1] == (30 + 5 * 24) * 3 and chord[1] == col[1] == (30 + 6 * 24) * 3  # add: 3 above and below
    # a box at the crop's edge: the cut keeps its size (white outside the crop)
    edge = vf.cut(crop, [2.0, 3.0, 36.0, 33.0], "sign", tmp_path / "e.png")
    assert edge["size"] == sign
    img = cv2.imread(edge["image"])
    assert np.all(img[:30, :30] == 255)


def test_cut_draws_the_box_on_the_ink_of_the_crop(tmp_path):
    root, crops = setup(tmp_path, [])
    r = vf.cut(crops / f"{CROP}.png", BOX, "sign", tmp_path / "o.png")
    out = cv2.imread(r["image"], cv2.IMREAD_GRAYSCALE)
    # the ink at x 160-175, y 130-140 is 10 px right and 10 px below the box corner: x3 inside the red box
    x, y = r["box"][0] + 3 * 15, r["box"][1] + 3 * 15
    assert out[y, x] < 20


# ------------------------------------------------------------------------------------------------------------- accept rules


def test_sign_accepted_when_the_verifier_sees_the_same_accidental(tmp_path):
    r, fake, root, _ = run_one(tmp_path, [SIGN], [acc("flat")])
    assert r["items"][0]["verdict"] == "accept" and written(root)["answer"]["corrections"] == [SIGN]


def test_sign_rejected_on_another_accidental(tmp_path):
    r, _, root, _ = run_one(tmp_path, [SIGN], [acc("natural")])
    assert r["items"][0]["verdict"] == "reject" and written(root)["answer"]["corrections"] == []


def test_sign_mapping_of_every_accidental():
    for name, to in [("none", "none"), ("none", None), ("sharp", "#"), ("flat", "b"), ("natural", "n"), ("double-sharp", "x"), ("double-flat", "bb")]:
        ok, _ = vf.decide("sign", {"op": "sign", "head": "h1", "to": to}, {"accidental": name}, parse(ANN), IDS["h1"])
        assert ok, (name, to)
    ok, _ = vf.decide("sign", {"op": "sign", "head": "h1", "to": "#"}, {"accidental": "none"}, parse(ANN), IDS["h1"])
    assert not ok


def test_question_never_says_what_was_proposed(tmp_path):
    r, fake, *_ = run_one(tmp_path, [SIGN], [acc("flat")])
    prompt = fake.calls[0][1]
    assert prompt == vf.Q_SIGN and "SECRET-WHY" not in prompt and "h1" not in prompt
    assert fake.calls[0][0] == "sonnet" and fake.calls[0][3].startswith("verify/s/sonnet-v1/c1/")
    assert len(fake.calls[0][2]) == 1 and fake.calls[0][2][0].endswith(".png")


def test_chord_accepted_when_the_verifier_lists_the_new_place(tmp_path):
    # h1 is E4 (place 0); G4 is place 2: +2 from the red head
    add = {"op": "add", "beside": "h1", "where": "chord", "note": "G4"}
    r, fake, root, _ = run_one(tmp_path, [add], [json.dumps({"heads": [0, 2]})])
    assert r["items"][0]["verdict"] == "accept" and fake.calls[0][1] == vf.Q_CHORD
    assert written(root)["answer"]["corrections"] == [add]


def test_chord_rejected_when_the_place_is_not_listed(tmp_path):
    add = {"op": "add", "beside": "h1", "where": "chord", "note": "G4"}
    r, *_ = run_one(tmp_path, [add], [json.dumps({"heads": [0, -2]})])
    assert r["items"][0]["verdict"] == "reject"


def test_chord_rejected_when_the_proposed_text_has_a_head_there(tmp_path):
    # beside h3 (G4, place 2); B4 (place 4) is already in the unit: relative +2 is listed, but the head exists
    add = {"op": "add", "beside": "h3", "where": "chord", "note": "B4"}
    r, *_ = run_one(tmp_path, [add], [json.dumps({"heads": [0, 2]})])
    assert r["items"][0]["verdict"] == "reject" and "already" in r["items"][0]["reason"]


def test_chord_uses_the_clef_of_the_head(tmp_path):
    # h2 is C3 in the bass (place 3: the third space); the new note E3 is place 5: relative +2 (in treble the same letters would differ)
    add = {"op": "add", "beside": "h2", "where": "chord", "note": "E3"}
    r, *_ = run_one(tmp_path, [add], [json.dumps({"heads": [0, 2]})])
    assert r["items"][0]["verdict"] == "accept"


def test_column_and_after_accept_rules(tmp_path):
    # h1 E4 (place 0), new note A4 = place 3 in the same staff
    for where in ("column", "after"):
        add = {"op": "add", "beside": "h1", "where": where, "staff": "U", "note": "A4", "figure": "8"}
        r, fake, *_ = run_one(tmp_path / where, [add], [json.dumps({"unboxed": True, "offset": 3})])
        assert r["items"][0]["verdict"] == "accept" and fake.calls[0][1] == vf.Q_COLUMN
    bad = [{"unboxed": True, "offset": 2}, {"unboxed": False, "offset": None}, {"unboxed": True, "offset": None}, {"unboxed": False, "offset": 3}]
    for k, a in enumerate(bad):
        add = {"op": "add", "beside": "h1", "where": "column", "staff": "U", "note": "A4", "figure": "8"}
        r, *_ = run_one(tmp_path / f"bad{k}", [add], [json.dumps(a)])
        assert r["items"][0]["verdict"] == "reject", a


def test_column_on_the_other_pentagrama_is_rejected(tmp_path):
    add = {"op": "add", "beside": "h1", "where": "column", "staff": "L", "note": "C3", "figure": "8"}
    r, *_ = run_one(tmp_path, [add], [json.dumps({"unboxed": True, "offset": 0})])
    assert r["items"][0]["verdict"] == "reject" and "not asked" in r["items"][0]["reason"]


# ------------------------------------------------------------------------------------------------------------- repair, errors


def test_one_repair_call_for_an_answer_that_is_not_json(tmp_path):
    r, fake, root, _ = run_one(tmp_path, [SIGN], ["I think it is a flat", acc("flat")])
    assert len(fake.calls) == 2 and fake.calls[1][3].endswith("#repair") and "I think it is a flat" in fake.calls[1][1]
    assert r["items"][0]["verdict"] == "accept" and r["items"][0]["calls"] == 2
    assert "SECRET-WHY" not in fake.calls[1][1]


def test_invalid_shape_is_repaired_once_then_rejected(tmp_path):
    r, fake, root, _ = run_one(tmp_path, [SIGN], [json.dumps({"accidental": "wavy"}), "nope", acc("flat")])
    assert len(fake.calls) == 2  # never more than one repair
    assert r["items"][0]["verdict"] == "reject" and written(root)["answer"]["corrections"] == []


def test_a_failed_call_is_not_an_answer_and_writes_nothing(tmp_path):
    r, fake, root, _ = run_one(tmp_path, [SIGN], [""], ok=False)
    assert r["wrote"] is False and r["items"][0]["verdict"] == "error"
    assert not (root / "answers" / "s" / "sonnetver-v1" / f"{CROP}.json").exists()


# ------------------------------------------------------------------------------------------------------------- output form


def test_order_kept_and_other_corrections_pass_unchanged(tmp_path):
    add = {"op": "add", "beside": "h1", "where": "chord", "note": "G4"}
    rem = {"op": "remove", "head": "h4"}
    corr = [FIG, SIGN, add, rem]
    r, fake, root, _ = run_one(tmp_path, corr, [acc("natural"), json.dumps({"heads": [0, 2]})])
    out = written(root)
    assert out["answer"]["corrections"] == [FIG, add, rem]  # the rejected sign is gone, the order kept
    assert len(fake.calls) == 2 and out["model"] == "sonnetver"
    v = out["verify"]
    assert [x["kind"] for x in v] == ["sign", "add-chord"] and [x["verdict"] for x in v] == ["reject", "accept"]
    assert set(v[0]) >= {"correction", "kind", "image", "text", "verdict"} and Path(v[0]["image"]).is_file()
    assert v[0]["image"].startswith(str(root / "verify" / "s" / "v1" / CROP))
    assert len(out["calls"]) == 1 + 2  # the first call's record and the two verification calls


def test_a_crop_with_nothing_to_verify_is_copied_as_it_is(tmp_path):
    r, fake, root, _ = run_one(tmp_path, [FIG, {"op": "remove", "head": "h4"}], ["unused"])
    assert fake.calls == []
    out = written(root)
    src = json.loads((root / "answers" / "s" / "sonnet-v1" / f"{CROP}.json").read_text())
    assert out["answer"] == src["answer"] and out["text"] == src["text"] and out["verify"] == []


def test_a_crop_with_no_answer_is_copied(tmp_path):
    root, crops = setup(tmp_path, [])
    f = root / "answers" / "s" / "sonnet-v1" / f"{CROP}.json"
    rec = json.loads(f.read_text())
    rec["answer"] = None
    f.write_text(json.dumps(rec))
    fake = Fake(["x"])
    vf.verify_crop("s", "sonnet-v1", "v1", CROP, fake, root, crops)
    assert fake.calls == [] and written(root)["answer"] is None


def test_a_correction_with_no_box_is_rejected_without_a_call(tmp_path):
    root, crops = setup(tmp_path, [SIGN])
    (root / "inputs" / "s" / "v1" / CROP / "boxes.json").write_text(json.dumps({"heads": []}))
    fake = Fake([acc("flat")])
    r = vf.verify_crop("s", "sonnet-v1", "v1", CROP, fake, root, crops)
    assert fake.calls == [] and r["items"][0]["verdict"] == "reject" and written(root)["answer"]["corrections"] == []


# ------------------------------------------------------------------------------------------------------------- the set


def test_run_set_counts_and_skips_on_rerun(tmp_path):
    root, crops = setup(tmp_path, [SIGN, FIG])
    fake = Fake([acc("flat")])
    lines: list[str] = []
    r = vf.run_set("s", "sonnet-v1", 3, fake, root, crops, lines.append)
    assert (r["verified"], r["accepted"], r["rejected"], r["calls"], r["seconds"]) == (1, 1, 0, 1, 2.0)
    assert any("TOTAL" in ln for ln in lines) and any("sign h1: accept" in ln for ln in lines)
    r2 = vf.run_set("s", "sonnet-v1", 3, fake, root, crops, lines.append)
    assert r2["skipped"] == 1 and r2["calls"] == 0 and len(fake.calls) == 1


def test_run_set_reruns_a_crop_whose_call_failed(tmp_path):
    root, crops = setup(tmp_path, [SIGN])
    bad = Fake([""], ok=False)
    r = vf.run_set("s", "sonnet-v1", 3, bad, root, crops, lambda *_: None)
    assert r["errors"] == 1 and r["verified"] == 0
    good = Fake([acc("flat")])
    r2 = vf.run_set("s", "sonnet-v1", 3, good, root, crops, lambda *_: None)
    assert r2["verified"] == 1 and r2["accepted"] == 1 and r2["skipped"] == 0


def test_the_output_run_name_scores_with_its_variant(tmp_path):
    from lab.granular.checker.score import _inputs_dir

    assert vf.out_path(Path("/r"), "s", "sonnet-v2", "c").as_posix() == "/r/answers/s/sonnetver-v2/c.json"
    root, _ = setup(tmp_path, [])
    assert _inputs_dir(root, "s", "sonnetver-v1") == root / "inputs" / "s" / "v1"  # the score finds the variant of the output run
