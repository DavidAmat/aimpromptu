export const meta = {
  name: 'phase3-finish',
  description: 'Phase 3: judge the crops whose two readings differ, render-and-compare check every crop, fix flagged ones (worker pool, few Opus at once)',
  phases: [{ title: 'Judge' }, { title: 'Check' }, { title: 'Fix' }],
}
// args: { B, images, ra, rb, judge: [k...], check: [k...], agreedChecker: 'sonnet'|'opus', judgedChecker: 'opus', pool: 6 }
// $B/todo.txt line k+1 = JSON {cid, ctx, first, subs}. Readings in $B/read/<ra|rb>/C.ann. Truth in $B/truth/C.ann.
const B = args.B, IMG = args.images, RA = args.ra, RB = args.rb
const DECIDE = 'Decide chords and columns by the structural tests of transcriber.md, not by the number of heads or by the `lines` numbers: heads on one side of a stem are never a second apart (a segunda puts one head on the other side), every puntillo has its head, the five staff lines are the long ones across the crop, the clef in force comes from LINEA. Where both readings agree (or the truth is in doubt), change the text only when a zoom at scale 6 to 8 shows the error beyond doubt, and write in hard what you saw; never change a sign without naming the stroke that decides it (the descending right stroke of a becuadro, the round belly of a bemol). A short línea gruesa is never a head; a silencio or an alteración is never a nota de adorno; a digit by one head is fingering, never a t tag; a number over notes that are not one grupo (unlike figures, or a grupo plus other notes) gets no t tag; an octava needs its dashed line.'
const PROMPTS = '/home/david/Documents/projects/music/aimpromptu/aitu-backend/ocr/lab/prompts'
const T = `cd /home/david/Documents/projects/music/aimpromptu/aitu-backend && AITU_SEGMENTS_DIR=${B}/segments PYTHONPATH=ocr:src CUDA_VISIBLE_DEVICES= taskset -c 16-31 .venv/bin/python`
const LINE = k => `line ${k + 1} of ${B}/todo.txt (read only that line, for example: sed -n '${k + 1}p' ${B}/todo.txt; JSON with cid = crop id C, ctx, first, subs)`
const JUDGE_SCHEMA = { type: 'object', properties: { differences: { type: 'integer' }, went_a: { type: 'integer' }, went_b: { type: 'integer' }, went_neither: { type: 'integer' }, ctx_ok: { type: 'boolean' }, valid: { type: 'boolean' }, hard: { type: 'string' } }, required: ['differences', 'went_a', 'went_b', 'went_neither', 'ctx_ok', 'valid', 'hard'] }
const CHECK_SCHEMA = { type: 'object', properties: {
  cid: { type: 'string' }, drawn: { type: 'boolean' }, verdict: { type: 'string', enum: ['same', 'different'] },
  differences: { type: 'array', items: { type: 'string' } },
  subsections: { type: 'array', items: { type: 'object', properties: { sub: { type: 'string' }, visible: { type: 'string', enum: ['yes', 'no'] } }, required: ['sub', 'visible'] } },
}, required: ['cid', 'drawn', 'verdict', 'differences', 'subsections'] }
const FIX_SCHEMA = { type: 'object', properties: { real: { type: 'integer' }, not_real: { type: 'integer' }, changed: { type: 'boolean' }, valid: { type: 'boolean' }, summary: { type: 'string' } }, required: ['real', 'not_real', 'changed', 'valid', 'summary'] }

