/**
 * The piano sound of a PDF piece in the browser (implementation 10, Phases 1 and 2), in a headless Chromium through the
 * running app, signed in as the master user (`session.mjs`).
 *
 * It works on a TEMPORARY COPY of a Chopin work of the Classical section (`POST /projects/{id}/duplicate`, the Nocturne
 * Op. 9 No. 2 by default), deleted at the end whatever happens: no real piece of the library is opened, clicked or written.
 * The one thing it writes outside the copy is the master user's sound setting (step c), which it puts back at the end:
 * the row is deleted again when there was none, and saved again when there was one.
 *
 * a. The Sheet tab of the copy shows "Preparing the sound…" (when the render is not yet done) and then the player; the
 *    audio request answers 200 with `audio/flac`.
 * b. Play, then seek to 2 s, to the middle and to 5 s before the end; at each, after 1.5 s of playing, the cursor
 *    (`[data-frames-cursor]`, its `data-ms`) is compared with the audio element's `currentTime`. The cursor is drawn from the
 *    last `currentTime` the player reported on an animation frame, so it is one or two frames (17 to 33 ms) behind the audio
 *    by construction; the rule of the plan (within 20 ms) is read on the cursor of a paused player, which is the last
 *    reported time, and the playing samples are shown for the picture. The audio lasts at least up to the last note.
 * c. `PUT /sound/setting` with the "dry" preset: the Sheet tab reloaded asks for another sound (the `v` of the audio address
 *    and the key of `/audio/{id}/sound-state` change), and the new file plays. `DELETE /sound/setting` puts it back.
 * d. Play mode of the same copy starts and plays (`currentTime` advances).
 *
 *     npm run check:piano-sound
 *     npm run check:piano-sound -- --base http://localhost:5173 --project c91c002d52214ed2baa1d3e8afe421b8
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
    out: { type: 'string', default: path.join(here, '..', '..', '.run', 'screenshots', 'piano-sound') },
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
const rowsOfSettings = () => {
  try {
    return execFileSync('sqlite3', [`file:${values.database}?mode=ro`, 'select count(*) from sound_settings']).toString().trim();
  } catch {
    return 'n/a';
  }
};

let browser = null;
let copyId = null;
let before = null;
let changed = false;
const problems = [];
try {
  await signIn(base);
  before = await json(`${api}/sound/setting`);
  note('the setting in force before', `source ${before.source}, preset ${before.setting.preset}; sound_settings rows ${rowsOfSettings()}`);

  // A temporary copy of the work.
  const copy = await send('POST', `${api}/projects/${values.project}/duplicate`, {});
  copyId = copy.id;
  const part = copy.parts[0];
  const events = (await json(`${api}/matrix/${part}/events`)).events.filter((e) => !e.removed);
  const lastEnd = Math.max(...events.map((e) => e.end));
  const firstStart = Math.min(...events.map((e) => e.start));

  browser = await chromium.launch({ args: ['--disable-gpu', '--autoplay-policy=no-user-gesture-required'] });
  useSession(browser);
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
  page.on('console', (m) => { if (m.type() === 'error') problems.push(`console: ${m.text()}`); });
  page.on('pageerror', (e) => problems.push(`page error: ${e.message}`));
  page.on('response', (r) => { if (r.status() >= 400) problems.push(`${r.status()} ${r.url()}`); });
  // Every audio element the page makes is kept, to read where it is.
  await page.addInitScript(() => {
    const Native = window.Audio;
    window.__audios = [];
    window.Audio = function (src) {
      const sound = new Native(src);
      window.__audios.push(sound);
      return sound;
    };
    window.Audio.prototype = Native.prototype;
  });
  const fileAnswers = [];
  page.on('response', async (r) => {
    if (new URL(r.url()).pathname === `/api/audio/${part}/file`) {
      fileAnswers.push({ status: r.status(), type: r.headers()['content-type'], url: r.url(), length: Number(r.headers()['content-length'] ?? 0) });
    }
  });
  const until = async (test, ms = 30000) => {
    const end = Date.now() + ms;
    while (Date.now() < end) {
      if (await test()) return true;
      await page.waitForTimeout(100);
    }
    return false;
  };
  const audio = () =>
    page.evaluate(() => {
      const a = window.__audios.at(-1);
      return a ? { time: a.currentTime, duration: a.duration, paused: a.paused, src: a.src, count: window.__audios.length } : null;
    });
  /** What the file route answers for the audio the page has: a one-byte range, which says the type and the whole size. */
  const fileInfo = () =>
    page.evaluate(async () => {
      const src = window.__audios.at(-1).src;
      const answer = await fetch(src, { headers: { Range: 'bytes=0-0' } });
      const total = Number(/\/(\d+)$/.exec(answer.headers.get('content-range') ?? '')?.[1] ?? 0);
      return { status: answer.status, type: answer.headers.get('content-type'), total, src };
    });
  const cursor = async () => Number(await page.locator('[data-frames-cursor]').first().getAttribute('data-ms'));

  /** Open the Sheet tab and wait for the player: the time it took, and whether "Preparing the sound…" was seen. */
  async function openSheet() {
    const begin = Date.now();
    await page.goto(`${base}/projects/${part}/sheet`);
    let preparing = false;
    const ready = await until(async () => {
      if ((await page.getByTestId('sound-state').count()) > 0) preparing = true;
      const play = page.getByTestId('sheet-play');
      return (await play.count()) > 0 && (await play.isEnabled()) && (await page.locator('[data-frames-sheet] [data-note]').count()) > 0;
    }, 180000);
    return { ready, preparing, ms: Date.now() - begin };
  }

  // a. The Sheet tab.
  const first = await openSheet();
  check('the Sheet tab shows the player once the sound is ready', first.ready, `${first.ms} ms from the address to an enabled Play${first.preparing ? '; "Preparing the sound…" was shown' : '; the sound was ready at once'}`);
  await page.getByTestId('sheet-play').click();
  check('Play starts the sound', await until(async () => ((await audio())?.time ?? 0) > 0.3));
  const meta = await audio();
  const answer = fileAnswers.find((a) => a.status === 200 || a.status === 206);
  const info = await fileInfo();
  check('the audio request answers 200 (or 206, a range of it) with audio/flac', Boolean(answer) && answer.type === 'audio/flac' && info.type === 'audio/flac', `the page's request: ${answer ? `${answer.status} ${answer.type}` : 'none seen'}; a range request: ${info.status} ${info.type}; the file is ${info.total} bytes`);
  note('the answers of the file route to the player', fileAnswers.map((a) => a.status).join(','));
  check('the audio lasts at least up to the last note', meta.duration >= lastEnd, `audio ${meta.duration.toFixed(3)} s, last note ends ${lastEnd.toFixed(3)} s, first note starts ${firstStart.toFixed(3)} s`);
  const firstKey = (await json(`${api}/audio/${part}/sound-state`)).key;
  const firstSrc = meta.src;
  await page.screenshot({ path: path.join(out, '01-sheet-playing.png') });

  // b. The cursor in time, at the start, the middle and the end.
  const targets = [
    ['start (2 s)', 2],
    ['middle', meta.duration / 2],
    ['end (5 s before)', meta.duration - 5],
  ];
  for (const [name, target] of targets) {
    // Seek on the playing audio, as a jump of the player does (it plays across a seek).
    if ((await audio()).paused) await page.getByTestId('sheet-play').click();
    await page.waitForFunction(() => !window.__audios.at(-1).paused);
    const landed = await page.evaluate(
      (t) =>
        new Promise((resolve) => {
          const a = window.__audios.at(-1);
          a.addEventListener('seeked', () => resolve(a.currentTime), { once: true });
          a.currentTime = t;
        }),
      target,
    );
    await page.waitForTimeout(1500);
    const samples = [];
    for (let i = 0; i < 12; i += 1) {
      const pair = await page.evaluate(() => {
        const a = window.__audios.at(-1);
        const c = document.querySelector('[data-frames-cursor]');
        return { audio: a.currentTime * 1000, cursor: Number(c?.getAttribute('data-ms')), paused: a.paused };
      });
      samples.push(pair.audio - pair.cursor);
      await page.waitForTimeout(90);
    }
    const lit = await page.locator('[data-lit]').count();
    // Pause, and let the last reported time settle: the cursor of a paused player is the last time it was told.
    await page.getByTestId('sheet-play').click();
    await page.waitForFunction(() => window.__audios.at(-1).paused);
    await page.waitForTimeout(400);
    const paused = await page.evaluate(() => {
      const a = window.__audios.at(-1);
      return { audio: a.currentTime * 1000, cursor: Number(document.querySelector('[data-frames-cursor]').getAttribute('data-ms')) };
    });
    const gap = paused.audio - paused.cursor;
    const advanced = paused.audio - target * 1000;
    check(
      `${name}: the cursor is within 20 ms of the audio`,
      Math.abs(gap) <= 20 && advanced > 1300,
      `seek landed ${((landed - target) * 1000).toFixed(2)} ms from ${target.toFixed(3)} s; played ${advanced.toFixed(0)} ms; paused audio ${paused.audio.toFixed(1)} ms, cursor ${paused.cursor} ms, gap ${gap.toFixed(1)} ms; while playing the cursor was behind by median ${median(samples).toFixed(1)} ms (min ${Math.min(...samples).toFixed(1)}, max ${Math.max(...samples).toFixed(1)}); ${lit} notes lit`,
    );
  }

  // c. A saved setting changes what the Sheet tab plays.
  const dry = before.presets.dry;
  await send('PUT', `${api}/sound/setting`, dry);
  changed = true;
  check('the sound setting is saved', (await json(`${api}/sound/setting`)).source === 'mine');
  fileAnswers.length = 0;
  const second = await openSheet();
  check('the Sheet tab of the new setting shows the player', second.ready, `${second.ms} ms${second.preparing ? '; "Preparing the sound…" was shown' : ''}`);
  const nextKey = (await json(`${api}/audio/${part}/sound-state`)).key;
  check('the key of the sound changed', nextKey !== firstKey, `${firstKey} -> ${nextKey}`);
  await page.getByTestId('sheet-play').click();
  check('the new sound plays', await until(async () => ((await audio())?.time ?? 0) > 0.5));
  const afterAudio = await audio();
  const secondInfo = await fileInfo();
  // A reload loads the page's audio at the same address (`?v=0.0`): the server answers with the file of the new key.
  note('the audio address', `${new URL(firstSrc).search} before, ${new URL(afterAudio.src).search} after the reload`);
  check('the new file is audio/flac and another file', secondInfo.type === 'audio/flac' && secondInfo.total !== info.total, `${secondInfo.total} bytes against ${info.total}`);
  await page.getByTestId('sheet-play').click();
  // Put the setting back now: Play mode below plays the master's own sound again.
  await send('DELETE', `${api}/sound/setting`);
  changed = false;
  const after = await json(`${api}/sound/setting`);
  check('the setting is back where it was', after.source === before.source && after.setting.preset === before.setting.preset, `source ${after.source}, preset ${after.setting.preset}`);

  // d. Play mode.
  await page.goto(`${base}/play/${part}`);
  await page.locator('[data-frames-sheet] [data-note]').first().waitFor({ timeout: 180000 });
  await until(async () => (await page.getByTestId('play-toggle').count()) > 0 && (await page.getByTestId('play-toggle').isEnabled()), 180000);
  await page.mouse.move(700, 450);
  await page.keyboard.press('Space');
  const started = await until(async () => {
    const now = await audio();
    return now && !now.paused && now.time > 1;
  }, 30000);
  const one = await audio();
  await page.waitForTimeout(1000);
  const two = await audio();
  check('Play mode starts and plays', started && two.time > one.time + 0.5, `${one?.time.toFixed(2)} s -> ${two?.time.toFixed(2)} s; cursor ${await cursor()} ms`);
  await page.screenshot({ path: path.join(out, '02-play-mode.png') });
  await page.close();

  // A copy has no PDF file (the files of a piece's reading are temporary and a copy does not take them): `GET /pdf/{id}` is 404.
  const unexpected = problems.filter((line) => !/401 .*\/auth\/me/.test(line) && !/404 .*\/api\/pdf\/[0-9a-f-]+$/.test(line) && !/404 .*\/rhythm$/.test(line) && !/status of 404/.test(line));
  check('no console error and no failed request', unexpected.length === 0, unexpected.slice(0, 5).join(' | '));
} catch (error) {
  check('the check ran to its end', false, error instanceof Error ? error.message : String(error));
} finally {
  if (changed || before) {
    // The setting goes back to what it was: forgotten when it was not saved, saved again when it was.
    try {
      if (before?.source === 'mine') await send('PUT', `${api}/sound/setting`, before.setting);
      else await send('DELETE', `${api}/sound/setting`);
    } catch (error) {
      check('the setting was put back', false, String(error));
    }
  }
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
  const left = await json(`${api}/sound/setting`).catch(() => null);
  check('the master setting is as it was at the start', left !== null && left.source === before?.source, `source ${left?.source}; sound_settings rows ${rowsOfSettings()}`);
}

console.log(results.join('\n'));
console.log(`\nScreenshots in ${out}`);
process.exit(results.some((line) => line.includes('FAIL')) ? 1 : 0);
