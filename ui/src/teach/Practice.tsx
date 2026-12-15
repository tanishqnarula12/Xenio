import {
  ArrowLeft, Award, BarChart3, Braces, Briefcase, Bug, CalendarClock, Footprints, Code2, History, Maximize2, Minimize2, ShieldAlert, Timer, Brain, Check, ChevronLeft, ChevronRight, CircleDashed, Clock, ExternalLink, Eye, FileText, Flame, Heart, Lightbulb, ListChecks, Lock,
  Gauge, Map as MapIcon, MessageSquareCode, Play, RotateCcw, Search, Send, Shuffle, Sparkles, Swords, Target, TriangleAlert, Undo2, WandSparkles, X, Zap,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState, type PointerEvent as ReactPointerEvent } from "react";
import type { DsaComplexity, DsaInterviewResult, DsaListItem, DsaProblem, DsaRecover, DsaStatus } from "../api/types";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { useReveal } from "../components/Reveal";
import { RichText } from "../components/RichText";
import { ErrorNote, Loading } from "../components/ui";
import { useApp } from "../state/context";
import { href } from "../state/router";
import { useResource } from "../state/useResource";
import { highlight, LANGUAGE_NAMES, RUN_LINE, Thinking } from "./code";
import { TeachSolve } from "./TeachSolve";
import { Ring } from "../profile/CodingProfile";
import { exampleCases, FILE_EXT, KIND_WORDS, PASTE_MAX, useDsaSession, type DsaSession } from "./Dsa";
import { ExplainBack } from "./ExplainBack";
import { DayDetail, dayName } from "./DayDetail";
import { DsaReports } from "./DsaReports";
import { DsaRoadmap } from "./DsaRoadmap";
import { ContestPage } from "./Contest";
import { ReplayPage } from "./Replay";
import { SpeedDrillPage } from "./SpeedDrill";
import { Interviewer, MockScorecard, microphoneReady } from "./Interviewer";
import { unlockAudio } from "../voice/audio";
import { MistakeJournal, ResolveList, WeekPlan } from "./DsaJournal";
import { StepThrough } from "./StepThrough";

/**
 * The DSA practice screen (2026-12-08: "not like a proper coding environment … not at all leetcode level").
 * #/practice is the problem list; #/practice/<id> is the workspace: the problem on the left, the editor and a test console
 * on the right, Run and Submit at the top. All the coach's rules stay: typed-not-pasted, secret tests, hints cost credit.
 */

const LEVELS = ["Easy", "Medium", "Hard"] as const;
const go = (id: number) => { window.location.hash = href("practice", String(id)); };

/** Easy/Medium/Hard, or a sheet's own words (Striver: Basic, Core, Pro), coloured to match. */
const LEVEL_TONE: Record<string, string> = { easy: "easy", basic: "easy", medium: "medium", core: "medium", hard: "hard", pro: "hard" };
function Level({ level }: { level: string }) {
  return <span className={`px-level px-level--${LEVEL_TONE[level.toLowerCase()] ?? "none"}`}>{level}</span>;
}

// ---- the queue: the list a problem was opened from, for Previous and Next in the editor --------------------------------------

interface QueueItem { title: string; problem: number | null; start?: Record<string, unknown> }
const QUEUE = "xenio-dsa-queue";
function saveQueue(items: QueueItem[]) { try { sessionStorage.setItem(QUEUE, JSON.stringify(items.slice(0, 600))); } catch { /* storage full or off: no queue */ } }
function readQueue(): QueueItem[] { try { return JSON.parse(sessionStorage.getItem(QUEUE) || "[]") as QueueItem[]; } catch { return []; } }
function noteProblem(start: Record<string, unknown> | undefined, id: number) {
  if (!start) return;
  const items = readQueue();
  const hit = items.find((q) => JSON.stringify(q.start) === JSON.stringify(start));
  if (hit) { hit.problem = id; saveQueue(items); }
}

function StatusIcon({ status }: { status: string }) {
  if (status === "solved") return <Check size={16} className="px-st px-st--solved" aria-label="Solved" />;
  if (status === "open") return <CircleDashed size={16} className="px-st px-st--open" aria-label="Tried" />;
  if (status === "revealed") return <Eye size={16} className="px-st px-st--revealed" aria-label="Solution seen" />;
  return <span className="px-st" aria-label="Not started" />;
}

// ---- the problem list ------------------------------------------------------------------------------------------------

interface Row { key: string; title: string; level: string; status: string; where: string; number?: number; problem: number | null; start?: Record<string, unknown>; ready?: boolean }

function rowsFor(tab: string, data: DsaStatus, mine: DsaListItem[]): Row[] {
  if (tab === "mine") {
    return mine.map((p) => ({ key: `p${p.id}`, title: p.title, level: p.level, status: p.status, where: p.source || `${KIND_WORDS[p.kind] ?? "Problem"} · ${p.concept}`, problem: p.id }));
  }
  if (tab === "classics") {
    const byClassic = new Map(mine.filter((p) => p.classic).map((p) => [p.classic, p]));
    return data.stages.flatMap((s) => s.classics.map((c) => ({
      key: `c${c.number}`, title: c.title, level: c.level, status: byClassic.get(c.number)?.status ?? c.status ?? "", where: `${s.name} · ${c.idea}`,
      number: c.number, problem: byClassic.get(c.number)?.id ?? null, start: { action: "dsa_practice", number: c.number }, ready: Boolean(c.ready),
    })));
  }
  const sheet = data.sheets.find((s) => `sheet:${s.name}` === tab);
  return (sheet?.items ?? []).map((it) => ({
    key: `s${it.id}`, title: it.title, level: it.level || (mine.find((p) => p.id === it.problem)?.level ?? ""), status: it.status, where: it.section,
    number: it.number || undefined, problem: it.problem, start: { action: "dsa_sheet_item", id: it.id }, ready: Boolean(it.ready),
  }));
}

