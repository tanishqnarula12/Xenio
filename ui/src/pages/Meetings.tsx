import { CalendarPlus, Circle, Copy, Mic, Pause, Play, Search, Square } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { MeetingCapture, MeetingItem, MeetingLine, MeetingSource, MeetingSummary, TeamResult, TeamRow } from "../api/types";
import { Button, PageHeader } from "../components/ui";
import { useApp, useAppState } from "../state/context";
import { ActionCenter, AgentFloor, Console, ConsoleCard, DecisionsPanel, NotesPanel, NudgeCard, Overview, Participation, Timeline } from "./MeetingRoom";
import { Whiteboard } from "./Whiteboard";
import { BriefingView, ComingUp } from "./Briefing";

const TABS = [["chat", "Chat"], ["notes", "Notes"], ["decisions", "Decisions"], ["actions", "Actions"], ["agents", "Agents"], ["board", "Whiteboard"], ["timeline", "Timeline"]] as const;
type Tab = typeof TABS[number][0];

const STATE_WORDS: Record<MeetingCapture["state"], string> = {
  idle: "Not capturing", starting: "Starting…", capturing: "Capturing", paused: "Paused: nothing is being taken",
  reconnecting: "Reconnecting…", stopped: "Stopped", error: "Stopped by a problem",
};
const LIVE_STATES = ["capturing", "paused", "starting", "reconnecting"];

function clock(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds));
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), r = s % 60;
  return h ? `${h}:${String(m).padStart(2, "0")}:${String(r).padStart(2, "0")}` : `${m}:${String(r).padStart(2, "0")}`;
}
const stamp = (ms: number) => clock(ms / 1000);

function when(started: number): string {
  return new Date(started * 1000).toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
}

function jumpTo(lineId: string): void {  // to the very line a point came from, briefly lit
  const el = document.getElementById(`mt-line-${lineId}`);
  if (!el) return;
  el.scrollIntoView({ block: "center", behavior: "smooth" });
  el.classList.remove("mt-line--lit");
  void el.offsetWidth;
  el.classList.add("mt-line--lit");
}

function Source({ name, hint, source, live }: { name: string; hint: string; source: MeetingSource | undefined; live: boolean }) {
  const level = live && source?.fresh ? source.level : 0;
  return (
    <div className="mt-source">
      <div className="mt-source__head">
        <span className="mt-source__name">{name}</span>
        <span className="meta">{hint}</span>
      </div>
      <div className="mt-meter" role="meter" aria-label={`${name} level`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(level * 100)}>
        <span className="mt-meter__fill" style={{ transform: `scaleX(${level})` }} />
      </div>
      <p className="meta">
        {source ? `${clock(source.seconds)} heard` : "nothing yet"}
        {source && source.gaps > 0 ? ` · ${source.gaps} chunk${source.gaps === 1 ? "" : "s"} missing` : ""}
        {source && source.dropped > 0 ? ` · ${source.dropped} dropped (XENIO fell behind)` : ""}
        {live && source && !source.fresh && source.chunks > 0 ? " · silent right now" : ""}
      </p>
    </div>
  );
}

const DECISION_WORDS: Record<string, string> = { proposed: "Proposed", tentative: "Tentative", confirmed: "Decided", rejected: "Rejected", deferred: "Deferred" };
const KIND_WORDS: Record<MeetingItem["kind"], string> = { topic: "Topic", note: "Note", decision: "Decision", action: "Action item", question: "Question",
  job: "Team", approval: "Needs your yes", console: "Console", nudge: "Noticed" };
const SPECIALIST_WORDS: Record<string, string> = { research: "Research", document: "Document", tasks: "Tasks", follow_up: "Follow-up draft",
  minutes: "Minutes of the meeting", "": "Team" };

