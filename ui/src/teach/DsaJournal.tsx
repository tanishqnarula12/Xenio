import { ArrowDownRight, ArrowUpRight, Bug, CalendarClock, Check, Crosshair, RotateCcw, Target } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import type { DsaDrill, DsaJournal, DsaPlan, DsaProblem, DsaResolveItem, DsaResolves } from "../api/types";
import { ErrorNote, Loading } from "../components/ui";
import { useApp } from "../state/context";
import { href } from "../state/router";

/**
 * Re-solves and the mistake journal (2026-12-11). Both are the learner's own record, run on the judge: nothing here asks a model.
 * - Re-solve: a solved problem comes back after 1, 3, 7 and 21 days, to be written again from a blank editor. Passing at once moves it on;
 *   failing first or giving up brings it back the next day.
 * - Mistakes: every Wrong Answer, time-limit failure and crash, with the exact failing test and its bug type; drills from problems already here.
 */

const VERDICT = { accepted: "Accepted", wrong: "Wrong Answer", time: "Time Limit Exceeded", error: "Runtime Error", compile: "Compile Error" } as const;
const day = (iso: string) => new Date(`${iso.slice(0, 10)}T12:00:00`).toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" });
const when = (iso: string) => new Date(iso).toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
type Go = (id: number) => void;
type Queue = (items: { title: string; problem: number | null }[]) => void;

function Stages({ stage, total }: { stage: number; total: number }) {
  return (
    <span className="rs-stages" aria-label={`Re-solve ${Math.min(stage + 1, total)} of ${total}`}>
      {Array.from({ length: total }, (_, i) => <span key={i} className={i < stage ? "is-done" : i === stage ? "is-next" : ""} />)}
    </span>
  );
}

/** opens a solved problem as a re-solve (a blank editor), or an open one as it is */
function useOpener(go: Go) {
  const { app } = useApp();
  const [busy, setBusy] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const open = useCallback(async (id: number, resolve: boolean) => {
    if (!resolve) { go(id); return; }
    setBusy(id); setError(null);
    try {
      const out = await app.api.changeLearning({ action: "dsa_resolve_start", id }) as unknown as { problem: DsaProblem };
      go(out.problem.id);
    } catch (e) { setError((e as Error).message); } finally { setBusy(null); }
  }, [app, go]);
  return { open, busy, error };
}

export function ResolveList({ go, queue }: { go: Go; queue: Queue }) {
  const { app } = useApp();
  const [data, setData] = useState<DsaResolves | null>(null);
  const [error, setError] = useState<string | null>(null);
  const opener = useOpener(go);
  useEffect(() => {
    let live = true;
    (app.api.changeLearning({ action: "dsa_resolves" }) as unknown as Promise<DsaResolves>).then((d) => { if (live) setData(d); }, (e: Error) => { if (live) setError(e.message); });
    return () => { live = false; };
  }, [app]);
  if (error) return <ErrorNote message={error} />;
  if (!data) return <Loading what="your re-solves" />;
  const row = (r: DsaResolveItem, due: boolean) => (
    <li key={r.id} className="rs-row">
      <Stages stage={r.stage} total={r.total} />
      <div className="rs-row__what">
        <a className="px-title" href={href("practice", String(r.id))}>{r.title}</a>
        <span className="meta">{r.concept} · {r.level}{r.misses ? ` · missed ${r.misses}×` : ""}</span>
        {r.optimise && <span className="rs-opt">Optimise: write it in {r.expected || "the expected complexity"}</span>}
      </div>
      <span className={`meta tabular ${due && r.late ? "px-risk" : ""}`}>
        {r.active ? "in progress" : due ? (r.late ? `${r.late} day${r.late === 1 ? "" : "s"} late` : "due today") : day(r.due)}
      </span>
      {due && (
        <button type="button" className="btn btn--primary rs-go" disabled={opener.busy !== null}
          onClick={() => { queue(data.due.map((x) => ({ title: x.title, problem: x.id }))); void opener.open(r.id, !r.active); }}>
          <RotateCcw size={14} aria-hidden="true" /> {r.active ? "Continue" : opener.busy === r.id ? "Opening…" : "Re-solve"}
        </button>
      )}
    </li>
  );
  return (
    <div className="rs">
      <section className="px-card rs-intro">
        <h2><CalendarClock size={16} aria-hidden="true" /> Re-solve from memory</h2>
        <p className="meta">Each problem you solve comes back after {data.days.join(", ").replace(/, (\d+)$/, " and $1")} days, to write again from a blank editor: no hints,
          no solution, no Ask. Pass it first try and it moves to the next gap; fail first or give up and it comes back tomorrow. After the last gap it is yours.
          Judged like any submission; no AI.</p>
        <p className="tabular rs-sum"><b>{data.due.length}</b> due · <b>{data.upcoming.length}</b> coming up · <b>{data.mastered}</b> mastered</p>
      </section>
      {opener.error && <ErrorNote message={opener.error} />}
      <h3 className="rs-h">Due now</h3>
      {data.due.length ? <ul className="rs-list">{data.due.map((r) => row(r, true))}</ul>
        : <p className="px-empty">Nothing due. {data.upcoming.length ? `Next: ${data.upcoming[0]!.title}, ${day(data.upcoming[0]!.due)}.` : "Solve a problem and it will come back here tomorrow."}</p>}
      {data.upcoming.length > 0 && <><h3 className="rs-h">Coming up</h3><ul className="rs-list">{data.upcoming.map((r) => row(r, false))}</ul></>}
    </div>
  );
}

