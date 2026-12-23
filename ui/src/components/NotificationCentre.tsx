import { Bell, BellOff, CalendarClock, Code2, Ghost, GraduationCap, Sparkles, type LucideIcon } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";
import type { NotificationCentre as Centre, NotificationItem } from "../api/types";
import { useApp } from "../state/context";
import { useResource } from "../state/useResource";
import { Time } from "./ui";

const ICONS: Record<string, LucideIcon> = {
  reminder: CalendarClock, schedule: CalendarClock, engineering: Code2, phantom: Ghost, dsa: GraduationCap,
};

function where(source: string): string {
  return ({ reminder: "Reminder", schedule: "Scheduled check", engineering: "Engineering team", phantom: "Phantom Mode" } as Record<string, string>)[source] ?? "XENIO";
}

/** The notification centre: everything XENIO told you (reminders, schedules, the team, Phantom Mode), kept until you
 *  clear it. The bell shows how many are unread; opening it and closing it again marks them read. */
export function NotificationCentre() {
  const { app } = useApp();
  const res = useResource((s) => app.api.notifications(s), ["notifications"]);
  const [shown, setShown] = useState<Centre | null>(null);
  const [open, setOpen] = useState(false);
  const [up, setUp] = useState(false);  // the bell is low on the screen: the panel opens above it
  const button = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const id = useId();
  const data = shown ?? res.data;
  const unread = data?.unread ?? 0;

  useEffect(() => { setShown(null); }, [res.data]);

  const act = (op: "read" | "clear") => app.api.notificationsOp(op).then(setShown).catch((e: Error) =>
    app.store.notify({ tone: "danger", title: "The notifications could not be updated", message: e.message }));

  const close = (focus = true) => {
    setOpen(false);
    if (unread > 0) void act("read");
    if (focus) button.current?.focus();
  };

  useEffect(() => {
    if (!open) return;
    panel.current?.focus();
    const away = (e: PointerEvent) => {
      const t = e.target as Node;
      if (!panel.current?.contains(t) && !button.current?.contains(t)) close(false);
    };
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") { e.stopPropagation(); close(); } };
    document.addEventListener("pointerdown", away);
    document.addEventListener("keydown", key);
    return () => { document.removeEventListener("pointerdown", away); document.removeEventListener("keydown", key); };
  });  // re-bound each render: close() sees the current unread count

  if (data && !data.available) return null;
  const label = unread ? `Notifications, ${unread} unread` : "Notifications";
  return (
    <div className="notes">
      <button ref={button} type="button" className="icon-btn notes__bell" aria-label={label} title={label}
        aria-expanded={open} aria-controls={id} aria-haspopup="dialog" onClick={() => {
          if (open) return close();
          const r = button.current?.getBoundingClientRect();
          setUp(Boolean(r && r.top > window.innerHeight / 2));
          setOpen(true);
        }}>
        <Bell aria-hidden="true" size={18} />
        {unread > 0 && <span className="notes__count" aria-hidden="true">{unread > 9 ? "9+" : unread}</span>}
      </button>
      {open && (
        <div ref={panel} id={id} className={`notes__panel ${up ? "is-up" : ""}`} role="dialog" aria-label="Notifications" tabIndex={-1}>
          <div className="notes__head">
            <p className="notes__title">Notifications</p>
            {unread > 0 && <button type="button" className="notes__action" onClick={() => void act("read")}>Mark all read</button>}
            {(data?.items.length ?? 0) > 0 && <button type="button" className="notes__action" onClick={() => void act("clear")}>Clear</button>}
          </div>
          {!data && res.error && <p className="notes__empty">Could not load them: {res.error}</p>}
          {!data && !res.error && <p className="notes__empty">Loading…</p>}
          {data && data.items.length === 0 && (
            <p className="notes__empty"><BellOff size={16} aria-hidden="true" /> Nothing new. Reminders, schedules and the team's news land here.</p>
          )}
          {data && data.items.length > 0 && (
            <ul className="notes__list">
              {data.items.map((n) => <Note key={n.id} note={n} />)}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}

export function Note({ note }: { note: NotificationItem }) {
  const Icon = ICONS[note.source] ?? Sparkles;
  return (
    <li className={`notes__item ${note.read ? "" : "is-unread"} ${note.priority === "high" ? "is-high" : ""}`}>
      <Icon className="notes__icon" size={15} aria-hidden="true" />
      <div className="notes__body">
        <p className="notes__line"><strong>{note.title}</strong>{!note.read && <span className="sr-only"> (unread)</span>}</p>
        <p className="notes__message">{note.message}</p>
        <p className="notes__meta">{where(note.source)} · <Time iso={note.created} /></p>
      </div>
    </li>
  );
}
