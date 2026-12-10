# Palos (stems) of granular: notes of subagent A, 2026-12-09

## Methods (web, 10 lines)
1. Audiveris, step STEM_SEEDS (handbook, `audiveris.github.io/audiveris/_pages/explanation/steps/stem_seeds`): vertical filaments from the sections of a vertical LAG (run-length), thin sections only; extended later in STEMS. Tried (`lag`).
2. Audiveris, SIG: a head and a stem are tied by a relation with a grade (distance, side of the head). Taken: the cost of each column by its side of the head (`palos.Palo.score`).
3. Run-length statistics (Fujinaga 1996, Roth 1994): vertical runs, staff lines out, then "stem complex". Same family as 1; staff removal makes the holes we had. Not taken.
4. Rossant and Bloch, Bellini: vertical morphological opening, then components. Tried (`morph`).
5. Pugin, Rebelo ("stable paths"): minimum-cost paths, made for staff lines; turned upright for stems. Tried with our D3L stem map (`pathmap`).
6. Pacha et al. 2018 (ISMIR): a detector of primitives (stem is one class) on MUSCIMA++ crops: boxes of thin objects are bad (1 to 3 px wide). Not for making labels.
7. oemer, homr: segmentation with one channel "stems and rests", stems = its vertical blobs near heads. Our D3L `stem` map is the same thing (8 px per cell: too coarse for a box).
8. Choi 2019 (RIT): detection robust to left-over staff lines, no need of staff removal. Supports measuring on the raw ink.
9. Calvo-Zaragoza: pixel classifier for staff removal. Not needed: a staff line is ink, not a hole.
10. Chosen: our own row-by-row trace on the raw ink from the head (below), because the rule ("a white row ends it") is exactly its stop condition.

## Trials on the same 1 500 units (800 easy, 700 hard), with audit.check_palo
| method | easy: none / faulty | hard: none / faulty | by eye |
|---|---|---|---|
| **trace** (palos.py) | 0 / 4 | 132 / 6 | wins: its `none` are broken prints |
| lag (Sonnet) | 13 / 2 | 99 / 9 | the 33 extra hard boxes are palos cut in mid-air at a white break |
| morph (Sonnet) | 6 / 1 | 94 / 3 | same; its box fit is tuned with audit.palo_rows |
| pathmap (Sonnet) | 2 / 2 | 63 / 8 | same; 37 boxes miss the farthest head; the map does not tell a neighbour's stem (0.8) from the own one |

Where trace had nothing and two others agreed (12 units with no bar): 7 taken back (a text or sign above the tip had been read as "the palo goes on"), 5 broken. Where the
boxes differed (12): trace right 12 of 12, looked at.

## How palos.py works
- Ink: lenient (paper - 12 % of the span, the level of audit.py) for "is there ink"; strict (Otsu) for the width. Staff lines kept.
- From every column at the head's right edge (up) / left edge (dn), both for a chord: follow the ink; thin row (12 px or less) moves the centre (0.4 px a row at most),
  wide row only needs ink at the centre, a white row ends it.
- Tip: member of a grupo = outer edge of the last thick bar before another unit's head (no bar = rejected `no-beam`); no grupo = before another grupo's bar; a line or slur at the tip is cut off.
- Rejected, never bridged: `broken` (goes on past a white break), `broken-in-chord`, `broken-at-head`, `no-ink` (white beside the head), `no-flag`, `off-centre`, `too-short`.
- White slivers of 3 rows at most between head and palo, or palo and bar, are outside the box (the box ends at the ink).
- match.py: `Ctx._solve_palos` (one palo for a chord of the two hands; two units of one hand on one palo = `stem-shared`). tiles.py: the box is copied; a palo of another element cut by the tile's
  edge is now in the tile when its head is (that was most of H1); `head-off-its-palo` drops a sample whose head and palo do not touch.

## Weak
- Broken prints are lost (Liszt rhapsodies p0114 alone: 26 grupos), so fusas lose 20 %.
- Dithered low-resolution scans (rachmaninoff piano_concerto_no3): box up to 2 px off.
- The gancho box (flag) is short: it holds the start of the flag only (old rule, not changed).
- The live `match/units` are still of the old code: run match.py (dev and train) before tiles.py.
