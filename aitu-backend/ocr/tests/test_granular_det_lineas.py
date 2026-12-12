"""Full líneas (``lab/granular/det/lineas.py``): the cut and its pixel grid, the shift into a crop, the border rule, a made-up línea through the detectors (CPU)."""
import json
import numpy as np
import pytest
import pymupdf

from lab.granular.det import lineas as L

W_PT, H_PT, SPACE = 400.0, 300.0, 5.0


def _pdf(tmp_path):
    """One page with two staves of 5 lines (space 5 pt) and some black marks: a vector page, so a clip and a slice of the whole page are bit equal."""
    doc = pymupdf.open()
    pg = doc.new_page(width=W_PT, height=H_PT)
    for top in (60.0, 110.0):
        for k in range(5):
            y = top + k * SPACE
            pg.draw_line((30, y), (370, y), color=(0, 0, 0), width=0.5)
    for x in (60.3, 150.7, 233.1, 310.9):
        pg.draw_oval(pymupdf.Rect(x, 72.2, x + 7.0, 77.7), color=(0, 0, 0), fill=(0, 0, 0))
        pg.draw_line((x + 6.7, 75), (x + 6.7, 52), color=(0, 0, 0), width=0.7)
    path = tmp_path / "made-up.pdf"
    doc.save(str(path))
    return path


def _seg():
    from aitu_ocr.segment.model import Linea, PageSegments

    ln = Linea(1, None, 1, (30.0, 60.0, 370.0, 135.0), (28.0, 45.0, 372.0, 145.3), (30.0, 60.0, 60.0, 135.0))
    return PageSegments("made-up", 1, W_PT, H_PT, SPACE, "ok", lineas=[ln])


@pytest.fixture()
def made_up(tmp_path, monkeypatch):
    import aitu_ocr.pdfs as P

    path = _pdf(tmp_path)
    monkeypatch.setattr(P, "pdf_path", lambda pid: path)
    return _seg()


def test_cut_scale_and_pixel_box(made_up):
    lineas, _ = L.cut_page("made-up", 1, "page", seg=made_up)
    ln = lineas[0]
    z = 24.0 / SPACE
    assert ln.zoom == pytest.approx(z)
    # the same pixel box as MuPDF gives a clip drawn through the same matrix
    pix = pymupdf.open(str(_pdf_path(made_up))).load_page(0).get_pixmap(matrix=pymupdf.Matrix(z, z), clip=pymupdf.Rect(*ln.box_pt), colorspace=pymupdf.csGRAY, alpha=False)
    assert tuple(pix.irect) == (ln.origin[0], ln.origin[1], ln.origin[0] + ln.img.shape[1], ln.origin[1] + ln.img.shape[0])
    # 5 staff lines at 24 px per space: the lines are 24 px apart (rows where the line is darkest)
    col = ln.img[:, 60].astype(float)  # a column with no mark: only staff lines
    rows = np.where(col < 200)[0]
    groups = np.split(rows, np.where(np.diff(rows) > 3)[0] + 1)
    centres = [g.mean() for g in groups]
    assert len(centres) == 10
    assert np.diff(centres[:5]) == pytest.approx([24.0] * 4, abs=1.0)


def _pdf_path(seg):
    import aitu_ocr.pdfs as P

    return P.pdf_path(seg.pdf_id)


def test_page_and_clip_equal_on_vector_and_crop_alignment(made_up):
    """A vector page: drawing the whole page once and cutting equals drawing the clip; a crop (a smaller clip, the way the crops of the dataset are drawn) lies at the
    integer offset ``shift_of`` inside the línea, pixel for pixel."""
    from aitu_ocr.segment import crop_box

    a, _ = L.cut_page("made-up", 1, "page", seg=made_up)
    b, _ = L.cut_page("made-up", 1, "clip", seg=made_up)
    assert a[0].origin == b[0].origin and np.array_equal(a[0].img, b[0].img)
    z = a[0].zoom
    cb = (150.0, a[0].box_pt[1], 240.0, a[0].box_pt[3])
    pix = pymupdf.open(str(_pdf_path(made_up))).load_page(0).get_pixmap(matrix=pymupdf.Matrix(z, z), clip=pymupdf.Rect(*cb), colorspace=pymupdf.csGRAY, alpha=False)
    crop = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.stride)[:, : pix.width]
    dx, dy = L.shift_of(a[0].origin, (pix.irect[0], pix.irect[1]))
    assert dy == 0 and dx > 0
    assert np.array_equal(a[0].img[dy : dy + crop.shape[0], dx : dx + crop.shape[1]], crop)


