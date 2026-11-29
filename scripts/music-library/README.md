# Music library scripts

These scripts download the worldwide charts from musicchartsarchive.com and store
songs, artists, albums, lyrics and rankings in `data/music-library/` next to the
repository (or `MUSIC_LIBRARY_DIR` when that is set). The app does not read that database.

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

This creates `data/music-library/library.sqlite` (or `MUSIC_LIBRARY_DIR`). An empty raw
folder creates the tables only. When the raw HTML is already on disk, the same command
fills the rows. A second run deletes the previous rows and writes them again.

## Later phases

Phase 2 downloads the decade pages, the year pages and every dated week page.
Pages wait in `visit_queue` inside `manifest.sqlite`. Ten workers take pending
rows. The 10 second delay is shared, so the gap between requests is 1 second.
A file already saved with HTTP 200 is not requested again. `--refresh` downloads
it again. If the site returns 403, 429 or 503, every worker waits, and that URL
is tried again after 60 seconds, then 120, then 240. If it still fails, the
command stops. Saved files stay. The same command continues from the pages that
are missing. `--workers 1` is the old pace, 10 seconds between requests.

```bash
python3 scripts/music-library/download_charts.py
```

Phase 3 downloads the song, artist and album pages linked from those weeks, then
the extra album and artist links found on the saved song and album pages. The
default is 30 workers, so the gap between requests is one third of a second.
A page already saved with HTTP 200 is skipped. If the process stops, or the site
returns 403, 429 or 503 after the retries, run the same command again.

The progress file is rewritten about once a second. It does not need the terminal.

```bash
python3 scripts/music-library/download_entities.py --workers 30
python3 scripts/music-library/download_entities.py --status
cat ../data/music-library/phase3-progress.txt
```

`--status` prints that file, whether the process is still alive, and the counts
in `manifest.sqlite`. The detailed lines are in `../data/music-library/phase3-download.log`
when the download is started in the background. The `../data` path is from the
public-library folder; from `aimpromptu` it is the same `../data/music-library`.

Phase 4 fills the database and prints the checks:

```bash
python3 scripts/music-library/build_library.py
python3 scripts/music-library/checks.py
```

Phase 5 writes the all-weeks popularity into `popularity`, for every song and
every album, region worldwide. A song uses the singles rankings. An album uses
the album rankings. A position worse than 100 adds nothing. The same command
again deletes those rows and writes them again. `build_library.py` also deletes
them, so run this after a build.

```bash
python3 scripts/music-library/popularity.py
```

`--show` prints one song or album: the score, the best position and the week
count. Repeat it for more than one. The best position is the lowest position
number in the rankings. The week count is every stored week, including a
position worse than 100.

```bash
python3 scripts/music-library/popularity.py \
  --show /singles/bee-gees/stayin-alive \
  --show /albums/taylor-swift/folklore
```

A time range is `--from YYYY-MM-DD --to YYYY-MM-DD`. Both ends are included.
The scores are printed and are not stored. Without `--show`, every song and
album that has a week in the range is printed.

```bash
python3 scripts/music-library/popularity.py \
  --from 1977-01-01 --to 1979-12-31 \
  --show /singles/bee-gees/stayin-alive
```
