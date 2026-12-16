# 09 Phase 7: notes (the readings that exist go into the app)

Only AI agents read this file. Orchestrator: Opus 5.5, alone, 2026-12-16 from 16:32. Plan section 10.

## 1. The start

- Phase 5 was closed in the notes but **not committed**. Its tests passed, so it was committed first (`87ae7254`, only its files). The older files in the tree
  (PNG of November, `ocr/lab/llmview/`, the 08 documents, the new guidelines) are not of 09 and stay uncommitted.

## 2. How it was done (tools and logs in `/mnt/ssd2/aimpromptu/ocr/fast/p7/`)

| Step | Tool | Result |
|---|---|---|
| Copy of the real database | SQLite backup + rsync | 82 projects |
| The three jobs, ready to resume | `tools/bring_jobs.py <db>` | No works, no report, status `stopped`, empty title prefix (a `done` job does not resume) |
| Resume, GPU hidden, under the guard | `tools/all.sh <db> <log>` | 77 works in about 2 minutes: only the cut of the pages and the writing; `readers` empty, so nothing was read |
| Against Phase 5 | `tools/compare.py <db>` | Same spans and notes (4 595, 63 458, 277 164); 3 líneas failed, all in Op. 111 |
| Names | `library.ontology --apply` on the copy | 16 minutes for 4 parts x 2 answers (DeepSeek slow); `copy-ontology.jsonl` keeps the answers |
| Names on the real library | `tools/names.py` | The same stored answers with the corrected rules, then 7 names by eye. No second request: answers change from run to run |
| Every piece | `tools/pieces.mjs` | 76 of 76: sheet, notes, sound, opening drawn and played, 0 faults; the section and 3 pieces seen in a browser (on the copy; on the real app only reads) |
| The user's projects | `tools/fingerprint.py` | 82 of 82 with the same rows and files; of 9 273 files of the database folder none lost or changed |

- **Beethoven: 38 of 38 shown** (34 before): the missing ones had the weak title "Sonata". Their openings agree with their names, looked at one by one.
- On the real library the first go at Beethoven was stopped by the guard at 96 C while it cut the pages; the resume went on from there.
- Backup before it: `/mnt/ssd2/aimpromptu/backups/database-2026-12-16-before-classical/` (2.0 GB, whole). The real database is at 0011.

## 3. Faults found and corrected

- **The page hid works of one book.** DeepSeek gave the three écossaises Op. 72 No. 3, 4, 5 the number 3, twice, so two were hidden as copies. Now pieces of one
  book whose printed numbers differ are never one work (`ontology._printed_apart`): each takes its printed number and the Check mark.
- **A name from memory alone looked sure.** "NOCTURNE" (C minor, B. 108) was answered twice as Op. 55 No. 2. A print that says only a genre now gives a name to
  check (`_only_a_genre`).
- **`POST /pdf-ingest/{id}/resume` always failed** (500): `_start` did not take `retry_failed`. The tests had only its refusals.
- Names by eye (`names.py`, kept as edits of the user): Sonata Anh. 5 No. 1 and 2, the three écossaises, Nocturne B. 108, March in B minor.

## 4. Known, left

- `first_page` of the Chopin works counts from the 13-page excerpt (1 to 13), not from the book (30 to 42). When the whole of Chopin is read, the new copies of these
  works will be joined with them by title.
- The Marche funèbre Op. 72 No. 2 is in the book in two versions (Fontana, Oxford): one work, the first is shown.
- Reading errors in the openings: notes far above the staff (Op. 14 No. 2, Op. 26, Op. 49 No. 1, Anh. 5 No. 1).
- The app was started for the user with `AITU_PRELOAD_ENGINE=none`: the first transcription loads the model then.