def test_only_selects_lineas(made_up):
    assert L.cut_page("made-up", 1, "page", only={2}, seg=made_up)[0] == []


def test_line_pixel_box_rounds_outwards_and_clips():
    assert L.line_pixel_box((10.2, 5.7, 20.1, 9.9), 2.0, (0, 0, 1000, 1000)) == (20, 11, 41, 20)
    assert L.line_pixel_box((-3.0, 5.0, 2000.0, 9.0), 1.0, (0, 0, 100, 100)) == (0, 5, 100, 9)


# ------------------------------------------------------------------------------------------------------------- shift and the border rule


def _res():
    box = lambda x0, y0, x1, y1: [float(x0), float(y0), float(x1), float(y1)]  # noqa: E731
    g_in = {"score": 0.9, "box": box(300, 20, 400, 120), "members": [{"palo": box(300, 20, 304, 100), "tip": [302, 20], "up": True, "heads": [box(290, 90, 310, 105)]},
                                                                      {"palo": box(396, 20, 400, 100), "tip": [398, 20], "up": True, "heads": [box(386, 90, 406, 105)]}],
            "polys": [{"level": 1, "stub": False, "points": [[300, 20], [400, 20], [400, 30], [300, 30]]}]}
    g_cross = {"score": 0.8, "box": box(50, 20, 150, 120), "members": [], "polys": []}  # sticks out on the left of a crop that starts at 100
    g_out = {"score": 0.8, "box": box(1000, 20, 1100, 120), "members": [], "polys": []}
    return {"grupos": [g_in, g_cross, g_out],
            "cabezas": [{"box": box(290, 90, 310, 105), "score": 0.9}, {"box": box(10, 90, 30, 105), "score": 0.9}],
            "palos": [{"box": box(300, 20, 304, 100), "score": 0.9}, {"box": box(900, 20, 904, 100), "score": 0.9}],
            "silencios": [{"box": box(220, 40, 250, 80), "kind": "negra", "score": 0.9, "puntillo": None}, {"box": box(80, 40, 120, 80), "kind": "negra", "score": 0.9, "puntillo": None},
                          {"box": box(600, 40, 640, 80), "kind": "negra", "score": 0.9, "puntillo": None}]}


def test_shift_of():
    assert L.shift_of((10, 20), (110, 20)) == (100, 0)
    assert L.shift_of((10, 20), (10, 22)) == (0, 2)


def test_to_crop_shifts_and_applies_the_border_rule():
    r = _res()
    out = L.to_crop(r, (100, 0), (500, 150))  # the crop is the pixels 100..600 of the línea
    assert len(out["grupos"]) == 1  # the one that sticks out on the left and the one far right are dropped
    g = out["grupos"][0]
    assert g["box"] == [200.0, 20.0, 300.0, 120.0]
    assert g["members"][0]["palo"] == [200.0, 20.0, 204.0, 100.0] and g["members"][0]["tip"] == [202.0, 20.0] and g["members"][0]["heads"][0] == [190.0, 90.0, 210.0, 105.0]
    assert g["polys"][0]["points"][0] == [200.0, 20.0]
    assert g["score"] == 0.9
    assert [c["box"] for c in out["cabezas"]] == [[190.0, 90.0, 210.0, 105.0]]  # the head at x 10..30 is outside
    assert [p["box"] for p in out["palos"]] == [[200.0, 20.0, 204.0, 100.0]]
    # the silencio at 80..120 has its centre (100) at the crop's x 0: inside, clipped to the crop; the one at 600..640 is outside
    assert [s["box"] for s in out["silencios"]] == [[120.0, 40.0, 150.0, 80.0], [0.0, 40.0, 20.0, 80.0]]
    assert all(s["kind"] == "negra" and s["score"] == 0.9 for s in out["silencios"])


