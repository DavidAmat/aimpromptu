"""The data of the review page: the datasets (read again when their files change), the ontology, the verdicts in
``reviews.jsonl`` and the drawings (a worker process per version of the engine code, cached on disk)."""

from __future__ import annotations

import csv
import hashlib
import json
import logging
import os
import selectors
import shutil
import subprocess
import sys
import threading
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

OCR = Path(__file__).resolve().parents[2]  # aitu-backend/ocr
BACKEND = OCR.parent
ONTOLOGY = OCR / "dataset" / "ontology.yaml"
REVIEWS = OCR / "dataset" / "reviews.jsonl"
RUNS = Path("/mnt/ssd2/aimpromptu/ocr/runs/review")
BACKUP = RUNS / "reviews-backup.jsonl"
#: The code a drawing depends on: a change of any of its mtimes is a new version (the cache key).
ENGINE_CODE = (
    OCR / "aitu_ocr" / "second_pass",
    OCR / "aitu_ocr" / "drawing.py",
    OCR / "aitu_ocr" / "annotation",
    BACKEND / "src" / "aitu_backend" / "sheet",
)
DRAW_TIMEOUT = 60.0
MADRID = ZoneInfo("Europe/Madrid")


def sha1(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def mtime(path: Path) -> int:
    try:
        return path.stat().st_mtime_ns
    except FileNotFoundError:
        return 0


# --- the datasets -------------------------------------------------------------------------------------------------


@dataclass
class Sample:
    dataset: str
    id: str
    crop: str
    section: str  # after the ontology's aliases
    subsection: str
    shows: str
    extra: dict  # the other fields of the line (status, proposed_by, gt, ...)


@dataclass
class Loaded:
    crops: dict[str, dict]
    samples: list[Sample]
    splits: dict[str, str] | None
    warnings: list[str]


@dataclass
class Dataset:
    name: str
    folder: Path
    images: Path
    _key: tuple = ()
    _loaded: Loaded | None = None

    def files(self) -> list[Path]:
        return [self.folder / n for n in ("crops.jsonl", "samples.jsonl", "splits.csv")]

    def load(self, aliases: dict[str, str]) -> Loaded:
        key = tuple(mtime(p) for p in self.files()) + (tuple(sorted(aliases.items())),)
        if self._loaded is None or key != self._key:
            self._loaded, self._key = self._read(aliases), key
        return self._loaded

    def _read(self, aliases: dict[str, str]) -> Loaded:
        warnings: list[str] = []
        crops = {str(o["id"]): o for o in _jsonl(self.folder / "crops.jsonl", ("id",), warnings)}
        samples = []
        for o in _jsonl(
            self.folder / "samples.jsonl", ("id", "crop", "section", "subsection"), warnings
        ):
            section, sub = str(o["section"]), str(o["subsection"])
            section, _, sub = aliases.get(f"{section}/{sub}", f"{section}/{sub}").partition("/")
            if str(o["crop"]) not in crops:
                warnings.append(f"muestra {o['id']}: no hay crop {o['crop']}")
            extra = {
                k: v
                for k, v in o.items()
                if k not in ("id", "crop", "section", "subsection", "shows")
            }
            samples.append(
                Sample(
                    self.name,
                    str(o["id"]),
                    str(o["crop"]),
                    section,
                    sub,
                    str(o.get("shows", "")),
                    extra,
                )
            )
        splits = None
        path = self.folder / "splits.csv"
        if path.is_file():
            with path.open(encoding="utf-8", newline="") as f:
                splits = {row["crop"]: row["split"] for row in csv.DictReader(f)}
        return Loaded(crops, samples, splits, [f"{self.name}: {w}" for w in warnings])

    def split(self, crop: str) -> str:
        loaded = self._loaded
        if loaded is None or loaded.splits is None:
            return ""
        return loaded.splits.get(crop, "sin split")

    def ann_path(self, crop: str) -> Path:
        return self.folder / "ann" / f"{crop}.ann"

    def ann(self, crop: str) -> str | None:
        try:
            return self.ann_path(crop).read_text(encoding="utf-8")
        except FileNotFoundError:
            return None


def _jsonl(path: Path, required: tuple[str, ...], warnings: list[str]) -> list[dict]:
    """The objects of a JSON lines file; a broken line is a warning, not an error (the page shows the rest)."""
    if not path.is_file():
        warnings.append(f"falta {path.name}")
        return []
    out = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            warnings.append(f"{path.name}:{number}: no es JSON")
            continue
        missing = [k for k in required if not isinstance(obj, dict) or k not in obj]
        if missing:
            warnings.append(f"{path.name}:{number}: faltan {', '.join(missing)}")
            continue
        out.append(obj)
    return out


# --- the ontology -------------------------------------------------------------------------------------------------


@dataclass
class Ontology:
    sections: dict[str, dict[str, dict]] = field(default_factory=dict)  # in the file's order
    aliases: dict[str, str] = field(default_factory=dict)
    error: str | None = None


_ontology: tuple[int, Ontology] | None = None


def ontology() -> Ontology:
    global _ontology
    key = mtime(ONTOLOGY)
    if _ontology is None or _ontology[0] != key:
        try:
            raw = yaml.safe_load(ONTOLOGY.read_text(encoding="utf-8")) or {}
            sections = {
                str(s): {str(k): (v or {}) for k, v in (subs or {}).items()}
                for s, subs in (raw.get("sections") or {}).items()
            }
            onto = Ontology(sections, {str(k): str(v) for k, v in (raw.get("aliases") or {}).items()})
        except Exception as exc:
            onto = Ontology(error=f"{type(exc).__name__}: {exc}")
        _ontology = (key, onto)
    return _ontology[1]


# --- the verdicts -------------------------------------------------------------------------------------------------


class Reviews:
    """The verdicts of ``reviews.jsonl``: the latest line per (dataset, sample) wins."""

    def __init__(self, path: Path, backup: Path | None = None):
        self.path = path
        self.backup = backup  # every line is appended here too (a copy; never read)
        self.lock = threading.Lock()
        self._key = -1
        self._latest: dict[tuple[str, str], dict] = {}
        self._lines: list[dict] = []

    def history(self) -> list[dict]:
        """Every verdict line of the file, oldest first (the latest per sample is ``latest()``)."""
        self.latest()
        with self.lock:
            return list(self._lines)

    def latest(self) -> dict[tuple[str, str], dict]:
        with self.lock:
            key = mtime(self.path)
            if key != self._key:
                latest: dict[tuple[str, str], dict] = {}
                lines: list[dict] = []
                if self.path.is_file():
                    for line in self.path.read_text(encoding="utf-8").splitlines():
                        try:
                            o = json.loads(line)
                            latest[(o["dataset"], o["sample"])] = o
                            lines.append(o)
                        except (json.JSONDecodeError, KeyError, TypeError):
                            continue
                self._latest, self._lines, self._key = latest, lines, key
            return dict(self._latest)

    def add(self, dataset: str, sample: str, crop: str, ann_sha1: str, verdict: str, note: str) -> dict:
        line = {
            "time": datetime.now(MADRID).isoformat(timespec="seconds"),
            "dataset": dataset,
            "sample": sample,
            "crop": crop,
            "ann_sha1": ann_sha1,
            "verdict": verdict,
            "note": note,
        }
        with self.lock:
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(line, ensure_ascii=False) + "\n")
                f.flush()
                os.fsync(f.fileno())
            if self.backup is not None:
                try:
                    self.backup.parent.mkdir(parents=True, exist_ok=True)
                    with self.backup.open("a", encoding="utf-8") as f:
                        f.write(json.dumps(line, ensure_ascii=False) + "\n")
                        f.flush()
                        os.fsync(f.fileno())
                except OSError:
                    logging.getLogger("uvicorn.error").exception("reviews backup failed")
        return line


