"""final4/measure.py: the calls of a set counted from calls.jsonl (nothing here reads the data of /mnt/ssd2)."""

import json

from lab.granular.final4 import measure as M


def test_calls_summary(tmp_path):
    log = tmp_path / "calls.jsonl"
    rows = [
        {"tag": "f4-gval/sonnet-v2/a", "seconds": 10.0, "ok": True, "usage": {"output_tokens": 5}, "cost_usd": 0.5, "ts": "2026-12-12T23:00:00"},
        {"tag": "f4-gval/sonnet-v2/a#repair", "seconds": 4.0, "ok": True, "usage": {"output_tokens": 1}, "ts": "2026-12-12T23:00:10"},
        {"tag": "verify/f4-gval/sonnet-v2/a/1", "seconds": 2.0, "ok": False, "usage": {}, "ts": "2026-12-12T23:01:00"},
        {"tag": "doubt/f4-gval/a/0", "seconds": 3.0, "ok": True, "usage": {"output_tokens": 2}, "ts": "2026-12-12T23:02:00"},
        {"tag": "f4-pdev/sonnet-v2/b", "seconds": 99.0, "ok": True, "usage": {}, "ts": "2026-12-12T23:03:00"},  # the other set
        {"tag": "gval4/sonnet-v2/c", "seconds": 99.0, "ok": True, "usage": {}, "ts": "2026-12-10T10:00:00"},  # an older run
    ]
    log.write_text("".join(json.dumps(r) + "\n" for r in rows) + "not json\n")
    s = M.calls_summary("gval", log)
    assert {k: v["calls"] for k, v in s["by_kind"].items()} == {"full": 1, "full-repair": 1, "verify": 1, "doubt": 1}
    assert s["total"] == {"calls": 4, "seconds": 19.0, "failed": 1}
    assert s["tokens"] == {"output_tokens": 8} and s["cost_usd"] == 0.5
    assert (s["first"], s["last"]) == ("2026-12-12T23:00:00", "2026-12-12T23:02:00")
    assert M.calls_summary("pdev", log)["total"]["calls"] == 1
