"""The background render of a piece into segments of ten seconds (implementation 10, Phase 3).

A piece at a tempo is a **stream**: a folder ``sound-<key>/`` in the part's ``pdf/`` folder with ``seg-0000.flac``,
``seg-0001.flac``, ... (16-bit stereo 44.1 kHz FLAC, exact 10.000 s each, the last one shorter) and ``state.json``
(tempo, total samples, segment count, the segments that are ready, the wet level of the room, the failure). The key names the notes, the bar lines, the sound setting, the engine version and the tempo
(:func:`aitu_backend.sound.render.stream_key`), so a segment of a key never changes: a browser keeps it for good.

What is rendered is what is wanted:

* a **preview** wants segment 0 only (the first piece of the performance, which ends after 10.4 s of audio);
* **Save** wants them all, in order, piece by piece (about 20 s of audio each), up to four renderer processes together;
* a request for a segment that is not ready wants it **first**: the pieces it needs go to the front of the line.

Every piece is played by a worker thread (:func:`aitu_backend.sound.segments.play`), then finished and added into the
segments one piece at a time (:func:`aitu_backend.sound.segments.contribute`); a segment is limited, written and marked
ready as soon as every piece that reaches it is in. The state of a job lives in memory while it runs and in
``state.json`` after; the render of a piece that was stopped by a restart goes on from the segments that were written.
"""

from __future__ import annotations

import json
import logging
import shutil
import threading
from collections import OrderedDict
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import soundfile as sf

from aitu_backend.pmn.notes import Notes
from aitu_backend.sound import segments, setting

__all__ = [
    "KEEP_KEYS",
    "WORKERS",
    "Job",
    "Progress",
    "Source",
    "forget",
    "layout_for",
    "progress_of",
    "prune",
    "request",
    "segment_path",
    "start",
    "wait_idle",
]

log = logging.getLogger(__name__)

#: How many pieces play together (renderer processes): the machine is shared.
WORKERS = 4
#: How many streams of a part folder are kept besides the ones that are protected (the tempos that were saved).
KEEP_KEYS = 4
#: The layout of ``state.json``.
STATE_VERSION = 1
STATE_FILE = "state.json"

READY, PREPARING, FAILED = "ready", "preparing", "failed"


@dataclass
class Source:
    """What a render needs, taken in the caller's thread (the workers have no user)."""

    folder: Path
    key: str
    part_id: str
    tempo: float
    notes: Notes
    bar_ms: list[float]
    sound: setting.SoundSetting


@dataclass(frozen=True)
class Progress:
    """Where a stream is: the segments that are ready, and whether what was asked for is done."""

    key: str
    tempo: float
    count: int
    total_samples: int
    ready: list[int]
    #: ``"preparing"`` while a render has segments to make, ``"failed"`` after an error, else ``"ready"``.
    state: str
    error: str | None = None


def segment_path(folder: Path, index: int) -> Path:
    return folder / f"seg-{index:04d}.flac"


# ------------------------------------------------------------------------------------------------- state files


