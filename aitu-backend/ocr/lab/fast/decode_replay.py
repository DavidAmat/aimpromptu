"""Record and replay the calls of ``grupos.predict.decode`` (09 Phase 2, task 2.4): prove a faster decode gives the same dict, and time it.

    cd aitu-backend && OMP_NUM_THREADS=2 PYTHONPATH=ocr:src taskset -c 26-31 .venv/bin/python -m lab.fast.decode_replay capture \\
        --pages "Chopin/archive/chopin_op2_variations.pdf:9;Rachmaninoff/piano_concerto_no3.pdf:29" --device cuda --threads 2 --out DIR
        # reads the pages with the scene-9 chain (the loop of ``profile --plain``) and saves every call of ``predict.decode`` from outside
        # (the maps, the image, the kwargs with the staffs, the output): DIR/c<NNNNN>.pkl + DIR/index.jsonl (a repeated call is saved once)
    ... replay DIR [--impl old|new|both] [--limit n] [--only kind,kind] [--repeat k] [--threads 2] [--out report.json]
        # runs decode on every saved call (old = ``predict.FAST = False``, new = ``True``), compares with the saved output
        # by strict deep equality (types, float bits, dict order) and by ``pickle.dumps``, and times it (decode only; loading apart)

Kinds (from the caller on the stack): base / enlarged (``Scene._grupos``: the whole línea at 1.0; ``Scene._enlarged``: at the enlarged scale), scene6 (``fix/zoom/tiles.py``), scene7 (``fix/adornos/zoom.py``),
heads (``figuras.more_heads``: ``find=False``), other.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import pickle
import struct
import sys
import time
from pathlib import Path

import numpy as np

clk = time.perf_counter


# ------------------------------------------------------------------------------------------------------------------------------ equality


def deep_diff(a, b, path="$"):
    """The first difference between two values, strictly: the types, the bits of the floats (nan == nan, 0.0 != -0.0), the dtype and bytes of arrays, the order of dicts. None when equal."""
    if type(a) is not type(b):
        return f"{path}: type {type(a).__name__} != {type(b).__name__}"
    if isinstance(a, np.ndarray):
        if a.dtype != b.dtype or a.shape != b.shape:
            return f"{path}: array {a.dtype}{a.shape} != {b.dtype}{b.shape}"
        return None if a.tobytes() == b.tobytes() else f"{path}: array bytes differ"
    if isinstance(a, (float, np.floating)):
        return None if struct.pack("<d", float(a)) == struct.pack("<d", float(b)) else f"{path}: {a!r} != {b!r}"
    if isinstance(a, dict):
        if list(a.keys()) != list(b.keys()):
            return f"{path}: keys {list(a.keys())[:6]} != {list(b.keys())[:6]}"
        for k in a:
            d = deep_diff(a[k], b[k], f"{path}[{k!r}]")
            if d:
                return d
        return None
    if isinstance(a, (list, tuple)):
        if len(a) != len(b):
            return f"{path}: len {len(a)} != {len(b)}"
        for i, (x, y) in enumerate(zip(a, b)):
            d = deep_diff(x, y, f"{path}[{i}]")
            if d:
                return d
        return None
    if isinstance(a, (set, frozenset)):
        return None if a == b else f"{path}: sets differ"
    return None if a == b else f"{path}: {a!r} != {b!r}"


def pickle_eq(a, b) -> bool:
    return pickle.dumps(a, protocol=5) == pickle.dumps(b, protocol=5)


# ------------------------------------------------------------------------------------------------------------------------------ capture


def _stack(skip=2, n=9):
    f = sys._getframe(skip)
    out = []
    while f is not None and len(out) < n:
        fn = f.f_code.co_filename.replace("\\", "/")
        out.append(f"{fn.split('ocr/')[-1]}:{f.f_code.co_name}")
        f = f.f_back
    return out


def kind_of(stack, kwargs, shape=None) -> str:
    s = " ".join(stack[:4])
    if "fix/zoom/tiles" in s:
        return "scene6"
    if "fix/adornos/zoom" in s:
        return "scene7"
    if kwargs.get("find") is False:
        return "heads"
    if "scene/scene.py:_enlarged" in s:
        return "enlarged"
    if "scene/scene.py:_grupos" in s:
        return "base"
    return "other"


class Recorder:
    def __init__(self, out: Path):
        self.out, self.n, self.seen = out, 0, set()
        out.mkdir(parents=True, exist_ok=True)
        self.index = open(out / "index.jsonl", "a")
        self.bytes = 0

    def wrap(self, orig):
        def decode(m, img, *a, **kw):
            t0 = clk()
            res = orig(m, img, *a, **kw)
            dt = clk() - t0
            h = hashlib.sha1()
            h.update(img.tobytes())
            for key in ("head", "tip", "beam", "palo"):
                h.update(m[key].tobytes())
            h.update(repr(sorted((k, v) for k, v in kw.items() if k != "staffs")).encode())
            h.update(repr(a).encode())
            st = kw.get("staffs")
            h.update(pickle.dumps(st, protocol=5) if st is not None else b"-")
            key = h.hexdigest()
            if key in self.seen:
                return res
            self.seen.add(key)
            stack = _stack()
            rec = {"m": m, "img": img, "args": a, "kwargs": kw, "out": res, "stack": stack, "seconds": dt, "kind": kind_of(stack, kw)}
            name = f"c{self.n:05d}.pkl"
            with open(self.out / name, "wb") as f:
                pickle.dump(rec, f, protocol=5)
            sz = (self.out / name).stat().st_size
            self.bytes += sz
            self.index.write(json.dumps({"file": name, "kind": rec["kind"], "img": list(img.shape), "maps": list(m["shape"]), "kw": {k: v for k, v in kw.items() if k != "staffs"},
                                         "staffs": st is not None, "seconds": round(dt, 4), "bytes": sz, "stack": stack[:5], "grupos": len(res["grupos"]), "cabezas": len(res["cabezas"]),
                                         "palos": len(res["palos"])}) + "\n")
            self.index.flush()
            self.n += 1
            return res

        return decode


def cmd_capture(a) -> int:
    from lab.fast import profile as P
    from lab.granular.det.grupos import predict as GP

    rec = Recorder(Path(a.out))
    GP.decode = rec.wrap(GP.decode)
    tmp = Path(a.out) / "_plain"
    rc = P.main(["--pages", a.pages, "--device", a.device, "--threads", str(a.threads), "--out", str(tmp), "--plain"])
    print(f"captured {rec.n} calls, {rec.bytes / 1e9:.2f} GB -> {a.out}")
    return rc


# ------------------------------------------------------------------------------------------------------------------------------ replay


def load_index(d: Path):
    rows = [json.loads(x) for x in (d / "index.jsonl").read_text().splitlines() if x.strip()]
    for r in rows:
        r["kind"] = kind_of(r["stack"], r["kw"])
        r["dir"] = str(d)
    return rows


def set_impl(impl: str):
    from lab.granular.det.grupos import predict as GP

    GP.FAST = impl == "new"
    return GP


def cmd_replay(a) -> int:
    import cv2
    import torch

    torch.set_num_threads(a.threads)
    cv2.setNumThreads(1)
    rows = []
    for dd in a.dir:
        rows += load_index(Path(dd))
    if a.only:
        keep = set(a.only.split(","))
        rows = [r for r in rows if r["kind"] in keep]
    if a.limit:
        rows = rows[:a.limit]
    impls = ["old", "new"] if a.impl == "both" else [a.impl]
    GP = set_impl(impls[0])
    res = {i: {} for i in impls}
    bad = []
    t_all = clk()
    for r in rows:
        with open(Path(r["dir"]) / r["file"], "rb") as f:
            rec = pickle.load(f)
        for impl in impls:
            GP = set_impl(impl)
            best = None
            for rep in range(a.repeat):
                t0 = clk()
                out = GP.decode(rec["m"], rec["img"], *rec["args"], **rec["kwargs"])
                dt = clk() - t0
                best = dt if best is None else min(best, dt)
            diff = deep_diff(out, rec["out"])
            peq = pickle_eq(out, rec["out"])
            res[impl][r["dir"].split("/")[-1] + "/" + r["file"]] = {"kind": r["kind"], "seconds": best, "equal": diff is None, "pickle_equal": peq, "diff": diff}
            if diff is not None or not peq:
                bad.append((impl, r["dir"].split("/")[-1] + "/" + r["file"], diff))
        del rec
    print(f"replayed {len(rows)} calls in {clk() - t_all:.0f} s")
    summ = {}
    for impl in impls:
        kinds = {}
        for f, x in res[impl].items():
            k = kinds.setdefault(x["kind"], {"calls": 0, "seconds": 0.0, "equal": 0, "pickle_equal": 0})
            k["calls"] += 1
            k["seconds"] += x["seconds"]
            k["equal"] += x["equal"]
            k["pickle_equal"] += x["pickle_equal"]
        tot = {"calls": sum(k["calls"] for k in kinds.values()), "seconds": sum(k["seconds"] for k in kinds.values()), "equal": sum(k["equal"] for k in kinds.values()),
               "pickle_equal": sum(k["pickle_equal"] for k in kinds.values())}
        summ[impl] = {"kinds": kinds, "total": tot}
        print(f"[{impl}] total {tot['calls']} calls, {tot['seconds']:.1f} s, deep-equal {tot['equal']}/{tot['calls']}, pickle-equal {tot['pickle_equal']}/{tot['calls']}")
        for k, v in sorted(kinds.items()):
            print(f"   {k:9s} {v['calls']:4d} calls {v['seconds']:8.2f} s  equal {v['equal']}/{v['calls']}  pickle {v['pickle_equal']}/{v['calls']}")
    for impl, f, diff in bad[:15]:
        print("DIFF", impl, f, diff)
    if len(impls) == 2:
        o, n = summ["old"], summ["new"]
        for k in sorted(o["kinds"]):
            print(f"   speedup {k:9s} {o['kinds'][k]['seconds'] / max(n['kinds'][k]['seconds'], 1e-9):5.2f}x")
        print(f"   speedup total     {o['total']['seconds'] / max(n['total']['seconds'], 1e-9):5.2f}x")
    if a.out:
        Path(a.out).write_text(json.dumps({"summary": summ, "calls": res, "bad": [list(b) for b in bad]}, indent=1))
    return 1 if bad else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("capture")
    c.add_argument("--pages", required=True)
    c.add_argument("--device", default="cuda")
    c.add_argument("--threads", type=int, default=2)
    c.add_argument("--out", required=True)
    r = sub.add_parser("replay")
    r.add_argument("dir", nargs="+")
    r.add_argument("--impl", default="both", choices=["old", "new", "both"])
    r.add_argument("--limit", type=int, default=0)
    r.add_argument("--only", default="")
    r.add_argument("--repeat", type=int, default=1)
    r.add_argument("--threads", type=int, default=2)
    r.add_argument("--out", default="")
    a = ap.parse_args(argv)
    return cmd_capture(a) if a.cmd == "capture" else cmd_replay(a)


if __name__ == "__main__":
    sys.exit(main())
