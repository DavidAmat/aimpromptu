# The PDF sheet reader (overview)

A piece can start from the PDF of a printed piano sheet. The user chooses the pages; the backend reads them and
writes the notes that sound, the sheet **as printed** (the names, figures, grupos and bar lines of the print; the AI
never writes it) and a piano sound, because a PDF piece has no recording.

- **The reader** is the one of implementation 08 (Phase 3B, "scene-9"): a segmenter cuts each page into líneas;
  one detector per casuística (grupos, silencios, claves, alteraciones, figuras, puntillos, notas de adorno, trinos,
  octavas) reads each línea; post hoc rules fix what the detectors miss; a reader writes one annotation per línea;
  a second pass joins the líneas of all pages into the piece.
- **Measured quality** (implementation 08, Phase 3B, on the tuning sets, critical differences only): granular val 20,
  granular train 140, pasajes dev 22 critical rows; the user accepted it at gate G8.
- **The code in the app** (`aitu_backend/ocr/`) is a copy of the lab (`aitu-backend/ocr/`), made by a script; the lab
  is where the reader changes. The weights (143 MB) live outside git, in the model folder.
- **Speed:** about 30 seconds a page on the GPU; on the CPU about half a minute per línea, so a page takes a few
  minutes. The reading runs in a child process on the efficiency cores, because the fast cores of this machine overheat.

Detail for developers: [pdf-reader.md](../../documentation/services/backend/pdf-reader.md).
