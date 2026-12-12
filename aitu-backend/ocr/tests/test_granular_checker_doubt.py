"""One narrow question per sure doubt (lab/granular/checker/doubt_ask.py), with a fake model: no call is made here."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from aitu_ocr.annotation import parse

from lab.granular.checker import doubt_ask as da
from lab.granular.checker import inputs
from lab.granular.checker.score import _answer_corrections

# bar 1: U has a 6-head chord (sure doubt chord-heads, no fix) and a grupo of 3 with one puntillo (puntillo-odd-one, fix: dots 0);
# L has two notes; bar 2 has a note in each staff; no bar line at the end (sure doubt bar-last, no column: not asked)
ANN = """ann 1
ctx U=treble L=bass key=0
U: C4,D4,E4,F4,G4,A4:4 up L: C2:4 up
U: C5:8. dn b1 L: C3:4 up
U: D5:8 dn b1
U: E5:8 dn b1
bar
U: C5:4 dn L: C3:4 up
"""
CROP = "c1"
SET = "s"
GOOD = json.dumps({"corrections": [{"op": "figure", "head": "h8", "to": "8"}]})


def make_crop(root: Path, crop: str = CROP, ann: str = ANN) -> dict:
    """The inputs folder of a crop as inputs.py leaves it: bar 1 U in image 2, bar 1 L in image 3, bar 2 in images 4 and 5."""
    a = parse(ann)
    _, ids = inputs.listing(a)
    first = inputs.listing(a)[0]
    patch_of = {}
    for ln in first:
        if ln.startswith("--"):
            continue
        h = ln.split()[0]
        bar = int(ln.split()[2])
        staff = ln.split()[3]
        patch_of[h] = {(1, "U"): 2, (1, "L"): 3, (2, "U"): 4, (2, "L"): 5}[(bar, staff)]
    lines, ids = inputs.listing(a, patch_of)
    d = root / "inputs" / SET / "v2" / crop
    d.mkdir(parents=True)
    (d / "proposed.ann").write_text(ann)
    (d / "ids.json").write_text(json.dumps(ids))
    (d / "images.json").write_text(json.dumps([f"/x/{crop}/img{k}.png" for k in range(1, 6)]))
    (d / "prompt.txt").write_text(inputs.ctx_sentence(a) + "\n\nThe program's reading:\n" + "\n".join(lines) + "\n\nHow to read it:\n")
    return ids


class Fake:
    def __init__(self, texts=None, default=GOOD, delay=0.0, ok=True):
        self.texts, self.default, self.delay, self.ok = texts or {}, default, delay, ok
        self.calls: list[tuple[str, str, list, str]] = []
        self.lock = threading.Lock()
        self.now = self.peak = 0

    def __call__(self, model, prompt, images, tag, log=None):
        with self.lock:
            self.calls.append((model, prompt, list(images), tag))
            n = sum(1 for c in self.calls if c[3].split("#")[0] == tag.split("#")[0])
            self.now += 1
            self.peak = max(self.peak, self.now)
        time.sleep(self.delay)
        with self.lock:
            self.now -= 1
        seq = self.texts.get(tag.split("#")[0])
        text = seq[min(n - 1, len(seq) - 1)] if seq else self.default
        return {"text": text, "seconds": 1.0, "usage": {"input_tokens": 3, "output_tokens": 2}, "ok": self.ok, "error": None if self.ok else "boom"}


def full_run(root: Path, crop: str, corrections: list) -> None:
    p = root / "answers" / SET / "sonnet-v2" / f"{crop}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"crop": crop, "model": "sonnet", "variant": "v2", "text": "", "answer": {"corrections": corrections},
                             "calls": [{"seconds": 9.0, "usage": {"output_tokens": 7}, "ok": True}], "repair": False}))


def test_choice_of_doubts_sure_with_a_column():
    ds = da.sure_doubts(ANN)
    kinds = {d["kind"] for d in ds}
    assert kinds == {"chord-heads", "puntillo-odd-one"}  # bar-last is sure but has no column
    assert all(d["sure"] and d["column"] is not None for d in ds)


def test_images_come_from_the_listing(tmp_path):
    ids = make_crop(tmp_path)
    d = tmp_path / "inputs" / SET / "v2" / CROP
    prompt, images = (d / "prompt.txt").read_text(), json.loads((d / "images.json").read_text())
    by = {x["kind"]: x for x in da.sure_doubts(ANN)}
    q = da.build_question(by["chord-heads"], prompt, images, ids, "{patch_images}|{ctx}|{bar}|{staff}|{listing}|{why}|{heads}|{guess}")
    assert q["images"] == ["/x/c1/img1.png", "/x/c1/img2.png"]  # the whole crop and the patch of U in bar 1
    assert q["named"] == ["h1", "h2", "h3", "h4", "h5", "h6"]
    q2 = da.build_question(by["puntillo-odd-one"], prompt, images, ids)
    assert q2["images"] == ["/x/c1/img1.png", "/x/c1/img2.png"]


def test_listing_is_the_compas_and_pentagrama_of_the_doubt(tmp_path):
    ids = make_crop(tmp_path)
    d = tmp_path / "inputs" / SET / "v2" / CROP
    prompt, images = (d / "prompt.txt").read_text(), json.loads((d / "images.json").read_text())
    by = {x["kind"]: x for x in da.sure_doubts(ANN)}
    q = da.build_question(by["puntillo-odd-one"], prompt, images, ids)
    for h, v in ids.items():  # exactly the heads of bar 1, staff U (bar 2 and staff L are out)
        in_q = h in q["listed"]
        assert in_q == (v["pentagrama"] == "U" and v["column"] <= 3), h
    body = q["prompt"]
    assert "Clefs at the left edge: U treble, L bass" in body
    assert "col 1  U" in body and "[image 2]" in body  # image numbers of this question: 1 whole crop, 2 the patch
    assert "{" not in body.split("Answer with JSON only")[0]  # no placeholder left before the JSON forms
    for h in ids:
        if h not in q["listed"]:
            assert f"\n{h}  bar" not in body


def test_fix_in_words_and_may_be_wrong(tmp_path):
    ids = make_crop(tmp_path)
    d = tmp_path / "inputs" / SET / "v2" / CROP
    prompt, images = (d / "prompt.txt").read_text(), json.loads((d / "images.json").read_text())
    by = {x["kind"]: x for x in da.sure_doubts(ANN)}
    q = da.build_question(by["puntillo-odd-one"], prompt, images, ids)
    assert "which may be wrong: set the puntillos (augmentation dots) of the stem of h8 to 0" in q["prompt"]
    qn = da.build_question(by["chord-heads"], prompt, images, ids)
    assert "no guess" in qn["prompt"]
    assert "{ctx}" not in q["prompt"] and "{listing}" not in q["prompt"]


def test_problem_and_repair_rule(tmp_path):
    make_crop(tmp_path)
    allowed = {"h1", "h2"}
    assert da.problem(None, allowed).startswith("Your answer was not JSON")
    assert "list of corrections" in da.problem({"corrections": "no"}, allowed)
    assert da.problem({"corrections": [{"op": "remove", "head": "h2"}]}, allowed) == ""
    assert "h9" in da.problem({"corrections": [{"op": "add", "beside": "h9"}]}, allowed)
    q = {"prompt": "P", "images": ["/x/a.png"], "listed": ["h1", "h2"], "named": ["h1"]}
    fk = Fake({"t": ["not json", '{"corrections": [{"op": "remove", "head": "h1"}]}']})
    r = da.ask_doubt(fk, q, "t", Path("/dev/null"))
    assert len(fk.calls) == 2 and r["repair"] and r["corrections"] == [{"op": "remove", "head": "h1"}]
    assert fk.calls[1][3] == "t#repair" and "Your answer was not JSON" in fk.calls[1][1]
    # a good answer: one call; still an id outside the question after the repair: dropped, never a third call
    fk = Fake({"t": ['{"corrections": [{"op": "remove", "head": "h9"}]}']})
    r = da.ask_doubt(fk, q, "t", Path("/dev/null"))
    assert len(fk.calls) == 2 and r["corrections"] == [] and r["dropped"] == [{"op": "remove", "head": "h9"}]
    fk = Fake({"t": ['{"corrections": []}']})
    r = da.ask_doubt(fk, q, "t", Path("/dev/null"))
    assert len(fk.calls) == 1 and not r["repair"]
    r = da.ask_doubt(Fake(ok=False), q, "t", Path("/dev/null"))
    assert not r["ok"]


def test_merge_first_per_head_wins():
    a = [{"op": "figure", "head": "h1", "to": "8"}, {"op": "add", "beside": "h2", "where": "chord", "note": "E5"}]
    b = [{"op": "place", "head": "h1", "to": "D5"}, {"op": "remove", "head": "h3"}, {"op": "add", "beside": "h2", "where": "chord", "note": "F5"},
         {"op": "add", "beside": "h2", "where": "after", "staff": "U", "note": "G4", "figure": "8"}]
    out = da.merge(a, b)
    assert out == [a[0], a[1], b[1], b[3]]


def test_run_writes_both_outputs_and_plus_merges(tmp_path):
    make_crop(tmp_path)
    full_run(tmp_path, CROP, [{"op": "place", "head": "h8", "to": "D5"}])  # the full pass already corrected h8
    fk = Fake()  # every doubt answers: figure of h8 (both questions list the whole bar 1 of U, h8 included)
    out = da.run_set(SET, jobs=2, ask=fk, root=tmp_path, say=lambda *a: None)
    assert out["doubts_asked"] == 2 and len(fk.calls) == 2 and out["failed"] == 0
    assert {c[3] for c in fk.calls} == {f"doubt/{SET}/{CROP}/0", f"doubt/{SET}/{CROP}/1"}
    assert sorted(p.name for p in (tmp_path / "doubt" / SET / CROP).iterdir()) == ["0.txt", "1.txt"]
    rd = json.loads((tmp_path / "answers" / SET / "sonnetdoubt-v2" / f"{CROP}.json").read_text())
    rp = json.loads((tmp_path / "answers" / SET / "sonnetplus-v2" / f"{CROP}.json").read_text())
    # the same head corrected by both doubts: the later one is dropped
    assert rd["answer"]["corrections"] == [{"op": "figure", "head": "h8", "to": "8"}]
    assert len(rd["doubts"]) == 2 and {"doubt", "images", "prompt", "text", "corrections"} <= set(rd["doubts"][0])
    assert len(rd["calls"]) == 2
    assert rp["answer"]["corrections"] == [{"op": "place", "head": "h8", "to": "D5"}]  # first per head: the full pass wins
    assert len(rp["calls"]) == len(rd["calls"]) + 1
    assert _answer_corrections(rp) == rp["answer"]["corrections"]  # score.py reads the form


def test_crop_without_a_sure_doubt_has_an_empty_list(tmp_path):
    make_crop(tmp_path, ann="ann 1\nctx U=treble L=bass key=0\nU: C5:4 dn L: C3:4 up\nbar\n")
    fk = Fake()
    da.run_set(SET, ask=fk, root=tmp_path, say=lambda *a: None)
    rd = json.loads((tmp_path / "answers" / SET / "sonnetdoubt-v2" / f"{CROP}.json").read_text())
    assert fk.calls == [] and rd["answer"] == {"corrections": []} and rd["doubts"] == []


def test_rerun_skips_crops_done_and_a_failed_call_is_not_written(tmp_path):
    make_crop(tmp_path)
    bad = Fake(ok=False)
    out = da.run_set(SET, ask=bad, root=tmp_path, say=lambda *a: None)
    assert out["failed"] == 1 and not (tmp_path / "answers" / SET / "sonnetdoubt-v2" / f"{CROP}.json").exists()
    fk = Fake()
    out = da.run_set(SET, ask=fk, root=tmp_path, say=lambda *a: None)
    n = len(fk.calls)
    assert n >= 2 and out["failed"] == 0
    fk2 = Fake()
    out = da.run_set(SET, ask=fk2, root=tmp_path, say=lambda *a: None)
    assert fk2.calls == [] and out["skipped"] == 1
    # the full pass comes later: the plus file is built from the doubt file, with no new call
    full_run(tmp_path, CROP, [])
    out = da.run_set(SET, ask=fk2, root=tmp_path, say=lambda *a: None)
    assert fk2.calls == [] and (tmp_path / "answers" / SET / "sonnetplus-v2" / f"{CROP}.json").exists()


def test_at_most_three_calls_at_once(tmp_path):
    names = []
    for i in range(8):
        make_crop(tmp_path, crop=f"c{i}")
        names.append(f"c{i}")
    fk = Fake(delay=0.05)
    da.run_set(SET, jobs=9, ask=fk, root=tmp_path, say=lambda *a: None)
    assert fk.peak <= 3 and len(fk.calls) >= 16
