"""Tests of `lab.llmview.inputs` (the one-image inputs of 3.1.3): the scaling of the geometry numbers, one image per prompt, a val crop builds, the lists.
They use the real dataset and the D2 detections on /mnt/ssd2 (skipped when those are not there). No model is called."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from PIL import Image

from lab.llmview import inputs as I

DEV_CROP = "beethoven__piano-compositions-i__p0095__l1__c8"
pytestmark = pytest.mark.skipif(not I.DETS_DIR.is_dir() or not I.E00C_ANN["dev"].is_dir(), reason="the OCR runs folder is not mounted")


def heads(text: str) -> dict[str, tuple[int, int]]:
    out = {}
    for l in text.splitlines():
        m = re.match(r"([he]\d+) \S+ (\d+),(\d+) s-?\d+ ", l)
        if m:
            out[m.group(1)] = (int(m.group(2)), int(m.group(3)))
    return out


def first_val_with_dets() -> str:
    for c in I.read_list(I.LLMVIEW / "val243.txt"):
        if (I.DETS_DIR / f"{c}.json").is_file() and (I.E00C_ANN["val"] / f"{c}.ann").is_file():
            return c
    pytest.skip("no val crop has D2 detections yet")


def test_parse_variant():
    assert I.parse_variant("B24") == ("B", 24)
    assert I.parse_variant("C16") == ("C", 16)
    assert I.parse_variant("D20") == ("D", 20)
    for bad in ("v6", "B", "B2", "X16", "B16x", "b16"):
        with pytest.raises(ValueError):
            I.parse_variant(bad)


def test_b24_geometry_is_the_text_of_v6(tmp_path):
    """At the crop's own scale the geometry text is exactly the one of v6 and the image is the crop unchanged."""
    from lab.llm import geom, trials as T

    inp = I.build(DEV_CROP, "B24", tmp_path, "dev")
    row = T.crop_row(DEV_CROP)
    v6 = geom.geometry_text(row, T.ann_text_of(DEV_CROP, I.E00C_ANN["dev"]), I.read_dets(DEV_CROP))
    assert inp["geo_text"] == v6
    with Image.open(T.IMAGES / row["image"]) as src:
        assert inp["size"] == src.size
    assert inp["prompt"].count(v6) == 1


def test_geometry_numbers_scale(tmp_path):
    """Every pixel number of the geometry text at 16 px per staff space is the 24 px one times 16/24 (to the rounding of the text)."""
    a = I.build(DEV_CROP, "B24", tmp_path / "a", "dev")
    b = I.build(DEV_CROP, "B16", tmp_path / "b", "dev")
    W24, H24 = a["size"]
    W16, H16 = b["size"]
    assert (W16, H16) == (round(W24 * 16 / 24), round(H24 * 16 / 24))
    assert f"({W16} wide, {H16} high" in b["geo_text"] and "Staff space 16 px" in b["geo_text"]
    ha, hb = heads(a["geo_text"]), heads(b["geo_text"])
    assert ha.keys() == hb.keys() and ha
    for k, (x, y) in ha.items():
        assert abs(hb[k][0] - x * W16 / W24) <= 1 and abs(hb[k][1] - y * H16 / H24) <= 1, k
    # the head box is 1.3 x 1.0 staff spaces: 21x16 at 16 px (31x24 at 24)
    assert "box 31x24" in a["geo_text"] and "box 21x16" in b["geo_text"]
    # staff lines: 5 y values at the left and the right edge, scaled
    sa = [l for l in a["geo_text"].splitlines() if re.match(r"[UL]: ", l)]
    sb = [l for l in b["geo_text"].splitlines() if re.match(r"[UL]: ", l)]
    assert len(sa) == len(sb) and sa
    for la, lb in zip(sa, sb):
        na = [int(v) for v in re.findall(r"\d+", la)]
        nb = [int(v) for v in re.findall(r"\d+", lb)]
        assert len(na) == len(nb) == 10
        assert all(abs(q - p * H16 / H24) <= 1 for p, q in zip(na, nb))
    # the image is the clean crop at that size, RGB
    with Image.open(b["image"]) as im:
        assert im.mode == "RGB" and im.size == (W16, H16)
    # signs (box width x height) are sizes of the print: scaled by 2/3 too
    wa = [re.search(r" (\d+)x(\d+) ", l) for l in a["geo_text"].splitlines() if l.startswith("s1 ")]
    wb = [re.search(r" (\d+)x(\d+) ", l) for l in b["geo_text"].splitlines() if l.startswith("s1 ")]
    if wa and wb:
        assert abs(int(wb[0].group(1)) - int(wa[0].group(1)) * 2 / 3) <= 1.5


def test_unsure_text_numbers_scale():
    """`y 301 is not on step 9 (y 295)` carries pixel numbers: they scale with the image."""
    from lab.llm import geom

    h = geom.Head(1, "U", 100.0, 200.0, 0, 0, False, "normal", 0, "C4", None, None, ["y 301 is not on step 9 (y 295)"], None, None)
    g = geom.Geo("x", 300, 600, 24.0, [geom.Staff("U", [0, 24, 48, 72, 96], [0, 24, 48, 72, 96], 300)], [], [h], [], [], [], [], [], [], [])
    s = I.scale_geo(g, 12, (150, 300))
    assert s.heads[0].x == 50 and s.heads[0].y == 100 and s.sp == 12
    assert s.heads[0].unsure == ["y 150 is not on step 9 (y 148)"]
    assert s.staves[0].yl == [0, 12, 24, 36, 48] and s.staves[0].W == 150


