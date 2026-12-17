# Copied from aitu-backend/ocr/lab/granular/det/puntillos/fonts.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""Numbers drawn with fonts (serif italics for the numbers of tuplets, upright serifs and sans for fingering digits): the real glyphs of the train pages are few (138 numbers, 56 fingering digits) and a network
trained on them alone learns their shapes, not the numeral (p1: the numbers of unseen PDFs were missed). The fonts are copied to /mnt/ssd2/aimpromptu/ocr/models/det/puntillos/fonts (own use, no pretrained weight).

``font_glyph(text, R, italic=True, height_sp=(1.05, 1.6))`` -> {"img", "ink", "bg"} (24 px per staff space; the glyph dict ``data.warp_glyph`` takes)."""
from __future__ import annotations
from aitu_backend.ocr.weights import det as _weights  # noqa: E402
import random
from pathlib import Path
import cv2, numpy as np
from PIL import Image, ImageDraw, ImageFont

FONTS = _weights("puntillos/fonts")
ITALIC = ["C059-Italic", "NimbusRoman-Italic", "NimbusRoman-BoldItalic", "P052-Italic", "P052-BoldItalic", "URWBookman-LightItalic", "URWBookman-DemiItalic", "Z003-MediumItalic", "STIXGeneralItalic", "STIXGeneralBolIta",
          "cmmi10", "DejaVuSerif-Italic", "DejaVuSerif-BoldItalic", "LiberationSerif-Italic", "LiberationSerif-BoldItalic"]
UPRIGHT = ["C059-Roman", "NimbusRoman-Regular", "P052-Roman", "STIXGeneral", "cmr10", "LiberationSerif-Regular", "NimbusSans-Regular", "NimbusSans-Italic", "NimbusRoman-Italic", "P052-Italic", "C059-Italic"]
_cache: dict = {}


def _path(name):
    for ext in (".otf", ".ttf"):
        p = FONTS / (name + ext)
        if p.is_file(): return p
    return None


def _font(name, size):
    k = (name, size)
    if k not in _cache:
        p = _path(name); _cache[k] = ImageFont.truetype(str(p), size) if p else None
    return _cache[k]


def font_glyph(text: str, R: random.Random, italic: bool = True, height_sp=(1.05, 1.6), sp: float = 24.0):
    names = [n for n in (ITALIC if italic else UPRIGHT) if _path(n)]
    for _ in range(6):
        name = R.choice(names); hd = R.uniform(*height_sp) * sp; size = int(max(10, hd / 0.70))
        f = _font(name, size)
        if f is None: continue
        W, H = int(size * 0.9 * len(text) + 20), int(size * 1.6 + 20)
        im = Image.new("L", (W, H), 0); d = ImageDraw.Draw(im)
        d.text((10, 6), text, font=f, fill=255, stroke_width=R.choice([0, 0, 1]) if size >= 24 else 0)
        a = np.asarray(im).astype(np.float32) / 255.0
        ys, xs = np.nonzero(a > 0.3)
        if len(ys) < 20: continue
        a = a[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
        # the stroke weight, a slight shear and rotation, a blur: a printed numeral is never the font's
        k = R.choice([0, 0, 1, 1, 2])
        if k: a = cv2.dilate(a, np.ones((k, k), np.uint8)) if R.random() < 0.5 else cv2.erode(a, np.ones((k, k), np.uint8))
        h, w = a.shape; sh = R.gauss(0, 0.06); ang = R.gauss(0, 2.5); sx, sy = R.uniform(0.9, 1.1), R.uniform(0.92, 1.08)
        M = cv2.getRotationMatrix2D((w / 2, h / 2), ang, 1.0); M[0, 1] += sh; M[0, 0] *= sx; M[1, 1] *= sy
        pad = 6; a = cv2.warpAffine(np.pad(a, pad), M, (w + 2 * pad, h + 2 * pad), flags=cv2.INTER_LINEAR)
        if R.random() < 0.4: a = cv2.GaussianBlur(a, (0, 0), R.uniform(0.5, 1.1))
        ink = a > R.uniform(0.35, 0.6); ys, xs = np.nonzero(ink)
        if len(ys) < 20: continue
        y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
        dark = R.uniform(5, 50); img = (255 - (255 - dark) * np.clip(a * R.uniform(1.0, 1.4), 0, 1)).astype(np.uint8)
        pad2 = 2; img = np.pad(img[y0:y1, x0:x1], pad2, constant_values=255); ink = np.pad(ink[y0:y1, x0:x1], pad2)
        return {"img": img, "ink": ink, "bg": 255}
    return None


if __name__ == "__main__":
    R = random.Random(1); cells = []
    for t in ["3", "5", "6", "7", "10", "11", "12", "9", "17", "23", "2", "4"]:
        g = font_glyph(t, R); cells.append(cv2.copyMakeBorder(g["img"], 4, 4, 4, 4, cv2.BORDER_CONSTANT, value=200))
    for t in ["1", "2", "3", "4", "5"]:
        g = font_glyph(t, R, italic=False, height_sp=(0.7, 1.05)); cells.append(cv2.copyMakeBorder(g["img"], 4, 4, 4, 4, cv2.BORDER_CONSTANT, value=200))
    h = max(c.shape[0] for c in cells); row = np.hstack([cv2.copyMakeBorder(c, 0, h - c.shape[0], 0, 6, cv2.BORDER_CONSTANT, value=255) for c in cells])
    cv2.imwrite(str(_weights("puntillos/fonts-sample.png")), row)
