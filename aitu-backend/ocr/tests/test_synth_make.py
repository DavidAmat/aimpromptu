"""The set maker of the synthetic crops (`lab.synth.make`): sources (never a test PDF), refusals, the dataset layout, the
labels on the ink after the damage, reproducibility."""

from __future__ import annotations

import csv
import json
from collections import Counter
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("verovio")

from aitu_ocr import dataset
from lab.synth import make as M

OCR = Path(__file__).resolve().parents[1]
EXAMPLES = OCR / "dataset" / "examples"
GOOD = "01-figuras-prelude-21-blancas-negras"  # drawn in every font
BAD = "18-grupos-fantasia-grupo-entre-manos"  # refused in every font (a grupo between the hands that Verovio cannot draw)


def _test_pdf() -> str:
    return next(csv.DictReader(open(OCR / "dataset/test-pdfs.csv", encoding="utf-8")))["pdf_id"]


def _train_pdf() -> str:
    test = {r["pdf_id"] for r in csv.DictReader(open(OCR / "dataset/test-pdfs.csv", encoding="utf-8"))}
    return next(r["pdf_id"] for r in csv.DictReader(open(OCR / "dataset/inventory/pdfs.csv", encoding="utf-8"))
                if r["pdf_id"] not in test)


def tiny_dataset(folder: Path, crops: list[tuple[str, str, str]]) -> Path:
    """crops: (id, pdf_id, annotation text)."""
    (folder / "ann").mkdir(parents=True)
    with open(folder / "crops.jsonl", "w") as f, open(folder / "samples.jsonl", "w") as g:
        for cid, pdf, ann in crops:
            f.write(json.dumps({"id": cid, "pdf_id": pdf, "pdf": pdf, "page": 1, "dpi": 300, "box": [0, 0, 1, 1],
                                "linea_box": [0, 0, 1, 1], "linea": 1, "compases": [1], "ctx": "ctx U=treble L=bass key=0",
                                "image": f"{cid}.png", "linea_image": f"{cid}.png"}) + "\n")
            g.write(json.dumps({"id": f"{cid}#acordes", "crop": cid, "section": "figuras", "subsection": "acordes",
                                "status": "accepted"}) + "\n")
            (folder / "ann" / f"{cid}.ann").write_text(ann)
    return folder


def test_sources_never_read_a_test_pdf(tmp_path):
    good = (EXAMPLES / "ann" / f"{GOOD}.ann").read_text()
    ds = tiny_dataset(tmp_path / "d", [("a", _train_pdf(), good), ("b", _test_pdf(), good), ("c", "no-such-pdf", good)])
    (ds / "ann" / "b.ann").chmod(0)  # reading it would raise
    try:
        src, skipped = M.load_sources(ds)
    finally:
        (ds / "ann" / "b.ann").chmod(0o644)
    assert [s["id"] for s in src] == ["a"]
    assert skipped == {"test pdf": 1, "unknown pdf": 1}
    assert src[0]["samples"] == [("figuras", "acordes")]


def test_a_file_name_that_may_name_a_test_pdf_is_left_out():
    pdfs, test = M._pdf_table()
    t = _test_pdf()
    name = Path(pdfs[t]["path"]).name
    assert M.pdf_candidates({"pdf": name}, pdfs) & test
    assert M.pdf_candidates({"pdf": "Chopin/archive/preludes.pdf"}, pdfs) == {"chopin__archive__preludes"}


