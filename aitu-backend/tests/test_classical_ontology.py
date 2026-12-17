"""The ontology of the classical music section (implementation 09, Phase 6b): each work once, one form of title, the checks on the model."""

from __future__ import annotations

import json

import pytest
from sqlalchemy import func, select

from aitu_backend.db.database import session
from aitu_backend.db.models import ClassicalWork, Project
from aitu_backend.library import classical, ontology
from aitu_backend.skeleton.model import parse_file_hint
from test_classical import a_work, file_one, people, row_of, works  # noqa: F401 - the fixture


pytestmark = pytest.mark.real_login


def title_of(project_id: str) -> str:
    with session() as db:
        return db.get(Project, project_id).title


class Fake:
    """Answers each request from ``{printed title or file: the model's values}``."""

    def __init__(self, known: dict[str, dict]) -> None:
        self.known, self.prompts = known, []

    def ask(self, prompt: str) -> str:
        self.prompts.append(prompt)
        pieces = json.loads(prompt[prompt.index("PIECES (JSON): ") + 15 : prompt.index("\n\nAnswer with ONE JSON")])
        out = []
        for piece in pieces:
            found = self.known.get(piece.get("printed title") or piece["file"], {})
            out.append({"id": piece["id"], "folder": piece["folder now"], "opus": None, "number": None, "catalogue": None, "name": None,
                        "sure": True, **found})
        return json.dumps({"works": out})


# ------------------------------------------------------------------------------------------------------------------ the title


@pytest.mark.parametrize(
    ("values", "title"),
    [
        (("Nocturnes", "Op. 9", "No. 1", None, None), "Nocturne Op. 9 No. 1"),
        (("Waltzes", "Op. 18", None, None, "Grande valse brillante"), "Waltz Op. 18, Grande valse brillante"),
        (("Sonatas", None, None, "K. 331", None), "Sonata K. 331"),
        (("Études", "Op. 25", "No. 5", "B. 83", None), "Étude Op. 25 No. 5"),
        (("Fantasies", "Op. 49", None, None, "Fantaisie"), "Fantaisie Op. 49"),  # the name is the genre: not twice
        (("Mazurkas", None, None, None, "in A minor"), "Mazurka in A minor"),
        (("Variations", "Op. 2", None, None, "Variations on 'Là ci darem la mano'"), "Variations Op. 2 on 'Là ci darem la mano'"),
        (("Études", None, "No. 2", "L. 136", "Pour les tierces"), "Étude L. 136 No. 2, Pour les tierces"),
        (("Polonaises", "Op. 61", None, None, "Polonaise-Fantaisie"), "Polonaise Op. 61, Polonaise-Fantaisie"),
        (("Kinderszenen", "Op. 15", "No. 7", None, "Träumerei"), "Träumerei Op. 15 No. 7"),
        (("Other", "Op. 57", None, None, "Berceuse"), "Berceuse Op. 57"),
    ],
)
def test_one_form_of_title(values: tuple, title: str) -> None:
    assert ontology.compose(*values) == title


# ------------------------------------------------------------------------------------------------------------ each work once


def test_a_work_read_from_two_books_is_one_row(people: dict) -> None:
    master, client = people["master"]
    book = file_one(master, a_work("FANTAISIE", "Op. 49", genre="Fantasies", page=3), "Chopin/archive/fantasies.pdf")
    file_one(master, a_work("BERCEUSE", "Op. 57", genre="Fantasies", page=21), "Chopin/archive/fantasies.pdf")
    hint = parse_file_hint("fantasy_op49.pdf")
    own = file_one(master, a_work("Fantasie in F", "Op. 49", genre="Fantasies"), "Chopin/fantasy_op49.pdf", hint)
    listed = works(client)
    assert [w["projectId"] for w in listed if w["opus"] == "Op. 49"] == [own]  # the file of its own is the one shown
    assert len(listed) == 2
    ids = {row["id"] for row in client.get("/projects?classical=true").json()}
    assert own in ids and book not in ids
    # an edit is of the work: the copy does not come back as another work
    client.patch(f"/classical/works/{own}", json={"title": "Fantaisie Op. 50", "opus": "Op. 50"})
    assert len(works(client)) == 2 and row_of(book).opus == "Op. 50"
    # and so is Delete
    assert client.delete(f"/classical/works/{own}").json() == {"projects": 2}
    assert [w["opus"] for w in works(client)] == ["Op. 57"]
    with session() as db:
        assert db.scalar(select(func.count()).select_from(ClassicalWork)) == 1


