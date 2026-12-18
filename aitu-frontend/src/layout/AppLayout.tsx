/**
 * The app's frame: the sidebar and the routed page (implementation 02, plan section 6.2).
 *
 * The sidebar shows the sections that exist: **Projects**, **My library** (**Songs**, **Artists**;
 * Phase 6; **Playlists**, Phase 10; **Shared**, Phase 14), **Public library** (**Songs**, **Artists**,
 * **Playlists**, Phase 13), **Requests** (Phase 14), and for the master user **Admin**: **Review**
 * (Phase 14), **Users** and **Lab** (the video reader). **Classical** (implementation 09, Phase 6) is the master
 * user's, under **Projects**. The number beside **Requests** is the user's
 * requests with changes asked, and beside **Review** the requests waiting for a review: counted
 * again on every move between pages and when a request changes.
 * It is open on the list pages and closed inside a project, where the piano roll and the piano
 * sheet need the width; the reader's own choice holds until they move between the two kinds of page.
 *
 * `⌘K` (`Ctrl+K`) opens **Search** from anywhere.
 *
 * The user menu at the bottom (Phase 4): the username, **Change password**, **Share my library**
 * (Phase 14), the theme (Light, Dark or the system's), **Keyboard shortcuts** and **Sign out**.
 */

import { useEffect, useState } from "react";
import Box from "@mui/material/Box";
import ButtonBase from "@mui/material/ButtonBase";
import ListItemIcon from "@mui/material/ListItemIcon";
import Divider from "@mui/material/Divider";
import ListItemText from "@mui/material/ListItemText";
import Menu from "@mui/material/Menu";
import MenuItem from "@mui/material/MenuItem";
import { useColorScheme } from "@mui/material/styles";
import Typography from "@mui/material/Typography";
import useMediaQuery from "@mui/material/useMediaQuery";
import FolderIcon from "@mui/icons-material/FolderOutlined";
import FolderSharedIcon from "@mui/icons-material/FolderSharedOutlined";
import InboxIcon from "@mui/icons-material/MoveToInboxOutlined";
import OutboxIcon from "@mui/icons-material/OutboxOutlined";
import ShareIcon from "@mui/icons-material/ShareOutlined";
import GroupIcon from "@mui/icons-material/GroupOutlined";
import KeyboardIcon from "@mui/icons-material/KeyboardOutlined";
import LibraryMusicIcon from "@mui/icons-material/LibraryMusicOutlined";
import KeyIcon from "@mui/icons-material/KeyOutlined";
import LogoutIcon from "@mui/icons-material/LogoutOutlined";
import MicIcon from "@mui/icons-material/MicExternalOnOutlined";
import PlaylistIcon from "@mui/icons-material/QueueMusicOutlined";
import PersonIcon from "@mui/icons-material/PersonOutlined";
import PianoIcon from "@mui/icons-material/PianoOutlined";
import PublicIcon from "@mui/icons-material/PublicOutlined";
import ScienceIcon from "@mui/icons-material/ScienceOutlined";
import SettingsIcon from "@mui/icons-material/SettingsOutlined";
import { Outlet, useLocation, useNavigate } from "react-router-dom";
import { requestsApi } from "../api";
import { COUNTS_EVENT } from "../pages/requests/words";
import { useAuth } from "../state/authContext";
import { AppShell, radius, Segmented, Sidebar, type SidebarGroup } from "../ui";
import PasswordDialog from "./PasswordDialog";
import { ROUTES } from "./routes";
import { SECTION_EVENT, type Section } from "./section";
import SearchDialog from "./SearchDialog";
import ShareDialog from "./ShareDialog";
import ShortcutsDialog from "./ShortcutsDialog";

/** A project page (its steps, Notes Falling), where the sidebar starts closed. */
function areaOf(pathname: string): "project" | "list" {
  return /^\/projects\/(?!$)/.test(pathname) ? "project" : "list";
}

type ThemeChoice = "light" | "dark" | "system";

