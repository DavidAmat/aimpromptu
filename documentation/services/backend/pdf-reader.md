# The PDF sheet reader

A user uploads the PDF of a printed piano sheet, chooses its pages, and gets a piece: the notes that sound
(`notes.pmn`), the sheet as printed (`sheet.f1`, `printed=1`) and a piano sound made from the notes. Since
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
- **Device:** the GPU when `AITU_DEVICE` is not `cpu` and the GPU has 5 GB free; else the CPU. The reading always runs
  in a child process, tied to `AITU_OMR_CPU_CORES` (default 16-31) with `AITU_OMR_CPU_THREADS` torch threads
  (default 4): the fast cores of this machine reach 100 °C in seconds. The child caps its GPU memory at 4 GB.
- **Speed (measured 2026-12-13):** on the GPU about 30 s a page of 4 to 6 líneas (7 pages of three PDFs in 165 s,
  with the start of the child); on the CPU about 25 to 40 s per línea (a page of 4 líneas in about 2.5 minutes). On
  the GPU most of the time is the detectors' decoders and rules, which run on the CPU cores of the child. The detector of trinos ran 57 times slower on the CPU
  in bfloat16, so it runs in float32 there.

## 5. Tests

- `tests/test_pdf_piece.py`: the upload, the job, the printed sheet under edits, undo, hands, transposition, paste;
  the readings are annotations of `tests/data/pdf_piece/` through the second pass. One test reads a made-up PDF (the
  annotations drawn by the app's engine) with the real reader.
- `tests/test_pdf_piece_reading.py`: the child process, its cores, stop, errors; a drawn page read back note for note.
- `tests/test_pdf_piece_networks.py`: the weights, the device, the settings, the copy of the lab.

The tests that need the weights are skipped without `AITU_OMR_MODELS`.
