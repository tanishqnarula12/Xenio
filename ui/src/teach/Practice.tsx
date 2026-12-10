import {
  ArrowLeft, Award, BarChart3, Braces, Briefcase, Code2, History, Maximize2, Minimize2, ShieldAlert, Timer, Brain, Check, ChevronLeft, ChevronRight, CircleDashed, Clock, ExternalLink, Eye, FileText, Flame, Lightbulb, ListChecks, Lock,
  Gauge, Map as MapIcon, MessageSquareCode, Play, RotateCcw, Search, Send, Shuffle, Sparkles, Undo2, WandSparkles, X, Zap,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState, type PointerEvent as ReactPointerEvent } from "react";
import type { DsaListItem, DsaProblem, DsaStatus } from "../api/types";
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
import { exampleCases, FILE_EXT, KIND_WORDS, useDsaSession, type DsaSession } from "./Dsa";
import { DsaReports } from "./DsaReports";
import { DsaRoadmap } from "./DsaRoadmap";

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

function ProblemList() {
  const { app } = useApp();
  const status = useResource((s) => app.api.dsa(s), ["learning"]);
  const list = useResource((s) => app.api.dsaProblems(s), ["learning"]);
  const [tab, setTab] = useState<string | null>(null);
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

      <div className="px-tabs" role="tablist" aria-label="Problem lists">
        {tabs.map((t) => (
          <button key={t.id} type="button" role="tab" aria-selected={t.id === current} className={`px-tab ${t.id === current ? "is-on" : ""}`}
            onClick={() => { setTab(t.id); setSection(""); }}>{t.name} <span className="tabular">{t.count}</span></button>
        ))}
        <span className="px-tabs__gap" aria-hidden="true" />
        <button type="button" role="tab" aria-selected={reports} className={`px-tab ${reports ? "is-on" : ""}`} onClick={() => setTab("reports")}>
          <BarChart3 size={13} aria-hidden="true" /> Reports</button>
        <button type="button" role="tab" aria-selected={roadmap} className={`px-tab ${roadmap ? "is-on" : ""}`} onClick={() => setTab("roadmap")}>
          <MapIcon size={13} aria-hidden="true" /> Roadmap & settings</button>
      </div>
      {reports ? <DsaReports /> : roadmap ? <DsaRoadmap data={data} busy={busy} change={change} /> : current === "teach" ? <TeachSolve start={start} open={go} onFocus={setFocus} /> : <>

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
          <div className="px-cal" role="img" aria-label={`Solves over the last ${data.heat.length} days`}>
            {data.heat.map((d) => <span key={d.day} title={`${d.day}: ${d.solved} solved${d.solved >= 5 ? " · on fire" : ""}`} className={`cp-heat__day lvl-${Math.min(d.solved, 4)} ${d.solved >= 5 ? "is-fire" : ""}`}>{d.solved >= 5 && <Flame size={10} aria-hidden="true" />}</span>)}
          </div>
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
            <p className="meta">First time: XENIO's model is writing it and its tests are being run (10–20 seconds). After this it opens at once.</p>
          </div>
        </div>
      )}
    </div>
  );
}

// ---- the workspace ---------------------------------------------------------------------------------------------------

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
  return { value, box, onPointerDown };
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
        <p className="meta">Solve it, or give up on it: showing the solution ends the problem with no XP, and its idea comes back for review tomorrow.</p>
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
          <WandSparkles size={12} aria-hidden="true" /> Fix small mistakes in my code</button>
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

/** Your complexity against the expected one: the same, or which is higher (only when both are plain to compare). */
function ComplexityVerdict({ a }: { a: { time: string; space: string; expected: { time: string; space: string } | null } }) {
  if (!a.expected) return null;
  const norm = (x: string) => x.replace(/\s+/g, "").toLowerCase();
  const same = norm(a.time) === norm(a.expected.time) && norm(a.space) === norm(a.expected.space);
  return same ? <span className="px-cx is-ok"><Check size={12} aria-hidden="true" /> Matches the expected Time {a.expected.time} · Space {a.expected.space}</span>
    : <span className="px-cx">Expected Time {a.expected.time} · Space {a.expected.space}: ask XENIO how to get there</span>;
}

const VERDICT_WORDS = { accepted: "Accepted", wrong: "Wrong Answer", time: "Time Limit Exceeded", error: "Runtime Error", compile: "Compile Error" } as const;

