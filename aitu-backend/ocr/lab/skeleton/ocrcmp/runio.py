"""Shared by the run_<engine>.py scripts (pure Python, no third-party import): the manifest in, the JSONL out."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path


def base_parser(engine: str) -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=f"Run {engine} on a manifest of crops "
                                 '({"id", "png", "kind": "heading|page"} per line) -> JSONL {"id", "engine", "lines", "seconds"}')
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--out", required=True, help="output JSONL; <out>.meta.json gets the load time, versions, threads")
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--name", default=engine, help="the engine field of the output (a variant name)")
    ap.add_argument("--limit", type=int, default=0, help="only the first N crops")
    ap.add_argument("--warmup", type=int, default=1, help="untimed first calls on the first crop (the first call is slow)")
    return ap


def read_manifest(path: str, limit: int = 0) -> list[dict]:
    rows = [json.loads(ln) for ln in Path(path).read_text().splitlines() if ln.strip()]
    return rows[:limit] if limit else rows


def run_all(args, rows: list[dict], read, load_seconds: float, meta: dict) -> None:
    """``read(png, kind) -> list[{"text", "box", "conf"}]`` is called once per crop; the time of the call is ``seconds``."""
    if rows and args.warmup:
        t = time.time()
        for _ in range(args.warmup):
            read(rows[0]["png"], rows[0].get("kind", "heading"))
        meta["warmup_seconds"] = round(time.time() - t, 3)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    total = 0.0
    with open(out, "w") as f:
        for r in rows:
            t = time.time()
            try:
                lines, err = read(r["png"], r.get("kind", "heading")), None
            except Exception as e:  # one bad crop must not stop the run
                lines, err = [], f"{type(e).__name__}: {e}"
            sec = time.time() - t
            total += sec
            rec = {"id": r["id"], "engine": args.name, "lines": lines, "seconds": round(sec, 4)}
            if err:
                rec["error"] = err
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    meta.update({"engine": args.name, "crops": len(rows), "threads": args.threads, "load_seconds": round(load_seconds, 3),
                 "total_seconds": round(total, 3), "mean_seconds": round(total / max(1, len(rows)), 4)})
    Path(str(out) + ".meta.json").write_text(json.dumps(meta, indent=1))
    print(f"{args.name}: {len(rows)} crops, load {load_seconds:.1f} s, mean {total / max(1, len(rows)):.3f} s/crop -> {out}")
