"""The two first checks of the OpenCode Go route (at most 12 calls in all, one at a time so that each usage reading belongs to one call).

    PYTHONPATH=ocr taskset -c 16-31 uv run python -m lab.llm.opencode_checks --part a    # 3 calls: "Reply with the word OK.", no image, presets none / perms / all
    PYTHONPATH=ocr taskset -c 16-31 uv run python -m lab.llm.opencode_checks --part b    # 6 calls: the pixel check (3 train crops) and the same prompt without an image
    ... [--model opencode-go/qwen3.8-flash] [--out /mnt/ssd2/aimpromptu/ocr/runs/phase31/llm-opencode]

Needs the Go account connected (`opencode models` lists the model) and OPENCODE_API_KEY set for the usage readings. Writes `<out>/calls.jsonl`
(the log of `opencode_vision`), `<out>/_events/`, and `<out>/checks_<part>.json` (the answers, the truth and the Go usage before and after).
The pixel prompt is the one of the Codex check as far as it is known (the exact text of that run was not kept): letter + octave of the first three
columns of the upper staff, no key applied.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from lab.llm import opencode_vision as ov

OUT = Path("/mnt/ssd2/aimpromptu/ocr/runs/phase31/llm-opencode")
IMAGES = Path("/mnt/ssd2/aimpromptu/ocr/crops/dataset")
ANN = Path(__file__).parents[2] / "dataset" / "samples" / "ann"
CROPS = {"mozart": "mozart__piano_concerto_21__p0006__l5__c4", "debussy": "debussy__full_works__p0341__l5__c4",
         "schubert": "schubert__impromptus_moments_musicals__p0046__l5__c6"}
TRUTH = {"mozart": ["C5", "B4", "A4"], "debussy": ["A3", "A3", "B3"], "schubert": ["C5", "A4,F5", "C5"]}  # first 3 upper columns of the `.ann` files
OK_PROMPT = "Reply with the word OK."
PIXEL_PROMPT = ("The image is a short fragment of a printed piano score. Look only at the UPPER staff. Name the pitch of each of its first three note "
                "columns, from the left, as note letter and octave number (scientific pitch notation, middle C = C4), reading the clef and the "
                "ledger lines but NOT applying the key signature or any accidental. If a column is a chord, give all its pitches from low to high "
                "separated by commas; a grace note counts as a column. Answer exactly in this form and nothing else:\n1: <pitches>\n2: <pitches>\n3: <pitches>")


def percent(m: dict | None) -> dict | None:
    return None if not m or m.get("error") else {k: (m.get(k) or {}).get("percent") for k in ("rolling", "weekly", "monthly")}


def jobs_a(model: str, log: Path) -> list[dict]:
    return [dict(prompt=OK_PROMPT, images=[], model=model, log=log, tag=f"ctx_{c}", cuts=c) for c in ("none", "perms", "all")]


def jobs_b(model: str, log: Path) -> list[dict]:
    pix = [dict(prompt=PIXEL_PROMPT, images=[IMAGES / f"{cid}.png"], model=model, log=log, tag=f"pixel_{k}") for k, cid in CROPS.items()]
    ctl = [dict(prompt=PIXEL_PROMPT, images=[], model=model, log=log, tag=f"pixel_noimage_{k}") for k in CROPS]  # same prompt, no image
    return pix + ctl


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--part", choices=("a", "b"), required=True)
    ap.add_argument("--model", default=ov.MODEL)
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--budget", type=int, default=12)
    a = ap.parse_args(argv)
    ov.check_model(a.model)
    ov.check_connected(a.model, "all")
    a.out.mkdir(parents=True, exist_ok=True)
    log = a.out / "calls.jsonl"
    jobs = (jobs_a if a.part == "a" else jobs_b)(a.model, log)
    before = ov.usage_meter()
    results = ov.run_many(jobs, max_parallel=1, budget=a.budget)
    after = ov.usage_meter()
    rows = [{"tag": j["tag"], "cuts": j.get("cuts", "all"), "text": (r or {}).get("text"), "ok": (r or {}).get("ok"), "seconds": (r or {}).get("seconds"),
             "usage": (r or {}).get("usage"), "rate_limits": percent((r or {}).get("rate_limits"))} for j, r in zip(jobs, results)]
    summary = {"part": a.part, "model": a.model, "usage_before": percent(before), "usage_after": percent(after), "truth": TRUTH, "calls": rows}
    (a.out / f"checks_{a.part}.json").write_text(json.dumps(summary, indent=1))
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
