/**
 * A sheet read from a PDF in the browser (implementation 08, task 5.3): the three features of the printed sheet.
 *
 * It makes its own trial pieces at the start with `aitu-backend/ocr/lab/app_piece.py create` (printed sheets from the
 * ground-truth annotations through the second pass, PDF-kind pieces of the master user, titled "08 trial check ...")
 * and deletes them at the end, also on a failure. No library piece is opened.
 * - **(a) the extra space** at bar lines and before grupos (examples 07, 13, 19): played, the cursor's x only grows
 *   on a line, its time only grows, and it crosses the gap of a bar line faster (staff spaces per 40 ms) than it
 *   moves inside a compás; no jump (the x of the cursor is continuous in time) and no stop (it moves in every gap);
 * - **(b) the other names** of a note (`trial_ann/accidentals-one-bar.ann`, 4#: F𝄪5, B♯4, G4, E♯5): picked, G4 offers
 *   Fa-## 4 and La-bb 4 as buttons; a click renames it (the toolbox title and the sheet say so); a later figure change
 *   keeps the name; two undos give G4 back; F𝄪5 offers Sol 5;
 * - **(c) the pentagrama extra** (example 14, staff 3 below the left hand): a staff-3 head opens the toolbox with the
 *   Staff row only; **Keep this staff** draws its notes on the lower staff at normal size and writes them into the
 *   notes (the sound changes); Undo gives the sheet and the notes back exactly, Redo again; a left-hand head inside the
 *   passage keeps the left hand: staff 3 goes, the left hand is unchanged; Undo.
 *
 * Zoomed pictures go to `--out`.
 *
 *     npm run check:printed-sheet -- --out ../context/implementations/08-ocr-best/gallery/phase5
 */

import { execFileSync } from 'node:child_process';
import { mkdirSync, writeFileSync } from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { parseArgs } from 'node:util';
import { chromium } from 'playwright';
import { signIn, useSession } from './session.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
const backend = path.join(here, '..', '..', 'aitu-backend');
const { values } = parseArgs({
  options: {
    base: { type: 'string', default: 'http://localhost:5173' },
    out: { type: 'string', default: path.join(os.tmpdir(), 'check-printed-sheet') },
    keep: { type: 'boolean', default: false },
  },
});
const base = values.base;
const api = `${base}/api`;
mkdirSync(values.out, { recursive: true });
await signIn(base);

const failures = [];
const check = (what, ok, detail = '') => {
  console.log(`${ok ? 'ok  ' : 'FAIL'}  ${what}${detail ? `  (${detail})` : ''}`);
  if (!ok) failures.push(what);
};
const json = async (url, init) => {
  const answer = await fetch(url, init);
  if (!answer.ok) throw new Error(`${init?.method ?? 'GET'} ${url}: ${answer.status} ${await answer.text()}`);
  return answer.json();
};
const median = (xs) => (xs.length ? [...xs].sort((a, b) => a - b)[Math.floor(xs.length / 2)] : NaN);
const round = (x, n = 3) => Math.round(x * 10 ** n) / 10 ** n;

/** `app_piece.py` of the OCR lab, on the host (it reads the repository `.env`), on the cores the lab may use. */
function appPiece(...args) {
  return execFileSync(
    'taskset',
    ['-c', '16-31', path.join(backend, '.venv', 'bin', 'python'), 'ocr/lab/app_piece.py', ...args],
    { cwd: backend, env: { ...process.env, PYTHONPATH: 'ocr:src', CUDA_VISIBLE_DEVICES: '' }, encoding: 'utf8' },
  );
}
const made = [];
function createPiece(name, anns) {
  const out = appPiece('create', ...anns, '--name', name);
  const project = /^project (\S+)$/m.exec(out)?.[1];
  if (!project) throw new Error(`app_piece.py create gave no project:\n${out}`);
  made.push(project);
  return project;
}

