# 09 Phase 6: notes (the classical music section)

Only AI agents read this file. Plan: `09-plan.md` section 9.

## 1. Boundary with Phase 5 (agreed 2026-12-16, both sessions run at the same time)

- Phase 6 owns: the catalog storage and its migration (revision 0011; Phase 5 needs none), the catalog module in `library/`, its routes, the frontend section.
- Phase 5 owns: `pdf_piece/`, `pdf_ingest/`, `api/pdf_ingest.py`, `config.py`, Dockerfile, `compose.yaml`, `pyproject.toml`, `uv.lock`, `tests/test_pdf_ingest*.py`. `skeleton/` is edited by neither without a word to the other.
- The joint: `pdf_ingest` calls one function of Phase 6 after a work's piece is written, with the project id, the skel-1 `Work`, the source PDF path and the `file_hint`. It must be (1) idempotent for a project, (2) allowed to raise (Phase 5 records the error and may call again), (3) runnable in a worker thread outside a request, in the owner's (master user's) context.
- `main.py`: each phase adds only its router line, after reading the file again.
- Before either session starts the app on the real database or runs 0011 there, it tells the other. Phase 5 announces timed runs (GPU, cores 16-31).

## 2. What exists today (6.1, study by Haiku, 2026-12-16)

- The Public Library has artists, songs and versions, but no composer, opus, number, key, catalogue number, source PDF, pages or movement list, in the database, the API or the frontend. Its rows come only from the import CLIs and from accepted requests: no route creates them.
- Folders are per owner, in two areas (My projects, My library). `useFolderTree.tsx` is tied to `foldersApi`; `treeLines` in `folderTree.ts` is generic.
- A PDF piece is a vault project of its owner with one part of source kind `pdf`; its only words are the project title.
- Migrations: `db/migrations/versions/NNNN_<slug>.py` and `HEAD_REVISION` in `db/database.py`; they run when the engine opens (backend start, tests, `make db-*`).
- Routers are listed in `api/__init__.py` (`USER_ROUTERS`), not in `main.py`.

## 3. Design (the contract of the backend and the frontend; both subagents read it)

Reasons: a public song needs artists, requests and versions that a PDF work does not have; a folder has no fields. So a work stays a normal vault project (it opens, plays, prints and is deleted as today) and gets one catalog row. The tree composer -> genre is computed from the rows, so no folder rows exist to keep in step.

### 3.1 Table `classical_works` (revision 0011)

| Column | Meaning |
|---|---|
| `id` int pk; `owner_id` -> users CASCADE, indexed; `project_id` -> projects CASCADE, UNIQUE | one row per project; deleting the project deletes the row |
| `composer` (200), `composer_source` (16) | display name; source `folder`, `printed`, `user`, `none` |
| `genre` (200), `genre_source` (16) | folder name; source `title`, `group`, `filename`, `folder`, `none`, `user` |
| `opus`, `number`, `musical_key`, `catalogue` (nullable strings) | as printed; `catalogue` (BWV, K., D., B.) may come from the file name |
| `printed` JSON | the whole `Work.printed` and `group`, never changed by an edit |
| `movements` JSON | the `Work.parts`: index, kind, heading, page, linea |
| `source_pdf` (500), `source_sha1` (40, nullable), `first_page`, `first_linea`, `last_page`, `last_linea` | where the work is in its book |
| `review` bool | the skeleton was unsure, or the title is unsure: the file name of a one-work file contradicts the printed title (the title then comes from the file name), or nothing names the work whole. Not merely "no printed title" (first rule, dropped: it marked about 200 of 706 works, most with a right title from the file name) |
| `edited` JSON list | the fields the user changed; a second filing never overwrites them |
| `created_at`, `updated_at` | |

**The title is not a column**: it is the project's title, the one source of truth, so a rename on the piece page shows in the section.

### 3.2 `aitu_backend/library/classical.py`

- `file_work(project_id: str, work: Work, source_pdf: str | Path, file_hint: FileHint | None = None, *, source_sha1: str | None = None) -> int`: the joint with Phase 5. Files or re-files the project; returns the row id. Idempotent. The owner is read from the project row: no request context. Raises `LookupError` for an unknown project, `ValueError` for a project that is not in the vault layer.
  `source_pdf` is relative to the corpus folder ("Chopin/nocturnes/nocturne_op9.pdf") and only stored: the file may not exist where the code runs, so it is never opened (agreed with Phase 5).
- `display_title(work: Work, file_hint: FileHint | None = None) -> str`: the title Phase 5 gives the project. Printed title (an all-capitals title in title case, other text untouched), then opus and number when the title does not already hold them ("Impromptu Op. 29", "Nocturne Op. 9 No. 2"). No printed title: the group plus the number; else the file name stem. A one-work file name that says another genre than the print wins ("Leggiero" in `etude_op25_no5` -> "Etude Op. 25 No. 5"). Max 300 characters, " / " line breaks become spaces. Nothing is invented.
- Composer: the surname in its usual spelling (a small alias table: Schumman -> Schumann, Rachmaninow -> Rachmaninoff...), for the folder value and for a printed name ("F. CHOPIN" -> Chopin). Unknown printed names stay as printed, in title case. No composer: "Unknown composer", source `none`.
- Genre: `work.derived["genre"]` and its source. When it is `other` and the work has a printed group, the genre is the group's name without its opus ("Kinderszenen"), source `group`. Else "Other", source `none`.
- Order: composers and genres by name, "Other" last; works by opus number, then number, then catalogue number, then source and first page (numbers compared as numbers; "Op. 9" before "Op. 10"; "posth." after).

### 3.3 Routes (`api/classical.py`, a USER router; every route sees only the signed-in user's rows)

- `GET /classical/works` -> `{ "works": [WorkRow] }`, already in order. `WorkRow`: `projectId, partId, title, composer, composerSource, genre, genreSource, opus, number, musicalKey, catalogue, review, sourceFile (file name only), firstPage, lastPage`.
- `PATCH /classical/works/{project_id}` -> `WorkRow`. Body: any of `title, composer, genre, opus, number, musicalKey, catalogue`; an empty optional field clears it; empty title, composer or genre is 422. Title goes to the project. A changed field goes in `edited`, a changed composer or genre gets source `user`, and `review` becomes false on any save, also with no change.
- `POST /classical/rename` `{composer, genre|null, name}` -> `{works}`: a composer, or one genre of a composer, for all its works; an existing name joins the two; the review mark stays. Added after the trial with real works: a misread folder ("Album fiir die Jugend") held 42 works, and correcting it one work at a time is no correction.
- Delete: the existing `DELETE /projects/{id}`.
- `GET /projects` leaves the filed works out by default (hundreds of pieces would bury the user's own projects); `?classical=true` includes them. `ProjectRow` gets `classical: bool`.

### 3.4 The page (`/classical`, sidebar item "Classical", shown to the master user only, because only the master user ingests books)

- A tree: composer (count) -> genre (count) -> works. Composers and genres open and close; open ones are kept in the browser (`aitu.classical.open`). One composer only: open at first.
- A work row: title, musical key, source pages; a small "Check" mark when `review`. A click opens the piece, as a row of Projects does. `⋯`: **Edit details**, **Delete** (with the same confirmation as Projects).
- A search field above the tree: filters by title, composer, genre, opus, number and catalogue; matching branches open; "No works match" with **Clear**.
- **Edit details** dialog: title, composer and genre (both with suggestions from what exists), opus, number, key, catalogue. Under composer or genre, only when its source is not print: "Not printed in the score". (`title`, `group`, `printed` and `user` show nothing.)
- Empty: "No classical works yet." Loading, error with retry, and narrow layout as the other pages.
- The piece page's way back goes to `/classical` for a filed work. The search of Ctrl+K also finds the works. Compose ("From other projects") asks for `?classical=true`.

## 4. What was built

- Backend (Sonnet; audited by the orchestrator): `library/classical.py`, `library/classical_fixture.py`, `api/classical.py`, revision `0011_classical_works.py`, `ClassicalWork` in `db/models.py`, `?classical=true` and `ProjectRow.classical` in `api/projects.py`, `tests/test_classical.py`.
- Frontend (Sonnet): `api/classical.ts`, `pages/classical/{ClassicalPage,EditWorkDialog}.tsx`, `pages/classical/classicalTree.ts`, the route `/classical`, the sidebar item, Ctrl+K, Compose, the way back of the piece page, three optional props of `ui/ListRow.tsx`, `confirmLabelFor` of `pages/library/TextDialog.tsx`, `npm run check:classical` (`--base` and `--database` of a separate app; no default port).
- Differences from section 3, kept: "Unknown composer" sorts last; a work without an opus shows its catalogue number in the title ("Mazurka B. 16 No. 2"); a piece number above 99 is a page number and is dropped; the search is in the address (`?q=`) and draws 300 works at most; the arrow keys move in the tree; a name in other capitals is the folder that exists (rename and Edit details).

## 5. Faults found by the trials, and corrected

| Fault | Found with | Correction |
|---|---|---|
| "Op. 7 No. 1" also found "Op. 17 No. 4": the search compared parts of words | `check:classical` on the real backend | Numbers are compared whole, and a number after "op", "no", "k"... must follow that word in the text |
| The "Check" mark on 232 of 706 works, most with a right title | the 706 works of the Phase 3 skeletons | The rule of section 3.1; now 70 of 706 (10 %): 46 of 216 one-work Chopin files, 24 of 490 works of books |
| A tempo or a dedication as the title of a one-work file ("Leggiero", "Clotilde de Caraman") with no mark | the same | The file name wins when it says another genre, and the work is marked |
| A group with its opus on one line ("Kinderszenen Op. 15") lost | a new test | The text before the opus is the name |
| A misread folder name of 42 works could be corrected only one work at a time | the same | `POST /classical/rename` and the `⋯` of composers and genres |

Known and left (faults of the skeleton, corrected by hand with Edit details or Rename): tempo lines as titles inside books (Debussy), titles cut by the OCR ("jeun Variationen"), fugues, marches and other genres missing in `GENRE_FOLDERS` under "Other" (23 works of Chopin, 25 of Schubert), a group that carries over to the next pieces (Schumann's "Romanze" under Waltzes). Old LLM trial skeletons of Phase 3 have no `file_hint`; the ingest always passes it.

## 6. Checks

- `check:classical` on a separate app with a temporary database: 58 of 58. Build and lint pass. `tests/test_classical.py` + `tests/test_database.py`: 46 pass. The whole backend suite (2026-12-16, with the uncommitted work of Phase 5 in the tree): 2011 passed, 19 skipped, 0 failed.
- On a copy of the real database (deleted after): 0010 -> 0011 changed no row count, integrity and foreign keys right; `check:folders` 24, `check:compose` 24, `check:library` 30 pass (the rows of `ListRow` did not change for the old pages).
- `check:projects` fails on the copy, and not because of this phase: it waits for a text of the Source step that changed in implementation 07 Phase 8 (`check-flow.mjs` has the same line). Proposed to the user as a separate task.
- The real database is still at 0010: it migrates when the app next starts.
- Pictures with the 706 real works (titles only, no music in them): `gallery/phase6/`.

## 7. For Phase 7

- The works are the owner's: only the master user sees the section.
- Docs to write: a section on Classical in `context/frontend/`, the table in `context/07-database.md` and `paths-and-data.md`, the routes in `endpoints.md`, the components.
- After an ingestion: look at the rows with "Check" first, then at misread genre folders (Rename).
