"""Caches the output of the Grupos detector (``g234``) on the image and on the enlarged image (x1.35, moved back to the original pixels) of crops / tiles: the slow part of every run.

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m lab.granular.det.adornos.cache_g --crops-of val|train [--tiles val] [--gr-run g234] [--only-pdfs a,b]"""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path
import cv2, torch
from . import common as C, known as K
from ..figuras import predict as FP


def cache_dir(gr_run: str, scale: float) -> Path:
    return C.OUT / "gcache" / f"{gr_run}-x{scale}"


def main(argv=None):
    ap = argparse.ArgumentParser(); ap.add_argument("--crops-of", default=""); ap.add_argument("--tiles", default=""); ap.add_argument("--gr-run", default="g234"); ap.add_argument("--only-pdfs", default="")
    ap.add_argument("--scale", type=float, default=C.SCALE); ap.add_argument("--threads", type=int, default=3); ap.add_argument("--device", default="cuda"); ap.add_argument("--read-test-once", action="store_true"); ap.add_argument("--with-adornos", action="store_true", help="only the crops that have a nota de adorno or an sm unit in the truth")
    a = ap.parse_args(argv)
    if "test" in (a.crops_of, a.tiles) and not a.read_test_once: print("refused: granular test is read once, by the orchestrator", file=sys.stderr); return 2
    from ..grupos import predict as GP
    torch.set_num_threads(a.threads); cv2.setNumThreads(1); C.cap_gpu()
    gr = GP.Detector(GP.weights_of(a.gr_run), a.device); only = tuple(x for x in a.only_pdfs.split(",") if x)
    items = []
    if a.crops_of: items += [(c, "crop") for c in K.crops_of(a.crops_of) if not only or c.split("__p0")[0] in only]
    if a.with_adornos: items = [(c, s) for c, s in items if K.scene(c) and any(u["kind"] in ("adorno", "small") for u in K.scene(c)["units"])]
    if a.tiles: items += [(s["id"], s) for s in K.tile_samples(a.tiles) if not only or s["crop"].split("__p0")[0] in only]
    for scale in (1.0, a.scale):
        d = cache_dir(a.gr_run, scale); d.mkdir(parents=True, exist_ok=True)
        for name, src in items:
            f = d / f"{name.replace('/', '_')}.json"
            if f.is_file(): continue
            im, st, gst = C.inputs_of_crop(name) if src == "crop" else C.inputs_of_tile(src)
            if scale != 1.0:
                im2 = C.enlarge(im, scale); st2 = C.scale_staffs(st, scale, im2.shape[1]); G = C.scale_G(gr.predict(im2, staffs=FP.to_grupos_staffs(st2)), 1.0 / scale)
            else: G = gr.predict(im, staffs=gst)
            f.write_text(json.dumps(G)); torch.cuda.empty_cache()
        print("done", scale, len(items), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