/** What the team made, as plain text to copy (Markdown). */
function asText(r: TeamResult): string {
  const rows = (title: string, xs: TeamRow[] | undefined, f: (x: TeamRow) => string) => (xs?.length ? `\n## ${title}\n${xs.map((x) => `- ${f(x)}`).join("\n")}\n` : "");
  const who = (x: TeamRow) => `${x.task ?? x.text ?? ""}${x.owner ? ` (${x.owner})` : ""}${x.deadline ? ` - ${x.deadline}` : ""}`;
  if (r.kind === "follow_up") return `${r.subject ? `Subject: ${r.subject}\n\n` : ""}${r.body ?? ""}`;
  return [`# ${r.title}`, r.summary ? `\n${r.summary}\n` : "",
    ...(r.sections ?? []).map((x) => `\n## ${x.heading ?? ""}\n${x.body ?? ""}\n`),
    rows("Points", r.points, (x) => `${x.text}${x.sources?.length ? ` [${x.sources.join(", ")}]` : ""}`),
    rows("Decisions", r.decisions, (x) => `${x.text} (${x.status})`), rows("Action items", r.actions ?? r.tasks, who),
    rows("Open questions", r.open_questions, (x) => x.text ?? ""), rows("Next steps", r.next_steps, (x) => x.text ?? ""),
    rows("Sources", r.sources as TeamRow[] | undefined, (x) => { const s = x as unknown as { n: number; url: string }; return `[${s.n}] ${s.url}`; })].join("");
}

function Rows({ title, rows, render }: { title: string; rows?: TeamRow[]; render: (r: TeamRow) => React.ReactNode }) {
  if (!rows?.length) return null;
  return <><h4 className="mt-team__h">{title}</h4><ul className="mt-team__list">{rows.map((r, i) => <li key={i}>{render(r)}</li>)}</ul></>;
}

function TeamOutput({ r }: { r: TeamResult }) {
  const who = (x: TeamRow) => <>{x.task ?? x.text}<span className="meta"> · {x.owner ?? "unassigned"}{x.deadline ? ` · ${x.deadline}` : ""}</span></>;
  return (
    <div className="mt-team__out">
      {r.kind === "follow_up" ? (
        r.body ? <>
          {r.to && <p className="meta">To: {r.to}</p>}
          {r.subject && <p><strong>{r.subject}</strong></p>}
          <pre className="mt-team__draft">{r.body}</pre>
          <p className="meta">A draft: XENIO never sends it.</p>
        </> : <p className="meta">Nothing in the meeting backed a message to write.</p>
      ) : <>
        {r.summary && <p>{r.summary}</p>}
        {(r.sections ?? []).map((x, i) => <div key={i}><h4 className="mt-team__h">{x.heading}</h4><p className="mt-team__body">{x.body}</p></div>)}
        <Rows title="Points" rows={r.points} render={(x) => <>{x.text} {x.sources?.map((n) => {
          const src = r.sources?.find((s) => s.n === n);
          return src ? <a key={n} href={src.url} target="_blank" rel="noreferrer" title={src.title}>[{n}]</a> : null;
        })}</>} />
        <Rows title="Decisions" rows={r.decisions} render={(x) => <>{x.text} <span className={`mt-chip mt-chip--${x.status}`}>{DECISION_WORDS[x.status ?? ""] ?? x.status}</span></>} />
        <Rows title="Action items" rows={r.actions ?? r.tasks} render={who} />
        <Rows title="Open questions" rows={r.open_questions} render={(x) => x.text} />
        <Rows title="Next steps" rows={r.next_steps} render={(x) => x.text} />
        {!r.summary && !r.sections?.length && !r.points?.length && !(r.actions ?? r.tasks)?.length && !r.decisions?.length &&
          <p className="meta">{r.kind === "tasks" ? "No task was said in this meeting: none made up." : "Nothing in the meeting backed an answer: none made up."}</p>}
        {r.unanswered?.length ? <p className="meta">Not answered by what was read: {r.unanswered.join("; ")}</p> : null}
        {r.sources?.length ? <p className="meta">Sources: {r.sources.map((s) => <a key={s.n} href={s.url} target="_blank" rel="noreferrer">[{s.n}] {s.title}</a>)}</p> : null}
      </>}
      {r.dropped > 0 && <p className="meta">{r.dropped} point{r.dropped === 1 ? "" : "s"} left out: not backed by what was said{r.kind === "research" ? " or read" : ""}.</p>}
    </div>
  );
}

