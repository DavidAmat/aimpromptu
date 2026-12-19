# The PDF sheet reader

A user uploads the PDF of a printed piano sheet, chooses its pages, and gets a piece: the notes that sound
(`notes.pmn`), the sheet as printed (`sheet.f1`, `printed=1`) and a piano sound made from the notes ([piano-sound.md](piano-sound.md)). Since
implementation 08, Phase 5 (2026-12-13) the reader is the **scene-9 reader** of implementation 08, Phase 3B; the
reader of implementation 07 (`aitu_backend/omr/`) was removed.

## 1. The flow

| Step | Where | What |
|---|---|---|
| Upload | `POST /pdf/upload` (`pdf_piece/piece.py: ingest`) | a new project with one part of source kind `pdf`, no audio, no notes; the PDF kept as a temporary file of the part |
| Pages | `GET /pdf/{uuid}/pages/{n}.png` | page pictures for the choice |
| Read | `POST /pdf/{uuid}/read` `{"pages": "1-3, 5"}` | the job `pdf-read:<part>` (`piece.read_and_write`): in the GPU queue when the GPU has room, else on the CPU |
| measure | `pdf_piece/networks.check` | the reader's weights: size and SHA-256 against `ocr/models.json` |
| read | `pdf_piece/reading.read_pdf` | one child process (`pdf_piece/worker.py`) reads the pages, one progress tick per page |
| write | `piece.write` | the second pass, then `notes.pmn`, `sheet.f1`, the sound, `read.json` |

A second reading of the same part replaces the notes and the sheet (the old notes go to the history). `POST
/pdf/{uuid}/read/stop` stops the reading after the page in progress. The AI never writes a printed sheet.

## 2. The reader (`aitu_backend/ocr/`)

For each page:

1. **The segmenter** (`core/segment`, implementation 08 Phase 1) cuts the page into líneas (systems), pentagramas
   and compases.
2. **Each línea** is drawn at 24 px per staff space and goes through the chain `granular/scene9/linea.py`:
   the detectors (grupos, silencios, claves and armaduras, octavas, alteraciones, figuras, puntillos, notas de
   adorno, trinos), the staffs completed, then the post hoc steps of Phase 3B.4 (grupos, zoom, adornos, the place of a
   head, subgrupos, the two heads of a second, ornaments, the frame, figuras, signs, small notes).
3. **The reader** (`granular/reader/read.py`) writes the línea as one annotation (`.ann`, the format of
   implementation 08), with the clefs and the armadura printed at its start.

Then **the second pass** (`core/second_pass`) reads the annotations of every línea of every page in order: it
carries the clefs, the armadura, the octava lines and the open grupos from línea to línea, gives each note its onset
(negra = 500 ms) and builds the printed sheet. A línea that fails is left out and counted (`failed_lineas` in
`read.json`); a page with no music gives no línea. When no chosen page has music the job says so in plain words.

## 3. Where the code comes from

`aitu_backend/ocr/core/` and `aitu_backend/ocr/granular/` are **copies** of the lab (`aitu-backend/ocr/aitu_ocr/` and
`aitu-backend/ocr/lab/granular/`), written by `ocr/lab/export_app.py` and never edited by hand (each file starts with
the line that says so, with the lab commit). The lab is where the reader is changed and measured. After a change:

    cd aitu-backend
    OMP_NUM_THREADS=4 PYTHONPATH=ocr:src CUDA_VISIBLE_DEVICES= taskset -c 16-21 .venv/bin/python ocr/lab/export_app.py trace
    PYTHONPATH=ocr:src .venv/bin/python ocr/lab/export_app.py write
    PYTHONPATH=ocr:src .venv/bin/python ocr/lab/export_app.py weights --to /mnt/ssd2/aimpromptu/home/omr/ocr08 > src/aitu_backend/ocr/models.json

`tests/test_pdf_piece_networks.py` fails when the copy is not what `write` gives. The hand-written files are
`ocr/reader.py` (a page -> its líneas; the líneas -> the piece) and `ocr/weights.py` (the folder and the check of the
weights).

## 4. Weights, devices, speed

- **Weights:** 22 files, about 143 MB, in `<AITU_OMR_MODELS>/ocr08/det/` (`/home/app/omr/ocr08` in the container,
  `/mnt/ssd2/aimpromptu/home/omr/ocr08` on the host). `AITU_OCR_MODELS` names another folder.
- **Device:** the GPU when `AITU_DEVICE` is not `cpu` and the GPU has room; else the CPU. The reading always runs in child
  processes, tied to `AITU_OMR_CPU_CORES` (default 16-31): the fast cores of this machine reach 100 °C in seconds.