def status(review: dict | None, ann_sha1: str | None) -> str:
    """``sin-revisar``, ``bien``, ``mal`` or ``cambiado`` (the annotation changed after the verdict)."""
    if review is None:
        return "sin-revisar"
    if review.get("ann_sha1") != ann_sha1:
        return "cambiado"
    return review.get("verdict", "sin-revisar")


# --- the drawings -------------------------------------------------------------------------------------------------


def engine_version() -> str:
    h = hashlib.sha1()
    for root in ENGINE_CODE:
        paths = [root] if root.is_file() else sorted(root.rglob("*.py"))
        for p in paths:
            if "__pycache__" in p.parts:
                continue
            h.update(f"{p.relative_to(BACKEND)}:{mtime(p)}\n".encode())
    return h.hexdigest()[:12]


class Drawer:
    """Draws with a worker process of the current version; answers are cached under ``cache/<version>/``."""

    def __init__(self, cache: Path):
        self.cache = cache
        self.lock = threading.Lock()
        self.proc: subprocess.Popen | None = None
        self.proc_version = ""
        self.spaces: dict[tuple[str, int], float | None] = {}

    def draw(self, ann: str, version: str | None = None) -> dict:
        version = version or engine_version()
        path = self.cache / version / f"{sha1(ann)}.json"
        if path.is_file():
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                pass
        ans = self._ask({"op": "draw", "ann": ann}, version)
        if not ans.get("worker_failed"):
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(ans), encoding="utf-8")
            tmp.replace(path)
        return ans

    def space(self, image: Path, version: str | None = None) -> float | None:
        key = (str(image), mtime(image))
        if key not in self.spaces:
            if not key[1]:
                return None
            ans = self._ask({"op": "space", "image": str(image)}, version or engine_version())
            if ans.get("worker_failed"):
                return None
            self.spaces[key] = ans.get("space")
        return self.spaces[key]

    def _start(self, version: str) -> None:
        self._stop()
        env = dict(os.environ)
        env["PYTHONPATH"] = os.pathsep.join([str(OCR), str(BACKEND / "src")])
        env.setdefault("CUDA_VISIBLE_DEVICES", "")
        for var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
            env[var] = "2"
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "lab.review.worker"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            env=env,
            cwd=BACKEND,
            text=True,
            encoding="utf-8",
        )
        self.proc_version = version
        for old in sorted(self.cache.glob("*"), key=mtime)[:-3] if self.cache.is_dir() else []:
            if old.is_dir() and old.name != version:
                shutil.rmtree(old, ignore_errors=True)

    def _stop(self) -> None:
        if self.proc is not None:
            self.proc.kill()
            self.proc.wait()
            self.proc = None

    def _ask(self, req: dict, version: str) -> dict:
        with self.lock:
            if self.proc is None or self.proc.poll() is not None or self.proc_version != version:
                self._start(version)
            assert self.proc and self.proc.stdin and self.proc.stdout
            try:
                self.proc.stdin.write(json.dumps(req) + "\n")
                self.proc.stdin.flush()
                sel = selectors.DefaultSelector()
                sel.register(self.proc.stdout, selectors.EVENT_READ)
                ready = sel.select(DRAW_TIMEOUT)
                sel.close()
                line = self.proc.stdout.readline() if ready else ""
            except (BrokenPipeError, OSError) as exc:
                line, ready = "", [exc]
            if not line:
                why = "tardó más de 60 s" if not ready else "terminó sin responder"
                self._stop()
                return {
                    "svg": "",
                    "error": f"el proceso de dibujo {why} (ver el log)",
                    "problems": [],
                    "space": None,
                    "worker_failed": True,
                }
            return json.loads(line)

    def close(self) -> None:
        with self.lock:
            self._stop()
