# 08 Phase 3, review round 2: group `armaduras` (Opus 5.5)

Work folder: `/mnt/ssd2/aimpromptu/ocr/runs/phase3/review2/armaduras/` (old copies in `before/` and `bulk/before/`). Nothing was
accepted, nothing in the dataset folder was edited. Accept list: `accept.txt` (129 crops, every one with `--fix-ctx`), script `accept.sh`
(not run).

## 1. Per crop

All four segmenter keys of these líneas were right; all four truths were wrong. Only the ctx `key=` and the start `key` mark change: the
notes carry their printed signs and were checked against the print (no note changes).

| Crop | Print | Truth before | Now | State |
|---|---|---|---|---|
| `chopin__archive__polonaises__p0032__l2__c1-2` | 2# | `key=5#`, `key 5#` | `key=2#`, `key 2#`; the last chord now draws its printed G# (the user's complaint) | fixed, accept `--fix-ctx` |
| `chopin__archive__sonatas__p0052__l3__c1` | 6b | 5b | 6b | fixed, accept `--fix-ctx` |
| `chopin__archive__waltzes__p0073__l1__c1` | 4b | 3b | 4b, **applied on top of the `adorno-tamano` file** (its `sm` run of 13); the run's signs (D5 then nD5) only make sense in 4b | fixed, accept `--fix-ctx` (use this file, not the adorno-tamano one) |
| `debussy__full_works__p0255__l1__c6` | 0 (sharps belong to notes) | 4# | 0 (clefs `U=treble L=treble` right: clef change in compás 3) | fixed, accept `--fix-ctx` |
| extra: `chopin__archive__waltzes__p0073__l1__c6` | 4b | 3b | 4b | fixed, accept `--fix-ctx` |
| extra: `debussy__full_works__p0416__l3__c2` | 0, change to 6# printed at the start of the crop | `key=4#`, no mark | `key=0` + `key 6#` before the first column | fixed, accept `--fix-ctx` |

Drawings checked zoomed (`<crop>.pair.png`). Faults left for the render groups (they exist before and after this fix): the engine does not
carry an alteración through the compás (it draws the ♮ again on every F5 of the polonaise, every E of the sonata, the second G3 chord of
the waltz) and drops a printed courtesy sign that the armadura already gives (waltz `bE3`): the drawing shows the meaning, not the print.

## 2. Cause

- **Where every wrong key came from: the pattern finder (Sonnet).** It writes the línea `ctx` from the línea image at 13 px per staff
  space (`runs/phase3/{roundA,roundB}/finder/sonnet/<linea>.json`); for the 4 crops it wrote 5#, 5b, 3b, 4#. Over all wrong truths the
  finder key equals the truth key in 166 of 177 disagreements.
- **The transcribers copy it.** `transcriber.md` says "Copy it as line 2"; with `FIRST yes` they also copied it into the `key` mark
  instead of counting. Only 3 transcribers wrote the right mark (`key 4b`, `key 5#`) and still kept the wrong ctx; nothing flags that.
- **Nobody counts against an independent reading.** The segmenter stores `key` per línea since seg-3 (right on 122 of the 129 wrong
  truths), but `lab/prompts/README.md` still says it does not, so the key is neither given as a hint nor checked: `check_proposals.py`
  checks only the syntax of the ctx; the Sonnet check-and-fix and `lab.gold check` do not compare ctx and print.
