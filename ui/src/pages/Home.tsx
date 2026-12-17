import { ArrowRight, CalendarDays, Code2, Music2, Sparkles, MessagesSquare, MessageSquarePlus, Minus, PanelRightClose, Pause, Play, Plus, Sunrise } from "lucide-react";
import { useLayoutEffect, useRef, useState, type CSSProperties, type KeyboardEvent, type PointerEvent, type RefObject } from "react";
import { Composer, PendingApprovals, Transcript } from "../components/Conversation";
import { GrantChip, PlansToStart } from "../components/Decisions";
import { Button, Empty, IconButton, Loaded, Section, Status, StatusOf, Time } from "../components/ui";
import { useOrbState } from "../components/useOrbState";
import { arrive, useGsap, useReducedMotion } from "../motion/motion";
import { Orb } from "../orb/Orb";
import { useApp, useAppState } from "../state/context";
import { ORB_STEPS, SIDE_MAX, SIDE_MIN, setLayout, toggleFolded, useLayout } from "../state/layout";
import { href } from "../state/router";
import { useResource } from "../state/useResource";
import { activityLine } from "./activityText";
import { greeting } from "./Chat";
import { PlayBrief } from "./PlayBrief";

/** The daily brief at the top of "At a glance": today's one thing, and a way into Today. Quietly absent until it loads. */
function BriefGlance() {
  const { app } = useApp();
  const brief = useResource((s) => app.api.brief(false, s), ["brief"]);
  const b = brief.data;
  if (!b) return null;
  return (
    <section className={`home-brief ${b.seen ? "" : "is-new"}`} aria-label="Daily brief">
      <a className="home-brief__open" href={href("today")}>
        <span className="home-brief__label"><Sunrise size={13} aria-hidden="true" /> {b.seen ? "Today" : "Your brief is ready"}</span>
        <strong>{b.one_thing.title}</strong>
        <span className="meta">{b.lines[0] ?? b.one_thing.why}</span>
      </a>
      <div className="home-brief__actions">
        <PlayBrief text={b.spoken} auto={false} compact />
        <a className="home-brief__more" href={href("today")}>Full brief <ArrowRight size={13} aria-hidden="true" /></a>
      </div>
    </section>
  );
}

function useFold(id: string) {
  const folded = useLayout().folded.includes(id);
  return { folded, onToggle: () => toggleFolded(id) };
}

const ACTIVE = ["planning", "planned", "running", "verifying", "reviewing"];

function RunningNow() {
  const { app } = useApp();
  const fold = useFold("home-running");
  const runs = useResource((s) => app.api.runs(s), ["runs"]);
  const active = runs.data?.available ? runs.data.runs.filter((r) => r.live && ACTIVE.includes(r.status)) : [];
  const summary = !runs.data ? null : !runs.data.available ? "switched off" : active.length ? `${active.length} running` : "nothing running";
  return (
    <Section title="Running now" id="home-running" fold={{ ...fold, summary }}
      action={<a className="link" href={href("orchestration")}>All runs</a>}>
      <Loaded resource={runs} what="engineering runs">
        {(data) => {
          if (!data.available) return <Empty>{data.reason ?? "The engineering team is switched off."}</Empty>;
          if (!active.length) return <Empty>Nothing is running. Ask XENIO to build, fix, review or explain a project.</Empty>;
          return (
            <ul className="rows">
              {active.map((r) => {
                const total = Object.values(r.tasks).reduce((a, b) => a + (b ?? 0), 0);
                const done = r.tasks.succeeded ?? 0;
                return (
                  <li key={r.id}>
                    <a className="row-link" href={href("orchestration", r.id)}>
                      <span className="row-main">{r.request}</span>
                      <span className="row-side"><StatusOf value={r.status} />
                        <span className="meta tabular">{total ? `${done} of ${total} tasks done` : "no plan yet"}
                          {r.running.length ? ` · ${r.running.length} working` : ""}</span>
                      </span>
                    </a>
                  </li>
                );
              })}
            </ul>
          );
        }}
      </Loaded>
    </Section>
  );
}

