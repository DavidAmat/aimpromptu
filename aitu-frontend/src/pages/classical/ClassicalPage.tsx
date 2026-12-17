/**
 * **Classical** (`/classical`, implementation 09, Phase 6, section 3.4): the works read from sheet-music PDFs, as a tree
 * of composer, genre and works. The master user's page, because only the master user ingests books.
 *
 * The tree looks as the Folders view of Projects (the same triangle and folder icons), but it takes the width of the
 * window and indents one step of 16 px. It is worked out from the rows (`classicalTree.ts`), so nothing is stored but the
 * open branches (`aitu.classical.open`, in the browser). Only the lines of open branches are drawn (`TreeRows.tsx`). A work's
 * row has a play button, its title and key, the opening (its first right-hand notes) that plays without opening the work,
 * **Check** when the reading was unsure and its pages; a click opens the piece, `⋯` has **Edit details** and **Delete**. The search above the tree
 * filters by title, composer, genre, opus, number and catalogue, and opens the branches that match. One composer only:
 * open at first. The arrow keys move through the rows, and open and close the branch under the cursor.
 */

import { useCallback, useDeferredValue, useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import Alert from "@mui/material/Alert";
import Box from "@mui/material/Box";
import InputAdornment from "@mui/material/InputAdornment";
import Skeleton from "@mui/material/Skeleton";
import Stack from "@mui/material/Stack";
import TextField from "@mui/material/TextField";
import Typography from "@mui/material/Typography";
import SearchIcon from "@mui/icons-material/Search";
import { useNavigate, useSearchParams } from "react-router-dom";
import { classicalApi, type WorkRow } from "../../api";
import { ROUTES } from "../../layout/routes";
import { ConfirmDialog, EmptyState, PageBody, PageHeader, PillButton } from "../../ui";
import { said } from "../library/shared";
import { TextDialog } from "../library/TextDialog";
import {
  composerKey,
  filterWorks,
  genreKey,
  groupWorks,
  SEARCH_DRAW_LIMIT,
  treeLines,
  wordsOf,
  workCount,
} from "./classicalTree";
import EditWorkDialog from "./EditWorkDialog";
import { BranchRow, WorkRowView } from "./TreeRows";
import { useOpeningPlayer } from "./useOpeningPlayer";

const OPEN_KEY = "aitu.classical.open";

/** The open branches kept in the browser; `null` when none were kept yet (the first visit). */
function storedOpen(): Set<string> | null {
  try {
    const raw = window.localStorage.getItem(OPEN_KEY);
    if (raw === null) return null;
    const value: unknown = JSON.parse(raw);
    return new Set(Array.isArray(value) ? value.filter((one): one is string => typeof one === "string") : []);
  } catch {
    return null;
  }
}

const sorted = (names: Iterable<string>) => [...new Set(names)].sort((a, b) => a.localeCompare(b, undefined, { sensitivity: "base" }));

/** The row's main button, which holds the focus of a line of the tree. */
const ROW_BUTTON = "[data-row-button]";

export function ClassicalPage() {
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const query = params.get("q") ?? "";
  const deferredQuery = useDeferredValue(query);
  const words = useMemo(() => wordsOf(deferredQuery), [deferredQuery]);
  const searching = words.length > 0;

  const [works, setWorks] = useState<WorkRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [reload, setReload] = useState(0);
  const [kept, setKept] = useState<Set<string> | null>(storedOpen);
  /** Branches the reader closed while a search had them all open; forgotten when the search changes. */
  const [searchClosed, setSearchClosed] = useState<Set<string>>(new Set());
  const [editing, setEditing] = useState<WorkRow | null>(null);
  const [deleting, setDeleting] = useState<WorkRow | null>(null);
  const [renaming, setRenaming] = useState<{ composer: string; genre: string | null } | null>(null);
  const [renameBusy, setRenameBusy] = useState(false);
  const [renameError, setRenameError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const tree = useRef<HTMLDivElement | null>(null);
  const { player, toggle: play } = useOpeningPlayer(setActionError);

  useEffect(() => {
    const controller = new AbortController();
    classicalApi
      .works(controller.signal)
      .then((list) => {
        setWorks(list);
        setError(null);
      })
      .catch((caught: unknown) => {
        if (!controller.signal.aborted) setError(said(caught, "The works could not be loaded."));
      });
    return () => controller.abort();
  }, [reload]);

  const composers = useMemo(() => (works ? sorted(works.map((work) => work.composer)) : []), [works]);
  const genres = useMemo(() => (works ? sorted(works.map((work) => work.genre)) : []), [works]);
  const shown = useMemo(() => (works ? filterWorks(works, words) : []), [works, words]);
  const groups = useMemo(() => groupWorks(shown), [shown]);

  // One composer only: open at first, until the reader chooses.
  const defaultOpen = useMemo(
    () => (groups.length === 1 && works && works.length > 0 ? new Set([composerKey(groups[0].name)]) : new Set<string>()),
    [groups, works],
  );
  const open = kept ?? defaultOpen;
  const isOpen = useCallback(
    (key: string) => (searching ? !searchClosed.has(key) : open.has(key)),
    [searching, searchClosed, open],
  );

  const keepOpen = useCallback((next: Set<string>) => {
    setKept(next);
    try {
      window.localStorage.setItem(OPEN_KEY, JSON.stringify([...next]));
    } catch {
      // Not kept for the next visit; the branches still open and close.
    }
  }, []);

  // The rows are memoised, so `toggle` must not change with every toggle: it reads the latest state from a ref.
  const latest = useRef({ searching, open });
  useEffect(() => {
    latest.current = { searching, open };
  });
  const toggle = useCallback(
    (key: string) => {
      const { searching: inSearch, open: now } = latest.current;
      if (inSearch) {
        setSearchClosed((closed) => {
          const next = new Set(closed);
          if (next.has(key)) next.delete(key);
          else next.add(key);
          return next;
        });
        return;
      }
      const next = new Set(now);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      keepOpen(next);
    },
    [keepOpen],
  );

  const lines = useMemo(
    () => treeLines(groups, isOpen, searching ? SEARCH_DRAW_LIMIT : undefined),
    [groups, isOpen, searching],
  );

  const setQuery = (value: string) => {
    setSearchClosed(new Set());
    setParams(
      (current) => {
        const out = new URLSearchParams(current);
        if (value) out.set("q", value);
        else out.delete("q");
        return out;
      },
      { replace: true },
    );
  };

  const saved = (row: WorkRow) => {
    setEditing(null);
    setWorks((list) => list?.map((one) => (one.projectId === row.projectId ? row : one)) ?? null);
    // Open where the work went, so it stays in sight; the list is read again for its new place.
    keepOpen(new Set([...open, composerKey(row.composer), genreKey(row.composer, row.genre)]));
    setReload((count) => count + 1);
  };

  /** The names a renamed branch would join: the other composers, or the other genres of its composer. */
  const namesBesides = (target: { composer: string; genre: string | null }) =>
    new Set(
      (target.genre === null ? composers : sorted((works ?? []).filter((work) => work.composer === target.composer).map((work) => work.genre)))
        .filter((name) => name !== (target.genre ?? target.composer))
        .map((name) => name.toLowerCase()),
    );

  const rename = async (target: { composer: string; genre: string | null }, name: string) => {
    setRenameBusy(true);
    setRenameError(null);
    try {
      await classicalApi.rename({ ...target, name });
      // The branch stays open under its new name, and so do the genres of a renamed composer.
      const next = new Set(open);
      if (target.genre === null) {
        for (const work of works ?? []) {
          if (work.composer === target.composer && next.has(genreKey(target.composer, work.genre))) next.add(genreKey(name, work.genre));
        }
        next.add(composerKey(name));
      } else {
        next.add(composerKey(target.composer));
        next.add(genreKey(target.composer, name));
      }
      keepOpen(next);
      setRenaming(null);
      setReload((count) => count + 1);
    } catch (caught) {
      setRenameError(said(caught, "That did not work."));
    } finally {
      setRenameBusy(false);
    }
  };

  const remove = async (work: WorkRow) => {
    setBusy(true);
    setActionError(null);
    try {
      await classicalApi.remove(work.projectId);
      setDeleting(null);
      setWorks((list) => list?.filter((one) => one.projectId !== work.projectId) ?? null);
    } catch (caught) {
      setActionError(said(caught, "The project could not be deleted."));
    } finally {
      setBusy(false);
    }
  };

  /** Arrows: up and down move between rows; right opens a branch, left closes it. */
  const onKeyDown = (event: KeyboardEvent<HTMLElement>) => {
    const target = event.target as HTMLElement;
    const item = target.closest<HTMLElement>('[role="treeitem"]');
    if (!item || !target.matches(ROW_BUTTON)) return;
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      const rows = [...(tree.current?.querySelectorAll<HTMLElement>(ROW_BUTTON) ?? [])];
      const next = rows[rows.indexOf(target) + (event.key === "ArrowDown" ? 1 : -1)];
      if (next) {
        event.preventDefault();
        next.focus();
      }
    } else if ((event.key === "ArrowRight" || event.key === "ArrowLeft") && item.dataset.branch) {
      const wasOpen = item.getAttribute("aria-expanded") === "true";
      if (wasOpen === (event.key === "ArrowLeft")) {
        event.preventDefault();
        toggle(item.dataset.branch);
      }
    }
  };

  const openWork = useCallback((work: WorkRow) => navigate(ROUTES.project(work.partId)), [navigate]);

  const treeView = (
    <Box
      role="tree"
      aria-label="Classical works"
      data-testid="classical-tree"
      ref={tree}
      onKeyDown={onKeyDown}
      // The rows lay themselves out by the width of the tree, not of the window.
      sx={{ containerType: "inline-size" }}
    >
      {lines.map((line) => {
        if (line.kind === "composer") {
          return (
            <BranchRow
              key={line.key}
              branch={line.key}
              level={1}
              composer={line.composer.name}
              genre={null}
              testId={`composer-${line.composer.name}`}
              name={line.composer.name}
              count={line.composer.count}
              open={line.open}
              onToggle={toggle}
              onRename={setRenaming}
            />
          );
        }
        if (line.kind === "genre") {
          return (
            <BranchRow
              key={line.key}
              branch={line.key}
              level={2}
              composer={line.composer}
              genre={line.genre.name}
              testId={`genre-${line.composer}-${line.genre.name}`}
              name={line.genre.name}
              count={line.genre.works.length}
              open={line.open}
              onToggle={toggle}
              onRename={setRenaming}
            />
          );
        }
        if (line.kind === "work") {
          const mine = player.id === line.work.projectId;
          return (
            <WorkRowView
              key={line.key}
              work={line.work}
              active={mine}
              duration={mine ? player.duration : null}
              onOpen={openWork}
              onEdit={setEditing}
              onDelete={setDeleting}
              onPlay={play}
            />
          );
        }
        return (
          <Typography key="more" color="text.secondary" sx={{ px: 1.5, py: 1.25, fontSize: 14 }} role="status">
            {line.hidden.toLocaleString("en")} more works. Type more to narrow the search.
          </Typography>
        );
      })}
    </Box>
  );

  const total = works?.length ?? 0;
  return (
    <PageBody wide>
      <PageHeader title="Classical" />
      {works && total > 0 ? (
        <Stack direction="row" useFlexGap spacing={1} sx={{ alignItems: "center", flexWrap: "wrap", rowGap: 1, pt: 1, pb: 1 }}>
          <TextField
            size="small"
            placeholder="Search works"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            slotProps={{
              htmlInput: { "aria-label": "Search works", "data-testid": "classical-search" },
              input: {
                startAdornment: (
                  <InputAdornment position="start">
                    <SearchIcon fontSize="small" />
                  </InputAdornment>
                ),
              },
            }}
            sx={{ width: { xs: "100%", sm: 320 } }}
          />
          <Typography
            sx={{ fontSize: 13, color: "text.secondary", ml: { sm: "auto" }, fontVariantNumeric: "tabular-nums" }}
            data-testid="classical-total"
            role="status"
          >
            {searching ? `${shown.length.toLocaleString("en")} of ${workCount(total)}` : workCount(total)}
          </Typography>
        </Stack>
      ) : null}

      {actionError && !deleting ? (
        <Alert severity="error" onClose={() => setActionError(null)} sx={{ mb: 2 }}>
          {actionError}
        </Alert>
      ) : null}

      {error ? (
        <EmptyState
          message={`The works could not be loaded: ${error}`}
          action={<PillButton onClick={() => setReload((count) => count + 1)}>Try again</PillButton>}
        />
      ) : works === null ? (
        <Stack spacing={1} sx={{ pt: 1 }} aria-busy>
          {Array.from({ length: 6 }, (_, row) => (
            <Skeleton key={row} variant="rounded" height={44} />
          ))}
        </Stack>
      ) : total === 0 ? (
        <EmptyState message="No classical works yet." />
      ) : searching && shown.length === 0 ? (
        <EmptyState message="No works match" action={<PillButton onClick={() => setQuery("")}>Clear</PillButton>} />
      ) : (
        <Box sx={{ pt: 0.5, mb: 4 }}>{treeView}</Box>
      )}

      {renaming ? (
        <TextDialog
          key={`${renaming.composer}/${renaming.genre ?? ""}`}
          title={`Rename “${renaming.genre ?? renaming.composer}”`}
          label="Name"
          initial={renaming.genre ?? renaming.composer}
          confirmLabel="Rename"
          confirmLabelFor={(value) => (namesBesides(renaming).has(value.toLowerCase()) ? "Join" : "Rename")}
          busy={renameBusy}
          error={renameError}
          onCancel={() => {
            setRenaming(null);
            setRenameError(null);
          }}
          onConfirm={(name) => void rename(renaming, name)}
        />
      ) : null}

      {editing ? (
        <EditWorkDialog
          key={editing.projectId}
          work={editing}
          composers={composers}
          genres={genres}
          onClose={() => setEditing(null)}
          onSaved={saved}
        />
      ) : null}

      <ConfirmDialog
        open={deleting !== null}
        title={`Delete “${deleting?.title || "Untitled project"}”?`}
        message={
          <>
            The audio, the notes and the piano sheet of this project are deleted. This cannot be undone.
            {actionError ? (
              <Typography color="error" sx={{ mt: 1 }}>
                {actionError}
              </Typography>
            ) : null}
          </>
        }
        confirmLabel="Delete project"
        danger
        busy={busy}
        onConfirm={() => deleting && void remove(deleting)}
        onCancel={() => {
          setDeleting(null);
          setActionError(null);
        }}
      />
    </PageBody>
  );
}

export default ClassicalPage;
