/** Today: the daily brief (2026-12-11). The day at one look, from the real sources: "the one thing" to do first and all else that
 * needs you (2026-12-23), the calendar, important mail, what XENIO sent for you, the DSA coach, tasks and reminders. Read out loud
 * on XENIO's voice with one press. A source that could not be read says so and why; nothing is filled in. */
import {
  ArrowRight, BellRing, CalendarDays, CheckCircle2, Circle, Clock, Flame, Inbox, ListChecks, RefreshCw, Repeat,
  Send, Settings2, ShieldAlert, Sparkles, Swords, Target, Trophy, X, type LucideIcon,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import type { BriefEvent, BriefPost, BriefSettings, DailyBriefData } from "../api/types";
import { inGmail } from "../mail/bits";
import { Day, LOOK, Needs, place, Press } from "../mail/Needs";
import type { DayCount, MailAct } from "../mail/types";
import { DayPlan } from "../plan/DayPlan";
import type { PlanAct, PlanHere } from "../plan/types";
import { useApp } from "../state/context";
import { href } from "../state/router";
import { useResource } from "../state/useResource";
import { PlayBrief } from "./PlayBrief";

const THING_ICON: Record<string, LucideIcon> = { dsa: Target, plan: Sparkles, resolve: Repeat, open: Sparkles };

const clock = (iso: string) => {
  const m = /T(\d{2}):(\d{2})/.exec(iso);
  if (!m) return "";
  const h = Number(m[1]);
  return `${h % 12 || 12}:${m[2]} ${h < 12 ? "AM" : "PM"}`;
};

const minutesOf = (iso: string) => {
  const m = /T(\d{2}):(\d{2})/.exec(iso);
  return m ? Number(m[1]) * 60 + Number(m[2]) : null;
};

/** The sun's (or moon's) place on the day's arc, 6 AM to 10 PM. */
function DayArc({ now }: { now: Date }) {
  const t = Math.min(1, Math.max(0, (now.getHours() * 60 + now.getMinutes() - 360) / 960));
  const angle = Math.PI * (1 - t);
  const x = 60 + 50 * Math.cos(angle), y = 58 - 50 * Math.sin(angle);
  const night = now.getHours() < 6 || now.getHours() >= 22;
  return (
    <svg className="td-arc" viewBox="0 0 120 64" aria-hidden="true">
      <line x1="0" y1="58" x2="120" y2="58" className="td-arc__horizon" />
      <path d="M10 58 A50 50 0 0 1 110 58" className="td-arc__path" />
      <path d="M10 58 A50 50 0 0 1 110 58" className="td-arc__done" style={{ strokeDasharray: `${t * 157} 200` }} />
      <circle cx={x} cy={y} r="5.5" className={night ? "td-arc__moon" : "td-arc__sun"} />
      <circle cx={x} cy={y} r="11" className="td-arc__glow" />
    </svg>
  );
}

function Card({ icon: Icon, title, meta, children, className = "", style }: { icon: LucideIcon; title: string; meta?: React.ReactNode; children: React.ReactNode; className?: string; style?: React.CSSProperties }) {
  return (
    <section className={`td-card ${className}`} style={style} aria-label={title}>
      <header className="td-card__head"><span className="td-card__icon" aria-hidden="true"><Icon size={15} /></span><h2>{title}</h2>{meta && <span className="td-card__meta">{meta}</span>}</header>
      {children}
    </section>
  );
}

function Missing({ reason, what }: { reason?: string; what: string }) {
  return <p className="td-missing"><ShieldAlert size={14} aria-hidden="true" /> Couldn't read {what}{reason ? `: ${reason}` : "."}</p>;
}

function Schedule({ events, now }: { events: BriefEvent[]; now: Date }) {
  const allDay = events.filter((e) => e.all_day);
  const timed = events.filter((e) => !e.all_day).sort((a, b) => a.start.localeCompare(b.start));
  const nowMin = now.getHours() * 60 + now.getMinutes();
  const nowAt = timed.findIndex((e) => (minutesOf(e.start) ?? 0) > nowMin);
  const row = (e: BriefEvent, i: number) => {
    const start = minutesOf(e.start) ?? 0, end = minutesOf(e.end) ?? start;
    const past = end <= nowMin, live = start <= nowMin && nowMin < end;
    const body = (<><span className="td-ev__time tabular">{clock(e.start)}</span>
      <span className="td-ev__dot" aria-hidden="true" />
      <span className="td-ev__body"><strong>{e.title}</strong><span className="meta">{clock(e.start)} – {clock(e.end)}{e.location ? ` · ${e.location}` : ""}</span></span>
      {live && <span className="td-ev__live">Now</span>}</>);
    return <li key={e.id ?? i} className={`td-ev ${past ? "is-past" : ""} ${live ? "is-live" : ""}`}>
      {e.link ? <a href={e.link} target="_blank" rel="noreferrer">{body}</a> : <div>{body}</div>}</li>;
  };
  if (!events.length) return <div className="td-empty"><CalendarDays size={22} aria-hidden="true" /><p><strong>A clear calendar.</strong> No meetings today: the whole day is yours.</p></div>;
  return (
    <>
      {allDay.length > 0 && <div className="td-allday">{allDay.map((e, i) => <span key={e.id ?? i} className="td-chip">{e.title}</span>)}</div>}
      <ol className="td-timeline">
        {timed.map((e, i) => (
          <FragmentWithNow key={e.id ?? i} showNow={i === nowAt} now={now}>{row(e, i)}</FragmentWithNow>
        ))}
        {nowAt === -1 && timed.length > 0 && <NowLine now={now} />}
      </ol>
    </>
  );
}

function NowLine({ now }: { now: Date }) {
  return <li className="td-now" aria-label="Now"><span className="tabular">{now.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}</span><i aria-hidden="true" /></li>;
}

function FragmentWithNow({ showNow, now, children }: { showNow: boolean; now: Date; children: React.ReactNode }) {
  return <>{showNow && <NowLine now={now} />}{children}</>;
}

const hue = (s: string) => [...s].reduce((h, c) => (h * 31 + c.charCodeAt(0)) % 360, 7);

/** What XENIO found important, in its words; then what else is unread. */
function Mail({ data, post }: { data: NonNullable<DailyBriefData["sections"]["inbox"]>; post: BriefPost }) {
  const matters = (post.matters ?? []).map((m) => ({ id: m.id, from: m.sender, subject: m.summary, snippet: m.deadline, important: true, unread: undefined, thread: m.thread }));
  const read = new Set(matters.map((m) => m.id));
  const msgs = [...matters, ...(data.messages ?? []).filter((m) => !read.has(m.id)).map((m) => ({ ...m, thread: m.id }))].slice(0, 6);
  const account = post.account || data.account || "";
  const gmail = Boolean(post.account) || /@gmail\.com$|@googlemail\.com$/i.test(account);
  if (!msgs.length) return <div className="td-empty"><Inbox size={22} aria-hidden="true" /><p><strong>Nothing new.</strong> No email in the last two days.</p></div>;
  return (
    <ul className="td-mail">
      {msgs.map((m) => {
        const inner = (<><span className="td-avatar" style={{ "--h": hue(m.from) } as React.CSSProperties} aria-hidden="true">{m.from.trim().charAt(0).toUpperCase() || "?"}</span>
          <span className="td-mail__body"><span className="td-mail__from">{m.from}{m.important && m.unread !== false && <span className="td-mail__tag">Important</span>}</span><span className="td-mail__subject">{m.subject}</span>
            {m.snippet && <span className="td-mail__snip">{m.snippet}</span>}</span></>);
        return <li key={m.id} className={m.unread === false ? "is-read" : undefined}>{gmail ? <a href={inGmail(account, m.thread)} target="_blank" rel="noreferrer">{inner}</a> : <div>{inner}</div>}</li>;
      })}
    </ul>
  );
}

const COUNTS: [keyof DayCount, string, boolean][] = [["sent", "Emails sent", false], ["first", "First letters", true], ["follow", "Follow-ups", true], ["alone", "Answered by XENIO", true], ["yours", "Sent with your yes", true],
  ["answered", "Answers you got", false], ["interested", "Interested", true], ["read", "Emails read for you", false]];

/** The mailroom in numbers. A line that is zero on both days is left out. */
function Sent({ post }: { post: BriefPost }) {
  const [before, now] = [post.yesterday!, post.today!];
  const rows = COUNTS.filter(([key]) => before[key] || now[key]);
  if (!rows.length) return <div className="td-empty"><Send size={22} aria-hidden="true" /><p><strong>Nothing yet.</strong> {post.outreach ? "No email went out or came in since yesterday." : <><a href={href("mail")}>Give XENIO a list of companies</a> and it writes to them.</>}</p></div>;
  return (
    <table className="td-count">
      <thead><tr><td /><th scope="col">Yesterday</th><th scope="col">Today</th></tr></thead>
      <tbody>{rows.map(([key, words, part]) => <tr key={key} className={part ? "is-part" : undefined}><th scope="row">{words}</th><td>{before[key]}</td><td>{now[key]}</td></tr>)}</tbody>
    </table>
  );
}

function Ring({ value, goal }: { value: number; goal: number }) {
  const share = goal ? Math.min(1, value / goal) : 0;
  return (
    <svg className="td-ring" viewBox="0 0 44 44" aria-hidden="true">
      <circle cx="22" cy="22" r="18" className="td-ring__bg" />
      {share > 0 && <circle cx="22" cy="22" r="18" className="td-ring__fg" style={{ strokeDasharray: `${share * 113.1} 113.1` }} />}
    </svg>
  );
}

function Dsa({ d }: { d: NonNullable<DailyBriefData["sections"]["dsa"]> }) {
  if (!d.started) return <div className="td-empty"><Target size={22} aria-hidden="true" /><p><strong>The DSA coach is not started.</strong> <a href="#/practice">Start it</a> for a problem a day.</p></div>;
  const s = d.streak!;
  return (
    <div className="td-dsa">
      <div className="td-dsa__top">
        <div className={`td-flame ${s.at_risk ? "is-risk" : s.done_today ? "is-done" : ""}`}>
          <Flame size={26} aria-hidden="true" /><span className="tabular">{s.current}</span><small>day streak</small>
        </div>
        <div className="td-goal"><Ring value={s.today} goal={s.goal} /><span className="tabular">{s.today}/{s.goal}</span><small>today</small></div>
        {d.rating ? <div className="td-stat"><Trophy size={15} aria-hidden="true" /><span className="tabular">{d.rating}</span><small>contest</small></div> : null}
      </div>
      {d.today && (
        <a className="td-problem" href={`#/practice/${d.today.id}`}>
          <span className={`td-lvl td-lvl--${d.today.level.toLowerCase()}`}>{d.today.level}</span>
          <span className="td-problem__t"><strong>{d.today.title}</strong><span className="meta">{d.today.concept}</span></span>
          {d.today.status === "solved" ? <CheckCircle2 size={18} className="td-ok" aria-label="solved" /> : <ArrowRight size={16} aria-hidden="true" />}
        </a>
      )}
      {(d.plan?.length ?? 0) > 0 && (
        <ul className="td-plan" aria-label="Today's plan">
          {d.plan!.map((p, i) => (
            <li key={i} className={p.done ? "is-done" : ""}>
              {p.done ? <CheckCircle2 size={15} aria-hidden="true" /> : <Circle size={15} aria-hidden="true" />}
              {p.id && !p.done ? <a href={`#/practice/${p.id}`}>{p.title}</a> : <span>{p.title}</span>}
              <span className="meta">{p.type}</span>
            </li>
          ))}
        </ul>
      )}
      {(d.resolves_due ?? 0) > 0 && <a className="td-resolve" href="#/practice"><Repeat size={14} aria-hidden="true" /> {d.resolves_due} re-solve{d.resolves_due === 1 ? "" : "s"} due from memory</a>}
    </div>
  );
}

function Tasks({ data, reminders }: { data: DailyBriefData["sections"]["tasks"]; reminders: DailyBriefData["sections"]["reminders"] }) {
  const tasks = data?.available ? data.top ?? [] : [];
  const rem = reminders?.available ? reminders.items ?? [] : [];
  if (!tasks.length && !rem.length) {
    return data?.available === false ? <Missing what="your tasks" reason={data.reason} />
      : <div className="td-empty"><ListChecks size={22} aria-hidden="true" /><p><strong>Nothing pending.</strong> Say "add a task…" to XENIO any time.</p></div>;
  }
  return (
    <ul className="td-tasks">
      {rem.map((r, i) => <li key={`r${i}`}><BellRing size={14} aria-hidden="true" /><span>{r.text}</span><span className="td-when tabular">{clock(r.at) || "today"}</span></li>)}
      {tasks.map((t) => (
        <li key={t.id} className={t.overdue ? "is-late" : ""}>
          <Circle size={14} aria-hidden="true" /><span>{t.title}</span>
          {t.overdue ? <span className="td-tag td-tag--late">overdue</span> : t.due ? <span className="td-when">{t.due}</span> : t.priority === "high" ? <span className="td-tag">high</span> : null}
        </li>
      ))}
    </ul>
  );
}

function SettingsDialog({ s, close, save }: { s: BriefSettings; close: () => void; save: (c: Partial<BriefSettings>) => Promise<void> }) {
  const [name, setName] = useState(s.name);
  const [busy, setBusy] = useState(false);
  const change = async (c: Partial<BriefSettings>) => { setBusy(true); try { await save(c); } finally { setBusy(false); } };
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") close(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [close]);
  return (
    <div className="scrim" onClick={close}>
      <div className="dialog td-settings" role="dialog" aria-modal="true" aria-labelledby="td-set-h" onClick={(e) => e.stopPropagation()}>
        <header className="td-settings__head"><h2 id="td-set-h">Daily brief</h2><button type="button" className="icon-btn" aria-label="Close" onClick={close}><X size={16} /></button></header>
        <div className="td-settings__row">
          <span><strong>Make it every morning</strong><span className="meta">You get a notice here and on your phone</span></span>
          <label className="switch"><input type="checkbox" role="switch" checked={s.on} disabled={busy} aria-label={`Every morning: ${s.on ? "on" : "off"}`}
            onChange={() => void change({ on: !s.on })} /><span className="switch__track" aria-hidden="true" /></label>
        </div>
        <div className="td-settings__row">
          <span><strong>At</strong><span className="meta">Or the first time XENIO runs after it, until 2 PM</span></span>
          <input type="time" aria-label="Brief time" value={s.time} disabled={busy || !s.on} onChange={(e) => e.target.value && void change({ time: e.target.value })} />
        </div>
        <div className="td-settings__row">
          <span><strong>When I first open XENIO</strong><span className="meta">The first time each day after 6 AM, it is read to me without asking</span></span>
          <label className="switch"><input type="checkbox" role="switch" checked={s.on_open ?? true} disabled={busy || !s.on}
            aria-label={`Brief when I first open XENIO: ${(s.on_open ?? true) ? "on" : "off"}`}
            onChange={() => void change({ on_open: !(s.on_open ?? true) })} /><span className="switch__track" aria-hidden="true" /></label>
        </div>
        <div className="td-settings__row">
          <span><strong>Read it out loud</strong><span className="meta">On XENIO's voice, when it is running</span></span>
          <label className="switch"><input type="checkbox" role="switch" checked={s.speak} disabled={busy} aria-label={`Read it out loud: ${s.speak ? "on" : "off"}`}
            onChange={() => void change({ speak: !s.speak })} /><span className="switch__track" aria-hidden="true" /></label>
        </div>
        <div className="td-settings__row">
          <span><strong>Call me</strong><span className="meta">For the greeting (optional)</span></span>
          <input type="text" aria-label="Your name for the greeting" value={name} maxLength={40} placeholder="Your name"
            onChange={(e) => setName(e.target.value)} onBlur={() => name !== s.name && void change({ name })} />
        </div>
      </div>
    </div>
  );
}

/** Your day, planned the evening before. It is kept on your server, so here and on your phone it is the same one. */
function MyDay() {
  const { app } = useApp();
  const res = useResource(() => app.api.plan(), ["mail"]);
  const [here, setHere] = useState<PlanHere | null>(null);
  useEffect(() => { if (res.data) setHere(res.data); }, [res.data]);
  useEffect(() => { const t = window.setInterval(() => { if (document.visibilityState === "visible") res.reload(); }, 30_000); return () => window.clearInterval(t); }, [res.reload]);
  const act: PlanAct = async (op, more) => {
    const after = await app.api.plan(op, more);
    if (!after.on) throw new Error("There is no server that keeps your day");
    setHere(after);
    return after;
  };
  if (!here?.on) return null;
  return (
    <section className="td-day" aria-labelledby="td-day-h">
      <h2 id="td-day-h">My day{here.away && <span className="meta">Your server does not answer right now. This is how it was.</span>}</h2>
      <DayPlan state={here} act={act} list={false} />
    </section>
  );
}

export function TodayPage() {
  const { app } = useApp();
  const res = useResource((sig) => app.api.brief(false, sig), ["brief", "mail"]);
  const [b, setBrief] = useState<DailyBriefData | null>(null); // the latest one, however it came
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState("");
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [now, setNow] = useState(() => new Date());
  const seenSent = useRef(false);

  useEffect(() => { if (res.data) setBrief(res.data); }, [res.data]);
  useEffect(() => { const t = window.setInterval(() => setNow(new Date()), 30_000); return () => window.clearInterval(t); }, []);
  useEffect(() => {
    if (b && !b.seen && !seenSent.current) { seenSent.current = true; void app.api.briefOp("seen").catch(() => {}); }
  }, [b, app]);

  const refresh = async () => {
    setRefreshing(true); setError("");
    try { setBrief(await app.api.brief(true)); } catch (e) { setError(e instanceof Error ? e.message : String(e)); } finally { setRefreshing(false); }
  };
  const save = async (c: Partial<BriefSettings>) => {
    try { setBrief(await app.api.briefOp("settings", c) as DailyBriefData); } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
  };
  const act: MailAct = async (op, extra) => { const mail = await app.api.mailOp(op, extra); res.reload(); return mail; };

  const part = b?.part ?? (now.getHours() < 12 ? "morning" : now.getHours() < 17 ? "afternoon" : "evening");
  const stars = useMemo(() => Array.from({ length: 18 }, (_, i) => ({ left: `${(i * 53) % 100}%`, top: `${(i * 37) % 70}%`, d: `${(i % 5) * 0.7}s` })), []);

  if (!b) {
    return (
      <div className="td">
        <section className={`td-hero td-hero--${part} is-loading`} aria-busy={!res.error}>
          <div className="td-sky" aria-hidden="true"><span className="td-blob td-blob--a" /><span className="td-blob td-blob--b" /></div>
          {res.error ? <p className="td-error" role="alert">{res.error}</p>
            : <><p className="td-date">Putting your day together…</p><div className="td-skel td-skel--h" /><div className="td-skel" /><div className="td-skel td-skel--s" /></>}
        </section>
      </div>
    );
  }

  const s = b.sections, one = b.one_thing, post: BriefPost = s.mail?.available ? s.mail : { available: false }, account = post.account ?? "";
  const first = (b.needs ?? []).find((x) => x.kind === one.kind && x.title === one.title);
  const rest = (b.needs ?? []).filter((x) => x !== first);
  const to = first && place(first, account);
  const go = !to ? { href: one.href, words: one.action, out: false } : "id" in to ? { href: href("mail", to.id), words: to.words, out: false } : to;
  const Thing = THING_ICON[one.kind] ?? LOOK[one.kind]?.[0] ?? Sparkles;
  const later = (post.coming ?? []).filter((d) => new Date(d.start * 1000).toDateString() !== now.toDateString()).slice(0, 4); // today's stand in the schedule
  const row = (i: number) => ({ "--i": i }) as React.CSSProperties;
  const heads = s.heads_up?.available ? s.heads_up.items ?? [] : [];
  const madeAt = new Date(b.made);
  return (
    <div className="td">
      <section className={`td-hero td-hero--${part}`}>
        <div className="td-sky" aria-hidden="true">
          <span className="td-blob td-blob--a" /><span className="td-blob td-blob--b" /><span className="td-blob td-blob--c" />
          {(part === "evening" || part === "night") && stars.map((st, i) => <i key={i} className="td-star" style={{ left: st.left, top: st.top, animationDelay: st.d }} />)}
        </div>
        <DayArc now={now} />
        <p className="td-date">{b.date} <span aria-hidden="true">·</span> <span className="tabular">{now.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}</span></p>
        <h1 className="td-greet">Good {part === "night" ? "evening" : part}{b.name ? <>, <span className="td-name">{b.name}</span></> : null}.</h1>
        <ul className="td-lines">{b.lines.map((l, i) => <li key={i} style={{ "--i": i } as React.CSSProperties}>{l}</li>)}</ul>
        <div className="td-actions">
          <PlayBrief text={b.spoken} auto={!b.seen} />
          <button type="button" className="td-ghost" onClick={() => void refresh()} disabled={refreshing} aria-label="Make the brief again">
            <RefreshCw size={14} className={refreshing ? "td-spin" : ""} aria-hidden="true" /> {refreshing ? "Refreshing" : "Refresh"}</button>
          <button type="button" className="td-ghost td-ghost--icon" onClick={() => setSettingsOpen(true)} aria-label="Brief settings"><Settings2 size={15} aria-hidden="true" /></button>
          <span className="td-made meta"><Clock size={12} aria-hidden="true" /> made {madeAt.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}{b.took != null && !b.cached ? ` in ${b.took.toFixed(1)} s` : ""}</span>
        </div>
        {error && <p className="td-error" role="alert">{error}</p>}
      </section>

      <div className={`td-one td-one--${one.kind}`}>
        <span className="td-one__glow" aria-hidden="true" />
        <span className="td-one__icon" aria-hidden="true"><Thing size={22} /></span>
        <span className="td-one__text" id="td-one"><span className="td-one__label">Your one thing</span> <strong>{one.title}</strong> <span className="td-one__why">{one.why}</span></span>
        <span className="td-one__do">
          {first?.do && <Press x={first} act={act} />}
          <a className="td-one__go" id="td-go" aria-labelledby="td-one td-go" href={go.href} {...(go.out ? { target: "_blank", rel: "noreferrer" } : {})}>{go.words} <ArrowRight size={15} aria-hidden="true" /></a>
        </span>
      </div>

      {rest.length > 0 && (
        <section className="td-needs" aria-labelledby="td-needs-h">
          <h2 id="td-needs-h">{first ? "Also needs you" : "Needs you"}</h2>
          <Needs items={rest} account={account} act={act} onOpen={(id) => { window.location.hash = href("mail", id); }} />
        </section>
      )}

      <MyDay />

      {heads.length > 0 && (
        <div className="td-heads" aria-label="Heads up">
          {heads.map((h, i) => <a key={i} href={h.href} className={`td-head td-head--${h.tone}`}><ShieldAlert size={13} aria-hidden="true" /> {h.text}</a>)}
        </div>
      )}

      <div className="td-grid">
        <Card icon={CalendarDays} title="Schedule" className="td-card--schedule" style={row(0)}
          meta={s.schedule?.available ? `${(s.schedule.events ?? []).length} today` : undefined}>
          {s.schedule ? (s.schedule.available ? <Schedule events={s.schedule.events ?? []} now={now} /> : <Missing what="your calendar" reason={s.schedule.reason} />)
            : <Missing what="your calendar" reason="Google Calendar is not connected" />}
          {later.length > 0 && <div className="td-later"><h3>Coming up</h3><ul>{later.map((d) => <Day key={d.id} d={d} />)}</ul></div>}
        </Card>
        {post.on && post.today && post.yesterday && (
          <Card icon={Send} title="Sent for you" className="td-card--sent" style={row(1)} meta={<a href={href("mail")}>Open Mail</a>}><Sent post={post} /></Card>
        )}
        <Card icon={Swords} title="DSA" className="td-card--dsa" style={row(2)}
          meta={s.dsa?.available && s.dsa.level ? `Lv ${s.dsa.level.level} · ${s.dsa.level.title}` : undefined}>
          {s.dsa?.available ? <Dsa d={s.dsa} /> : <Missing what="the DSA coach" reason={s.dsa?.reason} />}
        </Card>
        <Card icon={Inbox} title="Email" className="td-card--mail" style={row(3)}
          meta={s.inbox?.available ? ((n) => n ? `${n} unread` : "all read")(s.inbox.unread ?? (s.inbox.messages ?? []).length) : undefined}>
          {s.inbox?.available ? <Mail data={s.inbox} post={post} /> : <Missing what="your email" reason={s.inbox?.reason} />}
        </Card>
        <Card icon={ListChecks} title="Tasks & reminders" className="td-card--tasks" style={row(4)}
          meta={s.tasks?.available && s.tasks.counts ? `${s.tasks.counts.open ?? 0} open` : undefined}>
          <Tasks data={s.tasks} reminders={s.reminders} />
        </Card>
      </div>

      {settingsOpen && <SettingsDialog s={b.settings} close={() => setSettingsOpen(false)} save={save} />}
    </div>
  );
}
