export const meta = {
  name: 'phase3-sonnet',
  description: 'Phase 3, Sonnet only (the user, 2026-11-30): grouped calls (several crops or líneas per agent): find, read, judge, check-and-fix',
  phases: [{ title: 'Find' }, { title: 'Read' }, { title: 'Judge' }, { title: 'Check' }],
}
// args: { jobs: [ { mode: 'find'|'read'|'judge'|'check', B, ks: [line indexes], group: n, labels?: [..], ra?, rb? } ... ], images, pool }
// read/judge/check: $B/todo.txt line k+1 = {cid, ctx, first, subs}. find: $B/finder-batches.txt line k+1 = {id, png, pent, n}.
const IMG = args.images
const DECIDE = 'Decide chords and columns by the structural tests of transcriber.md, not by the number of heads or by the `lines` numbers: heads on one side of a stem are never a second apart (a segunda puts one head on the other side), every puntillo has its head, the five staff lines are the long ones across the crop, the clef in force comes from LINEA. Where both readings agree (or the truth is in doubt), change the text only when a zoom at scale 6 to 8 shows the error beyond doubt, and write in hard what you saw; never change a sign without naming the stroke that decides it (the descending right stroke of a becuadro, the round belly of a bemol). A short línea gruesa is never a head; a silencio or an alteración is never a nota de adorno; a digit by one head is fingering, never a t tag; a number over notes that are not one grupo (unlike figures, or a grupo plus other notes) gets no t tag; an octava needs its dashed line.'
const PROMPTS = '/home/david/Documents/projects/music/aimpromptu/aitu-backend/ocr/lab/prompts'
const TT = B => `cd /home/david/Documents/projects/music/aimpromptu/aitu-backend && AITU_SEGMENTS_DIR=${B}/segments PYTHONPATH=ocr:src CUDA_VISIBLE_DEVICES= taskset -c 16-31 .venv/bin/python`
const lines = (B, f, ks) => `lines ${ks.map(k => k + 1).join(', ')} of ${B}/${f} (read only those lines, for example: sed -n '${ks.map(k => (k + 1) + 'p').join(';')}' ${B}/${f})`
const CHECK_SCHEMA = { type: 'object', properties: { crops: { type: 'array', items: { type: 'object', properties: {
  cid: { type: 'string' }, drawn: { type: 'boolean' }, verdict: { type: 'string', enum: ['same', 'fixed', 'different'] },
  differences: { type: 'array', items: { type: 'string' } },
  subsections: { type: 'array', items: { type: 'object', properties: { sub: { type: 'string' }, visible: { type: 'string', enum: ['yes', 'no'] } }, required: ['sub', 'visible'] } },
}, required: ['cid', 'drawn', 'verdict', 'differences', 'subsections'] } } }, required: ['crops'] }

