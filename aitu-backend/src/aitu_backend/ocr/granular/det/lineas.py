# Copied from aitu-backend/ocr/lab/granular/det/lineas.py by ocr/lab/export_app.py (lab commit f63f284e9400). Do not edit: change the lab and copy again.
"""The two detectors (grupos g234, silencios r3+r5+r6) on FULL líneas of a PDF page: the page drawn once, every línea cut at 24 px per staff space,
both detectors run on all the líneas with one model load, the GPU in the main process and the CPU decode in a pool of at most 4 processes.

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m aitu_backend.ocr.granular.det.lineas --pdf beethoven__sonatas_32 --pages 10,25
    ... --crops crops.txt            # the líneas that hold these pasajes crops (train / dev only: val and test crops are refused)
    ... --serial                     # one línea after the other, no pool, no batch (for the timing)
    ... --device cpu --threads 4     # CPU only (4 torch threads, the decode in the same pool)

Output ``/mnt/ssd2/aimpromptu/ocr/granular/det/lineas/<pdf>__pNNNN__lN.json`` + ``.png`` (the grey línea image the detectors saw):
``{"pdf", "page", "linea", "box_pt", "zoom", "origin": [x0, y0] (the línea's top left in the pixels of the whole page drawn at the same zoom),
"size": [w, h], "render", "grupos", "cabezas", "palos" (the contract of ``README.md`` section 2), "silencios" (section 4), "timing"}`` in pixels of the línea image.

The línea box is ``crop_box(seg, linea, "all", margin=1.0)`` of the Phase 1 segmenter; the image is drawn at ``zoom = 24 / seg.space`` px per point, so a
crop of the same page (also drawn at that zoom) lies at an integer pixel offset inside it (``shift_of``). Python::

    runner = Runner(device="cuda", workers=4)
    lineas, t_draw = cut_page("beethoven__sonatas_32", 10)        # list of Linea (img, box_pt, origin, ...)
    results, t = runner.detect(lineas)                              # one dict per línea (the JSON above), the times of the stages
    runner.close()

Rendering: ``render="page"`` (the default; the page is drawn once and cut) or ``render="clip"`` (each línea drawn by its own clip). MuPDF draws a
scanned page's image differently when it is drawn whole and when it is drawn through a clip (a sub-pixel resampling phase of 3 to 4 grey levels on
average, up to 255 at an edge) and it keeps scaled images in a cache, so a clip drawn after the whole page can equal the slice; ``cut_page`` empties
that cache before every draw so that the result does not depend on what was drawn before.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

OUT = Path("/mnt/ssd2/aimpromptu/ocr/granular/det/lineas")
SP = 24.0
GPU_BYTES = 5 * 1024**3  # what this tool may hold on the shared GPU
SIL_MIN = 0.05
DEFAULT_GRUPOS, DEFAULT_SIL = "g234", "r3,r5,r6"


# ------------------------------------------------------------------------------------------------------------------------------ drawing


@dataclass
class Linea:
    pdf: str
    page: int
    linea: int
    box_pt: tuple  # (x0, y0, x1, y1) PDF points, the crop_box "all" of the segmenter
    origin: tuple  # (x0, y0) pixels of the page drawn at ``zoom``
    zoom: float  # pixels per point
    img: np.ndarray  # grey uint8, 24 px per staff space
    render: str = "page"

    @property
    def name(self) -> str:
        return f"{self.pdf}__p{self.page:04d}__l{self.linea}"

    @property
    def size(self) -> tuple:  # (w, h)
        return (self.img.shape[1], self.img.shape[0])


def line_pixel_box(box_pt, zoom: float, bound) -> tuple:
    """The integer pixel box (x0, y0, x1, y1) of a point box on the grid of the page drawn at ``zoom`` (what MuPDF gives a clip: round outwards), kept inside
    ``bound`` = the pixel box of the whole page."""
    import pymupdf

    ir = (pymupdf.Rect(*box_pt) * pymupdf.Matrix(zoom, zoom)).irect
    return (max(ir[0], bound[0]), max(ir[1], bound[1]), min(ir[2], bound[2]), min(ir[3], bound[3]))


def _grey(pix) -> np.ndarray:
    return np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.stride)[:, : pix.width]


def cut_page(pdf: str, page: int, render: str = "page", space_px: float = SP, only: set | None = None, seg=None):
    """The líneas of page ``page`` (from 1) of a PDF id, drawn at ``space_px`` px per staff space. -> (list of Linea, seconds of the drawing and cutting).
    ``only``: the indexes of the líneas to return (the others are not cut)."""
    import pymupdf

    from aitu_backend.ocr.core.pdfs import pdf_path
    from aitu_backend.ocr.core.segment import crop_box, load_page
    from aitu_backend.ocr.core.segment.render import open_doc

    t0 = time.perf_counter()
    seg = seg or load_page(pdf, page)
    if seg.status != "ok" or not seg.lineas or not seg.space:
        return [], time.perf_counter() - t0
    zoom = space_px / seg.space
    mat = pymupdf.Matrix(zoom, zoom)
    pg = open_doc(str(pdf_path(seg.pdf_id)))[seg.page - 1]
    todo = [ln.index for ln in seg.lineas if only is None or ln.index in only]
    boxes = {i: tuple(crop_box(seg, i, "all", 1.0)) for i in todo}
    out = []
    pymupdf.TOOLS.store_shrink(100)
    if render == "page":
        full = pg.get_pixmap(matrix=mat, colorspace=pymupdf.csGRAY, alpha=False)
        F, bound = _grey(full), tuple(full.irect)
        for i in todo:
            x0, y0, x1, y1 = line_pixel_box(boxes[i], zoom, bound)
            out.append(Linea(pdf, seg.page, i, boxes[i], (x0, y0), zoom, F[y0:y1, x0:x1].copy(), render))
    else:
        for i in todo:
            pymupdf.TOOLS.store_shrink(100)
            pix = pg.get_pixmap(matrix=mat, clip=pymupdf.Rect(*boxes[i]), colorspace=pymupdf.csGRAY, alpha=False)
            out.append(Linea(pdf, seg.page, i, boxes[i], (pix.irect[0], pix.irect[1]), zoom, _grey(pix).copy(), render))
    return out, time.perf_counter() - t0


# ------------------------------------------------------------------------------------------------------------------------------ the CPU pool


def _init_worker():
    import torch

    torch.set_num_threads(1)
    cv2.setNumThreads(1)
    import aitu_backend.ocr.granular.det.grupos.predict  # noqa: F401  (imports and compiles once per worker)
    import aitu_backend.ocr.granular.det.silencios.predict  # noqa: F401


def _decode_grupos(maps, img, staffs=None):
    """``staffs``: optional ``grupos.staffs.Staffs`` of the línea (the five lines of each pentagrama); None: the palos alone decide which líneas gruesas a grupo has."""
    from aitu_backend.ocr.granular.det.grupos import predict as GP

    t = time.perf_counter()
    pred = GP.decode(maps, img, find=True, staffs=staffs)
    return _jsonable(pred), time.perf_counter() - t


def _decode_sil(heat, reg, size, min_score):
    from aitu_backend.ocr.granular.det.silencios import predict as SPD

    t = time.perf_counter()
    return SPD.decode(heat, reg, 0, 0, None, min_score, size=size), time.perf_counter() - t


def _jsonable(o):
    return json.loads(json.dumps(o, default=lambda v: v.tolist() if hasattr(v, "tolist") else float(v)))


class _Done:
    """A finished result with the interface of a future."""

    def __init__(self, v):
        self.v = v

    def result(self):
        return self.v


# ------------------------------------------------------------------------------------------------------------------------------ the runner


class Runner:
    """Both detectors loaded once. ``detect(lineas)`` -> (results, times)."""

    def __init__(self, grupos: str = DEFAULT_GRUPOS, silencios: str = DEFAULT_SIL, device: str = "cuda", threads: int = 4, workers: int = 4,
                 batch: bool = True, sil_min: float = SIL_MIN):
        import torch

        from aitu_backend.ocr.granular.det.grupos import predict as GP
        from aitu_backend.ocr.granular.det.silencios import predict as SPD

        self.torch, self.GP, self.SPD = torch, GP, SPD
        self.device, self.batch, self.sil_min = device, batch, sil_min
        torch.set_num_threads(threads if device == "cpu" else 1)
        cv2.setNumThreads(1)
        if device == "cuda":
            total = torch.cuda.get_device_properties(0).total_memory
            torch.cuda.set_per_process_memory_fraction(min(1.0, GPU_BYTES / total))
        self.gdet = GP.Detector(GP.weights_of(grupos), device)
        self.snet = SPD.load(silencios, device)
        self.amp = device == "cuda"
        self.workers = workers
        self.pool = None
        if workers > 0:
            os.environ.setdefault("OMP_NUM_THREADS", "1")
            os.environ.setdefault("MKL_NUM_THREADS", "1")
            import multiprocessing as mp

            self.pool = ProcessPoolExecutor(max_workers=workers, mp_context=mp.get_context("spawn"), initializer=_init_worker)
            list(self.pool.map(int, ["0"] * workers))  # start them (the imports run in the initializer)

    def close(self):
        if self.pool is not None:
            self.pool.shutdown()
            self.pool = None

    def _sync(self):
        if self.device == "cuda":
            self.torch.cuda.synchronize()

    # --- GPU (or CPU) network passes: one línea, or a batch padded to a common shape
    def raw_grupos(self, imgs: list) -> list:
        """The maps of the grupos network(s) for each image. One image: ``Detector.raw``. Several: one batch padded with white to the common size (a multiple
        of 16); each result is cut to its image."""
        if len(imgs) == 1:
            return [self.gdet.raw(imgs[0])]
        torch, GP = self.torch, self.GP
        H = max(-(-i.shape[0] // 16) * 16 for i in imgs)
        W = max(-(-i.shape[1] // 16) * 16 for i in imgs)
        pad = np.full((len(imgs), H, W), 255, np.uint8)
        for k, i in enumerate(imgs):
            pad[k, : i.shape[0], : i.shape[1]] = i
        x = torch.from_numpy(pad).float().div(255)[:, None].to(self.device)
        acc = None
        with torch.no_grad():
            for net in self.gdet.nets:
                with torch.autocast(self.device, dtype=torch.bfloat16, enabled=self.device == "cuda"):
                    y = net(x)
                o = GP.split(y.float())
                r = {"beam": torch.sigmoid(o["beam"])[:, 0], "palo": torch.sigmoid(o["palo"])[:, 0], "head": torch.sigmoid(o["head"])[:, 0], "head_reg": o["head_reg"],
                     "tip": torch.sigmoid(o["tip"])[:, 0], "tip_reg": o["tip_reg"], "left": torch.softmax(o["left"], 1), "right": torch.softmax(o["right"], 1),
                     "kind": torch.softmax(o["kind"], 1), "link": o["link"], "depth": torch.softmax(o["depth"], 1)}
                acc = r if acc is None else {k: acc[k] + r[k] for k in r}
        n = len(self.gdet.nets)
        out = []
        for k, i in enumerate(imgs):
            cut = (-(-i.shape[0] // GP.STRIDE), -(-i.shape[1] // GP.STRIDE))
            m = {key: (v[k, ..., : cut[0], : cut[1]] / n).cpu().numpy() for key, v in acc.items()}
            m["shape"] = tuple(i.shape)
            out.append(m)
        return out

    def raw_sil(self, imgs: list) -> list:
        """(heat, reg) numpy for each image; images that are big (more than ``max_px``) are not batched: ``None`` (the caller runs ``predict_image``)."""
        SPD = self.SPD
        pads = [SPD.pad32(i) for i in imgs]
        H, W = max(p.shape[0] for p in pads), max(p.shape[1] for p in pads)
        pads = [p if p.shape == (H, W) else np.pad(p, ((0, H - p.shape[0]), (0, W - p.shape[1])), constant_values=255) for p in pads]
        heat, reg = SPD.raw(self.snet, pads, self.device, self.amp)
        return [(heat[k], reg[k]) for k in range(len(imgs))]

    # --- the whole thing
    def submit(self, lineas: list, parallel: bool = True, batch: bool | None = None, max_batch_px: int = 5_000_000) -> dict:
        """The network passes for every línea (GPU) and the decodes sent to the pool (they run while the caller goes on: draw the next page, run its networks).
        ``parallel``: batches on the GPU and the pool; else one línea after the other with the decode in this process (nothing in the pool, no batch).
        -> a job for ``collect``."""
        batch = self.batch if batch is None else batch
        pool = self.pool if parallel else None
        t_gpu = t_dec_serial = 0.0
        t_wall0 = time.perf_counter()
        gfut, sfut = [None] * len(lineas), [None] * len(lineas)
        # batches: lines sorted by area, grouped while the padded batch stays under max_batch_px and wastes at most 25 % of the pixels
        order = sorted(range(len(lineas)), key=lambda k: lineas[k].img.size)
        groups, cur = [], []
        for k in order:
            if batch and parallel:
                cand = cur + [k]
                hh = max(lineas[j].img.shape[0] for j in cand)
                ww = max(lineas[j].img.shape[1] for j in cand)
                if cur and (hh * ww * len(cand) > max_batch_px or hh * ww * len(cand) > 1.25 * sum(lineas[j].img.size for j in cand)):
                    groups.append(cur)
                    cur = [k]
                else:
                    cur = cand
            else:
                groups.append([k])
        if cur:
            groups.append(cur)
        for grp in groups:
            imgs = [lineas[k].img for k in grp]
            t = time.perf_counter()
            maps = self.raw_grupos(imgs)
            self._sync()
            t_gpu += time.perf_counter() - t
            for k, m in zip(grp, maps):
                if pool:
                    gfut[k] = pool.submit(_decode_grupos, m, lineas[k].img)
                else:
                    t = time.perf_counter()
                    gfut[k] = _Done(_decode_grupos(m, lineas[k].img))
                    t_dec_serial += time.perf_counter() - t
            t = time.perf_counter()
            dec0 = t_dec_serial
            big = [k for k in grp if lineas[k].img.size > 6_000_000]
            small = [k for k in grp if k not in big]
            if small:
                for k, (h, r) in zip(small, self.raw_sil([lineas[k].img for k in small])):
                    if pool:
                        sfut[k] = pool.submit(_decode_sil, h, r, lineas[k].img.shape, self.sil_min)
                    else:
                        t2 = time.perf_counter()
                        sfut[k] = _Done(_decode_sil(h, r, lineas[k].img.shape, self.sil_min))
                        t_dec_serial += time.perf_counter() - t2
            for k in big:  # a línea of more than 6 Mpx: the strips of ``predict_image`` (in this process)
                sfut[k] = _Done((self.SPD.predict_image(self.snet, lineas[k].img, self.device, 6_000_000, self.amp, self.sil_min), 0.0))
            self._sync()
            t_gpu += time.perf_counter() - t - (t_dec_serial - dec0)
        return {"lineas": lineas, "gfut": gfut, "sfut": sfut, "pool": bool(pool), "gpu": t_gpu, "dec_serial": t_dec_serial, "t0": t_wall0, "t_submitted": time.perf_counter(),
                "batches": len(groups)}

    def collect(self, job: dict):
        """Wait for the decodes of a ``submit``. -> (list of result dicts in the order of the líneas, times): ``gpu`` seconds of the networks, ``decode_wait`` seconds this call waited
        (serial: the decode seconds), ``decode_cpu`` the sum of the decode seconds of all the workers, ``wall`` seconds from the submit to the end."""
        t = time.perf_counter()
        results, cpu = [], 0.0
        for k, ln in enumerate(job["lineas"]):
            g, tg = job["gfut"][k].result()
            s, ts = job["sfut"][k].result()
            cpu += tg + ts
            results.append({"pdf": ln.pdf, "page": ln.page, "linea": ln.linea, "box_pt": [round(v, 2) for v in ln.box_pt], "zoom": ln.zoom, "origin": list(ln.origin),
                            "size": list(ln.size), "render": ln.render, "grupos": g["grupos"], "cabezas": g["cabezas"], "palos": g["palos"], "silencios": s})
        now = time.perf_counter()
        return results, {"gpu": job["gpu"], "decode_wait": (now - t) if job["pool"] else job["dec_serial"], "decode_cpu": cpu, "wall": now - job["t0"],
                         "batches": job["batches"], "lineas": len(job["lineas"])}

    def detect(self, lineas: list, parallel: bool = True, batch: bool | None = None, max_batch_px: int = 5_000_000):
        """``submit`` then ``collect``: both detectors on every línea. -> (results, times)."""
        return self.collect(self.submit(lineas, parallel, batch, max_batch_px))


# ------------------------------------------------------------------------------------------------------------------------------ alignment with a crop


def shift_of(line_origin, crop_origin) -> tuple:
    """Pixel offset of a crop inside the línea image: crop pixel (x, y) is línea pixel (x + dx, y + dy). Both origins are in the pixels of the same page grid."""
    return (crop_origin[0] - line_origin[0], crop_origin[1] - line_origin[1])


def to_crop(result: dict, shift: tuple, crop_size: tuple, tol: float = 2.0) -> dict:
    """Detections of a línea in the pixels of a crop: shift them by ``-shift`` and drop what lies outside the crop (``crop_size`` = (w, h)).
    A grupo is kept only when its box lies wholly inside the crop (± ``tol`` px): a grupo that crosses the border is ignored, as the measure does for the
    truth. A head or a palo is kept when its centre is inside; a silencio when its centre is inside (its box is clipped to the crop). Scores and every other
    field are kept."""
    dx, dy = shift
    W, H = crop_size

    def mv(b):
        return [round(b[0] - dx, 1), round(b[1] - dy, 1), round(b[2] - dx, 1), round(b[3] - dy, 1)]

    def inside(b):
        cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        return 0 <= cx < W and 0 <= cy < H

    def mv_pt(p):
        return [round(p[0] - dx, 1), round(p[1] - dy, 1)]

    grupos = []
    for g in result["grupos"]:
        box = mv(g["box"])
        if box[0] < -tol or box[1] < -tol or box[2] > W + tol or box[3] > H + tol:
            continue
        g2 = dict(g, box=box)
        g2["members"] = [dict(m, palo=mv(m["palo"]), tip=mv_pt(m["tip"]), heads=[mv(h) for h in m["heads"]]) for m in g["members"]]
        g2["polys"] = [dict(p, points=[mv_pt(q) for q in p["points"]]) for p in g["polys"]]
        grupos.append(g2)
    cab = [dict(c, box=mv(c["box"])) for c in result["cabezas"]]
    cab = [c for c in cab if inside(c["box"])]
    pal = [dict(p, box=mv(p["box"])) for p in result["palos"]]
    pal = [p for p in pal if inside(p["box"])]
    sil = []
    for s in result["silencios"]:
        b = mv(s["box"])
        if not inside(b):
            continue
        b = [max(0.0, b[0]), max(0.0, b[1]), min(float(W), b[2]), min(float(H), b[3])]
        s2 = dict(s, box=[round(v, 1) for v in b])
        if s.get("puntillo"):
            s2["puntillo"] = mv(s["puntillo"])
        sil.append(s2)
    return {"grupos": grupos, "cabezas": cab, "palos": pal, "silencios": sil}


# ------------------------------------------------------------------------------------------------------------------------------ files and the command line


def save(results: list, lineas: list, out: Path, timing: dict | None = None) -> None:
    out.mkdir(parents=True, exist_ok=True)
    for r, ln in zip(results, lineas):
        d = dict(r)
        if timing:
            d["timing"] = timing
        (out / f"{ln.name}.json").write_text(json.dumps(d))
        cv2.imwrite(str(out / f"{ln.name}.png"), ln.img)


def lines_of_crops(crop_ids: list[str]) -> dict:
    """{(pdf, page): set of línea indexes} of the crops of ``crops.jsonl`` (train and dev only)."""
    from aitu_backend.ocr.granular.det.measure_grupos_crops import check_crops

    check_crops(crop_ids)
    rows = {json.loads(x)["id"]: json.loads(x) for x in open(Path(__file__).resolve().parents[3] / "dataset" / "samples" / "crops.jsonl")}
    out: dict = {}
    for c in crop_ids:
        r = rows[c]
        out.setdefault((r["pdf"], r["page"]), set()).add(r["linea"])
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--pdf")
    ap.add_argument("--pages", default="", help="comma separated page numbers (from 1)")
    ap.add_argument("--crops", default="", help="a file with crop ids: their líneas (pasajes train / dev only)")
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--device", default="cuda")
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--serial", action="store_true", help="one línea after the other, no pool")
    ap.add_argument("--render", default="page", choices=("page", "clip"))
    ap.add_argument("--grupos", default=DEFAULT_GRUPOS)
    ap.add_argument("--silencios", default=DEFAULT_SIL)
    a = ap.parse_args(argv)
    jobs: list = []
    if a.crops:
        ids = [x.strip() for x in open(a.crops) if x.strip() and not x.startswith("#")]
        jobs = [(p, pg, ls) for (p, pg), ls in sorted(lines_of_crops(ids).items())]
    elif a.pdf and a.pages:
        jobs = [(a.pdf, int(p), None) for p in a.pages.split(",")]
    else:
        ap.error("give --pdf and --pages, or --crops")
    runner = Runner(a.grupos, a.silencios, a.device, a.threads, 0 if a.serial else a.workers)
    t0 = time.perf_counter()
    n = 0
    for pdf, page, only in jobs:
        lineas, t_draw = cut_page(pdf, page, a.render, only=only)
        if not lineas:
            print(f"{pdf} p{page}: no líneas", file=sys.stderr)
            continue
        res, t = runner.detect(lineas, parallel=not a.serial)
        t["draw"] = t_draw
        save(res, lineas, Path(a.out), t)
        n += len(lineas)
        print(f"{pdf} p{page}: {len(lineas)} líneas  draw {t_draw:.2f}s  gpu {t['gpu']:.2f}s  decode wait {t['decode_wait']:.2f}s  wall {t['wall'] + t_draw:.2f}s")
    runner.close()
    print(f"{n} líneas in {time.perf_counter() - t0:.1f}s -> {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