def _read_state(folder: Path) -> dict | None:
    try:
        data = json.loads((folder / STATE_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and data.get("version") == STATE_VERSION else None


def _write_state(job: Job) -> None:
    layout = job.layout
    data = {
        "version": STATE_VERSION,
        "key": job.src.key,
        "tempo": layout.tempo,
        "rate": segments.SAMPLE_RATE,
        "segment_samples": segments.SEGMENT_SAMPLES,
        "total_samples": layout.total,
        "segment_count": layout.count,
        "ready": sorted(job.ready),
        "wet": job.wet,
        "failed": job.error,
    }
    job.src.folder.mkdir(parents=True, exist_ok=True)
    tmp = job.src.folder / (STATE_FILE + ".tmp")
    tmp.write_text(json.dumps(data), encoding="utf-8")
    tmp.replace(job.src.folder / STATE_FILE)


def _progress_from_state(data: dict, state: str, error: str | None) -> Progress:
    return Progress(
        key=str(data["key"]),
        tempo=float(data["tempo"]),
        count=int(data["segment_count"]),
        total_samples=int(data["total_samples"]),
        ready=sorted(int(i) for i in data.get("ready", [])),
        state=state,
        error=error,
    )


# --------------------------------------------------------------------------------------------------- the jobs

_cv = threading.Condition()
#: Renders that are queued, running or failed, by folder.
_jobs: dict[str, "Job"] = {}
_workers: list[threading.Thread] = []
_sequence = 0
#: The effects of a piece run one at a time (they use threads of their own).
_effects = threading.Lock()
#: The layouts of the last streams (a layout is made from the notes and cannot change for a key).
_layouts: "OrderedDict[str, segments.Layout]" = OrderedDict()
MAX_LAYOUTS = 6


def layout_for(src: Source) -> segments.Layout:
    """The layout of the stream (pieces, total length, segments), made once for a key."""
    with _cv:
        found = _layouts.get(src.key)
        if found is not None:
            _layouts.move_to_end(src.key)
            return found
    layout = segments.build(src.notes, src.bar_ms, src.sound, src.tempo)
    with _cv:
        _layouts[src.key] = layout
        while len(_layouts) > MAX_LAYOUTS:
            _layouts.popitem(last=False)
    return layout


class Job:
    """One stream being made. Everything but the audio work is changed with ``_cv`` held."""

    def __init__(self, src: Source, layout: segments.Layout, state: dict | None) -> None:
        global _sequence
        _sequence += 1
        self.seq = _sequence
        self.src = src
        self.layout = layout
        self.ready: set[int] = {int(i) for i in (state or {}).get("ready", [])}
        self.full = False
        self.wet: float | None = (state or {}).get("wet")
        #: The segments that someone is waiting for, and all the segments that are wanted.
        self.urgent: set[int] = set()
        self.wanted: set[int] = {0}
        #: The pieces that are played and added, and the ones that are being played.
        self.done: set[int] = set()
        self.running: set[int] = set()
        self.error: str | None = None
        self.dead = False
        self.assembler = segments.Assembler(layout, self._sink, skip=set(self.ready))
        #: One piece at a time is added and its segments are written.
        self.adding = threading.Lock()

    # ---- what is needed and in which order (with ``_cv`` held)

    def want_all(self) -> None:
        self.full = True
        self.wanted = set(range(self.layout.count))

    def missing(self) -> set[int]:
        return self.wanted - self.ready

    def needed_pieces(self) -> set[int]:
        pieces: set[int] = set()
        for index in self.missing():
            pieces.update(self.layout.deps(index))
        if pieces and self.wet is None and self.layout.room is not None:
            pieces.add(0)  # the wet level of the room is measured on the first piece
        return pieces - self.done

    def urgent_pieces(self) -> set[int]:
        out: set[int] = set()
        for index in self.urgent - self.ready:
            out.update(self.layout.deps(index))
        if out and self.wet is None and self.layout.room is not None:
            out.add(0)
        return out

    def finished(self) -> bool:
        return not self.missing()

    def progress(self) -> Progress:
        state = FAILED if self.error else READY if self.finished() else PREPARING
        return Progress(
            key=self.src.key,
            tempo=self.layout.tempo,
            count=self.layout.count,
            total_samples=self.layout.total,
            ready=sorted(self.ready),
            state=state,
            error=self.error,
        )

    # ---- the audio work (no lock held)

    def _sink(self, index: int, audio: np.ndarray) -> None:
        """Write a finished segment: the FLAC takes its name only when whole."""
        path = segment_path(self.src.folder, index)
        tmp = path.with_name(path.name + ".tmp")
        self.src.folder.mkdir(parents=True, exist_ok=True)
        sf.write(str(tmp), audio, segments.SAMPLE_RATE, format="FLAC", subtype="PCM_16")
        tmp.replace(path)
        with _cv:
            self.ready.add(index)
            self.urgent.discard(index)
            _write_state(self)
            _cv.notify_all()

    def run_piece(self, number: int) -> None:
        """Play piece ``number``, finish it, add it to the segments and write the segments that are final."""
        piece = self.layout.pieces[number]
        audio = segments.play(piece)
        with _cv:
            # The wet level of the room comes from the first piece: the others wait for it.
            while (
                self.layout.room is not None
                and number != 0
                and self.wet is None
                and not self.dead
                and not self.error
            ):
                _cv.wait(0.5)
            if self.dead or self.error:
                return
            wet = self.wet
        with _effects:
            added, measured = segments.contribute(self.layout, piece, audio, wet)
        with self.adding:
            with _cv:
                if self.dead:
                    return
                if self.wet is None and measured is not None:
                    self.wet = measured
                    _write_state(self)
                    _cv.notify_all()
            self.assembler.add(added, piece.lo)
            with _cv:
                self.done.add(number)
                final = sorted(
                    index
                    for index in self.missing()
                    if set(self.layout.deps(index)) <= self.done
                    and index not in self.assembler.finished
                )
            for index in final:
                self.assembler.finish(index)


def _start_workers() -> None:
    while len(_workers) < WORKERS:
        thread = threading.Thread(target=_worker, name=f"piano-stream-{len(_workers)}", daemon=True)
        _workers.append(thread)
        thread.start()


def _pick() -> tuple[Job, int] | None:
    """The piece to play next (with ``_cv`` held): urgent ones first, then the first piece of any stream and the
    previews, then the whole pieces in the order they were asked for, each in time order."""
    best: tuple[tuple[int, int, int], Job, int] | None = None
    for job in _jobs.values():
        if job.dead or job.error:
            continue
        urgent = job.urgent_pieces()
        for number in job.needed_pieces() - job.running:
            rank = 0 if number in urgent else 1 if (number == 0 or not job.full) else 2
            candidate = ((rank, job.seq, number), job, number)
            if best is None or candidate[0] < best[0]:
                best = candidate
    return (best[1], best[2]) if best else None


def _worker() -> None:
    while True:
        with _cv:
            while True:
                chosen = _pick()
                if chosen is not None:
                    break
                _cv.wait()
            job, number = chosen
            job.running.add(number)
        try:
            job.run_piece(number)
        except BaseException as exc:  # a failed piece fails its stream, not the worker
            log.warning("sound stream %s: piece %d failed: %s", job.src.key, number, exc)
            with _cv:
                job.error = str(exc) or type(exc).__name__
                try:
                    _write_state(job)
                except OSError:
                    pass
        finally:
            with _cv:
                job.running.discard(number)
                if job.finished() and not job.running and not job.error:
                    _jobs.pop(str(job.src.folder), None)
                _cv.notify_all()


# ------------------------------------------------------------------------------------------------ the entries


def start(
    src: Source,
    *,
    full: bool,
    want: Iterable[int] = (),
    urgent: bool = False,
    retry: bool = False,
) -> Progress:
    """Make sure the stream of ``src`` is being made, and say where it is.

    ``full`` wants every segment (Save); without it only segment 0 (the preview) and the segments of ``want``. ``urgent``
    puts the pieces of the segments of ``want`` first in the line. After a failure the state stays ``"failed"`` until a
    call with ``retry=True`` starts the render again."""
    layout = layout_for(src)
    where = str(src.folder)
    wanted = [i for i in want if 0 <= i < layout.count]
    with _cv:
        job = _jobs.get(where)
        if job is not None and job.error and retry:
            _jobs.pop(where, None)
            job = None
        if job is None:
            state = _read_state(src.folder)
            if state is not None and (
                state.get("key") != src.key or state.get("total_samples") != layout.total
            ):
                state = None  # not the stream of this key: made again
            if state is not None:
                state["ready"] = [i for i in state.get("ready", []) if segment_path(src.folder, i).is_file()]
                if state.get("failed") and not retry:
                    return _progress_from_state(state, FAILED, str(state["failed"]))
                state["failed"] = None
            job = Job(src, layout, state)
        if full:
            job.want_all()
        job.wanted.update(wanted)
        if urgent:
            job.urgent.update(wanted)
        if job.finished() and not job.running and not job.error:
            _jobs.pop(where, None)  # nothing to make: the files are there
            _touch(src.folder)
            return job.progress()
        _jobs[where] = job
        _cancel_previews(job)
        try:
            _write_state(job)
        except OSError as exc:
            log.warning("sound stream %s: state not written: %s", src.key, exc)
        _start_workers()
        _cv.notify_all()
        return job.progress()


def _cancel_previews(new: Job) -> None:
    """A new preview of a part drops the previews of that part that have not started: the user changed the tempo."""
    if new.full:
        return
    for where, job in list(_jobs.items()):
        if (
            job is not new
            and job.src.part_id == new.src.part_id
            and not job.full
            and not job.running
            and not job.done
            and not job.urgent
        ):
            job.dead = True
            _jobs.pop(where, None)


def request(src: Source, index: int) -> Progress:
    """A segment that is not ready is wanted now: its pieces go to the front of the line."""
    return start(src, full=False, want=[index], urgent=True)


def _touch(folder: Path) -> None:
    try:
        (folder / STATE_FILE).touch()
    except OSError:
        pass


def progress_of(folder: Path) -> Progress | None:
    """Where the stream in ``folder`` is, from the job that makes it or from its state file; ``None`` when it has
    neither (it was never made, or it was pruned)."""
    with _cv:
        job = _jobs.get(str(folder))
        if job is not None:
            return job.progress()
    data = _read_state(folder)
    if data is None:
        return None
    data["ready"] = [i for i in data.get("ready", []) if segment_path(folder, i).is_file()]
    error = data.get("failed")
    return _progress_from_state(data, FAILED if error else READY, error)


def prune(parent: Path, protect: set[str]) -> None:
    """Keep the :data:`KEEP_KEYS` newest streams of the folder, the streams of ``protect`` (the saved tempos) and the ones
    being made; delete the others."""
    try:
        folders = [p for p in parent.glob("sound-*") if p.is_dir()]
    except OSError:
        return
    with _cv:
        busy = {Path(where).name for where in _jobs}
    keep = {f"sound-{key}" for key in protect} | busy
    others = [p for p in folders if p.name not in keep]

    def stamp(path: Path) -> int:
        try:
            return (path / STATE_FILE).stat().st_mtime_ns
        except OSError:
            return 0

    others.sort(key=stamp, reverse=True)
    for old in others[KEEP_KEYS:]:
        shutil.rmtree(old, ignore_errors=True)


def forget() -> None:
    """Drop the renders that are not running and the layouts kept (the tests start from nothing)."""
    with _cv:
        for where, job in list(_jobs.items()):
            if not job.running:
                job.dead = True
                _jobs.pop(where, None)
        _layouts.clear()


def wait_idle(timeout: float = 60.0) -> None:
    """Return when no piece is queued or running (the tests wait for the workers with it)."""
    import time  # noqa: PLC0415

    end = time.monotonic() + timeout
    with _cv:
        while time.monotonic() < end:
            if all(
                job.dead or job.error or (not job.running and not job.needed_pieces())
                for job in _jobs.values()
            ):
                return
            _cv.wait(0.05)
