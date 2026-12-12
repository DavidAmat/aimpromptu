"""G4 page with the spacing options (3B.4.6): ``--layout`` and ``--original-above`` (off by default: the page as before)."""

import json
import re
from pathlib import Path

import pytest

from aitu_ocr.diff_drawing import diff
from aitu_ocr.drawing import PX_PER_SPACE
from aitu_ocr.metrics import compare
from lab.granular.fix.spacing import layout as LY
from lab.granular.full import g4

READINGS = Path("/mnt/ssd2/aimpromptu/ocr/granular/base4/gval/reader")
IDS = [
    "beethoven__piano-compositions-i__p0050__l5__c5",
    "debussy__full_works__p0458__l5__c8",
    "schumman__piano_works_4__p0083__l6__c1",
]
needs_data = pytest.mark.skipif(not READINGS.is_dir(), reason="the readings of granular val are not here")


def _drawing(cid):
    truth = (g4.DEFAULT_TRUTHS / f"{cid}.ann").read_text()
    c = compare(truth, (READINGS / f"{cid}.ann").read_text())
    lay = LY.load(READINGS / f"{cid}.ann")
    return diff(c, layout=lay), lay


def test_svg_x_adds_the_margin():
    assert g4.svg_x(7.5) == 10.5
    assert g4.svg_x(0.0, margin=2.0) == 2.0


@needs_data
def test_svg_x_matches_the_drawn_heads():
    """Every head x of ``Drawing.heads`` (engine coordinates) + the margin is the centre of a notehead of the SVG."""
    from aitu_backend.sheet.engrave.glyphs import box
    from aitu_backend.sheet.engrave.svg import UNITS

    d, _ = _drawing(IDS[0])
    centres = []
    for name, x, k in re.findall(r'<use[^>]*xlink:href="#(notehead\w*)" transform="translate\(([-0-9.]+),[-0-9.]+\) scale\(([0-9.]+)\)', d.svg):
        b = box(name)
        centres.append(float(x) + (b.left + b.right) * float(k) * UNITS / 2)
    assert centres
    for xs in d.heads.values():
        for x in xs:
            assert min(abs(g4.svg_x(x) - c) for c in centres) < 0.01
    # the SVG is 10 px a staff space wide
    w = float(re.search(r'<svg[^>]*\swidth="([0-9.]+)"', d.svg).group(1))
    assert float(re.search(r'viewBox="0 0 ([0-9.]+)', d.svg).group(1)) * PX_PER_SPACE == pytest.approx(w, abs=0.01)


def test_stack_box_aligns_the_anchor():
    svg = '<svg xmlns="x" width="300" height="200" viewBox="0 0 30 20"></svg>'
    k = g4.stack_box(svg, (480, 240), (5.0, 9.0))  # image 20 x 10 spaces; the drawn column at svg x 12
    assert k["svg"] == [0.0, 12.5, 30.0, 20.0] and k["img"][2:] == [20.0, 10.0]
    assert k["img"][0] + 5.0 == pytest.approx(k["svg"][0] + 12.0)  # the same x on the stage
    assert k["tick"][0] == pytest.approx(12.0) and k["W"] == 30.0 and k["H"] == 32.5
    k = g4.stack_box(svg, (480, 240), (20.0, 1.0))  # the image would stick out on the left: the drawing moves instead
    assert k["img"][0] == 0.0 and k["svg"][0] == pytest.approx(16.0)
    assert k["img"][0] + 20.0 == pytest.approx(k["svg"][0] + 4.0)


@needs_data
def test_anchor_is_the_first_column():
    d, lay = _drawing(IDS[0])
    x_orig, x_draw = g4.anchor(d, lay)
    first = next(c for c in lay["columns"] if c["x"] is not None)
    assert x_orig == pytest.approx(first["x"] / 24.0)
    xs = [x for v in d.heads.values() for x in v]
    assert min(xs) - 1e-6 <= x_draw <= max(xs) + 1e-6
    assert x_draw == pytest.approx(min(xs), abs=1.0)  # a first column: the leftmost heads
    assert g4.anchor(d, {"columns": [{"line": 0, "x": None}]}) is None


