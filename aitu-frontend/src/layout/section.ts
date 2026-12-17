/**
 * The section of the sidebar a page belongs to when its address does not say so (implementation 09, Phase 6b). A classical
 * work opens at `/projects/<id>`, but the sidebar should mark **Classical**: the piece page announces it while it shows such
 * a work (`announceSection("classical")`) and takes it back when it goes (`announceSection(null)`); the layout listens.
 */

export const SECTION_EVENT = "aitu:section";
export type Section = "classical" | null;

export function announceSection(section: Section) {
  window.dispatchEvent(new CustomEvent<Section>(SECTION_EVENT, { detail: section }));
}
