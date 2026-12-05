# cursor-agent vision test, GPT-6.2 Sol Low (Phase 4, mixed reader)

Date 2026-12-05. Model `gpt-6.2-sol-low` (cursor-agent 2026.12.04). Files: `/mnt/ssd2/aimpromptu/ocr/runs/phase4/mixed/vision-check/` (`mk.sh` runner, `*.cli.json` answers, `*.cli.log` stream-json logs, `*.full.ann` full annotation, `sdk/run.mjs` SDK script).

## Verdict

- CLI: **GPT-6.2 Sol Low sees the pixels.** 9 of 9 pitches right in the first 3 upper columns of 3 val crops (DeepSeek and Grok in Phase 3: 0 of 4). Clefs, key and beamed group also right; it answers "none" for clef/key when not drawn.
- The log is like Phase 3 (the read tool returns only a `dataBlobId`), so the log alone does NOT prove anything either way; the right pitches do.
- SDK (`@cursor/sdk` 1.5.5, installed only in `vision-check/sdk/`): exists and takes images as attachments (`agent.send({text, images:[{data: <base64>, mimeType:"image/png"}]})`, or `{url}`), but it needs `CURSOR_API_KEY`. None is set in this environment; the one call failed with "Invalid User API Key" (no model answer). Not tested with a real key.

## Command that works (CLI)

```
cd <scratch>; timeout 420 cursor-agent -p --force --trust --output-format stream-json \
  --model gpt-6.2-sol-low --workspace <scratch> "<prompt with the png path, fields, output file; says: do not run shell or Python>" < /dev/null > run.log 2>&1
```
The image is a path in the prompt; the agent opens it with its read tool and writes the answer file (see `mk.sh`). `< /dev/null` required (Phase 3).

## Scores (3 val crops; truth from the .ann)

| crop | clefs / key | upper pitches, first 3 columns | beamed group | rest | barlines |
|---|---|---|---|---|---|
| beethoven__piano-compositions-i__p0100__l5__c2 | none/none/none (right, not drawn) | [A4 A5] [E5 A5 C6] [E6]: 3/3 | yes | no | 2 |
| beethoven__piano_compositions_ii__p0189__l6__c1 | treble/bass/1# (right) | D5 E5 D5: 3/3 | yes | no | 1 |
| brahms__works_2__p0139__l2__c2 | none/none/none | [C5 F5] [G4] [C5 E5]: 3/3 | yes | no | 2 |

The pitches of the truth come from the `.ann`; the barline count was not checked against the image by me (the `.ann` ends with one `bar`). On crop 1 it said it inferred pitches with a treble clef because none was drawn (right, the ctx is treble).

## Full annotation (step 4, crop p0189 l6 c1)

Given: the ctx line and a 16-line summary of the format (`format-summary.txt`). Result: `gold.py diff` says **agree** (clefs, key, 5 columns, beams, bar all equal; the beam ids differ but the partition is the same).

## Time, tokens, pool

| call | time (s) | input / output / cache read / cache write tokens |
|---|---|---|
| crop p0100 fields | 15 | 9 / 478 / 29970 / 15647 |
| crop p0189 fields | 12 | 9 / 332 / 29943 / 15501 |
| crop brahms fields | 12 | 9 / 352 / 30004 / 15580 |
| p0189 full annotation | 18 | 21 / 462 / 94678 / 16659 |
| SDK, no key | 16 | failed (no tokens) |

Cost in money: not shown by the CLI. Usage pool ("Cursor models" or "Other models"): unknown, no output or doc seen says it. Calls used: 5 of 10.

## Measured and assumed

- Measured: all numbers above; the full annotation agrees with the truth on one easy crop (5 columns).
- Assumed: that right pitches on 3 crops mean pixels (a description failed always in Phase 3). Not tested: harder crops (ledger lines, chords of seconds, many columns), the SDK with a key, the barline count against the image.
