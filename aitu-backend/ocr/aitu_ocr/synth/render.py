"""MEI -> SVG (Verovio, a font and a look) -> a grey image at a given px per staff space, cut like a real crop.

Verovio is a tool of the lab only (LGPL-3.0): `uv run --with verovio==6.4.1`, never a dependency of the backend.

* `svg(mei, font, look)`: Verovio's SVG of one system (no page breaks).
* `patch(svg)`: the SVG that pymupdf draws (the nested `<svg>` becomes `<g transform="scale(0.1)">`, `currentColor` ->
  black, a stroke on paths, polygons, polylines and ellipses, the hidden placeholder removed).
* `raster(svg, zoom, clip)`: the grey image (uint8, white 255) of a part of the page.
* `Look`: the thicknesses (Verovio MEI units = half a staff space; the beam in staff spaces) and the spacing (Verovio's
  option where it has one; the beam thickness is set on
  the SVG polygons by `labels.set_beam_thickness`).

The crop (`crop_box` in `aitu_ocr.synth.make`): x from the left bar line of the first compás (the system line at the start of
a línea) to the right bar line of the last one, y the ink of the system, all grown by `margin` staff spaces (1, as
`aitu_ocr.segment.crop`).
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass

import numpy as np

FONTS = ("Leipzig", "Bravura", "Leland", "Gootville", "Petaluma")
UNITS_PER_SPACE = 180.0  # Verovio's SVG units per staff space with the default `unit` 9
PX_PER_UNIT = 0.1  # the outer SVG is a tenth of the definition-scale units


@dataclass
class Look:
    """How the print looks. Ranges measured on real crops: `lab/synth/looks.json` (`renderer`).

    Units. `staff_line`, `stem`, `ledger`, `bar` and `ledger_extension` are Verovio's own options, in MEI units (measured;
    `thick_bar` is Verovio's too, its unit not measured), and one MEI unit is HALF a staff space: `staff_line=0.15` draws a line 0.075 staff spaces thick (measured: 13 of
    the SVG's 180 units per staff space). Each is clipped to Verovio's range (below), so Verovio caps a staff line at 0.3
    (0.15 staff spaces), a stem at 0.5 (0.25), a ledger line at 0.5, a bar line at 0.8 and a thick bar line at 2. `beam` is in
    staff spaces (set on the polygons). `beam_max_slope` is degrees; the spacings and `grace_factor` are Verovio's factors.
    Verovio has no option for the distance between the líneas gruesas of a grupo nor for the size of a head: they are the
    font's and Verovio's, and cannot be changed here (the image is not post-processed).
    """

    staff_line: float = 0.15  # Verovio 0.1 .. 0.3
    stem: float = 0.15  # Verovio 0.1 .. 0.5
    beam: float = 0.5  # thickness of a línea gruesa (Verovio draws 0.5; set on the polygons)
    ledger: float = 0.2  # Verovio 0.1 .. 0.5
    bar: float = 0.25  # Verovio 0.1 .. 0.8
    thick_bar: float = 0.8  # Verovio 0.5 .. 2 (its thickBarlineThickness)
    beam_max_slope: int = 10  # Verovio 0 .. 20 (degrees)
    spacing_linear: float = 0.25  # Verovio 0 .. 1
    spacing_non_linear: float = 0.6  # Verovio 0 .. 1
    grace_factor: float = 0.75  # Verovio 0.5 .. 1: size of grace and cue notes
    ledger_extension: float = 0.54  # Verovio 0.2 .. 1

    def options(self) -> dict:
        return {
            "staffLineWidth": _clip(self.staff_line, 0.1, 0.3),
            "stemWidth": _clip(self.stem, 0.1, 0.5),
            "ledgerLineThickness": _clip(self.ledger, 0.1, 0.5),
            "ledgerLineExtension": _clip(self.ledger_extension, 0.2, 1.0),
            "barLineWidth": _clip(self.bar, 0.1, 0.8),
            "thickBarlineThickness": _clip(self.thick_bar, 0.5, 2.0),
            "beamMaxSlope": int(_clip(self.beam_max_slope, 0, 20)),
            "spacingLinear": _clip(self.spacing_linear, 0.0, 1.0),
            "spacingNonLinear": _clip(self.spacing_non_linear, 0.0, 1.0),
            "graceFactor": _clip(self.grace_factor, 0.5, 1.0),
        }

    def to_dict(self) -> dict:
        return asdict(self)


def _clip(v, lo, hi):
    return max(lo, min(hi, v))


_TOOLKIT = None


def toolkit():
    global _TOOLKIT
    if _TOOLKIT is None:
        import verovio

        try:
            verovio.enableLog(verovio.LOG_OFF)
        except Exception:  # an older binding
            pass
        _TOOLKIT = verovio.toolkit()
    return _TOOLKIT


def resource_path() -> str:
    return toolkit().getResourcePath()


def svg(mei: str, font: str = "Leipzig", look: Look | None = None) -> str:
    """Verovio's SVG of `mei` drawn as one system."""
    if font not in FONTS:
        raise ValueError(f"font is one of {FONTS}, not {font!r}")
    look = look or Look()
    tk = toolkit()
    tk.resetOptions()
    tk.setOptions({
        "breaks": "none",
        "pageWidth": 100000,
        "adjustPageWidth": True,
        "adjustPageHeight": True,
        "header": "none",
        "footer": "none",
        "scale": 100,
        "unit": 9,
        "mnumInterval": 0,
        "font": font,
        "fontFallback": "Leipzig",
        "svgBoundingBoxes": False,
        "pageMarginLeft": 500,
        "pageMarginRight": 500,
        "pageMarginTop": 500,
        "pageMarginBottom": 500,
        **look.options(),
    })
    if not tk.loadData(mei):
        raise RuntimeError("Verovio could not load the MEI")
    return tk.renderToSVG(1)


