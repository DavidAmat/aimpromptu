"""The scan damage (`aitu_ocr.synth.noise`) and the measures of the real prints (`lab.synth.measure_looks`).

Everything is drawn with numpy: a staff of five lines 3 px thick, a stem 3 px wide, a beam 12 px thick, one filled dot.
"""

from __future__ import annotations

import copy

import cv2
import numpy as np
import pytest
from aitu_ocr.synth import noise
from lab.synth import measure_looks as ml

PS = 24.0
W, H = 700, 330
LINES = [100 + 24 * i for i in range(5)]  # centre rows of the staff lines
DOT = (350.0, 250.0)


def drawing(line=3, stem=3, beam=12, specks=False) -> np.ndarray:
    img = np.full((H, W), 255, np.uint8)
    for y in LINES:
        img[y - line // 2:y - line // 2 + line, 20:W - 20] = 0
    img[40:150, 200:200 + stem] = 0  # stem
    img[40:40 + beam, 200:420] = 0  # beam (flat)
    img[40:150, 420:420 + stem] = 0
    cv2.circle(img, (int(DOT[0]), int(DOT[1])), 7, 0, -1)
    if specks:
        img[300, 100] = 0
    return img


def labels() -> dict:
    return {"id": "t", "px_per_space": PS, "size": [W, H],
            "staves": [{"name": "U", "small": False, "lines": [float(y) for y in LINES], "x0": 20, "x1": W - 20, "in_truth": True}],
            "objects": [{"cls": "dot", "box": [DOT[0] - 7, DOT[1] - 7, DOT[0] + 7, DOT[1] + 7], "c": list(DOT), "small": False,
                         "ann": None, "in_truth": False},
                        {"cls": "stem", "box": [200, 40, 203, 150], "c": [201.5, 95], "tip": [201.5, 40], "dir": "up"}]}


def dot_centre(img: np.ndarray) -> tuple[float, float]:
    """Centroid of the ink of the dot, in a window around it (the damage moves it by a few px at most)."""
    sub = (255.0 - img[215:290, 310:400].astype(np.float64)) / 255.0
    ys, xs = np.mgrid[215:290, 310:400]
    return float((sub * xs).sum() / sub.sum()), float((sub * ys).sum() / sub.sum())


# ---------------------------------------------------------------- the measures on a drawing whose values are known

def test_measure_known_drawing():
    m = ml.measure_image(drawing(), PS)
    assert m["line"] == pytest.approx(3 / PS, abs=0.01)
    assert m["stem"] == pytest.approx(3 / PS, abs=0.01)
    assert m["beam"] == pytest.approx(12 / PS, abs=0.02)
    assert m["ink_level"] == 0 and m["paper_level"] == 255
    assert m["skew_deg"] == pytest.approx(0.0, abs=0.01)
    assert m["gap_fraction"] == 0.0
    assert m["ramp"] == pytest.approx(0.0, abs=0.005)
    assert m["speck_density"] == 0.0


def test_measure_line_thickness_other_values():
    for t in (2, 4, 5):
        assert ml.measure_image(drawing(line=t), PS)["line"] == pytest.approx(t / PS, abs=0.01)


def test_measure_speck_gap_and_grey():
    d = drawing(specks=True)
    assert ml.measure_image(d, PS)["speck_density"] == pytest.approx(1e5 / d.size, rel=0.01)
    g = drawing()
    g[LINES[2] - 1:LINES[2] + 2, 300:330] = 255  # a gap of 30 px in the middle line
    m = ml.measure_image(g, PS)
    assert m["gap_fraction"] == pytest.approx(30 / (5 * (W - 40)), rel=0.1)
    soft = cv2.GaussianBlur(drawing(), (0, 0), 1.0)
    ms = ml.measure_image(soft, PS)
    assert ms["line"] == pytest.approx(3 / PS, abs=0.01)  # blur keeps the area
    assert ms["ramp"] > 0.03
    pale = np.clip(255 - 0.8 * (255 - drawing().astype(float)), 0, 255).astype(np.uint8)
    assert ml.measure_image(pale, PS)["ink_level"] == pytest.approx(51, abs=1)


def test_measure_skew():
    th = 0.5  # the detector straightens the staff first
    M = cv2.getRotationMatrix2D((W / 2, H / 2), th, 1.0)
    r = cv2.warpAffine(drawing(), M, (W, H), flags=cv2.INTER_LINEAR, borderValue=255)
    assert abs(ml.measure_image(r, PS)["skew_deg"]) == pytest.approx(th, abs=0.08)


# ---------------------------------------------------------------- the damage

def only(section: str, **kw) -> dict:
    p = noise.off_params()
    p["seed"] = 5
    p[section].update(on=True, **kw)
    return p


def test_everything_off_is_identity():
    img = drawing()
    lab = labels()
    out, ol = noise.apply(img, lab, noise.off_params(), np.random.default_rng(0))
    assert np.array_equal(out, img)
    assert ol["objects"] == lab["objects"] and ol["staves"] == lab["staves"]
    assert "noise" in ol
    # sections "on" with zero strength also leave the image alone
    p = noise.off_params()
    for k in ("geom", "breaks", "rough", "specks", "holes"):
        p[k]["on"] = True
    out, _ = noise.apply(img, lab, p, np.random.default_rng(0))
    assert np.array_equal(out, img)


def test_apply_does_not_change_arguments():
    img, lab = drawing(), labels()
    img0, lab0 = img.copy(), copy.deepcopy(lab)
    p = only("geom", rotate=0.5, bend=0.1)
    p0 = copy.deepcopy(p)
    noise.apply(img, lab, p, np.random.default_rng(0))
    assert np.array_equal(img, img0) and lab == lab0 and p == p0


@pytest.mark.parametrize("geom", [
    dict(rotate=0.6, bend=0.0), dict(rotate=-0.5, bend=0.0), dict(rotate=0.0, bend=0.15, bend_waves=0.7, bend_phase=1.0),
    dict(rotate=0.4, bend=0.1, scale=1.03, shift=[0.7, -0.4]),
])
def test_labels_move_with_rotation_and_bend(geom):
    img, lab = drawing(), labels()
    p = only("geom", **geom)
    out, ol = noise.apply(img, lab, p, np.random.default_rng(0))
    cx, cy = dot_centre(out)
    dot = next(o for o in ol["objects"] if o["cls"] == "dot")
    assert abs(cx - dot["c"][0]) <= 1.0 and abs(cy - dot["c"][1]) <= 1.0
    bx0, by0, bx1, by1 = dot["box"]
    assert bx0 <= cx <= bx1 and by0 <= cy <= by1
    # staff lines: the ink of the middle line at x_ref is at the label's y
    st = ol["staves"][0]
    x = int(round(st["x_ref"]))
    col = (255.0 - out[:, x].astype(np.float64)) / 255.0
    for y in st["lines"]:
        a, z = int(y) - 5, int(y) + 6
        seg = col[a:z]
        yy = (seg * np.arange(a, z)).sum() / seg.sum()
        assert abs(yy + 0.5 - y) <= 1.0 or abs(yy - y) <= 1.0
    # the stem tip and the stem box follow too
    stem = next(o for o in ol["objects"] if o["cls"] == "stem")
    tx, ty = stem["tip"]
    assert out[int(round(ty)) + 4, int(round(tx))] < 100
    assert ol["px_per_space"] == pytest.approx(PS * geom.get("scale", 1.0), rel=1e-4)


def test_move_points_matches_labels():
    p = only("geom", rotate=0.5, bend=0.1)
    x, y = noise.move_points(p, (W, H), PS, [DOT[0]], [DOT[1]])
    _, ol = noise.apply(drawing(), labels(), p, np.random.default_rng(0))
    dot = next(o for o in ol["objects"] if o["cls"] == "dot")
    assert abs(float(x[0]) - dot["c"][0]) < 0.01 and abs(float(y[0]) - dot["c"][1]) < 0.01


def test_same_seed_same_image_and_other_seed_other_image():
    looks = noise.load_looks()
    img = drawing()
    pa = noise.sample_params(looks, np.random.default_rng(7), "paderewski-etudes")
    a, la = noise.apply(img, labels(), pa, np.random.default_rng(1))
    b, lb = noise.apply(img, labels(), pa, np.random.default_rng(999))  # another rng: the seed is in the params
    assert np.array_equal(a, b) and la["noise"] == lb["noise"]
    # the labels' `noise` makes the image again
    c, _ = noise.apply(img, labels(), la["noise"], np.random.default_rng(3))
    assert np.array_equal(a, c)
    pb = noise.sample_params(looks, np.random.default_rng(8), "paderewski-etudes")
    d, _ = noise.apply(img, labels(), pb, np.random.default_rng(1))
    assert not np.array_equal(a, d)
    # no seed in the params: drawn from rng, written to the labels
    q = copy.deepcopy(pa)
    q["seed"] = None
    e1, l1 = noise.apply(img, labels(), q, np.random.default_rng(11))
    e2, _l2 = noise.apply(img, labels(), q, np.random.default_rng(11))
    assert np.array_equal(e1, e2) and isinstance(l1["noise"]["seed"], int)


def test_params_are_plain_json():
    import json
    looks = noise.load_looks()
    rng = np.random.default_rng(2)
    for _ in range(20):
        p = noise.sample_params(looks, rng)
        assert json.loads(json.dumps(p)) == p


def at_maximum(kind: str) -> dict:
    """Every strength at its measured maximum (`MAXIMUM`), the breaks off (the test says so)."""
    M = noise.MAXIMUM
    p = noise.off_params()
    p.update(kind=kind, seed=3)
    p["geom"].update(on=True, rotate=M["rotate"], bend=M["bend"], bend_waves=0.7, bend_phase=0.5, scale=1 + M["scale"])
    p["scan"].update(on=True, binarize=kind == "bit1", scan_ps=40.0, blur=M["blur"] * 40 / 24, threshold=0.6, soften=M["soften"])
    p["rough"].update(on=True, strength=M["rough"], size=0.7, coarse=M["coarse"], coarse_size=3.0)
    p["specks"].update(on=True, density=M["specks"], size=0.1, dust=20.0)
    p["holes"].update(on=True, density=M["holes"])
    if kind == "grey":
        p["paper"].update(on=True, ink_level=40.0, noise=M["paper_noise"], blot=M["paper_blot"], bleed=M["bleed"])
    return p


@pytest.mark.parametrize("kind", ["bit1", "grey"])
@pytest.mark.parametrize("threshold", [0.6, 0.44])
def test_maximum_strength_keeps_a_three_px_line(kind, threshold):
    p = at_maximum(kind)
    p["scan"]["threshold"] = threshold
    img = drawing(line=3)
    lab = labels()
    out, ol = noise.apply(img, lab, p, np.random.default_rng(0))
    st = ol["staves"][0]
    x0, x1 = int(st["x0"]) + 15, int(st["x1"]) - 15
    xs = np.arange(x0, x1)
    for y in st["lines"]:
        # the line is found along its tilt: at each column the darkest pixel inside +-3 px of the straight label line
        # (the bend moves it less than 0.15 ps = 3.6 px from the straight line of x_ref; follow the local centre)
        found = 0
        for x in xs:
            col = out[:, x]
            yc = int(round(y + (x - st["x_ref"]) * np.tan(np.radians(p["geom"]["rotate"]))))
            a, z = max(0, yc - 7), yc + 8
            found += col[a:z].min() < 170  # at least a third of the grey range of contrast
        assert found / len(xs) >= 0.9, (kind, threshold, y, found / len(xs))


def test_breaks_do_break_thin_lines():
    p = noise.off_params()
    p["seed"] = 4
    p["scan"].update(on=True, scan_ps=24.0, blur=0.6, threshold=0.5)
    p["breaks"].update(on=True, strength=0.55, size=1.5)
    out, _ = noise.apply(drawing(), labels(), p, np.random.default_rng(0))
    assert ml.measure_image(out, PS)["gap_fraction"] > ml.measure_image(drawing(), PS)["gap_fraction"]


def test_scan_one_bit_output_levels_and_size():
    p = only("scan", scan_ps=40.0, blur=0.8, threshold=0.5, soften=0.0)
    out, ol = noise.apply(drawing(), labels(), p, np.random.default_rng(0))
    assert out.shape == (H, W) and ol["size"] == [W, H]
    assert out.min() == 0 and out.max() == 255
    m = ml.measure_image(out, PS)
    assert m["line"] == pytest.approx(3 / PS, abs=0.02)


def test_sample_params_every_print_runs_and_is_inside_maxima():
    looks = noise.load_looks()
    rng = np.random.default_rng(0)
    img = drawing()
    M = noise.MAXIMUM
    for pid in looks["prints"]:
        p = noise.sample_params(looks, rng, pid)
        assert p["print_id"] == pid
        if p["kind"] == "vector":
            continue
        assert abs(p["geom"]["rotate"]) <= M["rotate"] and p["geom"]["bend"] <= M["bend"]
        assert p["specks"]["density"] <= M["specks"] and p["holes"]["density"] <= M["holes"]
        out, _ = noise.apply(img, labels(), p, rng)
        assert out.shape == img.shape


def test_vector_mode_is_nearly_clean():
    p = noise.clean_params()
    out, _ = noise.apply(drawing(), labels(), p, np.random.default_rng(0))
    assert np.array_equal(out, drawing())


def test_patch_keeps_the_darker_pixel(tmp_path):
    patch = np.full((50, 50), 255, np.uint8)
    patch[10, 10] = 100
    cv2.imwrite(str(tmp_path / "p.png"), patch)
    p = noise.off_params()
    p["patch"].update(on=True, file=str(tmp_path / "p.png"), strength=1.0, dx=0, dy=0, flip=0)
    img = drawing()
    out, _ = noise.apply(img, labels(), p, np.random.default_rng(0))
    assert np.all(out <= img)
    assert out[10, 10] == 100 and out[10, 110] == 100 or out[10, 10] == 100  # mirrored tiles repeat the speck
    assert (out < img).sum() > 10


# ---------------------------------------------------------------- G3a: the look of the print, joined to G1's renderer

def blank(h=400, w=600) -> np.ndarray:
    return np.full((h, w), 255, np.uint8)


def components(img: np.ndarray):
    _n, _lab, st, _ = cv2.connectedComponentsWithStats((img < 128).astype(np.uint8), connectivity=8)
    return st[1:]


@pytest.mark.parametrize("scan_ps", [24.0, 40.0])
def test_specks_are_tiny_irregular_and_never_a_dot(scan_ps):
    p = noise.off_params()
    p["seed"] = 9
    p["scan"].update(on=True, scan_ps=scan_ps, blur=0.5 * scan_ps / 24, threshold=0.5)
    p["specks"].update(on=True, density=noise.MAXIMUM["specks"], size=0.12, cluster=0.5)
    out, _ = noise.apply(blank(), {"px_per_space": PS}, p)
    st = components(out)
    assert len(st) > 20
    area = st[:, cv2.CC_STAT_AREA]
    assert area.max() <= noise.SPECK_MAX_AREA * PS * PS * 2  # two specks of a cluster may touch; a staccato dot is 40 px
    assert area.max() < 0.07 * PS * PS / 2
    assert len(set(area.tolist())) > 3  # not one size
    w, h = st[:, cv2.CC_STAT_WIDTH], st[:, cv2.CC_STAT_HEIGHT]
    big = area >= 6
    fill = area[big] / (w[big] * h[big])
    assert fill.size == 0 or np.median(fill) < 0.78  # irregular: a filled disc fills pi/4 of its box, a square 1


def test_holes_and_rough_stay_on_the_ink():
    img = drawing()
    p = noise.off_params()
    p["seed"] = 2
    p["scan"].update(on=True, scan_ps=40.0, blur=0.9, threshold=0.5)
    p["rough"].update(on=True, strength=noise.MAXIMUM["rough"], size=0.7, coarse=noise.MAXIMUM["coarse"], coarse_size=3.0)
    p["holes"].update(on=True, density=noise.MAXIMUM["holes"], size=0.06)
    out, _ = noise.apply(img, labels(), p)
    far = cv2.dilate((img < 255).astype(np.uint8), np.ones((9, 9), np.uint8)) == 0
    assert (out[far] == 255).all()  # no fragment on the paper
    assert len(components(out)) == len(components(img))  # nothing cut off, nothing added
    assert ((out > 128) & (img == 0)).sum() > 0  # some holes and eaten edges


def test_breaks_cut_thin_lines_not_heads_and_beams():
    p = noise.off_params()
    p["seed"] = 4
    p["scan"].update(on=True, scan_ps=24.0, blur=0.6, threshold=0.5)
    p["breaks"].update(on=True, strength=noise.MAXIMUM["breaks"], size=1.5)
    img = drawing()
    out, _ = noise.apply(img, labels(), p)
    assert ml.measure_image(out, PS)["gap_fraction"] > 0.01
    assert (out[42:50, 210:410] < 128).all()  # the core of the 12 px beam
    assert (out[247:254, 347:354] < 128).all()  # the core of the dot


def test_ink_step_thickens_staff_lines_and_spreads_without_moving_labels():
    img, lab = drawing(line=3), labels()
    p = noise.off_params()
    p["ink"].update(on=True, staff_extra=0.1, spread=0.0)
    out, ol = noise.apply(img, lab, p)
    assert ml.measure_image(out, PS)["line"] == pytest.approx(3 / PS + 0.1, abs=0.012)
    assert ol["objects"] == lab["objects"] and ol["staves"] == lab["staves"]
    assert (out[300:, :] == 255).all()  # nothing below the staff
    q = noise.off_params()
    q["ink"].update(on=True, spread=0.04)
    out2, _ = noise.apply(img, lab, q)
    grow = (out2 < 128).sum() - (img < 128).sum()
    assert grow > 0
    assert ml.measure_image(out2, PS)["stem"] == pytest.approx(3 / PS + 0.08, abs=0.02)


def test_sample_look_follows_the_reference_crop_and_units():
    looks = noise.load_looks()
    pid = "unknown-12"
    rng = np.random.default_rng(3)
    ref = noise.sample_ref(looks, rng, pid)
    assert ref is not None and ref["id"] in {c["id"] for c in looks["prints"][pid]["crops"]}
    lk = noise.sample_look(looks, rng, pid, ref=ref)
    sp = noise.spread_of(looks, pid, ref)
    # MEI units: half a staff space; the staff line may pass Verovio's 0.3 (the ink step adds the rest)
    assert lk["staff_line"] / 2 + 2 * sp == pytest.approx(ref["line"], rel=0.12)
    if lk["stem"] < 0.5:
        assert lk["stem"] / 2 + 2 * sp == pytest.approx(ref["stem"], rel=0.12)
    assert lk["beam"] <= noise.BEAM_MAX
    p = noise.sample_params(looks, rng, pid, look=lk, ref=ref)
    assert p["look_crop"] == ref["id"]
    assert p["ink"]["staff_extra"] == pytest.approx(max(lk["staff_line"] - 0.3, 0) / 2, abs=1e-3)
    from aitu_ocr.synth.render import Look
    Look(**lk)  # the keywords of the renderer


def test_sample_look_and_params_are_reproducible_and_json():
    import json
    looks = noise.load_looks()
    for pid in ("paderewski-etudes", "augener-beethoven", "scriptorium-rachmaninoff", "unknown-14"):
        out = []
        for _ in range(2):
            rng = np.random.default_rng(42)
            ref = noise.sample_ref(looks, rng, pid)
            lk = noise.sample_look(looks, rng, pid, ref=ref)
            out.append((lk, noise.sample_params(looks, rng, pid, look=lk, ref=ref)))
        assert out[0] == out[1]
        assert json.loads(json.dumps(out[0][1])) == out[0][1]
    assert noise.sample_params(looks, np.random.default_rng(0), "scriptorium-rachmaninoff")["kind"] == "vector"
    assert noise.kind_of(looks, "unknown-14") == "grey"  # a raster inside a vector PDF


def test_low_resolution_grey_scan_is_blocky():
    p = noise.off_params()
    p["seed"] = 1
    p["scan"].update(on=True, binarize=False, scan_ps=8.0, blur=0.1, threshold=0.5, contrast=10.0, upscale="nearest")
    out, _ = noise.apply(drawing(), labels(), p)
    row = out[LINES[2] - 6:LINES[2] + 7, 300]
    assert len(np.unique(out)) <= 64
    runs = np.diff(np.nonzero(np.diff(row.astype(int)) != 0)[0])
    assert runs.size == 0 or runs.min() >= 2  # native pixels of 3 px


def test_patch_tiles_are_levelled_and_drawn_from_the_seed(tmp_path):
    for i, level in enumerate((240, 250)):
        a = np.full((40, 40), level, np.uint8)
        a[5 + i, 7] = 60
        cv2.imwrite(str(tmp_path / f"p{i}.png"), a)
    p = noise.off_params()
    p["seed"] = 3
    p["patch"].update(on=True, file=str(tmp_path / "p0.png"), files=[str(tmp_path / "p0.png"), str(tmp_path / "p1.png")],
                      strength=1.0, dx=3, dy=5)
    a, _ = noise.apply(blank(200, 300), {}, p)
    b, _ = noise.apply(blank(200, 300), {}, p)
    assert np.array_equal(a, b)
    assert np.median(a) == 255  # the paper levels of the patches are not tiles of grey
    assert (a < 128).sum() >= 10  # their specks are
