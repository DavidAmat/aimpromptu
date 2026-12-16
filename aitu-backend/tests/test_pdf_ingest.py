"""The ingest job (implementation 09, Phase 5): a book of two works that share a page goes through the whole job with a fake chain
(the real second pass, the real project writing, the real child processes; no GPU, no weights), stop and resume, a crash between
every two steps of the writing, the failures in the report, the LLM failing, giving way to a waiting GPU job, the API's rights.
"""

from __future__ import annotations

import io
import os
import threading
import time
from pathlib import Path
from typing import Any

import pymupdf
import pytest
from fastapi.testclient import TestClient

from aitu_backend.auth.context import CurrentUser
from aitu_backend.db.database import session
from aitu_backend.db.models import Project
from aitu_backend.db.users import ensure_master_user
from aitu_backend.main import create_app
from aitu_backend.ocr import reader as ocr_reader
from aitu_backend.ocr.reader import Linea
from aitu_backend.pdf_ingest import filing, job as ingest, state, work_piece
from aitu_backend.pdf_piece import piece, reading
from aitu_backend.skeleton.model import FileHint, Part, Pos, Printed, Skeleton, Work
from aitu_backend.storage import paths
from aitu_backend.transcription import jobs, pipeline

import pdf_ingest_fakes as fakes

TESTS = str(Path(__file__).parent)
READER = {
    "chain": "pdf_ingest_fakes:chain",
    "prep": "pdf_ingest_fakes:prep",
    "read": "pdf_ingest_fakes:read",
}
OPTIONS = {
    "fn": "pdf_ingest_fakes:stage",
    "segmenter": "pdf_ingest_fakes:segment",
    "device": "cpu",
    "processes": 2,
    "title_prefix": "09 trial ",
}


class Crash(BaseException):
    """A simulated crash: not an Exception, so nothing in the job catches it."""


def book(pages: int = 6) -> bytes:
    doc = pymupdf.open()
    for k in range(pages):
        doc.new_page(width=595, height=842).insert_text((72, 72), f"Page {k + 1}")
    return doc.tobytes()


def a_skeleton() -> Skeleton:
    """Two works that share page 3: (1,1)-(3,2) and (3,3)-(6,1); page 4 has no music."""
    one = Work(
        1,
        Pos(1, 1),
        Pos(3, 2),
        Printed(title="First piece", opus="Op. 1"),
        parts=[Part(1, Pos(2, 1), "movement", "II")],
    )
    two = Work(2, Pos(3, 3), Pos(6, 1), Printed(title="Second piece"))
    return Skeleton("Test/book.pdf", "book", "", 6, {1: "music"}, [one, two], FileHint("book"))


