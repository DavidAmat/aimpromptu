# 02-a Phase 4: The database

The plan is [`02-a-public-library-build-plan.md`](02-a-public-library-build-plan.md) section 10, Phase 4,
and section 7. The status lookup is
[`02-a-public-library-build-checklist.md`](02-a-public-library-build-checklist.md).
This report is for the agent of Phase 5.

Worktree: `/home/david/Documents/projects/music/aimpromptu-public-library`, branch
`feat/02-a-public-library`. Do not checkout that branch in the original folder.

The database is `/home/david/Documents/projects/music/data/music-library/library.sqlite`.
The raw HTML is the `raw/` folder beside it. Neither file is in git.

# 1. What was done

| Task | Result |
|---|---|
| 4.1.1 | `python3 scripts/music-library/build_library.py` filled `library.sqlite` from `raw/`. A second run wrote the same counts: 2,995 artists, 9,113 songs, 8,341 albums, 290,798 rankings, 2,616 weeks, 108,444 tracks, 48 `import_note` rows, 1 region |
| 4.1.2 | `python3 scripts/music-library/checks.py` exited 0. Stayin' Alive, Give Me Everything, Folklore, worldwide, and the schema check all held |
| 4.1.3 | The 48 notes are summarized below. No year and no artist was invented |

`python3 scripts/music-library/test_parse.py`: 19 tests, no network, all passed. One of them builds
a small raw folder from the fixtures and checks the same examples, including the earlier year when
two years are present, and a second run with the same rows.

The build took about 69 seconds. It deletes the previous rows, then writes them again, so a second
run does not add a second copy.

# 2. How a row is chosen

Week pages create every song, album and artist they link. A saved song page replaces the title, the
lyrics, the artist list and the album link. A saved album page replaces the title, the release date,
the artist list and the tracks. An album linked from a song page is created even when it is on no
album chart.

The year of a song is the year cell on an artist page, on the row that links to that song. If more
than one year is present, the earlier year is stored and `import_note` records the years. The year
of an album is the year of its release date. If the album page has no release date, the artist-page
year is used, with the same earlier-year rule.

Chart History on the song or album page is the ranking. A week page adds a week only when that date
is missing from the history. When the positions differ, the history position stays.

A track links to a song only when that song already exists. The song is not created from the track
list.

# 3. Checks

```
artists: 2995
songs: 9113
albums: 8341
weeks: 2616
rankings: 290798
songs with lyrics: 9104
songs with a year: 9110
songs with an album: 8540
albums with a release date: 6382
schema: no genre column and no tag table
region: worldwide on every song and album
Stayin' Alive: ok
Give Me Everything: Pitbull, Ne-Yo
Folklore: ok
import_note: 48
printed peak differences: none
```

`weeks` is `chart_week`: one row per date, shared by the singles chart and the albums chart.
There are 2,615 singles week files and 2,616 album week files.

The printed peak on each song and album page was compared with the best stored position. No
difference was found. The peak is not stored. `checks.py` looks in `singles/*/*.html` and
`albums/*/*.html`. An earlier glob had one extra directory level and matched nothing. That was
corrected in this phase.

# 4. import_note

48 rows. Three kinds:

| Kind | Rows | What was stored |
|---|---|---|
| Artist pages give two or more years | 19 | The earlier year |
| Chart History lists two positions for one date | 18 | The first position read |
| A week page position differs from Chart History | 11 | The history position |

Q-2 was not raised. 3 songs have no year, out of 9,113:

- `/singles/everlast/what-its-like`
- `/singles/lil-baby/forever2` (the Lil Baby page does not link this path)
- `/singles/perry-como/home-for-the-holidays-1954` (the Perry Como page does not link this path)

157 albums have no year. That is 1.9% of 8,341. The release date is missing and no artist page
links the album. The year stays empty.

7 songs and 3 albums have no artist. The Artist field on those pages links to `/node/...` rather
than `/artists/...`. The parser keeps `/artists/` links only, which is the rule in plan section 7.6.
The artist was not invented. Everlast's song page links to `/node/8750`. 29 song or album files
contain some `/node/` link. The songs with no artist are:

- `/singles/bebe-rexha/dirty-blonde`
- `/singles/everlast/what-its-like`
- `/singles/frida/somethings-going-on`
- `/singles/iann-dior/im-gone`
- `/singles/jason-isbell/the-nashville-sound`
- `/singles/mystikal/unpredictable`
- `/singles/post-malone/twelve-carat-toothache`

The albums are `/albums/drake/7969-santa`, `/albums/everlast/whitey-ford-sings-the-blues` and
`/albums/prince/symbol`.

One song file is not under `singles/{artist}/`: `singles/earth-wind-and-fire-re-release.html`,
title `September [re-release]`. The source path is `/singles/earth-wind-and-fire-re-release`.
It is stored. Identity is the source path (D-4).

# 5. Phase 5

`popularity.py` already has the formula and the unit examples (97.0, 77.9, 45.7). It does not yet
write the `popularity` table. Phase 5 runs it for all weeks, prints Stayin' Alive and Folklore, and
prints Stayin' Alive again for 1977-01-01 to 1979-12-31.
