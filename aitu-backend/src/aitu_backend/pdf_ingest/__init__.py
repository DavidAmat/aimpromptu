"""One big music PDF becomes one piece per work (implementation 09, Phase 5).

The ingest job joins what the earlier phases made:

* :mod:`~aitu_backend.pdf_ingest.segments`: every page segmented once, by a few processes (exact pickle for the reader, rounded
  JSON for the skeleton).
* :mod:`~aitu_backend.pdf_ingest.skeleton_stage`: the work skeleton (:mod:`aitu_backend.skeleton`) in a child process: the
  decoder's, then the LLM's (the decoder's is kept when the LLM fails).
* :mod:`aitu_backend.pdf_piece.reading`: every page with music read, a file per page, while the skeleton is made; as a GPU job
  of :mod:`aitu_backend.transcription.jobs` that gives way to a waiting one.
* :mod:`~aitu_backend.pdf_ingest.work_piece`: each work written as a piece as soon as its skeleton and its pages are there.
* :mod:`~aitu_backend.pdf_ingest.state`: the job's folder, written atomically so a crash loses only the pages in flight;
  :mod:`~aitu_backend.pdf_ingest.job`: the coordinator, ``stop`` and ``resume``.

    python -m aitu_backend.pdf_ingest run book.pdf --library-path Chopin/nocturnes/book.pdf

Nothing is imported here, so the child processes load only what they need.
"""
