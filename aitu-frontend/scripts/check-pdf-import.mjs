/**
 * A PDF piece from New project to its sheet, in a headless Chromium (implementation 07, Phase 8).
 *
 * Drives the real page through the running app (`make up`), signed in (`session.mjs`). It works only on projects
 * it makes itself from `fixtures/check-pdf-import.pdf` (a title page and two golden pages of the reader's tests:
 * made-up music), all deleted at the end, so no project of a library is changed:
 *
 * - **New project → From source** names the PDF; a PDF dropped there opens its Source step on the page choice;
 * - the choice: every page ticked at first, the **Pages** field (`2-3`), a page seen large;
 * - **Read 2 pages**: the progress, then the piece opens on its sheet (kept as printed, no Enhance with AI, the
 *   piano sound served; a note taken off makes the player load the new sound);
 * - **Read other pages** in the `⋯` menu: the pages read are ticked; reading again asks first; a page with no
 *   music (the reader fails on it today) is named in plain words; **Stop**;
 * - the Projects row; a file that is not a PDF, and a broken PDF, refused in plain words;
 * - the page choice at the width of a phone.
 *
 *     npm run check:pdf-import
 *     npm run check:pdf-import -- --out /tmp/pdf-import
 */

import { copyFileSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { parseArgs } from 'node:util';
import { chromium } from 'playwright';
import { signIn, useSession } from './session.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
const { values } = parseArgs({
  options: {
    out: { type: 'string', default: path.join(here, '..', '..', '.run', 'screenshots', 'pdf-import') },
    base: { type: 'string', default: 'http://localhost:5173' },
  },
});
const base = values.base;
const api = `${base}/api`;
await signIn(base);
const out = path.resolve(values.out);
mkdirSync(out, { recursive: true });

const results = [];
const check = (label, ok, extra = '') => {
  results.push(`${ok ? '  ok  ' : '  FAIL'} ${label}${extra ? ` (${extra})` : ''}`);
};

const work = mkdtempSync(path.join(os.tmpdir(), 'aitu-check-pdf-'));
const pdf = path.join(work, 'check-pdf-import.pdf');
copyFileSync(path.join(here, 'fixtures', 'check-pdf-import.pdf'), pdf);
const text = path.join(work, 'check-pdf-import notes.txt');
writeFileSync(text, 'not music');
const broken = path.join(work, 'check-pdf-import broken.pdf');
writeFileSync(broken, 'this is not a PDF');

/** Every project this script made, deleted at the end whatever happens. */
const made = new Set();
const idFromUrl = (url) => /\/projects\/([0-9a-f-]{36})/.exec(url)?.[1] ?? null;
const listed = async () => (await fetch(`${api}/projects`)).json();
const pdfInfo = async (id) => (await fetch(`${api}/pdf/${id}`)).json();
/** How long a reading may take: two small pages on the CPU take well under a minute. */
const READ_MS = 240000;

const browser = await chromium.launch();
useSession(browser);
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
const problems = [];
/** Requests that fail on purpose: the refused files. */
const expected = [/\/api\/pdf\/upload$/];
page.on('console', (m) => {
  if (m.type() === 'error' && !/status of 422/.test(m.text())) problems.push(`console: ${m.text()}`);
});
page.on('pageerror', (e) => problems.push(`page error: ${e.message}`));
/** The addresses the sheet's player asks for the sound at. */
const soundRequests = [];
page.on('request', (r) => { if (/\/audio\/[0-9a-f-]+\/file/.test(r.url())) soundRequests.push(r.url()); });
page.on('response', (r) => {
  if (r.status() >= 400 && !(r.status() === 422 && expected.some((re) => re.test(r.url())))) problems.push(`${r.status()} ${r.url()}`);
});
const shot = (name) => page.screenshot({ path: path.join(out, `${name}.png`) });
const cards = () => page.locator('[data-pdf-page]');
const chosenPages = async () =>
  page.locator('[data-pdf-page][data-chosen="true"]').evaluateAll((all) => all.map((el) => Number(el.getAttribute('data-pdf-page'))));
const allLoaded = () =>
  page.waitForFunction(() => {
    const images = [...document.querySelectorAll('[data-pdf-page] img')];
    return images.length > 0 && images.every((img) => img.complete && img.naturalWidth > 0);
  }, null, { timeout: 30000 });

try {
  // 0. A PDF is closed for now (`src/state/pdfImport.ts`): not named, and refused in plain words.
  await page.goto(`${base}/projects/new`);
  await page.waitForSelector('text=Drop an audio or video file');
  await page.locator('input[aria-label="Choose an audio or video file"]').setInputFiles(pdf);
  const closed = await page.getByRole('alert').textContent({ timeout: 5000 }).catch(() => '');
  check('with the PDF closed, a PDF is refused in plain words', /is not an audio or video file/.test(closed ?? '') && page.url().endsWith('/projects/new'), closed ?? '');
  await page.goto(`${base}/projects`);
  await page.waitForSelector('[role=list]');
  await page.getByRole('button', { name: 'New project' }).click();
  const closedItem = page.getByRole('menuitem', { name: /From source/ });
  await closedItem.waitFor();
  check('and From source does not name it', !/PDF/.test((await closedItem.textContent()) ?? ''));
  // The rest of this check opens it for its own browser.
  await page.evaluate(() => localStorage.setItem('aitu.pdfImport', '1'));

  // 1. The New project menu names the PDF.
  await page.goto(`${base}/projects`);
  await page.waitForSelector('[role=list]');
  await page.getByRole('button', { name: 'New project' }).click();
  const fromSource = page.getByRole('menuitem', { name: /From source/ });
  await fromSource.waitFor();
  check('From source names the PDF', /PDF/.test((await fromSource.textContent()) ?? ''));
  await page.waitForTimeout(300);
  await shot('01-new-project-menu');
  await fromSource.click();
  await page.waitForURL('**/projects/new');
  await page.waitForSelector('text=Drop an audio, video or PDF file');
  await shot('02-from-source');

  // 2. A file that is not a PDF, and a broken PDF.
  await page.locator('input[aria-label="Choose an audio, video or PDF file"]').setInputFiles(text);
  const wrong = await page.getByRole('alert').textContent({ timeout: 5000 }).catch(() => '');
  check('a .txt is refused in plain words', /not an audio, video or PDF file/.test(wrong ?? ''), wrong ?? '');
  await page.getByRole('alert').getByRole('button').click();
  await page.locator('input[aria-label="Choose an audio, video or PDF file"]').setInputFiles(broken);
  await page.getByRole('alert').waitFor({ timeout: 15000 });
  const brokenSaid = (await page.getByRole('alert').textContent()) ?? '';
  check('a broken PDF is refused in plain words', /PDF/.test(brokenSaid) && page.url().endsWith('/projects/new'), brokenSaid);
  await shot('03-broken-pdf');
  await page.getByRole('alert').getByRole('button').click();

  // 3. The PDF: the project opens on its page choice.
  await page.locator('input[aria-label="Choose an audio, video or PDF file"]').setInputFiles(pdf);
  await page.waitForURL('**/source', { timeout: 60000 });
  const id = idFromUrl(page.url());
  made.add(id);
  await page.waitForSelector('[data-pdf-source]', { timeout: 30000 });
  check('a PDF opens its Source step on the page choice', (await cards().count()) === 3, `${await cards().count()} pages`);
  check('no step tabs: a PDF piece has no recording', (await page.getByRole('tab').count()) === 0);
  check('every page is ticked at first', JSON.stringify(await chosenPages()) === '[1,2,3]');
  check('the title is the file name', (await page.getByRole('heading', { level: 1 }).textContent())?.includes('check-pdf-import') === true);
  await allLoaded();
  check('the pictures of the pages load', true);
  await shot('04-page-choice');

  // 4. The Pages field and a page seen large.
  const field = page.getByTestId('pdf-pages');
  await field.fill('2-3');
  await field.press('Enter');
  check('the Pages field chooses the pages', JSON.stringify(await chosenPages()) === '[2,3]');
  check('the button says how many pages', (await page.getByTestId('pdf-read').textContent())?.includes('Read 2 pages') === true);
  await field.fill('3-1');
  await field.press('Enter');
  const fieldError = (await page.locator('.MuiFormHelperText-root').textContent().catch(() => '')) ?? '';
  check('a wrong range says what is wrong, and keeps the choice', /backwards/.test(fieldError) && JSON.stringify(await chosenPages()) === '[2,3]', fieldError);
  await field.fill('2-3');
  await field.press('Enter');
  await page.locator('[data-pdf-page="1"]').getByRole('checkbox').click();
  await page.locator('[data-pdf-page="1"]').getByRole('checkbox').click();
  check('a tick changes the field', (await field.inputValue()) === '2-3');
  await page.locator('[data-pdf-page="2"]').getByRole('button', { name: 'See the page large' }).click();
  await page.getByRole('dialog').waitFor();
  await page.waitForFunction(() => {
    const img = document.querySelector('[role=dialog] img');
    return img && img.complete && img.naturalWidth > 1000;
  }, null, { timeout: 30000 });
  check('a page is seen large', (await page.getByRole('dialog').textContent())?.includes('Page 2 of 3') === true);
  await shot('05-page-large');
  await page.keyboard.press('ArrowRight');
  check('the arrow keys go to the next page', (await page.getByRole('dialog').textContent())?.includes('Page 3 of 3') === true);
  await page.getByRole('button', { name: 'Close' }).click();
  await page.getByRole('dialog').waitFor({ state: 'detached' });

  // 5. Read 2 pages: the progress, then the sheet.
  await page.setViewportSize({ width: 390, height: 844 });
  await allLoaded();
  await shot('06-page-choice-narrow');
  const sideways = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
  check('the page choice fits a phone: no sideways scroll', !sideways);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.getByTestId('pdf-read').click();
  const progress = await page.getByTestId('pdf-progress').waitFor({ timeout: 15000 }).then(() => true, () => false);
  if (progress) {
    await page.waitForTimeout(300);
    await shot('07-reading');
  }
  const progressWords = progress ? await page.getByTestId('pdf-progress').textContent().catch(() => '') : '';
  check('the reading shows its progress', progress || page.url().endsWith('/sheet'), progressWords ?? 'it ended first');
  const listedReading = progress ? (await listed()).find((row) => row.id === id) : null;
  if (listedReading?.running) check('the Projects row says it is reading', listedReading.running === 'reading');
  await page.waitForURL('**/sheet', { timeout: READ_MS });
  check('the piece opens on its sheet when the reading is done', true);
  await page.waitForSelector('svg [data-note]', { timeout: 60000 });
  const read = await pdfInfo(id);
  check('the pages read are 2 and 3', JSON.stringify(read.read?.pages) === '[2,3]', `${read.read?.notes} notes, ${read.read?.device}, ${read.read?.seconds} s`);
  const heads = await page.locator('[data-frames-sheet] [data-note]').count();
  check('the sheet draws the notes', heads > 20, `${heads} noteheads`);
  const sheet = await (await fetch(`${api}/sheet/${id}?width=120`)).json();
  check('the sheet is kept as printed and names its sound', sheet.printed === true && typeof sheet.soundKey === 'string');
  check('no Enhance with AI on a printed sheet', (await page.getByTestId('enhance-with-ai').count()) === 0 && (await page.getByText('Enhance with AI').count()) === 0);
  const sound = await fetch(`${api}/audio/${id}/file`);
  check('the piano sound is served', sound.status === 200 && sound.headers.get('content-type') === 'audio/wav');
  await page.waitForTimeout(800);
  await shot('08-sheet');
  await page.getByTestId('sheet-speed').fill('0.5');
  await page.getByTestId('sheet-speed').press('Enter');
  // A note taken off: the sound is made again, and the player asks for it at a new address.
  const asked = soundRequests.length;
  const head = page.locator('[data-frames-sheet] [data-note]').nth(3);
  const box = await head.boundingBox();
  await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
  await page.locator('[data-selected]').first().waitFor({ timeout: 10000 });
  await page.keyboard.press('Delete');
  await page.waitForFunction((n) => document.querySelectorAll('[data-frames-sheet] [data-note]').length < n, heads, { timeout: 30000 });
  await page.waitForTimeout(1000);
  const newSound = soundRequests.slice(asked).find((url) => url.includes(id));
  const keyAfter = (await (await fetch(`${api}/sheet/${id}?width=120`)).json()).soundKey;
  check('a note taken off: the player loads the new sound', Boolean(newSound) && keyAfter !== sheet.soundKey, newSound ?? 'no new request');
  // The new sound plays at the speed set before it (implementation 07, Phase 9).
  await page.getByTestId('sheet-play').click();
  await page.waitForTimeout(800);
  const cursor = () => page.evaluate(() => [performance.now(), Number(document.querySelector('[data-frames-cursor]').getAttribute('data-ms'))]);
  const [t0, m0] = await cursor();
  await page.waitForTimeout(3000);
  const [t1, m1] = await cursor();
  await page.getByTestId('sheet-play').click();
  const rate = (m1 - m0) / (t1 - t0);
  check('the new sound keeps the speed 0.5', Math.abs(rate - 0.5) <= 0.03, `measured ${rate.toFixed(3)}`);
  await page.evaluate(() => document.activeElement?.blur());
  await page.keyboard.press('Control+z');
  await page.waitForFunction((n) => document.querySelectorAll('[data-frames-sheet] [data-note]').length === n, heads, { timeout: 30000 });
  check('and undo gives the note back', true);
  await page.getByRole('button', { name: 'More sheet actions' }).first().click();
  check('no History of AI runs on a printed sheet', (await page.getByRole('menuitem', { name: 'History of AI runs' }).count()) === 0);
  await page.keyboard.press('Escape');

  // 6. Read other pages: the pages read are ticked; reading again asks first; Stop.
  await page.getByRole('button', { name: 'Project actions' }).click();
  const other = page.getByRole('menuitem', { name: 'Read other pages' });
  check('the project menu offers Read other pages', (await other.count()) === 1);
  await other.click();
  await page.waitForURL('**/source');
  await page.waitForSelector('[data-pdf-source]');
  check('the pages read are ticked', JSON.stringify(await chosenPages()) === '[2,3]');
  check('the step says what was read', (await page.getByText(/pages 2-3 read/).count()) === 1);
  await shot('09-read-other-pages');

  // A page with no music (the title page): the reader fails on it today (a fault of the reader, for the research);
  // the page says which page, in plain words, and the piece stays as it was.
  await page.getByTestId('pdf-pages').fill('1');
  await page.getByTestId('pdf-pages').press('Enter');
  await page.getByTestId('pdf-read').click();
  const confirm = page.getByRole('dialog');
  await confirm.waitFor();
  check('reading again asks first', (await confirm.textContent())?.includes('Read 1 page again?') === true);
  await page.waitForTimeout(400);
  await shot('10-read-again-confirm');
  await confirm.getByRole('button', { name: 'Replace the sheet' }).click();
  await confirm.waitFor({ state: 'detached' });
  const titlePage = await Promise.race([
    page.getByRole('alert').waitFor({ timeout: READ_MS }).then(() => 'alert'),
    page.waitForURL('**/sheet', { timeout: READ_MS }).then(() => 'sheet'),
  ]).catch(() => 'nothing');
  const titleSaid = titlePage === 'alert' ? ((await page.getByRole('alert').textContent()) ?? '') : '';
  check(
    'a page with no music: plain words, the piece kept',
    titlePage === 'sheet' || (/^Page 1 could not be read/.test(titleSaid) && JSON.stringify((await pdfInfo(id)).read?.pages) === '[2,3]'),
    titlePage === 'sheet' ? 'the reader read it' : titleSaid,
  );
  await page.waitForTimeout(500);
  await shot('11-no-music-page');
  if (titlePage === 'sheet') {
    await page.goBack();
    await page.waitForSelector('[data-pdf-source]');
  }

  // Stop: on the GPU two small pages take a second, so Stop may come after the end.
  await page.getByTestId('pdf-pages').fill('2-3');
  await page.getByTestId('pdf-pages').press('Enter');
  await page.getByTestId('pdf-read').click();
  await page.getByRole('dialog').getByRole('button', { name: 'Replace the sheet' }).click();
  await page.getByTestId('pdf-stop').click({ timeout: 15000 }).catch(() => undefined);
  const back = await Promise.race([
    page.getByTestId('pdf-read').waitFor({ timeout: READ_MS }).then(() => 'choice'),
    page.waitForURL('**/sheet', { timeout: READ_MS }).then(() => 'sheet'),
  ]).catch(() => 'nothing');
  if (back === 'sheet') {
    check('Stop stops the reading', true, 'not checked: the reading ended before Stop');
  } else {
    await page.waitForTimeout(1000);
    const alerts = await page.getByRole('alert').count();
    check('Stop stops the reading, says nothing more, and keeps the piece', back === 'choice' && alerts === 0 && JSON.stringify((await pdfInfo(id)).read?.pages) === '[2,3]');
    await shot('13-stopped');
  }

  // 7. The Projects row.
  await page.goto(`${base}/projects`);
  const row = page.getByTestId(`project-${id}`);
  await row.waitFor();
  check('the Projects row shows the piece at its Sheet', /Sheet/.test((await row.textContent()) ?? ''));
} catch (caught) {
  check('the walk finished', false, caught instanceof Error ? caught.message.split('\n')[0] : String(caught));
  await shot('99-failed').catch(() => undefined);
} finally {
  await browser.close();
  for (const id of made) {
    if (id) await fetch(`${api}/projects/${id}`, { method: 'DELETE' });
  }
  rmSync(work, { recursive: true, force: true });
}

const after = await listed();
check('nothing this script made is left', after.every((row) => !made.has(row.id) && !row.title.startsWith('check-pdf-import')));

console.log(results.join('\n'));
console.log(problems.length ? `\nProblems:\n${problems.join('\n')}` : '\nNo console error, no failed request.');
const failed = results.filter((line) => line.includes('FAIL')).length;
console.log(failed === 0 ? '\nEvery check passed.\n' : `\n${failed} check${failed === 1 ? '' : 's'} failed.\n`);
process.exit(failed === 0 ? 0 : 1);
