/** Your day: what you are at, what comes, and the few things that you may want to do about it. Used on the phone (cloud/CloudPage.tsx) and on the Mac's Today page.
 *  It is planned by talking in the evening; everything here is also something that you can say. */
import { Check, ChevronDown, Flame, Leaf, ListPlus, Loader2, Moon, Plus, Repeat, Target, Trash2, Wand2 } from "lucide-react";
import { useEffect, useState, type CSSProperties, type FormEvent, type ReactNode } from "react";
import { Button } from "../components/ui";
import type { Habit, PlanAct, PlanDay, PlanItem, PlanState } from "./types";

const clock = (at: number) => new Date(at * 1000).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
export const long = (minutes: number) => {
  const h = Math.floor(minutes / 60), m = Math.round(minutes % 60);
  return h ? `${h} h${m ? ` ${m} min` : ""}` : `${m} min`;
};
const TINT: Record<PlanItem["kind"], string> = { focus: "#9fb6ff", move: "#8fe3b0", people: "#ffb27a", light: "#c9b2ff" };
const DAY = ["S", "M", "T", "W", "T", "F", "S"];

type Where = "now" | "day" | "make" | "todo" | "goal" | "daily";
interface Doing { busy: string; said: { where: Where; text: string; wrong?: boolean } | null; run: (where: Where, op: string, more?: Record<string, unknown>) => Promise<boolean> }

function useDoing(act: PlanAct): Doing {
  const [busy, setBusy] = useState("");
  const [said, setSaid] = useState<Doing["said"]>(null);
  const run = async (where: Where, op: string, more: Record<string, unknown> = {}) => {
    setBusy(`${op}:${String(more.id ?? "")}`);
    setSaid(null);
    try {
      const after = await act(op, more);
      setSaid(after.said ? { where, text: after.said } : null);
      return true;
    } catch (e) {
      setSaid({ where, text: (e as Error).message, wrong: true });
      return false;
    } finally { setBusy(""); }
  };
  return { busy, said, run };
}

function Told({ doing, where }: { doing: Doing; where: Where }) {
  if (doing.said?.where !== where) return null;
  return <p className={doing.said.wrong ? "error-text" : "dp-told"} role={doing.said.wrong ? "alert" : "status"}>{doing.said.text}</p>;
}

/** The one thing that counts right now. */
function Now({ day, now, doing }: { day: PlanDay; now: number; doing: Doing }) {
  const open = day.items.filter((x) => x.state === "open");
  const at = [...open].reverse().find((x) => x.at <= now && now < x.at + x.minutes * 60 + 900);
  const next = open.find((x) => x !== at && x.at > now);
  const total = day.items.length, done = day.items.filter((x) => x.state === "done").length;
  if (day.chill && !open.length) {
    return <section className="dp-now dp-now--calm" aria-label="Now"><p className="dp-now__label"><Leaf size={15} aria-hidden="true" /> Chill day</p><h2>Nothing to do</h2><p>I stay quiet, unless something cannot wait.</p><Told doing={doing} where="now" /></section>;
  }
  if (!total) return null;
  if (!open.length) {
    return <section className="dp-now dp-now--calm" aria-label="Now"><p className="dp-now__label"><Check size={15} aria-hidden="true" /> {done} of {total} done</p><h2>{done === total ? "That was all of it" : "Nothing is left for today"}</h2><p>The rest of the day is yours.</p><Told doing={doing} where="now" /></section>;
  }
  if (!at) {
    const shown = next ?? open[0]!, late = open.filter((x) => x.at + x.minutes * 60 + 900 <= now);
    return (
      <section className="dp-now" aria-label="Next" style={{ "--tint": TINT[shown.kind] } as CSSProperties}>
        <p className="dp-now__label">{next ? `Next, in ${long(Math.max(1, Math.round((next.at - now) / 60)))}` : "Still open"}</p>
        <h2>{shown.title}</h2>
        <p>{next ? `${clock(next.at)}, ${long(next.minutes)}` : "Its time is over. Shall I find another one?"}</p>
        {late.length > 0 && <div className="dp-now__acts"><button type="button" className="ph-pill" disabled={doing.busy !== ""} onClick={() => void doing.run("now", "late")}>Plan the rest again</button></div>}
        <Told doing={doing} where="now" />
      </section>
    );
  }
  const left = Math.round((at.at + at.minutes * 60 - now) / 60), share = Math.min(1, Math.max(0, (now - at.at) / (at.minutes * 60)));
  return (
    <section className="dp-now" aria-label="Now" style={{ "--tint": TINT[at.kind], "--share": share } as CSSProperties}>
      <p className="dp-now__label">Now<span>{left > 0 ? `${long(left)} left` : "Its time is over"}</span></p>
      <h2>{at.title}</h2>
      <div className="dp-bar" role="progressbar" aria-label="Time" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(share * 100)}><i /></div>
      <div className="dp-now__acts">
        <Button variant="primary" disabled={doing.busy !== ""} onClick={() => void doing.run("now", "done", { id: at.id })}>{doing.busy === `done:${at.id}` ? <Loader2 size={16} className="spin-when-motion" aria-hidden="true" /> : <Check size={17} aria-hidden="true" />} Done</Button>
        <button type="button" className="ph-pill" disabled={doing.busy !== ""} onClick={() => void doing.run("now", "more", { id: at.id })}>15 min more</button>
        <button type="button" className="ph-pill" disabled={doing.busy !== ""} onClick={() => void doing.run("now", "later", { id: at.id })}>Not now</button>
      </div>
      {next && <p className="dp-now__next">Then {clock(next.at)}, {next.title}</p>}
      <Told doing={doing} where="now" />
    </section>
  );
}

