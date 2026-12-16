"""The 09 reader pool (``lab.fast.pool``): order, bounded queues, the OOM retry path, error reporting, a dead worker; with a fake chain (no GPU, no weights, no PDFs).

The fake chain, page cutter and reader live in this module; the pool's processes (spawn) import it by name (``test_fast_pool:...``)."""

from __future__ import annotations

import os
import time

import pytest

from lab.fast import pool as P


# ------------------------------------------------------------------------------------------------------------------------------ the fakes (run inside the pool's processes)


class OutOfMemoryError(RuntimeError):  # the name is what the pool looks for (torch.OutOfMemoryError)
    pass


class FakeChain:
    def __init__(self, device="cpu", threads=1):
        self.device, self.threads = device, threads
        self.tries: dict = {}


def fake_chain(device="cpu", threads=1):
    return FakeChain(device, threads)


def lineas_of(page: int) -> int:
    return 1 + page % 5  # page 5 -> 1 línea, page 4 -> 5 líneas


def fake_prep(path: str, page: int):
    """(seg, [(linea number, linea object, bytes)]); a page numbered 99 does not cut; 98 has no music; ``big`` in the path: 100 MB lines"""
    if page == 99:
        raise ValueError("cannot segment page 99")
    if page == 98:
        return ("seg", page), []
    nbytes = 100 * 2**20 if "big" in path else 1000
    return ("seg", page), [(k, {"page": page, "linea": k, "path": path}, nbytes) for k in range(1, lineas_of(page) + 1)]


def fake_read(chain: FakeChain, ln: dict, seg):
    page, k = ln["page"], ln["linea"]
    assert seg == ("seg", page)
    key = (page, k)
    chain.tries[key] = chain.tries.get(key, 0) + 1
    time.sleep(0.05 if k == 1 else 0.005)  # the first línea of a page is the slowest: lineas finish out of order
    if page == 11 and k == 1 and chain.tries[key] == 1:
        raise OutOfMemoryError("CUDA out of memory. Tried to allocate 20.00 GiB")  # fails once, reads at the retry
    if page == 12 and k == 2:
        raise OutOfMemoryError("CUDA out of memory. always")  # fails at the retry as well
    if page == 13 and k == 1:
        raise ValueError("a plain error of the línea")
    if page == 14 and k == 2:
        os._exit(7)  # the worker dies
    return f"ann {page}:{k} tries {chain.tries[key]}", {"worker_pid": os.getpid()}


def _pool(**kw) -> P.Pool:
    base = dict(workers=3, threads=1, device="cpu", chain="test_fast_pool:fake_chain", prep="test_fast_pool:fake_prep", read="test_fast_pool:fake_read", prep_workers=2)
    base.update(kw)
    return P.Pool(**base)


def _jobs(pages, path="/x/a.pdf"):
    return [(path, p) for p in pages]


# ------------------------------------------------------------------------------------------------------------------------------ pure helpers


def test_parse_cores():
    assert P.parse_cores("16-19") == [16, 17, 18, 19]
    assert P.parse_cores("16,20-21") == [16, 20, 21]
    assert P.parse_cores(None) is None and P.parse_cores("") is None
    assert P.parse_cores([3, 1]) == [1, 3]


def test_worker_cores_slices_and_wraps():
    p = P.Pool(workers=4, threads=2, device="cpu", cores="16-21")
    assert [p.worker_cores(i) for i in range(4)] == [[16, 17], [18, 19], [20, 21], [16, 17]]
    assert P.Pool(workers=2, threads=1, device="cpu", cores="16-17", pin=False).worker_cores(0) is None
    assert P.Pool(workers=2, threads=1, device="cpu").worker_cores(0) is None


