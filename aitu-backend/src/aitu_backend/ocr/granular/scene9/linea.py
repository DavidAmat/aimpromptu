# Copied from aitu-backend/ocr/lab/granular/scene9/linea.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""scene-9 on a whole línea of any PDF page (Phase 5, task 5.2): the reader Phase 3B gave the app, as one call.

The chain, in the order the scene roots of 3B.4 were built (``08-implementation-phase-3B.4.md`` section 9.3):

    segmenter (Phase 1)  -> the línea drawn at 24 px a staff space (``det.lineas`` logic, from a PDF path)
    scene                ``scene.Scene.read_cut`` (scene-5: scene-4 + the ledger rule)
    pentagramas          ``fix.pentagramas.staffs.complete``; a línea with an added or extended staff is read again with the new staffs (3B.4.1)
    scene-6              ``scene6.chain.apply`` (grupos, zoom, adornos, parity)
    scene-7              ``scene7.chain.apply`` (subgrupos, adornozoom, heads, ornament)
    scene-8              ``scene8.chain.apply`` (frame, figuras, signs)
    scene-9              ``fix.small.chain.step`` (size, chords, place, signs, heads)
    reader               ``reader.read.read`` with the switches of 3B.4.13 (``fix.signs.chain.FLAGS``) and ``COLUMNS_STEM`` (3B.4.17)

Between two stages the scene goes through JSON (``json.loads(json.dumps(...))``), as the stored scene roots did.

    cd aitu-backend && OMP_NUM_THREADS=4 PYTHONPATH=ocr:src CUDA_VISIBLE_DEVICES= taskset -c 16-21 .venv/bin/python -m aitu_backend.ocr.granular.scene9.linea check --set gval --limit 3
    ... page <pdf path> <page> [--out DIR]          # every línea of one page: <out>/<línea>.ann (+ .scene.json)

``check`` builds the scene-9 scenes of the first líneas of a set from the PDF (stored segments) and compares them with
``round4/scene9/<set>/final/scenes`` (the scene JSON, ``timing`` left out) and the crop readings with ``.../reader`` (the ``.ann`` text).
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
import time
from pathlib import Path

S9 = Path("/mnt/ssd2/aimpromptu/ocr/granular/round4/scene9")
SPLIT = {"gval": "val", "gtrain": "train", "pdev": "pdev"}


def _j(x):
    return json.loads(json.dumps(x))


def set_reader_flags() -> None:
    """the reader switches of scene-9: 3B.4.13's (``fix.signs.chain.FLAGS``) and ``COLUMNS_STEM``"""
    from ..fix.signs import chain as signs
    from ..reader import read as R

    signs.set_reader_flags(True)
    R.COLUMNS_STEM = True


class Chain:
    """the detectors loaded once; ``scene(ln, seg)`` -> the scene-9 scene of a línea"""

    def __init__(self, device: str = "cpu", threads: int = 4):
        from ..scene import Scene

        self.sc = Scene(device=device, threads=threads)
        from ..scene6 import chain as c6
        from ..scene7 import chain as c7

        c6.configure(device=device)
        c7.configure(device=device)
        set_reader_flags()
        self.timing: dict = {}

    def _t(self, name, t0):
        self.timing[name] = self.timing.get(name, 0.0) + time.perf_counter() - t0

    def scene(self, ln, seg) -> tuple[dict, dict]:
        """-> (scene-9 scene, info per stage)"""
        from ..fix.pentagramas import detect as PD
        from ..fix.pentagramas import staffs as PS
        from ..fix.small import chain as c9
        from ..scene6 import chain as c6
        from ..scene7 import chain as c7
        from ..scene8 import chain as c8

        img = ln.img
        info: dict = {}
        self.sc.hold_maps(True)  # the Grupos maps of the first read stay for the staff re-read (``scene.reuse``); dropped below, whatever happens
        try:
            t0 = time.perf_counter()
            s = _j(self.sc.read_cut(ln, seg))
            self._t("scene", t0)
            t0 = time.perf_counter()
            staffs, meta = PS.staffs_from_scene(s)
            ns, nm, rep = PS.complete(img, staffs, meta, found=PD.find_all(img))
            if rep["added"] or rep["extended"]:
                s = _j(self.sc.read(img, ns, s["bars"], s["compases"], s["image"], nm))
                info["pentagramas"] = {"added": len(rep["added"]), "extended": len(rep["extended"])}
            self._t("pentagramas", t0)
        finally:
            self.sc.hold_maps(False)
        for name, fn in (("scene6", c6.apply), ("scene7", c7.apply), ("scene8", c8.apply), ("scene9", c9.step)):
            t0 = time.perf_counter()
            s, i = fn(copy.deepcopy(s), img)
            s = _j(s)
            if i:
                info[name] = i
            self._t(name, t0)
        return s, info


def linea_bounds(scene: dict) -> tuple[float, float]:
    """(lo, hi) of the whole línea: the first and the last bar (the image's edges when the segmenter gave no compás)"""
    cs = scene.get("compases") or []
    if cs:
        return min(float(c["x0"]) for c in cs), max(float(c["x1"]) for c in cs)
    w = float(scene["image"]["size"][0])
    return 0.0, w


def read_linea(scene: dict, ctx: str | None = None):
    """-> (Annotation, boxes) of the whole línea; ``ctx`` default: the línea's own (``reader.read.ctx_of`` at its first bar)"""
    from ..reader import read as R

    lo, hi = linea_bounds(scene)
    return R.read(scene, ctx or R.ctx_of(scene, lo), lo, hi)


# ------------------------------------------------------------------------------------------------------------------------------ PDF paths


