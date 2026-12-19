/**
 * The tempo of a PDF piece and its sound in segments (implementation 10, Phase 3), in a headless Chromium through the running
 * app, signed in as the master user (`session.mjs`).
 *
 * It works on a TEMPORARY COPY of a Chopin work of the Classical section (`POST /projects/{id}/duplicate`, the Nocturne Op. 9
 * No. 2 by default), deleted at the end whatever happens: no real piece of the library is opened, clicked or written. The one
 * other thing it writes is the tempo of that copy (`piece_tempos`), which goes with the copy; the rows of the table before and
 * after are counted.
 *
 * a. No saved tempo: the Sheet tab shows a preview (the line that says so, a lighter band of 10 s on the bar, the bar's total is
 *    the length of the score), playing stops at 10 s with no stall, and a click on the bar past 10 s is refused.
 * b. Typing 0.5 in the speed field: a new preview is playable within a few seconds, and the bar's total doubles.
 * c. Save: the tempo is kept, the whole piece is rendered in segments, the lighter band grows ahead of the playhead, and
 *    playing from the start crosses two joins of segments with no stall (the segments are scheduled exactly 10 s apart on the
 *    audio clock, and the position advances as the wall clock does).
 * d. After seeks the cursor of the staves is within 20 ms of the audio clock.
 * e. A jump far ahead of what is made (tempo 0.25, right after Save) plays from there within a few seconds.
 * f. After a reload the piece plays at once: its segments come back from the browser's cache (no transfer).
 * g. Changing the speed field of a piece with a saved tempo goes back to a preview until Save.
 * h. No console error or failed request; the copy and its tempo rows are deleted.
 *
 *     npm run check:tempo
 *     npm run check:tempo -- --base http://localhost:5173 --project c91c002d52214ed2baa1d3e8afe421b8
 */

import { execFileSync } from 'node:child_process';
import { mkdirSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { parseArgs } from 'node:util';
import { chromium } from 'playwright';
import { signIn, useSession } from './session.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
const { values } = parseArgs({
  options: {
    base: { type: 'string', default: 'http://localhost:5173' },
    out: { type: 'string', default: path.join(here, '..', '..', '.run', 'screenshots', 'tempo') },
    project: { type: 'string', default: 'c91c002d52214ed2baa1d3e8afe421b8' },
    database: { type: 'string', default: '/mnt/ssd2/aimpromptu/.database/aitu.sqlite' },
  },
});
const base = values.base.replace(/\/$/, '');
const api = `${base}/api`;
const out = path.resolve(values.out);
mkdirSync(out, { recursive: true });

const results = [];
const check = (label, ok, extra = '') => results.push(`${ok ? '  ok  ' : '  FAIL'} ${label}${extra ? ` (${extra})` : ''}`);
const note = (label, extra) => results.push(`  info ${label} (${extra})`);
const json = async (url, init) => {
  const answer = await fetch(url, init);
  if (!answer.ok) throw new Error(`${init?.method ?? 'GET'} ${url}: ${answer.status} ${await answer.text()}`);
  return answer.status === 204 ? null : answer.json();
};
const send = (method, url, body) =>
  json(url, { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body ?? {}) });
const median = (xs) => [...xs].sort((a, b) => a - b)[Math.floor(xs.length / 2)];
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const sqlite = (query) => {
  try {
    return execFileSync('sqlite3', [`file:${values.database}?mode=ro`, query]).toString().trim();
  } catch {
    return 'n/a';
  }
};

