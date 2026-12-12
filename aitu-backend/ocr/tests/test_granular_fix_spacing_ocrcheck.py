"""Our OCR on our own rendering (3B.4.6, ``lab/granular/fix/spacing/ocrcheck.py``): the matching and the offset on synthetic data, the PNG of a drawing,
and (when the Grupos weights are there) the head detector on a drawing of two columns. CPU only."""

import pytest

from lab.granular.fix.spacing import ocrcheck as O

TWO = "ann 1\nctx U=treble L=bass key=0\nU: C5:4 L: C3:4\nU: E5:4\nbar\n"


def test_match_closest_first_one_detection_a_head():
    drawn = [(0.0, 0.0), (10.0, 0.0), (50.0, 0.0)]
    dets = [(9.0, 1.0), (1.0, 0.0), (80.0, 0.0)]
    assert O.match(drawn, dets, 5.0) == [1, 0, None]
    # two drawn heads near one detection: the closer takes it, the other has none
    assert O.match([(0.0, 0.0), (3.0, 0.0)], [(2.0, 0.0)], 5.0) == [None, 0]
    assert O.match([], [(1.0, 1.0)], 5.0) == []


def test_offset_is_the_median_and_errors_are_around_it():
    off, errs = O.offset_errors([(1.0, 5.0), (2.0, 6.0), (3.0, 7.5), (4.0, 8.0), (5.0, 9.0)])
    assert off == pytest.approx(4.0)
    assert errs == pytest.approx([0.0, 0.0, 0.5, 0.0, 0.0])
    assert O.offset_errors([]) == (0.0, [])


def test_crop_numbers_counts_found_missing_extra_and_engine_agreement():
    rows = [{"orig": 1.0, "drawn": 1.0, "det": 4.02}, {"orig": 3.0, "drawn": 3.0, "det": 6.0}, {"orig": 5.0, "drawn": 5.0, "det": None}, {"orig": 6.0, "drawn": None, "det": None}]
    s = O.crop_numbers(rows, n_drawn=5, n_extra=2)
    assert (s["heads"], s["matched"], s["not_found"], s["n_drawn"], s["extra"]) == (4, 2, 2, 5, 2)
    assert s["offset"] == pytest.approx(3.01)
    assert s["mean"] == pytest.approx(0.01) and s["max"] == pytest.approx(0.01)
    assert s["eng_mean"] == pytest.approx(0.01)  # detected - (engine x + 3.0 margin): 0.02 and 0.0
    assert O.crop_numbers([], 0, 0)["mean"] is None


def test_render_png_is_24_px_a_space_and_the_heads_are_at_the_engine_x():
    np = pytest.importorskip("numpy")
    ann = O.parse(TWO)
    grey, heads, note_of, _ = O.render_png(TWO, None)
    assert grey.dtype == np.uint8 and grey.ndim == 2
    assert len(heads) == 3 and all(len(v) == 1 for v in heads.values())
    xs = sorted(x for v in heads.values() for x, _ in v)
    assert xs[0] < xs[-1]
    for v in heads.values():  # a head's ink stands at its drawn (x + margin, y) in the PNG
        (x, y), = v
        px, py = int((x + O.MARGIN) * O.SPACE), int(y * O.SPACE)
        assert grey[max(py - 3, 0):py + 4, max(px - 3, 0):px + 4].min() < 100
    assert ann.columns


def test_detector_finds_the_heads_of_a_drawing():
    try:
        det = O.HeadDetector(device="cpu", threads=2)
    except (FileNotFoundError, OSError):
        pytest.skip("Grupos weights missing")
    grey, heads, _, _ = O.render_png(TWO, None)
    dets = det.heads(grey)
    drawn = [((x + O.MARGIN) * O.SPACE, y * O.SPACE) for v in heads.values() for x, y in v]
    took = O.match(drawn, [(d[0], d[1]) for d in dets], O.TOL * O.SPACE)
    assert None not in took
    for (dx, _), j in zip(drawn, took):
        assert abs(dets[j][0] - dx) / O.SPACE < 0.2
