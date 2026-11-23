"""A piece made from the PDF of a printed piano sheet (implementation 07).

The reader itself is :mod:`aitu_backend.omr`, copied from the research repository and never changed
here (``omr/SOURCE`` names the research commit). This package is the app's side of it:

* :mod:`~aitu_backend.pdf_piece.networks`: the reader's three networks, checked against their
  fingerprints and loaded once per device; the device of a reading (Phase 6).
* :mod:`~aitu_backend.pdf_piece.reading`: a PDF read on the GPU in this process, or on the CPU in a
  child process (:mod:`~aitu_backend.pdf_piece.cpu_worker`) on a few cores (Phase 6, decision 6).

Nothing is imported here, so the child process can set its cores before numpy and torch load.
"""
