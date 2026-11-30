"""Compare the context fields of the segmenter with the checkers' answers on the context crops (see ``checks/CONTEXT-CHECK.md``).

Reads ``/mnt/ssd2/aimpromptu/ocr/runs/context-c/crops.csv`` (what the segmenter found) and ``checks/context-c/<checker>-batch-NN.json``.
Prints, for each checker: clefs right (per pentagrama with a printed clef, and per línea), key right, time signature right, zone right;
and, where an Opus answer exists for the same crop, how often the cheaper checker agrees with Opus.

CLI (from ``aitu-backend``): ``PYTHONPATH=ocr uv run python ocr/lab/context_compare.py [--list]``.
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter, defaultdict

from aitu_ocr.pdfs import DATASET, RUNS

CHECKS = DATASET / "segments/checks/context-c"


def load(checker: str) -> dict[str, dict]:
    out = {}
    for f in sorted(CHECKS.glob(f"{checker}-batch-*.json")):
        for e in json.load(open(f))["lineas"]:
            out[e["crop"]] = e
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args()
    found = {r["crop"]: r for r in csv.DictReader(open(RUNS / "context-c/crops.csv"))}
    answers = {c: load(c) for c in ("opus", "sonnet")}
    for checker, ans in answers.items():
        n = Counter()
        wrong = defaultdict(list)
        for crop, e in ans.items():
            f = found.get(crop)
            if not f:
                continue
            fc, pc = json.loads(f["found_clefs"]), e.get("clefs") or []
            n["lineas"] += 1
            ok_all = True
            for x, y in zip(fc, pc):
                if y is None:
                    continue
                n["clefs"] += 1
                if x == y:
                    n["clefs_right"] += 1
                else:
                    ok_all = False
            n["clef_lineas_right"] += ok_all
            fk = None if f["found_key"] in ("", "None") else int(f["found_key"])
            if e.get("key") is not None:
                n["keys"] += 1
                if fk == e["key"]:
                    n["keys_right"] += 1
                else:
                    wrong["key"].append((crop, fk, e["key"]))
            ft = f["found_time_sig"] == "True"
            n["times"] += 1
            n["times_right"] += ft == bool(e.get("time_sig"))
            n["zones"] += 1
            n["zones_right"] += e.get("zone") == "right"
            if e.get("zone") != "right":
                wrong["zone"].append((crop, e.get("zone")))
        r = lambda a_, b_: f"{n[a_]}/{n[b_]} ({n[a_] / n[b_]:.1%})" if n[b_] else "-"  # noqa: E731
        print(f"== segmenter vs {checker}: {n['lineas']} líneas")
        print(f"  clefs right {r('clefs_right', 'clefs')} (pentagramas with a printed clef); líneas with all clefs right "
              f"{r('clef_lineas_right', 'lineas')}")
        print(f"  key right {r('keys_right', 'keys')}; time signature right {r('times_right', 'times')}; zone right {r('zones_right', 'zones')}")
        if a.list:
            for k, v in wrong.items():
                for x in v:
                    print("   ", k, x)
    o, s = answers["opus"], answers["sonnet"]
    both = [c for c in o if c in s]
    if both:
        agree = Counter()
        for c in both:
            agree["n"] += 1
            agree["key"] += o[c].get("key") == s[c].get("key")
            agree["clefs"] += o[c].get("clefs") == s[c].get("clefs")
            agree["zone"] += o[c].get("zone") == s[c].get("zone")
            agree["time"] += bool(o[c].get("time_sig")) == bool(s[c].get("time_sig"))
        print(f"== sonnet agrees with opus on {agree['n']} crops: key {agree['key']}, clefs {agree['clefs']}, zone {agree['zone']}, "
              f"time {agree['time']}")


if __name__ == "__main__":
    main()
