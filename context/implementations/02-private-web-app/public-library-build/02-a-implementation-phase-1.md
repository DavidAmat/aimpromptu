# 02-a Phase 1: The scripts, the fixtures and the schema

The plan is [`02-a-public-library-build-plan.md`](02-a-public-library-build-plan.md) section 10, Phase 1.
The status lookup is [`02-a-public-library-build-checklist.md`](02-a-public-library-build-checklist.md).
This report is for the agent of Phase 2.

# 1. Where the work is

The original folder, `/home/david/Documents/projects/music/aimpromptu`, stayed on `feat/phase-0`.
Another agent is editing that checkout. This phase did not checkout a branch there.

Phase 1 created a second folder and a new branch from `58cdfaf` (the commit that already contains
this plan):

- Folder: `/home/david/Documents/projects/music/aimpromptu-public-library`
- Branch: `feat/02-a-public-library`

All later edits and commits of this work happen in that folder. Do not checkout
`feat/02-a-public-library` in the original folder. One branch can be checked out in only one folder.

# 2. What was done

| Task | Result |
|---|---|
| 1.1.1 | Worktree and branch above. The original folder was still `feat/phase-0` after the worktree was created |
| 1.1.2 | `scripts/music-library/` and one `.gitignore` block, `/.music-library/` |
| 1.1.3 | Six live pages saved under `scripts/music-library/fixtures/`. Each response was HTTP 200. Ten seconds between requests |
| 1.2.1 | `common.py`: paths, the delay, the HTTP client, the parser |
| 1.2.2 | `python3 scripts/music-library/test_parse.py` from the worktree root: 12 tests, no network, all passed |
| 1.2.3 | `build_library.py` creates the section 7.2 tables on an empty raw folder. A second run does not duplicate `worldwide` |
| 1.2.4 | The popularity examples are 97.0, 77.9 and 45.7. Those round to the plan's 97, 78 and 46 |

`download_charts.py`, `download_entities.py` and `checks.py` are in the folder. Phase 2 runs the
first. Phase 3 runs the second. Phase 4 runs `build_library.py` (the row fill is not written yet)
and `checks.py`. Phase 1 did not fill rows and did not download the chart weeks.

# 3. Fixtures

Saved on 2026-10-05 with `User-Agent: AImpromptuMusicLibrary/1.0 (personal local archive)`.

| File | What the test checks |
|---|---|
| `fixtures/singles/bee-gees/stayin-alive.html` | Title `Stayin' Alive`, artist `/artists/bee-gees`, album `/albums/soundtrack/saturday-night-fever`, lyrics keep the line break, history has 1977-12-10 position 65 and 1978-02-11 position 1 |
| `fixtures/singles/pitbull/give-me-everything.html` | Artist links, in order, `/artists/pitbull` and `/artists/ne-yo` only |
| `fixtures/singles-chart/1978/1978-02-11.html` | 50 rows. Position 33 links `/artists/art-garfunkel` only |
| `fixtures/albums/taylor-swift/folklore.html` | Release date `2020-07-24`, 17 tracks, Exile without the featuring text, The Lakes with no song, the bonus line is not a track |
| `fixtures/albums/soundtrack/saturday-night-fever.html` | No release date. Album artist `/artists/soundtrack` only. Printed numbers restart at 1. `performed by` links are not album artists |
| `fixtures/album-chart/1978/1978-02-11.html` | 50 rows. The album href is `https://musicchartsarchive.com/albums/...` and becomes the path |

The week files use the same year folders as `.music-library/raw/`.

# 4. What the HTML does

These are observations from the fixtures. They do not change the plan.

