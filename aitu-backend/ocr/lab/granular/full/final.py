"""The final text of every crop of a set (Phase 3B.3.5): the checker's corrections, then the same-head fix of 3B.3.3.

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-22 .venv/bin/python -m lab.granular.full.final --set gval [--inputs-name gval4] --run best-v2 [--tag t]

Stages written to ``/mnt/ssd2/aimpromptu/ocr/granular/full/<set>/<stage>/<crop>.ann`` (``reader`` is written by ``full/read.py``):

  reader+samehead   the reader's text with the same-head fix alone
  checker           ``corrections.apply(proposed, ids, corrections of the combined run)`` (``checker/score.py score_crop`` does the same); a crop with no inputs or no answer stays the reader's text
  final             ``checker`` with the same-head fix: the doubts of kind ``FIX_AUTO`` (``same-head``) whose ``fix`` applies, one after the other, the doubts asked again on the new text each time
                    (last: before the checker the fix would change the line numbers of the box files)

The checker's inputs and answers are read from ``checker/inputs/<inputs-name>/<variant>/<crop>/{proposed.ann,ids.json}`` and ``checker/answers/<inputs-name>/<run>/<crop>.json``
(``--inputs-name`` default: the set name). ``--tag`` adds ``-<tag>`` to the folder names ``checker`` and ``final``. ``final.json`` in the set's folder records what was done.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from ..checker import corrections as corr_mod
from ..checker.score import _answer_corrections
from ..checker.sets import ROOT as CHECKER
from ..checks import doubts as D
from ..checks import edits as E
from . import sets

MAX_FIXES = 50


def samehead(text: str) -> tuple[str, int]:
    """(new text, number of fixes made): every doubt of a kind of ``FIX_AUTO`` that carries a fix, applied with ``edits.apply``, the doubts asked again after each one."""
    n = 0
    for _ in range(MAX_FIXES):
        todo = [d for d in D.doubts(text) if d["kind"] in D.FIX_AUTO and d.get("fix")]
        new = None
        for d in todo:
            try:
                new = E.apply(text, d["fix"])
            except E.EditError:
                continue
            if new != text:
                break
            new = None
        if new is None:
            break
        text, n = new, n + 1
    return text, n


def _write(folder: Path, crop: str, text: str) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{crop}.ann").write_text(text)


def run(set_name: str, run_name: str | None, inputs_name: str | None = None, variant: str = "v2", tag: str = "", root: Path | None = None, checker_root: Path = CHECKER, crops: list[str] | None = None) -> dict:
    base = sets.set_dir(set_name, root)
    inputs_name = inputs_name or set_name
    reader = base / "reader"
    crops = list(crops if crops is not None else sorted(p.name[: -len(".ann")] for p in reader.glob("*.ann")))
    sfx = f"-{tag}" if tag else ""
    st = {"set": set_name, "inputs": inputs_name, "run": run_name, "variant": variant, "crops": len(crops), "no_inputs": [], "no_answer": [],
          "checker_changed": 0, "corrections_applied": 0, "corrections_refused": 0, "samehead_fixes_reader": 0, "samehead_crops_reader": 0,
          "samehead_fixes_final": 0, "samehead_crops_final": 0}
    for crop in crops:
        text = (reader / f"{crop}.ann").read_text()
        t, n = samehead(text)
        _write(base / "reader+samehead", crop, t)
        st["samehead_fixes_reader"] += n
        st["samehead_crops_reader"] += n > 0
        if run_name is None:
            continue
        d = checker_root / "inputs" / inputs_name / variant / crop
        ans = checker_root / "answers" / inputs_name / run_name / f"{crop}.json"
        chk = text
        if not (d / "ids.json").is_file():
            st["no_inputs"].append(crop)
        else:
            proposed = (d / "proposed.ann").read_text()
            if not ans.is_file():
                st["no_answer"].append(crop)
            cs = _answer_corrections(json.loads(ans.read_text())) if ans.is_file() else []
            chk, applied, refused = corr_mod.apply(proposed, json.loads((d / "ids.json").read_text()), cs)
            st["corrections_applied"] += len(applied)
            st["corrections_refused"] += len(refused)
        st["checker_changed"] += chk != text
        _write(base / f"checker{sfx}", crop, chk)
        fin, n = samehead(chk)
        _write(base / f"final{sfx}", crop, fin)
        st["samehead_fixes_final"] += n
        st["samehead_crops_final"] += n > 0
    if run_name is None:
        (base / "reader+samehead.json").write_text(json.dumps(st, indent=1))
        return st
    (base / f"final{sfx}.json").write_text(json.dumps(st, indent=1))
    return st


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--set", required=True, choices=sets.SETS, dest="set_name")
    ap.add_argument("--run", default=None, help="the combined run under checker/answers/<inputs-name>/ (best-v2); none: only `reader+samehead` is written")
    ap.add_argument("--inputs-name", default=None)
    ap.add_argument("--variant", default="v2")
    ap.add_argument("--tag", default="")
    a = ap.parse_args(argv)
    st = run(a.set_name, a.run, a.inputs_name, a.variant, a.tag)
    print(json.dumps({k: (len(v) if isinstance(v, list) else v) for k, v in st.items()}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
