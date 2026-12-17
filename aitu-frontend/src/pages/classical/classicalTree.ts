/**
 * The tree of **Classical** (implementation 09, Phase 6): composer, genre, works, worked out on the page from the flat,
 * already ordered list of `GET /classical/works`. Nothing of it is stored but the open branches. The lines drawn are
 * only those of open branches, so a library of 1,500 works draws a few dozen rows until one is opened.
 */

import type { WorkRow } from "../../api";

export interface GenreGroup {
  name: string;
  works: WorkRow[];
}

export interface ComposerGroup {
  name: string;
  genres: GenreGroup[];
  count: number;
}

/** The works of each composer and genre, in the order they came (the backend's: names, "Other" last, then opus). */
export function groupWorks(works: readonly WorkRow[]): ComposerGroup[] {
  const composers = new Map<string, Map<string, WorkRow[]>>();
  for (const work of works) {
    const genres = composers.get(work.composer) ?? new Map<string, WorkRow[]>();
    const list = genres.get(work.genre) ?? [];
    list.push(work);
    genres.set(work.genre, list);
    composers.set(work.composer, genres);
  }
  return [...composers].map(([name, genres]) => ({
    name,
    genres: [...genres].map(([genre, list]) => ({ name: genre, works: list })),
    count: [...genres.values()].reduce((sum, list) => sum + list.length, 0),
  }));
}

/** The words of a text as the search compares them: lower case, no accents, letters and numbers apart ("Op.9" is "op", "9"). */
export const wordsOf = (text: string): string[] =>
  text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase().match(/\p{L}+|\p{N}+/gu) ?? [];

/** The words that say what the number after them is: "op 9" is opus 9, never number 9 of another opus. */
const NUMBERED = new Set(["op", "no", "nr", "k", "kv", "d", "b", "bwv"]);
const isNumber = (word: string) => /^\p{N}/u.test(word);

/**
 * Whether a work has every word of a query in its title, composer, genre, opus, number or catalogue. Letters match inside a
 * word ("noct"); a number matches only the same number, so "Op. 7" never finds "Op. 17".
 */
export function matchesWork(work: WorkRow, query: readonly string[]): boolean {
  const text = wordsOf([work.title, work.composer, work.genre, work.opus, work.number, work.catalogue].filter(Boolean).join(" "));
  return query.every((word, at) => {
    if (!isNumber(word)) return text.some((other) => other.includes(word));
    const before = query[at - 1];
    const label = before !== undefined && NUMBERED.has(before) ? before : null;
    return text.some((other, place) => other === word && (label === null || text[place - 1] === label));
  });
}

export function filterWorks(works: readonly WorkRow[], words: readonly string[]): WorkRow[] {
  return words.length === 0 ? [...works] : works.filter((work) => matchesWork(work, words));
}

const SEP = "\u0001";
export const composerKey = (composer: string) => `c${SEP}${composer}`;
export const genreKey = (composer: string, genre: string) => `g${SEP}${composer}${SEP}${genre}`;

export type TreeLine =
  | { kind: "composer"; key: string; composer: ComposerGroup; open: boolean }
  | { kind: "genre"; key: string; composer: string; genre: GenreGroup; open: boolean }
  | { kind: "work"; key: string; work: WorkRow }
  /** A search matched more works than are drawn: how many are left out. */
  | { kind: "more"; hidden: number };

/** The most works a search draws; the rest are one line, so a loose query never draws thousands of rows. */
export const SEARCH_DRAW_LIMIT = 300;

/** The lines to draw: composers, and under each open one its genres, and under each open genre its works. */
export function treeLines(
  composers: readonly ComposerGroup[],
  isOpen: (key: string) => boolean,
  limit = Number.POSITIVE_INFINITY,
): TreeLine[] {
  const out: TreeLine[] = [];
  let drawn = 0;
  let hidden = 0;
  for (const composer of composers) {
    const cKey = composerKey(composer.name);
    const cOpen = isOpen(cKey);
    out.push({ kind: "composer", key: cKey, composer, open: cOpen });
    if (!cOpen) continue;
    for (const genre of composer.genres) {
      const gKey = genreKey(composer.name, genre.name);
      const gOpen = isOpen(gKey);
      out.push({ kind: "genre", key: gKey, composer: composer.name, genre, open: gOpen });
      if (!gOpen) continue;
      for (const work of genre.works) {
        if (drawn < limit) {
          out.push({ kind: "work", key: `w${SEP}${work.projectId}`, work });
          drawn += 1;
        } else {
          hidden += 1;
        }
      }
    }
  }
  if (hidden > 0) out.push({ kind: "more", hidden });
  return out;
}

/** "1 work", "12 works". */
export const workCount = (count: number) => (count === 1 ? "1 work" : `${count.toLocaleString("en")} works`);

/** "p. 12", "p. 12–15"; a dash when the pages are not known. */
export function pagesText(work: Pick<WorkRow, "firstPage" | "lastPage">): string {
  const { firstPage, lastPage } = work;
  if (firstPage === null || firstPage === undefined) return "–";
  return lastPage === null || lastPage === undefined || lastPage === firstPage ? `p. ${firstPage}` : `p. ${firstPage}–${lastPage}`;
}