function Item({ x, today, open, onOpen, doing }: { x: PlanItem; today: boolean; open: boolean; onOpen: () => void; doing: Doing }) {
  const done = x.state === "done", moved = x.state === "moved";
  return (
    <li className={`dp-row ${done ? "is-done" : moved ? "is-moved" : ""}`} style={{ "--tint": TINT[x.kind], "--tall": Math.min(1, x.minutes / 120) } as CSSProperties}>
      <time dateTime={new Date(x.at * 1000).toISOString()}>{clock(x.at)}</time>
      <div className="dp-row__card">
        <button type="button" className="dp-row__name" aria-expanded={today && x.state === "open" ? open : undefined} disabled={!today || x.state !== "open"} onClick={onOpen}>
          <strong>{x.title}</strong><span>{moved ? (x.habit ? "Not today" : "Moved to tomorrow") : long(x.minutes)}{x.piece ? `, ${x.piece[0]} of ${x.piece[1]}` : ""}{x.habit && !moved && <Repeat size={12} aria-label="every day" />}</span>
        </button>
        {today && !moved && <button type="button" className="dp-tick" role="checkbox" aria-checked={done} aria-label={`Done: ${x.title}`} disabled={doing.busy !== ""} onClick={() => void doing.run("day", done ? "undo" : "done", { id: x.id })}><Check size={17} aria-hidden="true" /></button>}
        {open && today && x.state === "open" && <div className="dp-row__acts">
          <button type="button" className="ph-pill" disabled={doing.busy !== ""} onClick={() => void doing.run("day", "later", { id: x.id })}>Later today</button>
          <button type="button" className="ph-pill" disabled={doing.busy !== ""} onClick={() => void doing.run("day", "skip", { id: x.id })}>{x.habit ? "Not today" : "Tomorrow"}</button>
        </div>}
      </div>
    </li>
  );
}