@pytest.fixture
def chain(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    paths.ensure_database_tree()
    ensure_master_user()
    sk = tmp_path / "fake.skel.json"
    a_skeleton().save(sk)
    monkeypatch.setattr(reading, "READER", READER)
    monkeypatch.setattr(reading.networks, "check", lambda: Path("/weights"))
    monkeypatch.setattr(
        reading.networks, "readers_that_fit", lambda *a, **k: 64
    )  # not this machine's load
    monkeypatch.setattr(ingest.room, "processes", lambda *a, **k: 8)
    monkeypatch.setattr(ingest.room, "over", lambda now: None)
    monkeypatch.setattr(ingest, "ROOM_WAIT_S", 0.05)
    monkeypatch.setattr(ingest, "ROOM_WATCH_S", 0.05)
    monkeypatch.setattr(work_piece, "FAULT", None)
    monkeypatch.setattr(ingest, "FORCE_QUEUE", None)
    monkeypatch.setenv("PYTHONPATH", TESTS)
    monkeypatch.setenv("FAKE_SKELETON", str(sk))
    monkeypatch.setenv(
        "AITU_OMR_CPU_CORES", ",".join(map(str, sorted(os.sched_getaffinity(0))[-4:]))
    )
    for name in (
        "AITU_OMR_CPU_THREADS",
        "AITU_OMR_CPU_WORKERS",
        "AITU_OMR_GPU_WORKERS",
        "FAKE_BAD_PAGE",
        "FAKE_BAD_LINEA",
        "FAKE_LLM_FAIL",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("AITU_OMR_CPU_WORKERS", "2")
    monkeypatch.setenv("AITU_OMR_CPU_THREADS", "1")
    monkeypatch.setattr(filing, "file_work", lambda *a, **k: 7)
    return tmp_path


def make(tmp: Path, **options: Any) -> str:
    pdf = tmp / "book.pdf"
    pdf.write_bytes(book())
    return ingest.create(pdf, library_path="Test/book.pdf", **{**OPTIONS, **options})


def projects() -> list[str]:
    with session() as db:
        return [p.title for p in db.query(Project).order_by(Project.title)]


def part_of(job_id: str, index: int) -> str:
    return state.read_json(state.JobDir(job_id).work_file(index))["project_id"]


def expected_tuples(*page_lineas: tuple[int, int]) -> list[tuple]:
    result = ocr_reader.piece([Linea(p, k, fakes.annotation(p, k)) for p, k in page_lineas])
    body = result.pmn
    return sorted((int(k), round(float(on), 1)) for k, on in zip(body["key"], body["onMs"]))


def stored_tuples(part: str) -> list[tuple]:
    from aitu_backend.matrix.keys import LOWEST_MIDI

    return sorted(
        (e.midi_note - LOWEST_MIDI, round(e.start * 1000, 1))
        for e in pipeline.load_note_events(part).events
        if not e.removed
    )


W1 = [(1, 1), (1, 2), (2, 1), (2, 2), (2, 3), (3, 1), (3, 2)]
W2 = [(3, 3), (5, 1), (5, 2), (6, 1)]


# ------------------------------------------------------------------------------------------------ the whole job


def test_two_works_sharing_a_page_go_through_the_whole_job(chain: Path) -> None:
    job_id = make(chain)
    assert ingest.run_job(job_id) == "done"
    first, second = part_of(job_id, 1), part_of(job_id, 2)
    assert first != second and len(projects()) == 2
    assert all(t.startswith("09 trial ") for t in projects())
    # each línea in exactly one piece, in the right order: the notes are those of the second pass over those líneas
    assert stored_tuples(first) == expected_tuples(*W1)
    assert stored_tuples(second) == expected_tuples(*W2)
    assert len(W1) + len(W2) == sum(fakes.LINEAS.values())
    # the cut PDFs and the book info; the span is in the piece's own pages
    one, two = piece.info(first), piece.info(second)
    assert one["pages"] == 3 and two["pages"] == 4
    assert one["book"]["span"] == {"start": {"page": 1, "linea": 1}, "end": {"page": 3, "linea": 2}}
    assert two["book"]["span"] == {"start": {"page": 1, "linea": 3}, "end": {"page": 4, "linea": 1}}
    assert (
        two["book"]["bookPages"] == [3, 6]
        and two["book"]["libraryPath"] == "Test/book.pdf"
        and two["book"]["work"] == 2
    )
    assert one["book"]["parts"] == [
        {"index": 1, "kind": "movement", "heading": "II", "start": {"page": 2, "linea": 1}}
    ]
    assert one["read"]["lineas"] == len(W1) and two["read"]["lineas"] == len(W2)
    # no sound was made (the sound is made on demand), the filing hook was called, the segments are gone
    assert list(paths.pdf_dir(first).glob("sound-*.wav")) == []
    states = state.JobDir(job_id).work_states()
    assert [s["filing"]["status"] for s in states] == ["filed", "filed"]
    rep = ingest.report(job_id)
    assert (
        rep["status"] == "done"
        and rep["splitter"] == "decoder"
        and set(rep["times"]) >= {"segment", "skeleton", "read", "write", "total"}
    )
    assert [w["notes"] > 0 for w in rep["works"]] == [True, True]
    assert not state.JobDir(job_id).seg_dir.exists()
    # the span is respected when the piece is read again by the /pdf route's job (the neighbour's líneas on page 3 stay out)
    assert [
        (ln.page, ln.linea)
        for ln in piece.in_span([Linea(p, k, "x") for p in (1, 2, 3, 4) for k in (1, 2, 3)], first)
    ] == [(p, k) for p in (1, 2, 3) for k in (1, 2, 3) if (p, k) <= (3, 2)]
    assert piece.pages_of(list(range(1, 80)), 100, None) == list(range(1, 80))
    with pytest.raises(ValueError):
        piece.pages_of(list(range(1, 80)), 100)


def test_sound_is_optional(chain: Path) -> None:
    job_id = make(chain, sound=True)
    ingest.run_job(job_id)
    assert len(list(paths.pdf_dir(part_of(job_id, 1)).glob("sound-*.wav"))) == 1


def test_a_failed_page_and_a_failed_linea_are_in_the_report(
    chain: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_BAD_PAGE", "5")
    monkeypatch.setenv("FAKE_BAD_LINEA", "2:2")
    job_id = make(chain)
    assert ingest.run_job(job_id) == "done"
    rep = ingest.report(job_id)
    assert (
        list(rep["read_failed_pages"]) == ["5"]
        and "cannot cut page 5" in rep["read_failed_pages"]["5"]
    )
    assert rep["failed_lineas"] == 1
    w1, w2 = rep["works"]
    assert [(f["page"], f["linea"]) for f in w1["failed_lineas"]] == [(2, 2)] and w1[
        "status"
    ] == "written"
    assert [f["page"] for f in w2["failed_pages"]] == [5]
    # the others went on: the second work holds the lineas of its other pages
    assert stored_tuples(part_of(job_id, 2)) == expected_tuples((3, 3), (6, 1))
    assert stored_tuples(part_of(job_id, 1)) == expected_tuples(*[x for x in W1 if x != (2, 2)])


def test_the_llm_failing_keeps_the_decoders_skeleton_and_says_so(
    chain: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_LLM_FAIL", "1")
    job_id = make(chain)
    assert ingest.run_job(job_id) == "done"
    rep = ingest.report(job_id)
    assert rep["llm_failure"] == "the model could not be asked (fake)" and len(rep["works"]) == 2
    only_decoder = make(chain, structure="decoder")
    ingest.run_job(only_decoder)
    assert ingest.report(only_decoder)["llm_failure"] is None


# ------------------------------------------------------------------------------------------------ stop, resume, crashes


def test_stop_then_resume_does_only_what_is_missing(
    chain: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_SLEEP", "0.25")
    job_id = make(chain)
    ran: list[str] = []
    runner = threading.Thread(target=lambda: ran.append(ingest.run_job(job_id)))
    runner.start()
    job = state.JobDir(job_id)
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline and not list(job.pages_dir.glob("p*.json")):
        time.sleep(0.05)
    assert job.status() == "running"
    assert ingest.stop(job_id) is True
    runner.join(60)
    assert ran == ["stopped"] and job.status() == "stopped"
    done_pages = set(job.read_pages())
    assert 0 < len(done_pages) <= 5
    mtimes = {p: job.page_file(p).stat().st_mtime_ns for p in done_pages}
    monkeypatch.setenv("FAKE_SLEEP", "0.01")
    assert ingest.resume(job_id) == "done"
    assert len(projects()) == 2
    assert {
        p: job.page_file(p).stat().st_mtime_ns for p in done_pages
    } == mtimes  # a page with its file is not read again
    assert stored_tuples(part_of(job_id, 1)) == expected_tuples(*W1)


def test_a_job_that_says_running_with_nobody_holding_it_is_interrupted(chain: Path) -> None:
    job_id = make(chain)
    job = state.JobDir(job_id)
    job.update(status="running")
    assert job.status() == "interrupted"
    assert [j["status"] for j in state.list_jobs()] == ["interrupted"]
    held = job.lock
    held.acquire()
    try:
        assert job.status() == "running"
        with pytest.raises(state.AlreadyRunning):
            ingest.run_job(job_id)
    finally:
        held.release()
    assert ingest.resume(job_id) == "done"


@pytest.mark.parametrize("step", work_piece.STEPS)
@pytest.mark.parametrize("which", [1, 2])
def test_a_crash_between_every_two_steps_never_makes_a_second_project(
    chain: Path, step: str, which: int
) -> None:
    job_id = make(chain)

    def crash(name: str, index: int) -> None:
        if (name, index) == (step, which):
            work_piece.FAULT = None
            raise Crash(name)

    work_piece.FAULT = crash
    with pytest.raises(Crash):
        ingest.run_job(job_id)
    job = state.JobDir(job_id)
    assert job.status() == "interrupted"
    assert ingest.resume(job_id) == "done"
    assert len(projects()) == 2
    assert stored_tuples(part_of(job_id, 1)) == expected_tuples(*W1)
    assert stored_tuples(part_of(job_id, 2)) == expected_tuples(*W2)
    assert [s["filing"]["status"] for s in job.work_states()] == ["filed", "filed"]


def test_filing_failing_is_kept_and_a_resume_calls_it_again(
    chain: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []

    def failing(project_id, work, pdf_path, file_hint, sha1=None):
        calls.append(project_id)
        if len(calls) <= 2:
            raise RuntimeError("the catalog is down")
        return 3

    monkeypatch.setattr(filing, "file_work", failing)
    job_id = make(chain)
    assert ingest.run_job(job_id) == "done"
    assert [s["filing"]["status"] for s in state.JobDir(job_id).work_states()] == ["error", "error"]
    assert (
        len(projects()) == 2
        and "catalog is down" in ingest.report(job_id)["works"][0]["filing"]["error"]
    )
    state.JobDir(job_id).update(status="stopped")
    assert ingest.resume(job_id) == "done"
    assert [s["filing"]["status"] for s in state.JobDir(job_id).work_states()] == ["filed", "filed"]
    assert len(projects()) == 2  # the same projects


def test_filing_not_yet(monkeypatch: pytest.MonkeyPatch) -> None:
    """A catalog module that is missing (or has no ``file_work`` yet) is "not yet", never an error that loses the piece."""
    import sys

    import aitu_backend.library as library

    monkeypatch.setitem(sys.modules, "aitu_backend.library.classical", None)  # an import that fails
    monkeypatch.delattr(library, "classical", raising=False)
    with pytest.raises(filing.NotYet):
        filing.file_work("p", a_skeleton().works[0], "Test/book.pdf", None)


# ------------------------------------------------------------------------------------------------ giving way


def test_the_reading_gives_way_to_a_waiting_gpu_job(
    chain: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(ingest, "FORCE_QUEUE", True)
    monkeypatch.setenv("FAKE_SLEEP", "0.3")
    order: list[str] = []
    release = threading.Event()
    job_id = make(chain)
    runner = threading.Thread(target=lambda: ingest.run_job(job_id))
    runner.start()
    job = state.JobDir(job_id)
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline and not list(job.pages_dir.glob("p*.json")):
        time.sleep(0.05)
    # a user's transcription arrives (a GPU job): the reading ends after its open pages and goes behind it
    other = jobs.submit(
        lambda reporter: order.append("other") or "x", gpu=True, mirror_to_terminal=False
    )
    runner.join(120)
    release.set()
    for _ in range(300):  # the other job runs the moment the reading lets go of the GPU
        if other.finished:
            break
        time.sleep(0.1)
    assert (other.status, order, job.status(), runner.is_alive()) == (
        "done",
        ["other"],
        "done",
        False,
    ), (jobs._gpu._busy, len(jobs._gpu._waiting), jobs._gpu._worker.is_alive())
    assert not runner.is_alive() and job.status() == "done"
    assert ingest.report(job_id)["gave_way"] >= 1
    assert len(projects()) == 2 and stored_tuples(part_of(job_id, 2)) == expected_tuples(*W2)


# ------------------------------------------------------------------------------------------------ the API


def test_the_api_is_for_the_master_user_only(chain: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from aitu_backend.auth import dependencies

    client = TestClient(create_app())
    pdf = {"file": ("book.pdf", io.BytesIO(book()), "application/pdf")}
    monkeypatch.setattr(dependencies, "test_user", lambda: CurrentUser(99, "anna", "user"))
    for method, url in (
        ("get", "/pdf-ingest"),
        ("get", "/pdf-ingest/x"),
        ("post", "/pdf-ingest/x/stop"),
        ("post", "/pdf-ingest/x/resume"),
    ):
        assert getattr(client, method)(url).status_code == 403, url
    assert client.post("/pdf-ingest", files=pdf).status_code == 403
    # the master user: not a PDF -> 422; a PDF starts the job
    monkeypatch.setattr(
        dependencies, "test_user", lambda: CurrentUser(ensure_master_user(), "master", "master")
    )
    assert (
        client.post(
            "/pdf-ingest", files={"file": ("x.txt", io.BytesIO(b"hi"), "text/plain")}
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/pdf-ingest",
            files={"file": ("x.pdf", io.BytesIO(b"not a pdf at all"), "application/pdf")},
        ).status_code
        == 422
    )
    assert client.get("/pdf-ingest/nope").status_code == 404


def test_the_api_runs_a_job(chain: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ingest, "OPTIONS", {**ingest.OPTIONS, **OPTIONS})
    client = TestClient(create_app())
    sent = client.post(
        "/pdf-ingest",
        files={"file": ("book.pdf", io.BytesIO(book()), "application/pdf")},
        data={"libraryPath": "Test/book.pdf", "structure": "llm", "titlePrefix": "09 trial "},
    )
    assert sent.status_code == 202, sent.text
    ingest_id, app_job = sent.json()["ingestId"], sent.json()["jobId"]
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline and not jobs.get(app_job).finished:
        time.sleep(0.1)
    assert jobs.get(app_job).status == "done", jobs.get(app_job).error
    body = client.get(f"/pdf-ingest/{ingest_id}").json()
    assert (
        body["status"] == "done"
        and len(body["works"]) == 2
        and body["report"]["works"][0]["notes"] > 0
    )
    assert client.get("/pdf-ingest").json()["jobs"][0]["id"] == ingest_id
    assert client.post(f"/pdf-ingest/{ingest_id}/resume").status_code == 409  # done
    again = client.post(f"/pdf-ingest/{ingest_id}/resume", json={"retryFailed": True})
    assert (
        again.status_code == 409 and "no failed" in again.json()["detail"]
    )  # done, and nothing failed
    assert any(stage.stage == "write" for stage in jobs.get(app_job).history)
    state.JobDir(ingest_id).update(status="stopped")  # a stopped job goes on from the API too
    again = client.post(f"/pdf-ingest/{ingest_id}/resume")
    assert again.status_code == 202, again.text
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline and not jobs.get(again.json()["jobId"]).finished:
        time.sleep(0.1)
    assert client.get(f"/pdf-ingest/{ingest_id}").json()["status"] == "done"


# ------------------------------------------------------------------------------------------------ resume after failures


def children_of_this_process() -> list[int]:
    """Reading children (``pdf_piece.worker``) that this process started and that are alive."""
    me = os.getpid()
    out = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            stat = (entry / "stat").read_text().rsplit(")", 1)[1].split()
            cmd = (entry / "cmdline").read_bytes().decode(errors="replace")
        except OSError:
            continue
        if int(stat[1]) == me and stat[0] != "Z" and "aitu_backend.pdf_piece.worker" in cmd:
            out.append(int(entry.name))
    return out


def test_a_resume_after_the_reading_gave_up_reads_the_pages_and_writes_every_work(
    chain: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from aitu_backend.pdf_piece import networks

    def broken() -> Path:
        raise networks.NetworksError("the weights are not there (test)")

    monkeypatch.setattr(reading.networks, "check", broken)
    monkeypatch.setattr(ingest, "READ_ATTEMPTS", 2)
    job_id = make(chain)
    assert ingest.run_job(job_id) == "failed"
    job = state.JobDir(job_id)
    assert job.read()["error"].startswith("The reading failed") and projects() == []
    assert [(s["status"], s["retryable"]) for s in job.work_states()] == [("failed", True)] * 2
    assert job.read_pages() == {}
    monkeypatch.setattr(reading.networks, "check", lambda: Path("/weights"))
    assert ingest.resume(job_id) == "done"
    assert len(projects()) == 2
    assert stored_tuples(part_of(job_id, 1)) == expected_tuples(*W1)
    assert stored_tuples(part_of(job_id, 2)) == expected_tuples(*W2)
    assert [s["status"] for s in job.work_states()] == ["written", "written"]
    ids = [part_of(job_id, 1), part_of(job_id, 2)]
    assert ingest.resume(job_id) == "done" and len(projects()) == 2  # a done job stays as it is
    assert [part_of(job_id, 1), part_of(job_id, 2)] == ids


def test_retry_failed_reads_again_only_what_failed_and_writes_again_only_its_works(
    chain: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_BAD_PAGE", "5")  # W2 only
    monkeypatch.setenv("FAKE_BAD_LINEA", "2:2")  # W1 only
    job_id = make(chain)
    assert ingest.run_job(job_id) == "done"
    job = state.JobDir(job_id)
    assert ingest.failures(job_id) == {"pages": [2, 5], "works": [1, 2]}
    ids = [part_of(job_id, 1), part_of(job_id, 2)]
    # a plain resume leaves a done job alone, the failure is final
    assert ingest.resume(job_id) == "done"
    assert ingest.report(job_id)["failed_lineas"] == 1
    # a page that fails again stays in the report; the other is read and its work written again, in the same project
    monkeypatch.delenv("FAKE_BAD_LINEA")
    good = job.page_file(1).stat().st_mtime_ns
    assert ingest.resume(job_id, retry_failed=True) == "done"
    assert (
        job.page_file(1).stat().st_mtime_ns == good
    )  # a page that had not failed is not read again
    assert [part_of(job_id, 1), part_of(job_id, 2)] == ids and len(projects()) == 2
    assert stored_tuples(ids[0]) == expected_tuples(*W1)
    rep = ingest.report(job_id)
    assert rep["failed_lineas"] == 0 and list(rep["read_failed_pages"]) == ["5"]
    assert [f["page"] for f in rep["works"][1]["failed_pages"]] == [5]
    # the cause goes away: the next retry reads page 5 and writes work 2 again
    monkeypatch.delenv("FAKE_BAD_PAGE")
    assert ingest.resume(job_id, retry_failed=True) == "done"
    assert ingest.failures(job_id) == {"pages": [], "works": []}
    assert stored_tuples(ids[1]) == expected_tuples(*W2) and len(projects()) == 2
    assert [part_of(job_id, 1), part_of(job_id, 2)] == ids
    runs = len(job.read()["runs"])
    assert (
        ingest.resume(job_id, retry_failed=True) == "done" and len(job.read()["runs"]) == runs
    )  # nothing failed: no run


def test_a_reading_waiting_in_the_gpu_queue_does_nothing_after_the_job_stopped(
    chain: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(ingest, "FORCE_QUEUE", True)
    pids = chain / "pids"
    pids.mkdir()
    monkeypatch.setenv("FAKE_PIDS", str(pids))
    release = threading.Event()
    blocker = jobs.submit(lambda reporter: release.wait(60), gpu=True, mirror_to_terminal=False)
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline and blocker.status != "running":
        time.sleep(0.05)
    job_id = make(chain)
    runner = threading.Thread(target=lambda: ingest.run_job(job_id))
    runner.start()
    deadline = time.monotonic() + 60
    while (
        time.monotonic() < deadline and jobs.waiting_on_gpu() < 1
    ):  # the reading waits behind the blocker
        time.sleep(0.05)
    assert jobs.waiting_on_gpu() == 1
    ingest.stop(job_id)
    runner.join(60)
    job = state.JobDir(job_id)
    assert job.status() == "stopped" and not job.lock.held_by_other()
    release.set()
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline and (jobs.waiting_on_gpu() or jobs._gpu._busy):
        time.sleep(0.05)
    time.sleep(0.5)
    # the queued reading ran and returned at once: no pool, no reader process, no page file
    assert (
        list(pids.iterdir()) == [] and job.read_pages() == {} and children_of_this_process() == []
    )
    # a resume reads the pages itself, with no second reading beside it
    assert ingest.resume(job_id) == "done" and len(projects()) == 2


def test_stopping_leaves_no_reading_child_and_the_lock_is_kept_until_then(
    chain: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_SLEEP", "0.3")
    job_id = make(chain)
    seen: list[bool] = []
    runner = threading.Thread(target=lambda: ingest.run_job(job_id))
    runner.start()
    job = state.JobDir(job_id)
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline and not children_of_this_process():
        time.sleep(0.02)
    assert children_of_this_process()
    ingest.stop(job_id)
    while runner.is_alive():
        seen.append(
            job.lock.held_by_other() or not children_of_this_process()
        )  # never free with a child alive
        time.sleep(0.02)
    assert all(seen) and children_of_this_process() == [] and job.status() == "stopped"


def test_the_work_records_the_device_of_its_pages_and_the_reading_seconds(chain: Path) -> None:
    job_id = make(chain)
    ingest.run_job(job_id)
    for index, lineas in ((1, W1), (2, W2)):
        done = piece.info(part_of(job_id, index))["read"]
        assert done["device"] == "cpu" and done["seconds"] > 0 and done["lineas"] == len(lineas)
    assert {b["device"] for b in state.JobDir(job_id).read_pages().values()} == {"cpu"}


def test_a_skeleton_child_that_dies_gives_the_decoders_skeleton_and_the_report_names_it(
    chain: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_STAGE_CRASH", "1")
    job_id = make(chain)
    assert ingest.run_job(job_id) == "done"
    rep = ingest.report(job_id)
    assert (
        rep["splitter"] == "decoder" and "the skeleton child failed (exit 3)" in rep["llm_failure"]
    )
    assert len(rep["works"]) == 2 and len(projects()) == 2


# ------------------------------------------------------------------------------------------------------------ the machine's room


def test_the_job_starts_nothing_while_the_machine_is_busy(
    chain: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[int] = []

    def fit(*_a: Any, **_k: Any) -> int:
        asked.append(1)
        return 0 if len(asked) < 6 else 2

    monkeypatch.setattr(reading.networks, "readers_that_fit", fit)
    job_id = make(chain)
    assert ingest.run_job(job_id) == "done"
    body = ingest.report(job_id)
    assert body["times"]["waited_for_room"] > 0 and body["readers"] == [2]
    assert [w["status"] for w in body["works"]] == ["written", "written"]


def test_a_stop_ends_the_wait_for_room(chain: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ingest.room, "processes", lambda *a, **k: 0)
    job_id = make(chain)
    threading.Timer(0.5, lambda: ingest.stop(job_id)).start()
    assert ingest.run_job(job_id) == "stopped"


def test_the_reading_gives_room_back_and_goes_on(
    chain: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_SLEEP", "0.3")
    said: list[int] = []

    def over(_now: Any) -> str | None:
        said.append(1)
        return "RAM 85 % (limit 80 %)" if len(said) == 1 else None

    monkeypatch.setattr(ingest.room, "over", over)
    job_id = make(chain)
    assert ingest.run_job(job_id) == "done"
    body = ingest.report(job_id)
    assert body["gave_room"] == 1
    assert [w["status"] for w in body["works"]] == ["written", "written"]


def test_heat_stops_the_readers_at_once_and_the_job_goes_on(
    chain: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_SLEEP", "0.5")
    said: list[int] = []

    def over(_now: Any) -> str | None:
        said.append(1)
        return "HEAT 97 C (limit 95 C)" if len(said) == 2 else None

    monkeypatch.setattr(ingest.room, "over", over)
    job_id = make(chain)
    assert ingest.run_job(job_id) == "done"
    body = ingest.report(job_id)
    assert body["gave_room"] == 1 and len(body["readers"]) == 2 and body["read_error"] is None
    assert [w["status"] for w in body["works"]] == ["written", "written"]
