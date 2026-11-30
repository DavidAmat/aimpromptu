# cursor-agent vision test (Phase 3, task 3.2)

Date 2026-11-30. Models: `deepseek-v41-flash-1017-high`, `grok-4.7-high-fast`. Raw logs and answers: `/mnt/ssd2/aimpromptu/ocr/runs/phase3/cursor-vision/` (`mk.sh` is the runner, `*.json` the answers, `*.log` the stream-json logs).

## Verdict

- DeepSeek V4.1 Flash High: **reads images: unreliable (in practice no)**.
- Grok 4.7 High Fast: **reads images: unreliable (in practice no)**.

Neither model receives pixels. Their own reasoning says it: "The Read tool returned the image description" / "I can't see it, only a description". The `Read` tool of cursor-agent opens a PNG and the model gets a text description made by something else (the log shows only `dataBlobId`, no text). The description reproduces big things (2 staves, beams, a rest, 1 sharp when a clef is visible) and fails on the details we need: the pitches are always wrong, the barline count is wrong, and clefs and key were invented (Grok on crop 01 wrote "treble clef with three flats"; the crop has no clef, no key signature, and the flats are accidentals). On the two crops that were answered, pitches were 0 of 3 columns right. The models are also very slow and loop when asked to read pitches (see times).

## Command that works

```
cd <scratch>; timeout 420 cursor-agent -p --force --trust --output-format stream-json \
  --model <model-id> --workspace <scratch> --add-dir /mnt/ssd2/aimpromptu/ocr/crops/phase2-examples \
  "<prompt: path of the png, the JSON fields, the output file path>" < /dev/null > run.log 2>&1
```

- The image is given as a path in the prompt; the agent opens it with its read tool (no attach flag exists). `--force` lets it write the answer file; `--trust` skips the workspace question; `--workspace` / `--add-dir` keep it inside the scratch folder and the crops folder.
- **`< /dev/null` is required**: the first call (plain text output, no stdin redirect) hung more than 10 minutes with no output at all and had to be killed (no answer, counted as a call). With stdin closed the same call runs.
- `--output-format stream-json` shows what the model really does (tool calls and thinking); plain text prints only at the end.
- Without "do not run shell or Python" in the prompt, DeepSeek abandoned the description and tried to measure the pixels with Python (call 2, 420 s, no answer). With that sentence added it answered in 13 to 15 s.

## Fields (7) and truth

`clef_upper`, `clef_lower`, `key_signature`, `barlines`, `first_3_upper_columns`, `lower_has_beamed_group`, `rest_visible`.

The truth comes from the `.ann` and from looking at each crop (Read tool, my own vision):

| crop | clef U / L | key | barlines | first 3 upper columns | lower beamed group | rest |
|---|---|---|---|---|---|---|
| 01 | none / none (crop starts mid-system; the `.ann` header says treble/bass, 2b, but it is not drawn) | none (the flats are accidentals) | 2 | [D5 B5 D6] [B4 G5 B5] [G5 B5 G6] | yes | no |
| 02 | treble / bass | 1# | 1 | [D4] [C4] [C5] | yes | no |
| 10 | none / none (not drawn) | none | 1 | [G4 E5] [B4] [B5] | yes | yes |

On 01 and 10 the right answer for clef and key is "none"; I asked for "none" when not drawn, so an invented clef/key counts as wrong.

## Scores (right fields of 7)

| model | crop 01 | crop 02 | crop 10 |
|---|---|---|---|
| DeepSeek V4.1 Flash High | 0 (no answer: call 1 hung, call 2 timed out at 420 s doing pixel analysis) | 5/7 (clefs, key, group, rest right; barlines 2 vs 1; pitches F4/G4/A4 vs D4/C4/C5) | 5/7 (clefs none, key none, group, rest right; barlines 2 vs 1; pitches A4,F5 / G6 / F5 vs G4,E5 / B4 / B5) |
| Grok 4.7 High Fast | 0 (timeout at 420 s, no file; its reasoning invented "treble clef, three flats", 3 measures, A5/C5 chords) | 5/7 (clefs, key, group, rest right; barlines 0 vs 1; pitches G4B4 / D5 / G4 vs D4 / C4 / C5) | 0 (timeout at 420 s, no file; it was still debating the barline count) |

The 5/7 are the easy, generic fields (a treble/bass pair with 1# on crop 02 is also what a model would say without any image; DeepSeek's "none" on crop 10 shows the description did carry the missing clef). Every field that needs real reading (pitches, barline count) was wrong in all 4 answered runs.

## Time per call

- DeepSeek: 13 s and 15 s when it answered with the no-shell sentence; 420 s timeout (no answer) with pixel analysis; first call hung more than 10 minutes.
- Grok: 420 s timeout on 01 and 10; crop 02 wrote its file just before the 420 s limit (the log of the exit line says 124 = timeout, the answer file exists). Grok thinks in long loops (40 000 characters of reasoning on crop 01).

## Calls used

DeepSeek 4 of 4 (1 hung, 1 timeout, 2 answers). Grok 3 of 4 (1 answer, 2 timeouts). Usage points were not read from any dashboard (not measured).

## What was measured and what was assumed

- Measured: the commands, times, answers and scores above; the logs show a read tool call that returns only a blob id, and the models' own thinking says they got a description.
- Assumed: that the description comes from a separate vision model in the cursor-agent read tool (inferred from the models' statements; not verified). Not tested: other prompts, crops with a clef (only crop 02 has one), or Grok with a bigger time limit. With 3 crops per model this is a small sample, but a 0 of 4 on pitches and barlines is enough to say they cannot be the ground-truth writers for note-level crops.
