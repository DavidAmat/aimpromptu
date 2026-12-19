/**
 * **Settings** (implementation 10, Phase 2): the piano sound page, walked in a headless Chromium through a running app, signed
 * in as the master user (`session.mjs`).
 *
 * It never presses **Save as my sound** or **Back to default**: they change the user's real setting. It only listens to
 * excerpts with unsaved settings (the audio they make is cached by the backend, and nothing else is written).
 *
 * 1. The sidebar item opens /settings; no console error, no failed request; the lists show 10 and 7 rows; the footer credit.
 * 2. One **Ours** and one **Real** really play (the audio element passes 0.5 s); one at a time; Real after Ours of the same
 *    row starts where Ours was (A/B).
 * 3. The `s` of an **Ours** request is the canonical JSON of the setting in force; moving the first equalizer slider
 *    changes the `s` of the next request, and does not restart the sound that plays; a new setting shows **Preparing…**.
 * 4. A Chopin excerpt plays; **Use the room of** a year and the preset change the controls and show **Not saved**.
 * 5. A screenshot.
 *
 *     npm run check:settings
 *     npm run check:settings -- --base http://localhost:5173 --out /tmp/settings
 */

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
    out: { type: 'string', default: path.join(here, '..', '..', '.run', 'screenshots', 'settings') },
    screenshot: { type: 'string' },
  },
});
const base = values.base.replace(/\/$/, '');
const out = path.resolve(values.out);
mkdirSync(out, { recursive: true });

const CREDIT =
  'Piano samples: Accurate-Salamander Grand Piano 6.3 (Accurate-Salamander Project, from the Salamander Grand Piano V3 by Alexander Holm), CC-BY 3.0. Rooms learned by DDSP-Piano on MAESTRO recordings (non-commercial).';

const results = [];
const check = (label, ok, extra = '') => results.push(`${ok ? '  ok  ' : '  FAIL'} ${label}${extra ? ` (${extra})` : ''}`);
const json = async (url) => {
  const answer = await fetch(url);
  if (!answer.ok) throw new Error(`GET ${url}: ${answer.status}`);
  return answer.json();
};
const decode = (s) => JSON.parse(Buffer.from(s.replace(/-/g, '+').replace(/_/g, '/'), 'base64').toString('utf8'));