def test_one_number_under_two_names_in_a_book_is_not_one_work(people: dict) -> None:
    master, client = people["master"]
    for name, page in (("Von fremden Ländern", 60), ("Träumerei", 66)):  # "No. 7" misread as "No. 1"
        file_one(master, a_work(name, "Op. 15", "No. 1", genre="Kinderszenen", page=page), "Schumann/works.pdf")
    assert len(works(client)) == 2


def test_another_user_cannot_delete_a_work(people: dict) -> None:
    master, _ = people["master"]
    _, anna = people["anna"]
    project = file_one(master, a_work("NOCTURNE", "Op. 9", "No. 2"))
    assert anna.delete(f"/classical/works/{project}").status_code == 404 and title_of(project)


def test_the_number_of_a_file_of_one_work_wins_over_the_print() -> None:
    hint = parse_file_hint("scherzo_op54.pdf")
    assert classical.display_title(a_work("SCHERZO", "Op. 54", "No. 4", genre="Scherzos"), hint) == "Scherzo Op. 54"
    hint = parse_file_hint("mazurka_op68_no1.pdf")
    assert classical.display_title(a_work("QUATRE MAZURKAS", "Op. 68", "48", genre="Mazurkas"), hint) == "Mazurka Op. 68 No. 1"
    hint = parse_file_hint("mazurka_b140.pdf")
    assert classical.display_title(a_work("MAZURKA", None, "42", genre="Mazurkas"), hint) == "Mazurka B. 140"


# ---------------------------------------------------------------------------------------------------------------- the review


def test_the_review_names_the_works_and_the_rules_hold(people: dict) -> None:
    master, client = people["master"]
    book = "Chopin/archive/book.pdf"
    first = file_one(master, a_work("TROIS NOCTURNES", "Op. 9", "No. 1", page=1), book)
    second = file_one(master, a_work("Larghetto", "Op. 9", None, genre=None, page=5), book)
    waltz = file_one(master, a_work("GRANDE VALSE", "Op. 18", "No. 1", genre="Waltzes", page=9), book)
    copy = file_one(master, a_work("NOCTURNE", None, None), "Chopin/nocturne_op9_no1.pdf", parse_file_hint("nocturne_op9_no1.pdf"))
    fake = Fake({
        "TROIS NOCTURNES": {"opus": "Op. 9", "number": 1, "name": "Trois Nocturnes"},
        "Larghetto": {"folder": "Nocturnes", "opus": "Op. 9", "number": 2},
        "GRANDE VALSE": {"opus": "Op. 18", "name": "Grande valse brillante"},
        "NOCTURNE": {"opus": "Op. 55", "number": 2},  # wrong: the file name says which work it is
    })  # fmt: skip
    found = ontology.review(master, "Chopin", lambda: fake)
    assert title_of(second) != "Nocturne Op. 9 No. 2" and found.failed == []  # nothing is written yet
    assert ontology.apply(master, found) == 4
    assert [title_of(p) for p in (first, second, waltz, copy)] == [
        "Nocturne Op. 9 No. 1", "Nocturne Op. 9 No. 2", "Waltz Op. 18, Grande valse brillante", "Nocturne Op. 9 No. 1"]
    assert [w["title"] for w in works(client)] == ["Nocturne Op. 9 No. 1", "Nocturne Op. 9 No. 2", "Waltz Op. 18, Grande valse brillante"]
    assert ontology.faults(master) == []
    # a second filing (a resumed ingest) keeps the names, and a named piece is not asked again
    classical.file_work(second, a_work("Larghetto", "Op. 9", None, genre=None, page=5), book)
    assert (row_of(second).genre, row_of(second).number) == ("Nocturnes", "No. 2")
    asked = len(fake.prompts)
    assert ontology.review(master, "Chopin", lambda: fake).named == [] and len(fake.prompts) == asked