_NESTED = re.compile(r'<svg class="definition-scale"[^>]*>')


def patch(text: str) -> str:
    """The SVG that pymupdf draws like a browser."""
    s = _NESTED.sub('<g transform="scale(0.1)">', text, count=1)
    i = s.rfind("</svg>")
    j = s.rfind("</svg>", 0, i)
    if j >= 0:
        s = s[:j] + "</g>" + s[j + len("</svg>"):]
    s = re.sub(r"<style[^>]*>.*?</style>", "", s, flags=re.DOTALL)
    s = re.sub(r'<g [^>]*class="[^"]*placeholder[^"]*"[^>]*>.*?</g>', "", s, flags=re.DOTALL)
    s = s.replace("currentColor", "#000")
    s = s.replace("<path ", '<path stroke="#000" ').replace("<polygon ", '<polygon stroke="#000" ')
    s = s.replace("<ellipse ", '<ellipse stroke="#000" ')
    s = s.replace("<polyline ", '<polyline stroke="#000" ')  # tuplet brackets
    return s


def page_size(text: str) -> tuple[float, float]:
    m = re.search(r'<svg[^>]*?width="([\d.]+)px" height="([\d.]+)px"', text)
    return float(m.group(1)), float(m.group(2))


def raster(patched: str, zoom: float, clip: tuple[int, int, int, int] | None = None) -> np.ndarray:
    """The grey image (uint8, white 255) of the patched SVG at `zoom` image px per SVG px; `clip` in image px
    (x0, y0, x1, y1), integers: the result is exactly that window."""
    import pymupdf

    doc = pymupdf.open(stream=patched.encode("utf-8"), filetype="svg")
    page = doc[0]
    mat = pymupdf.Matrix(zoom, zoom)
    if clip is None:
        pix = page.get_pixmap(matrix=mat, colorspace=pymupdf.csGRAY, alpha=False)
        return np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.stride)[:, : pix.width].copy()
    x0, y0, x1, y1 = clip
    w, h = x1 - x0, y1 - y0
    out = np.full((h, w), 255, dtype=np.uint8)
    rect = pymupdf.Rect(x0 / zoom, y0 / zoom, x1 / zoom, y1 / zoom) & page.rect
    if rect.is_empty:
        return out
    pix = page.get_pixmap(matrix=mat, clip=rect, colorspace=pymupdf.csGRAY, alpha=False)
    img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.stride)[:, : pix.width]
    ox, oy = pix.x - x0, pix.y - y0
    sy0, sx0 = max(0, -oy), max(0, -ox)
    dy0, dx0 = max(0, oy), max(0, ox)
    hh = min(img.shape[0] - sy0, h - dy0)
    ww = min(img.shape[1] - sx0, w - dx0)
    if hh > 0 and ww > 0:
        out[dy0:dy0 + hh, dx0:dx0 + ww] = img[sy0:sy0 + hh, sx0:sx0 + ww]
    return out