def test_clean_set_is_a_dataset_and_refusals_are_not_written(tmp_path):
    good = (EXAMPLES / "ann" / f"{GOOD}.ann").read_text()
    bad = (EXAMPLES / "ann" / f"{BAD}.ann").read_text()
    ds = tiny_dataset(tmp_path / "d", [("good", _train_pdf(), good), ("bad", _train_pdf(), bad)])
    out = tmp_path / "set"
    st = M.make_set(out, 3, ds, ["truth"], seed=5, clean=True, workers=1, log=lambda *a: None)
    assert st["made"] == 3 and st["refused"] >= 1
    loaded = dataset.load(out)
    assert len(loaded.crops) == 3 and not loaded.warnings and loaded.skipped_crops == 0
    rows = [json.loads(line) for line in open(out / "crops.jsonl")]
    assert all(r["synthetic"] and r["source_crop"] == "good" and r["font"] in M.FONTS for r in rows)
    assert {r["look_print"] for r in rows} <= set(json.loads((OCR / "lab/synth/looks.json").read_text())["prints"])
    for r in rows:
        lab = json.loads((out / "labels" / f"{r['id']}.json").read_text())
        assert lab["noise"]["scan"]["on"] is False and lab["noise"]["geom"]["on"] is False  # clean: no damage
        assert (out / "images" / r["image"]).exists()
        assert loaded.truth(r["id"]).startswith("ann 1")
    assert sorted(p.stem for p in (out / "images").glob("*.png")) == sorted(r["id"] for r in rows)
    samples = [json.loads(line) for line in open(out / "samples.jsonl")]
    assert {(s["section"], s["subsection"]) for s in samples} == {("figuras", "acordes")}
    assert st["per_subsection"] == {"figuras/acordes": 3}
    assert any(k.startswith("grupos") or k.startswith("columns") or k.startswith("unsupported") for k in st["refused_by_reason"])


def test_damaged_images_keep_labels_on_the_ink_and_are_reproducible(tmp_path):
    good = (EXAMPLES / "ann" / f"{GOOD}.ann").read_text()
    ds = tiny_dataset(tmp_path / "d", [("good", _train_pdf(), good)])
    a = M.make_set(tmp_path / "a", 4, ds, ["truth"], seed=11, workers=1, log=lambda *x: None)
    b = M.make_set(tmp_path / "b", 4, ds, ["truth"], seed=11, workers=2, log=lambda *x: None)
    assert a["made"] == b["made"] == 4
    from PIL import Image

    for sid in [json.loads(line)["id"] for line in open(tmp_path / "a" / "crops.jsonl")]:
        ia = np.asarray(Image.open(tmp_path / "a" / "images" / f"{sid}.png"))
        ib = np.asarray(Image.open(tmp_path / "b" / "images" / f"{sid.replace('a-', 'b-', 1)}.png"))
        assert np.array_equal(ia, ib)  # the same set whatever the number of workers
    r = M.verify_ink(tmp_path / "a")
    assert r["heads"] > 20 and r["stems"] > 10
    assert r["heads_share"] >= 0.97 and r["stems_share"] >= 0.97


def test_ink_check_finds_a_label_off_the_ink():
    img = np.full((100, 100), 255, np.uint8)
    img[40:52, 30:44] = 0  # a filled head
    img[10:50, 43:45] = 0  # its stem
    lab = {"objects": [
        {"cls": "head_filled", "box": [30, 40, 44, 52], "c": [37, 46], "in_truth": True},
        {"cls": "stem", "box": [43, 10, 45, 50], "in_truth": True},
        {"cls": "head_filled", "box": [70, 40, 84, 52], "c": [77, 46], "in_truth": True},
    ]}
    r = M.ink_check(img, lab)
    assert (r["heads"], r["heads_ok"], r["stems"], r["stems_ok"]) == (2, 1, 1, 1)


# ------------------------------------------------------------------ neighbours and fonts

def _looks_and_print():
    from aitu_ocr.synth import noise

    lk = noise.load_looks(None)
    return lk, sorted(lk["prints"])[0]


def _mid_compas(text: str) -> str:
    """The example without its clefs: a compás in the middle of a línea (a left neighbour is drawn)."""
    return "\n".join(ln for ln in text.splitlines() if not ln.startswith(("clef ", "key ")))


def test_font_weights_hold_on_2000_draws():
    names, p = M.parse_fonts(M.DEFAULT_FONTS)
    assert names == ["Leipzig", "Bravura", "Leland", "Gootville", "Petaluma"]
    assert abs(p.sum() - 1) < 1e-12 and abs(p[4] - 0.5 / 11.5) < 1e-12
    draws = Counter(names[int(np.random.default_rng([7, i]).choice(len(names), p=p))] for i in range(2000))
    for name, w in zip(names, [3, 3, 3, 2, 0.5]):
        assert abs(draws[name] / 2000 - w / 11.5) < 0.03, (name, draws)
    assert draws["Petaluma"] < 0.1 * 2000 / 2  # rare, not absent
    assert M.parse_fonts("Leland")[0] == ["Leland"] and M.parse_fonts("Leland:2,Bravura:0")[0] == ["Leland"]
    with pytest.raises(SystemExit):
        M.parse_fonts("Comic:1")