/** The LeetCode-style console: editable testcases (one value per parameter), Run beside the expected answers, and the judge's verdict. */
function FnConsole({ s, tab, setTab }: { s: DsaSession; tab: "case" | "result"; setTab: (t: "case" | "result") => void }) {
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
        <form className="px-explain" onSubmit={s.explain} aria-label="Explain your solution">
          <p><Brain size={15} aria-hidden="true" /> <strong>Explain it back</strong> <span className="meta">· +5 XP when it shows you understand</span></p>
          <label className="sr-only" htmlFor={`px-why-${p.id}`}>Your explanation</label>
          <textarea id={`px-why-${p.id}`} rows={3} value={s.explanation} onChange={(e) => s.setExplanation(e.target.value)}
            onPaste={(e) => { if (e.clipboardData.getData("text").length > 20) { e.preventDefault(); s.setPasteNote(true); } }}
            placeholder="In your own words: the key idea, why it is right, and how fast it is." />
          <button type="submit" className="btn btn--secondary" disabled={s.busy !== null || s.explanation.trim().length < 30}>{s.busy === "submit" ? "Reading…" : "Check my understanding"}</button>
        </form>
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

function Console({ s, tab, setTab }: { s: DsaSession; tab: "case" | "result"; setTab: (t: "case" | "result") => void }) {
  if (s.functionStyle) return <FnConsole s={s} tab={tab} setTab={setTab} />;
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
  const list = s.problem.submissions ?? [];
  const words = VERDICT_WORDS;
  return (
    <div className="px-desc">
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

function Workspace({ first }: { first: DsaProblem }) {
  const { app } = useApp();
  const s = useDsaSession(first);
  const [left, setLeft] = useState<"desc" | "hints" | "solution" | "subs" | "ask">("desc");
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
  // interview mode: full screen, a countdown by level, no hints or solution, and leaving the window is counted
  const [interview, setInterview] = useState(false);
  const [asking, setAsking] = useState(first.kind === "test" && first.status === "open");
  const [away, setAway] = useState(0);
  const [ivFrom, setIvFrom] = useState(0);
  const [full, setFull] = useState(false);
  const [moving, setMoving] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const limit = (p.interview_minutes ?? 35) * 60;
  const ivLeft = interview ? limit - (s.elapsed - ivFrom) : null;
  const countdown = timer ? timer * 60 - (s.elapsed - timerFrom) : null;

  useEffect(() => { if (s.busy === "run" || s.busy === "submit") setTab("result"); }, [s.busy]);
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
    const onFull = () => {
      const on = document.fullscreenElement === root.current;
      setFull(on);
      if (!on && interview && open) setAway((n) => n + 1);  // leaving full screen during an interview counts as leaving
    };
    document.addEventListener("fullscreenchange", onFull);
    return () => document.removeEventListener("fullscreenchange", onFull);
  }, [interview, open]);
  useEffect(() => {
    if (!interview || !open) return;
    const onHide = () => { if (document.visibilityState === "hidden") setAway((n) => n + 1); };
    let blurredAt = 0;
    const onBlur = () => { blurredAt = Date.now(); };
    const onFocus = () => { if (blurredAt && Date.now() - blurredAt > 1500 && document.visibilityState === "visible") setAway((n) => n + 1); blurredAt = 0; };
    document.addEventListener("visibilitychange", onHide);
    window.addEventListener("blur", onBlur);
    window.addEventListener("focus", onFocus);
    return () => { document.removeEventListener("visibilitychange", onHide); window.removeEventListener("blur", onBlur); window.removeEventListener("focus", onFocus); };
  }, [interview, open]);

  const toggleFull = async () => {
    try {
      if (document.fullscreenElement) await document.exitFullscreen();
      else await root.current?.requestFullscreen?.();
    } catch { setFull((f) => !f); }  // no Fullscreen API here: fill the window instead
  };
  const startInterview = async () => {
    setAsking(false); setInterview(true); setIvFrom(s.elapsed); setAway(0); setLeft("desc");
    try { if (!document.fullscreenElement) await root.current?.requestFullscreen?.(); } catch { setFull(true); }
  };
  const doSubmit = () => s.submit(interview ? { mode: "interview", away } : {});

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
    <div className={`px-ws ${full ? "is-full" : ""} ${interview ? "is-interview" : ""}`} ref={root}>
      <div className="px-ws__bar">
        <div className="px-ws__nav">
          <a className="px-ws__back" href={href("practice")} title="Problem list"><ListChecks size={15} aria-hidden="true" /> <span className="px-hide-sm">Problems</span></a>
          <button type="button" className="px-icon" disabled={!prev || moving !== null || interview} onClick={() => void move(prev)} aria-label="Previous problem" title={prev ? `Previous: ${prev.title}` : "No previous problem in this list"}><ChevronLeft size={16} aria-hidden="true" /></button>
          <button type="button" className="px-icon" disabled={!next || moving !== null || interview} onClick={() => void move(next)} aria-label="Next problem" title={next ? `Next: ${next.title}` : "No next problem in this list"}><ChevronRight size={16} aria-hidden="true" /></button>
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
          {interview ? (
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
              {open && <button type="button" className="px-btn px-btn--iv" onClick={() => setAsking(true)} title="Interview mode: timed, full screen, no hints"><Briefcase size={14} aria-hidden="true" /> <span className="px-hide-sm">Interview</span></button>}
            </>
          )}
          <button type="button" className="px-icon" onClick={() => void toggleFull()} aria-label={full ? "Leave full screen" : "Full screen"} title={full ? "Leave full screen" : "Full screen"}>
            {full ? <Minimize2 size={15} aria-hidden="true" /> : <Maximize2 size={15} aria-hidden="true" />}
          </button>
        </div>
      </div>
      {interview && open && (
        <p className={`px-iv-bar ${away > 2 ? "is-bad" : away ? "is-warn" : ""}`} role="status">
          <ShieldAlert size={14} aria-hidden="true" /> Interview mode · no hints, no solution, no chat ·
          {away === 0 ? " stay in this window" : ` left the window ${away} time${away === 1 ? "" : "s"}${away > 2 ? ": this solve will not count" : " (more than 2 and the solve does not count)"}`}
          {ivLeft !== null && ivLeft <= 0 && " · time is up: a solve still counts, without the interview bonus"}
        </p>
      )}

      <div className="px-ws__split" ref={cols.box} style={{ gridTemplateColumns: `${cols.value}% 6px minmax(0, 1fr)` }}>
        <section className="px-pane" aria-label="The problem">
          <div className="px-pane__tabs" role="tablist" aria-label="About the problem">
            <button type="button" role="tab" aria-selected={left === "desc"} className={left === "desc" ? "is-on" : ""} onClick={() => setLeft("desc")}><FileText size={14} aria-hidden="true" /> Description</button>
            {!interview && <button type="button" role="tab" aria-selected={left === "hints"} className={left === "hints" ? "is-on" : ""} onClick={() => setLeft("hints")}><Lightbulb size={14} aria-hidden="true" /> Hints{p.hints.length ? ` · ${p.hints.length}` : ""}</button>}
            {!interview && <button type="button" role="tab" aria-selected={left === "solution"} className={left === "solution" ? "is-on" : ""} onClick={() => setLeft("solution")}>{s.over ? <Eye size={14} aria-hidden="true" /> : <Lock size={14} aria-hidden="true" />} Solution</button>}
            <button type="button" role="tab" aria-selected={left === "subs"} className={left === "subs" ? "is-on" : ""} onClick={() => setLeft("subs")}><History size={14} aria-hidden="true" /> Submissions{p.submissions?.length ? ` · ${p.submissions.length}` : ""}</button>
            {!interview && <button type="button" role="tab" aria-selected={left === "ask"} className={`px-tab--ask ${left === "ask" ? "is-on" : ""}`} onClick={() => setLeft("ask")}><Sparkles size={14} aria-hidden="true" /> Ask XENIO</button>}
          </div>
          <div className="px-pane__body">
            {left === "desc" || (left === "ask" && interview) ? <><Description s={s} />{!s.checked && <Explain s={s} />}</> : left === "hints" ? <Hints s={s} />
              : left === "solution" ? <Solution s={s} walk={() => { setLeft("ask"); void s.ask("Break this problem down for me step by step, and compare it with my code."); }} />
              : left === "ask" ? <Ask s={s} /> : <Submissions s={s} />}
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
              {!interview && s.functionStyle && <button type="button" className="px-fixbtn" disabled={s.busy !== null || !s.code.trim()} onClick={() => { setLeft("ask"); void s.fixCode(); }}
                title="XENIO fixes small mistakes (typos, brackets, off-by-one) and writes the fix into your code"><WandSparkles size={13} aria-hidden="true" /> Fix small mistakes</button>}
              {s.functionStyle && <button type="button" className="px-icon" disabled={s.busy !== null || !s.code.trim()} onClick={() => void s.formatCode()}
                title="Format my code neatly (no model, nothing is run)" aria-label="Format my code"><Braces size={14} aria-hidden="true" /></button>}
              {s.canUndo && <button type="button" className="px-icon" onClick={s.undoFix} title="Undo XENIO's fix" aria-label="Undo XENIO's fix"><Undo2 size={14} aria-hidden="true" /></button>}
              <button type="button" className="px-icon" onClick={s.reset} title="Back to the starter code" aria-label="Reset the code"><RotateCcw size={14} aria-hidden="true" /></button>
            </div>
            <div className="term px-editor">
              <div className="term__editor">
                <div className="term__gutter" aria-hidden="true">{Array.from({ length: s.lines }, (_, i) => <span key={i}>{i + 1}</span>)}</div>
                <div className="term__edit-area">
                  <pre className="term__code term__code--under" aria-hidden="true"><code>{highlight(s.code, s.language)}{"\n"}</code></pre>
                  <textarea aria-label="Your code" value={s.code} spellCheck={false} autoCapitalize="off" autoCorrect="off"
                    onChange={(e) => s.edit(e.target.value)} onKeyDown={s.onKey} onPaste={s.onPaste} onDrop={s.onDrop} />
                </div>
              </div>
            </div>
            <p className="px-code__foot meta">
              {s.pasteNote ? <span className="px-paste"><Lock size={12} aria-hidden="true" /> Paste is off here (short bits are fine): type it, that is how it sticks.</span>
                : <>Typed here, saved as you go · {s.functionStyle ? JUDGE_LINE[s.language] ?? "" : RUN_LINE[s.language] ?? ""}</>}
            </p>
          </section>
          <div className="px-gutter px-gutter--y" role="separator" aria-orientation="horizontal" aria-label="Resize" onPointerDown={rows.onPointerDown} />
          <section className="px-pane" aria-label="Console"><Console s={s} tab={tab} setTab={setTab} /></section>
        </div>
      </div>
      {(s.error || error) && <div className="px-toast"><ErrorNote message={(s.error || error)!} /></div>}
      {moving && <div className="px-writing" role="status"><div className="px-writing__card"><span className="px-spinner" aria-hidden="true" /><strong>{moving}</strong><p className="meta">Opening it. The first time takes 10–20 seconds (the model writes it, then its tests are run); after that, at once.</p></div></div>}
      {asking && (
        <div className="scrim" onClick={() => setAsking(false)}>
          <div className="dialog px-iv-dialog" role="dialog" aria-modal="true" aria-labelledby="px-iv-h" onClick={(e) => e.stopPropagation()}>
            <h2 id="px-iv-h" className="dialog__title"><Briefcase size={18} aria-hidden="true" /> {p.kind === "test" ? "Weekly test: interview rules" : "Interview mode"}</h2>
            <ul className="px-iv-rules">
              <li><Timer size={14} aria-hidden="true" /> {p.interview_minutes ?? 35} minutes for a {p.level} problem, like a real round.</li>
              <li><Maximize2 size={14} aria-hidden="true" /> Full screen. Leaving it, or this window, is counted: more than twice and the solve does not count.</li>
              <li><Lock size={14} aria-hidden="true" /> Hints and the solution are hidden. Going to chat means leaving this page, which counts.</li>
              <li><Sparkles size={14} aria-hidden="true" /> Solved in time without leaving: ×1.25 XP and the Interview passed achievement.</li>
            </ul>
            <div className="dialog__actions">
              <button type="button" className="btn btn--secondary" onClick={() => setAsking(false)}>{p.kind === "test" ? "Practise normally" : "Cancel"}</button>
              <button type="button" className="btn btn--primary" autoFocus onClick={() => void startInterview()}>Start the interview</button>
            </div>
          </div>
        </div>
      )}
      {s.confirming && (
        <ConfirmDialog title="Show the solution?" confirmLabel="Show it" onCancel={() => s.setConfirming(false)}
          onConfirm={() => { s.setConfirming(false); void s.reveal().then(() => setLeft("solution")); }}
          body="This ends the problem without credit: the idea comes back for review tomorrow. A hint may get you there instead." />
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

export function PracticePage({ param }: { param: string | null }) {
  const id = param && /^\d{1,9}$/.test(param) ? Number(param) : null;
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
