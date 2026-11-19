/**
 * The pages of a PDF piece as the user writes them (implementation 07, Phase 8): `1-3, 5`, the form the backend's
 * `pdf_piece.piece.pages_of` reads.
 */

/** `[1, 2, 3, 5]` as `1-3, 5`. */
export function pagesText(pages: readonly number[]): string {
  const sorted = [...new Set(pages)].sort((a, b) => a - b);
  const parts: string[] = [];
  for (let i = 0; i < sorted.length; ) {
    let j = i;
    while (j + 1 < sorted.length && sorted[j + 1] === sorted[j] + 1) j += 1;
    parts.push(j === i ? `${sorted[i]}` : `${sorted[i]}-${sorted[j]}`);
    i = j + 1;
  }
  return parts.join(", ");
}

/** The pages of `1-3, 5`, sorted, each once; an error in words when the text is not a choice of pages. */
export function parsePages(text: string, count: number): { pages: number[] } | { error: string } {
  const chosen: number[] = [];
  for (const piece of text.replace(/\s+/g, "").split(",")) {
    if (!piece) continue;
    const match = /^(\d+)(?:-(\d+))?$/.exec(piece);
    if (!match) return { error: `“${piece}” is not a page or a range of pages` };
    const first = Number(match[1]);
    const last = match[2] === undefined ? first : Number(match[2]);
    if (last < first) return { error: `“${piece}” goes backwards` };
    if (first < 1 || last > count) return { error: count === 1 ? "The PDF has one page" : `The PDF has pages 1 to ${count}` };
    for (let page = first; page <= last; page += 1) chosen.push(page);
  }
  return { pages: [...new Set(chosen)].sort((a, b) => a - b) };
}