/** Everything that has a time that day, yours and your calendar's, with a line where you are now. */
function Line({ day, today, now, doing }: { day: PlanDay; today: boolean; now: number; doing: Doing }) {
  const [open, setOpen] = useState("");
  const rows: { at: number; key: string; node: ReactNode }[] = [
    ...day.items.map((x) => ({ at: x.at, key: x.id, node: <Item key={x.id} x={x} today={today} open={open === x.id} onOpen={() => setOpen(open === x.id ? "" : x.id)} doing={doing} /> })),
    ...day.events.map((e) => ({ at: e.at, key: `e${e.at}${e.title}`, node: <li key={`e${e.at}${e.title}`} className="dp-row dp-row--event"><time dateTime={new Date(e.at * 1000).toISOString()}>{clock(e.at)}</time><div className="dp-row__card"><span className="dp-row__name"><strong>{e.title}</strong><span>Calendar, until {clock(e.until)}</span></span></div></li> })),
  ].sort((a, b) => a.at - b.at);
  if (!rows.length) return null;
  const here = rows.findIndex((r) => r.at > now), mark = <li key="now" className="dp-here" aria-label={`Now, ${clock(now)}`}><i aria-hidden="true" /></li>;
  const nodes = rows.map((r) => r.node);
  if (today) nodes.splice(here === -1 ? nodes.length : here, 0, mark);
  return <ol className="dp-line" aria-label={today ? "Today" : "Tomorrow"}>{nodes}</ol>;
}

/** Say or type the day in one go. */
function Make({ day, word, open, doing, changing, onDone }: { day: PlanDay; word: string; open: string[]; doing: Doing; changing: boolean; onDone: () => void }) {
  const [text, setText] = useState("");
  const go = async (op: string, more: Record<string, unknown> = {}) => { if (await doing.run("make", op, { day: day.day, ...more })) { setText(""); onDone(); } };
  return (
    <form className="dp-make" onSubmit={(e: FormEvent) => { e.preventDefault(); if (text.trim()) void go("tell", { text }); }}>
      <label htmlFor="dp-text">{changing ? "What should be different?" : `What do you want to get done ${word}?`}</label>
      <textarea id="dp-text" rows={2} value={text} maxLength={1500} placeholder={changing ? "Gym at seven, and no shopping" : "Assignment for two hours, gym at 6, call mom"} onChange={(e) => setText(e.target.value)} />
      {!changing && open.length > 0 && <p className="meta">Still open, and I take it along: {open.join(", ")}</p>}
      <div className="dp-make__acts">
        <Button type="submit" variant="primary" disabled={doing.busy !== "" || !text.trim()}>{doing.busy.startsWith("tell") ? <><Loader2 size={16} className="spin-when-motion" aria-hidden="true" /> Planning it</> : changing ? "Change it" : "Plan it"}</Button>
        {!changing && <button type="button" className="ph-pill" disabled={doing.busy !== ""} onClick={() => void go("suggest")}><Wand2 size={15} aria-hidden="true" /> You decide</button>}
        {!day.chill && <button type="button" className="ph-pill" disabled={doing.busy !== ""} onClick={() => void go("chill")}><Leaf size={15} aria-hidden="true" /> Chill day</button>}
      </div>
    </form>
  );
}

function Todo({ state, doing }: { state: PlanState; doing: Doing }) {
  const [title, setTitle] = useState("");
  const rows = state.todo.filter((t) => !t.planned);
  const add = async (e: FormEvent) => { e.preventDefault(); if (title.trim() && await doing.run("todo", "todo_add", { title })) setTitle(""); };
  return (
    <section aria-labelledby="dp-todo"><h2 className="dp-h" id="dp-todo">To do, one day{rows.length > 0 && <span>{rows.length}</span>}</h2>
      {rows.length > 0 && <ul className="dp-todo">{rows.map((t) => (
        <li key={t.id || t.title}><button type="button" className="dp-tick" aria-label={`Done: ${t.title}`} disabled={doing.busy !== "" || !t.id} onClick={() => void doing.run("todo", "todo_done", { id: t.id })}><Check size={17} aria-hidden="true" /></button>
          <span>{t.title}{t.due && <small>{new Date(`${t.due.slice(0, 10)}T12:00`).toLocaleDateString([], { day: "numeric", month: "short" })}</small>}</span></li>))}</ul>}
      <form className="dp-add" aria-label="New to-do" onSubmit={(e) => void add(e)}>
        <ListPlus size={18} aria-hidden="true" /><input aria-label="Something to do" placeholder="Something without a day yet" value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)} enterKeyHint="done" />
        <button type="submit" className="icon-btn" aria-label="Add" disabled={!title.trim() || doing.busy !== ""}><Plus size={19} aria-hidden="true" /></button>
      </form>
      <Told doing={doing} where="todo" />
    </section>
  );
}

