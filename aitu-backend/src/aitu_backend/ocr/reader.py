"""The PDF reader of the app: pages of a PDF -> one annotation per línea -> the piece (implementation 08, Phase 5).

    reader = Reader(device="cuda")                  # the detectors loaded once (about 150 MB of weights)
    lineas = reader.page("/path/piece.pdf", 3)      # [Linea(page, linea, ann, error, seconds)], in reading order
    result = piece(lineas_of_every_page)            # the second pass: Result(sheet, f1_text, sounding, pmn, problems)

A page goes through the segmenter of Phase 1 (líneas, pentagramas, compases); each línea through the scene-9 chain of
Phase 3B (``granular.scene9.linea``: the detectors, the post hoc steps of 3B.4, the reader with its switches); the
annotations of all the líneas of all the pages, in order, through the second pass (``core.second_pass``), which
carries the clefs, the armadura and the open grupos from línea to línea and gives the notes that sound and the printed
sheet. A línea that fails is left out with its error (the others are still read); a page with no music gives no línea.

``granular/`` and ``core/`` are copies of the lab (``ocr/lab/export_app.py``); this file and ``weights.py`` are the app's.
"""

from __future__ import annotations

import time
import traceback
from dataclasses import dataclass, field

__all__ = ["Linea", "Reader", "piece"]


@dataclass
class Linea:
    page: int
    linea: int  # from 1, as the segmenter numbers them on the page
    ann: str | None  # the annotation (format of implementation 08), None when the línea failed
    error: str | None = None
    seconds: float = 0.0
    info: dict = field(default_factory=dict)  # what the post hoc steps changed (counts)


class Reader:
    """The detectors of the scene on ``device`` (``cuda`` or ``cpu``), loaded once; ``threads`` torch threads on the CPU."""

    def __init__(self, device: str = "cpu", threads: int = 4):
        from aitu_backend.ocr.granular.scene9 import linea as L  # noqa: PLC0415 - torch, OpenCV, pymupdf

        self.device = device
        self._L = L
        self.chain = L.Chain(device=device, threads=threads)

    def page(self, path: str, page: int) -> list[Linea]:
        """The líneas of page ``page`` (from 1) of the PDF at ``path``."""
        from aitu_backend.ocr.core.annotation import write  # noqa: PLC0415
        from aitu_backend.ocr.core.segment import segment_page  # noqa: PLC0415

        L = self._L
        seg = segment_page(str(path), page)
        out = []
        for ln in L.cut_lineas(str(path), page, seg):
            t0 = time.perf_counter()
            try:
                scene, info = self.chain.scene(ln, seg)
                ann, _ = L.read_linea(scene)
                out.append(Linea(page, ln.linea, write(ann), None, round(time.perf_counter() - t0, 2), info))
            except Exception:  # noqa: BLE001 - one línea that fails never stops the piece
                out.append(Linea(page, ln.linea, None, traceback.format_exc(limit=6), round(time.perf_counter() - t0, 2)))
        return out


def piece(lineas: list[Linea], quarter_ms: float = 500.0):
    """The second pass over the annotations of ``lineas`` (in reading order; failed líneas left out) -> ``Result``."""
    from aitu_backend.ocr.core.second_pass import second_pass  # noqa: PLC0415

    return second_pass([ln.ann for ln in lineas if ln.ann is not None], quarter_ms=quarter_ms)
