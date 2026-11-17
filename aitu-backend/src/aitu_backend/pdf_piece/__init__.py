"""A piece made from the PDF of a printed piano sheet (implementation 07).

The reader itself is :mod:`aitu_backend.omr`, copied from the research repository and never changed
here (``omr/SOURCE`` names the research commit). This package is the app's side of it:

* :mod:`~aitu_backend.pdf_piece.networks`: the reader's three networks, checked against their
  fingerprints and loaded once per device; the device of a reading (Phase 6).
"""
