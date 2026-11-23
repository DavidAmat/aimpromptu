/**
 * Whether a new project takes a PDF. Closed: the reader makes too many errors on prints it was not measured on
 * (implementation 07 paused, the user, 2026-11-23). The pieces already read open and play as before.
 *
 * `npm run check:pdf-import` and an agent that works on the reader open it in their own browser with
 * `localStorage["aitu.pdfImport"] = "1"`. To open it for everyone again, return true here.
 */

const KEY = "aitu.pdfImport";

export function pdfImportOpen(): boolean {
  try {
    return window.localStorage.getItem(KEY) === "1";
  } catch {
    return false;
  }
}