def test_two_pieces_of_a_book_with_one_name_stay_apart_and_are_to_check(people: dict) -> None:
    master, client = people["master"]
    for title, page in (("NOCTURNE I.", 40), ("NOCTURNE II.", 43)):
        file_one(master, a_work(title, page=page), "Chopin/archive/minor.pdf")
    ontology.apply(master, ontology.review(master, "Chopin", lambda: Fake({})))
    assert [(w["title"], w["review"]) for w in works(client)] == [("Nocturne", True), ("Nocturne, p. 43", True)]
    assert ontology.faults(master) == []


@pytest.mark.parametrize(
    ("values", "why"),
    [({"opus": "9/1"}, "not an opus"), ({"number": "two"}, "not a number"), ({"folder": "Kinderszenen"}, "no name"), ({"folder": "Other", "opus": "Op. 9"}, "no name"), ({"folder": "Op 9"}, "no such folder")],
)
def test_a_bad_value_is_refused(people: dict, values: dict, why: str) -> None:
    master, _ = people["master"]
    project = file_one(master, a_work("NOCTURNE", "Op. 9", "No. 2"))
    found = ontology.review(master, "Chopin", lambda: Fake({"NOCTURNE": values}))
    assert found.named == [] and why in found.refused[0][1]
    ontology.apply(master, found)
    assert title_of(project) == "Nocturne Op. 9 No. 2"


def test_what_the_user_edited_is_kept(people: dict) -> None:
    master, client = people["master"]
    project = file_one(master, a_work("NOCTURNE", "Op. 9", "No. 2"))
    client.patch(f"/classical/works/{project}", json={"title": "My favourite", "genre": "Evening"})
    ontology.apply(master, ontology.review(master, "Chopin", lambda: Fake({"NOCTURNE": {"folder": "Nocturnes", "opus": "Op. 9", "number": 3}})))
    assert (title_of(project), row_of(project).genre, row_of(project).review) == ("My favourite", "Evening", False)


def test_a_request_that_fails_leaves_its_pieces(people: dict) -> None:
    master, _ = people["master"]
    file_one(master, a_work("NOCTURNE", "Op. 9", "No. 2"))

    class Broken:
        def ask(self, prompt: str) -> str:
            return "Sure!"

    found = ontology.review(master, "Chopin", Broken)
    assert found.named == [] and len(found.failed) == 1 and "no JSON" in found.failed[0]


def test_a_number_from_memory_needs_two_equal_answers(people: dict) -> None:
    master, _ = people["master"]
    haydn = file_one(master, a_work("HOMMAGE A HAYDN", genre=None), "Debussy/full.pdf")
    image = file_one(master, a_work("REFLETS DANS L'EAU", genre=None, page=9), "Debussy/full.pdf")

    class Memory:
        calls = 0

        def ask(self, prompt: str) -> str:
            Memory.calls += 1
            return Fake({
                "HOMMAGE A HAYDN": {"folder": "Other", "catalogue": ("L. 123", "L. 115")[Memory.calls % 2], "name": "Hommage à Haydn"},
                "REFLETS DANS L'EAU": {"folder": "Images", "catalogue": "L. 110", "number": 1, "name": "Reflets dans l'eau"},
            }).ask(prompt)  # fmt: skip

    ontology.apply(master, ontology.review(master, "Chopin", Memory))
    assert (title_of(haydn), row_of(haydn).review) == ("Hommage à Haydn", True)
    assert (title_of(image), row_of(image).review) == ("Reflets dans l'eau L. 110 No. 1", False)