function findPrompt(B, ks) {
  const T = TT(B)
  return `You are a pattern finder of the OCR dataset. Read ${PROMPTS}/pattern_finder.md and follow it exactly, for each of several líneas, one after the other.
Read the ontology list once: ${PROMPTS}/ontology-compact.txt
Your líneas are ${lines(B, 'finder-batches.txt', ks)} (JSON each: id = línea id, png = the image, pent = pentagramas top to bottom, n = number of compases 1 to n, key_hint = the KEY HINT when present).
WANTED: the comma-separated list in ${B}/wanted.txt (read it once). Propose only those subsections, plus any rare subsection you see.
For each línea write its JSON to ${B}/finder/sonnet/<línea id>.json (mkdir -p first), then check it and fix every error until it prints ok:
${T} -m lab.prompts.check_proposals ${B}/finder/sonnet/<línea id>.json --wanted "$(cat ${B}/wanted.txt)"
Do not read other files. Your final answer is only the list of paths you wrote.`
}
function readPrompt(B, ks, label) {
  const T = TT(B)
  return `You are a transcriber of the OCR dataset. Read ${PROMPTS}/transcriber.md once and follow its procedure for each of several crops, one after the other (zoom where it says; be economical: zoom only where the crop is not clear at the base size).
Your crops are ${lines(B, 'todo.txt', ks)} (JSON each: cid = crop id C, ctx, first). For each crop C:
CROP: ${IMG}/C.png   CONTEXT: ${IMG}/C.ctx.png   LINEA: ${IMG}/C.linea.png   CTX: its ctx   KEY HINT: its key_hint (none when the line has none)   FIRST: its first
OUT: ${B}/read/${label}/C.ann   WORK: ${B}/work/${label}/C
Command prefix for every tool command of the prompt: ${T}
Never read another transcriber's files. Do not read other files. Your final answer is only the list of OUT paths you wrote.`
}
function judgePrompt(B, ks, ra, rb) {
  const T = TT(B)
  return `You decide the ground truth of several crops of piano scores for a dataset. Read ${PROMPTS}/transcriber.md once first: format rules and zoom tools (command prefix: ${T}).
Your crops are ${lines(B, 'todo.txt', ks)} (JSON each: cid = crop id C, ctx, first). For each crop C (CROP ${IMG}/C.png, CONTEXT ${IMG}/C.ctx.png, LINEA ${IMG}/C.linea.png):
1. Two independent readings: A = ${B}/read/${ra}/C.ann, B = ${B}/read/${rb}/C.ann (one may be missing: then read that side yourself). Run: ${T} ocr/lab/gold.py diff A B
2. Decide every difference from the print, zoomed at scale 6 to 8, trusting neither reading. ${DECIDE}
3. Write the final annotation to ${B}/truth/C.ann (mkdir -p ${B}/truth), validate with ${T} ocr/lab/gold.py check ${B}/truth/C.ann and fix every error.
Your final answer is only the list of truth paths you wrote.`
}
function checkPrompt(B, ks) {
  const T = TT(B)
  return `You check and correct the ground truth of several crops of printed piano music for a dataset. Read ${PROMPTS}/transcriber.md once (format rules, zoom tools; command prefix: ${T}).
Your crops are ${lines(B, 'todo.txt', ks)} (JSON each: cid = crop id C, ctx, first, subs). For each crop C:
1. Draw its truth under the crop: mkdir -p ${B}/pairs && ${T} -m aitu_ocr.drawing ${B}/truth/C.ann --pair ${IMG}/C.png ${B}/pairs/C.pair.png ; read ${B}/pairs/C.pair.png (TOP = print, BOTTOM = drawing). Línea for context: ${IMG}/C.linea.png.
2. Compare note for note: every head (line or space, ledger lines, vertical column with the other pentagrama), chord head counts, figures, puntillos, grupos (notes joined, líneas gruesas between each pair of stems, sub-grupos, short ones, stems up or down), small notes, signs (a sign belongs to the head at its centre's height), marks (bar lines, clef changes, octava start and end, trinos, tresillo numbers). Never report on purpose differences: no silencios (a "rest" line, a vertical line of silencios with no head, is only blank space: report a missing one), ligaduras, dynamics, fingering, text, pedal, arpegios in the drawing; signs follow the app's rule (the count of signs may differ); hollow heads on a grupo drawn filled; a held note of a grupo drawn once; small notes drawn at three quarters size. Zoom before you report: ${T} ocr/lab/gold.py zoom <image.png> <x0> <y0> <x1> <y1> --scale 3 --out ${B}/work/check/C-<n>.png (fractions 0 to 1).
3. If you find a real difference, confirm it on the crop zoomed (scale 6 to 8) (${DECIDE}); then copy the old truth to ${B}/truth-before-check/C.ann (mkdir -p), correct ${B}/truth/C.ann, validate with ${T} ocr/lab/gold.py check ${B}/truth/C.ann, and draw again. verdict = "same" (no real difference), "fixed" (you corrected it), or "different" (a difference you could not settle).
4. For each subsection in subs (definitions in ${PROMPTS}/ontology-compact.txt), visible "yes" only if the crop clearly shows that case, else "no".
Return one entry per crop.`
}
function chunks(ks, n) { const out = []; for (let i = 0; i < ks.length; i += n) out.push(ks.slice(i, i + n)); return out }
const queue = []
for (const j of args.jobs) {
  const ks = j.ks || Array.from({ length: j.n }, (_, i) => i)
  for (const g of chunks(ks, j.group || 3)) {
    if (j.mode === 'read') for (const l of j.labels) queue.push({ mode: 'read', B: j.B, g, label: l })
    else queue.push({ mode: j.mode, B: j.B, g, ra: j.ra, rb: j.rb })
  }
}
const results = []
async function one(t) {
  const tag = `${t.B.split('/').pop()}:${t.g[0]}-${t.g[t.g.length - 1]}`
  if (t.mode === 'find') return { t, r: await agent(findPrompt(t.B, t.g), { label: `find:${tag}`, phase: 'Find', model: 'sonnet' }) }
  if (t.mode === 'read') return { t, r: await agent(readPrompt(t.B, t.g, t.label), { label: `${t.label}:${tag}`, phase: 'Read', model: 'sonnet', effort: 'high' }) }
  if (t.mode === 'judge') return { t, r: await agent(judgePrompt(t.B, t.g, t.ra, t.rb), { label: `judge:${tag}`, phase: 'Judge', model: 'sonnet', effort: 'high' }) }
  return { t, r: await agent(checkPrompt(t.B, t.g), { label: `check:${tag}`, phase: 'Check', model: 'sonnet', schema: CHECK_SCHEMA }) }
}
async function worker() {
  while (queue.length) {
    const t = queue.shift()
    try { const x = await one(t); results.push({ mode: t.mode, B: t.B, g: t.g, label: t.label, r: x.r }) } catch (e) { results.push({ mode: t.mode, B: t.B, g: t.g, error: String(e) }) }
  }
}
await Promise.all(Array.from({ length: args.pool || 12 }, () => worker()))
return results.filter(x => x.mode === 'check' || x.error)