function UserMenu({ open }: { open: boolean }) {
  const { user, signOut } = useAuth();
  const navigate = useNavigate();
  const { mode, setMode } = useColorScheme();
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const [shortcuts, setShortcuts] = useState(false);
  const [password, setPassword] = useState(false);
  const [sharing, setSharing] = useState(false);
  const name = user?.username ?? "";
  return (
    <>
      <ButtonBase
        onClick={(event) => setAnchor(event.currentTarget)}
        aria-label={`Account: ${name}`}
        sx={(theme) => ({
          width: "100%",
          height: 40,
          px: 1,
          gap: 1.25,
          justifyContent: open ? "flex-start" : "center",
          borderRadius: `${radius.row}px`,
          "&:hover": { backgroundColor: (theme.vars ?? theme).palette.action.hover },
        })}
      >
        <Box
          sx={{
            width: 26,
            height: 26,
            borderRadius: "50%",
            backgroundColor: "text.primary",
            color: "background.paper",
            display: "grid",
            placeItems: "center",
            flexShrink: 0,
          }}
        >
          <PersonIcon sx={{ fontSize: 16 }} />
        </Box>
        {open ? (
          <Typography noWrap sx={{ fontSize: 14 }} title={name}>
            {name}
          </Typography>
        ) : null}
      </ButtonBase>
      <Menu
        anchorEl={anchor}
        open={anchor !== null}
        onClose={() => setAnchor(null)}
        anchorOrigin={{ vertical: "top", horizontal: "left" }}
        transformOrigin={{ vertical: "bottom", horizontal: "left" }}
      >
        <Box sx={{ px: 2, pt: 0.5, pb: 1 }}>
          <Typography noWrap sx={{ fontSize: 14, fontWeight: 600 }} title={name}>
            {name}
          </Typography>
          <Typography sx={{ fontSize: 13, color: "text.secondary" }}>
            {user?.isMaster ? "Master user" : "User"}
          </Typography>
        </Box>
        <Divider />
        <MenuItem
          onClick={() => {
            setAnchor(null);
            setPassword(true);
          }}
        >
          <ListItemIcon>
            <KeyIcon fontSize="small" />
          </ListItemIcon>
          <ListItemText>Change password</ListItemText>
        </MenuItem>
        <MenuItem
          onClick={() => {
            setAnchor(null);
            setSharing(true);
          }}
        >
          <ListItemIcon>
            <ShareIcon fontSize="small" />
          </ListItemIcon>
          <ListItemText>Share my library</ListItemText>
        </MenuItem>
        <Box sx={{ px: 2, py: 1 }}>
          <Segmented<ThemeChoice>
            label="Theme"
            size="small"
            value={(mode as ThemeChoice | undefined) ?? "light"}
            onChange={(value) => setMode(value)}
            options={[
              { value: "light", label: "Light" },
              { value: "dark", label: "Dark" },
              { value: "system", label: "System", tooltip: "Follow this device's setting" },
            ]}
          />
        </Box>
        <MenuItem
          onClick={() => {
            setAnchor(null);
            setShortcuts(true);
          }}
        >
          <ListItemIcon>
            <KeyboardIcon fontSize="small" />
          </ListItemIcon>
          <ListItemText>Keyboard shortcuts</ListItemText>
        </MenuItem>
        <Divider />
        <MenuItem
          onClick={() => {
            setAnchor(null);
            void signOut().then(() => navigate(ROUTES.login, { replace: true }));
          }}
        >
          <ListItemIcon>
            <LogoutIcon fontSize="small" />
          </ListItemIcon>
          <ListItemText>Sign out</ListItemText>
        </MenuItem>
      </Menu>
      <ShortcutsDialog open={shortcuts} onClose={() => setShortcuts(false)} />
      <PasswordDialog open={password} onClose={() => setPassword(false)} />
      {sharing ? <ShareDialog onClose={() => setSharing(false)} /> : null}
    </>
  );
}