export function MistakeJournal({ go, queue }: { go: Go; queue: Queue }) {
  const { app } = useApp();
  const [data, setData] = useState<DsaJournal | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [drill, setDrill] = useState<DsaDrill | null>(null);
  const [drilling, setDrilling] = useState<string | null>(null);
  const [filter, setFilter] = useState("");
  const opener = useOpener(go);
  useEffect(() => {
    let live = true;
    (app.api.changeLearning({ action: "dsa_journal" }) as unknown as Promise<DsaJournal>).then((d) => { if (live) setData(d); }, (e: Error) => { if (live) setError(e.message); });
    return () => { live = false; };
  }, [app]);
  const openDrill = async (kind: string) => {
    setDrilling(kind); setError(null);
    try { setDrill(await (app.api.changeLearning({ action: "dsa_drill", kind }) as unknown as Promise<DsaDrill>)); }
    catch (e) { setError((e as Error).message); } finally { setDrilling(null); }
  };
  if (error && !data) return <ErrorNote message={error} />;
  if (!data) return <Loading what="your mistake journal" />;
  if (!data.total) {
    return (
      <section className="px-card rs-intro">
        <h2><Bug size={16} aria-hidden="true" /> Mistake journal</h2>
        <p className="meta">Every Wrong Answer, Time Limit Exceeded and crash lands here with the exact test it failed and what kind of bug it was
          (off-by-one, overflow, a missed edge case …), sorted by plain rules from what really ran. Nothing yet: clean so far.</p>
      </section>
    );
  }
  const top = Math.max(...data.kinds.map((k) => k.count));
  const entries = filter ? data.entries.filter((e) => e.kind === filter) : data.entries;
  return (
    <div className="mj">
      <section className="px-card">
        <div className="px-card__head"><h2><Bug size={16} aria-hidden="true" /> Your bug types</h2><span className="meta tabular">{data.total} mistake{data.total === 1 ? "" : "s"} kept</span></div>
        <p className="meta">Sorted from what really ran: the failing test's input, your answer and the expected one. Last 30 days first, with the 30 before for a trend.</p>
        <ul className="mj-kinds">
          {data.kinds.map((k) => (
            <li key={k.kind} className={`mj-kind ${filter === k.kind ? "is-on" : ""}`}>
              <button type="button" className="mj-kind__name" onClick={() => setFilter(filter === k.kind ? "" : k.kind)} aria-pressed={filter === k.kind}>{k.label}</button>
              <span className="mj-bar" aria-hidden="true"><span style={{ width: `${(k.count / top) * 100}%` }} /></span>
              <span className="tabular mj-n">{k.count}</span>
              <span className="meta tabular mj-trend" title="last 30 days, and the 30 before">
                {k.month} this month{k.month > k.before ? <ArrowUpRight size={12} className="px-risk" aria-label="more than before" /> : k.month < k.before ? <ArrowDownRight size={12} className="px-st--solved" aria-label="fewer than before" /> : null}
              </span>
              <button type="button" className="px-btn mj-drill" disabled={drilling !== null} onClick={() => void openDrill(k.kind)}>
                <Target size={13} aria-hidden="true" /> {drilling === k.kind ? "…" : "Drill"}</button>
            </li>
          ))}
        </ul>
      </section>
      {error && <ErrorNote message={error} />}
      {opener.error && <ErrorNote message={opener.error} />}
      {drill && (
        <section className="px-card mj-drillbox" aria-label={`Drill: ${drill.label}`}>
          <div className="px-card__head"><h2><Crosshair size={16} aria-hidden="true" /> Drill: {drill.label}</h2><button type="button" className="px-btn mj-drill" onClick={() => setDrill(null)}>Close</button></div>
          <p>{drill.tip}</p>
          {drill.problems.length ? (
            <ol className="rs-list">
              {drill.problems.map((p) => (
                <li key={p.id} className="rs-row">
                  <span className={`px-level px-level--${p.level.toLowerCase()}`}>{p.level}</span>
                  <div className="rs-row__what"><span className="px-title">{p.title}</span><span className="meta">{p.why} · {p.concept}</span></div>
                  <button type="button" className="btn btn--secondary rs-go" disabled={opener.busy !== null}
                    onClick={() => { queue(drill.problems.map((x) => ({ title: x.title, problem: x.id }))); void opener.open(p.id, p.status === "solved"); }}>
                    {p.status === "solved" ? <><RotateCcw size={13} aria-hidden="true" /> Re-solve</> : p.status === "open" ? "Solve" : "Open"}
                  </button>
                </li>
              ))}
            </ol>
          ) : <p className="meta">No problems here train it yet{drill.patterns.length ? `: try one from ${drill.patterns.join(", ")} on the roadmap` : ""}.</p>}
        </section>
      )}
      <h3 className="rs-h">{filter ? `${data.kinds.find((k) => k.kind === filter)?.label ?? filter}` : "Latest mistakes"}</h3>
      <ul className="mj-list">
        {entries.map((e) => (
          <li key={e.id} className="mj-entry">
            <div className="mj-entry__head">
              <a className="px-title" href={href("practice", String(e.problem_id))}>{e.title}</a>
              <span className={`mj-tag mj-tag--${e.verdict}`}>{VERDICT[e.verdict] ?? e.verdict}</span>
              <span className="mj-tag">{e.label}</span>
              {e.resolve && <span className="mj-tag">re-solve</span>}
              <span className="meta tabular">{when(e.at)} · {e.language} · {e.passed}/{e.total} passed</span>
            </div>
            {e.secret ? <p className="meta">Failed on a secret test: its values stay hidden.</p> : (e.input || e.expected || e.got) ? (
              <dl className="mj-test">
                {e.test && <><dt>Test</dt><dd>{e.test}</dd></>}
                {e.input && <><dt>Input</dt><dd><code>{e.input}</code></dd></>}
                {e.got && <><dt>Your answer</dt><dd><code>{e.got}</code></dd></>}
                {e.expected && <><dt>Expected</dt><dd><code>{e.expected}</code></dd></>}
              </dl>
            ) : null}
            {e.error && <pre className="mj-error">{e.error}</pre>}
          </li>
        ))}
      </ul>
      {!entries.length && <p className="px-empty"><Check size={14} aria-hidden="true" /> None of these.</p>}
    </div>
  );
}