- The title is `h1#page-title`. `Stayin&#039; Alive` becomes `Stayin' Alive`.
- Song artists are the links in `field-name-field-song-artist`, in order. Album artists are the links in `field-name-field-album-artist` only. The class `field-name-field-album-artist-display` is the heading text, not the artist link.
- The Give Me Everything credit line (`Pitbull feat. Ne-Yo, AfroJack & Nayer`) is in the meta description. It is not in the Artist field.
- The Art Garfunkel cell is `<a href="/artists/art-garfunkel">Art Garfunkel</a> with James Taylor &amp; Paul Simon</a>`. The spare `</a>` is ignored. The extra names are not artists.
- Lyrics use `<br />` inside `<p>`. The parser keeps those as line breaks.
- The release date is the `content` attribute `2020-07-24T00:00:00-05:00`. The stored value is the date prefix `2020-07-24`, which is the date the plan names.
- A track list is one paragraph. Lines are separated by `<br />`. A line that does not start with a number is ignored. Saturday Night Fever also has `Side four`, not only sides one to three. That side is ignored the same way. The album has 17 tracks.
- A linked track title is the link text (`Exile`, `The 1`). An unlinked title drops the wrapping quotes and a trailing `(performed by ...)` or `(featuring ...)`. `Jive Talkin'` keeps the apostrophe. The Lakes has no song path.
- Chart History is `table.history-table`. The printed peak is outside that table: `Peak Position: #1` and either `Number of Weeks on Chart` (song) or `Number of Weeks in Top 50` (album). Stayin' Alive prints peak 1 and 27 weeks, and the history has 27 rows, ending at position 98 on 1978-06-10. The peak and the week count are parsed for the later check. They are not columns.
- Album chart rows use absolute `https://musicchartsarchive.com/albums/...` hrefs. Singles chart rows use paths. Both become the path.

Two pages were read and not saved, only to confirm the Phase 2 link list. Both were HTTP 200.

- `/1970s` has 8 year links: singles and albums for 1976, 1977, 1978 and 1979. There is no 1970 to 1975, which matches the plan (charts start on 1976-09-04).
- `/singles-charts/1978` has 52 week links, from 1978-01-07 to 1978-12-30. `/singles-chart/current` is not among them.

`download_charts.py` collects year links and dated week links from those anchors. It does not request `/search/` or `current`.

# 5. Schema and popularity

`build_library.py` creates the tables, the partial unique indexes on `ranking`, and the views
`song_decade` and `album_decade`. It then deletes previous rows and writes three reference rows:
region `worldwide`, chart `singles`, chart `albums`. Decade labels from the view: 1978 is `70s`,
2004 is `00s`, 2017 is `10s`, 2024 is `20s`, a null year is null. There is no genre column and no
tag table.

If the raw folder already has HTML, the command still only writes the schema and prints that
writing rows is Phase 4. Do not treat that message as a finished database.

`popularity.py` holds the weights in one place. N is 100. A position worse than 100 adds nothing.
The unit results, already rounded to one decimal place, are:

| Weeks at number 1 | Score | The plan's example |
|---|---|---|
| 30 | 97.0 | 97 |
| 10 | 77.9 | 78 |
| 1 | 45.7 | 46 |

Phase 5 writes the all-weeks scores into `popularity` and prints a time range. The function is
ready. The database command is not.

# 6. What Phase 2 runs

From the worktree root:

```bash
python3 scripts/music-library/test_parse.py
python3 scripts/music-library/download_charts.py
```

The download is one process, ten seconds between requests, and it skips a file already saved with
HTTP 200. On 403, 429 or 503 it retries that URL after 60, 120 and 240 seconds. If it still fails,
the process exits 2, leaves the saved files, and records the failed URL in
`.music-library/manifest.sqlite` with that status. Only status 200 is skipped, so the same command
tries the failed URL again. That stop is Q-1. The recommended next step is a longer delay, then the
same command. Phase 1 did not hit it.

The command prints singles weeks, album weeks, unique song paths, unique artist paths, unique album
paths, and the hours for those week-page entities at 10 seconds per page. Song and album pages can
add further album and artist links. Those are counted in Phase 3, not in this estimate.

Q-1 and Q-2 were not raised. The plan was not changed.
