import { ArrowRight, AudioLines, MessagesSquare, Mic, Minus, PanelRightClose, Pause, Play, Plus, Square, Sunrise } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type CSSProperties, type KeyboardEvent, type PointerEvent } from "react";
import { Agent } from "../agent/Agent";
import { agentLook, type RGB } from "../agent/look";
import { useAgentPhase } from "../agent/phase";
import { latestWords, plainWords, readingTime } from "../agent/subtitle";
import { PendingApprovals } from "../components/Conversation";
import { useEffort } from "../effort/useEffort";
import { GrantChip, PlansToStart } from "../components/Decisions";
import { Glass } from "../components/Glass";
import { PhantomBanner } from "../components/Phantom";
import { VoiceBars as Bars } from "../components/VoiceBars";
import { Button, Empty, IconButton, Loaded, Section, Status, StatusOf, Time } from "../components/ui";
import { arrive, useGsap, useReducedMotion } from "../motion/motion";
import { useApp, useAppState } from "../state/context";
import { ORB_STEPS, SIDE_MAX, SIDE_MIN, setLayout, toggleFolded, useLayout } from "../state/layout";
import { href } from "../state/router";
import { useResource } from "../state/useResource";
import { activityLine } from "./activityText";
import { greeting } from "./greeting";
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

const css = (c: RGB) => `rgb(${c.join(" ")})`;

