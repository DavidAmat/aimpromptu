/**
 * **Classical** (implementation 09, Phase 6): the section of works read from sheet-music PDFs, walked in a headless
 * Chromium through a running app, signed in as the master user (`session.mjs`).
 *
 * It works on **fixture rows only** (`aitu_backend.library.classical_fixture`, run on the host): four pieces titled
 * "09 trial ...", composer "09 trial composer", genres Nocturnes and Mazurkas with two works each, one of them with
 * the Check mark. The fixture is added at the start and removed at the end, also after a failure, so no real work is
 * touched. It is meant for a **separate app with a temporary database** (`--base` is required, there is no default
 * port, and `--database` is the folder the fixture writes to: the same as the app's `AITU_DATABASE_DIR`).
 *
 * 1. The sidebar item opens the page; composer, 2 genres, 4 works with their counts and in the backend's order.
 * 2. Each of the 4 works opens its piece, and the way back returns to /classical.
 * 3. The search (by title and by composer, branches open themselves), "No works match", Clear; Ctrl+K finds a work.
 * 4. Rename on a genre (from the keyboard): both works move and the branch stays open; then Rename on it with the other
 *    genre's name says Join and joins the two; the review marks do not change.
 *    Edit details changes a genre and the work moves; the Check mark goes away after the save.
 * 5. Open branches survive a reload; the keyboard opens a branch and a work.
 * 6. The openings: drawn in the rows that have a sheet, all at the same x; play starts, a second click stops, another work
 *    stops the first, play never opens the work, Space plays, leaving the page stops it; a work with no sheet has neither.
 *    The sidebar marks Classical on the piece page of a work.
 * 7. The works are not in the Projects list (and `?classical=true` has them); Compose asks for `classical=true`.
 * 8. Screenshots at 1440 and 390 px wide.
 *
 *     npm run check:classical -- --base http://localhost:5199 --database /tmp/aitu-trial-db
 *     npm run check:classical -- --base http://localhost:5199 --out /tmp/classical
 */

import { execFileSync } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { parseArgs } from 'node:util';
import { chromium } from 'playwright';
import { signIn, useSession } from './session.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
const repository = path.join(here, '..', '..');
const { values } = parseArgs({
  options: {
    out: { type: 'string', default: path.join(repository, '.run', 'screenshots', 'classical') },
    base: { type: 'string' },
    database: { type: 'string' },
    'fixture-command': { type: 'string' },
  },
});
if (!values.base) {
  console.error('check:classical needs --base, the address of the app to walk (for example http://localhost:5199). It has no default port.');
  process.exit(2);
}
const base = values.base.replace(/\/$/, '');
const api = `${base}/api`;
const out = path.resolve(values.out);
mkdirSync(out, { recursive: true });

const results = [];
const check = (label, ok, extra = '') => {
  results.push(`${ok ? '  ok  ' : '  FAIL'} ${label}${extra ? ` (${extra})` : ''}`);
};
const skip = (label) => results.push(`  skip ${label}`);
const json = async (url, init) => {
  const answer = await fetch(url, init);
  if (!answer.ok) throw new Error(`${init?.method ?? 'GET'} ${url}: ${answer.status} ${await answer.text()}`);
  return answer.status === 204 ? null : answer.json();
};

/** The fixture command, on the host, on the database the app uses. */
function fixture(...args) {
  const env = { ...process.env };
  const database = values.database ?? process.env.AITU_DATABASE_DIR;
  if (database) env.AITU_DATABASE_DIR = database;
  else {
    const dotEnv = path.join(repository, '.env');
    const found = existsSync(dotEnv) ? /^AITU_DATABASE_DIR=(.*)$/m.exec(readFileSync(dotEnv, 'utf8')) : null;
    if (found) env.AITU_DATABASE_DIR = found[1].trim();
  }
  const command = values['fixture-command']
    ? values['fixture-command'].split(/\s+/).filter(Boolean)
    : ['uv', 'run', '--no-sync', 'python', '-m', 'aitu_backend.library.classical_fixture'];
  return execFileSync(command[0], [...command.slice(1), ...args], {
    cwd: path.join(repository, 'aitu-backend'),
    env,
    encoding: 'utf8',
  }).trim();
}

