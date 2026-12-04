export const meta = {
  name: 'phase3-produce',
  description: 'Phase 3 production: Sonnet high + Opus high readings, Haiku diff, Opus judge on disagreement, Opus render-and-compare check, Opus fixer',
  phases: [{ title: 'Read' }, { title: 'Agree' }, { title: 'Judge' }, { title: 'Check' }, { title: 'Fix' }],
}
// args: { B: batch folder, n: number of crops, images: images folder }
// $B/todo.txt line k (1-based k+1) = JSON {cid, ctx, first, subs: [section/slug...]}
const B = args.B
const IMG = args.images
const DECIDE = 'Decide chords and columns by the structural tests of transcriber.md, not by the number of heads or by the `lines` numbers: heads on one side of a stem are never a second apart (a segunda puts one head on the other side), every puntillo has its head, the five staff lines are the long ones across the crop, the clef in force comes from LINEA. Where both readings agree (or the truth is in doubt), change the text only when a zoom at scale 6 to 8 shows the error beyond doubt, and write in hard what you saw; never change a sign without naming the stroke that decides it (the descending right stroke of a becuadro, the round belly of a bemol). A short línea gruesa is never a head; a silencio or an alteración is never a nota de adorno; a digit by one head is fingering, never a t tag; a number over notes that are not one grupo (unlike figures, or a grupo plus other notes) gets no t tag; an octava needs its dashed line.'
const PROMPTS = '/home/david/Documents/projects/music/aimpromptu/aitu-backend/ocr/lab/prompts'
const T = `cd /home/david/Documents/projects/music/aimpromptu/aitu-backend && AITU_SEGMENTS_DIR=${B}/segments PYTHONPATH=ocr:src CUDA_VISIBLE_DEVICES= taskset -c 16-31 .venv/bin/python`
const LINE = k => `line ${k + 1} of ${B}/todo.txt (read only that line, for example: sed -n '${k + 1}p' ${B}/todo.txt; JSON with cid = crop id C, ctx, first, subs)`
const AGREE_SCHEMA = { type: 'object', properties: { cid: { type: 'string' }, agree: { type: 'boolean' }, both_exist: { type: 'boolean' } }, required: ['cid', 'agree', 'both_exist'] }
const JUDGE_SCHEMA = { type: 'object', properties: { differences: { type: 'integer' }, went_sonnet: { type: 'integer' }, went_opus: { type: 'integer' }, went_neither: { type: 'integer' }, ctx_ok: { type: 'boolean' }, valid: { type: 'boolean' }, hard: { type: 'string' } }, required: ['differences', 'went_sonnet', 'went_opus', 'went_neither', 'ctx_ok', 'valid', 'hard'] }
const CHECK_SCHEMA = { type: 'object', properties: {
  cid: { type: 'string' }, drawn: { type: 'boolean' }, verdict: { type: 'string', enum: ['same', 'different'] },
  differences: { type: 'array', items: { type: 'string' } },
  subsections: { type: 'array', items: { type: 'object', properties: { sub: { type: 'string' }, visible: { type: 'string', enum: ['yes', 'no'] } }, required: ['sub', 'visible'] } },
}, required: ['cid', 'drawn', 'verdict', 'differences', 'subsections'] }
const FIX_SCHEMA = { type: 'object', properties: { real: { type: 'integer' }, not_real: { type: 'integer' }, changed: { type: 'boolean' }, valid: { type: 'boolean' }, summary: { type: 'string' } }, required: ['real', 'not_real', 'changed', 'valid', 'summary'] }