def test_a_folder_for_one_piece_is_no_set(people: dict) -> None:
    master, client = people["master"]
    for title, pdf in (("PRELUDE", "a.pdf"), ("CONSOLATIONS", "b.pdf"), ("MELODIE", "c.pdf"), ("SOLDATENMARSCH", "c.pdf")):
        file_one(master, a_work(title, genre=None, page=len(title)), f"Liszt/{pdf}")
    ontology.apply(master, ontology.review(master, "Chopin", lambda: Fake({
        "PRELUDE": {"folder": "Morceaux de fantaisie", "opus": "Op. 3", "number": 2, "name": "Prélude"},
        "CONSOLATIONS": {"folder": "Consolations", "catalogue": "S. 172", "name": "Consolations"},
        "MELODIE": {"folder": "Album für die Jugend", "opus": "Op. 68", "number": 1, "name": "Melodie"},
        "SOLDATENMARSCH": {"folder": "Album für die Jugend", "opus": "Op. 68", "number": 2, "name": "Soldatenmarsch"},
    })))  # fmt: skip
    assert [(w["genre"], w["title"]) for w in works(client)] == [
        ("Album für die Jugend", "Melodie Op. 68 No. 1"), ("Album für die Jugend", "Soldatenmarsch Op. 68 No. 2"),
        ("Préludes", "Prélude Op. 3 No. 2"), ("Other", "Consolations S. 172")]  # fmt: skip


def test_two_versions_of_a_work_in_one_book_are_one_row(people: dict) -> None:
    master, client = people["master"]
    for page in (30, 33):
        file_one(master, a_work("MARCHE FUNEBRE", "Op. 72", "No. 2", genre=None, page=page), "Chopin/archive/minor.pdf")
    same = {"folder": "Marches", "opus": "Op. 72", "number": 2, "name": "Marche funèbre"}
    ontology.apply(master, ontology.review(master, "Chopin", lambda: Fake({"MARCHE FUNEBRE": same})))
    assert [(w["title"], w["review"]) for w in works(client)] == [("March Op. 72 No. 2, Marche funèbre", False)]


def test_a_piece_with_only_a_heading_takes_it_as_its_name(people: dict) -> None:
    master, _ = people["master"]
    project = file_one(master, a_work("ANDANTE in C", genre=None), "Schubert/k.pdf")
    answer = {"folder": "Other", "catalogue": "D. 29"}
    ontology.apply(master, ontology.review(master, "Chopin", lambda: Fake({"ANDANTE in C": answer})))
    assert title_of(project).lower() == "andante in c d. 29"


def test_names_that_say_the_genre_again_and_a_work_with_and_without_its_number(people: dict) -> None:
    master, client = people["master"]
    for title, pdf in (("ARABESKE", "a.pdf"), ("WALZER in As", "a.pdf"), ("PURITAINS", "a.pdf"), ("HEXAMERON", "b.pdf"), ("ETUDE", "b.pdf")):
        file_one(master, a_work(title, genre=None, page=len(title)), f"Chopin/{pdf}")
    ontology.apply(master, ontology.review(master, "Chopin", lambda: Fake({
        "ARABESKE": {"folder": "Arabesques", "opus": "Op. 18", "name": "Arabeske"},
        "WALZER in As": {"folder": "Waltzes", "catalogue": "D. 978", "name": "Walzer in As"},
        "PURITAINS": {"folder": "Variations", "catalogue": "B. 113", "name": "Variations sur la marche des Puritains"},
        "HEXAMERON": {"folder": "Variations", "name": "Variation sur la marche des Puritains"},
        "ETUDE": {"folder": "Études"},
    })))  # fmt: skip
    assert [(w["title"], w["review"]) for w in works(client)] == [
        ("Arabesque Op. 18", False), ("Étude", True), ("Variations B. 113 sur la marche des Puritains", False), ("Waltz D. 978", False)]


def test_no_opus_goes_by_catalogue_then_number(people: dict) -> None:
    master, client = people["master"]
    values = {f"P{i}X": {"folder": "Préludes", "catalogue": c, "number": n} for i, (c, n) in enumerate([("L. 123", 1), ("L. 117", 12), ("L. 117", 2)])}
    for title in values:
        file_one(master, a_work(title, genre="Préludes", page=int(title[1]) + 1), "Debussy/full.pdf")
    ontology.apply(master, ontology.review(master, "Chopin", lambda: Fake(values)))
    assert [w["title"] for w in works(client)] == ["Prélude L. 117 No. 2", "Prélude L. 117 No. 12", "Prélude L. 123 No. 1"]
    assert ontology.faults(master) == []