- **The shape of the error:** sostenidos one too many (63 of the wrong truths: 5# for 4#, 6# for 5#, 7# for 6#), bemoles one too few
  (33: 3b for 4b, 5b for 6b); 8 with no armadura on one side (signs of the first notes, the text `342 b`, or a change printed later
  in the línea); 1 sharps for flats; the rest off by 2 or 3. Two contributing image faults: the context zone (yellow tint, and the `.ctx.png` strip given to the transcriber) is cut before
  the last signs of long armaduras (`schumman__piano_works_4__p0104__l5`: the zone holds 2 of 5 flats; `chopin__archive__preludes__p0041__l2`:
  the strip stops at the 4th flat); faint Augener Beethoven prints.
- **Changes in the middle of the línea (the user's second point):** the finder gave crops the armadura of a change printed after them
  (`rachmaninoff__nocturnes__p0006__l1__c2`: 2# from compás 3, crop is compás 2) or the new armadura to a crop whose first compás prints
  the change (`debussy__full_works__p0416__l3__c2`, `p0414__l3__c3`, `chopin__archive__minor_works__p0012__l3__c2-3`,
  `mozart__klavierstucke__p0128__l1__c4`: the ctx must be the old armadura, the change is a `key` mark inside the crop).
- **Why the user's review did not catch them:** 32 of the wrong truths are in crops the user reviewed and marked `bien`: a drawn armadura
  with one sign more or less is easy to miss when the notes look right.

## 3. Prompt rules (exact text)

**`transcriber.md`, section Input, replace the `CTX` bullet with:**

> - `CTX`: the context line (pentagramas top to bottom, the clef in force at the left edge of the crop, the armadura). Copy its clefs;
>   **check its `key=`**: zoom on the armadura at the start of each pentagrama (`CROP` when `FIRST` is yes, else `CONTEXT`; scale 3) and
>   count the sostenidos or bemoles one by one, in both pentagramas; the two counts must agree. Sostenidos come in the order F C G D A E B,
>   bemoles B E A D G C F, alternating high and low. A sign right before the first note, at its height, belongs to that note. When the last
>   sign touches the right edge of `CONTEXT`, read the rest in `LINEA`. When your count differs from `CTX`, write your count in line 2 and
>   add the comment `# key: CTX said 5#, counted 4#`. It already holds the clef changes made earlier in the línea, so it wins over
>   `CONTEXT` for the clefs; when it says `unknown`, write it from `CONTEXT` and `LINEA`.

**`transcriber.md`, section Marks, after the bullet "`FIRST` yes", add:**

> - **The `key` mark of a first compás equals the `key=` of line 2.** With no armadura printed: `key=0` and no `key` line.
> - **A change of armadura** is printed after a bar line (often a double one), in both pentagramas, often after becuadros that cancel the
>   old one; it holds to the end of the línea. Printed at the start of the crop (right of its left bar line): line 2 keeps the **old**
>   armadura and the first mark is `key <new>`. Printed after the crop's last bar line: it is not in this crop.

**`pattern_finder.md`, section The context line, after its first sentence, add:**

> Count the armadura one sign at a time on the start of both pentagramas: sostenidos F C G D A E B, bemoles B E A D G C F, alternating
> high and low; the counts of both hands must agree. A sign right before the first note, at its height, is that note's; a number or a
> letter is text. Signs that continue the pattern right of the yellow zone are still armadura (the zone can end too early). The brief gives
> the segmenter's count as `KEY HINT`; when yours differs, look again and say which and why in `note`.
> A change in the middle of the línea (new signs after a bar line, often after becuadros) holds to the end of the línea for both hands: a
> proposal whose first compás comes after the change gets its own `ctx` with the new armadura; a proposal whose first compás prints the
> change keeps the old armadura in its `ctx` (the transcriber writes the change as a mark).

## 4. Format or tool changes (for the orchestrator)

- `lab/prompts/README.md` and the finder brief: the segmenter stores `key` (seg-3 and later); give it as `KEY HINT` (finder) and in the
  transcriber brief.
- `check_proposals.py`: error when the línea ctx key differs from the segmenter's `key` of that línea, so the finder must recount (it
  catches 122 of the 129 wrong truths; it also fires on the 48 crops where the segmenter is wrong, which is the point of a recount).
- `lab.gold check`: a warning when a crop starting with `clef` marks has a `key` mark different from its ctx `key=` (or ctx `key≠0` and no
  mark): 5 of the wrong truths had that inconsistency.
- `images.py crop --context`: make the strip the context zone plus about 3 staff spaces, so a long armadura is never cut.
- Engine (render groups): carry an alteración through the compás; keep the printed courtesy signs.

## 5. Detector

- Script: `/mnt/ssd2/aimpromptu/ocr/runs/phase3/review2/armaduras/detect_keys.py` (no model, a second). For every crop with a truth it
  compares the ctx `key=` with the segmenter's `key` of its línea, updated by any armadura change found in the other truths of the same
  línea before the crop (a `key` mark not at the start of the línea); it also flags crops of one línea with different keys and no change
  between them, a first-compás `key` mark different from the ctx, and segmenter lines with no key. Output:
  `/mnt/ssd2/aimpromptu/ocr/runs/phase3/review2/armaduras/suspects.csv` (crop, truth key, segmenter key, expected key, finder key, kind,
  reviewed, verdict).
- **Counts.** 1 425 crops with a truth (1 184 not reviewed). Suspects 182 (141 not reviewed), of which 177 with the ctx key different from
  the expected one (138 not reviewed).
- **Measured error rate: all 182 suspects checked at zoom** (verdicts in `verdicts.csv` and in the CSV): **129 truths wrong** (97 not
  reviewed, 32 reviewed and marked `bien` by the user), 53 right (the segmenter wrong: faint prints, flats read as sharps, becuadros of a
  new section). So 73 % of the disagreements are truth errors, and **9.1 % of all truths have a wrong armadura** (8.2 % of the not
  reviewed). Segmenter and truth both wrong: 7. Crops where truth and segmenter agree: 8 random ones with 4 to 6 signs checked, all right.
- **Fixed truths for all 129** (only ctx `key=` and the start `key` mark; a `key` mark at the start of a crop that does not start the
  línea is a change and is kept): 6 by hand in the folder, 123 by `bulk_fix.py` in `bulk/` (all pass `lab.gold check`; the 3 warnings
  left are old and not about keys). 3 of them are applied on top of another group's file: `chopin__archive__mazurkas__p0009__l3__c4`
  (adorno-tamano), `chopin__archive__nocturnes__p0035__l4__c1` (acordes), `schumman__piano_works_2__p0030__l1__c4` (notas-duplicadas),
  plus the waltz c1 above: accept the armaduras file **after** (or instead of) the other group's, and if that group changes its file
  again, redo only the ctx and `key` lines.
- **A cheap, reliable way to read the armadura of a línea:** the segmenter's `key` (it counts the signs at the start of both hands) as
  the first reading, the finder's or transcriber's count as the second; when they agree, accept (8 of 8 right); when they differ,
  one zoomed recount of the start of the upper pentagrama (and the lower one when unsure): `montage3.py out.png 0.5 1.8 <crops...>` puts
  12 context strips at scale 1.8 in one image of about 1 500 tokens; 13 such images and 12 closer zooms checked all 182 suspects. The
  recount must name the signs in order (F C G D A ..., B E A D ...) and check that both pentagramas agree.
