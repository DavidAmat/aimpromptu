"""Night re-reading of the risky crops with the Anthropic API (implementation 08, Phase 3, section 7).

One crop = one reading (Opus 5.5, tool loop over lab.prompts.images and gold check) + a diff against the current
truth + (when they differ) one Opus 5.5 judge with the same tools. The runner never writes the dataset: it writes
<base>/final/<crop>.ann and <base>/decisions.jsonl; the orchestrator accepts them.

Run from aitu-backend with the .env loaded (ANTHROPIC_API_KEY) and PYTHONPATH=ocr:src CUDA_VISIBLE_DEVICES=:
  python ocr/lab/relabel/run.py --base DIR --crops LIST.txt --effort medium [--workers 10] [--budget 240]
Every API request is appended to <ledger> (cost in $); the job stops starting crops when the ledger total reaches the
budget minus a margin. Resumable: a crop with <base>/final/<crop>.ann is skipped.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import shlex
import subprocess
import sys
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import anthropic

BACKEND = Path(__file__).resolve().parents[3]
PROMPT = BACKEND / "ocr/lab/prompts/transcriber.md"
DATASET = Path("/mnt/ssd2/aimpromptu/ocr/crops/dataset")
TRUTH = BACKEND / "ocr/dataset/samples/ann"
SEG = BACKEND / "ocr/dataset/segments"
LEDGER = Path("/mnt/ssd2/aimpromptu/ocr/runs/phase3/relabel/ledger.jsonl")
MODEL = "claude-opus-5-5"
BETAS = ["server-side-fallback-2026-07-01"]
# $ per 1M tokens (Opus 5.5): input, cache write (5 min), cache read, output
PRICE = {"in": 4.0, "cw": 5.0, "cr": 0.20, "out": 20.0}
MAX_TURNS = 70           # API requests per stage (reading or judge), a runaway stop
CROP_CAP = 6.0           # $ per crop, a runaway stop
ENV = {**os.environ, "PYTHONPATH": "ocr:src", "CUDA_VISIBLE_DEVICES": "", "OMP_NUM_THREADS": "1",
       "MKL_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1"}
TOOL_SLOTS = threading.Semaphore(5)   # local tool processes at once (the machine heats fast)
LOCK = threading.Lock()

ADAPTER = """This conversation runs through the API: you have no Read and no Bash tool. Use these tools instead:
- `run`: runs one command of the procedure. Write it as in the procedure, starting with `RUN`, for example `RUN -m lab.prompts.images zoom CROP 120 300 260 420 WORK/z1.png --scale 4` or `RUN ocr/lab/gold.py check OUT`. The words CROP, CONTEXT, LINEA, OUT and WORK stand for the real paths. Only `lab.prompts.images` (grid, zoom, lines, extent, size) and `ocr/lab/gold.py check` run. An image that the command writes comes back in the tool result.
- `view`: shows again an image: CROP, CONTEXT, LINEA, or a file you wrote in WORK.
- `write_ann`: writes the full text of the annotation to OUT (step 6). Write the whole file each time.
You may call several tools in one turn (for example several zooms). CROP, CONTEXT and LINEA are below, so step 1 starts with the grid."""

JUDGE = """You are the judge of two readings of this crop, `a` and `b`. Both follow the format of your instructions; they differ in the places listed under DIFF. Your answer becomes the ground truth.
- Decide every difference from the print only: zoom at scale 6 to 8 on each place that differs (and `lines` / `extent` when a height, a size or a column decides it). Never decide by which reading looks more likely, by the music, or by majority: either reading can be wrong in any place.
- Text that both readings agree on stays, unless a zoom shows beyond doubt that both are wrong.
- Then write the final annotation to OUT with `write_ann` (start from the reading that is right in most places; keep the comments that are still true), run `RUN ocr/lab/gold.py check OUT` until it prints ok, and read it again against the crop at the places that differed.
- Your final answer: one line per difference, `<n>. <a|b|neither>: <what the zoom shows>`, numbered as in DIFF, and nothing else."""

TOOLS = [
    {"name": "run", "description": "Run one command of the procedure (RUN -m lab.prompts.images ... or RUN ocr/lab/gold.py check OUT). Returns its output, and the image it wrote.",
     "input_schema": {"type": "object", "properties": {"command": {"type": "string"}}, "required": ["command"]},
     "eager_input_streaming": True},
    {"name": "view", "description": "Show an image again: CROP, CONTEXT, LINEA, or a path in WORK.",
     "input_schema": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]},
     "eager_input_streaming": True},
    {"name": "write_ann", "description": "Write the full text of the annotation to OUT.",
     "input_schema": {"type": "object", "properties": {"content": {"type": "string"}}, "required": ["content"]},
     "eager_input_streaming": True},
]


class Budget(Exception):
    pass


def ledger_total() -> float:
    if not LEDGER.exists():
        return 0.0
    return sum(json.loads(l)["usd"] for l in LEDGER.open() if l.strip())


def cost(u) -> dict:
    d = {"in": u.input_tokens or 0, "cw": u.cache_creation_input_tokens or 0,
         "cr": u.cache_read_input_tokens or 0, "out": u.output_tokens or 0}
    d["usd"] = sum(d[k] * PRICE[k] for k in PRICE) / 1e6
    return d


def b64(p: Path) -> dict:
    return {"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                         "data": base64.standard_b64encode(p.read_bytes()).decode()}}


def key_hint(row) -> str | None:
    f = SEG / row["pdf"] / f"p{row['page']:04d}.json"
    if not f.exists():
        return None
    for ln in json.loads(f.read_text())["lineas"]:
        if ln["index"] == row["linea"]:
            k = ln.get("key")
            return None if k is None else ("0" if k == 0 else f"{abs(k)}{'#' if k > 0 else 'b'}")
    return None


def gold(args: list[str]) -> tuple[int, str]:
    with TOOL_SLOTS:
        p = subprocess.run(["taskset", "-c", "16-31", str(BACKEND / ".venv/bin/python"), "ocr/lab/gold.py", *args],
                           cwd=BACKEND, env=ENV, capture_output=True, text=True, timeout=300)
    return p.returncode, (p.stdout + p.stderr).strip()


class Session:
    """One conversation (a reading or a judge) with the tool loop."""

    def __init__(self, client, crop, stage, work: Path, out: Path, effort: str, log):
        self.client, self.crop, self.stage, self.work, self.out, self.effort, self.log = \
            client, crop, stage, work, out, effort, log
        self.paths = {"CROP": DATASET / f"{crop}.png", "CONTEXT": DATASET / f"{crop}.ctx.png",
                      "LINEA": DATASET / f"{crop}.linea.png", "OUT": out, "WORK": work}
        self.usage = {"in": 0, "cw": 0, "cr": 0, "out": 0, "usd": 0.0}
        self.turns = 0
        self.tool_calls = 0
        self.trace: list = []
        work.mkdir(parents=True, exist_ok=True)

    # -- tools ------------------------------------------------------------------------------------------------
    def _path(self, tok: str, out=False) -> Path:
        for k in ("WORK", "OUT", "CROP", "CONTEXT", "LINEA"):
            if tok == k:
                return Path(self.paths[k])
            if tok.startswith(k + "/") and k == "WORK":
                p = (self.work / tok[5:]).resolve()
                if self.work.resolve() not in p.parents:
                    raise ValueError("path outside WORK")
                return p
        p = Path(tok).resolve()
        if p == Path(self.paths["OUT"]).resolve() or self.work.resolve() in p.parents:
            return p
        if not out and p in {Path(self.paths[k]).resolve() for k in ("CROP", "CONTEXT", "LINEA")}:
            return p
        raise ValueError(f"path not allowed: {tok} (use CROP, CONTEXT, LINEA, OUT or WORK/<name>)")

    def tool_run(self, command: str) -> list:
        toks = shlex.split(command)
        while toks and ("=" in toks[0] or toks[0] in ("RUN", "taskset", "-c", "16-31") or toks[0].endswith("python")):
            toks = toks[1:]
        if toks[:2] == ["-m", "lab.prompts.images"] and len(toks) > 3 and toks[2] in ("grid", "zoom", "lines", "extent", "size"):
            sub = toks[2]
            args = toks[3:]
            args[0] = str(self._path(args[0]))
            if sub in ("zoom", "grid"):
                pos = 5 if sub == "zoom" else 1
                if len(args) <= pos:
                    return [{"type": "text", "text": f"error: {sub} needs an output path in WORK"}]
                args[pos] = str(self._path(args[pos], out=True))
            cmd = ["-m", "lab.prompts.images", sub, *args]
        elif toks[:2] == ["ocr/lab/gold.py", "check"] and len(toks) == 3:
            cmd = ["ocr/lab/gold.py", "check", str(self._path(toks[2]))]
        else:
            return [{"type": "text", "text": "error: only `RUN -m lab.prompts.images grid|zoom|lines|extent|size ...` and `RUN ocr/lab/gold.py check OUT` run here"}]
        with TOOL_SLOTS:
            p = subprocess.run(["taskset", "-c", "16-31", str(BACKEND / ".venv/bin/python"), *cmd], cwd=BACKEND,
                               env=ENV, capture_output=True, text=True, timeout=300)
        text = (p.stdout + p.stderr).strip()[-6000:] or f"(exit {p.returncode})"
        res = [{"type": "text", "text": text}]
        if cmd[0] == "-m" and cmd[2] in ("zoom", "grid") and p.returncode == 0:
            img = Path(args[5 if cmd[2] == "zoom" else 1])
            if img.exists():
                res.append(b64(img))
        return res

    def tool(self, name: str, inp) -> tuple[list, bool]:
        try:
            if not isinstance(inp, dict):
                raise ValueError("input is not an object")
            if name == "run":
                if not isinstance(inp.get("command"), str):
                    raise ValueError("`command` must be a string")
                return self.tool_run(inp["command"]), False
            if name == "view":
                if not isinstance(inp.get("path"), str):
                    raise ValueError("`path` must be a string")
                p = self._path(inp["path"])
                if p.suffix != ".png" or not p.exists():
                    raise ValueError("no such image")
                return [b64(p)], False
            if name == "write_ann":
                if not isinstance(inp.get("content"), str) or not inp["content"].strip():
                    raise ValueError("`content` must be the full annotation text")
                Path(self.out).write_text(inp["content"].rstrip("\n") + "\n")
                return [{"type": "text", "text": f"written {len(inp['content'].splitlines())} lines to OUT"}], False
            raise ValueError(f"unknown tool {name}")
        except Exception as e:  # noqa: BLE001 - the error goes back to the model
            return [{"type": "text", "text": f"error: {e}"}], True

    # -- loop -------------------------------------------------------------------------------------------------
    def request(self, messages):
        with self.client.beta.messages.stream(
            model=MODEL, max_tokens=64000, betas=BETAS, fallbacks="default",
            thinking={"type": "adaptive"}, output_config={"effort": self.effort},
            system=[{"type": "text", "text": PROMPT.read_text(), "cache_control": {"type": "ephemeral"}}],
            tools=TOOLS, cache_control={"type": "ephemeral"}, messages=messages,
        ) as s:
            r = s.get_final_message()
        c = cost(r.usage)
        with LOCK:
            for k in self.usage:
                self.usage[k] += c[k]
            with LEDGER.open("a") as f:
                f.write(json.dumps({"t": time.time(), "crop": self.crop, "stage": self.stage, "effort": self.effort,
                                    "model": r.model, "stop": r.stop_reason, **c}) + "\n")
        self.turns += 1
        return r

    def run(self, first_content: list, check_retry=True) -> str:
        messages = [{"role": "user", "content": first_content}]
        retried = False
        while True:
            if self.turns >= MAX_TURNS:
                raise RuntimeError(f"{self.stage}: more than {MAX_TURNS} requests")
            if self.usage["usd"] > CROP_CAP:
                raise RuntimeError(f"{self.stage}: cost above {CROP_CAP} $")
            r = self.request(messages)
            messages.append({"role": "assistant", "content": r.content})
            if r.stop_reason == "refusal":
                raise RuntimeError(f"{self.stage}: refusal {r.stop_details}")
            uses = [b for b in r.content if b.type == "tool_use"]
            if r.stop_reason == "tool_use" and uses:
                results = []
                for b in uses:
                    self.tool_calls += 1
                    content, err = self.tool(b.name, b.input)
                    self.trace.append({"tool": b.name, "input": (b.input.get("command") or b.input.get("path") or "write")
                                       if isinstance(b.input, dict) else str(b.input)[:200], "error": err})
                    results.append({"type": "tool_result", "tool_use_id": b.id, "content": content, "is_error": err})
                messages.append({"role": "user", "content": results})
                continue
            if r.stop_reason == "max_tokens":
                cut = [{"type": "tool_result", "tool_use_id": b.id, "is_error": True,
                        "content": [{"type": "text", "text": "error: cut by the token limit, not run"}]} for b in uses]
                messages.append({"role": "user", "content": cut + [{"type": "text", "text": "Your answer was cut by the token limit. Go on, shorter."}]})
                continue
            if r.stop_reason == "pause_turn":
                continue
            final = "".join(b.text for b in r.content if b.type == "text").strip()
            if not Path(self.out).exists():
                if retried:
                    raise RuntimeError(f"{self.stage}: no annotation written")
                retried = True
                messages.append({"role": "user", "content": "OUT was never written. Write the annotation with `write_ann`, then validate it."})
                continue
            rc, msg = gold(["check", str(self.out)])
            ok = rc == 0 and msg.endswith(": ok")
            if ok or not check_retry or retried:
                self.check = msg
                self.ok = ok
                return final
            retried = True
            messages.append({"role": "user", "content": f"The validator (`gold.py check OUT`) says:\n{msg}\nFix every error, write OUT again and validate it."})


def brief(row, out_name="OUT") -> list:
    crop = row["id"]
    kh = key_hint(row)
    first = "yes" if row["compases"][0] == 1 else "no"
    return [
        {"type": "text", "text": ADAPTER},
        {"type": "text", "text": "CROP:"}, b64(DATASET / f"{crop}.png"),
        {"type": "text", "text": "CONTEXT:"}, b64(DATASET / f"{crop}.ctx.png"),
        {"type": "text", "text": "LINEA:"}, b64(DATASET / f"{crop}.linea.png"),
        {"type": "text", "text": f"CROP: CROP\nCONTEXT: CONTEXT\nLINEA: LINEA\nCTX: {row['ctx']}\n"
                                 f"KEY HINT: {kh or 'none'}\nFIRST: {first}\nOUT: OUT\nWORK: WORK"},
    ]


def do_crop(client, row, meta, base: Path, effort: str, judge_effort: str, budget: float) -> dict:
    crop = row["id"]
    t0 = time.time()
    rec = {"crop": crop, **meta, "effort": effort, "judge_effort": judge_effort}
    if ledger_total() > budget:
        raise Budget()
    truth = TRUTH / f"{crop}.ann"
    read_out = base / "read" / f"{crop}.ann"
    read_out.parent.mkdir(parents=True, exist_ok=True)
    if read_out.exists():
        read_out.unlink()
    rd = Session(client, crop, "read", base / "work" / crop / "read", read_out, effort, rec)
    rd.run(brief(row))
    rec.update(read_usage=rd.usage, read_turns=rd.turns, read_tools=rd.tool_calls, read_check=rd.check, read_ok=rd.ok)
    (base / "work" / crop / "read" / "trace.json").write_text(json.dumps(rd.trace))
    rc, dtext = gold(["diff", str(truth), str(read_out)])
    rec["diff"] = dtext
    usd = rd.usage["usd"]
    final = base / "final" / f"{crop}.ann"
    final.parent.mkdir(parents=True, exist_ok=True)
    if dtext.strip() == "agree":
        rec["result"] = "agree"
        final.write_text(truth.read_text())
    else:
        if ledger_total() > budget:
            raise Budget()
        jout = base / "judge" / f"{crop}.ann"
        jout.parent.mkdir(parents=True, exist_ok=True)
        if jout.exists():
            jout.unlink()
        head = [l for l in dtext.splitlines() if l.startswith(("accuracy", "heads:"))]
        diffs = [l for l in dtext.splitlines() if l not in head]
        numbered = "\n".join(head + [f"{i + 1}. {l}" for i, l in enumerate(diffs)])
        jd = Session(client, crop, "judge", base / "work" / crop / "judge", jout, judge_effort, rec)
        content = brief(row)
        content.append({"type": "text", "text": JUDGE + "\n\nREADING a:\n" + truth.read_text()
                        + "\nREADING b:\n" + read_out.read_text() + "\nDIFF (gold.py diff a b):\n" + numbered})
        verdicts = jd.run(content)
        (base / "work" / crop / "judge" / "trace.json").write_text(json.dumps(jd.trace))
        usd += jd.usage["usd"]
        rec.update(judge_usage=jd.usage, judge_turns=jd.turns, judge_check=jd.check, judge_ok=jd.ok, verdicts=verdicts,
                   n_diff_lines=len(diffs))
        if not jd.ok:
            rec["result"] = "judge-invalid"
        else:
            rc2, d2 = gold(["diff", str(truth), str(jout)])
            rec["result"] = "kept" if d2.strip() == "agree" else "changed"
            rec["final_diff"] = d2
            final.write_text(jout.read_text())
    rec.update(usd=round(usd, 4), seconds=round(time.time() - t0, 1))
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--crops", required=True, help="text file: one crop id per line (optional tab-separated tier, p)")
    ap.add_argument("--effort", default="medium")
    ap.add_argument("--judge-effort", default="high")
    ap.add_argument("--workers", type=int, default=10)
    ap.add_argument("--budget", type=float, default=240.0, help="stop starting crops when the ledger total is above this minus --margin")
    ap.add_argument("--margin", type=float, default=12.0)
    a = ap.parse_args()
    base = Path(a.base)
    base.mkdir(parents=True, exist_ok=True)
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    rows = {json.loads(l)["id"]: json.loads(l) for l in (BACKEND / "ocr/dataset/samples/crops.jsonl").open()}
    todo = []
    for line in Path(a.crops).read_text().splitlines():
        if not line.strip():
            continue
        parts = line.split("\t")
        meta = {"tier": parts[1], "p": float(parts[2])} if len(parts) >= 3 else {}
        if not (base / "final" / f"{parts[0]}.ann").exists():
            todo.append((parts[0], meta))
    print(f"{len(todo)} crops to do; ledger {ledger_total():.2f} $", flush=True)
    client = anthropic.Anthropic(max_retries=6, timeout=1800)
    stop = threading.Event()
    limit = a.budget - a.margin

    def one(item):
        crop, meta = item
        if stop.is_set():
            return
        try:
            rec = do_crop(client, rows[crop], meta, base, a.effort, a.judge_effort, limit)
        except Budget:
            stop.set()
            print(f"BUDGET stop at {ledger_total():.2f} $", flush=True)
            return
        except Exception as e:  # noqa: BLE001 - logged, the job goes on
            rec = {"crop": crop, **meta, "result": "error", "error": f"{type(e).__name__}: {e}",
                   "tb": traceback.format_exc()[-1500:]}
        with LOCK:
            with (base / "decisions.jsonl").open("a") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            print(f"{rec['crop']} {rec.get('result')} {rec.get('usd', '')} $ {rec.get('seconds', '')} s "
                  f"ledger {ledger_total():.2f} $", flush=True)

    with ThreadPoolExecutor(a.workers) as ex:
        list(ex.map(one, todo))
    print(f"done; ledger {ledger_total():.2f} $", flush=True)


if __name__ == "__main__":
    main()
