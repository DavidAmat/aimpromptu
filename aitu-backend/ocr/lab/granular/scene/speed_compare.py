"""Two folders of scenes against each other (the speed task 3B.3.1.3: the same output as the shared ``scene-2`` run, one by one or in parallel).

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m lab.granular.scene.speed_compare --a /mnt/ssd2/aimpromptu/ocr/granular/scene --b DIR [--split val] [--crops] [--tol-box 0.5] [--tol-score 0.01]

Every scene of ``A/lineas-<split>`` (and with ``--crops`` ``A/crops-<split>``) is read from ``B`` too and walked side by side: the same keys, the same lists (a list of another length is a
structural difference: nothing below it is compared), strings, integers (ids, indexes) and booleans equal; a float within ``--tol-score`` when its key is a score (``score``, ``conf``, ``ncc`` ...), else
within ``--tol-box`` (pixels). ``timing`` and ``params`` are not compared. Counted: the scenes compared, the scenes with a difference, the floats that moved (inside the tolerance, and over it),
the structural differences by section, the largest moves. The exit code is 1 when anything is over the tolerance or structural.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

SKIP = {"timing", "params", "written"}
SCORE_KEYS = ("score", "conf", "ncc", "prob", "p_")


def is_score(key) -> bool:
    return isinstance(key, str) and any(key == k or key.startswith(k) or key.endswith(k) or k in key for k in SCORE_KEYS)


def compare(a, b, tol_box: float = 0.5, tol_score: float = 0.01, path: str = "", key=None, out: dict | None = None):
    """Walk two JSON values. ``out``: {"moved": n floats that differ inside the tolerance, "over": [(path, a, b)], "struct": [(path, what)], "max_box": x, "max_score": y, "floats": n}."""
    out = out if out is not None else {"moved": 0, "over": [], "struct": [], "max_box": 0.0, "max_score": 0.0, "floats": 0}
    if isinstance(a, dict) and isinstance(b, dict):
        ka, kb = set(a) - SKIP, set(b) - SKIP
        if ka != kb:
            out["struct"].append((path, f"keys only in A {sorted(ka - kb)[:4]}, only in B {sorted(kb - ka)[:4]}"))
        for k in sorted(ka & kb):
            compare(a[k], b[k], tol_box, tol_score, f"{path}/{k}", k, out)
    elif isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            out["struct"].append((path, f"length {len(a)} vs {len(b)}"))
            return out
        for i, (x, y) in enumerate(zip(a, b)):
            compare(x, y, tol_box, tol_score, f"{path}/{i}", key, out)
    elif isinstance(a, bool) or isinstance(b, bool) or isinstance(a, str) or isinstance(b, str) or a is None or b is None:
        if a != b:
            out["struct"].append((path, f"{a!r} vs {b!r}"))
    elif isinstance(a, (int, float)) and isinstance(b, (int, float)):
        if isinstance(a, int) and isinstance(b, int):
            if a != b:
                out["struct"].append((path, f"{a} vs {b}"))
            return out
        out["floats"] += 1
        d = abs(float(a) - float(b))
        sc = is_score(key)
        tol = tol_score if sc else tol_box
        if d > 1e-9:
            out["moved"] += 1
            out["max_score" if sc else "max_box"] = max(out["max_score" if sc else "max_box"], d)
            if d > tol:
                out["over"].append((path, a, b))
    else:
        out["struct"].append((path, f"types {type(a).__name__} vs {type(b).__name__}"))
    return out


def section(path: str) -> str:
    p = path.strip("/").split("/")
    return p[0] if p and p[0] else "(root)"


def compare_folders(A: Path, B: Path, split: str = "val", crops: bool = False, tol_box: float = 0.5, tol_score: float = 0.01) -> dict:
    res = {"scenes": 0, "missing_in_B": [], "with_diff": [], "moved": 0, "floats": 0, "over": Counter(), "struct": Counter(), "max_box": 0.0, "max_score": 0.0, "examples": []}
    kinds = [("lineas", "lineas")] + ([("crops", "crops")] if crops else [])
    for kind, d in kinds:
        for fa in sorted((A / f"{d}-{split}").glob("*.json")):
            fb = B / f"{d}-{split}" / fa.name
            if not fb.is_file():
                res["missing_in_B"].append(fa.name)
                continue
            r = compare(json.loads(fa.read_text()), json.loads(fb.read_text()), tol_box, tol_score)
            res["scenes"] += 1
            res["moved"] += r["moved"]
            res["floats"] += r["floats"]
            res["max_box"], res["max_score"] = max(res["max_box"], r["max_box"]), max(res["max_score"], r["max_score"])
            if r["over"] or r["struct"]:
                res["with_diff"].append(fa.name)
                for p, x, y in r["over"]:
                    res["over"][section(p)] += 1
                for p, w in r["struct"]:
                    res["struct"][section(p)] += 1
                for p, x, y in r["over"][:3]:
                    res["examples"].append((fa.name, p, x, y))
                for p, w in r["struct"][:3]:
                    res["examples"].append((fa.name, p, w, ""))
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--a", default="/mnt/ssd2/aimpromptu/ocr/granular/scene")
    ap.add_argument("--b", required=True)
    ap.add_argument("--split", default="val")
    ap.add_argument("--crops", action="store_true")
    ap.add_argument("--tol-box", type=float, default=0.5)
    ap.add_argument("--tol-score", type=float, default=0.01)
    ap.add_argument("--show", type=int, default=25)
    ap.add_argument("--all", action="store_true", help="a scene of A that is missing in B is a failure (default: only the scenes B has are compared)")
    a = ap.parse_args(argv)
    r = compare_folders(Path(a.a), Path(a.b), a.split, a.crops, a.tol_box, a.tol_score)
    print(f"{r['scenes']} scenes compared ({len(r['missing_in_B'])} of A missing in B); {len(r['with_diff'])} with a difference over the tolerance or structural")
    print(f"floats: {r['floats']} compared, {r['moved']} moved (largest move: box {r['max_box']:.3f} px, score {r['max_score']:.4f}); over the tolerance by section: {dict(r['over'])}; structural by section: {dict(r['struct'])}")
    for x in r["examples"][: a.show]:
        print("  ", x)
    for n in r["with_diff"][:40]:
        print("   differs:", n)
    return 1 if (r["over"] or r["struct"] or (a.all and r["missing_in_B"])) else 0


if __name__ == "__main__":
    sys.exit(main())
