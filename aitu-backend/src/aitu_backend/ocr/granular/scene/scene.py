# Copied from aitu-backend/ocr/lab/granular/scene/scene.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""``Scene``: every finished detector of ``lab/granular/det/`` loaded once, one pass over a whole línea, the outputs put together in ONE JSON (``README.md``).

    sc = Scene(device="cuda", threads=3)
    scene = sc.read(img, staffs, bars=None, compases=None, image_meta=None)     # img: grey uint8 línea at 24 px / space; staffs: list of det.claves.rules.Staff (the segmenter's)
    scene, linea = sc.read_linea(pdf, page, linea)                               # draws the línea, takes its staffs, compases and bars from the Phase 1 segmenter

The detectors run in this order and pass what they computed on: Grupos (G0) -> Silencios -> Claves (-> the armaduras Alteraciones needs) -> Octavas -> Alteraciones -> Figuras (G0) -> Puntillos (context from G0, Silencios,
Octavas) -> Notas de adorno (G0, the alteraciones, the figuras of the same call) -> Otros (G0). Timing per detector is in ``scene["timing"]``.

Speed (the output is the same; ``README.md`` of the task 3B.3.1.3, ``run.py --workers N``): the Grupos network reads the image enlarged by 1.35 ONCE (``"grupos_big"``): its decode is the enlarged read of Notas de adorno
(G1) and its heads are the ``more_heads`` of Figuras (``share_enlarged=True``; the piece-wise read of ``figuras.predict.Detector.more_heads`` is kept for ``share_enlarged=False``); one Ink per image is shared; with
several worker processes on one GPU (``big_lock``) the big network passes of Grupos run one at a time and give their memory back; the Grupos decode (``decoder``: ``find_grupo``, pure Python, most of the CPU time) can run in
other processes while this one goes on with the detectors that do not need it (silencios, claves, octavas, alteraciones) and with the other línea it is reading in another thread.
"""

from __future__ import annotations

import copy
import time

import cv2
import numpy as np

from . import assemble as A
from . import reuse as RE

GPU_BYTES = 4 * 1024**3


def decode_task(maps, img, gst, find):
    """The decode of one Grupos read (``grupos.predict.decode``): what a decoder process runs (``run.py``)"""
    from ..det.grupos import predict as GP

    return GP.decode(maps, img, find=find, staffs=gst)


class Scene:
    def __init__(self, device: str = "cuda", threads: int = 3, runs: dict | None = None, share_enlarged: bool = True, gpu_bytes: int = GPU_BYTES, big_lock=None, release_gpu: bool = False, decoder=None):
        """``gpu_bytes``: what this process may hold on the card (``torch`` allocator). ``big_lock`` (a ``multiprocessing`` lock shared by several workers): the Grupos network passes (the only big ones) take it, one
        at a time, and give their memory back at once. ``release_gpu``: ``torch.cuda.empty_cache()`` after every detector (a process that shares the card with others holds only what it is using).
        ``decoder``: an object with ``submit(raw maps, img, grupos staffs, find) -> future`` (``decode_task`` run in another process); None: the decode runs here."""
        import torch

        from ..det.adornos import common as AC
        from ..det.adornos import predict as AP
        from ..det.alteraciones.predict import Detector as AltDet
        from ..det.claves.predict import Detector as ClaDet
        from ..det.figuras import predict as FP
        from ..det.grupos import predict as GP
        from ..det.octavas.predict import Detector as OctDet
        from ..det.otros.predict import Detector as OtrDet
        from ..det.puntillos.predict import Detector as PunDet
        from ..det.silencios import predict as SP

        self.torch, self.device = torch, device
        torch.set_num_threads(threads)
        cv2.setNumThreads(1)
        R = {**A.RUNS, **(runs or {})}
        self.runs = R
        self.GP, self.FP, self.AP, self.AC, self.SP = GP, FP, AP, AC, SP
        self.gdet = GP.Detector(GP.weights_of(R["grupos"]), device)
        self.snet = SP.load(R["silencios"], device)
        self.claves = ClaDet(R["claves"], device)
        self.octavas = OctDet(R["octavas"], device)
        self.alt = AltDet(R["alteraciones"], device)
        self.fig = FP.Detector(R["figuras"], device, R["grupos"])
        self.fig.gr = self.gdet  # one Grupos network for Figuras and Notas de adorno too
        self.ad = AP.Detector(R["figuras"], device, R["grupos"], tip_run=R["adornos_tip"], alt_run=None)
        self.ad.fd = self.fig  # the adornos detector reads the enlarged image with the same Figuras / Grupos nets
        self.pun = PunDet(R["puntillos"], device, digits=R["digits"], numclf=R["numclf"])
        self.otros = OtrDet(R["otros"], device, R["grupos"])
        self.otros.gr = self.gdet
        self.share_enlarged = bool(share_enlarged) and abs(self.ad.scale - 1.35) < 1e-9  # ``more_heads`` of Figuras enlarges by 1.35 as well
        self.release_gpu = bool(release_gpu) and device == "cuda"
        self.gpu_bytes, self.big_lock, self.decoder = gpu_bytes, big_lock, decoder
        self.stats = {"gpu_s": 0.0, "lock_wait_s": 0.0}  # seconds in the Grupos network passes (the card busy, synchronised) and waiting for the lock
        if device == "cuda":
            self._cap(self.gpu_bytes)
            if big_lock is not None:
                self._guard_big_raw()
        self.memo = RE.MapsMemo()  # the Grupos maps of a línea kept for its staff re-read (``hold_maps``); composes with the big lock: a hit takes neither the lock nor the card
        self.gdet.raw = self.memo.wrap(self.gdet.raw)
        self._pun_ctx = __import__("aitu_backend.ocr.granular.det.puntillos.context", fromlist=["grupo_of"])

    def _cap(self, nbytes: int):
        self.torch.cuda.set_per_process_memory_fraction(min(1.0, nbytes / self.torch.cuda.get_device_properties(0).total_memory))

    def _guard_big_raw(self):
        """every pass of the Grupos network (``gdet.raw``: Grupos, its enlarged read, ``more_heads``) one at a time over the processes and threads that share ``big_lock``, with the memory given back after it"""
        torch, orig, st = self.torch, self.gdet.raw, self.stats

        def raw(img):
            t = time.perf_counter()
            with self.big_lock:
                t1 = time.perf_counter()
                try:
                    r = orig(img)
                    torch.cuda.synchronize()
                    return r
                finally:
                    torch.cuda.empty_cache()
                    st["lock_wait_s"] += t1 - t
                    st["gpu_s"] += time.perf_counter() - t1

        self.gdet.raw = raw

    def hold_maps(self, on: bool) -> None:
        """on: the Grupos network maps of the images read from now on are kept (a second ``read`` of the same image, with other staffs, takes them instead of the network: ``reuse``); off: they are dropped"""
        self.memo.set_active(on)

    def _grupos(self, img, gst):
        """``gdet.predict(img, staffs=gst)`` split in its two halves: the network pass here, the decode in the decoder's process when there is one. -> a function that gives the result (waits for it)"""
        m = self.gdet.raw(img)
        find = self.gdet.use_find
        if self.decoder is None:
            res = self.GP.decode(m, img, find=find, staffs=gst)
            return lambda: res
        return self.decoder.submit(m, img, gst, find).result

    # ------------------------------------------------------------------------------------------------------------------------ one pass
    def detect(self, img: np.ndarray, staffs, timing: dict | None = None):
        """-> (raw outputs of every detector, Ink of the image, timing)"""
        from ..det.figuras import ink as I

        t = timing if timing is not None else {}
        gst = self.FP.to_grupos_staffs(staffs)
        clk = time.perf_counter

        def tick(name, t0):
            t[name] = round(clk() - t0, 3)
            if self.release_gpu:
                self.torch.cuda.empty_cache()

        raw = {}
        t0 = clk()
        get_G0 = self._grupos(img, gst)  # the networks of Grupos now (the card); the decode goes on elsewhere while the detectors that do not need it run
        tick("grupos_net", t0)
        t0 = clk()
        get_enl = self._enlarged(img, staffs)  # the Grupos read of the image enlarged by 1.35: Notas de adorno's G1, and the heads of Figuras' ``more_heads``
        tick("grupos_big_net", t0)
        t0 = clk()
        raw["silencios"] = self.SP.predict_image(self.snet, img, self.device, 6_000_000, self.device == "cuda", 0.05)
        tick("silencios", t0)
        t0 = clk()
        raw["claves"] = C = self.claves.detect(img, staffs)
        tick("claves", t0)
        t0 = clk()
        raw["octavas"] = O = self.octavas.detect(img, staffs)
        tick("octavas", t0)
        t0 = clk()
        arm = []  # the armaduras of the Claves detector that Alteraciones checks its signs against (``alteraciones.predict.Detector.arm_of``)
        for a in C["armaduras"]:
            if a["score"] >= A.THR["arm_veto"]:
                arm.append({"box": a["box"]})
                arm += [{"box": s["box"]} for s in a["signs"]]
        raw["alteraciones"] = ALT = self.alt.detect(img, staffs, arm)
        tick("alteraciones", t0)
        t0 = clk()
        raw["grupos"] = G0 = get_G0()
        tick("grupos_wait", t0)
        t0 = clk()
        enl = get_enl()
        tick("grupos_big_wait", t0)
        ic = I.Ink(img, staffs)
        t0 = clk()
        Gm = self.fig.more_heads(img, copy.deepcopy(G0), enlarged_heads=enl["GE"]["cabezas"] if self.share_enlarged else None)
        raw["grupos_more"] = Gm
        raw["figuras"] = F0 = self.FP.build(img, staffs, Gm, self.fig.reader, ic)
        tick("figuras", t0)
        t0 = clk()
        ctx = {"cabezas": [c["box"] for c in G0["cabezas"] if c["score"] >= A.THR["context_heads"]], "grupos": [self._pun_ctx.grupo_of(x) for x in G0["grupos"]],
               "octavas": [[[float(v) for v in b] for b in (q.get("numero"), q.get("linea"), q.get("hook_box")) if b] for q in O["octavas"] if q["score"] >= A.THR["context_octavas"]],
               "silencios": [{"box": s["box"], "score": s["score"], "kind": s["kind"]} for s in raw["silencios"] if s["score"] >= A.THR["context_silencios"]]}
        raw["puntillos"] = self.pun.detect(img, staffs, ctx)
        tick("puntillos", t0)
        t0 = clk()
        raw["adornos"] = self._adornos(img, staffs, copy.deepcopy(G0), F0, ALT["alteraciones"], enl, ic)
        tick("adornos", t0)
        t0 = clk()
        raw["otros"] = self.otros.detect(img, staffs, copy.deepcopy(G0), A.THR["trinos"])
        tick("otros", t0)
        return raw, ic, t

    def _enlarged(self, img, staffs):
        """the image enlarged by the adornos scale, its staffs, and the Grupos read of it. -> a function that gives {"E", "stE", "GE": the read in the pixels of the enlarged image, "G1": moved back to the original pixels}"""
        AC = self.AC
        s = self.ad.scale
        E = AC.enlarge(img, s)
        stE = AC.scale_staffs(staffs, s, E.shape[1])
        get = self._grupos(E, self.FP.to_grupos_staffs(stE) if stE else None)

        def result():
            GE = get()
            return {"E": E, "stE": stE, "GE": GE, "G1": AC.scale_G(GE, 1.0 / s)}

        return result

    def _adornos(self, img, staffs, G0, F0, alts, enl=None, ic=None):
        """``adornos.predict.Detector.detect`` with the Grupos output, the alteraciones and the figuras already in hand (the same calls, nothing run twice)"""
        AP, I = self.AP, __import__("aitu_backend.ocr.granular.det.figuras.ink", fromlist=["Ink"])
        s = self.ad.scale
        enl = enl or self._enlarged(img, staffs)()
        E, stE, G1 = enl["E"], enl["stE"], enl["G1"]
        ic, icE = ic or I.Ink(img, staffs), I.Ink(E, stE)
        d = AP.build(img, staffs, G0, G1, self.fig.reader, E, stE, s, ic, icE, self.ad.cfg, alts, self.ad.tip)
        ctr = A.ctr
        ah = [h["box"] for a in d["adornos"] for m in a["members"] for h in m["heads"]]
        d["grupos_1"] = G1  # the enlarged read (back in original pixels): where an adorno's members' left / right come from
        d["figuras_de_adorno"] = [i for i, f in enumerate(F0["figuras"]) if any(abs(ctr(h["box"])[0] - ctr(b)[0]) <= 7 and abs(ctr(h["box"])[1] - ctr(b)[1]) <= 7 for h in f["heads"] for b in ah)]
        return d

    def read(self, img: np.ndarray, staffs, bars=None, compases=None, image_meta=None, staff_meta=None) -> dict:
        """The scene of a línea image. ``bars`` / ``compases`` = the lists of README 3.2 (pixels of ``img``) or None; ``image_meta`` = the dict of README 3.1 (``size`` is filled in)."""
        t0 = time.perf_counter()
        timing: dict = {}
        raw, ic, timing = self.detect(img, staffs, timing)
        image = {"kind": "linea", "id": None, "pdf": None, "page": None, "linea": None, "size": [int(img.shape[1]), int(img.shape[0])], "origin": [0, 0], "zoom": None, "space": 24, "box_pt": None, **(image_meta or {})}
        if image["id"] is None:
            image["id"] = f"{image['pdf']}__p{image['page']:04d}__l{image['linea']}" if image["pdf"] is not None else "image"
        t1 = time.perf_counter()
        params = {"runs": self.runs, "thresholds": A.THR, "merge_px": A.MERGE_PX, "alteracion_reach_px": A.ALT_REACH, "device": self.device}
        scene = A.build_scene(raw, staffs, ic, image, staff_meta, compases, bars, params, timing)
        timing["assemble"] = round(time.perf_counter() - t1, 3)
        timing["total"] = round(time.perf_counter() - t0, 3)
        scene["timing"] = timing
        return scene

    # ------------------------------------------------------------------------------------------------------------------------ a línea of a PDF page
    def read_cut(self, ln, seg, linea_seg=None) -> dict:
        """The scene of a ``det.lineas.Linea`` already drawn (``cut_page``) with the segmenter's ``seg`` of its page."""
        from ..det.claves import rules as CR

        sl = linea_seg or next(q for q in seg.lineas if q.index == ln.linea)
        if not sl.pentagramas:
            raise ValueError(f"{ln.name}: the segmenter found no pentagrama")
        staffs = CR.staffs_from_seg(sl, ln.zoom, ln.origin, ln.img.shape[1])
        meta = [{"role": p.role, "extra": p.extra if p.role == "extra" else None, "small": bool(p.small)} for p in sl.pentagramas]
        ox, oy = ln.origin
        px = lambda x: round(float(x) * ln.zoom - ox, 1)  # noqa: E731
        bars, key = [], {}

        def bar_of(b):
            k = (round(float(b.x), 1), b.kind)
            if k not in key:
                key[k] = len(bars)
                bars.append({"x": px(b.x), "kind": b.kind, "joined": bool(getattr(b, "joined", False)), "score": None})
            return key[k]

        compases = []
        for c in sl.compases:
            l, r = bar_of(c.left), bar_of(c.right)
            compases.append({"index": c.index, "number": c.number, "x0": px(c.box[0]), "x1": px(c.box[2]), "left": l, "right": r, "cont_prev": bool(c.cont_prev), "cont_next": bool(c.cont_next)})
        order = sorted(range(len(bars)), key=lambda i: bars[i]["x"])  # bars left to right; the compases follow the new indexes
        new = {old: n for n, old in enumerate(order)}
        bars = [bars[i] for i in order]
        for c in compases:
            c["left"], c["right"] = new[c["left"]], new[c["right"]]
        meta_img = {"kind": "linea", "id": ln.name, "pdf": ln.pdf, "page": ln.page, "linea": ln.linea, "origin": [int(ox), int(oy)], "zoom": ln.zoom, "box_pt": [round(float(v), 2) for v in ln.box_pt]}
        return self.read(ln.img, staffs, bars, compases, meta_img, meta)

    def read_linea(self, pdf: str, page: int, linea: int, seg=None):
        """-> (scene, Linea): the línea ``linea`` (index from 1) of ``page`` of a PDF id drawn at 24 px per staff space; staffs, compases and bars from the segmenter."""
        from aitu_backend.ocr.core.segment import load_page

        from ..det import lineas as L

        seg = seg or load_page(pdf, page)
        lns, _ = L.cut_page(pdf, page, "page", only={linea}, seg=seg)
        if not lns:
            raise ValueError(f"{pdf} p{page} l{linea}: no such línea")
        return self.read_cut(lns[0], seg), lns[0]
