/**
 * **Search** (`⌘K` or `Ctrl+K`): find a song of My library or a project, and open it (plan section
 * 6.2).
 *
 * It looks at the songs of the Private Library (by title and artist), the projects of Projects
 * (by title) and, for the master user, the classical works (by title, composer, genre, opus, number and
 * catalogue; they are not in the project list), which load when the dialog opens and are filtered live. Under them come the Public
 * Library's most popular songs and artists that match (Phase 13), asked of the backend after a
 * pause in the typing (it has about 9,000 songs). The arrows move through the results and Enter
 * opens the one marked.
 */

import { useEffect, useMemo, useState } from "react";
import Box from "@mui/material/Box";
import Dialog from "@mui/material/Dialog";
import InputBase from "@mui/material/InputBase";
import List from "@mui/material/List";
import ListItemButton from "@mui/material/ListItemButton";
import Skeleton from "@mui/material/Skeleton";
import Stack from "@mui/material/Stack";
import Typography from "@mui/material/Typography";
import SearchIcon from "@mui/icons-material/Search";
import { useNavigate } from "react-router-dom";
import { classicalApi, libraryApi, projectsApi, publicApi } from "../api";
import { useAuth } from "../state/authContext";
import { matchesWork, wordsOf } from "../pages/classical/classicalTree";
import { ROUTES } from "./routes";
import { relativeTime } from "../ui";

export interface SearchDialogProps {
  open: boolean;
  onClose: () => void;
}

const MAX_RESULTS = 50;

/** One thing the search can open. */
interface Found {
  key: string;
  title: string;
  /** What is shown on the right: a song's artists, or when a project changed. */
  detail: string;
  /** What the words are matched against. */
  text: string;
  /** Its own way to match the query, in place of `text`: a classical work compares numbers whole. */
  matches?: (query: string) => boolean;
  to: string;
}

