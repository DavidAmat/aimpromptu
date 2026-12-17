"""The classical music section (implementation 09, Phase 6): filing a work read from a PDF, the order of the page, the rules
of the title, the composer and the genre, ``/classical``, the ``classical`` flag of ``/projects``, and the fixture of the
browser checks. Two users sign in through ``/auth``; the works are made from skeletons written here (and, when the
machine has them, the real skeletons of the corpus)."""

from __future__ import annotations

import io
import json
import subprocess
import sys
import threading
from contextlib import redirect_stdout
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from aitu_backend.db import users
from aitu_backend.db.database import session
from aitu_backend.db.models import ClassicalWork, Project
from aitu_backend.library import classical, classical_fixture
from aitu_backend.main import create_app
from aitu_backend.skeleton.model import FileHint, Pos, Printed, Skeleton, Work
from aitu_backend.storage import bundle

pytestmark = pytest.mark.real_login

REAL_SKELETONS = Path("/mnt/ssd2/aimpromptu/ocr/skeleton/runs")


def client_of(username: str, password: str) -> TestClient:
    client = TestClient(create_app())
    answer = client.post("/auth/login", json={"username": username, "password": password})
    assert answer.status_code == 200, answer.text
    return client


@pytest.fixture()
def people() -> dict[str, tuple[int, TestClient]]:
    master_id = users.ensure_master_user()
    users.set_password(master_id, "master-password")
    anna = users.create_user("anna", "anna-password")
    return {
        "master": (master_id, client_of("master", "master-password")),
        "anna": (anna.id, client_of("anna", "anna-password")),
    }


def a_work(
    title: str | None = "NOCTURNE",
    opus: str | None = None,
    number: str | None = None,
    *,
    genre: str | None = "Nocturnes",
    genre_source: str = "title",
    composer: str | None = "Chopin",
    composer_source: str = "folder",
    group: str | None = None,
    key: str | None = None,
    printed_composer: str | None = None,
    review: bool = False,
    page: int = 1,
    derived: dict | None = None,
) -> Work:
    if derived is None:
        derived = {"genre": genre or "other", "genre_source": genre_source if genre else "none"}
        if composer:
            derived.update(composer=composer, composer_source=composer_source)
    return Work(
        index=1,
        start=Pos(page, 1),
        end=Pos(page + 2, 6),
        printed=Printed(title=title, opus=opus, number=number, key=key, composer=printed_composer),
        group=group,
        review=review,
        derived=derived,
    )


def file_one(owner: int, work: Work, pdf: str = "Chopin/nocturnes/nocturne.pdf", hint: FileHint | None = None, **kw) -> str:
    """A project of the owner's Personal Vault, titled as the ingest would title it, and filed."""
    project = bundle.create_project(owner_id=owner, title=classical.display_title(work, hint))
    classical.file_work(project.id, work, pdf, hint, **kw)
    return project.id


def row_of(project_id: str) -> ClassicalWork:
    with session() as db:
        row = db.scalar(select(ClassicalWork).where(ClassicalWork.project_id == project_id))
        assert row is not None
        return row


def works(client: TestClient) -> list[dict]:
    answer = client.get("/classical/works")
    assert answer.status_code == 200, answer.text
    return answer.json()["works"]


# --------------------------------------------------------------------------------------------------------------- filing


def test_filing_a_work_gives_it_a_row_and_the_page_lists_it(people: dict) -> None:
    master, client = people["master"]
    work = a_work("NOCTURNE", "Op. 9", "No. 2", key="E-flat Major")
    hint = FileHint("nocturne_op9_no2", "nocturne", "9", "2", None, True)
    project = file_one(master, work, "Chopin/nocturnes/nocturne_op9_no2.pdf", hint, source_sha1="a" * 40)
    row = row_of(project)
    assert (row.composer, row.composer_source, row.genre, row.genre_source) == ("Chopin", "folder", "Nocturnes", "title")
    assert (row.opus, row.number, row.musical_key) == ("Op. 9", "No. 2", "E-flat major")
    assert (row.first_page, row.first_linea, row.last_page, row.last_linea) == (1, 1, 3, 6)
    assert row.source_pdf == "Chopin/nocturnes/nocturne_op9_no2.pdf" and row.source_sha1 == "a" * 40
    assert row.printed["printed"]["title"] == "NOCTURNE" and row.printed["group"] is None
    assert row.review is False and row.edited == []
    [listed] = works(client)
    assert listed == {
        "projectId": project,
        "partId": project,
        "title": "Nocturne Op. 9 No. 2",
        "composer": "Chopin",
        "composerSource": "folder",
        "genre": "Nocturnes",
        "genreSource": "title",
        "opus": "Op. 9",
        "number": "No. 2",
        "musicalKey": "E-flat major",
        "catalogue": None,
        "review": False,
        "sourceFile": "nocturne_op9_no2.pdf",
        "firstPage": 1,
        "lastPage": 3,
        "opening": None,  # no sheet yet
    }