@pytest.mark.parametrize("variant", ["B24", "B16", "C16", "D16"])
def test_prompt_has_one_image(tmp_path, variant):
    inp = I.build(DEV_CROP, variant, tmp_path, "dev", need_views=False)
    p = inp["prompt"]
    assert "Image attached:" in p and "- Image 1:" in p
    assert "Image 2" not in p and "HINT IMAGE" not in p and "LINEA IMAGE" not in p
    assert "attached images" not in p and "Images attached" not in p
    assert "There is no hint image for this crop" in p  # the v7 wording
    assert inp["row"]["ctx"] in p
    assert sorted(x.name for x in (tmp_path / DEV_CROP).glob("*.png")) == ["clean.png"]  # no hint, no línea image
    assert "{{" not in p
    assert "OCR annotation (e00c)" in p or variant[0] != "B"


def test_head_width_line(tmp_path):
    a = I.build(DEV_CROP, "B24", tmp_path / "a", "dev", need_views=False)
    b = I.build(DEV_CROP, "B16", tmp_path / "b", "dev", need_views=False)
    pa = re.search(r"normal notehead width on this línea: (\d+) px at this image's scale \(small heads 0.75 of it or less\)", a["width_line"] or "")
    pb = re.search(r"normal notehead width on this línea: (\d+) px", b["width_line"] or "")
    assert pa and pb
    assert 0.9 * 24 <= int(pa.group(1)) <= 1.8 * 24  # a notehead is about 1.4 staff spaces wide
    assert abs(int(pb.group(1)) - int(pa.group(1)) * 2 / 3) <= 1
    assert a["width_line"] in a["prompt"]


def test_hint_x_scaled(tmp_path):
    a = I.build(DEV_CROP, "B24", tmp_path / "a", "dev", need_views=False)
    b = I.build(DEV_CROP, "B16", tmp_path / "b", "dev", need_views=False)
    xa = re.search(r"B1 bar line, kind from the segmenter: \S+, at x=(\d+) of the crop", a["prompt"])
    xb = re.search(r"B1 bar line, kind from the segmenter: \S+, at x=(\d+) of the crop", b["prompt"])
    assert xa and xb and abs(int(xb.group(1)) - int(xa.group(1)) * 2 / 3) <= 1


def test_view_and_edit_prompts(tmp_path):
    pytest.importorskip("lab.llmview.view")
    pytest.importorskip("lab.llmview.edits")
    c = I.build(DEV_CROP, "C16", tmp_path / "c", "dev")
    d = I.build(DEV_CROP, "D16", tmp_path / "d", "dev")
    assert "OCR reading (e00c), written in the format of the view" in c["prompt"] and "ann 1" not in c["prompt"].split("### Hints (text)")[1].split("### Geometry")[0]
    assert "### BASE READING (numbered" in d["prompt"]
    assert re.search(r"^1 U: ", d["base"], re.M) and "OCR annotation (e00c)" not in d["prompt"]


def test_errors_section(tmp_path):
    inp = I.build(DEV_CROP, "B16", tmp_path, "dev", errors="1. A flat is not a natural.\n", need_views=False)
    assert inp["prompt"].rstrip().endswith("1. A flat is not a natural.")
    assert "## Common errors of the readers" in inp["prompt"]


def test_val_crop_builds(tmp_path):
    cid = first_val_with_dets()
    inp = I.build(cid, "B16", tmp_path, "val", need_views=False)
    assert inp["split"] == "val" and inp["size"][0] > 100 and "GEOMETRY of the crop" in inp["prompt"]
    assert inp["e00c"].startswith("ann 1") or inp["e00c"] == I.NO_READING
    assert I.split_of(cid) == "val"
    inp2 = I.build(cid, "B24", tmp_path / "2", None, need_views=False)  # the split is found from splits-3.1.csv
    assert inp2["split"] == "val"


def test_missing_dets_is_an_error_not_a_gpu_run(tmp_path):
    with pytest.raises(I.MissingInput):
        I.build(DEV_CROP, "B16", tmp_path, "dev", dets_dir=tmp_path / "none", need_views=False)


def test_lists():
    dev = I.read_list(I.LLMVIEW / "dev60.txt")
    val = I.read_list(I.LLMVIEW / "val243.txt")
    assert len(dev) == 60 == len(set(dev)) and len(val) == 243
    assert set(dev) <= set(I.read_list(I.DEV150))
    assert all(I.split_of(c) == "val" for c in val)
    import csv

    crit: dict[str, int] = {}
    for r in csv.DictReader(open(I.E00C_DEV_SAMPLES, encoding="utf-8")):
        crit[r["crop"]] = crit.get(r["crop"], 0) + int(float(r["n_critical"] or 0))
    assert sum(1 for c in dev if crit.get(c, 0) > 0) == 40 and sum(1 for c in dev if crit.get(c, 0) == 0) == 20