function readPrompt(k, label) {
  return `You are a transcriber of the OCR dataset. Read ${PROMPTS}/transcriber.md and follow its procedure exactly (the zoom step is required).
Your crop is given in ${LINE(k)}. With C = its cid:
CROP: ${IMG}/C.png
CONTEXT: ${IMG}/C.ctx.png
LINEA: ${IMG}/C.linea.png
CTX: the ctx of that line. KEY HINT: the key_hint of that line (none when missing). FIRST: the first of that line.
OUT: ${B}/read/${label}/C.ann
WORK: ${B}/work/${label}/C
Command prefix for every tool command of the prompt: ${T}
Do not read other files. Your final answer is only the path of OUT.`
}
function agreePrompt(k) {
  return `Run fixed steps and report. Your crop: ${LINE(k)}. With C = its cid:
1. If both ${B}/read/sonnet-high/C.ann and ${B}/read/opus-high/C.ann exist, run: ${T} ocr/lab/gold.py diff ${B}/read/opus-high/C.ann ${B}/read/sonnet-high/C.ann
2. agree = true only if that command printed exactly "agree".
3. If agree: mkdir -p ${B}/truth && cp ${B}/read/opus-high/C.ann ${B}/truth/C.ann
Return cid, agree, both_exist. Do nothing else.`
}
function judgePrompt(k) {
  return `You decide the ground truth of one crop of a piano score for a dataset. Read ${PROMPTS}/transcriber.md first: format rules and zoom tools (command prefix: ${T}).
Your crop: ${LINE(k)}. With C = its cid: CROP ${IMG}/C.png, CONTEXT strip ${IMG}/C.ctx.png, LINEA ${IMG}/C.linea.png.
Two independent readings: S = ${B}/read/sonnet-high/C.ann and O = ${B}/read/opus-high/C.ann (one may be missing or invalid: then read that side yourself).
1. Run: ${T} ocr/lab/gold.py diff O S (each difference in words).
2. Decide EVERY difference from the print, zoomed at scale 6 to 8, never by trusting either reading; neither is the better one by default. ${DECIDE}
3. Also check the risky items where they agree: heads on ledger lines (count the lines), heads of chords with two stems (zoom 8x), small heads (sm / gr against the normal heads of the LINEA image), líneas gruesas counts left and right of every stem, puntillos against picado dots, ~ ties into the first heads.
4. Check the ctx line: the clefs against LINEA, the armadura counted sign by sign in both pentagramas (KEY HINT: the key_hint of that line, when present).
5. Write the final annotation to ${B}/truth/C.ann (mkdir -p ${B}/truth), validate with ${T} ocr/lab/gold.py check ${B}/truth/C.ann and fix every error.
Return the counts (differences, decided for S, for O, for neither), ctx_ok, valid, and hard = one line on the hardest point.`
}
function checkPrompt(k) {
  return `You are a checker of printed piano music for a dataset. Your crop: ${LINE(k)}. With C = its cid:
First draw the transcription under the crop: ${T} -m aitu_ocr.drawing ${B}/truth/C.ann --pair ${IMG}/C.png ${B}/pairs/C.pair.png  (mkdir -p ${B}/pairs first). If it fails, return drawn=false, verdict "different" and the error as the difference.
The image ${B}/pairs/C.pair.png has at the TOP the crop of a printed score and at the BOTTOM the drawing of its transcription. The línea, for context: ${IMG}/C.linea.png.
Task 1: compare the two note for note and list every real difference.
How the drawing differs from the print ON PURPOSE (never report these):
- No silencios (a "rest" line, a vertical line of silencios with no head, is only blank space: report a missing one), ligaduras, dynamics, accents, picado dots, fingering, text, pedal, arpegio signs. Spacing, beam slopes and line breaks differ.
- Alteraciones follow another rule: the drawing prints the sign of every note outside the armadura every time and leaves out signs the armadura gives, so the COUNT of signs can differ. Report a sign only when the note would sound different.
- A hollow head on a beam group is drawn filled; a note with a beam and a flag is drawn with the beam only; a held note (a second plain stem on a head of a beam group) is drawn once, as a note of the group.
- The octava line may be drawn solid or dashed. Clefs and armadura at the left of the drawing come from the context of the crop.
- Small notes (notas de adorno, sm) are drawn at about three quarters of a normal head, with small stems. A sign that lasts from earlier in the compás may be printed again in the drawing. A clef printed before a bar line, with notes of that hand in the next compás, may be drawn after the bar line.
Compare pentagrama by pentagrama, column by column: every notehead (same line or space, count ledger lines; same vertical column with the other pentagrama), chord head counts, figures (hollow or filled, flags or beam lines, puntillos), beam groups (same notes joined, lines between each pair of stems, sub-group breaks, short lines and their side, stems up or down), small notes and notas de adorno, marks (bar lines and kind, clef changes, octava lines start and end, trinos, tresillo numbers). Enlarge before you decide: ${T} ocr/lab/gold.py zoom <image.png> <x0> <y0> <x1> <y1> --scale 3 --out ${B}/work/check/C-<n>.png (fractions of width and height), then read it. Report a difference only after you looked at it enlarged.
Task 2: for each subsection in subs (definitions in ${PROMPTS}/ontology-compact.txt), answer visible "yes" only if the TOP crop clearly shows that case, else "no".
Read only these images, your enlarged pieces, that line and the ontology file. One line per difference: pentagrama, where (compás, column or note from the left), what the crop shows, what the drawing shows.`
}
function fixPrompt(k, diffs) {
  return `You decide whether a ground truth annotation of one crop of a piano score must change. Read ${PROMPTS}/transcriber.md first (format rules and zoom tools; command prefix: ${T}).
Your crop: ${LINE(k)}. With C = its cid: Crop ${IMG}/C.png, context strip ${IMG}/C.ctx.png, línea ${IMG}/C.linea.png, ground truth ${B}/truth/C.ann, its drawing under the crop ${B}/pairs/C.pair.png.
A checker who compared the crop with the drawing reported:
${diffs.map(d => '- ' + d).join('\n')}
The drawing leaves out silencios (a "rest" line is only blank space), ligaduras, dynamics and fingering on purpose, prints signs by its own rule (the count of signs may differ), draws hollow heads on a grupo filled, and draws a held note of a grupo once. For each reported difference zoom on the crop (scale 6 to 8) and decide from the print whether it is real. ${DECIDE} When real, first copy the old file to ${B}/truth-before-check/C.ann (mkdir -p), then correct ${B}/truth/C.ann and validate: ${T} ocr/lab/gold.py check ${B}/truth/C.ann, fixing every error. If the drawing failed, find the cause in the annotation. Return how many were real and not real, whether you changed the file, whether it is valid, and a one-line summary.`
}
const ks = Array.from({ length: args.n }, (_, k) => k)
const out = await pipeline(ks, async k => {
  await parallel([
    () => agent(readPrompt(k, 'sonnet-high'), { label: `sonnet:${k}`, phase: 'Read', model: 'sonnet', effort: 'high' }),
    () => agent(readPrompt(k, 'opus-high'), { label: `opus:${k}`, phase: 'Read', model: 'opus', effort: 'high' }),
  ])
  const a = await agent(agreePrompt(k), { label: `agree:${k}`, phase: 'Agree', model: 'haiku', schema: AGREE_SCHEMA })
  let j = null
  if (!a || !a.agree) j = await agent(judgePrompt(k), { label: `judge:${k}`, phase: 'Judge', model: 'opus', effort: 'high', schema: JUDGE_SCHEMA })
  const c = await agent(checkPrompt(k), { label: `check:${k}`, phase: 'Check', model: 'opus', schema: CHECK_SCHEMA })
  let f = null
  if (c && c.verdict === 'different' && c.differences.length) f = await agent(fixPrompt(k, c.differences), { label: `fix:${k}`, phase: 'Fix', model: 'opus', effort: 'high', schema: FIX_SCHEMA })
  return { k, cid: c ? c.cid : (a ? a.cid : null), agree: a ? a.agree : null, judge: j, check: c, fix: f }
})
return out.filter(Boolean)
