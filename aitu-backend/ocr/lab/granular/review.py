"""The review page of the granular dataset (plan 08-plan-phase-3B.md, section 2.7).

Run from ``aitu-backend``:

    PYTHONPATH=ocr .venv/bin/python -m lab.granular.review [--port 8103] [--data DIR] [--tiles DIR] [--reviews FILE]

Opens ``http://192.168.0.112:8103/``. ``?set=main`` (``samples.jsonl``, the default) or ``?set=<name>`` (``pilots/<name>.jsonl``).

  GET  /                      the page
  GET  /api/sets              the sets that exist, with their sizes
  GET  /api/set?set=main      categories, label colours, the samples in their fixed order, the last mark per id
  GET  /tile?set=..&id=..     the tile PNG of a sample
  POST /api/mark              {"set", "id", "mark": "wrong"|"clear", "comment"}: appended to reviews.jsonl

samples.jsonl is never written. Folders (for tests too): ``--data`` or ``GRANULAR_DATA`` (samples.jsonl, pilots/, categories.yaml,
reviews.jsonl); ``--tiles`` or ``GRANULAR_TILES`` (``tiles/<tile>`` for main, ``pilots/<name>/<tile>`` for a pilot).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

HERE = Path(__file__).resolve().parent
STATIC = HERE / "review_static"
DEFAULT_DATA = HERE.parents[1] / "dataset" / "granular"
DEFAULT_TILES = Path("/mnt/ssd2/aimpromptu/ocr/granular")
SEED = "granular-review-1"
MARKS = ("wrong", "clear")
SET_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8"}


def order_key(sample: dict):
    """The samples with a numeric ``order`` first (smallest first); then samples from the AI; then a fixed pseudo-random order (stable between reloads and restarts)."""
    h = hashlib.sha1((SEED + str(sample.get("id"))).encode()).hexdigest()
    o = sample.get("order")
    has = isinstance(o, (int, float)) and not isinstance(o, bool)
    return (0 if has else 1, o if has else 0, 0 if sample.get("source") == "haiku" else 1, h)


class Store:
    """The files of one run: the sets, the categories and the marks."""

    def __init__(self, data: Path, tiles: Path, reviews: Path | None = None):
        self.data = Path(data)
        self.tiles = Path(tiles)
        self.reviews = Path(reviews) if reviews else self.data / "reviews.jsonl"
        self.lock = threading.Lock()
        self._sets: dict[str, tuple[tuple, list[dict], dict]] = {}  # name -> (stamp, samples, by id)
        self._cats: tuple | None = None

    # sets
    def set_path(self, name: str) -> Path | None:
        if name == "main":
            return self.data / "samples.jsonl"
        if SET_NAME.fullmatch(name or ""):
            return self.data / "pilots" / f"{name}.jsonl"
        return None

    def set_names(self) -> list[str]:
        names = ["main"] if (self.data / "samples.jsonl").is_file() else []
        pilots = self.data / "pilots"
        if pilots.is_dir():
            names += sorted(p.stem for p in pilots.glob("*.jsonl"))
        return names

    def samples(self, name: str) -> tuple[list[dict], dict] | None:
        path = self.set_path(name)
        if path is None or not path.is_file():
            return None
        st = path.stat()
        stamp = (st.st_mtime_ns, st.st_size)
        with self.lock:
            hit = self._sets.get(name)
            if hit and hit[0] == stamp:
                return hit[1], hit[2]
            rows = []
            with open(path, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        d = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(d, dict) and isinstance(d.get("id"), str):
                        rows.append(d)
            rows.sort(key=order_key)
            by_id = {d["id"]: d for d in rows}
            self._sets[name] = (stamp, rows, by_id)
            return rows, by_id

    # categories
    def categories(self) -> dict:
        path = self.data / "categories.yaml"
        stamp = path.stat().st_mtime_ns if path.is_file() else 0
        if self._cats and self._cats[0] == stamp:
            return self._cats[1]
        out = {"categorias": [], "labels": {}}
        if path.is_file():
            import yaml
            raw = yaml.safe_load(path.read_text(encoding="utf-8"))
            for c in raw.get("categorias", []):
                out["categorias"].append({
                    "slug": c["slug"], "name": c["name"],
                    "subgrupos": [{"slug": s["slug"], "name": s["name"]} for s in c.get("subgrupos", [])],
                    "rasgos": [{"slug": r["slug"], "name": r["name"]} for r in c.get("rasgos", [])],
                })
            out["labels"] = {x["slug"]: x["color"] for x in raw.get("labels", [])}
        self._cats = (stamp, out)
        return out

    # tiles
    def tile_path(self, name: str, sample: dict) -> Path | None:
        fname = os.path.basename(str(sample.get("tile", "")))
        if not fname:
            return None
        folders = [self.tiles / "tiles"] if name == "main" else [self.tiles / "pilots" / name, self.tiles / "tiles"]
        for folder in folders:
            p = folder / fname
            if p.is_file():
                return p
        return None

    # marks
    def last_marks(self, name: str) -> dict[str, dict]:
        out: dict[str, dict] = {}
        if not self.reviews.is_file():
            return out
        with self.lock, open(self.reviews, encoding="utf-8") as f:
            for line in f:
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if isinstance(d, dict) and d.get("set") == name and isinstance(d.get("id"), str):
                    out[d["id"]] = {"mark": d.get("mark"), "comment": d.get("comment", ""), "ts": d.get("ts")}
        return {k: v for k, v in out.items() if v["mark"] == "wrong"}

    def add_mark(self, name: str, sid: str, mark: str, comment: str) -> dict:
        row = {"set": name, "id": sid, "mark": mark, "comment": comment if mark == "wrong" else "",
               "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
        line = json.dumps(row, ensure_ascii=False) + "\n"
        with self.lock:
            self.reviews.parent.mkdir(parents=True, exist_ok=True)
            with open(self.reviews, "a", encoding="utf-8") as f:
                f.write(line)
                f.flush()
                os.fsync(f.fileno())
        return row


def make_handler(store: Store):
    class Handler(BaseHTTPRequestHandler):
        server_version = "granular-review"

        def log_message(self, fmt, *args):  # quiet
            if os.environ.get("GRANULAR_REVIEW_LOG"):
                super().log_message(fmt, *args)

        def send(self, code: int, body: bytes, ctype: str, extra: dict | None = None):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def json(self, obj, code: int = 200):
            self.send(code, json.dumps(obj, ensure_ascii=False).encode(), "application/json; charset=utf-8",
                      {"Cache-Control": "no-store"})

        def error(self, code: int, msg: str):
            self.json({"error": msg}, code)

        def do_GET(self):
            u = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            try:
                if u.path in ("/", "/index.html"):
                    return self.static("index.html")
                if u.path in ("/review.js", "/review.css"):
                    return self.static(u.path[1:])
                if u.path == "/api/sets":
                    return self.json([{"name": n, "n": len(store.samples(n)[0])} for n in store.set_names()])
                if u.path == "/api/set":
                    name = q.get("set", "main")
                    got = store.samples(name)
                    if got is None:
                        return self.error(404, f"no set {name!r}")
                    cats = store.categories()
                    return self.json({"set": name, "categorias": cats["categorias"], "labels": cats["labels"],
                                      "samples": got[0], "marks": store.last_marks(name),
                                      "sets": store.set_names()})
                if u.path == "/tile":
                    return self.tile(q.get("set", "main"), q.get("id", ""))
            except Exception as e:  # never kill the thread silently
                return self.error(500, f"{type(e).__name__}: {e}")
            self.error(404, "not found")

        def static(self, fname: str):
            p = STATIC / fname
            if not p.is_file():
                return self.error(404, "not found")
            self.send(200, p.read_bytes(), TYPES.get(p.suffix, "application/octet-stream"), {"Cache-Control": "no-cache"})

        def tile(self, name: str, sid: str):
            got = store.samples(name)
            sample = got[1].get(sid) if got else None
            if sample is None:
                return self.error(404, "no such sample")
            p = store.tile_path(name, sample)
            if p is None:
                return self.error(404, "no such tile")
            self.send(200, p.read_bytes(), "image/png", {"Cache-Control": "max-age=300"})

        def do_POST(self):
            if urlparse(self.path).path != "/api/mark":
                return self.error(404, "not found")
            try:
                n = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(min(n, 65536)) or b"{}")
            except ValueError:
                return self.error(400, "bad JSON")
            if not isinstance(body, dict):
                return self.error(400, "bad JSON")
            name, sid, mark = body.get("set", "main"), body.get("id"), body.get("mark")
            comment = body.get("comment", "")
            if not isinstance(comment, str):
                return self.error(400, "comment must be text")
            if mark not in MARKS:
                return self.error(400, "mark must be wrong or clear")
            got = store.samples(name) if isinstance(name, str) else None
            if got is None:
                return self.error(404, f"no set {name!r}")
            if sid not in got[1]:
                return self.error(404, "no such sample")
            row = store.add_mark(name, sid, mark, comment.strip()[:500])
            self.json({"ok": True, "row": row})

    return Handler


def make_server(store: Store, host: str = "127.0.0.1", port: int = 0) -> ThreadingHTTPServer:
    srv = ThreadingHTTPServer((host, port), make_handler(store))
    srv.daemon_threads = True
    return srv


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m lab.granular.review", description="The review page of granular")
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8103)
    ap.add_argument("--data", type=Path, default=Path(os.environ.get("GRANULAR_DATA", DEFAULT_DATA)))
    ap.add_argument("--tiles", type=Path, default=Path(os.environ.get("GRANULAR_TILES", DEFAULT_TILES)))
    ap.add_argument("--reviews", type=Path, default=None, help="default: <data>/reviews.jsonl")
    args = ap.parse_args(argv)
    store = Store(args.data, args.tiles, args.reviews)
    srv = make_server(store, args.host, args.port)
    print(f"review of granular on http://{args.host}:{args.port}/  data={store.data} tiles={store.tiles}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