def test_a_new_file_of_a_named_work_takes_its_names_with_no_request(people: dict) -> None:
    master, client = people["master"]
    book = file_one(master, a_work("GRANDE VALSE", "Op. 18", genre="Waltzes", page=3), "Chopin/archive/waltzes.pdf")
    answer = {"opus": "Op. 18", "name": "Grande valse brillante"}
    ontology.apply(master, ontology.review(master, "Chopin", lambda: Fake({"GRANDE VALSE": answer})))
    own = file_one(master, a_work("VALSE", "Op. 18", genre="Waltzes"), "Chopin/waltz_op18.pdf", parse_file_hint("waltz_op18.pdf"))

    class Never:
        def ask(self, prompt: str) -> str:
            raise AssertionError("asked")

    ontology.apply(master, ontology.review(master, "Chopin", Never))
    assert title_of(own) == title_of(book) == "Waltz Op. 18, Grande valse brillante"
    assert [w["projectId"] for w in works(client)] == [own]


def test_a_count_is_not_in_the_title_of_another_work() -> None:
    assert ontology._clean_name("Drei Klavierstücke", "Other") == "Klavierstücke"
    assert ontology._clean_name("Trois Nocturnes", "Nocturnes") is None


def test_a_number_of_the_edition_alone_does_not_name_a_work(people: dict) -> None:
    """Mozart's nineteen sonatas: the ninth of the book was taken for K. 311 in two equal answers, and it is K. 331."""
    master, client = people["master"]
    ninth = file_one(master, a_work("SONATA", None, "IX.", genre="Sonatas", page=108), "Mozart/sonatas.pdf")
    tenth = file_one(master, a_work("SONATA", None, "X.", genre="Sonatas", page=124, key="in F"), "Mozart/sonatas.pdf")
    answers = iter([{"catalogue": "K. 311"}, {"catalogue": "K. 332"}] * 2)

    class Order:
        def ask(self, prompt: str) -> str:
            assert "opening notes" in prompt
            return json.dumps({"works": [{"id": i, "folder": "Sonatas", **next(answers)} for i in (1, 2)]})

    ontology.apply(master, ontology.review(master, "Chopin", Order))
    assert (title_of(ninth), row_of(ninth).review) == ("Sonata No. 9", True)
    assert (title_of(tenth), row_of(tenth).review) == ("Sonata K. 332", False)  # its key is printed


def test_pieces_of_a_book_with_other_printed_numbers_are_never_one_work(people: dict) -> None:
    """Chopin's three écossaises, printed Op. 72 No. 3, 4 and 5, were all answered as No. 3, and the page showed one."""
    master, client = people["master"]
    for number, page in (("No. 3", 7), ("No. 4", 8), ("No. 5", 9)):
        file_one(master, a_work("TROIS ECOSSAISES", "Op. 72", number, genre="Écossaises", page=page), "Chopin/archive/minor_works.pdf")
    same = {"folder": "Écossaises", "opus": "Op. 72", "number": 3}
    ontology.apply(master, ontology.review(master, "Chopin", lambda: Fake({"TROIS ECOSSAISES": same})))
    assert [(w["title"], w["review"]) for w in works(client)] == [(f"Écossaise Op. 72 No. {n}", True) for n in (3, 4, 5)]
    assert ontology.faults(master) == []


def test_a_work_named_only_by_its_genre_is_to_check(people: dict) -> None:
    """The posthumous nocturne in C minor, printed "NOCTURNE" and nothing more, was answered twice as Op. 55 No. 2."""
    master, client = people["master"]
    file_one(master, a_work("NOCTURNE", page=11), "Chopin/archive/minor_works.pdf")
    answer = {"opus": "Op. 55", "number": 2}
    ontology.apply(master, ontology.review(master, "Chopin", lambda: Fake({"NOCTURNE": answer})))
    assert [(w["title"], w["review"]) for w in works(client)] == [("Nocturne Op. 55 No. 2", True)]