def test_gpu_slots_and_defaults():
    import threading
    import time

    d = P.Pool(workers=2, threads=1, device="cuda")
    assert d.gpu_slots == 1 and d.big_lock is not None and d.cfg["empty_cache"] is True  # the lock and the empty cache are the defaults
    assert P.Pool(workers=2, threads=1, device="cpu").big_lock is None  # no card, no lock
    assert P.Pool(workers=2, threads=1, device="cuda", big_lock=False).big_lock is None
    assert P.Pool(workers=2, threads=1, device="cuda", empty_cache=False).cfg["empty_cache"] is False
    one = d.big_lock
    assert one.acquire(False) and not one.acquire(False)  # one slot: a lock
    one.release()
    two = P.Pool(workers=4, threads=1, device="cuda", gpu_slots=2).big_lock
    assert two.acquire(False) and two.acquire(False) and not two.acquire(False)
    two.release()
    two.release()
    sem = P.Pool(workers=6, threads=1, device="cuda", gpu_slots=2).big_lock
    now, peak, guard = [0], [0], threading.Lock()

    def use():  # what Scene._guard_big_raw does: ``with self.big_lock:``
        with sem:
            with guard:
                now[0] += 1
                peak[0] = max(peak[0], now[0])
            time.sleep(0.05)
            with guard:
                now[0] -= 1

    ts = [threading.Thread(target=use) for _ in range(6)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert peak[0] == 2


def test_is_oom():
    assert P.is_oom("torch.OutOfMemoryError: CUDA out of memory") and P.is_oom("x CUDA out of memory y")
    assert not P.is_oom("ValueError: nope")


# ------------------------------------------------------------------------------------------------------------------------------ the pool


def test_results_come_in_reading_order_with_every_línea():
    pages = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 20, 21]
    with _pool() as pool:
        res = list(pool.read_pages(_jobs(pages)))
        st = pool.stats()
    assert [r.page for r in res] == pages
    for r in res:
        assert [x.linea for x in r.lineas] == list(range(1, lineas_of(r.page) + 1))
        assert all(x.ok and x.ann == f"ann {r.page}:{x.linea} tries 1" for x in r.lineas)
        assert r.seconds > 0 and r.error is None
    assert st["lineas"] == sum(lineas_of(p) for p in pages) and st["failed"] == st["oom"] == st["retried"] == 0
    assert len({x.worker for r in res for x in r.lineas}) > 1  # the work was shared


def test_two_pdfs_and_a_second_run_on_the_same_pool():
    with _pool(workers=2) as pool:
        a = list(pool.read_pages([("/x/a.pdf", 3), ("/x/b.pdf", 3), ("/x/a.pdf", 4)]))
        b = list(pool.read_pages([("/x/b.pdf", 7)]))
    assert [(r.pdf, r.page) for r in a] == [("/x/a.pdf", 3), ("/x/b.pdf", 3), ("/x/a.pdf", 4)]
    assert [(r.pdf, r.page, len(r.lineas)) for r in b] == [("/x/b.pdf", 7, 3)]


def test_a_run_left_open_is_refused():
    with _pool(workers=1) as pool:
        it = pool.read_pages(_jobs([1, 2, 3]))
        next(it)
        with pytest.raises(RuntimeError, match="still open"):
            next(pool.read_pages(_jobs([4])))


def test_queues_are_bounded_by_count_bytes_and_open_pages():
    # 100 MB per línea, 250 MB of budget: at most 2 líneas in flight whatever the workers; 4 open pages at most
    with _pool(workers=4, max_bytes=250 * 2**20, max_open_pages=4) as pool:
        res = list(pool.read_pages(_jobs(range(1, 11), "/x/big.pdf")))
        st = pool.stats()
    assert all(x.ok for r in res for x in r.lineas)
    assert st["max_bytes_seen"] <= 250 * 2**20 and st["max_inflight_seen"] <= 2
    assert st["max_open_seen"] <= 4
    with _pool(workers=4, max_inflight=3, max_open_pages=2) as pool:
        list(pool.read_pages(_jobs(range(1, 11))))
        st = pool.stats()
    assert st["max_inflight_seen"] <= 3 and st["max_open_seen"] <= 2


def test_a_línea_bigger_than_the_byte_budget_still_goes_through_alone():
    with _pool(workers=2, max_bytes=10 * 2**20) as pool:
        res = list(pool.read_pages(_jobs([4], "/x/big.pdf")))
        st = pool.stats()
    assert len(res[0].lineas) == 5 and all(x.ok for x in res[0].lineas) and st["max_inflight_seen"] == 1