/** What is being said, by you or by XENIO, as a subtitle; null when nobody is (then the phase's own sentence shows). */
export function useSubtitle(): { who: "you" | "xenio"; text: string; live: boolean; more: boolean } | null {
  const heard = useAppState((s) => s.assistant?.heard ?? "");
  const streaming = useAppState((s) => s.streaming);
  const speaking = useAppState((s) => s.voice.speaking || s.assistant?.voice === "speaking");
  const last = useAppState((s) => s.conversation.at(-1) ?? null);
  const arrived = useAppState((s) => s.arrived);
  const answer = last?.role === "assistant" && last.id === arrived ? last : null;
  const words = useMemo(() => (answer ? plainWords(answer.error ?? answer.text) : ""), [answer]);
  const [read, setRead] = useState<string | null>(arrived); // an answer from before this page opened is not said again
  useEffect(() => {
    if (!answer || speaking || read === answer.id) return;
    const id = window.setTimeout(() => setRead(answer.id), readingTime(words));
    return () => window.clearTimeout(id);
  }, [answer, speaking, read, words]);
  if (heard) return { who: "you", text: latestWords(heard), live: true, more: false };
  if (streaming) {
    const said = plainWords(streaming.text);
    if (said) return { who: "xenio", text: latestWords(said), live: true, more: false };
    return last?.role === "user" ? { who: "you", text: latestWords(last.text), live: true, more: false } : null;
  }
  if (!answer || (read === answer.id && !speaking)) return null;
  const more = words.length > 200 || Boolean(answer.attachments?.length || answer.next?.length || answer.sources?.length) || /```|^\s*\|/m.test(answer.text);
  return { who: "xenio", text: words || "It is in the chat.", live: false, more };
}

/** The bars in the talk button, as still as you want your XENIO to be. */
export function VoiceBars({ level }: { level: (() => number) | null }) {
  return <Bars level={level} reduced={useReducedMotion()} />;
}

/** The one control of a page made for talking: talk, say you are done, or stop XENIO, whichever makes sense now. */
function TalkButton({ level, onNear, onPress }: { level: (() => number) | null; onNear: (near: boolean) => void; onPress: () => void }) {
  const { app } = useApp();
  const assistant = useAppState((s) => s.assistant);
  const voice = useAppState((s) => s.voice);
  const info = useAppState((s) => s.snapshot?.voice);
  const ready = info?.engine === true || (info?.stt ?? false);
  const connected = assistant?.connection === "connected";
  const listening = voice.listening || assistant?.voice === "listening";
  const transcribing = voice.transcribing || assistant?.voice === "transcribing";
  const speaking = voice.speaking || assistant?.voice === "speaking";
  const now = listening ? { label: "Stop listening and send", text: "Listening", icon: AudioLines, act: () => void app.toggleListening(), mode: "on" }
    : speaking ? { label: "Stop speaking", text: "Stop", icon: Square, act: () => app.stopSpeaking(), mode: "stop" }
    : assistant?.turn ? { label: "Stop XENIO", text: "Stop", icon: Square, act: () => void app.cancel(), mode: "stop" }
    : assistant?.paused ? { label: "Resume XENIO", text: "Resume", icon: Play, act: () => void app.api.setPaused(false), mode: "" }
    : { label: ready ? "Speak to XENIO" : "Voice input is not set up", text: "Talk", icon: Mic, act: () => void app.toggleListening(), mode: "" };
  const Icon = now.icon;
  return (
    <button type="button" className={`glass talk-btn ${now.mode ? `talk-btn--${now.mode}` : ""}`} aria-label={now.label} title={now.label}
      aria-pressed={listening} disabled={now.mode === "" && !assistant?.paused && (!ready || transcribing || !connected)}
      onPointerEnter={() => onNear(true)} onPointerLeave={() => onNear(false)} onFocus={() => onNear(true)} onBlur={() => onNear(false)}
      onClick={() => { onPress(); now.act(); }}>
      <Glass /><span className="talk-btn__ring" aria-hidden="true" />
      {listening || speaking ? <VoiceBars level={level} /> : <Icon className="talk-btn__icon" size={now.mode === "stop" ? 15 : 19} aria-hidden="true" />} <span>{now.text}</span>
    </button>
  );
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

/** Home is for talking: XENIO's agent, what is being said, and one button. Typing, and everything said before, is on the
 *  Chat page. A question that waits for a yes still shows here: it must never be missed. */
export function HomePage() {
  const { app } = useApp();
  const orb = useAgentPhase();
  const reduced = useReducedMotion();
  const assistant = useAppState((s) => s.assistant);
  const detail = useAppState((s) => s.settings?.orb_detail ?? "auto");
  const approvals = useAppState((s) => s.approvals.length);
  const voiceError = useAppState((s) => s.voiceError);
  const wake = useAppState((s) => (s.snapshot?.voice.wake ? s.snapshot.voice.wake_phrase ?? null : null));
  const canHear = useAppState((s) => Boolean(s.snapshot?.voice.engine || s.snapshot?.voice.stt));
  const layout = useLayout();
  const reflex = Boolean(assistant?.hands);
  const root = useRef<HTMLDivElement>(null);
  const [near, setNear] = useState(false);
  const [taps, setTaps] = useState(0);
  const effort = useEffort();
  const { tool, hands, writing, agents, music } = orb;
  const look = useMemo(() => agentLook(orb.state, { tool, hands, writing, near, agents, music }), [orb.state, tool, hands, writing, near, agents, music]);
  const subtitle = useSubtitle();
  useGsap(root, (r) => { arrive(".home-side .section", r, 0.06); }, [layout.side]);
  const background = assistant?.background;
  const paused = Boolean(assistant?.paused);
  const hello = greeting();

  return (
    <div className={`home ${layout.side ? "" : "home--focus"}`} ref={root}
      style={{ "--side-w": `${layout.sideWidth}px`, "--phase": css(look.key), "--phase-rim": css(look.rim), "--phase-spark": css(look.spark) } as CSSProperties}>
      <div className="home-main">
        <section className="home-hero" aria-labelledby="home-state">
          <Agent state={orb.state} label={orb.label} look={look} reducedMotion={reduced} detail={detail} level={orb.level}
            size={ORB_STEPS[layout.orbStep] ?? 1} tap={taps} music={Boolean(assistant?.playing)} ultra={effort === "ultra"} />
          <h1 className="home-state" id="home-state" aria-live="polite">{orb.label}</h1>
          <div className="home-said">
            {subtitle ? (
              <p className={`home-subtitle home-subtitle--${subtitle.who}`} key={`${subtitle.who}${subtitle.live}`} aria-live={subtitle.live ? "off" : "polite"}>
                <span className="sr-only">{subtitle.who === "you" ? "You said: " : "XENIO: "}</span>
                <span className="home-subtitle__words">{subtitle.text}</span>
                {subtitle.more && <a className="home-subtitle__more" href={href("chat")}>See all of it in the chat</a>}
              </p>
            ) : (
              <p className="home-sentence">{orb.state === "IDLE" && !music ? `${hello}${/[?!]$/.test(hello) ? "" : "."} What should we work on?` : orb.sentence}</p>
            )}
            {!subtitle && background?.state && orb.state !== background.state && (
              <p className="meta home-background">
                In the background: {background.agents ? `${background.agents} agent${background.agents > 1 ? "s" : ""} working` : "the team is planning"}
                {" "}on {background.runs} run{background.runs > 1 ? "s" : ""}. <a className="link" href={href("orchestration")}>See the work</a>
              </p>
            )}
          </div>
          <div className="orb-size" role="group" aria-label="Agent size">
            <IconButton label="Smaller agent" icon={Minus} disabled={layout.orbStep <= 0}
              onClick={() => setLayout((l) => ({ orbStep: l.orbStep - 1 }))} />
            <IconButton label="Bigger agent" icon={Plus} disabled={layout.orbStep >= ORB_STEPS.length - 1}
              onClick={() => setLayout((l) => ({ orbStep: l.orbStep + 1 }))} />
          </div>
        </section>
        <section className="home-talk" aria-label="Talk to XENIO">
          <PhantomBanner />
          {voiceError && <p className="voice-error" role="alert">{voiceError}</p>}
          <div className="decision-tray" aria-label="Needs your decision">
            <GrantChip />
            {approvals > 0 && <PendingApprovals compact />}
            <PlansToStart />
          </div>
          {assistant?.state === "ERROR" && <Button variant="quiet" onClick={() => void app.api.dismissError()}>Dismiss the error</Button>}
          <div className="home-talk__row">
            <button type="button" className="glass glass--round" aria-label={paused ? "XENIO is paused" : "Pause XENIO"} title={paused ? "XENIO is paused" : "Pause XENIO"}
              disabled={paused} onClick={() => void app.api.setPaused(true)}><Glass /><Pause size={18} aria-hidden="true" /></button>
            <TalkButton level={orb.level} onNear={setNear} onPress={() => setTaps((n) => n + 1)} />
            <a className="glass glass--round" href={href("chat")} aria-label="Open the chat" title="Open the chat"><Glass /><MessagesSquare size={18} aria-hidden="true" /></a>
          </div>
          <p className="meta home-talk__hint">
            {!canHear ? <>Voice input is not set up yet. You can type in the <a className="link" href={href("chat")}>chat</a>.</>
              : reflex ? "Reflex is on: just say it and XENIO does it on your Mac"
              : wake ? <>Say “{wake.replace(/\b\w/g, (c) => c.toUpperCase())}”, or press Talk</> : "Press Talk and say what you need"}
          </p>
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
