"""The server of the G4 pages of Phase 3B.3.5: they are served and the user's marks and comments are saved at once.

Run from ``aitu-backend``::

    PYTHONPATH=ocr python -m lab.granular.full.g4_server [--port 8104] [--runs DIR] [--crops DIR] [--reviews FILE]

Opens ``http://192.168.0.112:8104/``.

  GET  /                          the list of the built pages (every ``<runs>/*/g4/index.html``; name = the run folder)
  GET  /<name>/                   that page (``index.html`` with ``window.G4_IMAGES`` set so the crop images load from here)
  GET  /<name>/<file>             a file of that g4 folder (``svg/<crop>.svg``, ``data.json``), nothing outside it
  GET  /crops/dataset/<crop>.png  a crop image (also ``.linea.png``) of the crops folder, nothing else
  POST /<name>/mark               ``{"crop", "verdict": "mal"|"", "comment"}`` appended to the reviews file as
                                  ``{"page", "crop", "verdict", "comment", "time"}``
  GET  /<name>/marks              ``{crop: {"verdict", "comment"}}``: the last state per crop (only the marked ones)

The built pages work without this server (static, port 8099): there the marking controls stay hidden.
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import re
import sys
import threading
import time
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

DEFAULT_RUNS = Path("/mnt/ssd2/aimpromptu/ocr/runs")
DEFAULT_CROPS = Path("/mnt/ssd2/aimpromptu/ocr/crops/dataset")
DEFAULT_REVIEWS = Path("/mnt/ssd2/aimpromptu/ocr/granular/full/g4-reviews.jsonl")
IMAGES_URL = "/crops/dataset"
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")
CROP_FILE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*\.png")
VERDICTS = ("mal", "")
TYPES = {".html": "text/html; charset=utf-8", ".json": "application/json; charset=utf-8", ".svg": "image/svg+xml",
         ".png": "image/png", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8"}


class Store:
    def __init__(self, runs: Path, crops: Path, reviews: Path):
        self.runs, self.crops, self.reviews = Path(runs), Path(crops), Path(reviews)
        self.lock = threading.Lock()

    def folder(self, name: str) -> Path | None:
        if not NAME.fullmatch(name or ""):
            return None
        p = self.runs / name / "g4"
        return p if (p / "index.html").is_file() else None

    def names(self) -> list[str]:
        if not self.runs.is_dir():
            return []
        return sorted(p.parent.parent.name for p in self.runs.glob("*/g4/index.html") if NAME.fullmatch(p.parent.parent.name))

    def title(self, name: str) -> str:
        try:
            return json.loads((self.runs / name / "g4" / "data.json").read_text(encoding="utf-8"))["title"]
        except (OSError, ValueError, KeyError):
            return name

    def marks(self, name: str) -> dict[str, dict]:
        out: dict[str, dict] = {}
        if not self.reviews.is_file():
            return out
        with self.lock, open(self.reviews, encoding="utf-8") as f:
            for line in f:
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if isinstance(d, dict) and d.get("page") == name and isinstance(d.get("crop"), str):
                    out[d["crop"]] = {"verdict": d.get("verdict", ""), "comment": d.get("comment", "")}
        return {k: v for k, v in out.items() if v["verdict"] or v["comment"]}

    def add(self, name: str, crop: str, verdict: str, comment: str) -> dict:
        row = {"page": name, "crop": crop, "verdict": verdict, "comment": comment, "time": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
        with self.lock:
            self.reviews.parent.mkdir(parents=True, exist_ok=True)
            with open(self.reviews, "a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
                f.flush()
                os.fsync(f.fileno())
        return row


def inside(root: Path, rel: str) -> Path | None:
    """``root/rel`` if it is a file inside ``root`` (symlinks resolved), else None."""
    if not rel or "\0" in rel:
        return None
    try:
        root_r = root.resolve()
        p = (root / rel).resolve()
        p.relative_to(root_r)
    except (ValueError, OSError):
        return None
    return p if p.is_file() else None


def make_handler(store: Store):
    class Handler(BaseHTTPRequestHandler):
        server_version = "g4-server"

        def log_message(self, fmt, *args):
            if os.environ.get("G4_SERVER_LOG"):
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
            path = unquote(urlparse(self.path).path)
            try:
                if path == "/":
                    return self.index()
                parts = path.split("/")[1:]  # "" then ...
                if parts[0] == "crops":
                    if len(parts) == 3 and parts[1] == "dataset" and CROP_FILE.fullmatch(parts[2]):
                        p = inside(store.crops, parts[2])
                        if p:
                            return self.send(200, p.read_bytes(), "image/png", {"Cache-Control": "max-age=300"})
                    return self.error(404, "not found")
                folder = store.folder(parts[0])
                if folder is None:
                    return self.error(404, "not found")
                if len(parts) == 1:  # /<name> -> /<name>/
                    return self.send(301, b"", "text/plain", {"Location": f"/{parts[0]}/"})
                rest = "/".join(parts[1:])
                if rest == "marks":
                    return self.json(store.marks(parts[0]))
                if rest in ("", "index.html"):
                    html = (folder / "index.html").read_text(encoding="utf-8")
                    inject = f'<script>window.G4_IMAGES="{IMAGES_URL}";</script>'
                    html = html.replace('<meta charset="utf-8">', '<meta charset="utf-8">' + inject, 1)
                    return self.send(200, html.encode(), TYPES[".html"], {"Cache-Control": "no-cache"})
                p = inside(folder, rest)
                if p is None:
                    return self.error(404, "not found")
                ctype = TYPES.get(p.suffix) or mimetypes.guess_type(p.name)[0] or "application/octet-stream"
                return self.send(200, p.read_bytes(), ctype, {"Cache-Control": "no-cache"})
            except Exception as e:  # never kill the thread silently
                return self.error(500, f"{type(e).__name__}: {e}")

        def index(self):
            rows = "".join(
                f'<li><a href="/{n}/">{escape(store.title(n))}</a> <small>({escape(n)})</small></li>' for n in store.names()
            )
            page = (
                '<!doctype html><html lang="es"><head><meta charset="utf-8"><title>Páginas G4</title></head>'
                '<body style="font-family:system-ui,sans-serif;margin:24px"><h1>Páginas G4 del OCR</h1>'
                f"<ul>{rows or '<li>(ninguna)</li>'}</ul></body></html>"
            )
            self.send(200, page.encode(), TYPES[".html"], {"Cache-Control": "no-cache"})

        def do_POST(self):
            parts = unquote(urlparse(self.path).path).split("/")[1:]
            if len(parts) != 2 or parts[1] != "mark" or store.folder(parts[0]) is None:
                return self.error(404, "not found")
            name = parts[0]
            try:
                n = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(min(n, 65536)) or b"{}")
            except ValueError:
                return self.error(400, "bad JSON")
            if not isinstance(body, dict):
                return self.error(400, "bad JSON")
            crop, verdict, comment = body.get("crop"), body.get("verdict", ""), body.get("comment", "")
            if not isinstance(comment, str) or verdict not in VERDICTS:
                return self.error(400, "verdict must be 'mal' or '' and comment text")
            known = {c["id"] for c in json.loads((store.folder(name) / "data.json").read_text(encoding="utf-8"))["crops"]}
            if crop not in known:
                return self.error(404, "no such crop")
            row = store.add(name, crop, verdict, comment.strip()[:1000])
            self.json({"ok": True, "row": row})

    return Handler


def make_server(store: Store, host: str = "127.0.0.1", port: int = 0) -> ThreadingHTTPServer:
    srv = ThreadingHTTPServer((host, port), make_handler(store))
    srv.daemon_threads = True
    return srv


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m lab.granular.full.g4_server", description="The server of the G4 pages")
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8104)
    ap.add_argument("--runs", type=Path, default=DEFAULT_RUNS)
    ap.add_argument("--crops", type=Path, default=DEFAULT_CROPS)
    ap.add_argument("--reviews", type=Path, default=DEFAULT_REVIEWS)
    a = ap.parse_args(argv)
    store = Store(a.runs, a.crops, a.reviews)
    srv = make_server(store, a.host, a.port)
    print(f"g4 server on http://{a.host}:{a.port}/  runs={a.runs} reviews={a.reviews}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
