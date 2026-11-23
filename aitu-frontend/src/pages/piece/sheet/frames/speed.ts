/** How fast the Sheet tab plays: any number, times the speed of the audio (1 is the audio's own). */

/** Under and over these the browser's stretched sound is of no use (and some browsers mute it). */
export const MIN_SPEED = 0.25;
export const MAX_SPEED = 4;

/** The speed a typed text means, kept between the two limits; null when it is no number. "0,87" is 0.87. */
export function parseSpeed(text: string): number | null {
  const cleaned = text.trim().replace(",", ".").replace(/\s*[x×]$/i, "");
  if (!/^(\d+\.?\d*|\.\d+)$/.test(cleaned)) return null;
  return Math.min(MAX_SPEED, Math.max(MIN_SPEED, Number(cleaned)));
}