function ProblemList({ initial = null }: { initial?: string | null }) {
  const { app } = useApp();
  const status = useResource((s) => app.api.dsa(s), ["learning"]);
  const list = useResource((s) => app.api.dsaProblems(s), ["learning"]);
  const [tab, setTab] = useState<string | null>(initial === "reports-month" ? "reports" : initial);
  const [query, setQuery] = useState("");
  const [level, setLevel] = useState("");
  const [state, setState] = useState("");
  const [section, setSection] = useState("");
  const [writing, setWriting] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const data = status.data;
  const mine = list.data?.problems ?? [];
  const tabs = useMemo(() => data ? [
    { id: "teach", name: "Teach & Solve", count: "" },
    { id: "classics", name: "Interview classics", count: `${data.stages.reduce((n, s) => n + s.classics.filter((c) => c.status === "solved").length, 0)}/${data.stages.reduce((n, s) => n + s.classics.length, 0)}` },
    ...data.sheets.map((s) => ({ id: `sheet:${s.name}`, name: s.name, count: `${s.solved}/${s.total}` })),
    { id: "mine", name: "Your problems", count: String(mine.length) },
  ] : [], [data, mine.length]);
  const current = tab ?? "teach";
  const [busy, setBusy] = useState(false);
  const [focus, setFocus] = useState(false);  // a Teach & Solve lesson open: the header, tabs and progress cards step aside
  const [pickedDay, setPickedDay] = useState<string | null>(null);  // a heat-map day picked: what was done that day shows under it
  const saved = useMemo(() => new Set(data?.streak.lifelines?.covered ?? []), [data]);  // missed days a lifeline covered
  const change = async (payload: Record<string, unknown>) => {
    setBusy(true); setError(null);
    try {
      const out = await app.api.changeLearning(payload) as unknown as { problem?: DsaProblem };
      status.reload();
      if (out.problem) go(out.problem.id);
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  const all = useMemo(() => data ? rowsFor(current, data, mine) : [], [current, data, mine]);
  const sections = useMemo(() => [...new Set(all.map((r) => r.where).filter(Boolean))], [all]);
  const isSheet = current.startsWith("sheet:");
  const levelChoices = useMemo(() => {
    const own = [...new Set(all.map((r) => r.level).filter(Boolean))];
    const order = ["Basic", "Easy", "Core", "Medium", "Pro", "Hard"];
    return own.sort((a, b) => order.indexOf(a) - order.indexOf(b));
  }, [all]);
  const shown = all.filter((r) => (!query || r.title.toLowerCase().includes(query.toLowerCase()) || String(r.number ?? "") === query.trim())
    && (!level || r.level === level) && (!section || r.where === section)
    && (!state || (state === "todo" ? !r.status || r.status === "new" : state === "solved" ? r.status === "solved" : r.status === "open" || r.status === "revealed")));

  const start = useCallback(async (label: string, payload: Record<string, unknown>) => {
    setWriting(label); setError(null);
    try {
      const out = await app.api.changeLearning(payload) as unknown as { problem?: DsaProblem };
      if (out.problem) { noteProblem(payload, out.problem.id); go(out.problem.id); }
    } catch (e) { setError((e as Error).message); } finally { setWriting(null); }
  }, [app]);
  const open = (r: Row) => {
    saveQueue(shown.map((x) => ({ title: x.title, problem: x.problem, start: x.start })));
    if (r.problem) go(r.problem); else if (r.start) void start(r.title, r.start);
  };

  if (!data) return status.error ? <div className="px-list"><ErrorNote message={status.error} /></div> : <Loading what="your problems" />;
  const solved = data.xp.solved ?? { Easy: 0, Medium: 0, Hard: 0 };

  const earned = data.awards.filter((x) => x.earned);
  const roadmap = current === "roadmap";
  const reports = current === "reports";
  const resolves = current === "resolve";
  const journal = current === "mistakes";
  const week = current === "week";
  const queueUp = (items: { title: string; problem: number | null }[]) => saveQueue(items);

  return (
    <div className={`px-home ${focus ? "px-home--focus" : ""}`}>
      <div className="px-main">
      <header className="px-list__head">
        <div>
          <h1 className="page-title">DSA</h1>
          <p className="meta">Problems by difficulty and topic, your sheet, and a coach that only counts your own work.</p>
        </div>
        <div className="px-list__go">
          <div className="px-pick" role="group" aria-label="A new problem at a level">
            <Shuffle size={14} aria-hidden="true" /> <span className="px-pick__label">New problem</span>
            {LEVELS.map((l) => (
              <button key={l} type="button" className={`px-pick__btn px-level--${l.toLowerCase()}`} disabled={writing !== null}
                onClick={() => void start(`A new ${l} problem`, { action: "dsa_more", level: l })}>{l}</button>
            ))}
          </div>
        </div>
      </header>

      <div className="px-tabs">
        <div className="px-tabs__lists" role="tablist" aria-label="Problem lists">
          {tabs.map((t) => (
            <button key={t.id} type="button" role="tab" aria-selected={t.id === current} className={`px-tab ${t.id === current ? "is-on" : ""}`}
              onClick={() => { setTab(t.id); setSection(""); }}>{t.name}{t.count !== "" && t.count != null ? <span className="px-tab__n tabular">{t.count}</span> : null}</button>
          ))}
        </div>
        <div className="px-tools" role="tablist" aria-label="Your practice tools">
          {([
            ["week", week, Target, "Weekly plan", ""],
            ["resolve", resolves, CalendarClock, "Re-solve", data.due_resolves ? `${data.due_resolves} due` : ""],
            ["mistakes", journal, Bug, "Mistakes", ""],
            ["reports", reports, BarChart3, "Reports", ""],
            ["roadmap", roadmap, MapIcon, "Roadmap & settings", ""],
          ] as const).map(([id, on, Icon, label, due]) => (
            <button key={id} type="button" role="tab" aria-selected={on} aria-label={due ? `${label}, ${due}` : label} title={label}
              className={`px-tool ${on ? "is-on" : ""}`} onClick={() => setTab(id)}>
              <Icon size={15} aria-hidden="true" /><span className="px-tool__label">{label}</span>
              {due ? <span className="px-due tabular" aria-hidden="true">{data.due_resolves}</span> : null}
            </button>
          ))}
        </div>
        <a className="px-contest" href={href("practice", "speed")}><Zap size={14} aria-hidden="true" /> Speed drill</a>
        <a className="px-contest" href={href("practice", "contest")}><Swords size={14} aria-hidden="true" /> Contest</a>
      </div>
      {week ? <WeekPlan go={go} /> : resolves ? <ResolveList go={go} queue={queueUp} /> : journal ? <MistakeJournal go={go} queue={queueUp} /> : reports ? <DsaReports initial={initial === "reports-month" ? "month" : "week"} /> : roadmap ? <DsaRoadmap data={data} busy={busy} change={change} /> : current === "teach" ? <TeachSolve start={start} open={go} onFocus={setFocus} /> : <>

      <div className="px-filters">
        <label className="px-search"><Search size={14} aria-hidden="true" /><span className="sr-only">Search problems</span>
          <input value={query} placeholder="Search by name or number" onChange={(e) => setQuery(e.target.value)} /></label>
        <label><span className="sr-only">Difficulty</span><select value={level} onChange={(e) => setLevel(e.target.value)}>
          <option value="">Difficulty</option>{levelChoices.map((l) => <option key={l} value={l}>{l}</option>)}</select></label>
        <label><span className="sr-only">Status</span><select value={state} onChange={(e) => setState(e.target.value)}>
          <option value="">Status</option><option value="todo">Todo</option><option value="tried">Tried</option><option value="solved">Solved</option></select></label>
        {sections.length > 1 && sections.length < 80 && (
          <label><span className="sr-only">{isSheet ? "Section" : "Topic"}</span><select value={section} onChange={(e) => setSection(e.target.value)}>
            <option value="">{isSheet ? "Every section" : "Every topic"}</option>{sections.map((s) => <option key={s} value={s}>{s}</option>)}</select></label>
        )}
        <span className="meta tabular px-filters__n">{shown.length} problem{shown.length === 1 ? "" : "s"}</span>
      </div>

      {error && <ErrorNote message={error} />}
      {shown.length === 0 ? (
        <p className="px-empty">{current === "mine" ? "No problems yet: pick today's problem or one from a list." : "Nothing matches."}</p>
      ) : (
        <table className="px-table">
          <thead><tr><th scope="col" className="px-col-st">Status</th><th scope="col">Title</th><th scope="col" className="px-col-where">{isSheet ? "Section" : "Topic"}</th><th scope="col">Difficulty</th></tr></thead>
          <tbody>
            {shown.map((r, i) => (
              <tr key={r.key} className={i % 2 ? "is-odd" : ""}>
                <td className="px-col-st"><StatusIcon status={r.status} /></td>
                <td>
                  <button type="button" className="px-title" disabled={writing !== null} onClick={() => open(r)}>
                    {r.number ? <span className="px-num tabular">{r.number}.</span> : null}{r.title}
                  </button>
                  {!r.problem && r.ready && <Zap size={12} className="px-ready" aria-label="Ready: opens at once" />}
                </td>
                <td className="px-col-where meta">{r.where}</td>
                <td>{r.level ? <Level level={r.level} /> : <span className="meta">—</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      </>}
      </div>

      <aside className="px-side" aria-label="Your progress">
        <section className="px-card">
          <div className="px-card__head"><h2>Progress</h2><a className="link meta" href={href("profile")}>Profile</a></div>
          <div className="px-progress">
            <Ring solved={solved} />
            <div className="px-progress__levels">
              {LEVELS.map((l) => <div key={l} className="px-progress__row"><span className={`px-level px-level--${l.toLowerCase()}`}>{l}</span><b className="tabular">{solved[l]}</b></div>)}
            </div>
          </div>
          <div className="px-xp">
            <div className="px-xp__row"><span className="cp-level">Lv {data.xp.level}</span><span>{data.xp.title}</span><span className="meta tabular">{data.xp.points} XP</span></div>
            <div className="cp-xp__track"><span style={{ width: `${(data.xp.next ? Math.max(0, Math.min(1, (data.xp.points - data.xp.floor) / (data.xp.next - data.xp.floor))) : 1) * 100}%` }} /></div>
            {data.xp.next && <p className="meta tabular">{data.xp.next - data.xp.points} XP to level {data.xp.level + 1}</p>}
          </div>
        </section>

        <section className="px-card">
          <div className="px-card__head">
            <h2><Flame size={15} className={data.streak.current ? "px-hot" : ""} aria-hidden="true" /> {data.streak.current}-day streak</h2>
            <span className="meta tabular">best {data.streak.best}</span>
          </div>
          <p className={`meta ${data.streak.at_risk ? "px-risk" : ""}`}>{data.streak.done_today ? "Today is done. See you tomorrow." : data.streak.at_risk ? "Solve one today to keep it alive." : `Today: ${data.streak.today} of ${data.streak.goal}`}</p>
          {data.streak.recover && <StreakRescue recover={data.streak.recover} left={data.streak.lifelines?.left ?? 0} busy={busy}
            onRecover={() => change({ action: "dsa_recover_streak" })} />}
          {data.streak.lifelines && <Lifelines {...data.streak.lifelines} />}
          <div className="px-cal" role="group" aria-label={`Solves over the last ${data.heat.length} days: pick a day to see what you did`}>
            {data.heat.map((d) => <button type="button" key={d.day} title={`${d.day}: ${d.solved} solved${d.solved >= 5 ? " · on fire" : ""}${saved.has(d.day) ? " · covered by a lifeline" : ""}`} aria-label={`${dayName(d.day)}: ${d.solved} solved${saved.has(d.day) ? ", covered by a lifeline" : ""}`}
              aria-pressed={pickedDay === d.day} onClick={() => setPickedDay((v) => v === d.day ? null : d.day)}
              className={`cp-heat__day lvl-${Math.min(d.solved, 4)} ${d.solved >= 5 ? "is-fire" : ""} ${pickedDay === d.day ? "is-picked" : ""} ${saved.has(d.day) ? "is-saved" : ""}`}>{d.solved >= 5 ? <Flame size={10} aria-hidden="true" /> : saved.has(d.day) && <Heart size={9} aria-hidden="true" />}</button>)}
          </div>
          {pickedDay && <DayDetail day={pickedDay} onClose={() => setPickedDay(null)} />}
        </section>

        <section className="px-card">
          <div className="px-card__head"><h2>Today</h2>{data.today && <Level level={data.today.level} />}</div>
          {data.today ? (
            <>
              <p className="px-today__title">{data.today.status === "solved" && <Check size={15} className="px-st--solved" aria-label="Solved" />} {data.today.title}</p>
              <p className="meta">{data.today.concept}</p>
              <a className="btn btn--primary px-wide" href={href("practice", String(data.today.id))}>{data.today.status === "open" ? "Solve today's problem" : "Open it"}</a>
            </>
          ) : (
            <>
              <p className="meta">One problem a day, from where you are on the roadmap and what is due for review.</p>
              <button type="button" className="btn btn--primary px-wide" disabled={writing !== null} onClick={() => void start("Today's problem", { action: "dsa_today" })}>
                <Sparkles size={14} aria-hidden="true" /> Get today's problem</button>
            </>
          )}
        </section>

        <section className="px-card">
          <div className="px-card__head"><h2><Award size={15} aria-hidden="true" /> Achievements</h2><span className="meta tabular">{earned.length}/{data.awards.length}</span></div>
          {earned.length ? (
            <ul className="px-mini-badges">{earned.slice(-4).reverse().map((x) => <li key={x.key} title={x.what}><Award size={13} aria-hidden="true" /> {x.name}</li>)}</ul>
          ) : <p className="meta">Your first one is a solve away.</p>}
          <a className="link meta" href={href("profile")}>See all on your profile</a>
        </section>
      </aside>
      {writing && (
        <div className="px-writing" role="status" aria-live="polite">
          <div className="px-writing__card">
            <span className="px-spinner" aria-hidden="true" />
            <strong>{writing}</strong>
            <p className="meta">First time: XENIO's model is writing it and its tests are being run (usually under 30 seconds, up to a minute or two when the models are busy). After this it opens at once.</p>
          </div>
        </div>
      )}
    </div>
  );
}

// ---- the workspace ---------------------------------------------------------------------------------------------------

const CONSOLE_BIG = 40;  // the editor's share (%) at or under which the console counts as big

function useDrag(initial: number, min: number, max: number, axis: "x" | "y") {
  const [value, setValue] = useState(initial);
  const box = useRef<HTMLDivElement>(null);
  const onPointerDown = (e: ReactPointerEvent) => {
    e.preventDefault();
    const el = box.current;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    const move = (ev: PointerEvent) => {
      const share = axis === "x" ? (ev.clientX - rect.left) / rect.width : (ev.clientY - rect.top) / rect.height;
      setValue(Math.max(min, Math.min(max, share * 100)));
    };
    const up = () => { window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up); document.body.classList.remove("is-dragging"); };
    document.body.classList.add("is-dragging");
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  };
  return { value, set: setValue, box, onPointerDown };
}

function Description({ s }: { s: DsaSession }) {
  const p = s.problem;
  return (
    <div className="px-desc">
      <h1 className="px-desc__title">{p.title}</h1>
      <p className="px-desc__tags">
        <Level level={p.level} />
        <span className="px-tag">{p.concept}</span>
        {p.status === "solved" && <span className="px-tag px-tag--ok"><Check size={12} aria-hidden="true" /> Solved</span>}
        {p.status === "revealed" && <span className="px-tag">Solution seen · back for review</span>}
        {p.points > 0 && <span className="px-tag px-tag--xp">+{p.points} XP</span>}
        {p.status !== "solved" && p.worth !== undefined && (
          <span className="px-tag" title={p.seen ? "You saw the solution: solving it yourself still counts, for 30% of the XP" : "Hints cost 40% once; each fix costs 2 XP"}>
            Worth {p.worth} XP{p.seen ? " · solution seen" : ""}</span>
        )}
      </p>
      {p.source && (
        <p className="px-desc__source">
          {p.source.replace(/^From your sheet: /, "")} · in XENIO's own words
          {p.link ? <> · <a className="link" href={p.link} target="_blank" rel="noreferrer noopener">the original <ExternalLink size={11} aria-hidden="true" /></a></>
            : <span className="meta"> · the original's link opens when you finish</span>}
        </p>
      )}
      {p.style !== "function" && p.status === "open" && (
        <div className="px-upgrade" role="note">
          <p><b>Older format.</b> This problem reads stdin and prints its answer. Problems are LeetCode style now: you write only the method of
            {" "}<code>class Solution</code>, and the judge runs its full set of tests.</p>
          <button type="button" className="btn btn--secondary btn--small" disabled={s.busy !== null} onClick={() => void s.upgrade()}>
            <Sparkles size={13} aria-hidden="true" /> {s.busy === "upgrade" ? "Rewriting it… (up to a minute)" : "Rewrite it LeetCode style"}
          </button>
        </div>
      )}
      <RichText text={p.statement} className="px-desc__body" />
      {p.examples.map((ex, i) => (
        <div key={i} className="px-example">
          <p className="px-example__h">Example {i + 1}:</p>
          <div className="px-example__box">
            <p><b>Input:</b></p><pre>{ex.input}</pre>
            <p><b>Output:</b></p><pre>{ex.output}</pre>
            {ex.explain && <p><b>Explanation:</b> {ex.explain}</p>}
          </div>
        </div>
      ))}
      {(p.input_format || p.output_format) && (
        <div className="px-format">
          {p.input_format && <><p className="px-example__h">Input format</p><RichText text={p.input_format} /></>}
          {p.output_format && <><p className="px-example__h">Output format</p><RichText text={p.output_format} /></>}
        </div>
      )}
      {p.constraints.length > 0 && (
        <>
          <p className="px-example__h">Constraints:</p>
          <ul className="px-constraints">{p.constraints.map((c) => <li key={c}><code>{c}</code></li>)}</ul>
        </>
      )}
      {p.complexity && (
        <p className="px-expect"><Gauge size={14} aria-hidden="true" /> <span className="meta">Expected complexity</span>
          <span className="px-bigo">Time {p.complexity.time}</span><span className="px-bigo">Space {p.complexity.space}</span></p>
      )}
      <p className="meta px-desc__safe">
        {p.style === "function"
          ? <>The judge runs all {p.tests.length} testcases in one run ({p.time_limit ?? 10} s of CPU for all of them), stopping at the first wrong one. </>
          : <>It reads stdin and prints to stdout. </>}
        Your code runs on this Mac in a sandbox with no network and no access to your files.
      </p>
    </div>
  );
}

function Hints({ s }: { s: DsaSession }) {
  const p = s.problem;
  return (
    <div className="px-desc">
      <h2 className="px-pane-h"><Lightbulb size={16} aria-hidden="true" /> Hints</h2>
      {p.hints.length === 0 && <p className="meta">No hints used. Try for a while first: a hint lowers this problem's XP to 60%.</p>}
      <ol className="px-hints">{p.hints.map((h, i) => <li key={i}><span className="px-hints__n">{i + 1}</span><RichText text={h} /></li>)}</ol>
      {!s.over && p.hints_left > 0 && (
        <button type="button" className="btn btn--secondary" disabled={s.busy !== null} onClick={() => void s.hint()}>
          <Lightbulb size={14} aria-hidden="true" /> {s.busy === "hint" ? "Opening…" : `Show hint ${p.hints.length + 1} (${p.hints_left} left)`}
        </button>
      )}
      <button type="button" className="btn btn--quiet" disabled={!s.code.trim()} onClick={s.review}><MessageSquareCode size={14} aria-hidden="true" /> Ask XENIO to review my code (in Chat)</button>
    </div>
  );
}

function Solution({ s, walk }: { s: DsaSession; walk: () => void }) {
  const p = s.problem;
  if (!s.over || !p.approach) {
    return (
      <div className="px-desc px-locked">
        <Lock size={28} aria-hidden="true" />
        <h2 className="px-pane-h">The solution opens when you finish</h2>
        <p className="meta">Solve it, or look at it now: after seeing the solution you can still solve it yourself, and it counts, for 30% of the XP.</p>
        {!s.over && <button type="button" className="btn btn--quiet" disabled={s.busy !== null} onClick={() => s.setConfirming(true)}><Eye size={14} aria-hidden="true" /> Show the solution anyway</button>}
      </div>
    );
  }
  return (
    <div className="px-desc">
      <div className="px-walk">
        <p><Sparkles size={15} aria-hidden="true" /> <b>Learn it properly:</b> XENIO breaks the problem down step by step, compares it with your code, and answers your questions.</p>
        <button type="button" className="btn btn--primary btn--small" disabled={s.busy !== null} onClick={walk}>Walk me through it</button>
      </div>
      <h2 className="px-pane-h">Approach</h2>
      <RichText text={p.approach} />
      <SolutionCode s={s} />
    </div>
  );
}

/** The solution in the language you are writing: Python is the reference; another language is translated once and shown only after it passed
 *  every test of the problem, then kept. */
function SolutionCode({ s }: { s: DsaSession }) {
  const p = s.problem;
  const lang = s.functionStyle && s.language !== "python" ? s.language : "python";
  const code = lang === "python" ? p.solution : p.solutions?.[lang];
  const name = LANGUAGE_NAMES[lang] ?? lang;
  const asked = useRef("");
  useEffect(() => {
    const key = `${p.id}:${lang}`;
    if (!code && lang !== "python" && asked.current !== key && s.busy === null) { asked.current = key; void s.solutionIn(lang); }
  }, [p.id, lang, code, s]);
  if (!code) {
    return s.busy === "solution" ? (
      <Thinking label={`Writing it in ${name} and running it against all ${p.tests.length} tests`} />
    ) : (
      <>
        <p className="px-example__h">A correct solution · Python</p>
        <pre className="px-solution"><code>{highlight(p.solution, "python")}</code></pre>
        {lang !== "python" && <button type="button" className="btn btn--quiet btn--small" disabled={s.busy !== null} onClick={() => void s.solutionIn(lang)}>Show it in {name}</button>}
      </>
    );
  }
  return (
    <>
      <p className="px-example__h">A correct solution · {name}{lang !== "python" ? ` · passed all ${p.tests.length} tests` : ""}</p>
      <pre className="px-solution"><code>{highlight(code, lang)}</code></pre>
    </>
  );
}

const ASK_OPEN = ["I'm stuck: what should I notice first?", "Here's my idea: …", "Where does my code go wrong?", "Trace a small example with me", "Is my approach fast enough?"];
const ASK_OVER = ["Break it down step by step", "Why was my code wrong?", "Explain the solution line by line", "How do I spot this pattern next time?"];

/** Ask XENIO about this problem, as with an AI assistant. While it is open it coaches without giving the solution away (the first
 *  question counts as a hint); once it is solved or given up, it walks through everything. The conversation is kept with the problem. */
/** XENIO's answer, written out word by word when it has just arrived (one already there is shown whole). */
function AskReply({ text, turn, fresh }: { text: string; turn: string; fresh: boolean }) {
  return <RichText text={useReveal(text, turn, fresh)} />;
}


function Ask({ s }: { s: DsaSession }) {
  const p = s.problem;
  const [text, setText] = useState("");
  const end = useRef<HTMLDivElement>(null);
  const box = useRef<HTMLTextAreaElement>(null);
  const seen = useRef(s.chat.length);  // what was already there when the tab opened is shown whole; what arrives now is written out
  useEffect(() => { end.current?.scrollIntoView?.({ block: "end" }); }, [s.chat.length, s.busy]);
  const live = p.status === "open";
  const asks = p.asks;
  const out = asks ? asks.problem <= 0 || asks.today <= 0 : false;
  const send = (words: string) => { if (!words.trim() || s.busy !== null || out) return; void s.ask(words); setText(""); };
  return (
    <div className="px-desc px-ask">
      <header className="px-ask__head">
        <span className="px-ask__mark" aria-hidden="true"><Sparkles size={15} /></span>
        <div>
          <h2 className="px-pane-h">Ask XENIO</h2>
          <p className="meta">{live ? "Your teacher while you solve: it builds the logic with you, one step at a time, and never hands you the solution."
            : "It's over, so XENIO goes through everything in depth: the idea, a trace, the complexity, and your code against the solution."}</p>
        </div>
        <span className={`px-ask__mode ${live ? "" : "is-over"}`}>{live ? "Coach · no spoilers" : "Walkthrough"}</span>
      </header>
      {live && <p className="px-ask__rule meta">{p.hints.length || s.askedHint ? "This problem already counts as hinted." : "Your first question counts as a hint (XP ×0.6)."}</p>}
      <div className="px-ask__log" aria-live="polite">
        {s.chat.length === 0 && s.busy !== "ask" && (
          <div className="px-ask__empty">
            <p><b>Stuck? Think out loud with XENIO.</b></p>
            <p className="meta">Tell it your idea and it will say what works and what breaks it, trace an example with you, or point at the line where your code goes wrong.</p>
          </div>
        )}
        {s.chat.map((m, i) => (
          <div key={i} className={`px-msg px-msg--${m.role}`}>
            {m.role === "xenio" ? <><span className="px-msg__who"><Sparkles size={11} aria-hidden="true" /> XENIO</span>
              <AskReply text={m.text} turn={`dsa-${p.id}-${i}`} fresh={i >= seen.current} /></> : <p>{m.text}</p>}
          </div>
        ))}
        {s.canUndo && s.busy === null && (
          <div className="px-fixed"><span className="meta">XENIO's fix is in your code.</span>
            <button type="button" className="btn btn--quiet btn--small" onClick={s.undoFix}><Undo2 size={13} aria-hidden="true" /> Undo the fix</button></div>
        )}
        {(s.busy === "ask" || s.busy === "fix") && <div className="px-msg px-msg--xenio"><span className="px-msg__who"><Sparkles size={11} aria-hidden="true" /> XENIO</span>
          <Thinking label={s.busy === "fix" ? "Finding the small mistakes in your code and fixing them" : live ? "Thinking about your question and your code" : "Putting the walkthrough together"} /></div>}
        <div ref={end} />
      </div>
      <div className="px-ask__quick">
        <button type="button" className="px-chip px-chip--fix" disabled={s.busy !== null || out || !s.code.trim()} onClick={() => void s.fixCode()}>
          <WandSparkles size={12} aria-hidden="true" /> Fix small mistakes in my code{live ? " (−2 XP)" : ""}</button>
        {(live ? ASK_OPEN : ASK_OVER).map((q) => <button key={q} type="button" className="px-chip" disabled={s.busy !== null || out} onClick={() => {
          if (q.endsWith("…")) { setText(q.slice(0, -1)); box.current?.focus(); } else send(q);  // a chip that starts a sentence: you finish it
        }}>{q}</button>)}
      </div>
      <form className="px-ask__form" onSubmit={(e) => { e.preventDefault(); send(text); }}>
        <label className="sr-only" htmlFor={`px-ask-${p.id}`}>Your question</label>
        <textarea ref={box} id={`px-ask-${p.id}`} rows={2} value={text} disabled={out}
          placeholder={out ? (asks && asks.today <= 0 ? "That's today's questions: back tomorrow." : live ? "No questions left on this one: try your idea, or show the solution." : "No questions left on this one.")
            : live ? "Share your idea or ask about your code… (Enter to send)" : "Ask anything about it… (Enter to send)"}
          onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(text); } }} />
        <button type="submit" className="btn btn--primary btn--small" disabled={s.busy !== null || !text.trim() || out}><Send size={13} aria-hidden="true" /> Ask</button>
        {asks && <span className="px-ask__left meta tabular">{asks.problem} of {asks.problem_limit} questions left on this problem{asks.today < asks.problem ? ` · ${asks.today} today` : ""}</span>}
      </form>
    </div>
  );
}

/** Your complexity against the expected one (ranked, not compared as text: O(n log n) is slower than O(n)). Slower than expected comes
 *  back as a re-solve tomorrow, to be written at the expected complexity. */
function ComplexityVerdict({ a }: { a: DsaComplexity }) {
  if (!a.expected) return null;
  const norm = (x: string) => x.replace(/\s+/g, "").toLowerCase();
  const v = a.verdict ?? (norm(a.time) === norm(a.expected.time) ? "same" : "unknown");  // an older XENIO sent no verdict
  if (v === "slower") {
    return (
      <span className="px-cx is-slow"><TriangleAlert size={12} aria-hidden="true" /> Accepted, but slower than the expected Time {a.expected.time}
        {a.optimise_due ? <>: it comes back as a re-solve tomorrow, to write it in {a.expected.time}</> : null}</span>
    );
  }
  if (v === "faster") return <span className="px-cx is-ok"><Check size={12} aria-hidden="true" /> Faster than the expected Time {a.expected.time}</span>;
  if (v === "same") {
    return <span className="px-cx is-ok"><Check size={12} aria-hidden="true" /> Matches the expected Time {a.expected.time}
      {a.space_verdict === "slower" ? ` (space ${a.space} is more than the expected ${a.expected.space})` : ""}</span>;
  }
  return <span className="px-cx">Expected Time {a.expected.time} · Space {a.expected.space}</span>;
}

const VERDICT_WORDS = { accepted: "Accepted", wrong: "Wrong Answer", time: "Time Limit Exceeded", error: "Runtime Error", compile: "Compile Error" } as const;

/** The LeetCode-style console: editable testcases (one value per parameter), Run beside the expected answers, and the judge's verdict. */
/** the console's own size (2026-12-11: "its so small"): taller, or back, without dragging the divider */
interface Size { big: boolean; toggle: () => void }
function ConsoleSize({ size }: { size: Size }) {
  return (
    <button type="button" className="px-icon px-console__size" onClick={size.toggle} aria-label={size.big ? "Make the console smaller" : "Make the console bigger"}
      title={size.big ? "Smaller console" : "Bigger console"} aria-pressed={size.big}>
      {size.big ? <Minimize2 size={14} aria-hidden="true" /> : <Maximize2 size={14} aria-hidden="true" />}
    </button>
  );
}

function FnConsole({ s, tab, setTab, size }: { s: DsaSession; tab: "case" | "result"; setTab: (t: "case" | "result") => void; size?: Size }) {
  const p = s.problem;
  const params = p.signature?.params ?? [];
  const [at, setAt] = useState(0);
  const [shown, setShown] = useState(0);
  const cases = s.cases;
  const judged = s.judged;
  const checked = s.checked;
  useEffect(() => { if (judged) setShown(Math.max(0, judged.cases.findIndex((c) => !c.passed))); }, [judged]);
  const edit = (i: number, j: number, v: string) => s.setCases((cs) => cs.map((c, k) => (k === i ? c.map((x, m) => (m === j ? v : x)) : c)));
  const add = () => { s.setCases((cs) => [...cs, [...(cs[at] ?? params.map(() => ""))]]); setAt(cases.length); };
  const remove = (i: number) => { s.setCases((cs) => cs.filter((_, k) => k !== i)); setAt((a) => Math.max(0, Math.min(a, cases.length - 2))); };
  const index = checked ? checked.results.findIndex((r) => !r.passed && !r.skipped) : -1;
  const failing = index >= 0 ? checked!.results[index]! : null;
  const word = checked ? VERDICT_WORDS[checked.verdict ?? (checked.all_passed ? "accepted" : "wrong")] : "";
  const runWord = judged ? (judged.phase === "compile" ? "Compile Error" : judged.all_passed ? "Accepted" : judged.cases.some((c) => c.timed_out) ? "Time Limit Exceeded"
    : judged.cases.some((c) => c.error) ? "Runtime Error" : "Wrong Answer") : "";
  const one = judged?.cases[shown];
  return (
    <div className="px-console">
      <div className="px-console__tabs" role="tablist" aria-label="Console">
        <button type="button" role="tab" aria-selected={tab === "case"} className={tab === "case" ? "is-on" : ""} onClick={() => setTab("case")}><ListChecks size={14} aria-hidden="true" /> Testcase</button>
        <button type="button" role="tab" aria-selected={tab === "result"} className={tab === "result" ? "is-on" : ""} onClick={() => setTab("result")}><Play size={13} aria-hidden="true" /> Test result</button>
        {size && <ConsoleSize size={size} />}
      </div>
      <div className="px-console__body">
        {tab === "case" ? (
          <>
            <div className="px-cases">
              {cases.map((_, i) => (
                <span key={i} className={`px-case ${at === i ? "is-on" : ""}`}>
                  <button type="button" onClick={() => setAt(i)}>Case {i + 1}</button>
                  {cases.length > 1 && <button type="button" className="px-case__x" aria-label={`Remove case ${i + 1}`} onClick={() => remove(i)}><X size={11} aria-hidden="true" /></button>}
                </span>
              ))}
              {cases.length < 8 && <button type="button" className="px-case px-case--add" onClick={add} aria-label="Add a testcase" title="Add a testcase (a copy of this one, to edit)">+</button>}
              <button type="button" className="px-case px-case--reset" onClick={() => { s.setCases(exampleCases(p)); setAt(0); }} title="Back to the examples">Reset</button>
            </div>
            {cases[at] && params.map((prm, j) => (
              <label key={prm.name} className="px-field"><span>{prm.name} =</span>
                <textarea className="px-arg" aria-label={`${prm.name} for case ${at + 1}`} spellCheck={false} value={cases[at]![j] ?? ""}
                  rows={Math.min(6, Math.max(1, Math.ceil((cases[at]![j] ?? "").length / 90)))} onChange={(e) => edit(at, j, e.target.value)} /></label>
            ))}
            {cases.length === 0 && <p className="meta">No testcases: press + to add one.</p>}
          </>
        ) : s.busy === "run" || s.busy === "submit" ? (
          <p className="px-pending"><span className="px-spinner" aria-hidden="true" /> {s.busy === "run" ? `Running ${cases.length} case${cases.length === 1 ? "" : "s"}…` : `Judging against ${p.tests.length} testcases…`}</p>
        ) : checked ? (
          <div role="status">
            <p className={`px-verdict ${checked.all_passed ? (checked.counted ? "is-ok" : "is-warn") : "is-no"}`}>
              {checked.all_passed && !checked.counted ? "Accepted · not counted" : word}
              <span className="meta tabular">{checked.passed} / {checked.total} testcases passed</span>
            </p>
            <div className="px-passbar" role="progressbar" aria-label="Testcases passed" aria-valuemin={0} aria-valuemax={checked.total} aria-valuenow={checked.passed}>
              <span className={checked.all_passed ? "is-ok" : ""} style={{ width: `${checked.total ? (100 * checked.passed) / checked.total : 0}%` }} />
            </div>
            {checked.all_passed && checked.ms !== undefined && (
              <div className="px-stats">
                <div className="px-stat"><span className="meta"><Clock size={13} aria-hidden="true" /> Runtime</span><b className="tabular">{checked.ms} ms</b>
                  <span className="meta">all {checked.total} testcases, {checked.time_limit ?? 10} s limit</span></div>
                <div className="px-stat"><span className="meta"><Gauge size={13} aria-hidden="true" /> Complexity</span>
                  {s.analysis ? <><b className="tabular">Time {s.analysis.time} · Space {s.analysis.space}</b><ComplexityVerdict a={s.analysis} /></>
                    : s.busy === "complexity" || s.analyzing ? <Thinking label="Working out your code's time and space complexity" />
                    : <button type="button" className="btn btn--quiet btn--small" disabled={s.busy !== null} onClick={() => void s.analyze()}>Analyze complexity</button>}
                </div>
              </div>
            )}
            {s.analysis?.why && checked.all_passed && <p className="meta px-why">{s.analysis.why}</p>}
            {checked.solved_now && <p className="px-gain"><Sparkles size={14} aria-hidden="true" /> +{checked.points} XP · <Flame size={14} aria-hidden="true" /> {checked.streak.current}-day streak</p>}
            {checked.all_passed && !checked.counted && <p className="px-note px-note--warn"><Lock size={13} aria-hidden="true" /> It doesn't count: {checked.why}. Write it yourself here and submit again to earn it.</p>}
            {checked.awards?.length > 0 && <p className="px-awards">{checked.awards.map((a) => <span key={a.key} className="px-award"><Award size={13} aria-hidden="true" /> New achievement: {a.name}</span>)}</p>}
            {checked.compile_error && <pre className="px-err">{checked.compile_error}</pre>}
            {failing && (
              <div className="px-fail">
                <p className="px-fail__name">Testcase {index + 1} of {checked.total}{failing.secret ? " · a secret test: what it checks is never shown" : ` · ${failing.name}`}</p>
                {!failing.secret && <div className="px-field"><span>{failing.timed_out || failing.error ? "Last executed input" : "Input"}</span><pre>{failing.stdin}</pre></div>}
                {failing.stdout && <div className="px-field"><span>Stdout</span><pre>{failing.stdout}</pre></div>}
                {failing.timed_out ? <p className="px-note">The time limit ran out on this testcase: the approach is too slow for the biggest inputs. Check its complexity against the constraints.</p>
                  : failing.error ? <div className="px-field"><span>Error</span><pre className="px-err">{failing.error}</pre></div>
                  : <div className="px-field"><span>Output</span><pre>{failing.got || "(nothing)"}</pre></div>}
                {!failing.secret && !failing.timed_out && !failing.error && <div className="px-field"><span>Expected</span><pre>{failing.expected}</pre></div>}
              </div>
            )}
            <Explain s={s} />
          </div>
        ) : judged ? (
          <div role="status">
            <p className={`px-verdict ${judged.all_passed ? "is-ok" : "is-no"}`}>{runWord}{judged.phase === "run" && <span className="meta tabular">Ran in {judged.ms} ms</span>}</p>
            {judged.phase === "compile" ? <pre className="px-err">{judged.error}</pre> : (
              <>
                <div className="px-cases">
                  {judged.cases.map((c, i) => (
                    <button key={i} type="button" className={`px-case ${shown === i ? "is-on" : ""} ${c.passed ? "is-pass" : "is-fail"}`} onClick={() => setShown(i)}>
                      {c.passed ? <Check size={11} aria-label="Passed" /> : <X size={11} aria-label="Failed" />} Case {i + 1}
                    </button>
                  ))}
                </div>
                {one && (
                  <>
                    <div className="px-field"><span>Input</span><pre>{one.input.join("\n")}</pre></div>
                    {one.stdout && <div className="px-field"><span>Stdout</span><pre>{one.stdout}</pre></div>}
                    {one.timed_out ? <p className="px-note">It ran out of time on this case.</p> : one.error ? <div className="px-field"><span>Error</span><pre className="px-err">{one.error}</pre></div>
                      : one.ran ? <div className="px-field"><span>Output</span><pre>{one.output || "(nothing)"}</pre></div> : <p className="meta">Not run: an earlier case stopped the program.</p>}
                    <div className="px-field"><span>Expected</span><pre>{one.expected || "XENIO's solution could not answer this input: check it obeys the constraints."}</pre></div>
                  </>
                )}
              </>
            )}
          </div>
        ) : (
          <p className="meta px-pending">Run your code on these testcases (⌘↵), or submit it to the judge (⌘⇧↵).</p>
        )}
      </div>
    </div>
  );
}

function Explain({ s }: { s: DsaSession }) {
  const p = s.problem;
  if (p.status !== "solved") return null;
  return (
    <>
      {p.explained !== 1 && p.explain_left > 0 && (
        <ExplainBack id={`px-why-${p.id}`} busy={s.busy !== null} onText={s.setExplanation} onSubmit={s.explain} onPasteBlocked={() => s.setPasteNote(true)} pasteMax={PASTE_MAX} />
      )}
      {(s.explained || p.feedback) && (
        <p className={`px-feedback ${p.explained === 1 ? "is-ok" : ""}`} role="status">
          {p.explained === 1 ? <Check size={14} aria-hidden="true" /> : <Brain size={14} aria-hidden="true" />} {s.explained?.feedback || p.feedback}
          {s.explained?.awards.map((a) => <span key={a.key} className="px-award"><Award size={13} aria-hidden="true" /> {a.name}</span>)}
        </p>
      )}
    </>
  );
}

function Console({ s, tab, setTab, size }: { s: DsaSession; tab: "case" | "result"; setTab: (t: "case" | "result") => void; size?: Size }) {
  if (s.functionStyle) return <FnConsole s={s} tab={tab} setTab={setTab} size={size} />;
  const p = s.problem;
  const examples = p.examples;
  const which = examples.findIndex((ex) => ex.input === s.input);
  const expected = which >= 0 ? examples[which]!.output.trim() : null;
  const got = s.run?.stdout.trim() ?? "";
  const checked = s.checked;
  const failing = checked?.results.find((r) => !r.passed);
  return (
    <div className="px-console">
      <div className="px-console__tabs" role="tablist" aria-label="Console">
        <button type="button" role="tab" aria-selected={tab === "case"} className={tab === "case" ? "is-on" : ""} onClick={() => setTab("case")}><ListChecks size={14} aria-hidden="true" /> Testcase</button>
        <button type="button" role="tab" aria-selected={tab === "result"} className={tab === "result" ? "is-on" : ""} onClick={() => setTab("result")}><Play size={13} aria-hidden="true" /> Test result</button>
        {size && <ConsoleSize size={size} />}
      </div>
      <div className="px-console__body">
        {tab === "case" ? (
          <>
            <div className="px-cases">
              {examples.map((ex, i) => (
                <button key={i} type="button" className={`px-case ${which === i ? "is-on" : ""}`} onClick={() => s.setInput(ex.input)}>Case {i + 1}</button>
              ))}
              <button type="button" className={`px-case ${which < 0 ? "is-on" : ""}`} onClick={() => { if (which >= 0) s.setInput(""); }}>Custom</button>
            </div>
            <label className="px-field"><span>Input (stdin)</span>
              <textarea aria-label="Input for the program" value={s.input} spellCheck={false} rows={Math.max(3, Math.min(10, s.input.split("\n").length + 1))}
                onChange={(e) => s.setInput(e.target.value)} /></label>
            {expected !== null && <div className="px-field"><span>Expected output</span><pre>{expected}</pre></div>}
          </>
        ) : s.busy === "run" || s.busy === "submit" ? (
          <p className="px-pending"><span className="px-spinner" aria-hidden="true" /> {s.busy === "run" ? "Running your code…" : `Judging against all ${p.tests.length} tests…`}</p>
        ) : checked ? (
          <div role="status">
            <p className={`px-verdict ${checked.all_passed ? (checked.counted ? "is-ok" : "is-warn") : "is-no"}`}>
              {checked.all_passed ? (checked.counted ? "Accepted" : "Accepted · not counted") : failing?.timed_out ? "Time Limit Exceeded" : failing?.error ? "Runtime Error" : "Wrong Answer"}
              <span className="meta tabular">{checked.passed} / {checked.total} testcases passed</span>
            </p>
            {checked.solved_now && <p className="px-gain"><Sparkles size={14} aria-hidden="true" /> +{checked.points} XP · <Flame size={14} aria-hidden="true" /> {checked.streak.current}-day streak</p>}
            {checked.all_passed && !checked.counted && <p className="px-note px-note--warn"><Lock size={13} aria-hidden="true" /> It doesn't count: {checked.why}. Write it yourself here and submit again to earn it.</p>}
            {checked.awards?.length > 0 && <p className="px-awards">{checked.awards.map((a) => <span key={a.key} className="px-award"><Award size={13} aria-hidden="true" /> New achievement: {a.name}</span>)}</p>}
            {failing && (
              <div className="px-fail">
                <p className="px-fail__name">{failing.secret ? "A secret test (what it checks is never shown)" : failing.name}</p>
                {!failing.secret && <div className="px-field"><span>Input</span><pre>{failing.stdin.trim()}</pre></div>}
                {failing.timed_out ? <p className="px-note">It ran for too long: look for a faster approach.</p> : failing.error
                  ? <div className="px-field"><span>Error</span><pre className="px-err">{failing.error}</pre></div>
                  : <div className="px-field"><span>Output</span><pre>{failing.got || "(nothing)"}</pre></div>}
                {!failing.secret && <div className="px-field"><span>Expected</span><pre>{failing.expected}</pre></div>}
              </div>
            )}
            <ul className="px-tests">
              {checked.results.map((r, i) => (
                <li key={i} className={r.passed ? "is-ok" : "is-no"} title={r.secret ? "Secret test" : r.name}>{r.passed ? <Check size={12} aria-label="Passed" /> : <X size={12} aria-label="Failed" />}<span>{r.secret ? "secret" : r.name}</span></li>
              ))}
            </ul>
            <Explain s={s} />
          </div>
        ) : s.run ? (
          <div role="status">
            <p className={`px-verdict ${s.run.timed_out || s.run.phase === "compile" || s.run.exit !== 0 ? "is-no" : expected !== null ? (got === expected ? "is-ok" : "is-no") : ""}`}>
              {s.run.timed_out ? "Time Limit Exceeded" : s.run.phase === "compile" ? "Compile Error" : s.run.exit !== 0 ? "Runtime Error"
                : expected !== null ? (got === expected ? "Matches the expected output" : "Wrong Answer") : "Finished"}
              <span className="meta tabular">{s.run.ms} ms</span>
            </p>
            <div className="px-field"><span>Input</span><pre>{s.input.trim() || "(empty)"}</pre></div>
            <div className="px-field"><span>Your output</span><pre>{s.run.stdout || "(nothing printed)"}</pre></div>
            {expected !== null && <div className="px-field"><span>Expected</span><pre>{expected}</pre></div>}
            {s.run.stderr && <div className="px-field"><span>{s.run.phase === "compile" ? "Compiler" : "stderr"}</span><pre className="px-err">{s.run.stderr}</pre></div>}
          </div>
        ) : (
          <p className="meta px-pending">Run your code on a testcase (⌘↵), or submit it to the judge (⌘⇧↵).</p>
        )}
      </div>
    </div>
  );
}

function clock(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60;
  return `${h ? `${h}:` : ""}${String(m).padStart(h ? 2 : 1, "0")}:${String(sec).padStart(2, "0")}`;
}

function Submissions({ s }: { s: DsaSession }) {
  const { app } = useApp();
  const list = s.problem.submissions ?? [];
  const words = VERDICT_WORDS;
  const [rounds, setRounds] = useState<{ id: number; started: string; hire: string; level: string; outcome: string }[]>([]);
  useEffect(() => {  // the interview rounds with the interviewer, each with its replay (2026-12-12)
    let live = true;
    (app.api.changeLearning({ action: "dsa_interviewer", id: s.problem.id, op: "rounds" }) as unknown as Promise<{ rounds: typeof rounds }>)
      .then((r) => { if (live) setRounds(r.rounds ?? []); }, () => undefined);
    return () => { live = false; };
  }, [app, s.problem.id]);
  return (
    <div className="px-desc">
      {rounds.length > 0 && (
        <section className="px-rounds" aria-label="Interview rounds">
          <h2 className="px-pane-h"><Briefcase size={16} aria-hidden="true" /> Interview rounds</h2>
          <ul>{rounds.map((r) => (
            <li key={r.id}><a href={href("practice", `replay-${s.problem.id}-${r.id}`)}>Watch the replay</a>
              <span className="meta"> · {new Date(r.started).toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}
                {r.outcome ? ` · ${r.outcome}` : ""}{r.hire ? ` · ${r.hire}` : ""}</span></li>
          ))}</ul>
        </section>
      )}
      <h2 className="px-pane-h"><History size={16} aria-hidden="true" /> Submissions</h2>
      {list.length === 0 ? <p className="meta">Nothing submitted yet. Every submission is kept here, with its verdict.</p> : (
        <table className="px-subs">
          <thead><tr><th scope="col">Verdict</th><th scope="col">Tests</th><th scope="col">Language</th><th scope="col">When</th></tr></thead>
          <tbody>
            {list.map((x, i) => (
              <tr key={i}>
                <td className={x.verdict === "accepted" ? "is-ok" : "is-no"}>{words[x.verdict] ?? x.verdict}{x.mode === "interview" ? <span className="meta"> · interview</span> : null}{x.verdict === "accepted" && !x.counted ? <span className="meta"> · not counted</span> : null}</td>
                <td className="tabular">{x.passed}/{x.total}</td>
                <td>{x.language}</td>
                <td className="meta tabular">{new Date(x.at).toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

const TIMERS = [0, 15, 20, 30, 45, 60];
/** how the judge builds and runs each language (app/teacher/judge.py) */
const JUDGE_LINE: Record<string, string> = { python: "Python 3 · class Solution", cpp: "C++17 · clang -O2 · AddressSanitizer", javascript: "Node.js · function" };

function Workspace({ first, contest = false }: { first: DsaProblem; contest?: boolean }) {
  const { app } = useApp();
  const s = useDsaSession(first);
  const [left, setLeft] = useState<"desc" | "hints" | "solution" | "subs" | "ask" | "steps">("desc");
  const [tab, setTab] = useState<"case" | "result">("case");
  const cols = useDrag(44, 26, 70, "x");
  const rows = useDrag(64, 30, 85, "y");
  const root = useRef<HTMLDivElement>(null);
  const p = s.problem;
  const open = p.status === "open";
  // the timer: always counting time on screen; optionally a countdown you choose
  const [timer, setTimer] = useState(0);          // minutes of the countdown, 0 = off
  const [timerFrom, setTimerFrom] = useState(0);  // the elapsed second it was started at
  const [showClock, setShowClock] = useState(true);
  // STRICT interview mode (2026-12-11: "disable everything, no going anywhere ... make sure it gets terminated if we back"). Only the
  // question, the editor, Run and Submit, over the whole window and in full screen. Leaving full screen, this window or this page (another
  // tab or app, Back, a reload, a link) ends the round at once, unjudged. XENIO keeps the round and refuses hints, the solution, Ask,
  // fixes and the visualizer while it runs, so nothing can be reached another way either.
  const [interview, setInterview] = useState(false);
  const live = useRef(false);  // the round is on (a ref: the listeners and the unmount see it at once)
  const [asking, setAsking] = useState(first.kind === "test" && first.status === "open" && !first.interview);
  const [ivBase, setIvBase] = useState<{ elapsed: number; at: number } | null>(null);
  const [ivResult, setIvResult] = useState<DsaInterviewResult | null>(null);
  const [ended, setEnded] = useState<{ why: string; seconds: number } | null>(null);
  const [ending, setEnding] = useState(false);
  const [withMock, setWithMock] = useState(false);  // the rules dialog's choice: a talking mock interviewer
  const [mockRound, setMockRound] = useState(false);  // this round has one (its scorecard shows when it ends)
  const [judgedAt, setJudgedAt] = useState(0);
  const [now, setNow] = useState(() => Date.now());
  const quiet = useRef(0);  // until then, full screen coming or going is XENIO's own doing or macOS animating it: not leaving
  const [full, setFull] = useState(false);
  const [moving, setMoving] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  // a re-solve: written again from a blank editor, nothing of the old solve in sight
  const resolving = Boolean(p.resolve?.active);
  const locked = interview || contest;  // a contest locks it the same way (its page runs the clock and the rules)
  const guarded = locked || resolving;
  const [givingUp, setGivingUp] = useState(false);
  const [rsNote, setRsNote] = useState<string | null>(null);
  const limit = p.interview?.limit ?? (p.interview_minutes ?? 35) * 60;
  const ivLeft = interview && ivBase ? limit - (ivBase.elapsed + Math.floor((now - ivBase.at) / 1000)) : null;
  const countdown = timer ? timer * 60 - (s.elapsed - timerFrom) : null;
  const pane = locked ? "desc" : guarded && (left === "hints" || left === "solution" || left === "ask") ? "desc" : left;

  useEffect(() => { if (s.busy === "run" || s.busy === "submit") setTab("result"); }, [s.busy]);
  useEffect(() => { if (s.checked) setJudgedAt((n) => n + 1); }, [s.checked]);
  // a verdict (runtime, complexity, XP, explain it back) needs room: the console grows to it once; the button or the divider puts it back
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { if (s.checked) rows.set((v) => Math.min(v, 34)); }, [s.checked]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Enter" && (e.metaKey || e.ctrlKey) && !(e.target instanceof HTMLTextAreaElement && e.target.getAttribute("aria-label") === "Your code")) {
        e.preventDefault();
        void (e.shiftKey ? doSubmit() : s.execute());
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });
  useEffect(() => {
    if (!interview) return;
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, [interview]);

  const leaveFull = () => {
    if (document.fullscreenElement) { quiet.current = Date.now() + 2500; void document.exitFullscreen().catch(() => undefined); }
    setFull(false);
  };
  const session = useRef(s);
  session.current = s;  // the latest session, without making terminate (and the listeners below) new on every render
  /** the round is over, unjudged: told to XENIO first, then said on screen. Once only. */
  const terminate = useCallback((reason: "window" | "fullscreen" | "page" | "ended", wait = true) => {
    if (!live.current) return;
    live.current = false;
    const call = app.api.changeLearning({ action: "dsa_interview", id: p.id, op: "terminate", reason }) as unknown as Promise<{ problem: DsaProblem }>;
    if (!wait) {  // the page is going away: the next one this problem opens says why
      try { sessionStorage.setItem("xenio-iv-left", String(p.id)); } catch { /* storage off: XENIO still has the record */ }
      void call.catch(() => undefined);
      return;
    }
    setInterview(false); setIvBase(null);
    if (document.fullscreenElement) { quiet.current = Date.now() + 2500; void document.exitFullscreen().catch(() => undefined); }
    setFull(false);
    const words = { window: "you left the interview window", fullscreen: "you left full screen", page: "you left the interview page", ended: "you ended the interview" };
    setEnded({ why: words[reason], seconds: 0 });
    call.then((out) => { session.current.adopt(out.problem); if (out.problem.interview_ended) setEnded({ why: out.problem.interview_ended.why, seconds: out.problem.interview_ended.seconds }); })
      .catch((e: Error) => setError(e.message));
  }, [app, p.id]);
  // a round still on when this page opened was left: a reload, Back, or another page in between. It ends here.
  useEffect(() => {
    let left: string | null = null;
    try { left = sessionStorage.getItem("xenio-iv-left"); sessionStorage.removeItem("xenio-iv-left"); } catch { /* storage off */ }
    if (first.interview) { live.current = true; terminate("page"); return; }
    // ended as the last page went away (a reload, Back, a link): said here, once
    if (left === String(first.id) && first.interview_ended) setEnded({ why: first.interview_ended.why, seconds: first.interview_ended.seconds });
  }, []);  // eslint-disable-line react-hooks/exhaustive-deps -- once, for the round this page found
  // and leaving this page now (a link, Back, closing it) ends it too
  useEffect(() => () => terminate("page", false), [terminate]);
  useEffect(() => {
    if (!interview) return;
    const warn = (e: BeforeUnloadEvent) => { e.preventDefault(); e.returnValue = ""; };  // a reload or close asks first: it ends the round
    const gone = () => terminate("page", false);  // the page really is going (fires before it is hidden, so it is not "the window")
    window.addEventListener("beforeunload", warn);
    window.addEventListener("pagehide", gone);
    return () => { window.removeEventListener("beforeunload", warn); window.removeEventListener("pagehide", gone); };
  }, [interview, terminate]);
  useEffect(() => {
    const onFull = () => {
      const on = document.fullscreenElement === root.current;
      setFull(on || live.current);
      const ours = Date.now() < quiet.current;
      quiet.current = Date.now() + 2500;  // the blur and focus macOS fires while it animates full screen are not leaving
      if (!on && live.current && !ours) terminate("fullscreen");
    };
    document.addEventListener("fullscreenchange", onFull);
    return () => document.removeEventListener("fullscreenchange", onFull);
  }, [terminate]);
  useEffect(() => {
    if (!interview) return;
    // another tab (the page hidden) ends it at once; another app in front (a blur, the page still showing) when it lasts 1.5 s
    let timer: ReturnType<typeof setTimeout> | undefined;
    const onVisible = () => { if (document.visibilityState === "hidden" && Date.now() >= quiet.current) terminate("window"); };
    const onBlur = () => { clearTimeout(timer); timer = setTimeout(() => { if (!document.hasFocus() && Date.now() >= quiet.current) terminate("window"); }, 1500); };
    const onFocus = () => clearTimeout(timer);
    document.addEventListener("visibilitychange", onVisible);
    window.addEventListener("blur", onBlur);
    window.addEventListener("focus", onFocus);
    return () => { clearTimeout(timer); document.removeEventListener("visibilitychange", onVisible); window.removeEventListener("blur", onBlur); window.removeEventListener("focus", onFocus); };
  }, [interview, terminate]);

  useEffect(() => {
    if (!interview) return;
    // no way out but Submit or End interview (2026-12-11: "make sure escape isnt possible"):
    // - Escape, Back and reload keys do nothing on this page;
    // - in full screen, Chrome's Keyboard Lock keeps Escape too (where a browser has no Keyboard Lock, leaving full screen ends the round);
    // - the Back button stays here: a guard entry in the history is put back each time it is used.
    const keys = (e: KeyboardEvent) => {
      const mod = e.metaKey || e.ctrlKey;
      if (e.key === "Escape" || (mod && ["[", "]", "r", "R", "l", "L"].includes(e.key)) || (e.altKey && (e.key === "ArrowLeft" || e.key === "ArrowRight")) || e.key === "F5" || e.key === "BrowserBack") {
        e.preventDefault(); e.stopPropagation();
      }
    };
    window.addEventListener("keydown", keys, true);
    const lock = (navigator as Navigator & { keyboard?: { lock?: (k?: string[]) => Promise<void>; unlock?: () => void } }).keyboard;
    void lock?.lock?.(["Escape"]).catch(() => undefined);
    history.pushState({ xenioInterview: true }, "", window.location.href);
    const stay = () => history.pushState({ xenioInterview: true }, "", window.location.href);
    window.addEventListener("popstate", stay);
    return () => { window.removeEventListener("keydown", keys, true); window.removeEventListener("popstate", stay); lock?.unlock?.(); };
  }, [interview]);

  /** full screen if this page may have it, else the workspace fills the window (an app's web view often has no Fullscreen API) */
  const enterFull = () => {
    const el = root.current;
    if (el && typeof el.requestFullscreen === "function" && document.fullscreenEnabled !== false) {
      quiet.current = Date.now() + 2500;  // only real full screen animates (and blurs the window while it does)
      el.requestFullscreen().catch(() => setFull(true));
    } else setFull(true);
  };
  const toggleFull = () => { if (document.fullscreenElement || full) leaveFull(); else enterFull(); };
  const startInterview = async () => {
    setAsking(false); setLeft("desc"); setIvResult(null); setEnded(null); setError(null);
    if (withMock) void unlockAudio();  // inside the click: the interviewer's voice may play later
    // REAL full screen first, or no round (2026-12-11: "make sure im in full screen mode only"): asked for at once, while the click
    // still counts as the learner's own; the window merely filled is not full screen
    const el = root.current;
    if (!document.fullscreenElement) {
      quiet.current = Date.now() + 2500;  // full screen animating in (and blurring the window while it does) is not leaving
      const ok = el && typeof el.requestFullscreen === "function" && document.fullscreenEnabled !== false
        ? await el.requestFullscreen().then(() => true, () => false) : false;
      if (!ok || !document.fullscreenElement) {
        setFull(false);
        setError("An interview round runs in full screen only, and full screen could not be turned on here. In the XENIO app, restart it after "
          + "this update; in a browser, allow full screen for this page. Then start the round again.");
        return;
      }
      quiet.current = Date.now() + 2500;
    }
    try {
      const out = await app.api.changeLearning({ action: "dsa_interview", id: p.id, op: "start" }) as unknown as { problem: DsaProblem };
      s.adopt(out.problem);
      const iv = out.problem.interview;
      setIvBase({ elapsed: iv?.elapsed ?? 0, at: Date.now() }); setNow(Date.now());
      live.current = true; setInterview(true); setFull(true); setMockRound(withMock);
    } catch (e) { setError((e as Error).message); leaveFull(); }
  };
  const endInterview = () => { setEnding(false); terminate("ended"); };
  // the round ends when every test passes: how it went, out of full screen
  const judgedNow = s.checked;
  useEffect(() => {
    if (judgedNow?.interview && judgedNow.all_passed) {
      live.current = false;
      setIvResult(judgedNow.interview); setInterview(false); setIvBase(null);
      if (document.fullscreenElement) { quiet.current = Date.now() + 2500; void document.exitFullscreen().catch(() => undefined); }
      setFull(false);
    }
    const r = judgedNow?.resolved;
    if (r && r.result !== "failed") {
      setRsNote(r.result === "passed" ? (r.mastered ? "Re-solved from memory, for the last time: this one is yours." : `Re-solved from memory. It comes back in ${r.days} day${r.days === 1 ? "" : "s"} (${r.stage} of ${r.total} done).`)
        : r.result === "passed_after_fail" ? "Passed, after a miss: it comes back tomorrow, to make it stick." : null);
    }
  }, [judgedNow]);
  const doSubmit = () => s.submit(interview ? { mode: "interview" } : {});
  const startResolve = async () => {
    setError(null); setRsNote(null);
    try {
      const out = await app.api.changeLearning({ action: "dsa_resolve_start", id: p.id }) as unknown as { problem: DsaProblem };
      s.adopt(out.problem, true); setLeft("desc");
    } catch (e) { setError((e as Error).message); }
  };
  const giveUp = async () => {
    setGivingUp(false); setError(null);
    try {
      const out = await app.api.changeLearning({ action: "dsa_resolve_end", id: p.id }) as unknown as { problem: DsaProblem };
      s.adopt(out.problem, true);
      setRsNote("Given up: your old solution is back in the editor, and the problem comes back tomorrow.");
    } catch (e) { setError((e as Error).message); }
  };

  // Previous and Next: through the list this problem was opened from
  const queue = readQueue();
  const here = queue.findIndex((q) => q.problem === p.id);
  const prev = here > 0 ? queue[here - 1] : undefined;
  const next = here >= 0 && here < queue.length - 1 ? queue[here + 1] : undefined;
  const move = async (q: QueueItem | undefined) => {
    if (!q) return;
    if (q.problem) { go(q.problem); return; }
    if (!q.start) return;
    setMoving(q.title); setError(null);
    try {
      const out = await app.api.changeLearning(q.start) as unknown as { problem?: DsaProblem };
      if (out.problem) { noteProblem(q.start, out.problem.id); go(out.problem.id); }
    } catch (e) { setError((e as Error).message); } finally { setMoving(null); }
  };

  return (
    <div className={`px-ws ${full || locked ? "is-full" : ""} ${locked ? "is-interview" : ""}`} ref={root}>
      <div className="px-ws__bar">
        <div className="px-ws__nav">
          {!locked && <a className="px-ws__back" href={href("practice")} title="Problem list"><ListChecks size={15} aria-hidden="true" /> <span className="px-hide-sm">Problems</span></a>}
          {!locked && <><button type="button" className="px-icon" disabled={!prev || moving !== null} onClick={() => void move(prev)} aria-label="Previous problem" title={prev ? `Previous: ${prev.title}` : "No previous problem in this list"}><ChevronLeft size={16} aria-hidden="true" /></button>
          <button type="button" className="px-icon" disabled={!next || moving !== null} onClick={() => void move(next)} aria-label="Next problem" title={next ? `Next: ${next.title}` : "No next problem in this list"}><ChevronRight size={16} aria-hidden="true" /></button></>}
          <span className="px-ws__name">{p.title}</span>
        </div>
        <div className="px-ws__run">
          <button type="button" className="px-btn px-btn--run" disabled={s.busy !== null} onClick={() => void s.execute()} title="Run on the testcase (⌘↵)">
            <Play size={14} aria-hidden="true" /> {s.busy === "run" ? "Running…" : "Run"}
          </button>
          <button type="button" className="px-btn px-btn--submit" disabled={s.busy !== null || !s.code.trim()} onClick={() => void doSubmit()} title="Submit to the judge (⌘⇧↵)">
            <Send size={14} aria-hidden="true" /> {s.busy === "submit" ? "Judging…" : "Submit"}
          </button>
        </div>
        <div className="px-ws__tools">
          {contest ? null : interview ? (
            <span className={`px-clock px-clock--iv ${ivLeft !== null && ivLeft <= 0 ? "is-over" : ivLeft !== null && ivLeft < 300 ? "is-low" : ""}`} role="timer" aria-label="Interview time left">
              <Timer size={14} aria-hidden="true" /> {ivLeft !== null && ivLeft > 0 ? clock(ivLeft) : "Time's up"}
            </span>
          ) : (
            <>
              {showClock && (
                <button type="button" className={`px-clock ${countdown !== null && countdown <= 0 ? "is-over" : countdown !== null && countdown < 120 ? "is-low" : ""}`}
                  onClick={() => setShowClock(false)} title="Hide the clock" aria-label={countdown !== null ? "Countdown" : "Time on this problem"}>
                  {countdown !== null ? <Timer size={14} aria-hidden="true" /> : <Clock size={14} aria-hidden="true" />} {countdown !== null ? (countdown > 0 ? clock(countdown) : "Time's up") : clock(s.elapsed)}
                </button>
              )}
              {!showClock && <button type="button" className="px-icon" onClick={() => setShowClock(true)} aria-label="Show the clock" title="Show the clock"><Clock size={15} aria-hidden="true" /></button>}
              <label className="sr-only" htmlFor={`px-timer-${p.id}`}>Countdown timer</label>
              <select id={`px-timer-${p.id}`} className="px-timer" value={timer} title="A countdown for this problem"
                onChange={(e) => { setTimer(Number(e.target.value)); setTimerFrom(s.elapsed); setShowClock(true); }}>
                {TIMERS.map((m) => <option key={m} value={m}>{m ? `${m} min timer` : "No timer"}</option>)}
              </select>
              {p.status === "solved" && !resolving && (
                <button type="button" className="px-btn px-btn--iv" onClick={() => void startResolve()} title="Write it again from a blank editor: no hints, no solution">
                  <RotateCcw size={14} aria-hidden="true" /> <span className="px-hide-sm">Re-solve{p.resolve?.is_due ? " (due)" : ""}</span></button>
              )}
              {(open || resolving) && <button type="button" className="px-btn px-btn--iv" onClick={() => setAsking(true)} title="Interview mode: timed, full screen, no hints"><Briefcase size={14} aria-hidden="true" /> <span className="px-hide-sm">Interview</span></button>}
            </>
          )}
          {!locked && (
            <button type="button" className="px-icon" onClick={toggleFull} aria-label={full ? "Leave full screen" : "Full screen"} title={full ? "Leave full screen" : "Full screen"}>
              {full ? <Minimize2 size={15} aria-hidden="true" /> : <Maximize2 size={15} aria-hidden="true" />}
            </button>
          )}
        </div>
      </div>
      {interview && (
        <div className="px-iv-bar is-bad" role="status">
          <ShieldAlert size={14} aria-hidden="true" />
          <span>Strict interview · only the question, your code, Run and Submit · leaving full screen, this window or this page ends the round
            {ivLeft !== null && ivLeft <= 0 && " · time is up: finish it anyway, it just is not in time"}</span>
          <span className="px-iv-bar__gap" />
          <button type="button" className="px-iv-bar__btn" onClick={() => setEnding(true)}>End interview</button>
        </div>
      )}
      {interview && mockRound && <Interviewer problemId={p.id} code={s.code} verdict={s.checked?.verdict ?? null} judgedAt={judgedAt} left={ivLeft} limit={(p.interview_minutes ?? 35) * 60} />}
      {resolving && p.resolve && (
        <div className="px-iv-bar px-rs-bar" role="status">
          <RotateCcw size={14} aria-hidden="true" />
          <span>Re-solve {Math.min(p.resolve.stage + 1, p.resolve.total)} of {p.resolve.total}, from memory · hints, solution and Ask are off ·
            {p.resolve.failed ? ` ${p.resolve.failed} miss${p.resolve.failed === 1 ? "" : "es"} so far: passing now brings it back tomorrow` : " pass it first try and it moves to the next gap"}</span>
          <span className="px-iv-bar__gap" />
          <button type="button" className="px-iv-bar__btn" onClick={() => setGivingUp(true)}>Give up</button>
        </div>
      )}
      {rsNote && !resolving && (
        <div className="px-iv-bar px-rs-bar" role="status"><CalendarClock size={14} aria-hidden="true" /><span>{rsNote}</span><span className="px-iv-bar__gap" />
          <button type="button" className="px-iv-bar__btn" onClick={() => setRsNote(null)} aria-label="Dismiss"><X size={13} aria-hidden="true" /></button></div>
      )}

      <div className="px-ws__split" ref={cols.box} style={{ gridTemplateColumns: `${cols.value}% 6px minmax(0, 1fr)` }}>
        <section className="px-pane" aria-label="The problem">
          <div className="px-pane__tabs" role="tablist" aria-label="About the problem">
            <button type="button" role="tab" aria-selected={pane === "desc"} className={pane === "desc" ? "is-on" : ""} onClick={() => setLeft("desc")}><FileText size={14} aria-hidden="true" /> Description</button>
            {!guarded && <button type="button" role="tab" aria-selected={left === "hints"} className={left === "hints" ? "is-on" : ""} onClick={() => setLeft("hints")}><Lightbulb size={14} aria-hidden="true" /> Hints{p.hints.length ? ` · ${p.hints.length}` : ""}</button>}
            {!guarded && <button type="button" role="tab" aria-selected={left === "solution"} className={left === "solution" ? "is-on" : ""} onClick={() => setLeft("solution")}>{s.over ? <Eye size={14} aria-hidden="true" /> : <Lock size={14} aria-hidden="true" />} Solution</button>}
            {!locked && <button type="button" role="tab" aria-selected={left === "subs"} className={left === "subs" ? "is-on" : ""} onClick={() => setLeft("subs")}><History size={14} aria-hidden="true" /> Submissions{p.submissions?.length ? ` · ${p.submissions.length}` : ""}</button>}
            {!locked && s.functionStyle && <button type="button" role="tab" aria-selected={pane === "steps"} className={pane === "steps" ? "is-on" : ""} onClick={() => setLeft("steps")} title="Watch your code run, line by line (Python)"><Footprints size={14} aria-hidden="true" /> Visualize</button>}
            {!guarded && <button type="button" role="tab" aria-selected={left === "ask"} className={`px-tab--ask ${left === "ask" ? "is-on" : ""}`} onClick={() => setLeft("ask")}><Sparkles size={14} aria-hidden="true" /> Ask XENIO</button>}
          </div>
          <div className="px-pane__body">
            {pane === "desc" ? <><Description s={s} />{!s.checked && !resolving && !locked && <Explain s={s} />}</> : pane === "hints" ? <Hints s={s} />
              : pane === "solution" ? <Solution s={s} walk={() => { setLeft("ask"); void s.ask("Break this problem down for me step by step, and compare it with my code."); }} />
              : pane === "ask" ? <Ask s={s} /> : pane === "steps" ? <StepThrough s={s} /> : <Submissions s={s} />}
          </div>
        </section>
        <div className="px-gutter px-gutter--x" role="separator" aria-orientation="vertical" aria-label="Resize" onPointerDown={cols.onPointerDown} />
        <div className="px-right" ref={rows.box} style={{ gridTemplateRows: `${rows.value}% 6px minmax(0, 1fr)` }}>
          <section className="px-pane px-code" aria-label="Code">
            <div className="px-pane__tabs px-code__bar">
              <span className="px-code__file"><ChevronLeft size={12} aria-hidden="true" /><ChevronRight size={12} aria-hidden="true" /> Code</span>
              <label className="sr-only" htmlFor={`px-lang-${p.id}`}>Language</label>
              <select id={`px-lang-${p.id}`} className="px-lang" value={s.language} onChange={(e) => s.switchTo(e.target.value)}>
                {Object.entries(p.languages).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </select>
              <span className="meta px-code__name">main.{FILE_EXT[s.language] ?? "txt"}</span>
              {!guarded && s.functionStyle && <button type="button" className="px-fixbtn" disabled={s.busy !== null || !s.code.trim()} onClick={() => { setLeft("ask"); void s.fixCode(); }}
                title="XENIO fixes small mistakes (typos, brackets, off-by-one) and writes the fix into your code. Each fix costs 2 XP."><WandSparkles size={13} aria-hidden="true" /> Fix small mistakes <span className="px-cost">−2 XP</span></button>}
              {s.functionStyle && !locked && <button type="button" className="px-icon" disabled={s.busy !== null || !s.code.trim()} onClick={() => void s.formatCode()}
                title="Format my code neatly (no model, nothing is run)" aria-label="Format my code"><Braces size={14} aria-hidden="true" /></button>}
              {s.canUndo && !locked && <button type="button" className="px-icon" onClick={s.undoFix} title="Undo XENIO's fix" aria-label="Undo XENIO's fix"><Undo2 size={14} aria-hidden="true" /></button>}
              <button type="button" className="px-icon" onClick={s.reset} title="Back to the starter code" aria-label="Reset the code"><RotateCcw size={14} aria-hidden="true" /></button>
            </div>
            <div className="term px-editor">
              <div className="term__editor">
                <div className="term__gutter" aria-hidden="true">{Array.from({ length: s.lines }, (_, i) => <span key={i}>{i + 1}</span>)}</div>
                <div className="term__edit-area">
                  <pre className="term__code term__code--under" aria-hidden="true"><code>{highlight(s.code, s.language)}{"\n"}</code></pre>
                  <textarea aria-label="Your code" value={s.code} spellCheck={false} autoCapitalize="off" autoCorrect="off"
                    onChange={(e) => s.edit(e.target.value)} onKeyDown={s.onKey} onPaste={s.onPaste} onDrop={s.onDrop}
                    onScroll={(e) => { const box = e.currentTarget; if (box.scrollTop || box.scrollLeft) { box.scrollTop = 0; box.scrollLeft = 0; } }} />
                </div>
              </div>
            </div>
            <p className="px-code__foot meta">
              {s.pasteNote ? <span className="px-paste"><Lock size={12} aria-hidden="true" /> Paste is off here (short bits are fine): type it, that is how it sticks.</span>
                : <>Typed here, saved as you go · {s.functionStyle ? JUDGE_LINE[s.language] ?? "" : RUN_LINE[s.language] ?? ""}</>}
            </p>
          </section>
          <div className="px-gutter px-gutter--y" role="separator" aria-orientation="horizontal" aria-label="Resize" onPointerDown={rows.onPointerDown} />
          <section className="px-pane" aria-label="Console"><Console s={s} tab={tab} setTab={setTab} size={{ big: rows.value <= CONSOLE_BIG, toggle: () => rows.set(rows.value <= CONSOLE_BIG ? 64 : 34) }} /></section>
        </div>
      </div>
      {(s.error || error) && <div className="px-toast"><ErrorNote message={(s.error || error)!} /></div>}
      {moving && <div className="px-writing" role="status"><div className="px-writing__card"><span className="px-spinner" aria-hidden="true" /><strong>{moving}</strong><p className="meta">Opening it. The first time usually takes under 30 seconds, up to a minute or two when the models are busy (the model writes it, then its tests are run); after that, at once.</p></div></div>}
      {asking && (
        <div className="scrim" onClick={() => setAsking(false)}>
          <div className="dialog px-iv-dialog" role="dialog" aria-modal="true" aria-labelledby="px-iv-h" onClick={(e) => e.stopPropagation()}>
            <h2 id="px-iv-h" className="dialog__title"><Briefcase size={18} aria-hidden="true" /> {p.kind === "test" ? "Weekly test: interview rules" : "Interview mode"}</h2>
            <ul className="px-iv-rules">
              <li><Timer size={14} aria-hidden="true" /> {p.interview_minutes ?? 35} minutes for a {p.level} problem, like a real round.</li>
              <li><Lock size={14} aria-hidden="true" /> Only the question, your code, Run and Submit. No hints, solution, chat, visualizer, other problems or going back.</li>
              <li><ShieldAlert size={14} aria-hidden="true" /> Strict: leaving full screen, switching to another tab or app, or leaving this page (Back, reload, a link) ends the round at once. It does not count.</li>
              <li><Clock size={14} aria-hidden="true" /> The clock starts now, whatever time you spent on it before. Esc and Back do nothing; End interview stops it yourself.</li>
              <li><Sparkles size={14} aria-hidden="true" /> {!open ? "Already solved: a practice round, timed and judged, no XP." : p.hints.length ? "Solved in time: the Interview passed achievement. You used a hint on this problem, so no ×1.25 bonus." : "Solved in time: ×1.25 XP and the Interview passed achievement."}</li>
            </ul>
            <label className="choice px-iv-mock"><input type="checkbox" checked={withMock} onChange={(e) => {
              const on = e.target.checked;
              setWithMock(on);
              if (on) void microphoneReady().then((why) => { if (why) { setWithMock(false); setError(why); } });
            }} /> With a talking interviewer: XENIO asks you to explain your approach out loud, asks follow-ups (never the answer), and gives you a scorecard at the end</label>
            <div className="dialog__actions">
              <button type="button" className="btn btn--secondary" onClick={() => setAsking(false)}>{p.kind === "test" ? "Practise normally" : "Cancel"}</button>
              <button type="button" className="btn btn--primary" autoFocus onClick={() => void startInterview()}>Start the interview</button>
            </div>
          </div>
        </div>
      )}
      {ivResult && (
        <div className="scrim" onClick={() => setIvResult(null)}>
          <div className="dialog px-iv-dialog" role="dialog" aria-modal="true" aria-labelledby="px-ivr-h" onClick={(e) => e.stopPropagation()}>
            <h2 id="px-ivr-h" className="dialog__title"><Briefcase size={18} aria-hidden="true" />
              {!ivResult.passed ? " Solved, but the round does not count" : ivResult.in_time ? " Interview passed" : " Solved, over the time"}</h2>
            <ul className="px-iv-rules">
              <li><Timer size={14} aria-hidden="true" /> {clock(ivResult.seconds)} of {clock(ivResult.limit)}{ivResult.seconds <= ivResult.limit ? " · in time" : " · over time"}</li>
              <li><ShieldAlert size={14} aria-hidden="true" /> Stayed in the round to the end</li>
              {ivResult.hinted && <li><Lightbulb size={14} aria-hidden="true" /> A hint was used on this problem: no interview pass</li>}
              <li><Sparkles size={14} aria-hidden="true" /> {judgedNow?.flags.length ? `Not counted: ${judgedNow.why}.` : judgedNow?.solved_now ? `${judgedNow.points} XP${judgedNow.interview_bonus ? ", with the ×1.25 interview bonus" : ""}.` : "Solved before: a practice round, no XP."}</li>
            </ul>
            {mockRound && <MockScorecard problemId={p.id} />}
            <div className="dialog__actions">
              {mockRound && <a className="btn btn--quiet" href={href("practice", `replay-${p.id}`)} onClick={() => { setIvResult(null); setMockRound(false); }}>Watch the replay</a>}
              <button type="button" className="btn btn--primary" autoFocus onClick={() => { setIvResult(null); setMockRound(false); }}>Done</button></div>
          </div>
        </div>
      )}
      {ending && (
        <ConfirmDialog title="End the interview?" confirmLabel="End it" onCancel={() => setEnding(false)} onConfirm={endInterview}
          body="The round stops here and does not count. Your code stays, and you can keep practising or start a new round." />
      )}
      {ended && (
        <div className="scrim" onClick={() => setEnded(null)}>
          <div className="dialog px-iv-dialog" role="dialog" aria-modal="true" aria-labelledby="px-ive-h" onClick={(e) => e.stopPropagation()}>
            <h2 id="px-ive-h" className="dialog__title"><ShieldAlert size={18} aria-hidden="true" /> Interview terminated</h2>
            <p>The round ended because {ended.why}{ended.seconds ? `, after ${clock(ended.seconds)}` : ""}. It does not count.</p>
            <p className="meta">Your code is kept. Keep practising, or start a new round: it has to be done in one sitting, in full screen.</p>
            {mockRound && <MockScorecard problemId={p.id} />}
            <div className="dialog__actions">
              {mockRound && <a className="btn btn--quiet" href={href("practice", `replay-${p.id}`)} onClick={() => { setEnded(null); setMockRound(false); }}>Watch the replay</a>}
              <button type="button" className="btn btn--primary" autoFocus onClick={() => { setEnded(null); setMockRound(false); }}>OK</button></div>
          </div>
        </div>
      )}
      {givingUp && (
        <ConfirmDialog title="Give up this re-solve?" confirmLabel="Give up" onCancel={() => setGivingUp(false)} onConfirm={() => void giveUp()}
          body="Your old solution comes back into the editor, and the problem comes back tomorrow to try again." />
      )}
      {s.confirming && (
        <ConfirmDialog title="Show the solution?" confirmLabel="Show it" onCancel={() => s.setConfirming(false)}
          onConfirm={() => { s.setConfirming(false); void s.reveal().then(() => setLeft("solution")); }}
          body="You can still solve it after: typed by you, it counts as solved, for 30% of the XP. The idea also comes back for review tomorrow. A hint keeps more of the XP." />
      )}
    </div>
  );
}

function OneProblem({ id }: { id: number }) {
  const { app } = useApp();
  const [problem, setProblem] = useState<DsaProblem | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    setProblem(null); setError(null);
    app.api.dsaProblem(id).then((p) => { if (live) setProblem(p); }, (e: Error) => { if (live) setError(e.message); });
    return () => { live = false; };
  }, [app, id]);
  if (error) return <div className="px-list"><a className="px-ws__back" href={href("practice")}><ArrowLeft size={15} aria-hidden="true" /> Problems</a><ErrorNote message={error} /></div>;
  if (!problem) return <Loading what="the problem" />;
  return <Workspace key={problem.id} first={problem} />;
}

/** One problem of a contest: the workspace locked like an interview round (the contest page runs the clock and the rules). */
export function ContestProblem({ id }: { id: number }) {
  const { app } = useApp();
  const [problem, setProblem] = useState<DsaProblem | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    setProblem(null); setError(null);
    app.api.dsaProblem(id).then((p) => { if (live) setProblem(p); }, (e: Error) => { if (live) setError(e.message); });
    return () => { live = false; };
  }, [app, id]);
  if (error) return <ErrorNote message={error} />;
  if (!problem) return <Loading what="the problem" />;
  return <Workspace key={problem.id} first={problem} contest />;
}

/** This month's lifelines as hearts: each one covers a missed day so the streak survives it. They refill on the 1st. */
function Lifelines({ left, per_month }: { left: number; per_month: number }) {
  return (
    <p className="px-lives meta" aria-label={`${left} of ${per_month} streak lifelines left this month`}>
      <span className="px-lives__hearts" aria-hidden="true">
        {Array.from({ length: per_month }, (_, i) => <Heart key={i} size={13} className={i < left ? "is-full" : ""} />)}
      </span>
      {left} of {per_month} lifelines left this month
    </p>
  );
}

/** The streak broke on one or two recent missed days: offer to cover them with lifelines. */
function StreakRescue({ recover, left, busy, onRecover }: { recover: DsaRecover; left: number; busy: boolean; onRecover: () => void }) {
  const days = recover.days.map((d) => dayName(d)).join(" and ");
  const lives = `${recover.cost} lifeline${recover.cost === 1 ? "" : "s"}`;
  return (
    <div className="px-rescue" role="status">
      <p><Heart size={14} aria-hidden="true" /> Your {recover.streak}-day streak broke: you missed {days}.</p>
      {recover.possible
        ? <button type="button" className="btn btn--primary px-rescue__go" disabled={busy} onClick={onRecover}>Recover streak · uses {lives}</button>
        : <p className="meta">Recovering needs {lives} and {left === 0 ? "none are" : `only ${left} is`} left this month. They refill on the 1st.</p>}
    </div>
  );
}

export function PracticePage({ param }: { param: string | null }) {
  if (param === "contest") return <ContestPage />;
  if (param === "speed") return <SpeedDrillPage />;
  const replay = param ? /^replay-(\d{1,9})(?:-(\d{1,9}))?$/.exec(param) : null;
  if (replay) return <ReplayPage problemId={Number(replay[1])} mockId={replay[2] ? Number(replay[2]) : null} />;
  const id = param && /^\d{1,9}$/.test(param) ? Number(param) : null;
  if (param === "reports" || param === "reports-month") return <ProblemList key={param} initial={param} />;  // from the chat's report card
  return id ? <OneProblem id={id} /> : <ProblemList />;
}

/** On the Learn page: the coach has its own page now. */
export function DsaLink() {
  return (
    <a className="dsa-link" href={href("practice")}>
      <span className="dsa-link__icon" aria-hidden="true"><Code2 size={20} /></span>
      <span className="dsa-link__text"><strong>DSA coach</strong><span className="meta">Problems by level, your Striver sheet, the roadmap, streaks and XP: on its own page.</span></span>
      <ChevronRight size={18} aria-hidden="true" />
    </a>
  );
}
