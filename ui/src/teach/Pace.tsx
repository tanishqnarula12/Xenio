// Pace (app/teacher/pace.py, 2026-12-25: "with that I will know my level of discipline and read my own patterns, how I am doing at DSA"):
// the score and what it is made of, when and how they practise, and where the pace leads. All of it from the coach's own record.
import { ArrowDownRight, ArrowUpRight, Eye, Gauge, Route, ThumbsUp, Wrench } from "lucide-react";
import { useState } from "react";
import type { DsaPace } from "../api/types";
import { ErrorNote, Loading } from "../components/ui";
import { useApp } from "../state/context";
import { href } from "../state/router";
import { useResource } from "../state/useResource";

const PART: Record<string, string> = { days: "Showing up", breaks: "No long breaks", own: "On your own", again: "Re-solving on time" };
const short = (day: string) => new Date(`${day}T12:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" });

/** The score as a three-quarter dial. */
function Dial({ score, level }: { score: number; level: string }) {
  const r = 58, whole = 2 * Math.PI * r, arc = whole * 0.75;
  return (
    <div className="pc-dial" role="img" aria-label={`Discipline ${score} out of 100: ${level}`}>
      <svg viewBox="0 0 140 140" aria-hidden="true">
        <circle cx="70" cy="70" r={r} className="pc-dial__track" strokeDasharray={`${arc} ${whole}`} transform="rotate(135 70 70)" />
        <circle cx="70" cy="70" r={r} className="pc-dial__fill" strokeDasharray={`${Math.max(0.1, (arc * score) / 100)} ${whole}`} transform="rotate(135 70 70)" />
      </svg>
      <div className="pc-dial__mid" aria-hidden="true"><strong className="tabular">{score}</strong><span>of 100</span></div>
    </div>
  );
}

interface Column { name: string; share: number; value: string; about: string; faint?: boolean }

/** One measure in a few columns, each with its number on it; more about one on hover or focus. */
function Columns({ title, note, bars }: { title: string; note: string; bars: Column[] }) {
  const [at, setAt] = useState<number | null>(null);
  const every = Math.ceil(bars.length / 7) > 1 ? 3 : 1;  // dates of many weeks would run into each other
  return (
    <figure className="rp-card pc-cols">
      <figcaption><h3>{title}</h3><p className="meta">{at === null ? note : bars[at]!.about}</p></figcaption>
      <ul onMouseLeave={() => setAt(null)}>
        {bars.map((b, i) => (
          <li key={`${b.name}${i}`} className={`${at === i ? "is-on" : ""} ${b.faint ? "is-faint" : ""}`} tabIndex={0} aria-label={b.about}
            onMouseEnter={() => setAt(i)} onFocus={() => setAt(i)} onBlur={() => setAt(null)}>
            <span className="pc-cols__plot" aria-hidden="true"><b className="tabular">{b.value}</b><i style={{ height: b.share > 0 ? `max(4px, calc((100% - 24px) * ${b.share.toFixed(3)}))` : 0, animationDelay: `${i * 25}ms` }} /></span>
            <span className="pc-cols__name" aria-hidden="true">{(bars.length - 1 - i) % every === 0 ? b.name : "\u00a0"}</span>
          </li>
        ))}
      </ul>
    </figure>
  );
}

/** When something with this much left is done, at so much a week. */
export function doneBy(left: number, week: number, today = new Date()): string {
  if (week <= 0) return "not at this pace";
  const weeks = left / week;
  if (weeks > 52 * 3) return `in about ${Math.round(weeks / 52)} years`;
  const day = new Date(today.getTime() + weeks * 7 * 86_400_000);
  return weeks < 9 ? day.toLocaleDateString(undefined, { day: "numeric", month: "long" }) : day.toLocaleDateString(undefined, { month: "long", year: "numeric" });
}

function Ahead({ p }: { p: DsaPace }) {
  const rates = [{ name: "Your pace", week: p.per_week }, { name: "1 a day", week: 7 }, { name: "2 a day", week: 14 }, { name: "3 a day", week: 21 }];
  const [pick, setPick] = useState(0);
  const week = rates[pick]!.week;
  const xp = pick === 0 || !p.per_week ? p.xp_per_week : (p.xp_per_week / p.per_week) * week;
  return (
    <section className="rp-card pc-ahead" aria-labelledby="pc-ahead-h">
      <div className="rp-card__head"><h3 id="pc-ahead-h"><Route size={15} aria-hidden="true" /> Where it takes you</h3>
        <div className="rp-seg" role="group" aria-label="Problems you would solve">
          {rates.map((r, i) => <button key={r.name} type="button" aria-pressed={i === pick} className={i === pick ? "is-on" : ""} onClick={() => setPick(i)}>{r.name}</button>)}
        </div></div>
      <p className="meta">{pick === 0 ? `You solve about ${p.per_week} new problems a week.` : `${week} new problems a week.`} Each line counts as if all of them came from there.</p>
      <ul aria-live="polite">
        {p.xp_left !== null && <li><span>Level {p.next_level}<span className="meta tabular">{p.xp_left} XP to go</span></span><strong>{doneBy(p.xp_left, xp)}</strong></li>}
        {p.left.map((x) => <li key={x.name}><span>{x.name}<span className="meta tabular">{x.left} left</span></span><strong>{doneBy(x.left, week)}</strong></li>)}
      </ul>
    </section>
  );
}

export function PaceView({ p }: { p: DsaPace }) {
  if (!p.started) return (
    <section className="rp-card pc-none"><Gauge size={22} aria-hidden="true" /><h3>Your pace starts with your first solve</h3>
      <p className="meta">After five days XENIO can tell how steady you are, when you work best and where that takes you.</p></section>
  );
  const most = Math.max(1, ...p.weeks.map((w) => w.solved));
  const sent = p.hours.reduce((n, h) => n + h.sent, 0), top = Math.max(1, ...p.hours.map((h) => h.sent));
  return (
    <div className="rp pc">
      <section className="rp-card pc-top" aria-label="Your discipline">
        {p.score === null ? (
          <div className="pc-early"><h3>Too early for a score</h3>
            <p className="meta">{p.days_needed} more day{p.days_needed === 1 ? "" : "s"} on the record and it shows here.</p></div>
        ) : (
          <div className="pc-score">
            <Dial score={p.score} level={p.level} />
            <div><h3>{p.level}</h3>
              <p className="meta">Your last {p.window} days{p.change !== null && (p.change === 0 ? ", the same as a week ago" : "")}</p>
              {!!p.change && <p className={`rp-delta ${p.change > 0 ? "is-up" : "is-down"}`}>{p.change > 0 ? <ArrowUpRight size={12} aria-hidden="true" /> : <ArrowDownRight size={12} aria-hidden="true" />}{p.change > 0 ? "Up" : "Down"} {Math.abs(p.change)} on a week ago</p>}
            </div>
          </div>
        )}
        <dl className="pc-parts">
          {p.parts.map((x) => (
            <div key={x.key}><dt>{PART[x.key] ?? x.key}</dt><dd className="tabular">{x.score}</dd>
              <dd className="pc-parts__track" aria-hidden="true"><i style={{ width: `${x.score}%` }} /></dd>
              <dd className="pc-parts__text meta">{x.text}</dd></div>
          ))}
        </dl>
        {p.next && <p className="pc-next"><strong>What would help most</strong> {p.next}</p>}
      </section>

      <div className="pc-charts">
        <Columns title="Week by week" note="Problems done, re-solves included" bars={p.weeks.map((w, i) => ({
          name: i === p.weeks.length - 1 ? "Now" : short(w.from), share: w.solved / most, value: String(w.solved), faint: i === p.weeks.length - 1,
          about: `Week of ${short(w.from)}: ${w.solved} done, goal met on ${w.days} day${w.days === 1 ? "" : "s"}` }))} />
        <Columns title="Days of the week" note="How often you met your goal" bars={p.weekday.map((d) => ({
          name: d.name, share: d.of ? d.met / d.of : 0, value: d.of ? `${d.met}/${d.of}` : "", about: d.of ? `${d.name}: goal met on ${d.met} of ${d.of}` : `${d.name}: none yet` }))} />
        <Columns title="Time of day" note={`${sent} submission${sent === 1 ? "" : "s"}`} bars={p.hours.map((h) => ({
          name: h.name[0]!.toUpperCase() + h.name.slice(1), share: h.sent / top, value: String(h.sent),
          about: h.sent ? `${h.name[0]!.toUpperCase() + h.name.slice(1)}: ${h.sent} sent, ${h.passed} passed` : `Nothing sent in the ${h.name}` }))} />
      </div>

      <section className="rp-card" aria-labelledby="pc-pat-h">
        <div className="rp-card__head"><h3 id="pc-pat-h">Your patterns</h3></div>
        {p.patterns.length ? (
          <ul className="pc-patterns">
            {p.patterns.map((x) => {
              const Icon = x.good === true ? ThumbsUp : x.good === false ? Wrench : Eye;
              return <li key={x.title}><Icon size={15} className={x.good === true ? "is-good" : x.good === false ? "is-fix" : ""} aria-label={x.good === true ? "Going well" : x.good === false ? "To work on" : "Good to know"} />
                <div><strong>{x.title}</strong><p className="meta">{x.text}</p></div></li>;
            })}
          </ul>
        ) : <p className="meta">Nothing stands out yet. XENIO says a pattern only when enough days are behind it.</p>}
      </section>

      <Ahead p={p} />
    </div>
  );
}

export function Pace() {
  const { app } = useApp();
  const pace = useResource((s) => app.api.dsaPace(s), ["learning"], []);
  if (!pace.data) return pace.error ? <ErrorNote message={pace.error} /> : <Loading what="your pace" />;
  return <PaceView p={pace.data} />;
}

/** In the chat, after "what's my DSA pace": the score, and the page one click away. */
export function DsaPaceCard() {
  const { app } = useApp();
  const pace = useResource((s) => app.api.dsaPace(s), ["learning"], []);
  const p = pace.data;
  if (!p) return pace.error ? <ErrorNote message={pace.error} /> : <Loading what="your pace" />;
  return (
    <section className="rp-card-chat pc-card" aria-label="Your DSA pace">
      {p.started && p.score !== null && <div className="pc-score"><Dial score={p.score} level={p.level} />
        <ul>{p.parts.map((x) => <li key={x.key}><span>{PART[x.key] ?? x.key}</span><b className="tabular">{x.score}</b></li>)}</ul></div>}
      <a className="btn btn--quiet" href={href("practice", "pace")}><Gauge size={14} aria-hidden="true" /> Open Pace</a>
    </section>
  );
}