export function SearchDialog({ open, onClose }: SearchDialogProps) {
  const navigate = useNavigate();
  const { user } = useAuth();
  const isMaster = user?.isMaster ?? false;
  const [items, setItems] = useState<Found[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [marked, setMarked] = useState(0);
  const [found, setFound] = useState<{ query: string; items: Found[] } | null>(null);

  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    Promise.all([
      libraryApi.songs(controller.signal),
      projectsApi.list(["vault"], controller.signal),
      // The works are the master user's; a failure here leaves the rest of the search as it was.
      isMaster ? classicalApi.works(controller.signal).catch(() => []) : Promise.resolve([]),
    ])
      .then(([songs, projects, works]) => {
        const found: Found[] = [
          ...songs.map((song) => {
            const artists = song.artists.map((artist) => artist.name).join(", ");
            return {
              key: `song-${song.id}`,
              title: song.title,
              detail: artists || "Song",
              text: `${song.title} ${artists}`.toLowerCase(),
              to: ROUTES.librarySong(song.id),
            };
          }),
          ...projects.map((project) => ({
            key: `project-${project.id}`,
            title: project.title || "Untitled project",
            detail: relativeTime(project.updatedAt ?? project.createdAt),
            text: (project.title || "Untitled project").toLowerCase(),
            to: ROUTES.project(project.parts[0] ?? project.id),
          })),
          ...works.map((work) => {
            const detail = [work.composer, work.genre].join(", ");
            return {
              key: `work-${work.projectId}`,
              title: work.title,
              detail,
              text: "",
              matches: (query: string) => matchesWork(work, wordsOf(query)),
              to: ROUTES.project(work.partId),
            };
          }),
        ];
        setItems(found);
        setError(null);
      })
      .catch((caught: unknown) => {
        if (!controller.signal.aborted) setError(caught instanceof Error ? caught.message : "The search could not be loaded.");
      });
    return () => controller.abort();
  }, [open, isMaster]);

  // The Public Library: its most popular matches, once the typing pauses.
  useEffect(() => {
    const typed = query.trim();
    if (!open || typed.length < 2) return;
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      publicApi
        .suggest(typed, { limit: 6 }, controller.signal)
        .then((answer) =>
          setFound({
            query: typed,
            items: [
              ...answer.songs.map((song) => ({
                key: `public-song-${song.id}`,
                title: song.title,
                detail: `${song.artists.map((artist) => artist.name).join(", ") || "Song"}, Public library`,
                text: "",
                to: ROUTES.publicSong(song.id),
              })),
              ...answer.artists.map((artist) => ({
                key: `public-artist-${artist.id}`,
                title: artist.name,
                detail: "Artist, Public library",
                text: "",
                to: ROUTES.publicArtist(artist.id),
              })),
            ],
          }),
        )
        .catch(() => undefined);
    }, 200);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [open, query]);

  const results = useMemo(() => {
    const words = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
    const all = items ?? [];
    const matching = words.length === 0 ? all : all.filter((item) => item.matches?.(query) ?? words.every((word) => item.text.includes(word)));
    const fromPublic = found && found.query === query.trim() && words.length > 0 ? found.items : [];
    return [...matching.slice(0, MAX_RESULTS), ...fromPublic];
  }, [items, query, found]);

  const close = () => {
    setQuery("");
    setMarked(0);
    onClose();
  };

  const openItem = (item: Found | undefined) => {
    if (!item) return;
    close();
    navigate(item.to);
  };

  return (
    <Dialog
      open={open}
      onClose={close}
      fullWidth
      maxWidth="sm"
      slotProps={{ paper: { sx: { alignSelf: "flex-start", mt: "12vh" } } }}
    >
      <Stack direction="row" spacing={1.5} sx={{ alignItems: "center", px: 2, py: 1.5, borderBottom: 1, borderColor: "divider" }}>
        <SearchIcon fontSize="small" sx={{ color: "text.secondary" }} />
        <InputBase
          autoFocus
          fullWidth
          placeholder="Search songs, artists and projects"
          value={query}
          onChange={(event) => {
            setQuery(event.target.value);
            setMarked(0);
          }}
          onKeyDown={(event) => {
            if (event.key === "ArrowDown") {
              event.preventDefault();
              setMarked((at) => Math.min(results.length - 1, at + 1));
            } else if (event.key === "ArrowUp") {
              event.preventDefault();
              setMarked((at) => Math.max(0, at - 1));
            } else if (event.key === "Enter") {
              event.preventDefault();
              openItem(results[marked]);
            }
          }}
          inputProps={{ "aria-label": "Search songs, artists and projects" }}
          sx={{ fontSize: 16 }}
        />
      </Stack>
      <Box sx={{ maxHeight: "50vh", overflowY: "auto", p: 0.75 }}>
        {error ? (
          <Typography color="error" sx={{ p: 2 }}>
            {error}
          </Typography>
        ) : items === null ? (
          <Stack spacing={1} sx={{ p: 1 }}>
            {[0, 1, 2].map((row) => (
              <Skeleton key={row} variant="rounded" height={36} />
            ))}
          </Stack>
        ) : results.length === 0 ? (
          <Typography color="text.secondary" sx={{ p: 2 }}>
            {query ? `Nothing matches “${query}”` : "No songs or projects yet"}
          </Typography>
        ) : (
          <List dense disablePadding aria-label="Results">
            {results.map((item, index) => (
              <ListItemButton
                key={item.key}
                selected={index === marked}
                onClick={() => openItem(item)}
                onMouseMove={() => setMarked(index)}
                sx={{ borderRadius: 1, py: 1 }}
              >
                <Typography noWrap title={item.title} sx={{ flex: 1, minWidth: 0 }}>
                  {item.title}
                </Typography>
                <Typography variant="body2" color="text.secondary" noWrap sx={{ ml: 2, flexShrink: 0, maxWidth: "40%" }}>
                  {item.detail}
                </Typography>
              </ListItemButton>
            ))}
          </List>
        )}
      </Box>
    </Dialog>
  );
}

export default SearchDialog;