const PLAN_WORDS = { resolve: "Re-solve", optimise: "Optimise", drill: "Drill" } as const;

/** This week's plan: the most common bug types drilled, slow solves optimised, re-solves spread out (at most 3 a day). */
export function WeekPlan({ go }: { go: Go }) {
  const { app } = useApp();
  const [plan, setPlan] = useState<DsaPlan | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [renewing, setRenewing] = useState(false);
  const opener = useOpener(go);
  const load = useCallback(async (renew = false) => {
    setError(null);
    try { setPlan(await app.api.changeLearning({ action: "dsa_plan", renew }) as unknown as DsaPlan); } catch (e) { setError((e as Error).message); }
  }, [app]);
  useEffect(() => { void load(); }, [load]);
  if (error && !plan) return <ErrorNote message={error} />;
  if (!plan) return <Loading what="this week's plan" />;
  return (
    <section className="wp" aria-label="This week's plan">
      <header className="wp-head">
        <div>
          <h2 className="wp-title"><Target size={16} aria-hidden="true" /> This week</h2>
          <p className="meta">{plan.summary}</p>
        </div>
        <div className="wp-meta">
          <span className="tabular" aria-label={`${plan.done} of ${plan.total} done`}><b>{plan.done}</b> / {plan.total} done</span>
          <button type="button" className="btn btn--quiet btn--small" disabled={renewing}
            onClick={() => { setRenewing(true); void load(true).finally(() => setRenewing(false)); }}><RotateCcw size={13} aria-hidden="true" /> Make it again</button>
        </div>
      </header>
      {plan.weak.length > 0 && (
        <ul className="wp-weak">
          {plan.weak.map((w) => <li key={w.kind}><b>{w.label}</b> <span className="meta">{w.count}× in 2 weeks · {w.tip}</span></li>)}
        </ul>
      )}
      {(error || opener.error) && <ErrorNote message={(error || opener.error)!} />}
      <ol className="wp-days">
        {plan.days.map((d) => (
          <li key={d.date} className={`wp-day ${d.today ? "is-today" : ""} ${d.past ? "is-past" : ""}`}>
            <span className="wp-day__name">{d.today ? "Today" : day(d.date)}</span>
            {d.items.length === 0 ? <span className="meta">{d.past ? "" : "today's problem only"}</span> : (
              <ul className="wp-items">
                {d.items.map((i) => (
                  <li key={`${i.type}-${i.id}`} className={i.done ? "is-done" : ""}>
                    <span className={`wp-tag wp-tag--${i.type}`}>{PLAN_WORDS[i.type]}</span>
                    <button type="button" className="wp-open" disabled={opener.busy === i.id}
                      onClick={() => void opener.open(i.id, i.type !== "drill")}>{i.title}</button>
                    <span className="meta">{i.why}</span>
                    {i.done && <Check size={14} className="wp-check" aria-label="done" />}
                  </li>
                ))}
              </ul>
            )}
          </li>
        ))}
      </ol>
    </section>
  );
}