export function AppLayout() {
  const { user } = useAuth();
  const { pathname } = useLocation();
  const area = areaOf(pathname);
  const narrow = useMediaQuery("(max-width:899px)");
  const [choice, setChoice] = useState<{ area: string; open: boolean } | null>(null);
  const [searching, setSearching] = useState(false);
  const open = !narrow && (choice?.area === area ? choice.open : area === "list");
  const [counts, setCounts] = useState({ mine: 0, review: 0 });
  const [recount, setRecount] = useState(0);
  // A classical work opens under /projects, and says so: the sidebar marks Classical then.
  const [section, setSection] = useState<Section>(null);
  useEffect(() => {
    const on = (event: Event) => setSection((event as CustomEvent<Section>).detail);
    window.addEventListener(SECTION_EVENT, on);
    return () => window.removeEventListener(SECTION_EVENT, on);
  }, []);

  // The numbers beside Requests and Review: counted again on each page, and when a request changes.
  useEffect(() => {
    const again = () => setRecount((count) => count + 1);
    window.addEventListener(COUNTS_EVENT, again);
    return () => window.removeEventListener(COUNTS_EVENT, again);
  }, []);
  useEffect(() => {
    if (!user) return;
    const controller = new AbortController();
    requestsApi
      .counts(controller.signal)
      .then(setCounts)
      .catch(() => undefined);
    return () => controller.abort();
  }, [user, pathname, recount]);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setSearching(true);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const under = (prefix: string) => pathname === prefix || pathname.startsWith(`${prefix}/`);
  const groups: SidebarGroup[] = [
    {
      items: [
        { label: "Projects", to: ROUTES.projects, icon: <FolderIcon />, active: under(ROUTES.projects) && section !== "classical" },
        ...(user?.isMaster
          ? [{ label: "Classical", to: ROUTES.classical, icon: <PianoIcon />, active: under(ROUTES.classical) || section === "classical" }]
          : []),
      ],
    },
    {
      heading: "My library",
      items: [
        { label: "Songs", to: ROUTES.librarySongs, icon: <LibraryMusicIcon />, active: under(ROUTES.librarySongs) },
        { label: "Artists", to: ROUTES.libraryArtists, icon: <MicIcon />, active: under(ROUTES.libraryArtists) },
        {
          label: "Playlists",
          to: ROUTES.libraryPlaylists,
          icon: <PlaylistIcon />,
          active: under(ROUTES.libraryPlaylists),
        },
        { label: "Shared", to: ROUTES.libraryShared, icon: <FolderSharedIcon />, active: under(ROUTES.libraryShared) },
      ],
    },
    {
      heading: "Public library",
      items: [
        { label: "Songs", to: ROUTES.publicSongs, icon: <PublicIcon />, active: under(ROUTES.publicSongs) },
        { label: "Artists", to: ROUTES.publicArtists, icon: <MicIcon />, active: under(ROUTES.publicArtists) },
        {
          label: "Playlists",
          to: ROUTES.publicPlaylists,
          icon: <PlaylistIcon />,
          active: under(ROUTES.publicPlaylists),
        },
      ],
    },
  ];
  groups.push({
    items: [
      { label: "Requests", to: ROUTES.requests, icon: <OutboxIcon />, active: under(ROUTES.requests), count: counts.mine },
    ],
  });
  if (user?.isMaster) {
    groups.push({
      heading: "Admin",
      items: [
        {
          label: "Review",
          to: ROUTES.adminRequests,
          icon: <InboxIcon />,
          active: under(ROUTES.adminRequests),
          count: counts.review,
        },
        { label: "Users", to: ROUTES.adminUsers, icon: <GroupIcon />, active: under(ROUTES.adminUsers) },
        { label: "Lab", to: ROUTES.lab, icon: <ScienceIcon />, active: under(ROUTES.lab) },
      ],
    });
  }

  // Settings (implementation 10, Phase 2): last, for every signed-in user, just above the user menu.
  groups.push({
    items: [{ label: "Settings", to: ROUTES.settings, icon: <SettingsIcon />, active: under(ROUTES.settings) }],
  });

  return (
    <AppShell
      sidebar={
        <Sidebar
          open={open}
          onToggle={() => setChoice({ area, open: !open })}
          onSearch={() => setSearching(true)}
          groups={groups}
          home={ROUTES.projects}
          footer={<UserMenu open={open} />}
        />
      }
    >
      <Outlet />
      <SearchDialog open={searching} onClose={() => setSearching(false)} />
    </AppShell>
  );
}

export default AppLayout;
