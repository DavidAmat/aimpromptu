# The PDF sheet reader (overview)

A piece can start from the PDF of a printed piano sheet. The user chooses the pages; the backend reads them and
writes the notes that sound, the sheet **as printed** (the names, figures, grupos and bar lines of the print; the AI
never writes it) and a piano sound, because a PDF piece has no recording ([piano-sound.md](piano-sound.md): a sampled piano, the pedal at
every bar line, a tempo the user saves).

- **The reader** is the one of implementation 08 (Phase 3B, "scene-9"): a segmenter cuts each page into líneas;
  one detector per casuística (grupos, silencios, claves, alteraciones, figuras, puntillos, notas de adorno, trinos,
  octavas) reads each línea; post hoc rules fix what the detectors miss; a reader writes one annotation per línea;
  a second pass joins the líneas of all pages into the piece.
- **Measured quality** (implementation 08, Phase 3B, on the tuning sets, critical differences only): granular val 20,
  granular train 140, pasajes dev 22 critical rows; the user accepted it at gate G8.
- **The code in the app** (`aitu_backend/ocr/`) is a copy of the lab (`aitu-backend/ocr/`), made by a script; the lab
  is where the reader changes. The weights (143 MB) live outside git, in the model folder.
- **Speed:** 2 to 3 seconds a page on the GPU with 7 or 8 readers at the same time (implementation 09; about 20 to 30 before); on the CPU a
  page takes a few minutes. The readers run on the efficiency cores, because the fast cores of this machine overheat, and the whole
  machine stays at 80 % of its CPU, memory and GPU memory or less: the rest is the user's.
- **A whole book** becomes one piece per work (the master user): the app finds where each work starts, reads the pages, and files the
  works in the [Classical](../frontend/classical.md) section. A book of 153 pages takes 7 to 8 minutes. It can stop and go on later.

Detail for developers: [pdf-reader.md](../../documentation/services/backend/pdf-reader.md).