/** A job you gave the team: where it is, then what it made. */
function JobCard({ item }: { item: MeetingItem }) {
  const { app } = useApp();
  const working = item.status === "queued" || item.status === "working";
  const copy = () => { if (item.result) void navigator.clipboard?.writeText(asText(item.result)).then(() => app.store.notify({ tone: "ok", title: "Copied", message: item.result!.title })).catch(() => {}); };
  return (
    <div className={`mt-card mt-card--job mt-team mt-team--${item.status}`} aria-busy={working}>
      <span className="mt-card__kind">XENIO · {SPECIALIST_WORDS[item.specialist ?? ""] ?? "Team"}</span>
      <span className="mt-card__text">{item.result?.title ?? item.ask}</span>
      {working && <p className="meta mt-team__step">{item.status === "queued" ? "Waiting its turn…" : `${item.step || "Working"}…`}</p>}
      {item.status === "failed" && <p className="mt-error">Could not do it: {item.error}</p>}
      {item.status === "done" && item.result && <>
        <TeamOutput r={item.result} />
        <div className="button-row"><Button onClick={copy}><Copy size={13} aria-hidden="true" /> Copy</Button>
          {item.seconds != null && <span className="meta">{item.seconds}s</span>}</div>
      </>}
    </div>
  );
}

/** Something outside XENIO (your calendar): done only on your one yes. */
function ApprovalCard({ item, meetingId }: { item: MeetingItem; meetingId: string }) {
  const { app } = useApp();
  const [busy, setBusy] = useState(false);
  const answer = async (yes: boolean) => {
    setBusy(true);
    try { await app.api.meetingApprove(meetingId, item.id, yes); }
    catch (error) { app.store.notify({ tone: "danger", title: "Calendar", message: error instanceof Error ? error.message : String(error) }); }
    finally { setBusy(false); }
  };
  const when = item.start ? `${item.start.replace("T", " ")}${item.end ? ` to ${item.end.slice(11)}` : ""}` : "";
  return (
    <div className={`mt-card mt-card--approval mt-approval--${item.status}`}>
      <span className="mt-card__kind"><CalendarPlus size={12} aria-hidden="true" /> {item.what ?? "Needs your yes"}</span>
      <span className="mt-card__text"><strong>{item.title}</strong> · {when}</span>
      {item.status === "pending" && <div className="button-row">
        <Button variant="primary" onClick={() => void answer(true)} disabled={busy}>Add it</Button>
        <Button onClick={() => void answer(false)} disabled={busy}>No</Button></div>}
      {item.status === "done" && <p className="meta">Added to your calendar.{item.outcome?.link && <> <a href={item.outcome.link} target="_blank" rel="noreferrer">Open it</a></>}</p>}
      {item.status === "declined" && <p className="meta">Not added.</p>}
      {item.status === "failed" && <p className="mt-error">Not added: {item.error}</p>}
    </div>
  );
}

/** XENIO's work, inline in the meeting chat, right after the words it came from. */
function ItemCard({ item, lines }: { item: MeetingItem; lines: Record<string, MeetingLine> }) {
  const first = item.evidence.map((id) => lines[id]).find(Boolean);
  const text = item.title ?? item.text ?? item.task ?? "";
  return (
    <div className={`mt-card mt-card--${item.kind}`}>
      <span className="mt-card__kind">{item.edited_by === "user" ? "You" : "XENIO"} · {KIND_WORDS[item.kind]}</span>
      {item.kind === "decision" && <span className={`mt-chip mt-chip--${item.status}`}>{DECISION_WORDS[item.status] ?? item.status}</span>}
      {item.kind === "question" && <span className={`mt-chip mt-chip--${item.status}`}>{item.status === "answered" ? "Answered" : "Open"}</span>}
      <span className="mt-card__text">{item.kind === "topic" ? <>Now discussing <strong>{text}</strong></> : text}</span>
      {item.kind === "action" && <span className="meta"> · {item.owner ?? "unassigned"}{item.deadline ? ` · ${item.deadline}` : " · no date said"}{item.status === "done" ? " · done" : ""}</span>}
      {first && (
        <button type="button" className="mt-ev" onClick={() => jumpTo(first.id)} title={`What was said: ${first.text}`}
          aria-label={`From ${stamp(first.start_ms)}, ${first.speaker}: show it in the transcript`}>
          from {stamp(first.start_ms)}{item.evidence.length > 1 ? ` +${item.evidence.length - 1}` : ""}
        </button>
      )}
    </div>
  );
}

function Card({ item, lines, meetingId }: { item: MeetingItem; lines: Record<string, MeetingLine>; meetingId: string }) {
  if (item.kind === "job") return <JobCard item={item} />;
  if (item.kind === "approval") return <ApprovalCard item={item} meetingId={meetingId} />;
  if (item.kind === "console") return <ConsoleCard item={item} />;
  if (item.kind === "nudge") return <NudgeCard item={item} meetingId={meetingId} />;
  return <ItemCard item={item} lines={lines} />;
}

