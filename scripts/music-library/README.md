# Music library scripts

These scripts download the worldwide charts from musicchartsarchive.com and store
songs, artists, albums, lyrics and rankings in `.music-library/library.sqlite`.
The app does not read that database.

The plan is `context/implementations/02-private-web-app/public-library-build/`.

Run the commands from the repository root. They use the Python standard library only.

## Phase 1

```bash
python3 scripts/music-library/test_parse.py
```

This check uses the saved pages in `fixtures/` and does not use the network.
It also checks the popularity examples (30 weeks at number 1 is 97.0, 10 weeks
is 77.9, one week is 45.7) and that `build_library.py` can create an empty schema.

```bash
python3 scripts/music-library/build_library.py
```

This creates `.music-library/library.sqlite` with the tables and the decade views.
Writing the rows from the raw HTML is Phase 4. The folder `.music-library/` is gitignored.

## Later phases

Phase 2 downloads the decade pages, the year pages and every dated week page.
Ten seconds pass between requests. A file already saved with HTTP 200 is skipped.
`--refresh` downloads it again. If the site returns 403, 429 or 503, the command
stops after three longer waits (60 seconds, then 120, then 240). Saved files stay.
The same command continues from the pages that are missing.

```bash
python3 scripts/music-library/download_charts.py
```

Phase 3 downloads the song, artist and album pages linked from those weeks, then
the extra album and artist links found on the saved song and album pages.

```bash
python3 scripts/music-library/download_entities.py
```

Phase 4 fills the database and prints the checks:

```bash
python3 scripts/music-library/build_library.py
python3 scripts/music-library/checks.py
```

Phase 5 writes the all-weeks popularity scores and can print a time range.
That command is documented here when Phase 5 adds it. The formula already lives
in `popularity.py`.