def test_a_neighbour_changes_the_picture_and_never_the_truth():
    good = (EXAMPLES / "ann" / f"{GOOD}.ann").read_text()
    mid = _mid_compas(good)
    lk, pid = _looks_and_print()
    nb = good  # any annotation with the same pentagramas
    kw = dict(font="Leipzig", print_id=pid, clean=True, margin=3.0)
    img0, lab0, t0 = M.draw(mid, np.random.default_rng(3), lk, **kw)
    imgL, labL, tL = M.draw(mid, np.random.default_rng(3), lk, left=nb, **kw)
    imgR, labR, tR = M.draw(mid, np.random.default_rng(3), lk, right=nb, **kw)
    assert t0 == tL == tR  # the truth is the same text
    assert M.drawn_neighbours(lab0) == {"left": False, "right": False}
    assert M.drawn_neighbours(labL) == {"left": True, "right": False}
    assert M.drawn_neighbours(labR) == {"left": False, "right": True}
    for lab in (labL, labR):  # nothing of a neighbour is truth, and the truth objects are the same
        assert all(not o["in_truth"] for o in lab["objects"] if str(o.get("id", "")).startswith("xm"))
        assert Counter(o["cls"] for o in lab["objects"] if o["in_truth"]) == Counter(o["cls"] for o in lab0["objects"] if o["in_truth"])
    w = int(3.0 * 24)  # the margin strip at each edge
    ink = lambda im: int((im < 128).sum())
    # the staff lines run across the strip with or without a neighbour; a neighbour adds heads, stems, ledger lines
    assert ink(imgL[:, :w]) > ink(img0[:, :w]) * 1.05 and ink(imgR[:, -w:]) > ink(img0[:, -w:]) * 1.05
    assert imgL.shape[0] >= img0.shape[0] and imgR.shape[0] >= img0.shape[0]


def test_pick_neighbour_keeps_the_pentagramas(tmp_path):
    good = (EXAMPLES / "ann" / f"{GOOD}.ann").read_text()
    three = good.replace("ctx U=treble L=bass", "ctx X=treble U=treble L=bass")
    srcs = [{"id": "a", "ann": good}, {"id": "b", "ann": three}]
    rng = np.random.default_rng(0)
    assert all(M.pick_neighbour(good, srcs, rng) == good for _ in range(20))
    assert M._staff_key(three)[0] == ("X", "U", "L")
    assert M.pick_neighbour(good, [srcs[1]], rng) is None


def test_set_records_neighbours_and_a_failed_neighbour_is_dropped_not_the_sample(tmp_path):
    good = (EXAMPLES / "ann" / f"{GOOD}.ann").read_text()
    ds = tiny_dataset(tmp_path / "d", [("good", _train_pdf(), _mid_compas(good))])
    out = tmp_path / "set"
    st = M.make_set(out, 6, ds, ["truth"], seed=2, workers=1, neighbours=1.0, fonts="Leland:1", log=lambda *a: None)
    assert st["made"] == 6 and set(st["per_font"]) == {"Leland"}
    rows = [json.loads(line) for line in open(out / "crops.jsonl")]
    assert all(set(r["neighbours"]) == {"left", "right"} for r in rows)
    assert st["neighbours_left"] == sum(r["neighbours"]["left"] for r in rows) > 0
    assert st["neighbours_right"] == sum(r["neighbours"]["right"] for r in rows)
    for r in rows:  # the truth of the set is the truth of the source, neighbours or not
        lab = json.loads((out / "labels" / f"{r['id']}.json").read_text())
        assert lab["neighbours"] == r["neighbours"]
    off = M.make_set(tmp_path / "off", 6, ds, ["truth"], seed=2, workers=1, neighbours=0.0, fonts="Leland:1", log=lambda *a: None)
    assert off["neighbours_left"] == off["neighbours_right"] == 0
    for r in rows:  # same seed, same annotation text with and without
        a = (out / "ann" / f"{r['id']}.ann").read_text()
        b = tmp_path / "off" / "ann" / f"{r['id'].replace('set-', 'off-', 1)}.ann"
        if b.exists():
            assert a == b.read_text()
