"""A piece made from the PDF of a printed piano sheet (implementation 07; the reader of implementation 08, Phase 5).

The reader itself is :mod:`aitu_backend.ocr`: the scene-9 reader of implementation 08, copied from the lab
(``aitu-backend/ocr``) by ``ocr/lab/export_app.py`` and never changed here. This package is the app's side of it:

* :mod:`~aitu_backend.pdf_piece.networks`: the reader's weights, checked against their fingerprints; the device of
  a reading.
* :mod:`~aitu_backend.pdf_piece.reading`: a PDF read in a child process (:mod:`~aitu_backend.pdf_piece.worker`), on
  the GPU or on the CPU, on a few cores (07, Phase 6, decision 6). The child runs a pool of reader processes
  (:mod:`~aitu_backend.pdf_piece.pool`, implementation 09, Phase 2).
* :mod:`~aitu_backend.pdf_piece.piece`: the upload, the job and what a reading writes.

Nothing is imported here, so the child process can set its cores before numpy and torch load.
"""
