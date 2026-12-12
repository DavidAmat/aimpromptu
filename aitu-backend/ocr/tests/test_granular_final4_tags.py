"""final4/tags.py on hand-made readings and scenes: the kinds of fault a crop changed by (nothing here reads the data of /mnt/ssd2)."""

import json

from lab.granular.final4 import tags as T


def _w(folder, crop, text):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{crop}.ann").write_text(text)


def _scene(root, split, linea, staffs):
    (root / f"lineas-{split}").mkdir(parents=True, exist_ok=True)
    (root / f"lineas-{split}" / f"{linea}.json").write_text(json.dumps({"staffs": staffs}))


def test_kinds(tmp_path, monkeypatch):
    s6, b4, fin = tmp_path / "scene6", tmp_path / "base4", tmp_path / "final"
    crops = ["a", "b", "c", "d"]
    monkeypatch.setattr(T, "SCENE6", s6)
    monkeypatch.setattr(T, "crops_of", lambda s: crops)
    monkeypatch.setattr(T, "set_dir", lambda s: tmp_path)
    monkeypatch.setattr(T.base4, "reader_dir", lambda s: b4 / "reader")
    monkeypatch.setattr(T.base4, "scenes_dir", lambda s: b4 / "scenes")
    sp = T.SPLIT["gval"]
    for root in (b4 / "scenes", s6 / "trials" / "gval" / "pent-only" / "scenes"):
        root.mkdir(parents=True)
        (root / f"index-{sp}.json").write_text(json.dumps({"crops": {c: {"linea": f"l{c}"} for c in crops}}))
    for c in crops:
        _scene(b4 / "scenes", sp, f"l{c}", [{"index": 0}])
        _scene(s6 / "trials" / "gval" / "pent-only" / "scenes", sp, f"l{c}", [{"index": 0}] if c != "d" else [{"index": 0}, {"index": 1}])  # d: a staff was added
    for c in crops:
        _w(b4 / "reader", c, "base")
        _w(s6 / "gval" / "reader", c, "chain")
        _w(fin, c, "chain")
        for step in ("grupos", "zoom", "adornos", "parity"):
            _w(s6 / "trials" / "gval" / f"alone-{step}" / "reader", c, "base")
            _w(s6 / "trials" / "gval" / f"without-{step}" / "reader", c, "chain")
        _w(s6 / "trials" / "gval" / "pent-only" / "reader", c, "base")
    _w(s6 / "trials" / "gval" / "alone-zoom" / "reader", "a", "zoomed")  # a: the zoom step alone changes it
    _w(s6 / "trials" / "gval" / "without-parity" / "reader", "b", "other")  # b: the chain without parity differs
    _w(fin, "c", "checked")  # c: only the checker changed it
    _w(b4 / "reader", "d", "chain")  # d: the final reading equals base4's: no kind, but its staffs changed
    _w(s6 / "trials" / "gval" / "alone-zoom" / "reader", "d", "zoomed")  # ... and a step differs: still no kind, nothing changed
    k = T.kinds("gval", measured=False)
    assert k["a"] == ["zoom"] and k["b"] == ["place"]
    assert k["c"] == ["ia"]
    assert "pentagramas" in k["d"] and not set(k["d"]) & {"zoom", "grupos", "adornos", "place"}


def test_ia_better_worse(tmp_path, monkeypatch):
    s6, fin = tmp_path / "scene6", tmp_path / "final"
    monkeypatch.setattr(T, "SCENE6", s6)
    monkeypatch.setattr(T, "crops_of", lambda s: ["a", "b", "c"])
    monkeypatch.setattr(T, "set_dir", lambda s: tmp_path)
    monkeypatch.setattr(T.base4, "reader_dir", lambda s: tmp_path / "base")
    monkeypatch.setattr(T, "staffs_changed", lambda s, c: set())
    for c in "abc":
        _w(tmp_path / "base", c, "base")
        _w(s6 / "gval" / "reader", c, "chain")
        _w(fin, c, "checked")  # the checker changed all three
    crit = {s6 / "gval" / "reader": {"a": 3, "b": 1, "c": 2}, fin: {"a": 1, "b": 4, "c": 2}}
    monkeypatch.setattr(T, "critical_per_crop", lambda s, folder: crit[folder])
    k = {c: [x for x in v if x.startswith("ia")] for c, v in T.kinds("gval").items()}  # (no trial folders here: the step kinds are not looked at)
    assert k["a"] == ["ia", "ia_mejor"] and k["b"] == ["ia", "ia_peor"] and k["c"] == ["ia"]