def cut_lineas(path: str, page: int, seg, space_px: float = 24.0):
    """the líneas of page ``page`` (from 1) of the PDF at ``path``, as ``det.lineas.cut_page`` draws them (render "page")"""
    import pymupdf

    from aitu_backend.ocr.core.segment import crop_box
    from aitu_backend.ocr.core.segment.render import open_doc

    from ..det import lineas as L

    if seg.status != "ok" or not seg.lineas or not seg.space:
        return []
    zoom = space_px / seg.space
    pg = open_doc(str(path))[seg.page - 1]
    pymupdf.TOOLS.store_shrink(100)
    full = pg.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), colorspace=pymupdf.csGRAY, alpha=False)
    F, bound = L._grey(full), tuple(full.irect)
    out = []
    for ln in seg.lineas:
        box = tuple(crop_box(seg, ln.index, "all", 1.0))
        x0, y0, x1, y1 = L.line_pixel_box(box, zoom, bound)
        out.append(L.Linea(seg.pdf_id, seg.page, ln.index, box, (x0, y0), zoom, F[y0:y1, x0:x1].copy(), "page"))
    return out


# ------------------------------------------------------------------------------------------------------------------------------ commands


def _strip(s: dict) -> dict:
    s = dict(s)
    s.pop("timing", None)
    p = dict(s.get("params") or {})
    p.pop("device", None)
    s["params"] = p
    return s


def _diff(a, b, path="", out=None, most=8):
    out = [] if out is None else out
    if len(out) >= most:
        return out
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b), key=str):
            if k not in a or k not in b:
                out.append(f"{path}.{k}: only in {'new' if k in a else 'stored'}")
            else:
                _diff(a[k], b[k], f"{path}.{k}", out, most)
    elif isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            out.append(f"{path}: {len(a)} items, stored {len(b)}")
        for i, (x, y) in enumerate(zip(a, b)):
            _diff(x, y, f"{path}[{i}]", out, most)
    elif a != b:
        out.append(f"{path}: {str(a)[:60]} != {str(b)[:60]}")
    return out


def check(set_name: str, limit: int, device: str, only: list[str] | None = None) -> int:
    from aitu_backend.ocr.core.annotation import write
    from aitu_backend.ocr.core.pdfs import pdf_path
    from aitu_backend.ocr.core.segment import load_page

    from ..reader import perfect as P
    from ..reader import read as R

    sp = SPLIT[set_name]
    root = S9 / set_name / "final"
    idx = json.loads((root / "scenes" / f"index-{sp}.json").read_text())
    names = only or idx["lineas"][:limit]
    crops_of: dict = {}
    for c, v in idx["crops"].items():
        crops_of.setdefault(v["linea"], []).append((c, v))
    ch = Chain(device=device)
    same_sc = same_ann = n_ann = 0
    t_all = time.perf_counter()
    for name in names:
        stored = json.loads((root / "scenes" / f"lineas-{sp}" / f"{name}.json").read_text())
        im = stored["image"]
        seg = load_page(im["pdf"], im["page"])
        ln = next(x for x in cut_lineas(str(pdf_path(im["pdf"])), im["page"], seg) if x.linea == im["linea"])
        t0 = time.perf_counter()
        s9, info = ch.scene(ln, seg)
        dt = time.perf_counter() - t0
        d = _diff(_strip(s9), _strip(stored))
        same_sc += not d
        line = [f"{name}: {dt:.1f} s, scene {'same' if not d else 'DIFFERS'} {s9.get('timing')}"]
        for c, v in crops_of.get(name, []):
            ctx = P._crops()[c]["ctx"]
            lo, hi = R.crop_bounds(s9, v["box"])
            text = write(R.read(s9, ctx, lo, hi)[0])
            want = (root / "reader" / f"{c}.ann").read_text()
            n_ann += 1
            same_ann += text == want
            line.append(f"{c.split('__')[-1]} {'same' if text == want else 'DIFFERS'}")
        print(", ".join(line), flush=True)
        for x in d:
            print("   ", x)
    print(f"scenes same {same_sc} of {len(names)}; crop readings same {same_ann} of {n_ann}; {time.perf_counter() - t_all:.0f} s; per stage "
          + ", ".join(f"{k} {v:.1f} s" for k, v in ch.timing.items()))
    return 0 if same_sc == len(names) and same_ann == n_ann else 1


def page(path: str, page_no: int, out: Path, device: str) -> int:
    from aitu_backend.ocr.core.annotation import write
    from aitu_backend.ocr.core.segment import segment_page

    t0 = time.perf_counter()
    seg = segment_page(path, page_no)
    ch = Chain(device=device)
    out.mkdir(parents=True, exist_ok=True)
    for ln in cut_lineas(path, page_no, seg):
        s9, info = ch.scene(ln, seg)
        ann, boxes = read_linea(s9)
        (out / f"{ln.name}.ann").write_text(write(ann))
        (out / f"{ln.name}.scene.json").write_text(json.dumps(s9))
        print(ln.name, info, flush=True)
    print(f"{time.perf_counter() - t0:.1f} s; " + ", ".join(f"{k} {v:.1f} s" for k, v in ch.timing.items()))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("--set", default="gval", choices=list(SPLIT), dest="set_name")
    c.add_argument("--limit", type=int, default=3)
    c.add_argument("--only", default="")
    c.add_argument("--device", default="cpu")
    p = sub.add_parser("page")
    p.add_argument("path")
    p.add_argument("page", type=int)
    p.add_argument("--out", default="/tmp/claude-1000/s/317623100536/scratchpad/page")
    p.add_argument("--device", default="cpu")
    a = ap.parse_args(argv)
    if a.cmd == "check":
        return check(a.set_name, a.limit, a.device, a.only.split(",") if a.only else None)
    return page(a.path, a.page, Path(a.out), a.device)


if __name__ == "__main__":
    sys.exit(main())
