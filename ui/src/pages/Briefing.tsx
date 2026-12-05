/** Phase 9: before the meeting. The briefing for one meeting on your calendar, and starting it from there. */
import { Calendar, Circle, ExternalLink, RefreshCw } from "lucide-react";
import { useEffect, useState } from "react";
import type { Briefing as BriefingData, BriefRow, Upcoming } from "../api/types";
import { Button } from "../components/ui";
import { useApp } from "../state/context";

const at = (iso: string) => {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString(undefined, { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
};

/** The coming meetings, at the top of the list. */
export function ComingUp({ picked, onPick }: { picked: string; onPick: (id: string) => void }) {
  const { app } = useApp();
  const [up, setUp] = useState<Upcoming | null>(null);
  useEffect(() => {
    let gone = false;
    const load = () => void app.api.meetingUpcoming().then((u) => { if (!gone) setUp(u); }).catch(() => {});
    load();
    const every = window.setInterval(load, 120_000);
    return () => { gone = true; window.clearInterval(every); };
  }, [app]);
  if (!up) return null;
  if (!up.connected) return <p className="meta mt-coming__none"><Calendar size={12} aria-hidden="true" /> Coming up: {up.why || "Google Calendar is not connected"}</p>;
  return (
    <div className="mt-coming">
      <p className="mt-coming__h"><Calendar size={12} aria-hidden="true" /> Coming up</p>
      {up.events.length === 0 && <p className="meta">Nothing on your calendar in the next three days.</p>}
      {up.events.map((e) => (
        <button key={e.id} type="button" className={`mt-list__item ${picked === e.id ? "is-on" : ""}`} onClick={() => onPick(e.id)}>
          <span className="mt-list__title">{e.title}</span>
          <span className="meta">{at(e.start)}{e.people ? ` · ${e.people} invited` : ""}{e.briefed ? " · briefing ready" : ""}</span>
        </button>
      ))}
      {up.why && <p className="mt-error">{up.why}</p>}
    </div>
  );
}

function Rows({ title, rows, show }: { title: string; rows: BriefRow[]; show: (r: BriefRow) => React.ReactNode }) {
  if (!rows.length) return null;
  return <section><h3 className="mt-panel__h">{title}</h3><ul className="mt-rows">{rows.map((r, i) => <li key={r.id ?? i}>{show(r)}</li>)}</ul></section>;
}

/** One meeting's briefing: purpose, who, what came before, what is still owed, documents, agenda, questions. */
export function BriefingView({ eventId, busy, onStart }: { eventId: string; busy: boolean; onStart: (eventId: string, mic: boolean) => void }) {
  const { app } = useApp();
  const [b, setB] = useState<BriefingData | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [told, setTold] = useState(false);
  const [mic, setMic] = useState(true);
  const load = (fresh: boolean) => {
    setLoading(true);
    setError("");
    void app.api.meetingBriefing(eventId, fresh).then(setB).catch((e) => setError(e instanceof Error ? e.message : String(e))).finally(() => setLoading(false));
  };
  useEffect(() => { setB(null); load(false); }, [eventId]);  // eslint-disable-line react-hooks/exhaustive-deps
  if (loading && !b) return <p className="meta" aria-busy="true">Preparing the briefing: reading the invite and your earlier meetings…</p>;
  if (error) return <p className="mt-error" role="alert">{error}</p>;
  if (!b) return null;
  const from = (r: BriefRow) => r.meeting_title ? <span className="meta"> · from {r.meeting_title}</span> : null;
  return (
    <div className="mt-brief">
      <header className="mt-head">
        <h2><Calendar size={16} aria-hidden="true" /> {b.event.title}</h2>
        <span className="meta">{at(b.event.start)}{b.event.organizer ? ` · by ${b.event.organizer}` : ""}</span>
        {b.event.meet && <a href={b.event.meet} target="_blank" rel="noreferrer">Open in Meet <ExternalLink size={12} aria-hidden="true" /></a>}
        <Button onClick={() => load(true)} disabled={loading} aria-label="Prepare it again"><RefreshCw size={13} aria-hidden="true" /></Button>
      </header>

      <section><h3 className="mt-panel__h">Purpose</h3><p>{b.purpose ?? "The invite does not say."}</p></section>
      <section><h3 className="mt-panel__h">Who is invited</h3>
        {b.participants.length ? <ul className="mt-rows">{b.participants.map((p, i) => (
          <li key={i}>{p.name || p.email}{p.name && p.email ? <span className="meta"> · {p.email}</span> : null}
            {p.you ? <span className="meta"> · you</span> : null}{p.organizer ? <span className="meta"> · organiser</span> : null}
            {p.response && p.response !== "needsAction" ? <span className="meta"> · {p.response}</span> : null}</li>))}</ul>
          : <p className="meta">{b.participants_note}</p>}
      </section>
      {b.earlier.length > 0 && <section><h3 className="mt-panel__h">Before this</h3>
        <p className="meta">{b.earlier.map((m) => `${m.title} (${new Date(m.when * 1000).toLocaleDateString()}, ${m.why})`).join(" · ")}</p>
        {b.previous_summary.map((s, i) => <p key={i}>{s}</p>)}</section>}
      <Rows title="Decided before" rows={b.decided} show={(r) => <>{r.text}{from(r)}</>} />
      <Rows title="Still owed" rows={b.pending} show={(r) => <>{r.task}<span className="meta"> · {r.owner ?? "nobody owns it"}{r.deadline ? ` · ${r.deadline}` : ""}</span>{from(r)}</>} />
      <Rows title="Suggested agenda" rows={b.agenda} show={(r) => <>{r.text}{r.minutes ? <span className="meta"> · {r.minutes} min</span> : null}</>} />
      <Rows title="Questions to settle" rows={b.questions} show={(r) => <>{r.text}</>} />
      <Rows title="Related documents" rows={b.documents} show={(r) => r.url ? <a href={r.url} target="_blank" rel="noreferrer">{r.title}</a> : <>{r.title}<span className="meta"> · {r.kind}</span>{from(r)}</>} />
      {b.projects.length > 0 && <section><h3 className="mt-panel__h">Related projects</h3><p>{b.projects.map((p) => p.name).join(" · ")}</p></section>}
      {b.description && <details><summary className="meta">The invite's description</summary><p className="mt-team__body">{b.description}</p></details>}
      <p className="meta">{b.model ? `Agenda and questions by ${b.model}, each checked against the invite and your earlier meetings` : "Agenda from what earlier meetings left open"}
        {b.dropped ? ` · ${b.dropped} suggestion${b.dropped === 1 ? "" : "s"} left out (pointed at nothing real)` : ""}.</p>

      <div className="mt-start">
        <label className="choice"><input type="checkbox" checked={told} onChange={(e) => setTold(e.target.checked)} />{" "}I have told the people in the meeting that it is being transcribed</label>
        <label className="choice"><input type="checkbox" checked={mic} onChange={(e) => setMic(e.target.checked)} />{" "}Include my microphone</label>
        <div className="button-row"><Button variant="primary" onClick={() => onStart(b.event.id, mic)} disabled={busy || !told}><Circle size={14} aria-hidden="true" /> Start capturing this meeting</Button></div>
        <p className="meta">The meeting gets this name, and its agenda goes to Proactive mode, so going off it is noticed.</p>
      </div>
    </div>
  );
}
