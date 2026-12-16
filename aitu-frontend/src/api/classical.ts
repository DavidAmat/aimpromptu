/**
 * `/classical` — the classical works: pieces read from a sheet-music PDF, filed as composer, genre, works
 * (implementation 09, Phase 6, section 3.3). A work is a normal project of the vault with one catalog row, so it
 * opens, plays and is deleted as any project (`DELETE /projects/{id}`); this module lists the rows and edits their
 * details. Mirrors `aitu-backend/src/aitu_backend/api/classical.py`.
 */

import { buildUrl, request } from "./client";

/** Where a composer's name came from; `folder` and `none` were not printed in the score. */
export type ComposerSource = "folder" | "printed" | "user" | "none";
/** Where a genre came from; `filename`, `folder` and `none` were not printed in the score. */
export type GenreSource = "title" | "group" | "filename" | "folder" | "none" | "user";

/** One work, in the order the backend sorts them (composers and genres by name, "Other" last; then opus). */
export interface WorkRow {
  /** The vault project of the work (its id is the id of its first part's project, as `ProjectRow.id`). */
  projectId: string;
  /** The first part of the project: what the piece's address opens. */
  partId: string;
  title: string;
  composer: string;
  composerSource: ComposerSource;
  genre: string;
  genreSource: GenreSource;
  opus: string | null;
  number: string | null;
  musicalKey: string | null;
  catalogue: string | null;
  /** The reading was unsure, or the work has no printed title: a save clears it. */
  review: boolean;
  /** The file name of the book, never a path. */
  sourceFile: string;
  firstPage: number | null;
  lastPage: number | null;
  /**
   * The version of the work's opening (its first right-hand notes, drawn and played from its sheet); it changes when the
   * sheet changes and goes in the two addresses (`openingSvgUrl`, `openingWavUrl`). `null`: the work has no sheet.
   */
  opening: string | null;
}

/** The fields **Edit details** changes. An empty optional field clears it; an empty title, composer or genre is refused. */
export interface WorkChanges {
  title?: string;
  composer?: string;
  genre?: string;
  opus?: string;
  number?: string;
  musicalKey?: string;
  catalogue?: string;
}

/** What **Rename** on a composer (`genre: null`) or on one genre of a composer sends. */
export interface RenameTarget {
  composer: string;
  genre: string | null;
  name: string;
}

/** The picture of a work's opening: the right hand alone on one staff, black on transparent. Only for a work with an `opening`. */
export const openingSvgUrl = (work: Pick<WorkRow, "projectId" | "opening">) =>
  buildUrl(`/classical/works/${work.projectId}/opening.svg`, { v: work.opening ?? undefined });

/** The sound of a work's opening: both hands, about 8 seconds at most. */
export const openingWavUrl = (work: Pick<WorkRow, "projectId" | "opening">) =>
  buildUrl(`/classical/works/${work.projectId}/opening.wav`, { v: work.opening ?? undefined });

export const classicalApi = {
  works: (signal?: AbortSignal) =>
    request<{ works: WorkRow[] }>("/classical/works", { signal }).then((answer) => answer.works),

  /** Rename a composer, or one genre of a composer; a name that exists joins the two. Answers how many works changed. */
  rename: (target: RenameTarget) =>
    request<{ works: number }>("/classical/rename", { method: "POST", body: target }),

  /** Delete a work: its piece and its copies from other books. */
  remove: (projectId: string) => request<{ projects: number }>(`/classical/works/${projectId}`, { method: "DELETE" }),

  /** Save details. Any save, even with no change, takes the Check mark off. */
  update: (projectId: string, changes: WorkChanges) =>
    request<WorkRow>(`/classical/works/${projectId}`, { method: "PATCH", body: changes }),
};