let browser = null;
let copyId = null;
let rowsBefore = 'n/a';
const problems = [];
try {
  await signIn(base);
  rowsBefore = sqlite('select count(*) from piece_tempos');
  note('rows of piece_tempos before', rowsBefore);

  // A temporary copy of the work.
  const copy = await send('POST', `${api}/projects/${values.project}/duplicate`, {});
  copyId = copy.id;
  const part = copy.parts[0];

  browser = await chromium.launch({ args: ['--disable-gpu', '--autoplay-policy=no-user-gesture-required'] });
  useSession(browser);
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
  page.on('console', (m) => { if (m.type() === 'error') problems.push(`console: ${m.text()}`); });
  page.on('pageerror', (e) => problems.push(`page error: ${e.message}`));
  page.on('response', (r) => { if (r.status() >= 400) problems.push(`${r.status()} ${r.url()}`); });
  await page.addInitScript(() => {
    window.__aituDebug = true; // the player hands its clock and its schedule to the page
    performance.setResourceTimingBufferSize(20000); // the dev server sends hundreds of modules: keep the entries of the segments
  });
  const requests = [];
  page.on('request', (r) => requests.push(r.url()));

  const until = async (test, ms = 30000, step = 50) => {
    const end = Date.now() + ms;
    while (Date.now() < end) {
      if (await test()) return true;
      await page.waitForTimeout(step);
    }
    return false;
  };
  /** The player's clock and schedule, with the moment of the page at which they were read (one call: no skew). */
  const engine = () => page.evaluate(() => { const e = window.__aituEngine?.debug(); return e ? { ...e, at: performance.now() } : null; });
  /** The bar: its total and its position (seconds of audio) and the lighter bands (seconds of audio). */
  const bar = () =>
    page.evaluate(() => {
      const slider = document.querySelector('[aria-label="Position in the piece"]');
      if (!slider) return null;
      return {
        total: Number(slider.getAttribute('aria-valuemax')),
        now: Number(slider.getAttribute('aria-valuenow')),
        bands: [...document.querySelectorAll('.scrub-buffered')].map((b) => [Number(b.dataset.from), Number(b.dataset.to)]),
      };
    });
  const cursor = async () => Number(await page.locator('[data-frames-cursor]').first().getAttribute('data-ms'));
  const playEnabled = async () => {
    const play = page.getByTestId('sheet-play');
    return (await play.count()) > 0 && (await play.isEnabled());
  };
  const speedInput = () => page.getByTestId('sheet-speed');
  const setSpeed = async (value) => {
    const input = speedInput();
    await input.click();
    await input.fill(String(value));
    await input.press('Enter');
  };
  /** A click on the bar at a fraction of its width (a real seek by the user). */
  const clickBar = async (fraction) => {
    // The page follows the sound as it plays: bring the bar back into view before clicking it.
    await page.locator('[aria-label="Position in the piece"]').scrollIntoViewIfNeeded();
    const box = await page.locator('[aria-label="Position in the piece"]').boundingBox();
    await page.mouse.click(box.x + box.width * fraction, box.y + box.height / 2);
  };
  const pause = async () => {
    if ((await engine())?.mode !== 'paused') await page.getByTestId('sheet-play').click();
    await until(async () => (await engine())?.mode === 'paused', 5000);
  };
  const seconds = (ms) => (ms / 1000).toFixed(2);

  // a. No saved tempo: a preview.
  const opened = Date.now();
  await page.goto(`${base}/projects/${part}/sheet`);
  await until(async () => (await page.locator('[data-frames-sheet] [data-note]').count()) > 0, 180000);
  check('the Sheet tab of the copy has no saved tempo', (await json(`${api}/audio/${part}/sound-tempo`)).tempo === null);
  const ready = await until(async () => (await playEnabled()) && (await bar())?.bands.length > 0, 180000);
  check('the preview of the first 10 s is playable', ready, `${Date.now() - opened} ms from the address to an enabled Play`);
  const preview = await page.getByTestId('sound-preview').textContent().catch(() => null);
  check('one short line says the preview plays the first 10 s and Save the whole piece', /first 10 s/.test(preview ?? '') && /Save/.test(preview ?? ''), JSON.stringify(preview));
  const one = await bar();
  const scoreSeconds = one.total; // tempo 1: the audio's seconds are the score's
  note('the bar at tempo 1', `total ${seconds(scoreSeconds * 1000)} s, bands ${JSON.stringify(one.bands)}`);
  check('the lighter band of the bar is the first 10 s', one.bands.length === 1 && one.bands[0][0] === 0 && Math.abs(one.bands[0][1] - 10) < 0.01, JSON.stringify(one.bands));
  check('the bar spans the whole piece in a preview', scoreSeconds > 30, `${scoreSeconds.toFixed(2)} s`);
  await page.screenshot({ path: path.join(out, '01-preview.png') });
  const startedAt = Date.now();
  await page.getByTestId('sheet-play').click();
  check('Play starts the sound', await until(async () => ((await engine())?.position ?? 0) > 0.5, 10000));
  const stopped = await until(async () => (await engine())?.mode === 'paused', 20000, 100);
  const stoppedAfter = Date.now() - startedAt;
  const atStop = await engine();
  check('playback stops at 10 s of audio', stopped && Math.abs(atStop.position - 10) < 0.15, `position ${atStop?.position.toFixed(3)} s after ${stoppedAfter} ms of the wall clock`);
  check('the preview played with no stall', atStop.stalls === 0, `${atStop.stalls} stalls`);
  await clickBar(0.8);
  await page.waitForTimeout(300);
  const refused = await engine();
  check('a click on the bar past 10 s is refused', refused.position <= 10.001, `position ${refused.position.toFixed(3)} s after a click at 80 % of the bar`);

  // b. Another tempo: a new preview.
  const typed = Date.now();
  await setSpeed(0.5);
  const half = await until(async () => {
    const b = await bar();
    return (await playEnabled()) && b && Math.abs(b.total - 2 * scoreSeconds) < 0.05 && b.bands.length > 0 && (await page.getByTestId('sound-state').count()) === 0;
  }, 30000, 25);
  const previewMs = Date.now() - typed;
  const doubled = await bar();
  check('a new preview at 0.5 is playable within 4 s', half && previewMs <= 4000, `${previewMs} ms from Enter`);
  check('the total of the bar doubles (2:00 shows 4:00)', Math.abs(doubled.total - 2 * scoreSeconds) < 0.05, `${seconds(scoreSeconds * 1000)} s -> ${doubled.total.toFixed(2)} s`);
  check('the preview band is again the first 10 s', doubled.bands.length === 1 && Math.abs(doubled.bands[0][1] - 10) < 0.01, JSON.stringify(doubled.bands));
  check('Save is enabled for a tempo that is not saved', await page.getByTestId('sheet-save-tempo').isEnabled());
  const plan = await json(`${api}/audio/${part}/sound-plan?tempo=0.5`);
  check('the segments of a preview: only segment 0 is made', plan.preview === true && plan.ready.length >= 1 && plan.ready[0] === 0 && plan.playableSeconds === 10, `ready ${JSON.stringify(plan.ready)} of ${plan.segmentCount}, ${plan.totalSeconds.toFixed(1)} s of audio`);
  await page.screenshot({ path: path.join(out, '02-preview-half.png') });

  // c. Save: the whole piece, in segments.
  await page.getByTestId('sheet-save-tempo').click();
  const savedAt = Date.now();
  check('Save shows the tempo as saved', await until(async () => /Saved/.test((await page.getByTestId('sheet-save-tempo').textContent()) ?? ''), 8000));
  check('the tempo is kept for the piece', (await json(`${api}/audio/${part}/sound-tempo`)).tempo === 0.5);
  const growth = [];
  await page.getByTestId('sheet-play').click();
  const samples = [];
  const joins = [];
  let last = null;
  const start = Date.now();
  let firstSampleAt = null;
  // Play from the start across the joins at 10 s and 20 s.
  while (Date.now() - start < 26000) {
    const e = await engine();
    const b = await bar();
    const c = await cursor();
    const now = Date.now();
    if (e && b) {
      firstSampleAt ??= Date.now();
      samples.push({ wall: e.at, position: e.position, band: Math.max(0, ...b.bands.map((x) => x[1])), cursor: c, mode: e.mode, total: b.total });
      if (growth.length === 0 || growth[growth.length - 1] !== samples.at(-1).band) growth.push(samples.at(-1).band);
      if (last !== null && last.position < 10 && e.position >= 10) joins.push(10);
      if (last !== null && last.position < 20 && e.position >= 20) joins.push(20);
      last = e;
    }
    if (e && e.position >= 22.5) break;
    await page.waitForTimeout(120);
  }
  const final = await engine();
  check('the bar shows the segments as they come (the band grows to the whole piece)', growth.length >= 1 && growth.at(-1) >= doubled.total - 0.01, `band ends: ${growth.map((x) => x.toFixed(1)).join(' -> ')} s of ${doubled.total.toFixed(1)}; the first sample was read ${firstSampleAt - savedAt} ms after Save`);
  const ahead = samples.filter((s) => s.position > 1 && s.position < 21).map((s) => s.band - s.position);
  check('the lighter band is ahead of the playhead', ahead.length > 0 && Math.min(...ahead) > 5, `at least ${Math.min(...ahead).toFixed(1)} s ahead over ${ahead.length} samples`);
  check('playback crosses the joins at 10 s and 20 s', joins.includes(10) && joins.includes(20) && final.position >= 22.4, `joins seen ${JSON.stringify(joins)}, now at ${final.position.toFixed(2)} s`);
  check('no stall at the joins', final.stalls === 0, `${final.stalls} stalls`);
  let worstStep = 0;
  for (let i = 1; i < samples.length; i += 1) {
    const dp = samples[i].position - samples[i - 1].position;
    const dw = (samples[i].wall - samples[i - 1].wall) / 1000; // both read on the page's own clock
    worstStep = Math.max(worstStep, Math.abs(dp - dw));
    if (dp < -0.001) worstStep = Infinity;
  }
  check('the position advances as the wall clock does, never back', worstStep < 0.15, `worst difference ${worstStep.toFixed(3)} s between two samples`);
  const schedule = final.scheduled.slice().sort((a, b) => a.index - b.index);
  const exact = schedule.every((item, i) => i === 0 || Math.abs(item.when - schedule[i - 1].when - 10) < 1e-6 || item.index !== schedule[i - 1].index + 1);
  note('the segments scheduled on the audio clock', JSON.stringify(schedule.map((s) => `${s.index}@${s.when.toFixed(4)}`)));
  check('the segments are scheduled exactly 10 s apart', schedule.length >= 2 && exact);
  const playingGap = samples.filter((s) => s.mode === 'playing').map((s) => s.position * 0.5 * 1000 - s.cursor);
  note('while playing the cursor is behind the audio clock by', `median ${median(playingGap).toFixed(1)} ms (min ${Math.min(...playingGap).toFixed(1)}, max ${Math.max(...playingGap).toFixed(1)}): one or two frames`);
  await page.screenshot({ path: path.join(out, '03-playing-saved.png') });

  // d. The cursor after seeks.
  for (const fraction of [0.1, 0.5, 0.93]) {
    await clickBar(fraction);
    await page.waitForTimeout(1800);
    const before = await engine();
    await pause();
    await page.waitForTimeout(400);
    const e = await engine();
    const b = await bar();
    const c = await cursor();
    const gap = e.position * 0.5 * 1000 - c;
    const target = fraction * b.total;
    check(
      `after a seek to ${(fraction * 100).toFixed(0)} % the cursor is within 20 ms of the audio clock`,
      Math.abs(gap) <= 20 && e.position - target > 1.2,
      `target ${target.toFixed(2)} s, played ${(e.position - target).toFixed(2)} s, audio clock ${e.position.toFixed(3)} s = ${(e.position * 500).toFixed(1)} ms of score, cursor ${c} ms, gap ${gap.toFixed(1)} ms; ${before.stalls} stalls`,
    );
    await page.getByTestId('sheet-play').click();
    await page.waitForTimeout(150);
  }
  await pause();

  // e. A jump far ahead of what is made.
  await setSpeed(0.25);
  await until(async () => {
    const b = await bar();
    return (await playEnabled()) && b && Math.abs(b.total - 4 * scoreSeconds) < 0.05 && b.bands.length > 0;
  }, 30000, 25);
  await page.getByTestId('sheet-save-tempo').click();
  await page.getByTestId('sheet-play').click();
  const jumpAt = Date.now();
  await clickBar(0.9);
  const wanted = 0.9 * 4 * scoreSeconds;
  const landed = await until(async () => {
    const e = await engine();
    return e && e.mode === 'playing' && e.position > wanted + 0.4;
  }, 30000, 50);
  const jumpMs = Date.now() - jumpAt;
  const afterJump = await engine();
  check('a jump to 90 % right after Save plays from there within a few seconds', landed && jumpMs <= 8000, `${jumpMs} ms to be playing at ${afterJump?.position.toFixed(2)} s (asked ${wanted.toFixed(2)} s)`);
  await pause();
  const quarter = await json(`${api}/audio/${part}/sound-tempo`);
  check('the saved tempo is now 0.25', quarter.tempo === 0.25, JSON.stringify(quarter));
  await until(async () => {
    const full = await json(`${api}/audio/${part}/sound-plan?tempo=0.25`);
    return full.ready.length === full.segmentCount;
  }, 120000, 500);
  const fullPlan = await json(`${api}/audio/${part}/sound-plan?tempo=0.25`);
  note('the whole piece at 0.25', `${fullPlan.segmentCount} segments, ${fullPlan.totalSeconds.toFixed(1)} s of audio, ready ${fullPlan.ready.length}`);

  // f. A reload: the piece plays at once, from the browser's cache. (It was played from its start for a moment first, so that the
  // first segments were fetched and kept by the browser.)
  await clickBar(0);
  await page.getByTestId('sheet-play').click();
  await until(async () => ((await engine())?.position ?? 0) > 1.5, 10000);
  await pause();
  const reloaded = Date.now();
  await page.reload();
  const again = await until(async () => (await playEnabled()) && (await bar())?.bands.length > 0, 60000, 25);
  const readyMs = Date.now() - reloaded;
  check('after a reload Play is enabled at once', again && readyMs <= 8000, `${readyMs} ms from the reload`);
  check('the speed field shows the saved tempo and Save says so', (await speedInput().inputValue()) === '0.25' && /Saved/.test((await page.getByTestId('sheet-save-tempo').textContent()) ?? ''));
  const playStart = Date.now();
  await page.getByTestId('sheet-play').click();
  const going = await until(async () => ((await engine())?.position ?? 0) > 0.3, 10000, 25);
  check('it starts playing at once', going, `${Date.now() - playStart} ms from the click to 0.3 s`);
  const transfers = await page.evaluate(() =>
    performance.getEntriesByType('resource').filter((r) => /\/sound\/[0-9a-f]+\/\d+\.flac/.test(r.name)).map((r) => ({ name: r.name.split('/').slice(-2).join('/'), transfer: r.transferSize, duration: Math.round(r.duration) })),
  );
  check('the segments come from the cache of the browser (no transfer)', transfers.length > 0 && transfers.every((t) => t.transfer === 0), JSON.stringify(transfers));
  await pause();

  // g. Another speed than the saved one: a preview again.
  await setSpeed(0.8);
  await until(async () => (await page.getByTestId('sound-preview').count()) > 0 && (await playEnabled()), 30000, 25);
  const other = await bar();
  check('another speed is a preview again, with Save enabled', (await page.getByTestId('sound-preview').count()) > 0 && other.bands.length === 1 && Math.abs(other.bands[0][1] - 10) < 0.01 && (await page.getByTestId('sheet-save-tempo').isEnabled()), JSON.stringify(other.bands));
  await setSpeed(0.25);
  await until(async () => (await page.getByTestId('sound-preview').count()) === 0 && (await bar())?.bands.some((b) => b[1] > 100), 30000, 25);
  check('back at the saved speed the whole piece plays and Save says Saved', (await page.getByTestId('sound-preview').count()) === 0 && /Saved/.test((await page.getByTestId('sheet-save-tempo').textContent()) ?? ''));
  await page.screenshot({ path: path.join(out, '04-saved.png') });
  await page.close();

  const unexpected = problems.filter((line) => !/401 .*\/auth\/me/.test(line) && !/404 .*\/api\/pdf\/[0-9a-f-]+$/.test(line) && !/404 .*\/rhythm$/.test(line) && !/status of 404/.test(line));
  check('no console error and no failed request', unexpected.length === 0, unexpected.slice(0, 5).join(' | '));
} catch (error) {
  check('the check ran to its end', false, error instanceof Error ? error.stack ?? error.message : String(error));
} finally {
  if (copyId) {
    try {
      await fetch(`${api}/projects/${copyId}`, { method: 'DELETE' });
      const gone = await fetch(`${api}/projects/${copyId}`);
      check('the temporary copy is deleted', gone.status === 404, `${gone.status}`);
    } catch (error) {
      check('the temporary copy is deleted', false, String(error));
    }
  }
  if (browser) await browser.close();
  const rowsAfter = sqlite('select count(*) from piece_tempos');
  check('the table piece_tempos holds the rows it held before', rowsAfter === rowsBefore, `${rowsBefore} before, ${rowsAfter} after`);
}

console.log(results.join('\n'));
console.log(`\nScreenshots in ${out}`);
process.exit(results.some((line) => line.includes('FAIL')) ? 1 : 0);