- **The pool** (`pdf_piece/pool.py`, implementation 09, Phase 2): on the GPU up to `AITU_OMR_GPU_WORKERS` reader processes (default
  8, one torch thread each; about 6 GB of the card plus 1.1 GB each) read líneas at the same time; on the CPU
  `AITU_OMR_CPU_WORKERS` (default 1) with `AITU_OMR_CPU_THREADS` threads. The slowest decoders are compiled with Numba (the cache in
  `AITU_NUMBA_CACHE_DIR`). The reading is the same, línea by línea, as with one process.
- **The room** (`pdf_piece/room.py`): the whole machine, every program included, stays at `AITU_MACHINE_MAX_PERCENT` (default 80) of its
  CPU, RAM and GPU memory. Fewer readers start when less is free, and none when nothing is.
- **Speed (2026-12-16):** 2.2 s a page on the GPU with 7 or 8 readers on a quiet machine, 3.2 s on dense pages; about 20 s a page with one
  process before. On the CPU about 2.5 minutes a page. Most of the time is the decoders and rules, which run on the CPU cores. The
  detector of trinos runs in float32 on the CPU (57 times slower there in bfloat16).

## 5. A whole book: the ingest job (`aitu_backend/pdf_ingest/`)

One big PDF (collected sonatas, an album) becomes **one piece per work**, filed in the Classical section. For the master user: the
routes `/pdf-ingest`, or on the host

    cd aitu-backend
    PYTHONPATH=src .venv/bin/python -m aitu_backend.pdf_ingest run BOOK.pdf --library-path Beethoven/sonatas_32.pdf
    PYTHONPATH=src .venv/bin/python -m aitu_backend.pdf_ingest list        # also: resume ID [--retry-failed], stop ID, report ID
    PYTHONPATH=src .venv/bin/python -m aitu_backend.library.ontology --apply   # after the last book: the names of the works

`--library-path` is the hint for the composer and the genre. There is no button for it in the app.

| Stage | What |
|---|---|
| segment | every page cut into líneas, 8 processes |
| skeleton (`aitu_backend/skeleton/`) | where each work starts and ends, and its printed fields. First by code: the layout, a text OCR of the titles (Tesseract), a decoder over the whole book. Then one request to DeepSeek through `opencode` (the user's OpenCode subscription, no API key) corrects it. When the request fails, the skeleton of the code stays and the report says why |
| read | every page with music, one file per page, in the GPU queue; it gives way to a transcription that waits |
| write | each work as soon as its pages are read: a project with a PDF of only its pages, then its row in `classical_works` |

- **The state** is in `.database/jobs/pdf-ingest/<id>/`, so a stop, a crash or a hot CPU (the readers end above 95 °C) loses only the open
  pages, and `resume` does only what is missing. **Keep these folders:** with the pages read, a book can be written again in a
  minute, with no reading (so the first three books went into the real library, implementation 09, Phase 7).
- **Measured:** 153 pages in 7.1 and 8.1 minutes (about 5.5 to 7 of reading, the DeepSeek request beside), 435 pages in 27 minutes.
- **In the container** `opencode` needs a login once: `docker compose run --rm --no-deps backend opencode auth login --standalone opencode`. Not
  done yet (2026-12-16): until then a book ingested there keeps the skeleton of the code.
- **The names:** DeepSeek says which work each piece is, twice; the code composes the title and checks it
  (`library/ontology.py`). Look at the works with the **Check** mark, and compare the first bars with the print in a book that only
  numbers its pieces.

What the section shows is in [classical.md](../../../context/frontend/classical.md).

## 6. Tests

- `tests/test_pdf_piece.py`: the upload, the job, the printed sheet under edits, undo, hands, transposition, paste;
  the readings are annotations of `tests/data/pdf_piece/` through the second pass. One test reads a made-up PDF (the
  annotations drawn by the app's engine) with the real reader.
- `tests/test_pdf_piece_reading.py`: the child process, its cores, stop, errors; a drawn page read back note for note.
- `tests/test_pdf_piece_networks.py`: the weights, the device, the settings, the copy of the lab.

- `tests/test_pdf_piece_pool.py`, `test_pdf_piece_room.py`: the pool, the room. `tests/test_pdf_ingest.py`, `test_pdf_ingest_drawn.py`: the
  job, stop, resume, crash, the routes. `tests/test_skeleton_*.py`: the skeleton. `tests/test_classical.py`,
  `test_classical_ontology.py`: the catalog and the names.

The tests that need the weights are skipped without `AITU_OMR_MODELS`.
