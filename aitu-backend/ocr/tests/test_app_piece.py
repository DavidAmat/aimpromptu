"""The trial-piece tool (ocr/lab/app_piece.py) on a temporary storage folder (the conftest of tests/ is not loaded
here, so the test sets AITU_DATABASE_DIR itself and never reaches the real database)."""

import importlib.util
from pathlib import Path

import pytest

LAB = Path(__file__).resolve().parents[1] / "lab"
spec = importlib.util.spec_from_file_location("app_piece_tool", LAB / "app_piece.py")
ap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ap)

ANN = LAB / "trial_ann" / "accidentals-one-bar.ann"


@pytest.fixture
def storage(tmp_path, monkeypatch):
    from aitu_backend.db import database
    from aitu_backend.storage import locate

    folder = tmp_path / "db"
    folder.mkdir()
    monkeypatch.setenv("AITU_DATABASE_DIR", str(folder))
    monkeypatch.delenv("AITU_MASTER_USERNAME", raising=False)
    monkeypatch.delenv("AITU_MASTER_PASSWORD", raising=False)
    locate.forget()
    yield folder
    locate.forget()
    database.forget_engines()


def test_create_list_delete(storage):
    from aitu_backend.part_sheet import build, store
    from aitu_backend.sheet.sheet import f1
    from aitu_backend.transcription import pipeline

    made = ap.create([str(ANN)], "08 trial test")
    assert made["notes"] == 6 and made["url"].endswith(f"/projects/{made['project']}/sheet")
    assert [p for p in made["problems"] if p[1] == "error"] == []
    stored = store.load(made["part"])
    text = stored.text
    assert stored.record.printed and stored.record.reference == "pdf"
    assert f1.read(text).printed and build.is_printed(text)
    assert "F##5" in text and "B#4" in text and "E#5" in text
    assert pipeline.has_events(made["part"])
    assert [t["title"] for t in ap.trial_pieces()] == ["08 trial test"]
    assert ap.delete(made["project"]) == [made["project"]]
    assert ap.trial_pieces() == []


def test_refuses_a_name_that_is_not_a_trial(storage):
    with pytest.raises(SystemExit):
        ap.create([str(ANN)], "My real piece")


def test_delete_all_only_touches_trial_pieces(storage):
    from aitu_backend.db.users import master_user_id
    from aitu_backend.storage import bundle

    real = bundle.create_project(owner_id=master_user_id(), title="A real piece")
    ap.create([str(ANN)], "08 trial one")
    ap.create([str(ANN)], "08 trial two")
    assert len(ap.trial_pieces()) == 2
    with pytest.raises(SystemExit):
        ap.delete(real.id)
    assert len(ap.delete(None, everything=True)) == 2
    assert ap.trial_pieces() == []
    assert bundle.read_project(real.id).title == "A real piece"