function judgePrompt(k) {
  return `You decide the ground truth of one crop of a piano score for a dataset. Read ${PROMPTS}/transcriber.md first: format rules and zoom tools (command prefix: ${T}).
Your crop: ${LINE(k)}. With C = its cid: CROP ${IMG}/C.png, CONTEXT strip ${IMG}/C.ctx.png, LINEA ${IMG}/C.linea.png.
Two independent readings: A = ${B}/read/${RA}/C.ann and B = ${B}/read/${RB}/C.ann (one may be missing or invalid: then read that side yourself).
1. Run: ${T} ocr/lab/gold.py diff A B (each difference in words).
2. Decide EVERY difference from the print, zoomed at scale 6 to 8, never by trusting either reading; neither is the better one by default. ${DECIDE}
3. Also check the risky items where they agree: heads on ledger lines (count the lines), heads of chords with two stems (zoom 8x), small heads (sm / gr against the normal heads of the LINEA image), líneas gruesas counts left and right of every stem, puntillos against picado dots, ~ ties into the first heads, every sign given to the head at the height of its centre.
4. Check the ctx line: the clefs against LINEA, the armadura counted sign by sign in both pentagramas (KEY HINT: the key_hint of that line, when present).
5. Write the final annotation to ${B}/truth/C.ann (mkdir -p ${B}/truth), validate with ${T} ocr/lab/gold.py check ${B}/truth/C.ann and fix every error.
Return the counts (differences, decided for A, for B, for neither), ctx_ok, valid, and hard = one line on the hardest point.`
}
function checkPrompt(k) {
  return `You are a checker of printed piano music for a dataset. Your crop: ${LINE(k)}. With C = its cid:
First draw the transcription under the crop: mkdir -p ${B}/pairs && ${T} -m aitu_ocr.drawing ${B}/truth/C.ann --pair ${IMG}/C.png ${B}/pairs/C.pair.png . If it fails, return drawn=false, verdict "different" and the error as the difference.
The image ${B}/pairs/C.pair.png has at the TOP the crop of a printed score and at the BOTTOM the drawing of its transcription. The línea, for context: ${IMG}/C.linea.png.
Task 1: compare the two note for note and list every real difference.
How the drawing differs from the print ON PURPOSE (never report these):
- No silencios (a "rest" line, a vertical line of silencios with no head, is only blank space: report a missing one), ligaduras, dynamics, accents, picado dots, fingering, text, pedal, arpegio signs. Spacing, beam slopes and line breaks differ.
- Alteraciones follow another rule: the drawing prints the sign of every note outside the armadura every time and leaves out signs the armadura gives, so the COUNT of signs can differ. Report a sign only when the note would sound different.
- A hollow head on a beam group is drawn filled; a note with a beam and a flag is drawn with the beam only; a held note (a second plain stem on a head of a beam group) is drawn once, as a note of the group.
- The octava line may be drawn solid or dashed. Clefs and armadura at the left of the drawing come from the context of the crop.
- Small notes (notas de adorno, sm) are drawn at about three quarters of a normal head, with small stems. A sign that lasts from earlier in the compás may be printed again in the drawing. A clef printed before a bar line, with notes of that hand in the next compás, may be drawn after the bar line.
Compare pentagrama by pentagrama, column by column: every notehead (same line or space, count ledger lines; same vertical column with the other pentagrama), chord head counts, figures (hollow or filled, flags or beam lines, puntillos), beam groups (same notes joined, lines between each pair of stems, sub-group breaks, short lines and their side, stems up or down), small notes and notas de adorno, signs (a sign belongs to the head at the height of its centre), marks (bar lines and kind, clef changes, octava lines start and end, trinos, tresillo numbers). Enlarge before you decide: ${T} ocr/lab/gold.py zoom <image.png> <x0> <y0> <x1> <y1> --scale 3 --out ${B}/work/check/C-<n>.png (fractions of width and height), then read it. Report a difference only after you looked at it enlarged.
Task 2: for each subsection in subs (definitions in ${PROMPTS}/ontology-compact.txt), answer visible "yes" only if the TOP crop clearly shows that case, else "no".
Read only these images, your enlarged pieces, that line and the ontology file. One line per difference: pentagrama, where (compás, column or note from the left), what the crop shows, what the drawing shows.`
}
function fixPrompt(k, diffs) {
  return `You decide whether a ground truth annotation of one crop of a piano score must change. Read ${PROMPTS}/transcriber.md first (format rules and zoom tools; command prefix: ${T}).
Your crop: ${LINE(k)}. With C = its cid: Crop ${IMG}/C.png, context strip ${IMG}/C.ctx.png, línea ${IMG}/C.linea.png, ground truth ${B}/truth/C.ann, its drawing under the crop ${B}/pairs/C.pair.png.
A checker who compared the crop with the drawing reported:
${diffs.map(d => '- ' + d).join('\n')}
The drawing leaves out silencios (a "rest" line is only blank space), ligaduras, dynamics and fingering on purpose, prints signs by its own rule (the count of signs may differ), draws hollow heads on a grupo filled, draws a held note of a grupo once, and draws small notes at about three quarters size. For each reported difference zoom on the crop (scale 6 to 8) and decide from the print whether it is real. ${DECIDE} When real, first copy the old file to ${B}/truth-before-check/C.ann (mkdir -p), then correct ${B}/truth/C.ann and validate: ${T} ocr/lab/gold.py check ${B}/truth/C.ann, fixing every error. If the drawing failed, find the cause in the annotation. Return how many were real and not real, whether you changed the file, whether it is valid, and a one-line summary.`
}
async function one(item) {
  const [k, judged] = item
  let j = null
  if (judged) j = await agent(judgePrompt(k), { label: `judge:${k}`, phase: 'Judge', model: 'opus', effort: 'high', schema: JUDGE_SCHEMA })
  const checker = judged ? (args.judgedChecker || 'opus') : (args.agreedChecker || 'sonnet')
  const c = await agent(checkPrompt(k), { label: `check-${checker}:${k}`, phase: 'Check', model: checker, schema: CHECK_SCHEMA })
  let f = null
  if (c && c.verdict === 'different' && c.differences.length) f = await agent(fixPrompt(k, c.differences), { label: `fix:${k}`, phase: 'Fix', model: 'opus', effort: 'high', schema: FIX_SCHEMA })
  return { k, judged, checker, judge: j, check: c, fix: f }
}
// Two pools: crops that need Opus (judge + Opus check) run at most `opusPool` at once (the user: no hard Opus fan-outs);
// crops with a Sonnet check run `pool` at once (a Sonnet-flagged crop still calls one Opus fixer).
const opusQueue = args.judge.map(k => [k, true])
const sonnetQueue = args.check.map(k => [k, false])
const results = []
async function worker(queue) {
  while (queue.length) {
    const item = queue.shift()
    try { results.push(await one(item)) } catch (e) { results.push({ k: item[0], error: String(e) }) }
  }
}
await Promise.all([
  ...Array.from({ length: args.opusPool || 2 }, () => worker(opusQueue)),
  ...Array.from({ length: args.pool || 5 }, () => worker(sonnetQueue)),
])
// Audit (optional, args.auditEvery = n): an Opus check on 1 crop in n of the Sonnet-checked crops that the Sonnet check passed,
// to measure what two agreed Sonnet readings and a Sonnet check let through. Flagged → Opus fixer. Runs with the Opus pool.
if (args.auditEvery) {
  const auditQueue = results.filter(r => r && !r.judged && r.check && r.check.verdict === 'same' && r.k % args.auditEvery === 0).map(r => r.k)
  async function auditWorker() {
    while (auditQueue.length) {
      const k = auditQueue.shift()
      const c = await agent(checkPrompt(k), { label: `audit-opus:${k}`, phase: 'Check', model: 'opus', schema: CHECK_SCHEMA })
      let f = null
      if (c && c.verdict === 'different' && c.differences.length) f = await agent(fixPrompt(k, c.differences), { label: `fix-audit:${k}`, phase: 'Fix', model: 'opus', effort: 'high', schema: FIX_SCHEMA })
      results.push({ k, audit: true, check: c, fix: f })
    }
  }
  await Promise.all(Array.from({ length: args.opusPool || 2 }, () => auditWorker()))
}
return results
