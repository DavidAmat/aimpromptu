"""Phase 3B.1.2: the OCR of today (D3L maps + the rules of layer 1) on every train and dev crop with a truth ``.ann``.

Per crop: the D3L maps come from ``runs/l1-cache/D3L`` (dev and val) or from ``granular/maps`` (computed here on the CPU the first time and
kept), then ``lab.ocrview.build.one`` builds the detection JSON (exactly the viewer's format; no 07 marks unless the page cache exists).
Resumable: a crop whose JSON exists is skipped (``--force`` redoes it); maps already on disk are never recomputed.

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m lab.granular.run_ocr [--limit N] [--only SUBSTR] [--split train|dev]

`--split val` (pasajes val, 3B.3.5: the OCR the checker's patches use for the staffs and bars) goes through the write-once guard of `full/once.py` (a second run needs `--again "<reason>"`).

Output (``/mnt/ssd2/aimpromptu/ocr/granular/``): ``ocr/<crop>.json``, ``ocr/masks/<crop>.{beam,stem}.png``, ``ocr/index.json``
(crop, split, n_heads, fail, map_source, seconds), ``maps/<crop>.npz``. The JSON adds ``beam_mask`` (the beam map's PNG, a path).
"""

from __future__ import annotations

import os

os.environ.setdefault("OMP_NUM_THREADS", "4")
os.environ.setdefault("MKL_NUM_THREADS", "4")

import argparse  # noqa: E402
import csv  # noqa: E402
import json  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402
from pathlib import Path  # noqa: E402

import cv2  # noqa: E402
import torch  # noqa: E402

torch.set_num_threads(4)

from lab.ocrs import layer1_net as N  # noqa: E402
from lab.ocrview import build as B  # noqa: E402

ROOT = Path("/mnt/ssd2/aimpromptu/ocr/granular")
OCR_DIR = ROOT / "ocr"
MAPS_DIR = ROOT / "maps"
CACHE = B.MAPS  # runs/l1-cache/D3L
IMAGES = Path("/mnt/ssd2/aimpromptu/ocr/crops/dataset")
EMPTY_ANAT = {"l1": [], "07": []}


def get_maps(cid: str, row: dict, state: dict) -> tuple[dict, str, float]:
    """The D3L maps of a crop: l1-cache, else granular/maps, else the net on the CPU (saved)."""
    for src, d in (("l1-cache", CACHE), ("granular", MAPS_DIR)):
        f = d / f"{cid}.npz"
        if f.is_file():
            return N.load_maps(f), src, 0.0
    if state.get("net") is None:
        state["net"] = N.load_net(N.D3L)
    img = cv2.imread(str(IMAGES / row["image"]), cv2.IMREAD_GRAYSCALE)
    t0 = time.perf_counter()
    maps = N.run_net(state["net"], img)
    dt = time.perf_counter() - t0
    tmp = MAPS_DIR / f"{cid}.tmp.npz"
    N.save_maps(tmp, maps)
    tmp.replace(MAPS_DIR / f"{cid}.npz")
    return N.load_maps(MAPS_DIR / f"{cid}.npz"), "net", dt  # the same float16 round trip as the cache


def write_index(index: dict) -> None:
    tmp = OCR_DIR / "index.json.tmp"
    tmp.write_text(json.dumps(sorted(index.values(), key=lambda r: r["crop"]), separators=(",", ":")))
    tmp.replace(OCR_DIR / "index.json")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0, help="stop after N crops (counting the ones already done)")
    ap.add_argument("--only", default="", help="only crops whose id contains this")
    ap.add_argument("--split", choices=("train", "dev", "val"), default="")
    ap.add_argument("--again", default="", help="the reason, to run `--split val` a second time")
    ap.add_argument("--force", action="store_true", help="redo crops whose JSON exists")
    a = ap.parse_args()
    (OCR_DIR / "masks").mkdir(parents=True, exist_ok=True)
    MAPS_DIR.mkdir(parents=True, exist_ok=True)

    split = {r["crop"]: r["split"] for r in csv.DictReader(open(B.SAMPLES / "splits-3.1.csv"))}
    rows = {}
    for line in open(B.SAMPLES / "crops.jsonl"):
        if line.strip():
            r = json.loads(line)
            rows[r["id"]] = r
    ids = sorted(c for c, s in split.items() if s in ("train", "dev") and c in rows and (B.SAMPLES / "ann" / f"{c}.ann").is_file())
    if a.split == "val":
        from lab.granular.full import once, sets

        try:
            once.claim("pval", "ocr", a.again)
        except once.OnceRefused as e:
            sys.exit(f"refused: {e}")
        ids = [c for c in sets.crops_of("pval") if c in rows]
    elif a.split:
        ids = [c for c in ids if split[c] == a.split]
    if a.only:
        ids = [c for c in ids if a.only in c]
    if a.limit:
        ids = ids[: a.limit]

    ip = OCR_DIR / "index.json"
    index = {r["crop"]: r for r in json.loads(ip.read_text())} if ip.is_file() else {}
    state: dict = {}
    t0 = time.time()
    done = n_net = 0
    t_net = t_all = 0.0
    for n, cid in enumerate(ids, 1):
        jp = OCR_DIR / f"{cid}.json"
        if jp.is_file() and not a.force:
            if cid not in index:
                d = json.loads(jp.read_text())
                index[cid] = {"crop": cid, "split": split[cid], "n_heads": len(d.get("heads", [])), "fail": d.get("fail"), "map_source": "?", "seconds": None}
            continue
        t1 = time.perf_counter()
        src, dt_net, fail = "", 0.0, None
        try:
            maps, src, dt_net = get_maps(cid, rows[cid], state)
            d = B.one(cid, rows[cid], split[cid], [], EMPTY_ANAT, [], maps=maps, out=OCR_DIR)
            d["beam_mask"] = str(OCR_DIR / "masks" / f"{cid}.beam.png")
            d["stem_mask"] = str(OCR_DIR / "masks" / f"{cid}.stem.png")
            fail = d.get("fail")
            jp.with_suffix(".tmp").write_text(json.dumps(d, separators=(",", ":")))
            jp.with_suffix(".tmp").replace(jp)
            nh = len(d.get("heads", []))
        except Exception as e:  # noqa: BLE001
            fail, nh = f"exception: {e!r}", 0
            print(f"{cid}: {e!r}", file=sys.stderr, flush=True)
        dt = time.perf_counter() - t1
        index[cid] = {"crop": cid, "split": split[cid], "n_heads": nh, "fail": fail, "map_source": src, "seconds": round(dt, 2)}
        done += 1
        t_all += dt
        if dt_net:
            n_net += 1
            t_net += dt_net
        if done % 25 == 0:
            write_index(index)
            print(f"{n}/{len(ids)} done={done} elapsed={time.time() - t0:.0f}s mean/crop={t_all / done:.2f}s "
                  f"(net {t_net / max(n_net, 1):.2f}s on {n_net} crops)", file=sys.stderr, flush=True)
    write_index(index)
    nfail = sum(1 for r in index.values() if r["fail"])
    print(f"done: {done} new crops in {time.time() - t0:.0f}s, mean/crop {t_all / max(done, 1):.2f}s "
          f"(net {t_net / max(n_net, 1):.2f}s on {n_net}); index {len(index)} crops, {nfail} with a fail -> {OCR_DIR}", file=sys.stderr)


if __name__ == "__main__":
    main()