def test_the_movements_come_from_the_parts_of_the_work() -> None:
    from aitu_backend.skeleton.model import Part

    owner = users.ensure_master_user()
    work = a_work("SONATA", "Op. 13", genre="Sonatas")
    work.parts = [Part(1, Pos(2, 1), "movement", "Grave"), Part(2, Pos(4, 3), "movement", None)]
    row = row_of(file_one(owner, work))
    assert row.movements == [
        {"index": 1, "kind": "movement", "heading": "Grave", "page": 2, "linea": 1},
        {"index": 2, "kind": "movement", "heading": None, "page": 4, "linea": 3},
    ]


def test_filing_twice_is_the_same_row() -> None:
    owner = users.ensure_master_user()
    work = a_work("NOCTURNE", "Op. 9", "No. 2")
    project = bundle.create_project(owner_id=owner, title="x").id
    first = classical.file_work(project, work, "Chopin/n.pdf")
    second = classical.file_work(project, work, "Chopin/n.pdf")
    assert first == second
    with session() as db:
        assert db.scalar(select(func.count()).select_from(ClassicalWork)) == 1


def test_a_second_filing_never_overwrites_what_the_user_changed(people: dict) -> None:
    master, client = people["master"]
    work = a_work("NOCTURNE", "Op. 9", "No. 2")
    project = file_one(master, work)
    saved = client.patch(f"/classical/works/{project}", json={"opus": "Op. 9b", "composer": "F. Chopin", "title": "My title"})
    assert saved.status_code == 200, saved.text
    # the skeleton is read again (a new printed opus, number and genre): the changed fields stay, the others follow
    again = a_work("NOCTURNE", "Op. 10", "No. 3", genre="Waltzes", composer="Mozart")
    classical.file_work(project, again, "Mozart/other.pdf")
    row = row_of(project)
    assert (row.opus, row.composer, row.composer_source) == ("Op. 9b", "F. Chopin", "user")
    assert (row.number, row.genre, row.genre_source) == ("No. 3", "Waltzes", "title")
    assert row.source_pdf == "Mozart/other.pdf"
    assert {"opus", "composer", "title"} <= set(row.edited)
    # the title is the project's: a filing never changes it
    assert works(client)[0]["title"] == "My title"


def test_a_filing_does_not_raise_the_review_mark_again_after_a_save(people: dict) -> None:
    master, client = people["master"]
    work = a_work("NOCTURNE", "Op. 9", "No. 2", review=True)
    project = file_one(master, work)
    assert row_of(project).review is True
    assert client.patch(f"/classical/works/{project}", json={}).status_code == 200
    classical.file_work(project, work, "Chopin/n.pdf")
    assert row_of(project).review is False


def test_filing_errors_and_a_source_that_does_not_exist() -> None:
    owner = users.ensure_master_user()
    work = a_work()
    with pytest.raises(LookupError):
        classical.file_work("no-such-project", work, "Chopin/n.pdf")
    private = bundle.create_project(owner_id=owner, title="in the library", layer="private").id
    with pytest.raises(ValueError):
        classical.file_work(private, work, "Chopin/n.pdf")
    # the PDF is never opened, resolved or hashed: the path is kept as given and the hash is the caller's
    project = bundle.create_project(owner_id=owner, title="x").id
    gone = "Nowhere/at all/does-not-exist.pdf"
    assert not Path(gone).exists()
    classical.file_work(project, work, gone)
    row = row_of(project)
    assert (row.source_pdf, row.source_sha1) == (gone, None)
    classical.file_work(project, work, Path(gone), source_sha1="b" * 40)
    assert row_of(project).source_sha1 == "b" * 40


def test_a_work_is_filed_in_a_worker_thread_for_the_owner_of_the_project(people: dict) -> None:
    anna_id, _ = people["anna"]
    project = bundle.create_project(owner_id=anna_id, title="Anna's").id
    errors: list[BaseException] = []

    def work() -> None:
        try:
            classical.file_work(project, a_work(), "Chopin/n.pdf")
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    thread = threading.Thread(target=work)
    thread.start()
    thread.join()
    assert errors == []
    assert row_of(project).owner_id == anna_id