function MeetingChat({ lines, items, live, gaps, error, meetingId }: { lines: MeetingLine[]; items: MeetingItem[]; live: boolean; gaps: number; error: string; meetingId: string }) {
  const [find, setFind] = useState("");
  const box = useRef<HTMLDivElement>(null);
  const pinned = useRef(true);
  const byLine = useMemo(() => {
    const ids = new Set(lines.map((l) => l.id));
    const after: Record<string, MeetingItem[]> = {}, loose: MeetingItem[] = [];
    for (const item of items) {
      const anchor = item.evidence.find((id) => ids.has(id));
      if (anchor) (after[anchor] ??= []).push(item);
      else loose.push(item);
    }
    return { after, loose };
  }, [lines, items]);
  const want = find.trim().toLowerCase();
  const shown = want ? lines.filter((l) => l.text.toLowerCase().includes(want)) : lines;
  const lineMap = useMemo(() => Object.fromEntries(lines.map((l) => [l.id, l])), [lines]);
  useEffect(() => {  // follow the newest line, unless the user scrolled up to read
    const el = box.current;
    if (el && pinned.current) el.scrollTop = el.scrollHeight;
  }, [shown.length, shown.at(-1)?.text, items.length, items.map((i) => i.version).join()]);
  return (
    <div className="mt-transcript">
      <label className="mt-find">
        <Search size={14} aria-hidden="true" />
        <input value={find} onChange={(e) => setFind(e.target.value)} placeholder="Find in this meeting" aria-label="Find in the transcript" />
      </label>
      <div className="mt-lines" ref={box} role="log" aria-live="polite" aria-label="Live transcript"
        onScroll={(e) => { const el = e.currentTarget; pinned.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40; }}>
        {shown.length === 0 && <p className="meta">{find ? "Nothing matches." : live ? "Listening… what people say appears here." : "Nothing was transcribed in this meeting."}</p>}
        {shown.map((l) => (
          <div key={l.id} className="mt-turn">
            <p id={`mt-line-${l.id}`} className={`mt-line mt-line--${l.source} ${l.final ? "" : "mt-line--partial"}`}>
              <span className="mt-line__who">{l.speaker}</span>
              <span className="mt-line__at">{stamp(l.start_ms)}</span>
              <span className="mt-line__text">{l.text}</span>
            </p>
            {!want && (byLine.after[l.id] ?? []).map((item) => <Card key={item.id} item={item} lines={lineMap} meetingId={meetingId} />)}
          </div>
        ))}
        {!want && byLine.loose.map((item) => <Card key={item.id} item={item} lines={lineMap} meetingId={meetingId} />)}
      </div>
      {gaps > 0 && <p className="meta">{gaps} piece{gaps === 1 ? "" : "s"} could not be transcribed (speech recognition did not answer): marked as gaps, nothing was made up.</p>}
      {error && <p className="meta">XENIO's notes paused ({error}): the transcript is kept, and they catch up.</p>}
    </div>
  );
}


/** XENIO Meeting Manager: each meeting a conversation you can reopen, the live one filling in as it happens. */
export function MeetingsPage() {
  const { app } = useApp();
  const capture = useAppState((s) => s.assistant?.meeting ?? null);
  const meeting = useAppState((s) => s.meeting);
  const touched = useAppState((s) => s.meetingTouched);
  const [busy, setBusy] = useState(false);
  const [told, setTold] = useState(false);
  const [mic, setMic] = useState(true);
  const [list, setList] = useState<MeetingSummary[]>([]);
  const [picked, setPicked] = useState("");
  const [tab, setTab] = useState<Tab>("chat");
  const [brief, setBrief] = useState("");  // a coming meeting's briefing, instead of a meeting
  const [past, setPast] = useState<{ id: string; lines: MeetingLine[]; items: MeetingItem[] } | null>(null);
  const state = capture?.state ?? "idle";
  const live = LIVE_STATES.includes(state);
  const session = capture?.session ?? "";
  const showing = picked || (live ? session : list[0]?.id ?? "");
  const isLive = live && showing === session;

  const refresh = useCallback(() => {
    void app.api.meetingList().then((got) => setList(got.meetings ?? [])).catch(() => {});
  }, [app]);
  useEffect(() => { refresh(); }, [refresh, state]);

  useEffect(() => {  // the live meeting's lines so far, once; then its events
    if (!session) return;
    void app.api.meetingTranscript(session).then((got) => app.store.meetingLoaded(session, got.lines, got.items ?? [])).catch(() => {});
  }, [app, session]);
  useEffect(() => {  // a meeting from before, opened as it was
    if (!showing || isLive) return;
    let gone = false;
    void app.api.meetingTranscript(showing).then((got) => { if (!gone) setPast({ id: showing, lines: got.lines, items: got.items ?? [] }); }).catch(() => {});
    return () => { gone = true; };
  }, [app, showing, isLive, touched.startsWith(`${showing}:`) ? touched : ""]);  // a past meeting's team work: fetched again

  const liveLines = useMemo(() => (meeting.id && meeting.id === session ? Object.values(meeting.lines) : []), [meeting, session]);
  const liveItems = useMemo(() => (meeting.id && meeting.id === session ? Object.values(meeting.items) : []), [meeting, session]);
  const lines = (isLive ? liveLines : past?.id === showing ? past.lines : []).slice().sort((a, b) => a.start_ms - b.start_ms || a.seq - b.seq);
  const items = isLive ? liveItems : past?.id === showing ? past.items : [];
  const summary = list.find((m) => m.id === showing);
  const lineMap = useMemo(() => Object.fromEntries(lines.map((l) => [l.id, l])), [lines]);
  const jump = (id: string) => { setTab("chat"); window.setTimeout(() => jumpTo(id), 60); };

  const act = async (action: "start" | "pause" | "resume" | "stop", event = "", withMic = mic) => {
    setBusy(true);
    try {
      await app.api.meetingCapture(action, action === "start" ? { mic: withMic, ...(event ? { event } : {}) } : {});
      if (action === "start") { setPicked(""); setBrief(""); }
    } catch (error) {
      app.store.notify({ tone: "danger", title: "Meeting capture", message: error instanceof Error ? error.message : String(error) });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="page mt-page">
      <PageHeader title="Meetings" intro="XENIO in your Google Meet: each meeting a conversation, with what was said and everything XENIO made of it." />
      <div className="mt-layout">
        <nav className="mt-list" aria-label="Your meetings">
          <ComingUp picked={brief} onPick={(id) => setBrief(id)} />
          {live && !list.some((m) => m.id === session) && (
            <button type="button" className={`mt-list__item ${showing === session ? "is-on" : ""}`} onClick={() => { setPicked(session); setBrief(""); }}>
              <span className="mt-list__title"><span className="mt-list__dot" aria-hidden="true" /> Live now</span>
              <span className="meta">{clock(capture?.seconds ?? 0)}</span>
            </button>
          )}
          {list.map((m) => (
            <button key={m.id} type="button" className={`mt-list__item ${showing === m.id ? "is-on" : ""}`} onClick={() => { setPicked(m.id); setBrief(""); }}
              aria-current={showing === m.id ? "page" : undefined}>
              <span className="mt-list__title">{m.id === session && live && <span className="mt-list__dot" aria-hidden="true" />}{m.title}</span>
              <span className="meta">{when(m.started)} · {m.lines} line{m.lines === 1 ? "" : "s"}{m.decisions ? ` · ${m.decisions} decision${m.decisions === 1 ? "" : "s"}` : ""}{m.actions ? ` · ${m.actions} task${m.actions === 1 ? "" : "s"}` : ""}</span>
              {m.first_line && <span className="mt-list__first">{m.first_line}</span>}
            </button>
          ))}
          {!list.length && !live && <p className="meta">No meetings yet.</p>}
        </nav>

        <section className="mt-main" aria-label="The meeting">
          {brief && <BriefingView eventId={brief} busy={busy} onStart={(id, withMic) => void act("start", id, withMic)} />}
          {!brief && !live && (
            <div className="mt-start">
              <p>
                Start when you are in the meeting: XENIO captures the sound of the browser it runs in, and your microphone, and
                turns it into live notes. Raw sound is not kept. macOS shows its own recording indicator, and so does XENIO.
              </p>
              <label className="choice"><input type="checkbox" checked={told} onChange={(e) => setTold(e.target.checked)} />
                {" "}I have told the people in the meeting that it is being transcribed</label>
              <label className="choice"><input type="checkbox" checked={mic} onChange={(e) => setMic(e.target.checked)} />
                {" "}Include my microphone (my own side of the conversation)</label>
              <div className="button-row">
                <Button variant="primary" onClick={() => void act("start")} disabled={busy || !told}>
                  <Circle size={14} aria-hidden="true" /> Start capturing
                </Button>
              </div>
            </div>
          )}

          {!brief && isLive && (
            <div className="mt-livebar">
              <div className={`mt-status mt-status--${state}`} aria-live="polite">
                <span className="mt-status__dot" aria-hidden="true"><Circle size={10} /></span>
                <strong>{STATE_WORDS[state]}</strong>
                <span className="mt-status__clock">{clock(capture?.seconds ?? 0)}</span>
                {capture?.app && <span className="meta">from {capture.app}</span>}
                <span className="mt-livebar__controls">
                  {state === "paused"
                    ? <Button onClick={() => void act("resume")} disabled={busy}><Play size={14} aria-hidden="true" /> Resume</Button>
                    : <Button onClick={() => void act("pause")} disabled={busy || state === "starting"}><Pause size={14} aria-hidden="true" /> Pause</Button>}
                  <Button variant="danger" onClick={() => void act("stop")} disabled={busy}><Square size={14} aria-hidden="true" /> Stop</Button>
                </span>
              </div>
              {capture?.error && <p className="mt-error" role="alert">{capture.error}</p>}
              <div className="mt-sources">
                <Source name="Others" hint="the meeting's sound" source={capture?.sources.meeting} live={state === "capturing"} />
                <Source name="You" hint="your microphone" source={capture?.sources.mic} live={state === "capturing"} />
              </div>
              {!capture?.sources.mic?.chunks && mic && state === "capturing" && (
                <p className="meta"><Mic size={12} aria-hidden="true" /> Waiting for your microphone…</p>
              )}
              {meeting.unavailable && meeting.id === session && <p className="mt-error" role="alert">No transcript: {meeting.unavailable}</p>}
            </div>
          )}
          {!isLive && capture?.error && <p className="mt-error" role="alert">{capture.error}</p>}

          {!brief && showing && (
            <>
              <Overview title={summary?.title ?? (isLive ? "Live meeting" : "Meeting")} started={summary?.started} ended={summary?.ended}
                app={summary?.app || capture?.app} state={isLive ? STATE_WORDS[state] : summary?.state ?? ""} live={isLive} lines={lines.filter((l) => l.final).length}
                items={items} transcribing={isLive && meeting.unavailable ? `Not transcribing: ${meeting.unavailable}` : ""}
                onRename={async (title) => {
                  try { await app.api.meetingRename(showing, title); refresh(); }
                  catch (error) { app.store.notify({ tone: "danger", title: "Not renamed", message: error instanceof Error ? error.message : String(error) }); }
                }} />
              <Participation meetingId={showing} />
              <div className="mt-tabs" role="tablist" aria-label="Meeting room">
                {TABS.map(([id, word]) => {
                  const n = id === "agents" ? items.filter((i) => i.kind === "job" && (i.status === "queued" || i.status === "working")).length
                    : id === "actions" ? items.filter((i) => i.kind === "approval" && i.status === "pending").length : 0;
                  return <button key={id} type="button" role="tab" aria-selected={tab === id} className={`mt-tab ${tab === id ? "is-on" : ""}`} onClick={() => setTab(id)}>
                    {word}{n ? <span className="mt-tab__n">{n}</span> : null}</button>;
                })}
              </div>
              {tab === "chat" && <MeetingChat lines={lines} items={items} live={isLive} gaps={isLive && meeting.id === session ? meeting.gaps : 0}
                error={isLive && meeting.id === session ? meeting.intelError : ""} meetingId={showing} />}
              {tab === "notes" && <NotesPanel items={items} lines={lineMap} meetingId={showing} onJump={jump} />}
              {tab === "decisions" && <DecisionsPanel items={items} lines={lineMap} meetingId={showing} onJump={jump} />}
              {tab === "actions" && <ActionCenter items={items} lines={lineMap} meetingId={showing} onJump={jump} />}
              {tab === "agents" && <AgentFloor items={items} meetingId={showing} />}
              {tab === "board" && <Whiteboard meetingId={showing} touched={touched.startsWith(`${showing}:`) ? touched : ""} />}
              {tab === "timeline" && <Timeline meetingId={showing} touched={touched.startsWith(`${showing}:`) ? touched : ""} />}
              <Console meetingId={showing} />
            </>
          )}
        </section>
      </div>
    </div>
  );
}
