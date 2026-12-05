/** Phase 6: the meeting room. Overview, your editable notes, decisions, the action center, the agent floor, the timeline
 *  and the console. Every panel shows real state from XENIO's meeting log; nothing here is decoration. */
import { Check, ClipboardList, FileText, Globe, Mail, Pause, Pencil, Play, Send, Terminal, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import type { MeetingEvent, MeetingItem, MeetingLine } from "../api/types";
import { Button } from "../components/ui";
import { useApp } from "../state/context";

const DECISION_WORDS: Record<string, string> = { proposed: "Proposed", tentative: "Tentative", confirmed: "Decided", rejected: "Rejected", deferred: "Deferred" };
const SECTION_WORDS: Record<string, string> = { overview: "Overview", discussion: "Discussion", observation: "Observations", suggestion: "Suggestions",
  risk: "Risks", next_step: "Next steps" };
const SPECIALISTS: Record<string, { name: string; role: string }> = {
  research: { name: "Research", role: "Searches the web and reads pages; every point cites a page it read" },
  document: { name: "Writer", role: "Documents, proposals and briefs from what was said" },
  tasks: { name: "Tasks", role: "Tasks from the meeting; owners and dates only when said" },
  follow_up: { name: "Follow-up", role: "Drafts follow-up messages; never sends them" },
  minutes: { name: "Minutes", role: "The minutes of the meeting: everything that happened" },
};

function mmss(ms: number): string {
  const s = Math.max(0, Math.floor(ms / 1000));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

const time = (at?: number) => (at ? new Date(at * 1000).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" }) : "");

function Source({ item, lines, onJump }: { item: MeetingItem; lines: Record<string, MeetingLine>; onJump: (id: string) => void }) {
  const first = item.evidence.map((id) => lines[id]).find(Boolean);
  if (!first) return null;
  return <button type="button" className="mt-ev" onClick={() => onJump(first.id)} title={first.text}>“{first.text.slice(0, 70)}{first.text.length > 70 ? "…" : ""}” · {mmss(first.start_ms)}</button>;
}

function Whose({ item }: { item: MeetingItem }) {
  return <span className={`mt-whose ${item.edited_by === "user" ? "is-you" : ""}`}>{item.edited_by === "user" ? (item.id.includes("-you-") ? "Yours" : "Edited by you") : "XENIO"}</span>;
}

/** 13.1: what this meeting is, and where it stands, from real state. */
export function Overview({ title, started, ended, app, state, live, lines, items, transcribing, onRename }: {
  title: string; started?: number; ended?: number | null; app?: string; state: string; live: boolean; lines: number; items: MeetingItem[];
  transcribing: string; onRename: (title: string) => Promise<void>;
}) {
  const [editing, setEditing] = useState(false);
  const [name, setName] = useState(title);
  useEffect(() => setName(title), [title]);
  const jobs = items.filter((i) => i.kind === "job");
  const working = jobs.filter((j) => j.status === "queued" || j.status === "working").length;
  const topic = items.filter((i) => i.kind === "topic" && i.status === "current").at(-1);
  const count = (kind: string, test: (i: MeetingItem) => boolean = () => true) => items.filter((i) => i.kind === kind && test(i)).length;
  const waiting = count("approval", (i) => i.status === "pending");
  const provider = /meet/i.test(title) || !app ? "Google Meet" : app;
  return (
    <div className="mt-overview">
      <div className="mt-overview__title">
        {editing ? (
          <form onSubmit={(e) => { e.preventDefault(); void onRename(name).then(() => setEditing(false)); }} className="mt-rename">
            <input value={name} onChange={(e) => setName(e.target.value)} aria-label="Meeting name" autoFocus />
            <Button type="submit" variant="primary" aria-label="Save the name"><Check size={14} aria-hidden="true" /></Button>
            <Button onClick={() => { setName(title); setEditing(false); }} aria-label="Keep the old name"><X size={14} aria-hidden="true" /></Button>
          </form>
        ) : (
          <h2><FileText size={16} aria-hidden="true" /> {title}
            <button type="button" className="mt-icon" onClick={() => setEditing(true)} aria-label="Rename this meeting"><Pencil size={13} /></button></h2>
        )}
      </div>
      <dl className="mt-facts">
        <div><dt>Where</dt><dd>{provider}{app && provider !== app ? ` · ${app}` : ""}</dd></div>
        {started ? <div><dt>Started</dt><dd>{new Date(started * 1000).toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}</dd></div> : null}
        {started && ended ? <div><dt>Length</dt><dd>{mmss((ended - started) * 1000)}</dd></div> : null}
        <div><dt>Status</dt><dd>{live ? state : state === "interrupted" ? "Interrupted (XENIO stopped)" : "Ended"}</dd></div>
        <div><dt>Transcript</dt><dd>{transcribing || `${lines} line${lines === 1 ? "" : "s"}`}</dd></div>
        <div><dt>Team</dt><dd>{working ? `${working} working · ` : ""}{jobs.length} job{jobs.length === 1 ? "" : "s"}</dd></div>
        {topic && <div><dt>Now</dt><dd>{topic.title}</dd></div>}
      </dl>
      <p className="mt-digest">
        {count("decision", (i) => i.status === "confirmed")} decided · {count("action")} task{count("action") === 1 ? "" : "s"} ({count("action", (i) => i.status === "done")} done)
        {" "}· {count("question", (i) => i.status === "open")} open question{count("question", (i) => i.status === "open") === 1 ? "" : "s"}
        {waiting ? <> · <strong>{waiting} waiting for your yes</strong></> : null}
      </p>
    </div>
  );
}

function EditText({ value, label, onSave }: { value: string; label: string; onSave: (v: string) => Promise<void> }) {
  const [on, setOn] = useState(false);
  const [text, setText] = useState(value);
  useEffect(() => setText(value), [value]);
  if (!on) return <><span className="mt-edit__text">{value}</span>
    <button type="button" className="mt-icon" onClick={() => setOn(true)} aria-label={`Edit ${label}`}><Pencil size={12} /></button></>;
  return (
    <form className="mt-edit" onSubmit={(e) => { e.preventDefault(); void onSave(text).then(() => setOn(false)); }}>
      <textarea value={text} onChange={(e) => setText(e.target.value)} aria-label={label} rows={2} autoFocus />
      <Button type="submit" variant="primary">Save</Button><Button onClick={() => { setText(value); setOn(false); }}>Cancel</Button>
    </form>
  );
}

function useEdit(meetingId: string) {
  const { app } = useApp();
  return async (id: string, changes: Record<string, string | null>) => {
    try { await app.api.meetingEdit(meetingId, id, changes); }
    catch (error) { app.store.notify({ tone: "danger", title: "Not changed", message: error instanceof Error ? error.message : String(error) }); throw error; }
  };
}

/** 13.3: notes in sections, editable; whose each one is. */
export function NotesPanel({ items, lines, meetingId, onJump }: { items: MeetingItem[]; lines: Record<string, MeetingLine>; meetingId: string; onJump: (id: string) => void }) {
  const edit = useEdit(meetingId);
  const notes = items.filter((i) => i.kind === "note");
  if (!notes.length) return <p className="meta">No notes yet. Type “note: …” in the console to add your own.</p>;
  const sections = Object.keys(SECTION_WORDS).filter((s) => notes.some((n) => (n.section ?? n.status) === s));
  return <div className="mt-panel">{sections.map((s) => (
    <section key={s}><h3 className="mt-panel__h">{SECTION_WORDS[s]}</h3>
      <ul className="mt-rows">{notes.filter((n) => (n.section ?? n.status) === s).map((n) => (
        <li key={n.id}><Whose item={n} /> <EditText value={n.text ?? ""} label="this note" onSave={(v) => edit(n.id, { text: v })} /> <Source item={n} lines={lines} onJump={onJump} /></li>
      ))}</ul></section>))}</div>;
}

/** 13.4: decisions, with their status (yours to correct) and what they rest on. */
export function DecisionsPanel({ items, lines, meetingId, onJump }: { items: MeetingItem[]; lines: Record<string, MeetingLine>; meetingId: string; onJump: (id: string) => void }) {
  const edit = useEdit(meetingId);
  const rows = items.filter((i) => i.kind === "decision");
  if (!rows.length) return <p className="meta">Nothing decided or proposed yet.</p>;
  return <ul className="mt-rows mt-panel">{rows.map((d) => (
    <li key={d.id}>
      <select className={`mt-chip mt-chip--${d.status}`} value={d.status} aria-label="Decision status" onChange={(e) => void edit(d.id, { status: e.target.value }).catch(() => {})}>
        {Object.entries(DECISION_WORDS).map(([k, w]) => <option key={k} value={k}>{w}</option>)}
      </select>{" "}
      <EditText value={d.text ?? ""} label="this decision" onSave={(v) => edit(d.id, { text: v })} /> <Whose item={d} />
      <div className="meta"><Source item={d} lines={lines} onJump={onJump} /> {time(d.updated)}{d.version > 1 ? ` · changed ${d.version - 1}×` : ""}</div>
    </li>))}</ul>;
}

/** 13.5: every task (owner, date, priority, status) and every action waiting for your yes, with what happened. */
export function ActionCenter({ items, lines, meetingId, onJump }: { items: MeetingItem[]; lines: Record<string, MeetingLine>; meetingId: string; onJump: (id: string) => void }) {
  const edit = useEdit(meetingId);
  const { app } = useApp();
  const tasks = items.filter((i) => i.kind === "action" && i.status !== "dropped");
  const approvals = items.filter((i) => i.kind === "approval");
  return (
    <div className="mt-panel">
      {!tasks.length && !approvals.length && <p className="meta">No tasks yet. Type “task: …” or “add this as a task for me”.</p>}
      {tasks.length > 0 && <table className="mt-table"><thead><tr><th>Done</th><th>Task</th><th>Owner</th><th>Due</th><th>Priority</th><th>From</th></tr></thead>
        <tbody>{tasks.map((t) => (
          <tr key={t.id} className={t.status === "done" ? "is-done" : ""}>
            <td><input type="checkbox" checked={t.status === "done"} aria-label={`Done: ${t.task}`} onChange={(e) => void edit(t.id, { status: e.target.checked ? "done" : "open" }).catch(() => {})} /></td>
            <td><EditText value={t.task ?? ""} label="this task" onSave={(v) => edit(t.id, { task: v })} /> <Whose item={t} /></td>
            <td><EditText value={t.owner ?? "unassigned"} label="the owner" onSave={(v) => edit(t.id, { owner: v && v !== "unassigned" ? v : null })} /></td>
            <td><EditText value={t.deadline ?? "—"} label="the due date" onSave={(v) => edit(t.id, { deadline: v && v !== "—" ? v : null })} /></td>
            <td><select value={t.priority ?? ""} aria-label="Priority" onChange={(e) => void edit(t.id, { priority: e.target.value || null }).catch(() => {})}>
              <option value="">—</option><option value="high">High</option><option value="normal">Normal</option><option value="low">Low</option></select></td>
            <td><Source item={t} lines={lines} onJump={onJump} /></td>
          </tr>))}</tbody></table>}
      {approvals.length > 0 && <><h3 className="mt-panel__h">Needs your approval</h3><ul className="mt-rows">{approvals.map((a) => (
        <li key={a.id}><span className={`mt-chip mt-chip--${a.status}`}>{a.status}</span> {a.what ?? a.action}: <strong>{a.title}</strong> {a.start?.replace("T", " ")}
          {a.status === "pending" && <> <Button variant="primary" onClick={() => void app.api.meetingApprove(meetingId, a.id, true).catch(() => {})}>Approve</Button>
            <Button onClick={() => void app.api.meetingApprove(meetingId, a.id, false).catch(() => {})}>Reject</Button></>}
          {a.status === "done" && a.outcome?.link && <> · <a href={a.outcome.link} target="_blank" rel="noreferrer">result</a></>}
          {a.status === "failed" && <span className="mt-error"> {a.error}</span>}
        </li>))}</ul></>}
    </div>
  );
}

/** 13.7: the agent floor. Who is on what, how far, what is blocked, what they made. */
export function AgentFloor({ items, meetingId }: { items: MeetingItem[]; meetingId: string }) {
  const { app } = useApp();
  const jobs = items.filter((i) => i.kind === "job").slice().reverse();
  const act = (id: string, action: "pause" | "cancel" | "resume") => void app.api.meetingJob(meetingId, id, action)
    .catch((error) => app.store.notify({ tone: "danger", title: "Team job", message: error instanceof Error ? error.message : String(error) }));
  if (!jobs.length) return <p className="meta">No agent has worked on this meeting yet. Ask in the console.</p>;
  return <ul className="mt-floor mt-panel">{jobs.map((j) => {
    const who = SPECIALISTS[j.specialist ?? ""] ?? { name: "Team", role: "Choosing who does it" };
    const running = j.status === "queued" || j.status === "working";
    return (
      <li key={j.id} className={`mt-agent mt-agent--${j.status}`}>
        <div className="mt-agent__who"><strong>{who.name}</strong> <span className="meta">{who.role}</span></div>
        <div>“{j.ask}”</div>
        <div className="meta">
          {j.status === "queued" && "Waiting its turn"}
          {j.status === "working" && (j.step || "Working")}
          {j.status === "paused" && "Paused by you"}
          {j.status === "cancelled" && "Cancelled by you"}
          {j.status === "done" && <>Done{j.seconds != null ? ` in ${j.seconds}s` : ""}: {j.result?.title}{j.result?.dropped ? ` · ${j.result.dropped} unbacked point${j.result.dropped === 1 ? "" : "s"} left out` : ""}</>}
          {j.status === "failed" && <span className="mt-error">Blocked: {j.error}</span>}
        </div>
        <div className="button-row">
          {running && <><Button onClick={() => act(j.id, "pause")}><Pause size={13} aria-hidden="true" /> Pause</Button><Button onClick={() => act(j.id, "cancel")}><X size={13} aria-hidden="true" /> Cancel</Button></>}
          {(j.status === "paused" || j.status === "failed" || j.status === "cancelled") && <Button onClick={() => act(j.id, "resume")}><Play size={13} aria-hidden="true" /> {j.status === "paused" ? "Resume" : "Try again"}</Button>}
        </div>
      </li>);
  })}</ul>;
}

const TIMELINE: Record<string, (b: Record<string, unknown>) => string> = {
  "meeting.capturing": () => "Capturing started", "meeting.paused": () => "Capture paused", "audio.capture.paused": () => "Capture paused",
  "audio.capture.resumed": () => "Capture resumed", "meeting.ended": (b) => (b.interrupted ? "Ended: XENIO stopped while capturing" : "Capture stopped"),
  "meeting.closed": (b) => `Meeting closed · ${String(b.lines ?? 0)} lines`, "meeting.renamed": (b) => `Renamed to “${String(b.title)}”`,
  "audio.capture.failed": () => "Capture failed", "audio.capture.reconnecting": () => "Capture reconnecting",
};
const ITEM_EVENTS: Record<string, string> = {
  "topic.detected": "Topic", "topic.changed": "Topic changed", "decision.proposed": "Decision proposed", "decision.tentative": "Decision (tentative)",
  "decision.confirmed": "Decision confirmed", "decision.rejected": "Decision rejected", "decision.deferred": "Decision deferred",
  "action_item.detected": "Task found", "action_item.created": "You added a task", "question.unresolved": "Open question", "question.answered": "Question answered",
  "team.job.queued": "Agent assigned", "team.job.done": "Agent finished", "team.job.failed": "Agent blocked", "team.job.paused": "Agent paused",
  "team.job.cancelled": "Agent cancelled", "approval.requested": "Waiting for your yes", "approval.done": "Approved and done", "approval.declined": "You said no",
  "approval.failed": "Approved but failed", "item.edited": "You edited",
};

/** 13.8: the important moments, in order, from the meeting's own log. */
export function Timeline({ meetingId, touched }: { meetingId: string; touched: string }) {
  const { app } = useApp();
  const [events, setEvents] = useState<MeetingEvent[]>([]);
  useEffect(() => {
    let gone = false;
    void app.api.meetingEvents(meetingId).then((got) => { if (!gone) setEvents(got.events ?? []); }).catch(() => {});
    return () => { gone = true; };
  }, [app, meetingId, touched]);
  const rows = useMemo(() => {
    const out: { seq: number; at: number; text: string }[] = [];
    const seen = new Set<string>();
    for (const e of events) {
      const item = e.body.item as MeetingItem | undefined;
      let text = "";
      const say = TIMELINE[e.type];
      if (say) text = say(e.body);
      else if (ITEM_EVENTS[e.type] && item) {
        if (e.type === "team.job.queued" && seen.has(item.id)) continue;  // a resume, not a new assignment
        seen.add(item.id);
        const what = item.kind === "job" ? `${SPECIALISTS[item.specialist ?? ""]?.name ?? "Team"}: ${item.result?.title ?? item.ask ?? ""}` : item.title ?? item.text ?? item.task ?? "";
        text = `${ITEM_EVENTS[e.type]} · ${what}`;
      }
      if (text) out.push({ seq: e.seq, at: e.at, text });
    }
    return out;
  }, [events]);
  if (!rows.length) return <p className="meta">Nothing on the timeline yet.</p>;
  return <ol className="mt-timeline mt-panel">{rows.map((r) => <li key={r.seq}><span className="mt-timeline__at">{time(r.at)}</span> {r.text}</li>)}</ol>;
}

/** A console exchange in the chat: what you typed, and XENIO's private answer. */
export function ConsoleCard({ item }: { item: MeetingItem }) {
  return (
    <div className="mt-card mt-card--console">
      <span className="mt-card__kind"><Terminal size={11} aria-hidden="true" /> You{item.via === "voice" ? " (said)" : ""} → XENIO · only you see this</span>
      <span className="mt-card__text mt-console__cmd">{item.command}</span>
      <pre className="mt-console__reply">{item.reply}</pre>
    </div>
  );
}

const QUICK: { label: string; ask: string; specialist: string; icon: typeof FileText }[] = [
  { label: "Minutes", ask: "Write the minutes of this meeting", specialist: "minutes", icon: FileText },
  { label: "Tasks", ask: "List every task from this meeting, with owners and dates when said, and any follow-up meeting agreed", specialist: "tasks", icon: ClipboardList },
  { label: "Follow-up email", ask: "Draft a short follow-up email to everyone with what was decided and who does what", specialist: "follow_up", icon: Mail },
  { label: "Research", ask: "Research what was just discussed and bring back the key facts with sources", specialist: "research", icon: Globe },
];

/** 13.9: the console. Commands done at once (pause, what did we decide, task: …), anything else to the team. */
export function Console({ meetingId }: { meetingId: string }) {
  const { app } = useApp();
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const fail = (error: unknown) => app.store.notify({ tone: "danger", title: "XENIO", message: error instanceof Error ? error.message : String(error) });
  const send = async () => {
    if (!text.trim()) return;
    setBusy(true);
    try { await app.api.meetingCommand(meetingId, text); setText(""); } catch (error) { fail(error); } finally { setBusy(false); }
  };
  const quick = async (ask: string, specialist: string) => {
    setBusy(true);
    try { await app.api.meetingTeam(meetingId, ask, specialist); } catch (error) { fail(error); } finally { setBusy(false); }
  };
  return (
    <form className="mt-teambar" onSubmit={(e) => { e.preventDefault(); void send(); }}>
      <div className="mt-teambar__quick">
        {QUICK.map((q) => <Button key={q.label} onClick={() => void quick(q.ask, q.specialist)} disabled={busy}><q.icon size={13} aria-hidden="true" /> {q.label}</Button>)}
      </div>
      <div className="mt-teambar__row">
        <input value={text} onChange={(e) => setText(e.target.value)} disabled={busy} aria-label="Tell XENIO"
          placeholder="Tell XENIO: what did we decide? · task: … · note: … · pause · or ask the team anything, your way" />
        <Button variant="primary" type="submit" disabled={busy || !text.trim()} aria-label="Send to XENIO"><Send size={14} aria-hidden="true" /></Button>
      </div>
      <p className="meta">Answers stay private, here in your chat; nothing is said in the meeting. Type “help” for every command.</p>
    </form>
  );
}

const NUDGE_WORDS: Record<string, string> = { questions: "Open question", owners: "No owner", contradictions: "May not agree", context: "Last time",
  deadlines: "Due soon", research: "Research ready", agenda: "Off the agenda", risks: "Risk", watch: "You asked me to watch" };

/** Something XENIO raised by itself (Proactive mode): only here and in your notifications, never in the meeting. */
export function NudgeCard({ item, meetingId }: { item: MeetingItem; meetingId: string }) {
  const { app } = useApp();
  if (item.status === "dismissed") return null;
  return (
    <div className={`mt-card mt-card--nudge mt-nudge--${item.type}`} role="status">
      <span className="mt-card__kind">XENIO noticed · {NUDGE_WORDS[item.type ?? ""] ?? "Note"}</span>
      <span className="mt-card__text">{item.text}</span>
      <button type="button" className="mt-icon" aria-label="Dismiss" onClick={() => void app.api.meetingNudge(meetingId, item.id).catch(() => {})}><X size={12} /></button>
    </div>
  );
}

const KIND_LABELS: [string, string][] = [["questions", "Unanswered questions"], ["owners", "Tasks nobody owns"], ["contradictions", "Decisions that may not agree"],
  ["context", "What earlier meetings said"], ["deadlines", "Deadlines coming up"], ["research", "Research that is ready"], ["agenda", "Going off the agenda"],
  ["risks", "Risks"], ["watch", "Words I watch for"]];

/** How XENIO takes part in this meeting: Silent or Proactive, how often, what pops up, your voice, quiet, your rules. */
export function Participation({ meetingId }: { meetingId: string }) {
  const { app } = useApp();
  const [state, setState] = useState<import("../api/types").ParticipationState | null>(null);
  const [watch, setWatch] = useState("");
  const [agenda, setAgenda] = useState("");
  useEffect(() => {
    let gone = false;
    void app.api.meetingParticipation(meetingId).then((s) => { if (!gone) { setState(s); setAgenda(s.settings.agenda.join("\n")); } }).catch(() => {});
    return () => { gone = true; };
  }, [app, meetingId]);
  if (!state) return null;
  const s = state.settings;
  const set = (changes: Partial<import("../api/types").Participation>, asDefault = false) => void app.api.meetingParticipationSet(meetingId, changes, asDefault)
    .then(setState).catch((error) => app.store.notify({ tone: "danger", title: "Not changed", message: error instanceof Error ? error.message : String(error) }));
  const quiet = s.quiet_until * 1000 > Date.now();
  return (
    <details className="mt-part">
      <summary>
        <strong>{s.mode === "proactive" ? "Proactive" : "Silent"}</strong>
        <span className="meta"> · {s.mode === "proactive" ? `raises things privately, ${s.level === "low" ? "rarely" : s.level === "high" ? "often" : "now and then"}` : "answers only when you ask"}
          {s.wake === "voice" ? " · say “Xenio, …”" : " · typed commands only"}{quiet ? ` · quiet until ${new Date(s.quiet_until * 1000).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" })}` : ""}</span>
      </summary>
      <div className="mt-part__grid">
        <fieldset><legend>Mode</legend>
          <label className="choice"><input type="radio" name="mode" checked={s.mode === "silent"} onChange={() => set({ mode: "silent" })} /> Silent: works and answers you, never interrupts</label>
          <label className="choice"><input type="radio" name="mode" checked={s.mode === "proactive"} onChange={() => set({ mode: "proactive" })} /> Proactive: may raise things, privately</label>
        </fieldset>
        <label>How often <select value={s.level} onChange={(e) => set({ level: e.target.value as "low" })} aria-label="How often">
          <option value="low">Rarely: only what matters</option><option value="medium">Now and then (every 3 min at most)</option><option value="high">Often (every minute at most)</option></select></label>
        <label>Pop up <select value={s.notify} onChange={(e) => set({ notify: e.target.value as "off" })} aria-label="Pop up">
          <option value="off">Nothing (it stays in the chat)</option><option value="important">Only what matters</option><option value="all">Everything</option></select></label>
        <label>Commands <select value={s.wake} onChange={(e) => set({ wake: e.target.value as "voice" })} aria-label="Commands">
          <option value="voice">By voice: “Xenio, …” (your mic only) and typed</option><option value="typed">Typed only</option></select></label>
        <label className="choice"><input type="checkbox" checked={s.private_voice} disabled={!state.supported.private_voice} onChange={(e) => set({ private_voice: e.target.checked })} />
          {" "}Say it in my ears <span className="meta">(headphones only: on speakers your mic would carry it into the call)</span></label>
        <label className="choice"><input type="checkbox" checked={false} disabled aria-describedby="mt-public-why" /> Speak into the meeting
          <span className="meta" id="mt-public-why"> · not possible: {state.supported.public_voice_why}</span></label>
        <div className="button-row">
          {quiet ? <Button onClick={() => set({ quiet_until: 0 })}>End quiet</Button>
            : <><Button onClick={() => set({ quiet_until: Date.now() / 1000 + 15 * 60 })}>Quiet 15 min</Button><Button onClick={() => set({ quiet_until: Date.now() / 1000 + 60 * 60 })}>Quiet 1 hour</Button></>}
        </div>
        <fieldset><legend>Raise</legend>{KIND_LABELS.map(([k, w]) => (
          <label key={k} className="choice"><input type="checkbox" checked={s.kinds[k] !== false} onChange={(e) => set({ kinds: { ...s.kinds, [k]: e.target.checked } })} /> {w}</label>))}
        </fieldset>
        <form onSubmit={(e) => { e.preventDefault(); if (watch.trim()) { set({ watch: [...s.watch, watch.trim()] }); setWatch(""); } }}>
          <label>Tell me when someone says <input value={watch} onChange={(e) => setWatch(e.target.value)} placeholder="a word or a name" aria-label="Word to watch for" /></label>
          {s.watch.length > 0 && <p className="meta">{s.watch.map((w) => <button key={w} type="button" className="mt-chip" onClick={() => set({ watch: s.watch.filter((x) => x !== w) })} aria-label={`Stop watching ${w}`}>{w} ×</button>)}</p>}
        </form>
        <label>Agenda <span className="meta">(one per line: going off it for 5 minutes is raised)</span>
          <textarea rows={3} value={agenda} onChange={(e) => setAgenda(e.target.value)} onBlur={() => set({ agenda: agenda.split("\n").map((a) => a.trim()).filter(Boolean) })} aria-label="Agenda" /></label>
        <Button onClick={() => set({}, true)}>Use these for every meeting</Button>
      </div>
    </details>
  );
}
