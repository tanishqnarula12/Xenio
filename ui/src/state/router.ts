import { useEffect, useState } from "react";

export const PAGES = [
  { id: "home", label: "Home" },
  { id: "chat", label: "Chat" },
  { id: "today", label: "Today" }, // the daily brief (2026-12-11)
  { id: "myday", label: "My day" }, // planned in your own words (2026-12-26)
  { id: "mail", label: "Mail" }, // the mailroom: letters that wait for your yes (2026-12-23)
  { id: "warroom", label: "War Room" },
  { id: "meetings", label: "Meetings" },
  { id: "agents", label: "Agents", hidden: true }, // they live in the War Room now; old links still work
  { id: "orchestration", label: "Orchestration", hidden: true },
  { id: "tasks", label: "Tasks & projects" },
  { id: "schedules", label: "Schedules" },
  { id: "tools", label: "Skills & tools" },
  { id: "memory", label: "Memory" },
  { id: "learn", label: "Learn" },
  { id: "practice", label: "DSA" }, // the coach's own page: problem lists, roadmap, the full-screen editor
  { id: "profile", label: "Profile" },
  { id: "activity", label: "Activity", hidden: true },
  { id: "approvals", label: "Approvals", hidden: true },
  { id: "integrations", label: "Integrations", hidden: true },
  { id: "system", label: "System", hidden: true },
  { id: "settings", label: "Settings" },
] as const;
// 2026-12-08: the sidebar keeps what is used every day. Hidden pages still open from their links (Settings lists them),
// Approvals shows in the sidebar only while something waits, and Profile and Settings sit at the bottom.
export const BOTTOM_PAGES = ["profile", "settings"] as const;

export type PageId = (typeof PAGES)[number]["id"];

export interface Route {
  page: PageId;
  param: string | null;
}

export function parseRoute(hash: string): Route {
  const [page = "home", param = null] = hash.replace(/^#\/?/, "").split("/").map(decodeURIComponent);
  const known = PAGES.find((p) => p.id === page);
  return { page: known ? known.id : "home", param: known ? param : null };
}

export function href(page: PageId, param?: string): string {
  return `#/${page}${param ? `/${encodeURIComponent(param)}` : ""}`;
}

export function useRoute(): Route {
  const [route, setRoute] = useState(() => parseRoute(window.location.hash));
  useEffect(() => {
    const onHash = () => setRoute(parseRoute(window.location.hash));
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);
  return route;
}
