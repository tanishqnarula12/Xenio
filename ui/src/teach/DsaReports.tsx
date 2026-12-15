import { AlertTriangle, ArrowDownRight, ArrowUpRight, CalendarRange, Check, ClipboardCheck, Clock, Flame, Lightbulb, Minus, Play, RotateCcw, Target, TrendingUp, X } from "lucide-react";
import { useEffect, useState } from "react";
import type { DsaPeriod, DsaReport, DsaTest } from "../api/types";
import { ErrorNote, Loading } from "../components/ui";
import { useApp } from "../state/context";
import { href } from "../state/router";
import { useResource } from "../state/useResource";

/**
 * The coach's reports (2026-12-08: "complete analysis of each and everything, weekly and monthly, so I can improve", and "a
 * weekly test based on whatever I have done"). Everything shown comes from the record: solves, every submission's verdict,
 * time on screen, hints, solutions seen. Charts: one measure each, one axis, a hover note per bar.
 */

export function minutesText(m: number): string {
  if (m < 60) return `${m} min`;
  return `${Math.floor(m / 60)} h ${m % 60 ? `${m % 60} min` : ""}`.trim();
}

function Delta({ now, before, unit = "", invert = false }: { now: number | null; before: number | null; unit?: string; invert?: boolean }) {
  if (now === null || before === null) return <span className="rp-delta">no earlier data</span>;
  const d = now - before;
  if (d === 0) return <span className="rp-delta"><Minus size={12} aria-hidden="true" /> same as before</span>;
  const good = invert ? d < 0 : d > 0;
  return (
    <span className={`rp-delta ${good ? "is-up" : "is-down"}`}>
      {d > 0 ? <ArrowUpRight size={12} aria-hidden="true" /> : <ArrowDownRight size={12} aria-hidden="true" />}
      {d > 0 ? "+" : "−"}{Math.abs(d)}{unit} vs before
    </span>
  );
}

function Tile({ label, value, children, icon: Icon }: { label: string; value: string; children?: React.ReactNode; icon: typeof Check }) {
  return (
    <div className="rp-tile">
      <p className="rp-tile__label"><Icon size={14} aria-hidden="true" /> {label}</p>
      <p className="rp-tile__value tabular">{value}</p>
      {children}
    </div>
  );
}

