import { BellOff } from "lucide-react";
import { useEffect } from "react";
import { PendingApprovals } from "../components/Conversation";
import { Note } from "../components/NotificationCentre";
import { useApp, useAppState } from "../state/context";
import { href } from "../state/router";
import { useResource } from "../state/useResource";

/** What waits for you, then everything XENIO told you. Reading it here marks it read, on the Mac too. */
export function Inbox() {
  const { app } = useApp();
  const approvals = useAppState((s) => s.approvals.length);
  const notes = useResource((s) => app.api.notifications(s), ["notifications"]);
  const unread = notes.data?.unread ?? 0;
  useEffect(() => {
    if (!unread) return;
    const id = window.setTimeout(() => void app.api.notificationsOp("read").catch(() => undefined), 2500); // long enough to see what is new
    return () => window.clearTimeout(id);
  }, [unread, app]);
  return (
    <div className="ph-page">
      <h1>Inbox</h1>
      {approvals > 0 && <section aria-label="Waiting for your yes" className="ph-asks"><PendingApprovals /></section>}
      {notes.data?.items.length ? (
        <>
          <div className="ph-page__row"><h2>From XENIO</h2>
            <button type="button" className="notes__action" onClick={() => void app.api.notificationsOp("clear").then(() => notes.reload(), () => undefined)}>Clear</button></div>
          <ul className="notes__list ph-notes">{notes.data.items.map((n) => <Note key={n.id} note={n} />)}</ul>
        </>
      ) : notes.data && !approvals ? (
        <div className="ph-empty"><BellOff size={26} aria-hidden="true" /><p>All clear.</p><p className="meta">Reminders, finished work and questions from XENIO land here.</p></div>
      ) : notes.error ? <p className="error-text">{notes.error}</p> : null}
      <p className="ph-page__more"><a href={href("activity")}>Everything XENIO did</a></p>
    </div>
  );
}