def test_oom_is_retried_once_and_counted():
    with _pool() as pool:
        res = list(pool.read_pages(_jobs([10, 11, 12])))  # page 11: 2 líneas, the first fails once; page 12: línea 2 fails twice
        st = pool.stats()
    p11, p12 = res[1], res[2]
    first = p11.lineas[0]
    assert first.ok and first.oom == 1 and first.retried == 1 and first.oom_again == 0 and first.ann == "ann 11:1 tries 2"
    bad = p12.lineas[1]
    assert not bad.ok and bad.oom == 1 and bad.retried == 1 and bad.oom_again == 1 and "out of memory" in bad.error
    assert p12.lineas[0].ok and p12.lineas[2].ok  # the others of its page are read
    assert (st["oom"], st["retried"], st["retry_failed"], st["failed"]) == (2, 2, 1, 1)


def test_an_error_is_reported_per_línea_and_never_dropped():
    with _pool() as pool:
        res = list(pool.read_pages(_jobs([13, 3])))
        st = pool.stats()
    bad = res[0].lineas[0]
    assert bad.ann is None and "a plain error of the línea" in bad.error and bad.oom == 0 and bad.retried == 0
    assert all(x.ok for x in res[0].lineas[1:]) and all(x.ok for x in res[1].lineas)
    assert st["failed"] == 1 and st["lineas"] == lineas_of(13) + lineas_of(3)


def test_a_page_that_does_not_cut_is_a_page_error_and_a_page_without_music_is_empty():
    with _pool(workers=2) as pool:
        res = list(pool.read_pages(_jobs([1, 99, 98, 2])))
    assert [r.page for r in res] == [1, 99, 98, 2]
    assert "cannot segment page 99" in res[1].error and res[1].lineas == []
    assert res[2].error is None and res[2].lineas == []
    assert all(x.ok for x in res[3].lineas)


def test_a_worker_that_dies_fails_its_línea_and_is_started_again():
    with _pool(workers=2) as pool:
        res = list(pool.read_pages(_jobs([14, 15, 16, 17, 18, 19, 20, 21])))
        st = pool.stats()
    dead = res[0].lineas[1]
    assert dead.ann is None and "died" in dead.error
    assert all(x.ok for r in res for x in r.lineas if x is not dead)
    assert st["worker_deaths"] == 1 and st["failed"] == 1
    assert len(pool.procs) == 2


def test_close_is_idempotent_and_stops_the_processes():
    pool = _pool(workers=2).start()
    procs = list(pool.procs.values()) + list(pool.pprocs.values())
    pool.close()
    pool.close()
    assert not any(p.is_alive() for p in procs)


def test_the_heat_guard_stops_on_one_sample_above_95_and_logs_every_sample(monkeypatch, tmp_path):
    """the safety limit of the machine: ONE sample above 95 C stops the run (no average, no second chance); 95.0 itself does not; every sample is logged"""
    temps = iter([60.0, 95.0, 95.1, 50.0])
    monkeypatch.setattr(P, "_sensors_temp", lambda: next(temps, 50.0))
    monkeypatch.setattr(P, "_nvsmi", lambda args: [])
    hits = []
    mon = P.Monitor(lambda: [], lambda: hits.append(1), temp_s=0.05, log=tmp_path / "temps.csv")
    assert mon.temp_s == 0.05 and P.Monitor(lambda: [], lambda: None).temp_s == 2.0 and P.HOT_C == 95.0  # sampled every 2 s by default
    mon.start()
    deadline = time.time() + 5
    while not hits and time.time() < deadline:
        time.sleep(0.02)
    mon.stop.set()
    assert hits == [1] and mon.hot and mon.hot_c == 95.1
    rows = [line.split(",") for line in (tmp_path / "temps.csv").read_text().splitlines()]
    assert [float(r[2]) for r in rows][:3] == [60.0, 95.0, 95.1]