/** One measure per day as thin bars from the baseline; hover (or focus) a bar for its day and value. */
function Bars({ days, pick, label, unit }: { days: DsaReport["daily"]; pick: (d: DsaReport["daily"][number]) => number; label: string; unit: (n: number) => string }) {
  const [at, setAt] = useState<number | null>(null);
  const values = days.map(pick);
  const max = Math.max(1, ...values);
  const W = 100, H = 40, gap = days.length > 10 ? 0.6 : 2.4;
  const bw = (W - gap * (days.length - 1)) / days.length;
  const total = values.reduce((a, b) => a + b, 0);
  const weekday = (d: string) => new Date(`${d}T12:00:00`).toLocaleDateString(undefined, { weekday: "short" });
  const short = (d: string) => new Date(`${d}T12:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" });
  return (
    <figure className="rp-chart">
      <figcaption className="rp-chart__head"><span>{label}</span><span className="meta tabular">{unit(total)} in all · most {unit(max === 1 && total === 0 ? 0 : Math.max(...values))}</span></figcaption>
      <div className="rp-chart__plot" onMouseLeave={() => setAt(null)}>
        <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" role="img" aria-label={`${label}: ${days.map((d, i) => `${short(d.day)} ${unit(values[i]!)}`).join(", ")}`}>
          <line x1="0" x2={W} y1={H - 0.2} y2={H - 0.2} className="rp-chart__base" />
          <line x1="0" x2={W} y1={H / 2} y2={H / 2} className="rp-chart__grid" />
          {days.map((d, i) => {
            const h = values[i]! ? Math.max(1.2, (values[i]! / max) * (H - 2)) : 0;
            const x = i * (bw + gap);
            return (
              <g key={d.day} onMouseEnter={() => setAt(i)}>
                <rect x={x - gap / 2} y={0} width={bw + gap} height={H} fill="transparent" />
                {h > 0 && <path className={`rp-bar ${at === i ? "is-on" : ""}`} style={{ animationDelay: `${i * 18}ms` }}
                  d={`M${x},${H} L${x},${H - h + Math.min(1.2, h)} Q${x},${H - h} ${x + Math.min(1.2, bw / 2)},${H - h} L${x + bw - Math.min(1.2, bw / 2)},${H - h} Q${x + bw},${H - h} ${x + bw},${H - h + Math.min(1.2, h)} L${x + bw},${H} Z`} />}
              </g>
            );
          })}
        </svg>
        {at !== null && (
          <div className="rp-tip" style={{ left: `${((at + 0.5) / days.length) * 100}%` }} role="status">
            <strong>{short(days[at]!.day)}</strong> · {unit(values[at]!)}
          </div>
        )}
      </div>
      <div className="rp-chart__axis" aria-hidden="true" style={{ gridTemplateColumns: `repeat(${days.length}, 1fr)` }}>
        {days.map((d, i) => <span key={d.day}>{days.length <= 7 ? weekday(d.day) : i % 5 === 0 || i === days.length - 1 ? short(d.day) : ""}</span>)}
      </div>
    </figure>
  );
}

function TestCard({ test, onChange }: { test: DsaTest | null; onChange: () => void }) {
  const { app } = useApp();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [left, setLeft] = useState(test?.seconds_left ?? null);
  useEffect(() => setLeft(test?.seconds_left ?? null), [test?.seconds_left]);
  useEffect(() => {
    if (left === null) return;
    const t = setInterval(() => setLeft((n) => (n === null ? null : Math.max(0, n - 1))), 1000);
    return () => clearInterval(t);
  }, [left === null]); // eslint-disable-line react-hooks/exhaustive-deps
  const act = async (payload: Record<string, unknown>, open = false) => {
    setBusy(true); setError(null);
    try {
      const out = await app.api.changeLearning(payload) as unknown as { test?: DsaTest };
      onChange();
      const first = out.test?.problems.find((p) => p.status === "open") ?? out.test?.problems[0];
      if (open && first) window.location.hash = href("practice", String(first.id));
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <section className="rp-card rp-test" aria-labelledby="rp-test-h">
      <div className="rp-card__head">
        <h3 id="rp-test-h"><ClipboardCheck size={16} aria-hidden="true" /> Weekly test</h3>
        {test && <span className="meta">{test.week}</span>}
      </div>
      {!test ? (
        <>
          <p>Problems aimed at the ideas that went worst this week, in interview mode: timed, no hints, full screen, and leaving the window counts against you.</p>
          <button type="button" className="btn btn--primary" disabled={busy} onClick={() => void act({ action: "dsa_test" })}>
            {busy ? <><span className="px-spinner" aria-hidden="true" /> Writing your test (about a minute)…</> : <><Target size={14} aria-hidden="true" /> Make this week's test</>}
          </button>
        </>
      ) : (
        <>
          <p className="meta">Focus: {test.focus.join(", ")} · {test.minutes} minutes in all</p>
          <ul className="rp-test__list">
            {test.problems.map((p) => (
              <li key={p.id}>
                {p.status === "solved" ? <Check size={15} className="px-st--solved" aria-label="Solved" /> : p.status === "revealed" ? <X size={15} className="rp-bad" aria-label="Gave up" /> : <span className="px-st" aria-hidden="true" />}
                <a href={href("practice", String(p.id))}>{p.title}</a>
                <span className={`px-level px-level--${p.level.toLowerCase()}`}>{p.level}</span>
              </li>
            ))}
          </ul>
          {test.finished ? (
            <p className={`rp-score ${test.score >= 67 ? "is-ok" : test.score >= 34 ? "is-mid" : "is-low"}`}><strong className="tabular">{test.score}%</strong> · {test.solved} of {test.total} solved. Revise the ones you missed below.</p>
          ) : test.started ? (
            <p className="rp-live"><Clock size={14} aria-hidden="true" /> <strong className="tabular">{left !== null ? `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}` : "—"}</strong> left · {test.solved} of {test.total} solved</p>
          ) : (
            <button type="button" className="btn btn--primary" disabled={busy} onClick={() => void act({ action: "dsa_test_start", id: test.id }, true)}><Play size={14} aria-hidden="true" /> Start the test</button>
          )}
        </>
      )}
      {error && <ErrorNote message={error} />}
    </section>
  );
}

function Levels({ now }: { now: DsaPeriod }) {
  const total = Math.max(1, now.solved);
  return (
    <div className="rp-levels">
      {(["Easy", "Medium", "Hard"] as const).map((l) => (
        <div key={l} className="rp-level">
          <div className="rp-level__row"><span className={`px-level px-level--${l.toLowerCase()}`}>{l}</span><strong className="tabular">{now.by_level[l]}</strong>
            <span className="meta tabular">{now.avg_minutes[l] !== undefined ? `avg ${now.avg_minutes[l]} min` : ""}</span></div>
          <div className="rp-level__track"><span className={`rp-level__fill rp-level__fill--${l.toLowerCase()}`} style={{ width: `${(now.by_level[l] / total) * 100}%` }} /></div>
        </div>
      ))}
    </div>
  );
}

export function DsaReports({ initial = "week" }: { initial?: "week" | "month" }) {
  const { app } = useApp();
  const [period, setPeriod] = useState<"week" | "month">(initial);
  const report = useResource((s) => app.api.dsaReport(period, s), ["learning"], [period]);
  const r = report.data;
  if (!r) return report.error ? <ErrorNote message={report.error} /> : <Loading what="your report" />;
  const { now, before } = r;
  const range = `${new Date(`${r.from}T12:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" })} – ${new Date(`${r.to}T12:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" })}`;
  const verdicts = [["Accepted", now.verdicts.accepted, "ok"], ["Wrong answer", now.verdicts.wrong, "bad"], ["Too slow", now.verdicts.time, "bad"], ["Crashed", now.verdicts.error, "bad"]] as const;
  return (
    <div className="rp">
      <div className="rp-top">
        <div className="rp-seg" role="tablist" aria-label="Report period">
          {(["week", "month"] as const).map((p) => (
            <button key={p} type="button" role="tab" aria-selected={period === p} className={period === p ? "is-on" : ""} onClick={() => setPeriod(p)}>{p === "week" ? "This week" : "This month"}</button>
          ))}
        </div>
        <span className="meta"><CalendarRange size={13} aria-hidden="true" /> {range} · compared with the {period} before</span>
      </div>

      <div className="rp-tiles">
        <Tile label="Solved" value={String(now.solved)} icon={Check}><Delta now={now.solved} before={before.solved} /></Tile>
        <Tile label="XP earned" value={String(now.xp)} icon={TrendingUp}><Delta now={now.xp} before={before.xp} /></Tile>
        <Tile label="Time coding" value={minutesText(now.minutes)} icon={Clock}><Delta now={now.minutes} before={before.minutes} unit=" min" /></Tile>
        <Tile label="Acceptance" value={now.acceptance === null ? "—" : `${now.acceptance}%`} icon={Target}>
          <span className="rp-delta">{now.submissions} submission{now.submissions === 1 ? "" : "s"}</span></Tile>
        <Tile label="First-try solves" value={String(now.first_try)} icon={Flame}><Delta now={now.first_try} before={before.first_try} /></Tile>
        <Tile label="Active days" value={`${now.active_days}/${r.daily.length}`} icon={CalendarRange}><span className="rp-delta">streak {r.streak.current} · best {r.streak.best}</span></Tile>
      </div>

      <div className="rp-grid">
        <section className="rp-card"><Bars days={r.daily} pick={(d) => d.solved} label="Problems solved per day" unit={(n) => `${n} solved`} /></section>
        <section className="rp-card"><Bars days={r.daily} pick={(d) => d.minutes} label="Minutes coding per day" unit={(n) => minutesText(n)} /></section>
      </div>

      <div className="rp-grid rp-grid--3">
        <section className="rp-card" aria-labelledby="rp-lv-h">
          <div className="rp-card__head"><h3 id="rp-lv-h">By difficulty</h3></div>
          <Levels now={now} />
        </section>
        <section className="rp-card" aria-labelledby="rp-vd-h">
          <div className="rp-card__head"><h3 id="rp-vd-h">Submissions</h3><span className="meta tabular">{now.submissions}</span></div>
          <ul className="rp-verdicts">
            {verdicts.map(([name, n, tone]) => (
              <li key={name}><span className={`rp-dot rp-dot--${tone}`} aria-hidden="true" />{name}<strong className="tabular">{n}</strong></li>
            ))}
          </ul>
          <p className="meta">{now.hinted} solved with hints · {now.revealed} solution{now.revealed === 1 ? "" : "s"} seen · {now.explained} explained back · {now.interviews} interview pass{now.interviews === 1 ? "" : "es"}</p>
        </section>
        <TestCard test={r.test} onChange={report.reload} />
      </div>

      <div className="rp-grid">
        <section className="rp-card" aria-labelledby="rp-strong-h">
          <div className="rp-card__head"><h3 id="rp-strong-h"><TrendingUp size={15} aria-hidden="true" /> Going well</h3></div>
          {r.strong.length ? <ul className="rp-topics">{r.strong.map((t) => <li key={t.name}><span>{t.name}</span><span className="meta tabular">{t.solved} solved{t.fails ? ` · ${t.fails} failed tries` : ""}</span></li>)}</ul>
            : <p className="meta">Solve a few problems and your strongest ideas show here.</p>}
        </section>
        <section className="rp-card" aria-labelledby="rp-weak-h">
          <div className="rp-card__head"><h3 id="rp-weak-h"><AlertTriangle size={15} aria-hidden="true" /> Needs work</h3></div>
          {r.weak.length ? <ul className="rp-topics">{r.weak.map((t) => <li key={t.name}><span>{t.name}</span><span className="meta tabular">{t.fails} failed tries{t.revealed ? ` · ${t.revealed} gave up` : ""}{t.hinted ? ` · ${t.hinted} hinted` : ""}</span></li>)}</ul>
            : <p className="meta">Nothing stands out as weak in this period.</p>}
        </section>
      </div>

      <section className="rp-card" aria-labelledby="rp-mist-h">
        <div className="rp-card__head"><h3 id="rp-mist-h"><RotateCcw size={15} aria-hidden="true" /> Revise these: what went wrong</h3><span className="meta tabular">{r.mistakes.length}</span></div>
        {r.mistakes.length ? (
          <ul className="rp-mistakes">
            {r.mistakes.map((m) => (
              <li key={m.id}>
                <div className="rp-mistakes__what">
                  <a href={href("practice", String(m.id))}>{m.title}</a>
                  <span className={`px-level px-level--${m.level.toLowerCase()}`}>{m.level}</span>
                  <span className="meta">{m.concept}</span>
                </div>
                <p className="meta">{m.what.join(" · ")}{m.status === "solved" ? " · solved in the end" : ""}</p>
                {m.feedback && <p className="rp-feedback">{m.feedback}</p>}
              </li>
            ))}
          </ul>
        ) : <p className="meta">No failed submissions or given-up problems in this period.</p>}
      </section>

      {r.advice.length > 0 && (
        <section className="rp-card rp-advice" aria-labelledby="rp-adv-h">
          <div className="rp-card__head"><h3 id="rp-adv-h"><Lightbulb size={15} aria-hidden="true" /> What to do next</h3></div>
          <ul>{r.advice.map((a) => <li key={a}>{a}</li>)}</ul>
        </section>
      )}
    </div>
  );
}

/** The report as a card in the chat (2026-12-13: "tell me my DSA report"): the headline numbers, and the full page one click away. */
export function DsaReportCard({ period }: { period: "week" | "month" }) {
  const { app } = useApp();
  const report = useResource((s) => app.api.dsaReport(period, s), ["learning"], [period]);
  const r = report.data;
  if (!r) return report.error ? <ErrorNote message={report.error} /> : <Loading what="your report" />;
  const { now, before } = r;
  const diff = now.solved - before.solved;
  const tiles: [string, string, string][] = [
    ["Solved", String(now.solved), before.solved || now.solved ? `${diff > 0 ? "+" : ""}${diff} vs last ${period}` : ""],
    ["Practice", minutesText(now.minutes), `${now.active_days} day${now.active_days === 1 ? "" : "s"}`],
    ["Accepted", now.acceptance === null ? "–" : `${now.acceptance}%`, `${now.submissions} submission${now.submissions === 1 ? "" : "s"}`],
    ["Streak", `${r.streak.current} day${r.streak.current === 1 ? "" : "s"}`, r.streak.at_risk ? "needs a solve today" : ""],
  ];
  return (
    <section className="rp-card-chat" aria-label={`Your DSA report, this ${period}`}>
      <div className="rp-card-chat__tiles">
        {tiles.map(([label, value, sub]) => (
          <div key={label} className="rp-card-chat__tile"><span className="meta">{label}</span><b className="tabular">{value}</b>{sub && <span className="meta">{sub}</span>}</div>
        ))}
      </div>
      {(r.strong.length > 0 || r.weak.length > 0) && (
        <p className="meta">{r.strong.length > 0 && <>Strong: {r.strong.slice(0, 2).map((t) => t.name).join(", ")}. </>}
          {r.weak.length > 0 && <>Revise: {r.weak.slice(0, 2).map((t) => t.name).join(", ")}.</>}</p>
      )}
      <a className="btn btn--quiet" href={href("practice", period === "month" ? "reports-month" : "reports")}><TrendingUp size={14} aria-hidden="true" /> Open the full report</a>
    </section>
  );
}