const browser = await chromium.launch();
useSession(browser);
const problems = [];
let pageWidth = 130;
async function open(route) {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
  page.on('console', (m) => { if (m.type() === 'error' && !/status of (404|400)/.test(m.text())) problems.push(`console: ${m.text()}`); });
  page.on('pageerror', (e) => problems.push(`page error: ${e.message}`));
  page.on('response', (r) => {
    if (r.status() >= 400 && !(r.status() === 404 && /\/(rhythm|lyrics)$/.test(r.url()))) problems.push(`${r.status()} ${r.url()}`);
    const width = /\/sheet\/[^/?]+(?:\/[a-z-]+)?\?width=(\d+)/.exec(r.url());
    if (width) pageWidth = Number(width[1]);
  });
  await page.goto(new URL(route, base).toString());
  await page.locator('[data-frames-sheet] [data-note]').first().waitFor({ timeout: 120000 });
  await page.waitForTimeout(800);
  return page;
}
const now = (part) => json(`${api}/sheet/${part}?width=${pageWidth}`);
const pmn = (part) => json(`${api}/pieces/${part}/notes`);
const toolbox = (page) => page.locator('[data-frames-note-toolbox]');
const toolboxTitle = async (page) =>
  (await toolbox(page).locator('xpath=ancestor::*[contains(@class,"MuiPaper")][1]').innerText()).split('\n')[0].trim();
/** Do something that sends one edit, and wait for the sheet the backend answers. */
async function edited(page, action, pattern = /\/sheet\/[^/]+\/(reading|transpose|add|remove|undo|redo|main-staff|shift|hands)(\?|$)/) {
  const [response] = await Promise.all([
    page.waitForResponse((r) => pattern.test(r.url()) && r.request().method() === 'POST' && !/preview=true/.test(r.url()), { timeout: 60000 }),
    action(),
  ]);
  await page.waitForTimeout(400);
  return response;
}
/** Undo and Redo from the keyboard (the toolbox may cover the floating bar on a short sheet). */
async function undo(page) {
  await page.evaluate(() => document.activeElement?.blur?.());
  await page.keyboard.press('Control+z');
}
async function redo(page) {
  await page.evaluate(() => document.activeElement?.blur?.());
  await page.keyboard.press('Control+Shift+z');
}
/** Pick the note `ref` with a click on its head. */
async function clickHead(page, ref) {
  const head = page.locator(`[data-frames-sheet] [data-note~="${ref}"]`).first();
  await head.scrollIntoViewIfNeeded();
  const box = await head.boundingBox();
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await page.mouse.down();
  await page.mouse.up();
  await page.waitForTimeout(300);
}
/**
 * A zoomed picture of one line of the sheet (the whole line, also below the window): `<name>.png`, with the toolbox and
 * the floating bar hidden; with `toolboxToo`, the note toolbox alone beside it as `<name>-toolbox.png`.
 */
async function lineShot(page, sheet, system, name, { pad = 3, toolboxToo = false } = {}) {
  await page.mouse.move(2, 2);
  await page.waitForTimeout(300);
  if (toolboxToo && (await toolbox(page).count())) {
    await toolbox(page).locator('xpath=ancestor::*[contains(@class,"MuiPaper")][1]').screenshot({ path: path.join(values.out, `${name}-toolbox.png`) });
  }
  // The page at its top (a sticky header would cover the line).
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.waitForTimeout(400);
  const svg = await page.locator('[data-frames-sheet] svg').first().boundingBox();
  const scroll = await page.evaluate(() => ({ x: window.scrollX, y: window.scrollY }));
  const scale = svg.width / sheet.width;
  const line = sheet.systems[system];
  const clip = {
    x: Math.max(0, scroll.x + svg.x + (line.left - pad) * scale),
    y: Math.max(0, scroll.y + svg.y + (line.top - pad) * scale),
    width: (line.right - line.left + 2 * pad) * scale,
    height: (line.bottom - line.top + 2 * pad) * scale,
  };
  // The toolbox and the floating bar float over the sheet: hidden for the picture.
  const hide = (on) =>
    page.evaluate((hidden) => {
      const box = document.querySelector('[data-frames-note-toolbox]')?.closest('.MuiPaper-root');
      const bar = document.querySelector('[data-testid="sheet-undo"]')?.closest('.MuiPaper-root');
      for (const el of [box, bar]) if (el) el.style.visibility = hidden ? 'hidden' : '';
    }, on);
  await hide(true);
  await page.screenshot({ path: path.join(values.out, `${name}.png`), clip, fullPage: true });
  await hide(false);
}

const frameOf = (ref) => Number(ref.split(':')[0]);
const midiOf = (ref) => Number(ref.split(':')[1]);