def test_a_work_without_derived_gets_the_rules_of_the_skeleton() -> None:
    owner = users.ensure_master_user()
    work = a_work("IMPROMPTU", "Op. 29", derived={})
    hint = FileHint("impromptu_op29", "impromptu", "29", None, None, True)
    row = row_of(file_one(owner, work, "Chopin/impromptus/impromptu_op29.pdf", hint))
    assert (row.composer, row.composer_source, row.genre, row.genre_source) == ("Chopin", "folder", "Impromptus", "title")


def test_importing_the_catalog_loads_no_torch_and_no_ocr() -> None:
    code = (
        "import sys; import aitu_backend.library.classical; "
        "bad = [m for m in sys.modules if m.split('.')[0] in ('torch', 'cv2') or m.startswith(('aitu_backend.ocr', 'aitu_backend.skeleton'))]; "
        "assert not bad, bad"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr


# ------------------------------------------------------------------------------------------------------------------ order


def test_the_page_is_in_order(people: dict) -> None:
    master, client = people["master"]
    for title, opus, genre, composer, page in [
        ("NOCTURNE", "Op. 10", "Nocturnes", "Chopin", 1),
        ("NOCTURNE", "Op. 9", "Nocturnes", "Chopin", 2),
        ("NOCTURNE", "Op. posth. 72", "Nocturnes", "Chopin", 3),
        ("NOCTURNE", None, "Nocturnes", "Chopin", 4),
        ("NOCTURNE", "Op. 2", "Nocturnes", "Chopin", 5),
        ("WALTZ", "Op. 18", "Waltzes", "Chopin", 6),
        ("LIED", None, None, "Chopin", 7),
        ("SONATA", "Op. 1", "Sonatas", "Brahms", 8),
        ("SONATA", "Op. 1", "Sonatas", "Zemlinsky", 9),
        ("SONATA", "Op. 1", "Sonatas", None, 10),
    ]:
        file_one(master, a_work(title, opus, genre=genre, composer=composer, page=page), f"{composer or 'x'}/f.pdf")
    listed = [(w["composer"], w["genre"], w["opus"]) for w in works(client)]
    assert listed == [
        ("Brahms", "Sonatas", "Op. 1"),
        ("Chopin", "Nocturnes", "Op. 2"),
        ("Chopin", "Nocturnes", "Op. 9"),
        ("Chopin", "Nocturnes", "Op. 10"),
        ("Chopin", "Nocturnes", "Op. posth. 72"),
        ("Chopin", "Nocturnes", None),
        ("Chopin", "Waltzes", "Op. 18"),
        ("Chopin", "Other", None),
        ("Zemlinsky", "Sonatas", "Op. 1"),
        ("Unknown composer", "Sonatas", "Op. 1"),
    ]


def test_the_works_of_a_genre_go_by_number_then_catalogue_then_file_and_page(people: dict) -> None:
    master, client = people["master"]
    # a name of its own each: two works with one title would be one work
    for name, (number, catalogue, pdf, page) in zip("PQRSU", [
        ("No. 10", None, "a.pdf", 1),
        ("No. 2", None, "b.pdf", 1),
        (None, "K. 331", "a.pdf", 1),
        (None, "K. 54", "a.pdf", 1),
        (None, "K. 54", "a.pdf", 0 + 7),
    ]):
        opus = f"Op. 5 {catalogue}" if catalogue else "Op. 5"
        work = a_work(f"SONATA {name}.", opus, number, genre="Sonatas", page=page)
        file_one(master, work, f"Mozart/{pdf}")
    got = [(w["number"], w["catalogue"], w["firstPage"]) for w in works(client)]
    assert got == [("No. 2", None, 1), ("No. 10", None, 1), (None, "K. 54", 1), (None, "K. 54", 7), (None, "K. 331", 1)]


# ---------------------------------------------------------------------------------------------------------- the title


def title_of(printed_title: str | None, opus: str | None = None, number: str | None = None, group: str | None = None,
             hint: FileHint | None = None) -> str:
    work = a_work(printed_title, opus, number, group=group)
    return classical.display_title(work, hint)


def book_hint() -> FileHint:
    return FileHint("piano_works_4", None, None, None, None, False)


def test_the_title_rules() -> None:
    # an all-capitals title is put in title case; other text is untouched
    assert title_of("NOCTURNE", "Op. 9", "No. 2") == "Nocturne Op. 9 No. 2"
    assert title_of("Impromptu", "Op. 29") == "Impromptu Op. 29"
    assert title_of("Sonata in c-sharp minor 'Moonlight'") == "Sonata in c-sharp minor 'Moonlight'"
    assert title_of("SONATA IN A MINOR") == "Sonata in A Minor"
    assert title_of("VARIATIONS BRILLANTES") == "Variations Brillantes"
    assert title_of("CHILDREN’S CORNER") == "Children’s Corner"
    # the opus and the number are not added twice
    assert title_of("Nocturne Op. 9 No. 2", "Op. 9", "No. 2") == "Nocturne Op. 9 No. 2"
    assert title_of("Ballade No. 1", "Op. 23", "No. 1") == "Ballade No. 1 Op. 23"
    # the print is read through its noise
    assert title_of("MARCHE FUNEBRE", "0p.72", "N02") == "Marche Funebre Op. 72 No. 2"
    assert title_of("Walzer in As", "op. post. 145", "2.") == "Walzer in As Op. posth. 145 No. 2"
    assert title_of("Jagdlied.", None, "8.", group="Waldscenen. / Neun Clavierstücke. / Opus 82.") == "Jagdlied Op. 82 No. 8"
    # no printed title: the group, then the number
    assert title_of(None, "Op. 23", "N° 5", group="A. Ziloti / 10 Préludes / pour Piano") == "10 Préludes Op. 23 No. 5"
    assert title_of(None, None, "3", group="Kinderscenen. / Leichte Stiicke. / Opus 15.") == "Kinderscenen Op. 15 No. 3"
    assert title_of("Nr?", "Op. 6", "Nr4", group="Intermezzi. / Opus 4.") == "Intermezzi Op. 6 No. 4"
    # no title, no group: the file name when it names one work, else the book and the page
    one = FileHint("nocturne_op9_no2", "nocturne", "9", "2", None, True)
    assert title_of(None, None, None, hint=one) == "Nocturne Op. 9 No. 2"
    book = book_hint()
    assert title_of(None, hint=book) == "Piano Works 4, p. 1"
    assert title_of(None) == "Untitled work, p. 1"
    # a work with no opus is told by its catalogue number; a book with a numbered work keeps the numbers
    assert title_of("MAZURKA", None, "2", hint=FileHint("mazurka_b16_no2", "mazurka", None, "2", "B.16", True)) == "Mazurka B. 16 No. 2"
    assert title_of("Sonata", "K. 457") == "Sonata K. 457"
    assert title_of(None, "Op. 2", "3.", hint=book_hint()) == "Piano Works 4 Op. 2 No. 3"
    # a note on the edition is no title; a quote nothing closes is dropped; a page number is no number
    assert title_of("(Version d'après le manuscrit)", None, None, hint=FileHint("mazurka_op67_no4", "mazurka", "67", "4", None, True)) == "Mazurka Op. 67 No. 4"
    assert title_of('"Sonatensatz (Fantasie) für Violine') == "Sonatensatz (Fantasie) für Violine"
    assert title_of("22.Ouvertüre zu der Oper „Alfonso und Estrella“") == "Ouvertüre zu der Oper „Alfonso und Estrella“"
    assert title_of("VALSE", "Op. 70", "134.") == "Valse Op. 70"
    assert title_of("Sonata , by Wolfgang Amadeus Mozart", "Köchel-Verz. 457") == "Sonata K. 457"
    assert title_of(None, "9p72,No 4", group="TROIS ECOSSAISES") == "Trois Ecossaises Op. 72"
    # " / " line breaks become spaces; at most 300 characters
    assert title_of("Valses nobles / et sentimentales") == "Valses nobles et sentimentales"
    assert len(title_of("A " * 400)) <= 300


def test_the_opus_and_number_of_a_file_name_fill_what_the_print_lacks() -> None:
    one = FileHint("nocturne_op9_no2", "nocturne", "9", "2", "B.49", True)
    assert title_of("NOCTURNE", hint=one) == "Nocturne Op. 9 No. 2"
    many = FileHint("nocturnes", "nocturne", None, None, None, False)
    assert title_of("NOCTURNE", hint=many) == "Nocturne"


def test_the_catalogue_number_comes_from_the_print_or_the_file_name() -> None:
    assert classical._catalogue_of("Kóchel -Verz. 3 15 v") == "K. 315v"
    assert classical._catalogue_of("KV 242") == "K. 242"
    assert classical._catalogue_of("D 24 B") == "D. 24B"
    assert classical._catalogue_of("BWV 846") == "BWV 846"
    assert classical._catalogue_of("Op. 9") is None
    work = a_work("PRELUDE", "BWV 846")
    assert classical.fields_of(work, None, "Bach/x.pdf").catalogue == "BWV 846"
    hint = FileHint("mazurka_b16_no2", "mazurka", None, "2", "B.16", True)
    assert classical.fields_of(a_work("MAZURKA"), hint, "Chopin/x.pdf").catalogue == "B. 16"
    assert classical.fields_of(a_work("MAZURKA"), FileHint("mazurkas_b16", "mazurka", None, None, "B.16", False), "Chopin/x.pdf").catalogue is None


def test_the_key_is_read_from_the_print_or_left_empty() -> None:
    assert classical._key_of("c-moll") == "C minor"
    assert classical._key_of("B-flat Major") == "B-flat major"
    assert classical._key_of("Walzer in As") == "A-flat major"
    assert classical._key_of("Menuett in cis") == "C-sharp minor"
    assert classical._key_of("20. Variation in c über einen Walzer von Anton Diabelli") is None
    assert classical._key_of("1. Fantasie in Cs") is None


# ------------------------------------------------------------------------------------------------- composer and genre


def test_composer_aliases_and_printed_names() -> None:
    for text, expected in [
        ("Schumman", "Schumann"),
        ("Rachmaninow", "Rachmaninoff"),
        ("rachmaninov", "Rachmaninoff"),
        ("F. CHOPIN", "Chopin"),
        ("FR.CHOPIN", "Chopin"),
        ("LUDWIG van BEETHOVEN", "Beethoven"),
        ("Sergei Rachmaninoff, , N°", "Rachmaninoff"),
        ("Sonata , by Wolfgang Amadeus Mozart", "Mozart"),
        ("Villa_Lobos", "Villa-Lobos"),
        ("Tschaikowsky", "Tchaikovsky"),
        ("Nikolai Rimsky-Korsakov", "Rimsky-Korsakov"),
        ("Faure", "Fauré"),
        # unknown names stay as printed, in title case when they were all capitals or all lower case
        ("F. Müller", "F. Müller"),
        ("MEL BONIS", "Mel Bonis"),
        ("mel bonis", "Mel Bonis"),
        ("Mel Bonis (1858 - 1937)", "Mel Bonis"),
    ]:
        assert classical.composer_name(text) == expected, text
    assert classical.composer_name("  ") is None and classical.composer_name(None) is None


def test_a_work_with_no_composer_is_an_unknown_composer_and_a_printed_one_is_used_when_there_is_no_folder() -> None:
    owner = users.ensure_master_user()
    none = row_of(file_one(owner, a_work(composer=None, derived={"genre": "Nocturnes", "genre_source": "title"}), "x.pdf"))
    assert (none.composer, none.composer_source) == ("Unknown composer", "none")
    printed = a_work(composer=None, printed_composer="FR. CHOPIN", derived={"genre": "Nocturnes", "genre_source": "title"})
    row = row_of(file_one(owner, printed, "x.pdf"))
    assert (row.composer, row.composer_source) == ("Chopin", "printed")


def test_the_group_is_the_genre_of_a_work_that_has_none() -> None:
    owner = users.ensure_master_user()
    group = "Kinderscenen. / Leichte Stiicke. / Opus 15. / Componirt 1538."
    row = row_of(file_one(owner, a_work("Träumerei", genre=None, group=group), "Schumann/p.pdf"))
    assert (row.genre, row.genre_source) == ("Kinderscenen", "group")
    # a group that names a genre keeps the genre of the skeleton; a group with no name left is "Other"
    row = row_of(file_one(owner, a_work("X", genre="Préludes", genre_source="group", group="PRELUDES / Op. 28"), "Chopin/p.pdf"))
    assert (row.genre, row.genre_source) == ("Préludes", "group")
    row = row_of(file_one(owner, a_work("Y", genre=None, group="16 / Opus 2."), "Schumann/p.pdf"))
    assert (row.genre, row.genre_source) == ("Other", "none")
    row = row_of(file_one(owner, a_work("Z", genre=None), "Schumann/p.pdf"))
    assert (row.genre, row.genre_source) == ("Other", "none")
    assert classical._group_name("Bunte / Blatter. / 14 Stücke. / Opus 99. / Componirt 1836.") == "Bunte Blatter"
    assert classical._group_name("C. STÜCKE AUS DEN JAHREN 1770-1778 ”") == "Stücke aus den Jahren 1770-1778"


# ----------------------------------------------------------------------------------------------------------- the routes


def test_every_user_sees_only_their_own_works(people: dict) -> None:
    master, boss = people["master"]
    anna_id, anna = people["anna"]
    mine = file_one(master, a_work("NOCTURNE", "Op. 9"))
    hers = file_one(anna_id, a_work("WALTZ", "Op. 64", genre="Waltzes"))
    assert [w["projectId"] for w in works(boss)] == [mine]
    assert [w["projectId"] for w in works(anna)] == [hers]
    # another user's work is not told to exist
    assert anna.patch(f"/classical/works/{mine}", json={"opus": "Op. 99"}).status_code == 404
    assert boss.patch(f"/classical/works/{hers}", json={"opus": "Op. 99"}).status_code == 404
    assert row_of(mine).opus == "Op. 9"
    # a project that is no work
    plain = bundle.create_project(owner_id=anna_id, title="plain").id
    assert anna.patch(f"/classical/works/{plain}", json={"opus": "x"}).status_code == 404
    assert anna.patch("/classical/works/no-such", json={"opus": "x"}).status_code == 404


def test_a_save_changes_the_fields_and_marks_them(people: dict) -> None:
    master, client = people["master"]
    project = file_one(master, a_work("NOCTURNE", "Op. 9", "No. 2", review=True, key="B-flat minor"))
    done = client.patch(
        f"/classical/works/{project}",
        json={"title": "  My nocturne ", "composer": "Frédéric Chopin", "genre": "Night pieces", "number": "", "musicalKey": "E-flat major",
              "catalogue": "B. 49"},
    )
    assert done.status_code == 200, done.text
    body = done.json()
    assert (body["title"], body["composer"], body["composerSource"], body["genre"], body["genreSource"]) == (
        "My nocturne", "Frédéric Chopin", "user", "Night pieces", "user")
    assert (body["opus"], body["number"], body["musicalKey"], body["catalogue"], body["review"]) == (
        "Op. 9", None, "E-flat major", "B. 49", False)
    row = row_of(project)
    assert set(row.edited) == {"title", "composer", "genre", "number", "musicalKey", "catalogue", "reviewed"}  # opus was not changed
    assert bundle.read_project(project).title == "My nocturne"
    with session() as db:
        assert db.get(Project, project).title == "My nocturne"
    # an empty optional field clears it; a save with no change keeps the sources
    again = client.patch(f"/classical/works/{project}", json={"catalogue": None, "opus": ""}).json()
    assert (again["catalogue"], again["opus"], again["composerSource"]) == (None, None, "user")


def test_the_review_mark_is_cleared_by_any_save(people: dict) -> None:
    master, client = people["master"]
    project = file_one(master, a_work("NOCTURNE", "Op. 9", review=True))
    assert works(client)[0]["review"] is True
    answer = client.patch(f"/classical/works/{project}", json={})
    assert answer.status_code == 200 and answer.json()["review"] is False
    assert works(client)[0]["review"] is False
    row = row_of(project)
    assert (row.composer_source, row.genre_source) == ("folder", "title")  # no change: the sources stay


def test_what_a_save_refuses(people: dict) -> None:
    master, client = people["master"]
    project = file_one(master, a_work("NOCTURNE", "Op. 9"))
    url = f"/classical/works/{project}"
    for body in [{"title": ""}, {"title": "   "}, {"composer": ""}, {"genre": " "}, {"title": None}, {"composer": None},
                 {"title": "x" * 301}, {"composer": "x" * 201}, {"opus": "x" * 101}, {"title": 5}]:
        assert client.patch(url, json=body).status_code == 422, body
    assert works(client)[0]["title"] == "Nocturne Op. 9" and works(client)[0]["composer"] == "Chopin"


def test_a_rename_of_the_project_is_seen_in_the_section_and_a_delete_takes_the_row_away(people: dict) -> None:
    master, client = people["master"]
    project = file_one(master, a_work("NOCTURNE", "Op. 9"))
    assert client.patch(f"/projects/{project}", json={"title": "Renamed on the piece page"}).status_code == 200
    assert works(client)[0]["title"] == "Renamed on the piece page"
    assert client.delete(f"/projects/{project}").status_code == 204
    assert works(client) == []
    with session() as db:
        assert db.scalar(select(func.count()).select_from(ClassicalWork)) == 0


def test_the_project_list_leaves_the_works_out_unless_asked(people: dict) -> None:
    master, client = people["master"]
    work = file_one(master, a_work("NOCTURNE", "Op. 9"))
    own = bundle.create_project(owner_id=master, title="my own").id
    listed = {one["id"]: one for one in client.get("/projects").json()}
    assert set(listed) == {own} and listed[own]["classical"] is False
    both = {one["id"]: one for one in client.get("/projects", params={"classical": "true"}).json()}
    assert set(both) == {own, work}
    assert (both[work]["classical"], both[own]["classical"]) == (True, False)
    # the row of one project says it too
    assert client.get(f"/projects/{work}").json()["classical"] is True
    assert client.get(f"/projects/{own}").json()["classical"] is False
    assert client.get("/projects", params={"classical": "false"}).json() == client.get("/projects").json()


def test_the_section_needs_a_session() -> None:
    assert TestClient(create_app()).get("/classical/works").status_code == 401


# --------------------------------------------------------------------------------------------------------- the fixture


def test_the_fixture_adds_four_pieces_and_removes_only_its_own(people: dict) -> None:
    master, client = people["master"]
    # a project with the title but no row, and a row of another composer: neither is the fixture's
    no_row = bundle.create_project(owner_id=master, title="09 trial but not a work").id
    other = file_one(master, a_work("NOCTURNE", "Op. 55"))
    with session() as db:
        db.get(Project, other).title = "09 trial of someone else"
    out = io.StringIO()
    with redirect_stdout(out):
        assert classical_fixture.main(["add"]) == 0
    added = json.loads(out.getvalue())
    assert len(added["ids"]) == 4
    listed = [w for w in works(client) if w["composer"] == "09 trial composer"]
    assert [w["projectId"] for w in listed] == added["ids"]
    assert [(w["genre"], w["opus"], w["number"]) for w in listed] == [
        ("Mazurkas", "Op. 7", "No. 1"),
        ("Mazurkas", "Op. 17", "No. 4"),
        ("Nocturnes", "Op. 9", "No. 2"),
        ("Nocturnes", "Op. 27", "No. 1"),
    ]
    assert all(w["title"].startswith("09 trial") for w in listed)
    assert [w["review"] for w in listed] == [False, True, False, False]
    for one in added["works"]:  # each is a real vault project, with notes that the piece page can open
        assert bundle.read_project(one["id"]).parts[0].id == one["partId"]
        assert client.get(f"/pieces/{one['partId']}/notes").status_code == 200
    # adding again replaces them
    with redirect_stdout(io.StringIO()):
        classical_fixture.main(["add"])
    assert len([w for w in works(client) if w["composer"] == "09 trial composer"]) == 4
    out = io.StringIO()
    with redirect_stdout(out):
        classical_fixture.main(["remove"])
    assert len(json.loads(out.getvalue())["removed"]) == 4
    assert [w["projectId"] for w in works(client)] == [other]
    with session() as db:
        assert db.get(Project, no_row) is not None and db.get(Project, other) is not None
        assert db.scalar(select(func.count()).select_from(Project).where(Project.id.in_(added["ids"]))) == 0


# ------------------------------------------------------------------------------------------------------ real skeletons


def _real_works() -> list[tuple[str, Work, FileHint | None]]:
    found: dict[str, tuple[int, Skeleton]] = {}
    for path in sorted(REAL_SKELETONS.rglob("*.json")):
        try:
            data = json.loads(path.read_text())
            if not isinstance(data, dict) or data.get("version") != "skel-1":
                continue
            skeleton = Skeleton.from_json(data)
        except (ValueError, KeyError, TypeError):
            continue
        found[skeleton.pdf] = (len(skeleton.works), skeleton)
    return [(pdf, work, skeleton.file_hint) for pdf, (_, skeleton) in found.items() for work in skeleton.works]


@pytest.mark.skipif(not REAL_SKELETONS.is_dir(), reason="the real skeletons are not on this machine")
def test_the_rules_hold_on_every_work_of_the_real_skeletons() -> None:
    every = _real_works()
    assert len(every) > 100
    for pdf, work, hint in every:
        title = classical.display_title(work, hint)
        assert title and title == title.strip() and len(title) <= 300 and " / " not in title, (pdf, title)
        found = classical.fields_of(work, hint, pdf)
        assert found.composer and found.genre and len(found.composer) <= 200 and len(found.genre) <= 200, (pdf, found)
        assert found.composer_source in ("folder", "printed", "none") and found.genre_source in classical._GENRE_SOURCES
        for text in (found.opus, found.number, found.catalogue, found.musical_key):
            assert text is None or 0 < len(text) <= 100, (pdf, found)
        assert found.opus is None or found.opus.startswith("Op. "), (pdf, found)
        assert found.number is None or found.number.startswith("No. "), (pdf, found)
        assert not (found.composer_source == "none") or found.composer == classical.UNKNOWN_COMPOSER


@pytest.mark.skipif(not REAL_SKELETONS.is_dir(), reason="the real skeletons are not on this machine")
def test_a_book_of_real_works_is_filed_and_ordered(people: dict) -> None:
    master, client = people["master"]
    every = [one for one in _real_works() if one[0] == "Chopin/archive/preludes.pdf"][:12]
    assert every
    for pdf, work, hint in every:
        file_one(master, work, pdf, hint)
    listed = works(client)
    assert len(listed) == len(every) and {w["composer"] for w in listed} == {"Chopin"}
    keys = [classical._sort_key(entry) for entry in classical.works_of(master)]
    assert keys == sorted(keys)


@pytest.mark.parametrize(
    ("title", "number", "group", "pdf", "expected", "review"),
    [
        # the print has no title, the file names the one work: a whole title, nothing to check
        (None, None, None, "mazurka_op17_no2.pdf", "Mazurka Op. 17 No. 2", False),
        # a tempo read as the title: the file name wins, and the user looks at it
        ("Leggiero", "No. 5", None, "etude_op25_no5.pdf", "Etude Op. 25 No. 5", True),
        # the genre is in the printed title, not as its first genre word
        ("FANTAISIE-IMPROMPTU", None, None, "impromptu_op66.pdf", "Fantaisie-Impromptu Op. 66", False),
        # a name that is no genre of the section contradicts nothing
        ("ALLEGRO DE CONCERT", None, None, "allegro_de_concert_op46.pdf", "Allegro De Concert Op. 46", False),
        # a book: the group and a number name the work, the group alone does not
        (None, "No. 4", "Kinderszenen Op. 15", "works_1.pdf", "Kinderszenen Op. 15 No. 4", False),
        (None, None, "Kinderszenen Op. 15", "works_1.pdf", "Kinderszenen Op. 15", True),
    ],
)
def test_the_review_mark_is_for_a_title_that_may_be_wrong(
    people: dict[str, tuple[int, TestClient]], title: str | None, number: str | None, group: str | None, pdf: str, expected: str, review: bool
) -> None:
    from aitu_backend.skeleton.model import parse_file_hint

    work = a_work(title, None, number, group=group)
    row = row_of(file_one(people["master"][0], work, pdf, parse_file_hint(pdf)))
    with session() as db:
        shown = db.get(Project, row.project_id).title
    assert (shown.lower(), row.review) == (expected.lower(), review)


def test_a_rename_moves_every_work_of_the_folder_and_a_second_filing_keeps_it(people: dict) -> None:
    master, client = people["master"]
    anna_id, anna = people["anna"]
    one = a_work("Melodie", "Op. 68", "No. 1", genre="Album fiir die Jugend", genre_source="group", review=True)
    other = a_work("Soldatenmarsch", "Op. 68", "No. 2", genre="Album fiir die Jugend", genre_source="group")
    first, second = file_one(master, one), file_one(master, other)
    nocturne = file_one(master, a_work("NOCTURNE", "Op. 9"))
    hers = file_one(anna_id, other)
    body = {"composer": "Chopin", "genre": "Album fiir die Jugend", "name": " Album für die Jugend "}
    assert client.post("/classical/rename", json=body).json() == {"works": 2}
    assert [(row_of(p).genre, row_of(p).genre_source) for p in (first, second)] == [("Album für die Jugend", "user")] * 2
    assert row_of(first).review is True and row_of(second).review is False  # the mark is about the title
    assert row_of(nocturne).genre == "Nocturnes" and row_of(hers).genre == "Album fiir die Jugend"
    classical.file_work(first, one, "Chopin/nocturnes/nocturne.pdf")
    assert row_of(first).genre == "Album für die Jugend"
    # a name that exists joins the two
    join = {"composer": "Chopin", "genre": "Album für die Jugend", "name": "Nocturnes"}
    assert client.post("/classical/rename", json=join).json() == {"works": 2}
    assert {w["genre"] for w in works(client)} == {"Nocturnes"}
    # a composer
    assert client.post("/classical/rename", json={"composer": "Chopin", "name": "Frédéric Chopin"}).json() == {"works": 3}
    assert {w["composer"] for w in works(client)} == {"Frédéric Chopin"} and row_of(hers).composer == "Chopin"
    assert client.post("/classical/rename", json={"composer": "Nobody", "name": "X"}).status_code == 404
    assert client.post("/classical/rename", json={"composer": "Frédéric Chopin", "name": "  "}).status_code == 422


def test_a_name_in_other_capitals_is_the_folder_that_exists(people: dict) -> None:
    master, client = people["master"]
    file_one(master, a_work("NOCTURNE", "Op. 9"))
    waltz = file_one(master, a_work("VALSE", "Op. 18", genre="Waltzes"))
    assert client.patch(f"/classical/works/{waltz}", json={"genre": "nocturnes", "composer": "CHOPIN"}).json()["genre"] == "Nocturnes"
    assert row_of(waltz).composer == "Chopin"
    file_one(master, a_work("MAZURKA", "Op. 7", genre="Mazurkas"))
    client.post("/classical/rename", json={"composer": "Chopin", "genre": "Mazurkas", "name": "NOCTURNES"})
    assert {w["genre"] for w in works(client)} == {"Nocturnes"}
    # the capitals of the only folder of that name may change
    client.post("/classical/rename", json={"composer": "Chopin", "genre": "Nocturnes", "name": "nocturnes"})
    assert {w["genre"] for w in works(client)} == {"nocturnes"}