@needs_data
def test_options_off_the_page_is_as_before(tmp_path):
    ids_file = tmp_path / "ids.txt"
    ids_file.write_text("\n".join(IDS) + "\n")
    out = tmp_path / "off"
    assert g4.main(["--readings", str(READINGS), "--crops", str(ids_file), "--out", str(out), "--title", "T"]) == 0
    page = (out / "index.html").read_text()
    assert page == g4.PAGE.replace("__TITLE__", "T").replace("__DATA__", (out / "data.json").read_text().strip().replace("</", "<\\/"))
    assert "stage" not in page and "SPACING" not in page
    data = json.loads((out / "data.json").read_text())
    assert "options" not in data
    assert all(set(c) == {"id", "critical", "minor", "svg", "linea", "items", "truth", "read", "note"} for c in data["crops"])


@needs_data
def test_layout_and_original_above(tmp_path):
    ids_file = tmp_path / "ids.txt"
    ids_file.write_text("\n".join(IDS) + "\n")
    out = tmp_path / "on"
    assert g4.main(["--readings", str(READINGS), "--crops", str(ids_file), "--out", str(out), "--title", "T", "--original-above"]) == 0
    data = json.loads((out / "data.json").read_text())
    assert data["options"] == {"layout": True, "original_above": True}
    page = (out / "index.html").read_text()
    assert "function stage(d)" in page and ".stage" in page
    for c in data["crops"]:
        assert c["layout"] is True and c["pos"]["mean"] <= c["pos"]["max"]
        k = c["stack"]
        assert k["W"] >= k["img"][0] + k["img"][2] - 1e-3 and k["W"] >= k["svg"][0] + k["svg"][2] - 1e-3
        # one staff space is as wide in both: image width / 24 px, svg width / 10 px
        d, lay = _drawing(c["id"])
        x_orig, x_draw = g4.anchor(d, lay)
        assert k["img"][0] + x_orig == pytest.approx(k["svg"][0] + g4.svg_x(x_draw), abs=1e-3)
        assert k["tick"][0] == pytest.approx(k["svg"][0] + g4.svg_x(x_draw), abs=1e-3)
        svg_w = float(re.search(r'<svg[^>]*\swidth="([0-9.]+)"', (out / "svg" / f"{c['id']}.svg").read_text()).group(1))
        assert k["svg"][2] == pytest.approx(svg_w / PX_PER_SPACE, abs=1e-3)

    # --layout alone: drawn at the original's x with the numbers, but not stacked
    out2 = tmp_path / "lay"
    assert g4.main(["--readings", str(READINGS), "--crops", str(ids_file), "--out", str(out2), "--title", "T", "--layout"]) == 0
    data2 = json.loads((out2 / "data.json").read_text())
    assert data2["options"] == {"layout": True, "original_above": False}
    assert all(c["stack"] is None and c["pos"] for c in data2["crops"])
    assert (out / "svg" / f"{IDS[0]}.svg").read_text() == (out2 / "svg" / f"{IDS[0]}.svg").read_text()


@needs_data
def test_no_layout_is_said(tmp_path):
    """A reading without boxes: drawn as today, the card says so (``layout`` False, no numbers, no stack), a warning."""
    rd = tmp_path / "rd"
    rd.mkdir()
    (rd / f"{IDS[0]}.ann").write_text((READINGS / f"{IDS[0]}.ann").read_text())
    out = tmp_path / "out"
    d = g4.build(rd, out, "T", None, g4.DEFAULT_TRUTHS, g4.DEFAULT_IMAGES, True, True)
    c = d["crops"][0]
    assert c["layout"] is False and c["pos"] is None and c["stack"] is None and c["svg"] is True
    assert any("no layout" in w for w in d["warnings"])
    off = tmp_path / "off"
    g4.build(rd, off, "T", None)
    assert (out / "svg" / f"{IDS[0]}.svg").read_text() == (off / "svg" / f"{IDS[0]}.svg").read_text()