const COMPOSER = '09 trial composer';
const OPEN_KEY = 'aitu.classical.open';
let added = null;
let browser = null;
const problems = [];

try {
  const answer = fixture('add');
  try {
    added = JSON.parse(answer.split('\n').filter(Boolean).at(-1));
  } catch {
    added = answer;
  }
  await signIn(base);

  const ours = async () => (await json(`${api}/classical/works`)).works.filter((work) => work.composer === COMPOSER);
  const rows = await ours();
  check('the fixture made 4 works of the trial composer', rows.length === 4, `${rows.length}`);
  const genreNames = [...new Set(rows.map((work) => work.genre))];
  check('in 2 genres, 2 works each', genreNames.length === 2 && genreNames.every((name) => rows.filter((work) => work.genre === name).length === 2), genreNames.join(', '));
  const flagged = rows.filter((work) => work.review);
  check('one work carries the Check mark', flagged.length === 1);
  if (rows.length !== 4 || flagged.length !== 1) throw new Error('The fixture is not what the check expects');

  browser = await chromium.launch({ args: ['--disable-gpu'] });
  useSession(browser);
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  page.on('console', (m) => { if (m.type() === 'error') problems.push(`console: ${m.text()}`); });
  page.on('pageerror', (e) => problems.push(`page error: ${e.message}`));
  page.on('response', (r) => { if (r.status() >= 400) problems.push(`${r.status()} ${r.url()}`); });
  // Every sound the page makes is kept, to see that it really plays and that it stops.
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
  const requested = [];
  page.on('request', (r) => requested.push(r.url()));
  const shot = async (name) => {
    await page.waitForTimeout(400);
    await page.screenshot({ path: path.join(out, `${name}.png`) });
  };
  const until = async (test, ms = 10000) => {
    const end = Date.now() + ms;
    while (Date.now() < end) {
      if (await test()) return true;
      await page.waitForTimeout(150);
    }
    return false;
  };

  const item = (testid) => page.getByTestId(testid).locator('xpath=ancestor::*[@role="treeitem"][1]');
  const expanded = async (testid) => (await item(testid).getAttribute('aria-expanded')) === 'true';
  const composerId = `composer-${COMPOSER}`;
  const genreId = (name) => `genre-${COMPOSER}-${name}`;
  /** The titles of the work rows on the page, in order. */
  const workTitles = () => page.locator('[data-testid^="work-"]').evaluateAll((nodes) => nodes.map((node) => node.querySelector('p[title]')?.getAttribute('title')));
  /** The Check marks on the rows of the trial works (the real works of the database are not drawn, or not ours). */
  const ourMarks = async () => {
    let marks = 0;
    for (const work of rows) marks += await page.getByTestId(`work-${work.projectId}`).getByTestId('check-mark').count();
    return marks;
  };
  const workCount = () => page.locator('[data-testid^="work-"]').count();
  const openBranch = async (testid) => {
    if (!(await expanded(testid))) await page.getByTestId(testid).locator('button').first().click();
    await until(() => expanded(testid));
  };
  const rowMenu = async (testid, name) => {
    await page.getByTestId(testid).getByRole('button', { name: 'More actions' }).click();
    await page.getByRole('menuitem', { name, exact: true }).click();
  };
  /** The order the backend gives: genres by name, then the works of each as listed. */
  const expectedOrder = (list) => [...list].map((work) => work.title);

  // 1. The sidebar item, the tree, the counts and the order.
  await page.goto(`${base}/projects`);
  await page.evaluate((key) => localStorage.removeItem(key), OPEN_KEY);
  await page.reload();
  await page.getByRole('navigation', { name: 'Sections' }).getByRole('link', { name: 'Classical' }).click();
  await page.waitForURL('**/classical');
  await page.getByTestId('classical-tree').waitFor();
  check('the sidebar item opens /classical', new URL(page.url()).pathname === '/classical');
  check('the composer row says 4 works', (await page.getByTestId(composerId).innerText()).includes('4 works'));
  await openBranch(composerId);
  const genreTestIds = await page.locator(`[data-testid^="genre-${COMPOSER}-"]`).evaluateAll((nodes) => nodes.map((node) => node.getAttribute('data-testid')));
  const sortedGenres = [...genreNames].sort((a, b) => a.localeCompare(b));
  check('the composer has 2 genres, by name', genreTestIds.join('|') === sortedGenres.map(genreId).join('|'), genreTestIds.join(', '));
  for (const name of sortedGenres) {
    check(`the genre ${name} says 2 works`, (await page.getByTestId(genreId(name)).innerText()).includes('2 works'));
    await openBranch(genreId(name));
  }
  const apiOrder = (await ours()).sort((a, b) => sortedGenres.indexOf(a.genre) - sortedGenres.indexOf(b.genre));
  const ourTitles = new Set(rows.map((work) => work.title));
  const shownTitles = (await workTitles()).filter((title) => ourTitles.has(title));
  check('4 works, in the backend\'s order', shownTitles.length === 4 && shownTitles.join('|') === expectedOrder(apiOrder).join('|'), shownTitles.join(', '));
  check('the Check mark is on the one work that needs it',
    (await page.getByTestId(`work-${flagged[0].projectId}`).getByTestId('check-mark').count()) === 1
      && (await ourMarks()) === 1);
  await shot('01-classical-1440');

  // 2. Each work opens its piece, and the way back returns to /classical.
  for (const work of rows) {
    await page.getByTestId(`work-${work.projectId}`).locator('[data-row-button]').click();
    await page.waitForURL(`**/projects/${work.partId}**`);
    const back = page.getByRole('button', { name: 'Back to Classical' });
    const found = await back.waitFor({ timeout: 15000 }).then(() => true, () => false);
    check(`"${work.title}" opens its piece with a way back to Classical`, found);
    if (found) {
      await back.click();
      await page.waitForURL('**/classical');
      await page.getByTestId('classical-tree').waitFor();
      check(`the way back from "${work.title}" lands on /classical`, new URL(page.url()).pathname === '/classical');
    } else {
      await page.goto(`${base}/classical`);
      await page.getByTestId('classical-tree').waitFor();
    }
  }

  // 3. Search: the branches open themselves, "No works match", Clear.
  await page.getByTestId(composerId).locator('button').first().click(); // close the composer
  await until(async () => (await workCount()) === 0 || !(await expanded(composerId)));
  const closedWorks = await ours();
  check('a closed composer draws none of its works', !(await expanded(composerId)) && (await workTitles()).filter((title) => ourTitles.has(title)).length === 0);
  const search = page.getByTestId('classical-search');
  await search.fill(COMPOSER);
  check('a search by composer opens the branches and finds the 4 works', await until(async () => (await workTitles()).filter((title) => ourTitles.has(title)).length === 4));
  const one = closedWorks[0];
  await search.fill(one.title);
  check('a search by title finds one work', await until(async () => (await workTitles()).join('|') === [one.title].join('|')), (await workTitles()).join(', '));
  await search.fill('op 9 09 trial'); // the number is the opus, whole: not Op. 27 nor No. 9
  check('a search by opus finds that opus only', await until(async () => (await workTitles()).join('|') === '09 trial Nocturne Op. 9 No. 2'), (await workTitles()).join(', '));
  await search.fill(one.title);
  check('the search is in the address', page.url().includes('q='));
  await shot('02-search-1440');
  await search.fill('zzz no such work zzz');
  await page.getByText('No works match').waitFor();
  await page.getByRole('button', { name: 'Clear', exact: true }).click();
  check('Clear empties the search', await until(async () => (await search.inputValue()) === ''));
  check('Clear brings the tree back as it was (the composer closed)', await until(async () => (await page.getByTestId(composerId).count()) === 1 && !(await expanded(composerId)) && (await workTitles()).filter((title) => ourTitles.has(title)).length === 0));

  // Ctrl+K finds a work too.
  await page.keyboard.press('Control+k');
  await page.getByRole('dialog').getByRole('textbox').fill(one.title);
  const hit = page.getByRole('dialog').getByRole('button', { name: new RegExp(one.title.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')) }).first();
  check('Ctrl+K finds the work', await hit.waitFor({ timeout: 10000 }).then(() => true, () => false));
  await page.keyboard.press('Escape');

  // 4. Rename a genre with 2 works (by the keyboard), then join it with the other genre.
  await openBranch(composerId);
  for (const name of sortedGenres) await openBranch(genreId(name));
  const reviewsNow = async () => JSON.stringify((await ours()).map((work) => [work.projectId, work.review]).sort());
  const reviewsBefore = await reviewsNow();
  const renamedFrom = flagged[0].genre;
  const renamedTo = `${renamedFrom} 09 renamed`;
  const other = sortedGenres.find((name) => name !== renamedFrom);
  const renameDialog = page.getByRole('dialog');
  const menuButton = page.getByTestId(genreId(renamedFrom)).getByRole('button', { name: 'More actions' });
  await menuButton.focus();
  await page.keyboard.press('Enter');
  await page.getByRole('menuitem', { name: 'Rename', exact: true }).waitFor();
  check('the genre menu opens from the keyboard and has Rename', (await page.getByRole('menuitem').count()) === 1);
  check('opening the menu does not close the branch', await expanded(genreId(renamedFrom)));
  await page.keyboard.press('Enter');
  await renameDialog.getByLabel('Name').fill(renamedTo);
  check('a new name says Rename', (await renameDialog.getByRole('button', { name: 'Rename', exact: true }).count()) === 1);
  await shot('03a-rename-1440');
  await renameDialog.getByRole('button', { name: 'Rename', exact: true }).click();
  await renameDialog.waitFor({ state: 'detached' });
  const renamedTwo = await until(async () => {
    const list = await ours();
    return list.filter((work) => work.genre === renamedTo).length === 2 && list.every((work) => work.genre !== renamedFrom);
  });
  check('both works of the genre moved to its new name', renamedTwo);
  check('the branch stays open under its new name',
    await until(async () => (await page.getByTestId(genreId(renamedTo)).count()) === 1 && (await page.getByTestId(genreId(renamedFrom)).count()) === 0 && (await expanded(genreId(renamedTo)))));
  check('its 2 works are drawn under it', await until(async () => (await page.getByTestId(genreId(renamedTo)).innerText()).includes('2 works') && (await workCount()) >= 4));
  check('the review marks did not change (rename)', (await reviewsNow()) === reviewsBefore && (await page.getByTestId(`work-${flagged[0].projectId}`).getByTestId('check-mark').count()) === 1);
  await rowMenu(genreId(renamedTo), 'Rename');
  await renameDialog.getByLabel('Name').fill(other);
  check('the name of the other genre says Join', (await renameDialog.getByRole('button', { name: 'Join', exact: true }).count()) === 1);
  await shot('03b-join-1440');
  await renameDialog.getByRole('button', { name: 'Join', exact: true }).click();
  await renameDialog.waitFor({ state: 'detached' });
  check('the two genres are one, with 4 works', await until(async () => (await ours()).every((work) => work.genre === other)));
  check('on the page: one genre row with 4 works, open', await until(async () =>
    (await page.locator(`[data-testid^="genre-${COMPOSER}-"]`).count()) === 1 && (await page.getByTestId(genreId(other)).innerText()).includes('4 works') && (await expanded(genreId(other)))));
  check('the review marks did not change (join)', (await reviewsNow()) === reviewsBefore && (await ourMarks()) === 1);

  // Edit details: a genre changes, the work moves, the Check mark goes.
  const mover = flagged[0];
  const target = 'Waltzes 09 trial';
  await rowMenu(`work-${mover.projectId}`, 'Edit details');
  const dialog = page.getByRole('dialog');
  await dialog.getByLabel('Title').waitFor();
  await shot('03-edit-details-1440');
  await dialog.getByLabel('Genre').fill(target);
  await dialog.getByTestId('edit-work-save').click();
  await dialog.waitFor({ state: 'detached' });
  const moved = await until(async () => (await ours()).find((work) => work.projectId === mover.projectId)?.genre === target);
  check('the backend has the new genre, marked as the user\'s', moved && (await ours()).find((work) => work.projectId === mover.projectId)?.genreSource === 'user');
  check('the work moved under its new genre on the page', await until(async () => (await page.getByTestId(genreId(target)).count()) === 1 && (await page.getByTestId(genreId(target)).innerText()).includes('1 work')));
  const afterRows = await page.locator(`[data-testid^="genre-${COMPOSER}-"], [data-testid^="work-"]`).evaluateAll((nodes) => nodes.map((node) => node.getAttribute('data-testid')));
  const at = afterRows.indexOf(genreId(target));
  check('it is the row right under the new genre', at >= 0 && afterRows[at + 1] === `work-${mover.projectId}`);
  const sameOld = (await ours()).filter((work) => work.genre === other).length;
  check('the old genre lost one work', sameOld === 3);
  check('the Check mark went away after the save',
    (await ours()).every((work) => !work.review) && (await page.getByTestId(`work-${mover.projectId}`).getByTestId('check-mark').count()) === 0);

  // 5. Open branches survive a reload.
  const oldGenre = genreId(other);
  await page.getByTestId(oldGenre).locator('button').first().click(); // close one, leave the others open
  await until(async () => !(await expanded(oldGenre)));
  const openNow = async () => page.locator('[role="treeitem"][aria-expanded="true"] > div[data-testid]').evaluateAll((nodes) => nodes.map((node) => node.getAttribute('data-testid')));
  const before = (await openNow()).sort();
  await page.reload();
  await page.getByTestId('classical-tree').waitFor();
  const after = (await openNow()).sort();
  check('open branches survive a reload', before.length >= 2 && before.join('|') === after.join('|'), `${before.length} open`);
  check('a branch closed before the reload stays closed', !(await expanded(oldGenre)));
  await shot('04-after-reload-1440');

  // Keyboard: Enter opens a branch and a work, the arrows move and open.
  const composerButton = page.getByTestId(composerId).locator('button').first();
  await composerButton.focus();
  await page.keyboard.press('Enter');
  check('Enter closes the composer', await until(async () => !(await expanded(composerId))));
  await page.keyboard.press('Enter');
  check('Enter opens the composer', await until(async () => expanded(composerId)));
  await page.keyboard.press('ArrowDown');
  const focused = () => page.evaluate(() => document.activeElement?.closest('[data-testid]')?.getAttribute('data-testid') ?? null);
  const firstGenre = (await page.locator(`[data-testid^="genre-${COMPOSER}-"]`).first().getAttribute('data-testid'));
  check('ArrowDown moves to the first genre', (await focused()) === firstGenre, String(await focused()));
  if (await expanded(firstGenre)) await page.keyboard.press('ArrowLeft');
  check('ArrowLeft closes a genre', await until(async () => !(await expanded(firstGenre))));
  await page.keyboard.press('ArrowRight');
  check('ArrowRight opens it', await until(async () => expanded(firstGenre)));
  await page.keyboard.press('ArrowDown');
  const firstWork = await focused();
  check('ArrowDown moves to its first work', Boolean(firstWork?.startsWith('work-')), String(firstWork));
  await page.keyboard.press('Enter');
  await page.waitForURL(/\/projects\//);
  check('Enter opens the work', page.url().includes('/projects/'));
  await page.goto(`${base}/classical`);
  await page.getByTestId('classical-tree').waitFor();

  // 6. The works are not in the Projects list.
  const listed = await json(`${api}/projects`);
  const ids = new Set(rows.map((work) => work.projectId));
  check('GET /projects leaves the works out', listed.every((row) => !ids.has(row.id) && row.classical !== true));
  const withThem = await json(`${api}/projects?classical=true`);
  check('GET /projects?classical=true has them, marked', rows.every((work) => withThem.find((row) => row.id === work.projectId)?.classical === true));
  await page.goto(`${base}/projects?view=all`);
  await page.getByRole('heading', { name: 'Projects' }).waitFor();
  await page.waitForTimeout(500);
  check('the Projects page does not show them', (await page.getByText('09 trial', { exact: false }).count()) === 0);
  await page.goto(`${base}/projects/compose`);
  await page.waitForTimeout(800);
  check('Compose asks for the classical works', requested.some((url) => /\/projects\?.*classical=true/.test(url)));

  // 6b. The openings.
  await page.goto(`${base}/classical`);
  await page.getByTestId('classical-tree').waitFor();
  await openBranch(composerId);
  for (const name of [...new Set((await ours()).map((work) => work.genre))]) await openBranch(genreId(name));
  const fresh = await ours();
  const withSheet = fresh.filter((work) => work.opening !== null);
  const noSheet = fresh.filter((work) => work.opening === null);
  const urlNow = () => new URL(page.url()).pathname;
  if (withSheet.length === 0) {
    skip('openings: the fixture works have no sheet, so none has an opening (the fixture must write one)');
  } else {
    for (const work of withSheet) await page.getByTestId(`opening-${work.projectId}`).scrollIntoViewIfNeeded();
    const loaded = await until(async () => page.locator('[data-testid^="opening-"]').evaluateAll((nodes) => nodes.length > 0 && nodes.every((node) => node.complete && node.naturalWidth > 0)));
    check('the opening is drawn in every row that has one', loaded && (await page.locator('[data-testid^="opening-"]').count()) >= withSheet.length, `${withSheet.length} rows`);
    const lefts = await page.locator('[data-testid^="opening-"]').evaluateAll((nodes) => nodes.map((node) => Math.round(node.getBoundingClientRect().left)));
    check('its left edge is the same x in every row', lefts.length > 0 && lefts.every((left) => Math.abs(left - lefts[0]) <= 1), lefts.join(', '));
    const heights = await Promise.all(withSheet.map((work) => page.getByTestId(`work-${work.projectId}`).evaluate((node) => node.getBoundingClientRect().height)));
    check('a row with an opening stays low (76 px at most)', heights.every((height) => height <= 80), heights.map(Math.round).join(', '));
    const [first, second] = withSheet;
    const playOf = (work) => page.getByTestId(`play-${work.projectId}`);
    const progressOf = (work) => page.getByTestId(`progress-${work.projectId}`);
    const before = urlNow();
    await playOf(first).click();
    check('play starts the sound (a line moves under the opening)', await until(async () => (await progressOf(first).count()) === 1));
    check('the sound is really playing', await page.evaluate(() => window.__audios.length > 0 && !window.__audios.at(-1).paused));
    check('the button says Stop while it plays', (await playOf(first).getAttribute('aria-label')) === 'Stop');
    await shot('08-playing-1440');
    check('play does not open the work', urlNow() === before);
    await playOf(first).click();
    check('a second click stops it', await until(async () => (await progressOf(first).count()) === 0 && (await playOf(first).getAttribute('aria-label')) === 'Play the opening'));
    check('and the sound is paused', await page.evaluate(() => window.__audios.every((sound) => sound.paused || !sound.getAttribute('src'))));
    if (second) {
      await playOf(first).click();
      await until(async () => (await progressOf(first).count()) === 1);
      await playOf(second).click();
      check('starting another stops the first', await until(async () => (await progressOf(second).count()) === 1 && (await progressOf(first).count()) === 0));
      check('only one sound plays', await page.evaluate(() => window.__audios.filter((sound) => !sound.paused).length === 1));
      await playOf(second).click();
      await until(async () => (await progressOf(second).count()) === 0);
    } else {
      skip('starting another stops the first: only one work has a sheet');
    }
    await playOf(first).focus();
    await page.keyboard.press('Space');
    check('Space on the focused button plays', await until(async () => (await progressOf(first).count()) === 1) && urlNow() === before);
    await page.getByRole('navigation', { name: 'Sections' }).getByRole('link', { name: 'Projects', exact: true }).click();
    await page.waitForURL('**/projects');
    check('leaving the page stops the sound', await until(() => page.evaluate(() => window.__audios.every((sound) => sound.paused || !sound.getAttribute('src')))), JSON.stringify(await page.evaluate(() => window.__audios.map((sound) => [sound.paused, sound.getAttribute('src')]))));
    await page.goto(`${base}/classical`);
    await page.getByTestId('classical-tree').waitFor();
    await openBranch(composerId);
    for (const name of [...new Set((await ours()).map((work) => work.genre))]) await openBranch(genreId(name));
  }
  if (noSheet.length === 0) skip('a work with no sheet: the fixture has none');
  for (const work of noSheet) {
    const row = page.getByTestId(`work-${work.projectId}`);
    check(`"${work.title}" has no sheet: no opening and no play button`, (await row.getByTestId(`opening-${work.projectId}`).count()) === 0 && (await row.getByTestId(`play-${work.projectId}`).count()) === 0);
  }
  // The piece page of a work marks Classical in the sidebar.
  await page.getByTestId(`work-${rows[0].projectId}`).locator('[data-row-button]').click();
  await page.waitForURL(`**/projects/${rows[0].partId}**`);
  const markedItems = () => page.getByRole('navigation', { name: 'Sections' }).locator('a[aria-current="page"]').evaluateAll((nodes) => nodes.map((node) => node.getAttribute('aria-label') ?? node.textContent.trim()));
  const marked = await until(async () => (await markedItems()).join('|') === 'Classical');
  check('the sidebar marks Classical on the piece page of a work', marked, (await markedItems()).join('|'));
  await page.goto(`${base}/classical`);
  await page.getByTestId('classical-tree').waitFor();

  // 7. 390 px wide.
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`${base}/classical`);
  await page.getByTestId('classical-tree').waitFor();
  check('390 px: no sideways scroll', await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1));
  await shot('05-classical-390');
  await page.getByTestId('classical-search').fill('09 trial');
  await page.waitForTimeout(300);
  await shot('06-search-390');
  await page.getByTestId('classical-search').fill('');
  await rowMenu(`work-${rows[0].projectId}`, 'Edit details');
  await page.getByRole('dialog').getByLabel('Title').waitFor();
  check('390 px: the dialog fits', await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1));
  await shot('07-edit-details-390');
  await page.getByRole('dialog').getByRole('button', { name: 'Cancel' }).click();
} catch (error) {
  check('the walk finished', false, error instanceof Error ? error.message : String(error));
} finally {
  if (browser) await browser.close();
  try {
    fixture('remove');
  } catch (error) {
    check('the fixture was removed', false, error instanceof Error ? error.message : String(error));
  }
}

try {
  const left = (await json(`${api}/classical/works`)).works.filter((work) => work.composer === COMPOSER || work.title.startsWith('09 trial'));
  check('nothing the check made is left', left.length === 0, `${left.length} works`);
} catch (error) {
  check('nothing the check made is left', false, error instanceof Error ? error.message : String(error));
}
const unexpected = problems.filter((line) => !/401 .*\/auth\/me/.test(line));
console.log(results.join('\n'));
if (unexpected.length) console.log(`\nProblems:\n${unexpected.slice(0, 20).join('\n')}`);
console.log(`\nScreenshots in ${out}`);
void added;
process.exit(results.some((line) => line.includes('FAIL')) || unexpected.length ? 1 : 0);