def test_to_crop_a_grupo_crossing_the_border_is_ignored_beyond_the_tolerance():
    r = _res()
    near = {"score": 0.9, "box": [102.0, 20.0, 200.0, 120.0], "members": [], "polys": []}  # 2 px: inside the border (tol 2)
    over = {"score": 0.9, "box": [97.0, 20.0, 200.0, 120.0], "members": [], "polys": []}
    r["grupos"] = [near, over]
    out = L.to_crop(r, (100, 0), (500, 150))
    assert [g["box"] for g in out["grupos"]] == [[2.0, 20.0, 100.0, 120.0]]
    assert L.to_crop(r, (100, 0), (500, 150), tol=0.0)["grupos"][0]["box"] == [2.0, 20.0, 100.0, 120.0]
    assert L.to_crop(r, (100, 0), (80, 150))["grupos"] == []  # a crop narrower than the grupo


# ------------------------------------------------------------------------------------------------------------- a made-up línea through the detectors


def _weights_here():
    from pathlib import Path

    return Path("/mnt/ssd2/aimpromptu/ocr/models/det/grupos/g234").is_dir() and Path("/mnt/ssd2/aimpromptu/ocr/models/det/silencios/r3/weights.pt").is_file()


@pytest.mark.skipif(not _weights_here(), reason="no weights on this machine")
def test_runner_on_a_made_up_linea_and_batch_equals_single(made_up):
    """Both detectors on CPU on a made-up línea (staff, heads, stems, a beam): the JSON has the contract's fields, every box is inside the image, nothing is invented
    on a blank one, and a batch of two different sizes gives the same detections as one at a time."""
    lineas, _ = L.cut_page("made-up", 1, "page", seg=made_up)
    ln = lineas[0]
    img = ln.img.copy()
    # a beam over the first two stems (heads at 60.3 and 150.7 pt, stem at x + 6.7)
    z = ln.zoom
    x0, x1 = int(round((60.3 + 6.7) * z)) - ln.origin[0], int(round((150.7 + 6.7) * z)) - ln.origin[0]
    y = int(round(52 * z)) - ln.origin[1]
    img[y : y + 9, x0 : x1 + 4] = 0
    big = L.Linea("made-up", 1, 1, ln.box_pt, ln.origin, ln.zoom, img)
    blank = L.Linea("made-up", 1, 2, ln.box_pt, ln.origin, ln.zoom, np.full((300, 900), 255, np.uint8))
    runner = L.Runner(device="cpu", threads=2, workers=0, batch=True)
    try:
        res, t = runner.detect([big, blank], parallel=False)
        for r, l in zip(res, (big, blank)):
            assert set(r) >= {"grupos", "cabezas", "palos", "silencios", "size", "origin", "zoom"}
            json.dumps(r)
            w, h = l.size
            for key in ("cabezas", "palos", "silencios"):
                for d in r[key]:
                    b = d["box"]
                    assert -1 <= b[0] < b[2] <= w + 1 and -1 <= b[1] < b[3] <= h + 1
        assert res[1]["grupos"] == [] and [s for s in res[1]["silencios"] if s["score"] >= 0.4] == []
        assert t["lineas"] == 2 and t["gpu"] >= 0
        # one batch of the two images (padded with white) against one at a time: the same detections (the network is fully convolutional)
        a, _ = runner.detect([big], parallel=False)
        maps_b = runner.raw_grupos([big.img, blank.img])
        maps_1 = runner.raw_grupos([big.img])
        for k in ("head", "tip", "palo", "beam"):
            assert np.abs(maps_b[0][k] - maps_1[0][k]).max() < 0.05
        assert len(a[0]["cabezas"]) == len(res[0]["cabezas"]) and len(a[0]["palos"]) == len(res[0]["palos"])
    finally:
        runner.close()
