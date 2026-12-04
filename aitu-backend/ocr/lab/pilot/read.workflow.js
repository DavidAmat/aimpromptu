export const meta = {
  name: 'phase3-read',
  description: 'Phase 3: two independent Sonnet high readings per crop (worker pool); agreement by script afterwards',
  phases: [{ title: 'Read' }],
}
// args: { B, images, n, labels: ['sonnet-a', 'sonnet-b'], pool: 5, from: 0 }
// $B/todo.txt line k+1 = JSON {cid, ctx, first, subs}. Writes $B/read/<label>/C.ann.
const B = args.B, IMG = args.images
const PROMPTS = '/home/david/Documents/projects/music/aimpromptu/aitu-backend/ocr/lab/prompts'
const T = `cd /home/david/Documents/projects/music/aimpromptu/aitu-backend && AITU_SEGMENTS_DIR=${B}/segments PYTHONPATH=ocr:src CUDA_VISIBLE_DEVICES= taskset -c 16-31 .venv/bin/python`
function readPrompt(k, label) {
  return `You are a transcriber of the OCR dataset. Read ${PROMPTS}/transcriber.md and follow its procedure exactly (the zoom step is required).
Your crop is given in line ${k + 1} of ${B}/todo.txt (read only that line, for example: sed -n '${k + 1}p' ${B}/todo.txt; JSON with cid = crop id C, ctx, first). With C = its cid:
CROP: ${IMG}/C.png
CONTEXT: ${IMG}/C.ctx.png
LINEA: ${IMG}/C.linea.png
CTX: the ctx of that line. KEY HINT: the key_hint of that line (none when missing). FIRST: the first of that line.
OUT: ${B}/read/${label}/C.ann
WORK: ${B}/work/${label}/C
Command prefix for every tool command of the prompt: ${T}
Do not read other files. Your final answer is only the path of OUT.`
}
const labels = args.labels || ['sonnet-a', 'sonnet-b']
const queue = Array.from({ length: args.n }, (_, i) => (args.from || 0) + i)
let done = 0
async function worker() {
  while (queue.length) {
    const k = queue.shift()
    const r = await parallel(labels.map(l => () => agent(readPrompt(k, l), { label: `${l}:${k}`, phase: 'Read', model: 'sonnet', effort: 'high' })))
    done += r.filter(Boolean).length
  }
}
await Promise.all(Array.from({ length: args.pool || 5 }, () => worker()))
return done