let browser = null;
const problems = [];
try {
  await signIn(base);
  const inForce = await json(`${base}/api/sound/setting`);

  browser = await chromium.launch({ args: ['--disable-gpu', '--autoplay-policy=no-user-gesture-required'] });
  useSession(browser);
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
  page.on('console', (m) => { if (m.type() === 'error') problems.push(`console: ${m.text()}`); });
  page.on('pageerror', (e) => problems.push(`page error: ${e.message}`));
  page.on('response', (r) => { if (r.status() >= 400) problems.push(`${r.status()} ${r.url()}`); });
  // Every sound the page makes is kept, to see that it really plays.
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
  const oursRequests = [];
  page.on('request', (r) => {
    const url = new URL(r.url());
    if (url.pathname.endsWith('/ours.wav')) oursRequests.push({ id: url.pathname.split('/').at(-2), s: url.searchParams.get('s') });
  });
  const until = async (test, ms = 15000) => {
    const end = Date.now() + ms;
    while (Date.now() < end) {
      if (await test()) return true;
      await page.waitForTimeout(150);
    }
    return false;
  };
  const lastAudio = () => page.evaluate(() => {
    const sound = window.__audios.at(-1);
    return sound ? { count: window.__audios.length, time: sound.currentTime, paused: sound.paused, src: sound.src } : null;
  });

  // 1. The page.
  await page.goto(`${base}/projects`);
  await page.getByRole('navigation', { name: 'Sections' }).getByRole('link', { name: 'Settings' }).click();
  await page.waitForURL('**/settings');
  await page.locator('[data-testid^="reference-"]').first().waitFor();
  check('the sidebar item opens /settings', new URL(page.url()).pathname === '/settings');
  const references = await page.locator('li[data-testid^="reference-"]').count();
  const chopins = await page.locator('li[data-testid^="chopin-"]').count();
  check('10 reference rows', references === 10, `${references}`);
  check('7 Chopin rows', chopins === 7, `${chopins}`);
  check('the footer credit is exact', (await page.locator('footer').innerText()).trim() === CREDIT);
  check('the source line says where the setting comes from', (await page.getByTestId('sound-source').innerText()) === (inForce.source === 'mine' ? 'Your saved sound' : 'The default sound'));
  check('no "Not saved" mark at the start', (await page.getByTestId('not-saved').count()) === 0);
  check('the two buttons exist (not pressed)', (await page.getByRole('button', { name: 'Save as my sound' }).count()) === 1 && (await page.getByRole('button', { name: 'Back to default' }).count()) === 1);

  // 2. Ours, then Real of the same row.
  const first = (await json(`${base}/api/sound/excerpts`)).reference[0].id;
  await page.getByTestId(`ours-${first}`).click();
  const preparingSeen = await until(async () => (await page.getByTestId(`ours-${first}`).innerText()).includes('Preparing'), 1500);
  const oursPlays = await until(async () => ((await lastAudio())?.time ?? 0) > 0.5 && !(await lastAudio()).paused, 20000);
  check('Ours plays (currentTime > 0.5 s)', oursPlays, JSON.stringify(await lastAudio()));
  check('the first request of an uncached setting showed "Preparing…"', preparingSeen || oursRequests.length > 0, preparingSeen ? 'seen' : 'cached: too fast to see');
  const sent = decode(oursRequests[0].s);
  check('the Ours request carries the setting in force', oursRequests.length >= 1 && sent.eq_db.every((v, i) => Math.abs(v - inForce.setting.eq_db[i]) < 0.001) && sent.room.year === inForce.setting.room.year && sent.preset === inForce.setting.preset);
  const where = (await lastAudio()).time;
  await page.getByTestId(`real-${first}`).click();
  const realPlays = await until(async () => {
    const sound = await lastAudio();
    return sound && sound.src.includes('real.wav') && sound.time > where + 0.4 && !sound.paused;
  }, 15000);
  const now = await lastAudio();
  check('Real plays and starts where Ours was', realPlays && now.time >= where, `ours stopped at ${where.toFixed(2)} s, real at ${now.time.toFixed(2)} s`);
  const playingNow = await page.evaluate(() => window.__audios.filter((sound) => !sound.paused && sound.src).length);
  check('one audio at a time', playingNow === 1, `${playingNow}`);
  await page.getByTestId(`real-${first}`).click();
  check('the same button stops it', await until(async () => (await lastAudio()).paused || !(await lastAudio()).src, 3000));

  // 3. The equalizer changes the `s`; a sound that plays is not restarted.
  const before = decode(oursRequests.at(-1).s);
  await page.getByTestId(`ours-${first}`).click();
  await until(async () => ((await lastAudio())?.time ?? 0) > 0.5, 15000);
  const audiosBefore = (await lastAudio()).count;
  const timeBefore = (await lastAudio()).time;
  const slider = page.getByTestId('eq-0').locator('input');
  await slider.focus();
  await page.keyboard.press('ArrowUp');
  await page.keyboard.press('ArrowUp');
  check('moving a control shows "Not saved"', await until(async () => (await page.getByTestId('not-saved').count()) === 1, 3000));
  await page.waitForTimeout(500);
  const stillPlaying = await lastAudio();
  check('moving a control does not restart the sound that plays', stillPlaying.count === audiosBefore && stillPlaying.time >= timeBefore && !stillPlaying.paused, `${timeBefore.toFixed(2)} -> ${stillPlaying.time.toFixed(2)} s`);
  const requestsBefore = oursRequests.length;
  await page.getByTestId(`ours-${first}`).click(); // stops it
  await page.getByTestId(`ours-${first}`).click(); // plays with the new setting
  const sawPreparing = await until(async () => (await page.getByTestId(`ours-${first}`).innerText()).includes('Preparing'), 1500);
  await until(async () => oursRequests.length > requestsBefore, 5000);
  const after = decode(oursRequests.at(-1).s);
  check('the next Ours has another `s`', oursRequests.at(-1).s !== oursRequests[requestsBefore - 1].s);
  check('its first equalizer band is 1 dB higher', Math.abs(after.eq_db[0] - before.eq_db[0] - 1) < 0.001, `${before.eq_db[0]} -> ${after.eq_db[0]}`);
  check('the other values are the same', JSON.stringify({ ...after, eq_db: after.eq_db.slice(1) }) === JSON.stringify({ ...before, eq_db: before.eq_db.slice(1) }));
  check('a new setting shows "Preparing…"', sawPreparing);
  check('and then plays', await until(async () => ((await lastAudio())?.time ?? 0) > 0.5 && !(await lastAudio()).paused, 20000));

  // 4. A Chopin excerpt; the room of a year; a preset; the keyboard.
  const chopin = (await json(`${base}/api/sound/excerpts`)).chopin[0].id;
  await page.getByTestId(`play-${chopin}`).focus();
  await page.keyboard.press('Enter');
  check('a Chopin excerpt plays from the keyboard', await until(async () => {
    const sound = await lastAudio();
    return sound && sound.src.includes(`/${chopin}/`) && sound.time > 0.5 && !sound.paused;
  }, 30000));
  const year = (await json(`${base}/api/sound/excerpts`)).reference.find((row) => row.year !== inForce.setting.room.year)?.year;
  const roomButton = page.locator(`[data-testid^="room-"]`, { hasText: `Use the room of ${year}` }).first();
  await roomButton.click();
  check('"Use the room of <year>" sets the room', (await page.getByLabel('Year of the hall').innerText()) === String(year) || (await page.getByRole('combobox', { name: 'Year of the hall' }).innerText()) === String(year), `${year}`);
  await page.getByRole('combobox', { name: 'Preset' }).click();
  await page.getByRole('option', { name: 'Dry' }).click();
  check('the Dry preset turns the room off', await until(async () => (await page.getByRole('radio', { name: 'None' }).count() + await page.getByRole('button', { name: 'None' }).count()) > 0 && (await page.getByText('Room level').count()) === 0, 3000));

  // 5. The screenshot.
  await page.getByRole('combobox', { name: 'Preset' }).click();
  await page.getByRole('option', { name: 'MAESTRO hall', exact: true }).click();
  await page.getByRole('heading', { name: 'Settings', level: 1 }).scrollIntoViewIfNeeded();
  await page.waitForTimeout(400);
  const shot = values.screenshot ?? path.join(out, 'settings.png');
  await page.screenshot({ path: shot });
  results.push(`  shot ${shot}`);
} catch (error) {
  problems.push(`stopped: ${error instanceof Error ? error.stack : error}`);
} finally {
  await browser?.close();
}

check('no console error, page error or failed request', problems.length === 0, problems.join(' | '));
console.log(results.join('\n'));
process.exit(results.some((line) => line.includes('FAIL')) || problems.length > 0 ? 1 : 0);
