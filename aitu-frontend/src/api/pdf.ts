/**
 * `/pdf` — the PDF of a printed piano sheet becomes a piece (implementation 07, Phases 7 and 8).
 *
 * The PDF is uploaded as a new project (no notes yet), the user chooses the pages of the piece, and a job reads
 * them and writes the notes and the sheet. The sheet is kept as printed, and the piece plays a piano sound made
 * from its notes.
 */

import { buildUrl, request, upload } from "./client";

/** The last reading of a PDF piece. */
export interface PdfReading {
  pages: number[];
  notes: number;
  /** `cuda` or `cpu`. */
  device: string;
  seconds: number;
}

/** What a piece knows of its PDF (`GET /pdf/{uuid}`). */
export interface PdfInfo {
  fileName: string;
  pages: number;
  sizeBytes: number;
  uploaded: string;
  /** The last reading, once the pages were read. */
  read?: PdfReading | null;
  /** The job reading the pages now. */
  jobId: string | null;
}

export interface PdfUploaded {
  projectId: string;
  partId: string;
  title: string;
  pages: number;
}

export interface PdfReadHandle {
  jobId: string;
  status: string;
  pages: number[];
  /** Where the reading runs: `cuda` (a page in about 2 s) or `cpu` (about 45 s a page); empty when it was already going. */
  device: string;
}

/** The most pages one piece reads (`pdf_piece.piece.MAX_PAGES_READ`). */
export const MAX_PDF_PAGES_READ = 60;

/** About how long one page takes, in seconds, where the reading runs (the measures of implementation 08, Phase 5, rounded up). */
export const PDF_SECONDS_PER_PAGE: Record<string, number> = { cuda: 30, cpu: 150 };

export const pdfApi = {
  upload: (file: File) => upload<PdfUploaded>("/pdf/upload", file),

  get: (uuid: string, signal?: AbortSignal) => request<PdfInfo>(`/pdf/${uuid}`, { signal }),

  /** A grey picture of one page (from 1), `width` pixels wide (80 to 1 600). */
  pageUrl: (uuid: string, page: number, width: number) => buildUrl(`/pdf/${uuid}/pages/${page}.png`, { width }),

  /** Read these pages into the piece (`"1-3, 5"` or a list), as a job. */
  read: (uuid: string, pages: string | number[]) =>
    request<PdfReadHandle>(`/pdf/${uuid}/read`, { method: "POST", body: { pages } }),

  stop: (uuid: string) => request<{ stopped: boolean }>(`/pdf/${uuid}/read/stop`, { method: "POST" }),

  /** The SSE stream of a reading: stages `measure`, `read` (one tick per page), `write`. */
  progressUrl: (jobId: string) => buildUrl(`/pdf/progress/${jobId}`),
};