try {
  const ann = (name) => path.join(backend, 'ocr', 'dataset', 'examples', 'ann', name);
  const barsId = createPiece('08 trial check bars and grupos', [
    ann('07-armaduras-nocturne-op62-cambio.ann'),
    ann('13-compases-mazurka-op7-1-volta-final.ann'),
    ann('19-grupos-mazurka-op7-1-grupo-largo.ann'),
  ]);
  const extraId = createPiece('08 trial check pentagrama extra', [ann('14-pentagramas-extra-op2-pentagrama-extra.ann')]);
  const accId = createPiece('08 trial check accidentals', [path.join(backend, 'ocr', 'lab', 'trial_ann', 'accidentals-one-bar.ann')]);
  console.log(`pieces: bars ${barsId}, extra ${extraId}, accidentals ${accId}`);

  // ------------------------------------------------------------------ (a) the extra space and the cursor
  {
    const page = await open(`/projects/${barsId}/sheet`);
    const sheet = await now(barsId);
    check('(a) the bars piece is a printed sheet', sheet.printed === true, `${sheet.columns.length} columns on ${sheet.systems.length} lines, width ${pageWidth}`);
    // The bar lines of each line, from the drawing (a double bar is two lines close together).
    const bars = await page.locator('[data-frames-sheet] svg line.bar-line').evaluateAll((els) =>
      els.map((e) => ({ x: Number(e.getAttribute('x1')), y: Number(e.getAttribute('y1')) })),
    );
    const systemOfY = (y) => sheet.systems.findIndex((s) => y >= s.top - 1 && y <= s.bottom + 1);
    const barsOn = sheet.systems.map((_, i) => bars.filter((b) => systemOfY(b.y) === i).map((b) => b.x));
    // Each gap between two columns of a line: across a bar line, before the first note of a grupo, or inside.
    const beamsAt = new Map();
    for (const n of sheet.notes) {
      if (n.beam === null || n.grace) continue;
      const k = frameOf(n.ref);
      beamsAt.set(k, new Set([...(beamsAt.get(k) ?? []), `${n.staff}:${n.beam}`]));
    }
    const firstOfBeam = new Map();
    for (const n of [...sheet.notes].sort((a, b) => frameOf(a.ref) - frameOf(b.ref))) {
      if (n.beam !== null && !n.grace && !firstOfBeam.has(`${n.staff}:${n.beam}`)) firstOfBeam.set(`${n.staff}:${n.beam}`, frameOf(n.ref));
    }
    const gaps = [];
    for (let i = 0; i + 1 < sheet.columns.length; i += 1) {
      const a = sheet.columns[i];
      const b = sheet.columns[i + 1];
      if (a.system !== b.system || b.ms <= a.ms) continue;
      const bar = barsOn[a.system].some((x) => x > a.x && x < b.x);
      const opens = [...(beamsAt.get(b.frame) ?? [])].some((g) => firstOfBeam.get(g) === b.frame && !(beamsAt.get(a.frame) ?? new Set()).has(g));
      const kind = bar ? 'bar' : opens ? 'grupo' : 'inside';
      gaps.push({ a, b, kind, speed: ((b.x - a.x) / (b.ms - a.ms)) * 40 });
    }
    // Played from the start: the cursor sampled at every animation frame. The sound of a PDF piece is made when it is first played
    // (implementation 10, Phase 3): Play is enabled, and Space plays, once the first segment is made.
    await page.getByTestId('sheet-play').waitFor({ timeout: 60000 });
    for (let waited = 0; waited < 60000 && !(await page.getByTestId('sheet-play').isEnabled()); waited += 100) await page.waitForTimeout(100);
    await page.keyboard.press('Space');
    const lastMs = sheet.columns[sheet.columns.length - 1].ms;
    const samples = await page.evaluate(async (until) => {
      const out = [];
      const start = performance.now();
      await new Promise((done) => {
        const step = () => {
          const line = document.querySelector('[data-frames-sheet] [data-frames-cursor]');
          if (line) out.push({ t: performance.now() - start, ms: Number(line.getAttribute('data-ms')), x: Number(line.getAttribute('x1')), y: Number(line.getAttribute('y1')) });
          const last = out[out.length - 1];
          if ((last && last.ms >= until) || performance.now() - start > until + 8000) done();
          else requestAnimationFrame(step);
        };
        requestAnimationFrame(step);
      });
      return out;
    }, lastMs);
    await page.keyboard.press('Space');
    writeFileSync(path.join(values.out, 'a-cursor-samples.json'), JSON.stringify({ gaps: gaps.map((g) => ({ from: g.a.frame, to: g.b.frame, kind: g.kind, speed: g.speed })), samples }, null, 1));
    const moving = samples.filter((s, i) => i === 0 || s.ms !== samples[i - 1].ms);
    check('(a) Play moves the cursor through the piece', moving.length > 50 && moving[moving.length - 1].ms >= lastMs - 200, `${moving.length} positions, ${moving[0]?.ms} to ${moving[moving.length - 1]?.ms} ms`);
    let backwards = 0;
    let timeBack = 0;
    for (let i = 1; i < moving.length; i += 1) {
      if (moving[i].ms < moving[i - 1].ms) timeBack += 1;
      if (moving[i].y === moving[i - 1].y && moving[i].x < moving[i - 1].x - 1e-6) backwards += 1;
    }
    check('(a) the cursor time only grows, and on a line its x only grows', backwards === 0 && timeBack === 0, `${backwards} steps back in x, ${timeBack} in time`);
    // The speed each sample shows, in staff spaces per 40 ms, by the gap it falls in.
    const gapOf = (ms) => gaps.find((g) => ms > g.a.ms && ms <= g.b.ms);
    const measured = { bar: [], grupo: [], inside: [] };
    let stops = 0;
    let jumps = 0;
    let worst = 0;
    for (let i = 1; i < moving.length; i += 1) {
      const [p, q] = [moving[i - 1], moving[i]];
      if (p.y !== q.y || q.ms <= p.ms) continue;
      const g = gapOf(p.ms + 0.001);
      if (!g || g !== gapOf(q.ms)) continue;
      const speed = ((q.x - p.x) / (q.ms - p.ms)) * 40;
      measured[g.kind].push(speed);
      if (q.x - p.x <= 0) stops += 1;
      // The x drawn against the straight line between the two columns at that time (data-ms is rounded to 1 ms).
      const slope = (g.b.x - g.a.x) / (g.b.ms - g.a.ms);
      const off = Math.abs(q.x - (g.a.x + (q.ms - g.a.ms) * slope));
      worst = Math.max(worst, off);
      if (off > slope * 0.6 + 1e-3) jumps += 1;
    }
    const m = Object.fromEntries(Object.entries(measured).map(([k, v]) => [k, round(median(v))]));
    console.log(`      speeds in staff spaces per 40 ms (median of the samples): bar gaps ${m.bar} (${measured.bar.length}), grupo gaps ${m.grupo} (${measured.grupo.length}), inside a compás ${m.inside} (${measured.inside.length})`);
    check('(a) no stop and no jump: in every gap the cursor is on the straight line between its two columns', stops === 0 && jumps === 0, `${stops} stops, ${jumps} samples off the line between the columns, the worst ${round(worst, 4)} staff spaces`);
    check('(a) the cursor crosses the gap of a bar line faster than it moves inside a compás', m.bar > 1.3 * m.inside, `${m.bar} vs ${m.inside} staff spaces per 40 ms`);
    // The same gap durations, to compare like with like: a bar gap and the inside gaps of the same length of time.
    const pairs = [];
    for (const g of gaps.filter((x) => x.kind === 'bar')) {
      const same = gaps.filter((x) => x.kind === 'inside' && x.b.ms - x.a.ms === g.b.ms - g.a.ms).map((x) => x.speed);
      if (same.length) pairs.push(`${g.b.ms - g.a.ms} ms: bar ${round(g.speed, 2)} vs inside ${round(median(same), 2)}`);
    }
    console.log(`      bar gaps vs inside gaps of the same duration: ${pairs.join('; ')}`);
    const grupoPairs = [];
    for (const g of gaps.filter((x) => x.kind === 'grupo')) {
      const same = gaps.filter((x) => x.kind === 'inside' && x.b.ms - x.a.ms === g.b.ms - g.a.ms).map((x) => x.speed);
      if (same.length) grupoPairs.push(`${g.b.ms - g.a.ms} ms: grupo ${round(g.speed, 2)} vs inside ${round(median(same), 2)}`);
    }
    console.log(`      grupo gaps vs inside gaps of the same duration: ${grupoPairs.join('; ')}`);
    // The cursor put in the gap of a bar line with a double click, for the picture.
    const barGap = gaps.find((g) => g.kind === 'bar');
    const svg = await page.locator('[data-frames-sheet] svg').first().boundingBox();
    const scale = svg.width / sheet.width;
    const line = sheet.systems[barGap.a.system];
    const barX = barsOn[barGap.a.system].find((x) => x > barGap.a.x && x < barGap.b.x);
    await page.mouse.dblclick(svg.x + (barX + 0.6) * scale, svg.y + ((line.staff_top + line.staff_bottom) / 2) * scale);
    await page.waitForTimeout(400);
    await page.keyboard.press('Escape');
    const at = await page.locator('[data-frames-cursor]').evaluate((e) => ({ ms: Number(e.getAttribute('data-ms')), x: Number(e.getAttribute('x1')) }));
    check('(a) a double click in the gap of a bar line puts the cursor there, between the two columns in time', at.ms > barGap.a.ms && at.ms < barGap.b.ms, `${at.ms} ms at x ${round(at.x, 2)}; columns ${barGap.a.ms} and ${barGap.b.ms} ms`);
    await lineShot(page, sheet, barGap.a.system, 'a1-cursor-in-bar-gap');
    for (let s = 0; s < sheet.systems.length; s += 1) await lineShot(page, sheet, s, `a2-bars-line-${s + 1}`);
    await page.close();
  }

  // ------------------------------------------------------------------ (b) the other names of a note
  {
    const page = await open(`/projects/${accId}/sheet`);
    let sheet = await now(accId);
    const pitchOf = (s, ref) => s.notes.find((n) => n.ref === ref)?.pitch;
    const names = (s) => s.notes.map((n) => `${n.ref}=${n.pitch}`).join(' ');
    const others = (s) => ['0:79', '13:72', '38:77'].map((r) => pitchOf(s, r)).join(' ');
    check('(b) the accidentals piece prints F##5, B#4, G4 and E#5', others(sheet) === 'F##5 B#4 E#5' && pitchOf(sheet, '25:67') === 'G4', names(sheet));
    await clickHead(page, '25:67');
    await toolbox(page).waitFor();
    const buttons = async () =>
      (await toolbox(page).locator('[data-testid^="alter-"]').allInnerTexts()).map((t) => t.trim());
    const g4 = await buttons();
    check('(b) G4 picked: the toolbox is titled Sol 4', (await toolboxTitle(page)) === 'Sol 4', await toolboxTitle(page));
    check('(b) and the Alteration row offers its other names, Fa-## 4 and La-bb 4', JSON.stringify([...g4].sort()) === JSON.stringify(['Fa-## 4', 'La-bb 4']), g4.join(', '));
    await lineShot(page, sheet, 0, 'b1-g4-picked', { toolboxToo: true });
    const undoBefore = sheet.history.undo;
    await edited(page, () => toolbox(page).getByRole('button', { name: 'Fa-## 4', exact: true }).click());
    sheet = await now(accId);
    check('(b) a click renames it: the sheet holds F##4', pitchOf(sheet, '25:67') === 'F##4', names(sheet));
    check('(b) the toolbox title says Fa-## 4', (await toolboxTitle(page)) === 'Fa-## 4', await toolboxTitle(page));
    check('(b) the buttons now offer Sol 4 and La-bb 4', JSON.stringify((await buttons()).sort()) === JSON.stringify(['La-bb 4', 'Sol 4']), (await buttons()).join(', '));
    check('(b) the other printed names stay', others(sheet) === 'F##5 B#4 E#5', others(sheet));
    await lineShot(page, sheet, 0, 'b2-renamed-fa-double-sharp', { toolboxToo: true });
    // A later edit: its figure a corchea.
    await edited(page, () => toolbox(page).locator('[data-testid="figure-8"]').click());
    sheet = await now(accId);
    const renamedNote = sheet.notes.find((n) => n.ref === '25:67');
    check('(b) a later figure change keeps the name', renamedNote?.figure === 8 && renamedNote.pitch === 'F##4' && others(sheet) === 'F##5 B#4 E#5', `${renamedNote?.pitch} figure ${renamedNote?.figure}; ${others(sheet)}`);
    check('(b) and so does the title', (await toolboxTitle(page)) === 'Fa-## 4', await toolboxTitle(page));
    await lineShot(page, sheet, 0, 'b3-figure-changed-name-kept', { toolboxToo: true });
    await edited(page, () => undo(page));
    sheet = await now(accId);
    check('(b) one Undo: the negra back, the name kept', sheet.notes.find((n) => n.ref === '25:67')?.figure === 4 && pitchOf(sheet, '25:67') === 'F##4', `${pitchOf(sheet, '25:67')}`);
    await edited(page, () => undo(page));
    sheet = await now(accId);
    check('(b) two Undos: G4 again, the other names as printed', pitchOf(sheet, '25:67') === 'G4' && others(sheet) === 'F##5 B#4 E#5' && sheet.history.undo === undoBefore, names(sheet));
    await page.keyboard.press('Escape');
    await page.keyboard.press('Escape');
    await page.waitForTimeout(200);
    await clickHead(page, '0:79');
    await toolbox(page).waitFor();
    const fss = await buttons();
    check('(b) F##5 picked: titled Fa-## 5, offers Sol 5 and La-bb 5', (await toolboxTitle(page)) === 'Fa-## 5' && JSON.stringify([...fss].sort()) === JSON.stringify(['La-bb 5', 'Sol 5']), `${await toolboxTitle(page)}: ${fss.join(', ')}`);
    await lineShot(page, sheet, 0, 'b4-f-double-sharp-5-picked', { toolboxToo: true });
    await page.keyboard.press('Escape');
    await page.waitForTimeout(200);
    await clickHead(page, '13:72');
    await toolbox(page).waitFor();
    const bs = await buttons();
    console.log(`      B#4 picked: ${await toolboxTitle(page)}: ${bs.join(', ')}`);
    await page.close();
  }

  // ------------------------------------------------------------------ (c) the pentagrama extra
  {
    const page = await open(`/projects/${extraId}/sheet`);
    const original = await now(extraId);
    const originalNotes = await pmn(extraId);
    const extraNotes = original.notes.filter((n) => n.staff === 3);
    // The left hand's notes, their beam groups numbered in order (a beam's number is only an id: the groups of staff 3
    // going renumber the others).
    const leftNotes = (s) => {
      const ids = new Map();
      return s.notes
        .filter((n) => n.staff === 2)
        .map((n) => {
          if (n.beam !== null && !ids.has(n.beam)) ids.set(n.beam, ids.size + 1);
          return { ...n, beam: n.beam === null ? null : ids.get(n.beam) };
        });
    };
    const pmnLeft = (p) => p.key.map((k, i) => ({ midi: k + 21, on: p.onMs[i], len: p.lenMs[i], hand: p.hand[i] })).filter((n) => n.hand === 'l' || n.hand === 'left');
    check(
      '(c) the extra-staff piece has a pentagrama extra of the left hand, below',
      original.extraStaff?.hand === 'left' && original.extraStaff.place === 'below' && extraNotes.length === 11 && original.systems[0].extra_top !== undefined,
      `${JSON.stringify(original.extraStaff)}; ${extraNotes.length} heads on staff 3`,
    );
    const heads = async (refs) =>
      page.evaluate((list) => list.map((ref) => {
        const el = document.querySelector(`[data-frames-sheet] [data-note~="${ref}"]`);
        if (!el) return null;
        const b = el.getBoundingClientRect();
        return { w: b.width, h: b.height };
      }), refs);
    const rightHead = (await heads([original.notes.find((n) => n.staff === 1).ref]))[0];
    const [extraHead] = await heads([extraNotes[0].ref]);
    console.log(`      head sizes (px): right hand ${round(rightHead.w, 1)}x${round(rightHead.h, 1)}, staff 3 ${round(extraHead.w, 1)}x${round(extraHead.h, 1)}`);
    await lineShot(page, original, 0, 'c1-extra-staff-before');
    // The cursor line reaches the pentagrama extra.
    const cursor = await page.locator('[data-frames-cursor]').evaluate((e) => ({ y1: Number(e.getAttribute('y1')), y2: Number(e.getAttribute('y2')) }));
    check('(c) the cursor line runs through the pentagrama extra', cursor.y2 >= original.systems[0].extra_bottom, `y ${cursor.y1} to ${cursor.y2}; staff 3 ${original.systems[0].extra_top} to ${original.systems[0].extra_bottom}`);

    // A head of staff 3: the Staff row only.
    const pick3 = '6:53:3';
    await clickHead(page, pick3);
    await toolbox(page).waitFor();
    const text3 = await toolbox(page).innerText();
    const rows3 = await toolbox(page).locator('button').count();
    check('(c) a staff-3 head opens the toolbox with the Staff row only', (await toolbox(page).getByTestId('keep-staff').count()) === 1 && rows3 === 1 && /Staff/.test(text3) && !/Hand/.test(text3), `${rows3} buttons: ${text3.replace(/\n/g, ' | ')}`);
    await lineShot(page, original, 0, 'c2-staff3-picked', { toolboxToo: true });
    await edited(page, () => toolbox(page).getByTestId('keep-staff').click());
    const kept = await now(extraId);
    const keptNotes = await pmn(extraId);
    const keptLeft = leftNotes(kept);
    const expected = extraNotes.map((n) => `${frameOf(n.ref)}:${midiOf(n.ref)}`).sort();
    check('(c) Keep this staff: the pentagrama extra is gone', kept.extraStaff === null && kept.notes.every((n) => n.staff !== 3) && kept.systems.every((s) => s.extra_top === undefined || s.extra_top === null), `${JSON.stringify(kept.extraStaff)}`);
    check(
      '(c) its notes are the left hand\'s now, on the lower staff, figures kept',
      JSON.stringify(keptLeft.map((n) => n.ref).sort()) === JSON.stringify(expected) && keptLeft.every((n) => n.hand === 'left' && n.figure === extraNotes.find((e) => e.ref === `${n.ref}:3`)?.figure),
      `${keptLeft.length} left notes: ${keptLeft.map((n) => `${n.ref} ${n.pitch}`).join(', ')}`,
    );
    const pl = pmnLeft(keptNotes);
    const expectPmn = extraNotes.map((n) => `${frameOf(n.ref)}:${midiOf(n.ref)}`).sort();
    check(
      '(c) notes.pmn holds them as the left hand, and the right hand is untouched',
      JSON.stringify(pl.map((n) => `${Math.round(n.on / 40)}:${n.midi}`).sort()) === JSON.stringify(expectPmn) &&
        JSON.stringify(keptNotes.key.filter((_, i) => !['l', 'left'].includes(keptNotes.hand[i]))) === JSON.stringify(originalNotes.key.filter((_, i) => !['l', 'left'].includes(originalNotes.hand[i]))),
      `left in the notes: ${pl.map((n) => `${n.on}:${n.midi}`).join(' ')}`,
    );
    check('(c) the sound changed with the notes', kept.soundKey !== original.soundKey, `${original.soundKey} -> ${kept.soundKey}`);
    check('(c) one step of undo, named', /Keep the (upper|lower|extra)? ?staff|Keep/.test(kept.history.undo ?? ''), kept.history.undo);
    const keptHeads = await heads(keptLeft.map((n) => n.ref));
    const normal = keptHeads.every((h) => h && Math.abs(h.h - rightHead.h) < 0.15 * rightHead.h);
    check('(c) drawn at normal size', normal, `heads ${keptHeads.map((h) => (h ? round(h.h, 1) : 'none')).join(' ')} px vs the right hand's ${round(rightHead.h, 1)}`);
    await lineShot(page, kept, 0, 'c3-kept-extra-staff');
    await edited(page, () => undo(page));
    const undone = await now(extraId);
    const undoneNotes = await pmn(extraId);
    const sameSheet = (a, b) => a.svg === b.svg && JSON.stringify(a.notes) === JSON.stringify(b.notes) && JSON.stringify(a.extraStaff) === JSON.stringify(b.extraStaff);
    const sameNotes = (a, b) => JSON.stringify([a.key, a.onMs, a.lenMs, a.hand]) === JSON.stringify([b.key, b.onMs, b.lenMs, b.hand]);
    check('(c) Undo: the sheet exactly as before (the SVG, the notes, the pentagrama extra)', sameSheet(undone, original), undone.svg === original.svg ? 'same SVG' : `SVG ${original.svg.length} -> ${undone.svg.length} chars`);
    check('(c) and notes.pmn and the sound as before', sameNotes(undoneNotes, originalNotes) && undone.soundKey === original.soundKey, `${undone.soundKey}`);
    await lineShot(page, undone, 0, 'c4-undo-keep');
    await edited(page, () => redo(page));
    const redone = await now(extraId);
    check('(c) Redo: the kept staff again, exactly', sameSheet(redone, kept) && sameNotes(await pmn(extraId), keptNotes) && redone.soundKey === kept.soundKey);
    await edited(page, () => undo(page));
    check('(c) and Undo once more gives the original back', sameSheet(await now(extraId), original));

    // A head of the other hand (the right) in the passage: no Staff row.
    await page.keyboard.press('Escape');
    await page.keyboard.press('Escape');
    await page.waitForTimeout(200);
    await clickHead(page, original.notes.find((n) => n.staff === 1 && frameOf(n.ref) > 0).ref);
    await toolbox(page).waitFor();
    check('(c) a right-hand head shows no Staff row (the pentagrama extra is the left hand\'s)', (await toolbox(page).getByTestId('keep-staff').count()) === 0);
    // The other way: a left-hand head inside the passage keeps the left hand's staff.
    await page.keyboard.press('Escape');
    await page.keyboard.press('Escape');
    await page.waitForTimeout(200);
    const leftRef = leftNotes(original).find((n) => frameOf(n.ref) >= original.extraStaff.passages[0].start).ref;
    await clickHead(page, leftRef);
    await toolbox(page).waitFor();
    const textL = await toolbox(page).innerText();
    check('(c) a left-hand head in the passage shows the Staff row with the other rows', (await toolbox(page).getByTestId('keep-staff').count()) === 1 && /Hand/.test(textL), `${leftRef}`);
    await lineShot(page, original, 0, 'c5-left-head-picked', { toolboxToo: true });
    await edited(page, () => toolbox(page).getByTestId('keep-staff').click());
    const lower = await now(extraId);
    check('(c) Keep this staff on the left hand: staff 3 is gone', lower.extraStaff === null && lower.notes.every((n) => n.staff !== 3), `${JSON.stringify(lower.extraStaff)}`);
    const lowerPmn = await pmn(extraId);
    const changedLeft = leftNotes(lower).filter((n, i) => JSON.stringify(n) !== JSON.stringify(leftNotes(original)[i]));
    check(
      '(c) the left hand is unchanged (its notes on the sheet, notes.pmn, the sound)',
      leftNotes(lower).length === leftNotes(original).length && changedLeft.length === 0 && sameNotes(lowerPmn, originalNotes) && lower.soundKey === original.soundKey,
      `${leftNotes(lower).length} left notes, ${changedLeft.length} changed${changedLeft.length ? ` (${JSON.stringify(changedLeft[0])} was ${JSON.stringify(leftNotes(original).find((n) => n.ref === changedLeft[0].ref))})` : ''}; notes.pmn ${sameNotes(lowerPmn, originalNotes) ? 'same' : 'changed'}; sound ${lower.soundKey === original.soundKey ? 'same' : 'changed'}; ${lower.history.undo}`,
    );
    await page.keyboard.press('Escape');
    await lineShot(page, lower, 0, 'c6-kept-left-hand');
    await edited(page, () => undo(page));
    check('(c) Undo: the pentagrama extra back, exactly', sameSheet(await now(extraId), original));
    await page.close();
  }
  writeFileSync(path.join(values.out, 'summary.txt'), failures.length ? failures.join('\n') : 'all passed\n');
} finally {
  await browser.close();
  if (!values.keep) {
    for (const id of made) {
      try {
        appPiece('delete', id);
      } catch (error) {
        console.log(`problem: could not delete ${id}: ${error.message}`);
      }
    }
  }
}

for (const problem of problems) console.log(`problem: ${problem}`);
console.log(failures.length === 0 && problems.length === 0 ? 'all passed' : `${failures.length} failed, ${problems.length} problems`);
process.exit(failures.length === 0 && problems.length === 0 ? 0 : 1);
