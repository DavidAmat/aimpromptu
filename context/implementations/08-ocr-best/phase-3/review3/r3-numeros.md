# Review round 3, group `r3-numeros`: a number over notes that are not one grupo (2026-12-04)

Subagent Opus 5.5. Work files: `/mnt/ssd2/aimpromptu/ocr/runs/phase3/review3/r3-numeros/` (`before/<crop>.ann` = the accepted truth
before the change, `<crop>.ann` = the fixed truth, `<crop>.pair.png` = crop above, drawing below, `<crop>.ba.png` = drawing before
above, after below, `z_*.png` = zooms). Edited in git: `aitu-backend/ocr/lab/gold.py` (warning `number-mixed`) and
`aitu-backend/ocr/tests/test_prompts_review2.py` (test `test_check_number_mixed`). No `lab.samples accept` or `reject` was run; no
engine, prompt or format file was edited.

The user's rule (round 3): a number ("3", "4", ... X, with or without a bracket) over notes that are not all one grupo of líneas
gruesas (figures that differ: two corcheas, a blanca con puntillo, a corchea with a gancho) is not a grupo: no `t` tag, no number, no
bracket; the notes are written as independent notes.

## 1. Per crop

| Crop | Reviewed | What was wrong (truth) | Change | State |
|---|---|---|---|---|
| `schumman__piano_works_4__p0131__l1__c1` | yes, "mal" | `t1=4` and `t2=4` on a beamed pair of corcheas plus a corchea with a gancho (bracket "4" in the print; the blanca con puntillo G5 of the other voice and a silencio stand under the same bracket) | both tags removed (6 units); notes unchanged | fixed |
| `rachmaninoff__preludes__p0014__l5__c1` | no | bracket "6" over a negra chord and a beamed pair of semicorcheas, three times (`t1`, `t2` U, `t4` L): the open point of round 2 | `t1`, `t2`, `t4` removed; `t3=3` (L, three semicorcheas of one grupo under a "3") kept | fixed |
| `rachmaninoff__sonatas__p0015__l3__c3` | no | first bracket "6" over a negra chord (E3,G3) and a grupo of 4 corcheas (`t1`) | `t1` removed; `t2`, `t3` kept (bracket "6" over a silencio and one grupo of 4 corcheas: the written notes are one grupo of one figure; their `number-count` warning, 4 vs 6, is explained by the silencio) | fixed |
| `rachmaninoff__piano_concerto_no3__p0020__l7__c3` | no | L `t1=3`: a corchea chord with a gancho plus a beamed pair (the italic "3" stands over the pair) | `t1` removed; the U and L tresillos of one grupo each (`t2`, `t3`, `t4`) kept | fixed |
| `rachmaninoff__variation_theme_paganini__p0001__l3__c2` | no | L `t2=3`: bracket "3" over a beamed pair and a corchea with a gancho (G4 on ledger lines) | `t2` removed; `t1=3` (L, three corcheas of one grupo with a "3") kept | fixed |

All 5 fixed truths print `ok` with `lab.gold check`, except the two `number-count` warnings of the sonata explained above (they were
there before). Each was drawn (`--pair` and before/after) and looked at zoomed in: Schumann, upper pentagrama, shows the beamed pair, the
lone corchea with its gancho, the blanca con puntillo and the negra con puntillo, with no "4" and no bracket; the four Rachmaninoff
drawings are the same as before except that the removed numbers and brackets are gone (the kept "3" and "6" are still drawn). The
drawing now prints `time-conflict` warnings where a tuplet was dropped (the notes no longer fill the beat); they are expected and
harmless (the same as `rachmaninoff__variation_theme_paganini__p0001__l4__c2` of round 2).

**Accept** (no ctx change, no `--fix-ctx`), from `aitu-backend`:

```text
T=PYTHONPATH=ocr:src CUDA_VISIBLE_DEVICES= taskset -c 16-31 .venv/bin/python
W=/mnt/ssd2/aimpromptu/ocr/runs/phase3/review3/r3-numeros
$T -m lab.samples accept schumman__piano_works_4__p0131__l1__c1 $W/schumman__piano_works_4__p0131__l1__c1.ann --gt "user review 3 + opus fix"
$T -m lab.samples accept rachmaninoff__preludes__p0014__l5__c1 $W/rachmaninoff__preludes__p0014__l5__c1.ann --gt "user review 3 rule + opus fix (number over notes that are not one grupo)"
$T -m lab.samples accept rachmaninoff__sonatas__p0015__l3__c3 $W/rachmaninoff__sonatas__p0015__l3__c3.ann --gt "user review 3 rule + opus fix (number over notes that are not one grupo)"
$T -m lab.samples accept rachmaninoff__piano_concerto_no3__p0020__l7__c3 $W/rachmaninoff__piano_concerto_no3__p0020__l7__c3.ann --gt "user review 3 rule + opus fix (number over notes that are not one grupo)"
$T -m lab.samples accept rachmaninoff__variation_theme_paganini__p0001__l3__c2 $W/rachmaninoff__variation_theme_paganini__p0001__l3__c2.ann --gt "user review 3 rule + opus fix (number over notes that are not one grupo)"
```

**Reject** one sample (no grupo with a number other than 3 is left in the crop):

```text
$T -m lab.samples reject rachmaninoff__preludes__p0014__l5__c1#grupo-de-x-con-numero --why "the bracket 6 stands over a negra and a beamed pair: not a grupo (user rule, review 3)"
```

**Keep** `schumman__piano_works_4__p0131__l1__c1#numero-con-corchete`: it is the crop's only sample (a reject would delete the `.ann`),
and the ontology defines this subsection as "a printed number with a bracket, over notes that are not one grupo": the crop still shows
exactly that, and the truth now gives the right answer (no `t` tag). Also kept: the sonata's `#numero-con-corchete` (t2, t3), the
concerto's and the Paganini crop's `#tresillo-con-numero` (a "3" over one grupo is left in each).

