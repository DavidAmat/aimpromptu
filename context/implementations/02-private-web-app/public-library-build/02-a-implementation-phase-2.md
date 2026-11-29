# 02-a Phase 2: The week pages

The plan is [`02-a-public-library-build-plan.md`](02-a-public-library-build-plan.md) section 10, Phase 2.
The status lookup is [`02-a-public-library-build-checklist.md`](02-a-public-library-build-checklist.md).
This report is for the agent of Phase 3.

The download finished on 2026-10-06. The checklist was ticked on 2026-10-06, when Phase 4 confirmed
the manifest. Every row below is HTTP 200. There is no row with another status.

# 1. What was saved

| Kind | Pages | HTTP status |
|---|---|---|
| decade | 6 | 200 |
| year | 102 (51 singles years, 51 album years) | 200 |
| week | 5,231 | 200 |

Week split: 2,615 singles weeks, 2,616 album weeks.

The files are in `data/music-library/raw/` next to the repository
(`/home/david/Documents/projects/music/data/music-library`). The log is
`phase2-download.log` in that same folder. The manifest is `manifest.sqlite`.

# 2. Count report

Printed at the end of `phase2-download.log`:

```
singles weeks: 2615
album weeks: 2616
unique song paths: 9113
unique artist paths: 2856
unique album paths: 7834
Phase 3 estimate from week pages: 19803 pages, 55.0 hours at 10 seconds per page, 5.5 hours with 10 workers
```

Song and album pages can add album and artist links that are not on a week page. Those extra pages
are counted when Phase 3 reads the saved HTML.