const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const hhmm = (at: number | null) => (at === null ? "" : `${String(Math.floor(at / 60)).padStart(2, "0")}:${String(at % 60).padStart(2, "0")}`);

function HabitRow({ h, open, onOpen, doing }: { h: Habit; open: boolean; onOpen: () => void; doing: Doing }) {
  const change = (more: Record<string, unknown>) => void doing.run("daily", "habit_change", { id: h.id, ...more });
  return (
    <li className="dp-habit">
      <button type="button" className="dp-habit__name" aria-expanded={open} onClick={onOpen}>
        <span><strong>{h.title}</strong><small>{h.when[0]!.toUpperCase() + h.when.slice(1)}</small></span>
        <span className="dp-habit__week" role="img" aria-label={`The last 7 days: ${h.week.filter((d) => d.done).length} done`}>{h.week.map((d) => <i key={d.day} className={d.done ? "is-done" : d.on ? "" : "is-off"} />)}</span>
        <span className={`dp-habit__streak ${h.streak ? "" : "is-none"}`} aria-label={`${h.streak} in a row`}><Flame size={15} aria-hidden="true" />{h.streak}</span>
      </button>
      {open && <div className="dp-habit__set">
        <div className="dp-days" role="group" aria-label="On which days">{WEEKDAYS.map((name, i) => (
          <button key={name} type="button" aria-pressed={h.days.includes(i)} aria-label={name} disabled={doing.busy !== "" || (h.days.length === 1 && h.days[0] === i)} onClick={() => change({ days: h.days.includes(i) ? h.days.filter((d) => d !== i) : [...h.days, i] })}>{name[0]}</button>))}</div>
        <div className="dp-habit__more">
          <label>At <input type="time" key={h.at ?? "none"} defaultValue={hhmm(h.at)} disabled={doing.busy !== ""} onBlur={(e) => { if (e.target.value !== hhmm(h.at)) change({ at: e.target.value }); }} /></label>
          <button type="button" className="ph-pill" disabled={doing.busy !== ""} onClick={() => void doing.run("daily", "habit_drop", { id: h.id })}><Trash2 size={15} aria-hidden="true" /> Take it out</button>
        </div>
      </div>}
    </li>
  );
}

/** Gym, a walk: what stands in every plan by itself. */
function Daily({ habits, doing }: { habits: Habit[]; doing: Doing }) {
  const [text, setText] = useState("");
  const [open, setOpen] = useState("");
  const add = async (e: FormEvent) => { e.preventDefault(); if (text.trim() && await doing.run("daily", "habit_add", { text })) setText(""); };
  return (
    <section aria-labelledby="dp-daily"><h2 className="dp-h" id="dp-daily">Every day{habits.length > 0 && <span>{habits.length}</span>}</h2>
      {habits.length > 0 && <ul className="dp-habits">{habits.map((h) => <HabitRow key={h.id} h={h} open={open === h.id} onOpen={() => setOpen(open === h.id ? "" : h.id)} doing={doing} />)}</ul>}
      <form className="dp-add" aria-label="New daily thing" onSubmit={(e) => void add(e)}>
        <Repeat size={17} aria-hidden="true" /><input aria-label="Something you do every day" placeholder="Gym at 6, walk on weekdays" value={text} maxLength={200} onChange={(e) => setText(e.target.value)} enterKeyHint="done" />
        <button type="submit" className="icon-btn" aria-label="Add it" disabled={!text.trim() || doing.busy !== ""}><Plus size={19} aria-hidden="true" /></button>
      </form>
      <Told doing={doing} where="daily" />
    </section>
  );
}