/** Reminders and scheduled checks, soonest first, from Hermes' scheduler (the authority: never a reply's claim). */
function ComingUp() {
  const { app } = useApp();
  const fold = useFold("home-schedules");
  const jobs = useResource((s) => app.api.schedules(s), ["schedules"]);
  const items = [
    ...(jobs.data?.reminders ?? []).filter((r) => !r.done && r.next_run).map((r) => ({ id: r.id, what: r.text, at: r.next_run!, kind: "Reminder" })),
    ...(jobs.data?.jobs ?? []).filter((j) => j.enabled && j.next_run).map((j) => ({ id: j.id, what: j.name, at: j.next_run!, kind: "Check" })),
  ].sort((a, b) => a.at.localeCompare(b.at)).slice(0, 4);
  const summary = !jobs.data ? null : items[0] ? <>{items[0].what} <Time iso={items[0].at} /></> : "nothing scheduled";
  return (
    <Section title="Coming up" id="home-schedules" fold={{ ...fold, summary }}
      action={<a className="link" href={href("schedules")}>Schedules</a>}>
      <Loaded resource={jobs} what="reminders and checks">
        {() => items.length ? (
          <ul className="rows">
            {items.map((i) => <li key={i.id} className="row"><span className="row-main"><span className="meta">{i.kind}:</span> {i.what}</span><Time iso={i.at} /></li>)}
          </ul>
        ) : <Empty>Nothing scheduled. Say "remind me at 6 to call mom", or ask XENIO to check something every morning.</Empty>}
      </Loaded>
    </Section>
  );
}

