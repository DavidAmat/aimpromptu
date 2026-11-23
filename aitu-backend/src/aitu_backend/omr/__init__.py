"""The PDF sheet reader: a printed piano sheet in, the notes to press out (plans 02, 02b and 02c of the research repository).

    from aitu_backend.omr import app, models, reader
    nets = models.load(folder)                                 # the three networks, checked against models.json
    out = reader.read_pdf("piece.pdf", [1, 2], nets)           # a Reading: key, onset, figure, hand, beams, decoration notes, octavas, ties, trills
    notes = app.to_notes(out.reading)                          # notes.pmn
    sheet, info = app.to_frames(out.reading)                   # the F1 frames sheet

Modules: ``pages`` (PDF page -> grey image at 20 px per staff space), ``staff_space``, ``staffs`` (staff lines), ``symnet`` (the networks),
``textboxes`` (the text detector), ``symbols``, ``trills``, ``rhythm``, ``assembly`` (symbols -> notes), ``reading`` (the Reading),
``reader`` (the one path), ``app`` (Reading -> ``notes.pmn`` and F1), ``models`` (the files and their fingerprints). See ``README.md``.

Importing the package loads nothing heavy: OpenCV and torch load only with the modules that need them.
"""
