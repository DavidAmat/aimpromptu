"""The LLM checker (best-v2) on the chosen crops of pval, the way 3B.3.5 ran it: full pass (``checker.run``), ``verify`` (sign and add), ``doubt_ask`` (the sure doubts), ``combine``; at most ``HARD_STOP`` calls.

    cd aitu-backend && PYTHONPATH=ocr:src taskset -c 18-21 .venv/bin/python -m lab.granular.pval7.checker plan|inputs|full|verify|doubt|combine [--jobs 3]

``plan`` prints the calls each stage will make (nothing is asked). ``inputs`` builds ``checker/inputs/pval7/v2/<crop>/`` for the chosen crops from ``pval7/reader/`` (no call). ``full`` claims ``pval checker``
(``--again`` reason, once) and asks the chosen crops; every call goes through ``budget.make_ask``. A crop that has an answer file is never asked again.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

from ..checker import run as runmod
from ..checker import verify as VF
from ..checker.sets import ROOT as CK
from ..full import once
from . import INPUTS_NAME, REASON, ROOT, reader
from . import budget as B


def chosen() -> list[str]:
    return [x["crop"] for x in json.loads((ROOT / "choose" / "choose-50.json").read_text())["chosen"]]


def build_inputs() -> dict:
    """``checker.sets.build_real('v2', 'pval7', <folder of the chosen readings>)``: the box files are copied, the inputs use the OCR of today (``granular/ocr``), the crop images of ``crops/dataset``"""
    from ..checker import sets as cs

    src = ROOT / "choose" / "readings"
    shutil.rmtree(src, ignore_errors=True)
    src.mkdir(parents=True)
    for c in chosen():
        for ext in (".ann", ".boxes.json"):
            (src / f"{c}{ext}").symlink_to(reader() / f"{c}{ext}")
    rows = cs.build_real("v2", INPUTS_NAME, src, skip_errors=True)
    bad = [r for r in rows if r.get("error")]
    out = {"crops": len(rows) - len(bad), "errors": [(r["crop"], r["error"]) for r in bad], "label_failures": sum(r.get("label_failures") or 0 for r in rows if not r.get("error"))}
    (ROOT / "choose" / "inputs.json").write_text(json.dumps(out, indent=1))
    return out


def plan() -> dict:
    """the calls of each stage from what is on disk: full = chosen crops without an answer; doubt = sure doubts with a column of each chosen crop (skipped ones excluded); verify = sign / add corrections of the full answers (when they exist)"""
    from ..checker import doubt_ask as DA

    ch = chosen()
    full = [c for c in ch if not runmod.is_answered(runmod.answer_path(CK, INPUTS_NAME, "sonnet", "v2", c))]
    doubts = 0
    for c in ch:
        d = CK / "inputs" / INPUTS_NAME / "v2" / c
        if not (d / "proposed.ann").is_file():
            continue
        prompt, images, ids = (d / "prompt.txt").read_text(), json.loads((d / "images.json").read_text()), json.loads((d / "ids.json").read_text())
        for dbt in DA.sure_doubts((d / "proposed.ann").read_text()):
            if DA.build_question(dbt, prompt, images, ids) is not None:
                doubts += 1
    ver = {"sign": 0, "add": 0}
    for c in ch:
        p = runmod.answer_path(CK, INPUTS_NAME, "sonnet", "v2", c)
        if p.is_file():
            ans = json.loads(p.read_text()).get("answer") or {}
            for x in ans.get("corrections") or []:
                k = VF.kind_of(x)
                if k:
                    ver["sign" if k == "sign" else "add"] += 1
    return {"chosen": len(ch), "full_calls": len(full), "doubt_calls": doubts, "verify_calls_known": ver, "made": B.count()}


def claim() -> str:
    return once.claim("pval", "checker", REASON) if not (ROOT / "checker-claimed").is_file() else "claimed before"


def mark_claimed() -> None:
    (ROOT / "checker-claimed").write_text("claimed by pval7.checker\n")


def run_full(jobs: int) -> dict:
    r = claim()
    mark_claimed()
    print("claim pval checker:", r)
    runmod.ask = B.make_ask()  # Runner.call looks `ask` up in the module at call time
    return runmod.run_set(INPUTS_NAME, "sonnet", "v2", jobs=jobs, crops=chosen())


def run_verify(jobs: int, kinds_only_add: bool = False) -> dict:
    return VF.run_set(INPUTS_NAME, "sonnet-v2", jobs=jobs, ask=B.make_ask(), only=chosen())


def run_doubt(jobs: int) -> dict:
    from ..checker import doubt_ask as DA

    return DA.run_set(INPUTS_NAME, jobs=jobs, ask=B.make_ask(), crops=chosen())


def run_combine() -> None:
    from ..checker import combine as CB

    sys.argv = ["combine", "--set", INPUTS_NAME, "--runs", "sonnetver-v2", "sonnetdoubt-v2:-add", "--out", "best-v2"]
    CB.main()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("stage", choices=("plan", "inputs", "full", "verify", "doubt", "combine", "audit"))
    ap.add_argument("--jobs", type=int, default=3)
    a = ap.parse_args(argv)
    if a.stage == "plan":
        print(json.dumps(plan(), indent=1))
    elif a.stage == "inputs":
        print(json.dumps(build_inputs()))
    elif a.stage == "full":
        r = run_full(a.jobs)
        print(json.dumps({k: v for k, v in r.items() if k != "results"}))
    elif a.stage == "verify":
        print(json.dumps(run_verify(a.jobs)))
    elif a.stage == "doubt":
        print(json.dumps(run_doubt(a.jobs)))
    elif a.stage == "combine":
        run_combine()
    else:
        print(json.dumps(B.audit()))
    print("calls so far:", json.dumps(B.audit()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