/** What needs the user, in one place: open questions, things that stopped working, failed work. */
function NeedsAttention() {
  const { app } = useApp();
  const approvals = useAppState((s) => s.approvals.length);
  const error = useAppState((s) => (s.assistant?.state === "ERROR" ? s.assistant.error ?? "XENIO hit an error" : null));
  const stream = useAppState((s) => s.stream);
  const health = useResource((s) => app.api.health(false, s), ["health"]);
  const runs = useResource((s) => app.api.runs(s), ["runs"]);
  const dayAgo = Date.now() - 86_400_000;
  const failed = (runs.data?.runs ?? []).filter((r) => r.status === "failed" && Date.parse(r.updated) > dayAgo).slice(0, 2);
  const broken = (health.data?.checks ?? []).filter((c) => c.status === "FAIL").slice(0, 3);
  const items: { key: string; tone: "danger" | "attention"; text: string; link: string; label: string }[] = [];
  if (stream === "retrying" || stream === "closed") items.push({ key: "stream", tone: "danger", text: "Not connected to XENIO: what you see may be out of date.", link: href("system"), label: "System" });
  if (approvals) items.push({ key: "approvals", tone: "attention", text: `${approvals} question${approvals > 1 ? "s" : ""} waiting for your answer`, link: href("approvals"), label: "Answer" });
  if (error) items.push({ key: "error", tone: "danger", text: error, link: href("home"), label: "Home" });
  failed.forEach((r) => items.push({ key: r.id, tone: "danger", text: `Engineering run failed: ${r.request}`, link: href("orchestration", r.id), label: "See why" }));
  broken.forEach((c) => items.push({ key: c.name, tone: "danger", text: `${c.name}: ${c.detail}`, link: href("system"), label: "System" }));
  if (!items.length) return null;
  return (
    <section className="attention" aria-labelledby="attention-h">
      <h2 className="attention__title" id="attention-h">Needs your attention</h2>
      <ul className="rows">
        {items.map((i) => (
          <li key={i.key} className="row">
            <Status tone={i.tone}>{i.tone === "danger" ? "Problem" : "Waiting"}</Status>
            <span className="row-main">{i.text}</span>
            <a className="link" href={i.link}>{i.label}</a>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** Where the ongoing work stands, from XENIO's own records (the same brief XENIO uses for "continue where we left off"). */
function PickUp() {
  const { app } = useApp();
  const fold = useFold("home-pickup");
  const brief = useResource((s) => app.api.context("", s), ["runs", "tasks"]);
  const w = brief.data?.work[0];
  const summary = !brief.data ? null : brief.data.ambiguous ? "several pieces of work" : w ? w.request : "nothing recorded";
  if (brief.data && !brief.data.ambiguous && !w && !brief.data.project) return null;  // nothing to pick up: no empty card at the top
  return (
    <Section title="Pick up where you left off" id="home-pickup" fold={{ ...fold, summary }}
      action={w ? <a className="link" href={href("orchestration", w.run)}>The run</a> : undefined}>
      <Loaded resource={brief} what="your recent work">
        {(b) => {
          if (b.ambiguous) return <p>Recent work on {b.candidates.join(", ")}. Tell XENIO which one to continue.</p>;
          if (!w && !b.project) return <Empty>Nothing recorded yet. When XENIO works on a project, you can say "continue where we left off".</Empty>;
          return (
            <div className="pickup">
              {b.project && <p><strong>{b.project.name}</strong>{b.project.focus ? ` · ${b.project.focus}` : ""}</p>}
              {w && (
                <>
                  <p className="pickup__request">{w.request}</p>
                  <p className="meta">{w.status === "done" && !w.verified ? <Status tone="attention">Done, not verified</Status> : <StatusOf value={w.status} />}
                    {" "}{w.progress}{w.tests ? ` · tests: ${w.tests}` : ""} · <Time iso={w.updated} /></p>
                  <p className="pickup__next">Next: {w.next}</p>
                </>
              )}
              {!!b.fix_next.length && <p className="meta">{b.fix_next.length} thing{b.fix_next.length > 1 ? "s" : ""} left to fix, from the tests and reviews.</p>}
              <p className="meta">Say "continue where we left off": XENIO starts from exactly this.</p>
            </div>
          );
        }}
      </Loaded>
    </Section>
  );
}

function OpenTasks() {
  const { app } = useApp();
  const fold = useFold("home-tasks");
  const tasks = useResource((s) => app.api.tasks("open", s), ["tasks"]);
  const open = tasks.data?.tasks ?? [];
  const summary = !tasks.data ? null : open.length ? `${open.length} open` : "none open";
  return (
    <Section title="Your tasks" id="home-tasks" fold={{ ...fold, summary }} action={<a className="link" href={href("tasks")}>Tasks</a>}>
      <Loaded resource={tasks} what="tasks">
        {() => open.length ? (
          <ul className="rows">
            {open.slice(0, 4).map((t) => (
              <li key={t.id} className="row">
                <span className="row-main">{t.title}</span>
                {t.overdue ? <Status tone="attention">Overdue</Status> : t.due ? <span className="meta">due {t.due}</span> : null}
              </li>
            ))}
          </ul>
        ) : <Empty>No open tasks. Say "add a task: renew the passport".</Empty>}
      </Loaded>
    </Section>
  );
}

function RecentActivity() {
  const { app } = useApp();
  const fold = useFold("home-activity");
  const activity = useResource((s) => app.api.activity(6, s), ["activity"]);
  const latest = activity.data?.events[0];
  const summary = !activity.data ? null : latest ? activityLine(latest) : "nothing yet";
  return (
    <Section title="Recent activity" id="home-activity" fold={{ ...fold, summary }}
      action={<a className="link" href={href("activity")}>Activity</a>}>
      <Loaded resource={activity} what="activity">
        {(data) => data.events.length ? (
          <ul className="rows">
            {data.events.slice(0, 5).map((e) => <li key={e.id} className="row"><span className="row-main">{activityLine(e)}</span><Time iso={e.at} /></li>)}
          </ul>
        ) : <Empty>No activity yet.</Empty>}
      </Loaded>
    </Section>
  );
}

function SystemSummary() {
  const { app } = useApp();
  const fold = useFold("home-system");
  const health = useResource((s) => app.api.health(false, s), ["health"]);
  const checks = health.data?.checks ?? [];
  const problems = checks.filter((c) => c.status === "FAIL" || c.status === "WARN");
  const summary = !health.data ? null : `${checks.length - problems.length} of ${checks.length} parts working`;
  return (
    <Section title="System" id="home-system" fold={{ ...fold, summary }} action={<a className="link" href={href("system")}>Details</a>}>
      <Loaded resource={health} what="system checks">
        {() => (
          <div className="system-summary">
            <p className="tabular">{summary}</p>
            {[...problems].sort((a) => (a.status === "FAIL" ? -1 : 1)).slice(0, 3).map((c) => (
              <p key={c.name} className="row"><StatusOf value={c.status} /> <span className="row-main">{c.name}: {c.detail}</span></p>
            ))}
          </div>
        )}
      </Loaded>
    </Section>
  );
}

/** Before the first message: a few things XENIO really does, one click each (every one is a phrase XENIO's fast path or chat
 * already understands). */
const TRY: { text: string; icon: typeof Sparkles }[] = [
  { text: "Read me my daily brief", icon: CalendarDays },
  { text: "Give me today's DSA problem", icon: Code2 },
  { text: "Play some lo-fi focus music", icon: Music2 },
  { text: "What can you do?", icon: Sparkles },
];

function TryThese() {
  const { app } = useApp();
  return (
    <div className="home-try" role="group" aria-label="Things to try">
      {TRY.map(({ text, icon: Icon }) => (
        <button type="button" key={text} className="home-try__chip" onClick={() => void app.send(text, "text", false)}>
          <Icon size={14} aria-hidden="true" /> {text}
        </button>
      ))}
    </div>
  );
}

/**
 * The orb takes the room it has: beside the conversation when Home is wide enough, above it otherwise. It grows when
 * the side panel or the sidebar is put away; the viewer's size choice (ORB_STEPS) is a share of that room.
 */
const LATEST = 2; // Home shows the latest exchange; the Chat page has all of it

function useStage(ref: RefObject<HTMLDivElement | null>, step: number, room_for: "orb" | "talk" | "card", hero?: RefObject<HTMLElement | null>): { size: number } {
  const [stage, setStage] = useState({ size: 300 });
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const measure = () => {
      const w = el.clientWidth || window.innerWidth;
      const h = el.clientHeight || window.innerHeight - 56;
      // the orb has the page until there is something to read under it, and steps back for a picture or a lesson
      const room = Math.min(w - 32, h * (room_for === "card" ? 0.14 : room_for === "talk" ? 0.34 : 0.52));
      // never more than the hero has left once its words are in: a clipped orb or a cut-off line looks broken (2026-12-16)
      const box = hero?.current;
      let fits = Infinity;
      if (box) {
        const words = Array.from(box.children).filter((c) => !c.classList.contains("home-orb")).reduce((n, c) => n + (c as HTMLElement).offsetHeight, 0);
        fits = box.clientHeight - words - 40;  // the orb's margins and the gaps between lines
      }
      const size = Math.round(Math.max(room_for === "card" ? 84 : 96, Math.min(fits, room * (ORB_STEPS[step] ?? 1))));
      setStage((s) => (s.size === size ? s : { size }));
    };
    measure();
    const observer = typeof ResizeObserver === "function" ? new ResizeObserver(measure) : null;
    observer?.observe(el);
    if (hero?.current) observer?.observe(hero.current);
    window.addEventListener("resize", measure);
    return () => {
      observer?.disconnect();
      window.removeEventListener("resize", measure);
    };
  }, [ref, step, room_for, hero]);
  return stage;
}

/** Drag (or arrow keys) to resize the side panel. */
function Splitter({ width }: { width: number }) {
  const drag = useRef<{ x: number; width: number } | null>(null);
  const onDown = (e: PointerEvent<HTMLDivElement>) => {
    drag.current = { x: e.clientX, width };
    e.currentTarget.setPointerCapture(e.pointerId);
  };
  const onMove = (e: PointerEvent<HTMLDivElement>) => {
    if (drag.current) setLayout({ sideWidth: drag.current.width + (drag.current.x - e.clientX) });
  };
  const onUp = () => { drag.current = null; };
  const onKey = (e: KeyboardEvent<HTMLDivElement>) => {
    const step = e.shiftKey ? 64 : 16;
    if (e.key === "ArrowLeft") setLayout({ sideWidth: width + step });
    else if (e.key === "ArrowRight") setLayout({ sideWidth: width - step });
    else if (e.key === "Home") setLayout({ sideWidth: SIDE_MAX });
    else if (e.key === "End") setLayout({ sideWidth: SIDE_MIN });
    else return;
    e.preventDefault();
  };
  return (
    <div className="splitter" role="separator" aria-orientation="vertical" aria-label="Resize the side panel"
      aria-valuenow={width} aria-valuemin={SIDE_MIN} aria-valuemax={SIDE_MAX} tabIndex={0}
      onPointerDown={onDown} onPointerMove={onMove} onPointerUp={onUp} onPointerCancel={onUp} onKeyDown={onKey}
      onDoubleClick={() => setLayout({ sideWidth: 340 })} title="Drag to resize · double-click to reset" />
  );
}

export function HomePage() {
  const { app } = useApp();
  const orb = useOrbState();
  const reduced = useReducedMotion();
  const assistant = useAppState((s) => s.assistant);
  const detail = useAppState((s) => s.settings?.orb_detail ?? "auto");
  const approvals = useAppState((s) => s.approvals.length);
  const wake = useAppState((s) => (s.snapshot?.voice.wake ? s.snapshot.voice.wake_phrase ?? null : null));
  const layout = useLayout();
  const root = useRef<HTMLDivElement>(null);
  const main = useRef<HTMLDivElement>(null);
  const roomFor = useAppState((s) => (s.conversation.slice(-LATEST).some((m) => m.attachments?.length) ? "card" : s.conversation.length || s.streaming ? "talk" : "orb"));
  const heroRef = useRef<HTMLElement>(null);
  const stage = useStage(main, layout.orbStep, roomFor, heroRef);
  useGsap(root, (r) => { arrive(".home-side .section", r, 0.06); }, [layout.side]);
  const background = assistant?.background;
  const paused = Boolean(assistant?.paused);
  const hello = greeting();

  const newConversation = () => void app.api.newConversation().catch((e: Error) =>
    app.store.notify({ tone: "danger", title: "Could not start a new conversation", message: e.message }));

  return (
    <div className={`home ${layout.side ? "" : "home--focus"}`} ref={root}
      style={{ "--side-w": `${layout.sideWidth}px` } as CSSProperties}>
      <div className="home-main" ref={main}>
        <section className="home-hero" aria-labelledby="home-state" ref={heroRef}>
          <div className="home-orb">
            <Orb state={orb.state} label={orb.label} size={stage.size} detail={detail} reducedMotion={reduced} level={orb.level}
              agents={orb.agents} interactive />
          </div>
          <h1 className="home-state" id="home-state" aria-live="polite">{orb.label}</h1>
          <p className="home-sentence">{orb.state === "IDLE" ? `${hello}${/[?!]$/.test(hello) ? "" : "."} What should we work on?` : orb.sentence}</p>
          {background?.state && orb.state !== background.state && (
            <p className="meta home-background">
              In the background: {background.agents ? `${background.agents} agent${background.agents > 1 ? "s" : ""} working` : "the team is planning"}
              {" "}on {background.runs} run{background.runs > 1 ? "s" : ""}. <a className="link" href={href("orchestration")}>See the work</a>
            </p>
          )}
          {wake && orb.state === "IDLE" && <p className="meta home-wake">Say “{wake.replace(/\b\w/g, (c) => c.toUpperCase())}” to talk</p>}
          <div className="orb-size" role="group" aria-label="Orb size">
            <IconButton label="Smaller orb" icon={Minus} disabled={layout.orbStep <= 0}
              onClick={() => setLayout((l) => ({ orbStep: l.orbStep - 1 }))} />
            <IconButton label="Bigger orb" icon={Plus} disabled={layout.orbStep >= ORB_STEPS.length - 1}
              onClick={() => setLayout((l) => ({ orbStep: l.orbStep + 1 }))} />
          </div>
          {assistant?.state === "ERROR" && <Button variant="quiet" onClick={() => void app.api.dismissError()}>Dismiss the error</Button>}
        </section>
        <section className="home-chat" aria-label="Conversation">
          <div className="home-chat__head">
            <a className="home-chat__open" href={href("chat")}><MessagesSquare size={14} aria-hidden="true" /> Open the full chat</a>
            <IconButton label={paused ? "Resume XENIO" : "Pause XENIO"} icon={paused ? Play : Pause}
              onClick={() => void app.api.setPaused(!paused)} />
            <IconButton label="New conversation" icon={MessageSquarePlus} onClick={newConversation} />
          </div>
          <div className="home-chat__scroll">
            <Transcript limit={LATEST} empty={<TryThese />} />
          </div>
          <div className="decision-tray" aria-label="Needs your decision">
            <GrantChip />
            {approvals > 0 && <PendingApprovals compact />}
            <PlansToStart />
          </div>
          <Composer autoFocus disclaimer idleHint={<span className="sr-only">Enter to send, Shift+Enter for a new line.</span>} />
        </section>
      </div>
      {layout.side && (
        <>
          <Splitter width={layout.sideWidth} />
          <aside className="home-side" aria-label="At a glance">
            <div className="home-side__head">
              <p className="home-side__title">At a glance</p>
              <IconButton label="Hide the side panel" icon={PanelRightClose} onClick={() => setLayout({ side: false })} />
            </div>
            <BriefGlance />
            <NeedsAttention />
            <PickUp />
            <RunningNow />
            <OpenTasks />
            <ComingUp />
            <RecentActivity />
            <SystemSummary />
          </aside>
        </>
      )}
    </div>
  );
}
