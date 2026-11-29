# 02-a Phase 5: Popularity

The plan is [`02-a-public-library-build-plan.md`](02-a-public-library-build-plan.md) section 10, Phase 5,
and section 8. The status lookup is
[`02-a-public-library-build-checklist.md`](02-a-public-library-build-checklist.md).
This report closes the plan. There is no Phase 6.

Worktree: `/home/david/Documents/projects/music/aimpromptu-public-library`, branch
`feat/02-a-public-library`. Do not checkout that branch in the original folder.

The database is `/home/david/Documents/projects/music/data/music-library/library.sqlite`.
The popularity rows are in that file. They are not in git. The app does not read them.

# 1. What was done

| Task | Result |
|---|---|
| 5.1.1 | `python3 scripts/music-library/popularity.py` wrote the all-weeks score of every song and every album. 9,113 songs, 8,341 albums, 17,454 rows, region `worldwide`. A second run wrote the same rows: count 17,454, sum of scores 835,444.6 |
| 5.1.2 | Stayin' Alive and Folklore printed for all weeks. Stayin' Alive printed again for 1977-01-01 to 1979-12-31. That window contains every ranking week of the song, so the score stays 90.2. A 1978-only window, used as a check, changes it to 89.0 |
| 5.1.3 | `scripts/music-library/README.md` documents the commands. This file is the closing report |

`python3 scripts/music-library/test_parse.py`: 21 tests, no network, all passed. The unit examples are unchanged: 30 weeks at number 1 is 97.0, 10 weeks is 77.9, one week is 45.7.

A song uses the singles rankings. An album uses the album rankings. N is 100 (D-6). A position worse than 100 adds nothing to the score. The week count still includes that week. The best position is the lowest position number in the chosen weeks, including a position worse than 100.

`build_library.py` deletes the `popularity` rows when it rebuilds the other tables. Run `popularity.py` again after a build.

# 2. Commands

From the repository root of the worktree:

```bash
python3 scripts/music-library/popularity.py
python3 scripts/music-library/popularity.py \
  --show /singles/bee-gees/stayin-alive \
  --show /albums/taylor-swift/folklore
python3 scripts/music-library/popularity.py \
  --from 1977-01-01 --to 1979-12-31 \
  --show /singles/bee-gees/stayin-alive
```

The first command replaces every row in `popularity`. `--show` prints the title, the source path, the score, the best position and the week count. With no `--from` and no `--to`, it also writes, and the printed score must match the stored score.

`--from` and `--to` are inclusive. A time range is printed and is not written (D-8). After the 1977-1979 print, the stored all-weeks score of Stayin' Alive was still 90.2.

# 3. Prints

All weeks:

```
Wrote all-weeks popularity: 9113 songs, 8341 albums, region worldwide.
Stayin' Alive
source path: /singles/bee-gees/stayin-alive
range: all weeks
score: 90.2
best position: 1
week count: 27
stored: 90.2

Folklore
source path: /albums/taylor-swift/folklore
range: all weeks
score: 100.0
best position: 1
week count: 307
stored: 100.0
```

1977-01-01 to 1979-12-31:

```
Stayin' Alive
source path: /singles/bee-gees/stayin-alive
range: 1977-01-01 to 1979-12-31
score: 90.2
best position: 1
week count: 27
stored: no (a time range is not written)
```

# 4. Stayin' Alive against the chart history

The score 90.2 is the formula on these 27 positions. The unrounded value is 90.225621. Four of the weeks are position 1. The first week is 1977-12-10 at position 65. The week 1978-02-11 is position 1. Both match the examples in plan section 9. The last week is 1978-06-10 at position 98.

| Date | Position |
|---|---|
| 1977-12-10 | 65 |
| 1977-12-17 | 52 |
| 1977-12-24 | 39 |
| 1977-12-31 | 39 |
| 1978-01-07 | 28 |
| 1978-01-14 | 17 |
| 1978-01-21 | 10 |
| 1978-01-28 | 3 |
| 1978-02-04 | 1 |
| 1978-02-11 | 1 |
| 1978-02-18 | 1 |
| 1978-02-25 | 1 |
| 1978-03-04 | 2 |
| 1978-03-11 | 6 |
| 1978-03-18 | 2 |
| 1978-03-25 | 2 |
| 1978-04-01 | 2 |
| 1978-04-08 | 2 |
| 1978-04-15 | 2 |
| 1978-04-22 | 13 |
| 1978-04-29 | 13 |
| 1978-05-06 | 26 |
| 1978-05-13 | 28 |
| 1978-05-20 | 40 |
| 1978-05-27 | 71 |
| 1978-06-03 | 71 |
| 1978-06-10 | 98 |

The plan asks for the 1977-1979 print so that a time range changes the score. For this song the window does not change it, because every ranking week is already inside 1977-12-10 to 1978-06-10. The unit test `test_time_range_drops_weeks_outside_it` covers a range that leaves weeks out.

A check with only 1978 leaves out the four weeks of December 1977 (positions 65, 52, 39, 39):

```
Stayin' Alive
source path: /singles/bee-gees/stayin-alive
range: 1978-01-01 to 1978-12-31
score: 89.0
best position: 1
week count: 23
stored: no (a time range is not written)
```

That print is not stored. It is not a replacement for the 1977-1979 print the plan names.

# 5. Folklore and the top of the scale

Folklore has 307 album rankings, all inside position 1 to 100. The best position is 1. Eight weeks are position 1. The first week is 2020-08-08 at position 1. The last week in the download is 2026-10-03 at position 55.

The unrounded score is 99.999970, which rounds to 100.0. The formula approaches 100 when the sum of week points is large and the best position is 1. Two songs and 44 albums are stored as 100.0. The weights are the ones in the app plan, section 15.6. This work does not tune them (plan section 13). The app plan's Q-6 still owns that.

# 6. Scores of 0

6 songs are stored as 0.0. Each has no ranking row. They are the same songs Phase 4 listed with no artist, except `/singles/everlast/what-its-like`, which has rankings and a score above 0:

- `/singles/bebe-rexha/dirty-blonde`
- `/singles/frida/somethings-going-on`
- `/singles/iann-dior/im-gone`
- `/singles/jason-isbell/the-nashville-sound`
- `/singles/mystikal/unpredictable`
- `/singles/post-malone/twelve-carat-toothache`

309 albums are stored as 0.0. 291 of them have no album ranking. An album linked from a song page can exist with no album chart (D-7). 18 have one to three weeks at position 96 to 100. Those weeks are inside N, and the points are so small that one decimal place is 0.0. Example: `/albums/beach-boys/l-a-light-album`, one week at position 100.

# 7. This plan is finished

Phases 1 to 5 are complete. The files on disk are the raw HTML, `manifest.sqlite` and `library.sqlite` under `/home/david/Documents/projects/music/data/music-library/`. Import into the app, Spain, Catalan, genre, tags and the popularity weights stay outside this plan.