## 2. Cause

1. **The ontology asks for it.** `tresillos/numero-con-corchete` is defined as "a printed number with a bracket, over notes that are not
   one grupo". The pattern finder proposed these crops for that subsection and the transcriber, told to write the number it was shown,
   wrote a `t` tag on every note under the bracket (Schumann's sample text: "a printed 4 with a bracket under two pairs of corcheas and a
   rest between").
2. **The old prompt said "or the units under its bracket"**; round 2 changed it to "only on notes joined by líneas gruesas", but the
   truths were written before, and the round-2 batch (`numeros/fix_nobeam.py`) removed only tags whose units **all** lack a `b` tag:
   "crops with a mixed tag are not touched" (round-2 report, section 5.3). These 5 crops are exactly the mixed ones.
3. **The tag looks complete.** A grupo of 2 plus a lone corchea gives 3 units under a "3" (or 4 under a "4" counting the silencio), so
   the count check of round 2 does not fire, and `number-no-grupo` fired on the lone note only, a warning the readers took for a detail.

## 3. Prompt rule (for `transcriber.md`, section "### Printed numbers")

Replace the old sentence

> a number or bracket over negras, blancas or corcheas with a gancho gets no `t` tag, nor do three notes in the time of two with no number.

with

> a number or bracket over notes that are not all one grupo (negras, blancas, a corchea with a gancho, or a grupo plus such notes)
> gets no `t` tag: write them as independent notes. Nor do three notes in the time of two with no number.

(+12 words.) Also proposed, not edited:

- `08-annotation-format.md` section 6: the same sentence after "only on notes joined by líneas gruesas".
- `dataset/ontology.yaml` and `lab/prompts/ontology-compact.txt`, `tresillos/numero-con-corchete`: add "(written with no `t` tag: the
  notes are independent)".
- `lab/prompts/README.md` (the sentence on the `gold.py check` warnings): add "`number-mixed` (a `t` tag on a grupo plus notes outside
  it, or on grupos of different figures: write no `t` tag)".

## 4. Validator change (done)

`ocr/lab/gold.py`, `lab_warnings`: new warning **`number-mixed`**, one per tag, when a `t<id>` is on units with a `b` tag **and** units
without one (a grupo plus independent notes), or on more than one grupo whose figures (with puntillos) differ. In that case
`number-no-grupo` is not given for the same tag (it stays for tags whose units all lack a `b`). Not flagged, because they are real
grupos: figures that differ inside one grupo (8. 16 8 under a "3"), and one number over several grupos of one figure (a bracket "3"
over three grupos of semifusas). Test: `ocr/tests/test_prompts_review2.py::test_check_number_mixed` (Schumann's case, a negra plus a
beamed pair, two grupos of different figures, and the three non-cases).

OCR tests: `PYTHONPATH=ocr:src CUDA_VISIBLE_DEVICES= taskset -c 16-31 .venv/bin/python -m pytest -q ocr/tests`: **683 passed, 72
skipped**.

## 5. Detector and count

Script: `/mnt/ssd2/aimpromptu/ocr/runs/phase3/review3/r3-numeros/detect_mixed.py` (run from `aitu-backend` with
`PYTHONPATH=ocr:src`). It lists every `t` tag of the accepted truths whose units are not one grupo of one figure: `fig` (figure or
puntillo differ), `nobeam` (some units with a `b`, some without), `grupos` (more than one grupo).

| | All crops | Not reviewed by the user |
|---|---|---|
| tags flagged (any flag) | 21 tags, 12 crops | 8 crops |
| the user's rule (`nobeam`, or `fig` across grupos) = `gold check` `number-mixed` | 8 tags, 5 crops | 4 crops |
| after the 5 fixes | 0 | 0 |

Each of the 12 crops was looked at in the print (zoom where needed). Hits left, and why:

| Crop | Reviewed | Tag | Why it stays |
|---|---|---|---|
| `chopin__archive__piano_concerto_2-pdf__p0026__l3__c3` | no | `t1=21`, `t2=21` | one beamed run of 20 semicorcheas and a final fusa under "21": one grupo |
| `debussy__full_works__p0114__l4__c3` | yes, "bien" | `t2=3` | L corchea, semicorchea, corchea of one grupo under "3" |
| `liszt__rhapsodies__p0078__l2__c1` | yes, "bien" | `t1=6` | one grupo (8, 16, 4 × 32). Side note: the printed digit looks like a "5" at zoom (`z_liszt.png`), the tag says 6; not changed (reviewed "bien", not this rule) |
| `rachmaninoff__preludes__p0098__l4__c2` | no | `t1` to `t4` = 3 | dotted tresillos (8. 16 8), each one grupo |
| `rachmaninoff__preludes__p0094__l2__c1-2` | no | `t3`, `t4`, `t7` = 4 | ossia: "4" over the upper voice's corchea con puntillo and semicorchea of one grupo (the lower voice has the 4 semicorcheas) |
| `debussy__full_works__p0117__l5__c1` | no | `t1=6` | a silencio and 5 semicorcheas split into 2 grupos (2 down, 3 up) under one "6": all one figure |
| `debussy__full_works__p0415__l4__c2` | yes, "mal" (other group) | `t1=3` | bracket "3" over three whole grupos of semifusas: one figure |

Open point for the user (not changed): in the sonata the brackets "6" over a silencio negra and a grupo of 4 corcheas stay as `t` tags
(the written notes are one grupo of one figure; silencios are not written). If the user counts the silencio as a different figure, drop
`t2` and `t3` of `rachmaninoff__sonatas__p0015__l3__c3` too.