/** The last seven days, and what you want from this week. */
function Week({ state, doing }: { state: PlanState; doing: Doing }) {
  const goal = state.goal, any = state.week.some((d) => d.planned);
  if (!any && !goal) return null;
  return (
    <section aria-labelledby="dp-week"><h2 className="dp-h" id="dp-week">Your week</h2>
      {goal && <button type="button" className={`dp-goal ${goal.done ? "is-done" : ""}`} role="checkbox" aria-checked={goal.done === true} disabled={doing.busy !== ""} onClick={() => void doing.run("goal", "goal_done", { yes: !goal.done })}><Target size={19} aria-hidden="true" /><span><small>{goal.done ? "Done" : "The one thing"}</small>{goal.text}</span><i className="dp-tick" aria-hidden="true"><Check size={17} /></i></button>}
      {any && <ol className="dp-week">{state.week.map((d) => {
        const on = new Date(`${d.day}T12:00`), what = d.chill && !d.all ? "chill day" : d.planned ? `${d.done} of ${d.all} done` : "no plan";
        return <li key={d.day} aria-label={`${on.toLocaleDateString([], { weekday: "long" })}: ${what}`}><span className={`dp-week__bar ${d.planned ? "" : "is-none"}`} style={{ "--share": d.all ? d.done / d.all : 0 } as CSSProperties}>{d.chill && !d.all ? <Leaf size={13} aria-hidden="true" /> : <i />}</span><small aria-hidden="true">{DAY[on.getDay()]}</small></li>;
      })}</ol>}
      <Told doing={doing} where="goal" />
    </section>
  );
}

/** `list`: with your to-do list; the Mac shows that beside it. */
export function DayPlan({ state, act, list = true }: { state: PlanState; act: PlanAct; list?: boolean }) {
  const doing = useDoing(act);
  const [now, setNow] = useState(() => Date.now() / 1000);
  const [which, setWhich] = useState<"today" | "tomorrow">(() => (!state.today.planned && new Date().getHours() >= 17 ? "tomorrow" : "today"));
  const [changing, setChanging] = useState(false);
  useEffect(() => { const id = window.setInterval(() => setNow(Date.now() / 1000), 20_000); return () => window.clearInterval(id); }, []);
  const day = state[which], today = which === "today", left = day.items.filter((x) => x.state === "open").length;
  const pick = (to: "today" | "tomorrow") => { setWhich(to); setChanging(false); };
  return (
    <div className="dp"><div className="dp-wide"><div className="dp-main">
      <div className="dp-pick" role="tablist" aria-label="Which day">{(["today", "tomorrow"] as const).map((w) => <button key={w} type="button" role="tab" aria-selected={which === w} onClick={() => pick(w)}>{w === "today" ? "Today" : "Tomorrow"}</button>)}</div>
      {today && day.planned && <Now day={day} now={now} doing={doing} />}
      {!today && day.chill && !day.items.length && <section className="dp-now dp-now--calm"><p className="dp-now__label"><Moon size={15} aria-hidden="true" /> Tomorrow</p><h2>Chill day</h2><p>Sleep in. I stay quiet, unless something cannot wait.</p></section>}
      <Told doing={doing} where="make" />
      {(!day.planned || changing) && <Make day={day} word={which} open={state.open} doing={doing} changing={changing} onDone={() => setChanging(false)} />}
      <Line day={day} today={today} now={now} doing={doing} />
      <Told doing={doing} where="day" />
      {day.planned && !changing && <div className="dp-more">
        {today && left > 0 && <button type="button" className="ph-pill" disabled={doing.busy !== ""} onClick={() => void doing.run("day", "late")}>I am running late</button>}
        {today && left > 1 && <button type="button" className="ph-pill" disabled={doing.busy !== ""} onClick={() => void doing.run("day", "easy")}>Make it lighter</button>}
        <button type="button" className="ph-pill" onClick={() => setChanging(true)}>Change it <ChevronDown size={15} aria-hidden="true" /></button>
      </div>}
    </div><div className="dp-side">
      {state.habits && <Daily habits={state.habits} doing={doing} />}
      {list && <Todo state={state} doing={doing} />}
      <Week state={state} doing={doing} />
    </div></div></div>
  );
}
