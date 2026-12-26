/** Your day: what you are at, what comes, and the few things that you may want to do about it. Used on the phone (cloud/CloudPage.tsx) and on the Mac (MyDayPage.tsx).
 *  It is planned by talking in the evening; everything here is also something that you can say. */
import { Check, Flame, Leaf, Loader2, Minus, Moon, Pencil, Plus, Repeat, Target, Trash2, Undo2, Wand2, X } from "lucide-react";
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

type Where = "now" | "list" | "edit" | "say" | "often" | "todo" | "goal" | "daily";
interface Doing { busy: string; said: { where: Where; text: string; wrong?: boolean; undo?: string } | null; run: (where: Where, op: string, more?: Record<string, unknown>) => Promise<PlanState | null>; clear: () => void }

function useDoing(act: PlanAct): Doing {
  const [busy, setBusy] = useState("");
  const [said, setSaid] = useState<Doing["said"]>(null);
  const run = async (where: Where, op: string, more: Record<string, unknown> = {}) => {
    setBusy(`${op}:${String(more.id ?? "")}`);
    setSaid(null);
    try {
      const after = await act(op, more);
      setSaid(after.said ? { where, text: after.said, undo: after.undo } : null);
      return after;
    } catch (e) {
      setSaid({ where, text: (e as Error).message, wrong: true });
      return null;
    } finally { setBusy(""); }
  };
  return { busy, said, run, clear: () => setSaid(null) };
}

/** What came of your last press, where you pressed. `wrong`: only when it did not work; `fine`: only when it did. */
function Told({ doing, where, wrong, fine, day }: { doing: Doing; where: Where; wrong?: boolean; fine?: boolean; day?: string }) {
  const s = doing.said;
  if (s?.where !== where || (wrong && !s.wrong) || (fine && s.wrong)) return null;
  return <p className={s.wrong ? "dp-told error-text" : "dp-told"} role={s.wrong ? "alert" : "status"}>{s.text}{s.undo && s.undo === day && <button type="button" className="ph-pill" disabled={doing.busy !== ""} onClick={() => void doing.run(where, "restore", { day: s.undo })}><Undo2 size={15} aria-hidden="true" /> Undo</button>}</p>;
}

/** What you are at right now, by the plan. Everything else stands in the list. */
function Now({ day, now, doing }: { day: PlanDay; now: number; doing: Doing }) {
  const open = day.items.filter((x) => x.state === "open"), total = day.items.length, done = day.items.filter((x) => x.state === "done").length;
  if (day.chill && !open.length) return <section className="dp-now dp-now--calm" aria-label="Now"><p className="dp-now__label"><Leaf size={15} aria-hidden="true" /> Chill day</p><h2>Nothing to do</h2><p>I stay quiet, unless something cannot wait.</p></section>;
  if (!total) return null;
  if (!open.length) return <section className="dp-now dp-now--calm" aria-label="Now"><p className="dp-now__label"><Check size={15} aria-hidden="true" /> {done} of {total} done</p><h2>{done === total ? "That was all of it" : "Nothing is left for today"}</h2><p>The rest of the day is yours.</p></section>;
  const at = [...open].reverse().find((x) => x.at <= now && now < x.at + x.minutes * 60 + 900);
  if (!at) return null;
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
      <Told doing={doing} where="now" />
    </section>
  );
}

const hhmm = (at: number | null) => (at === null ? "" : `${String(Math.floor(at / 60)).padStart(2, "0")}:${String(at % 60).padStart(2, "0")}`);
const time = (at: number) => { const d = new Date(at * 1000); return hhmm(d.getHours() * 60 + d.getMinutes()); };

/** Its name, its time and how long; or out with it. Opens in the row itself. */
function Edit({ x, day, today, doing, onClose }: { x: PlanItem; day: string; today: boolean; doing: Doing; onClose: () => void }) {
  const [title, setTitle] = useState(x.title), [at, setAt] = useState(time(x.at)), [minutes, setMinutes] = useState(x.minutes);
  const run = async (op: string, more: Record<string, unknown> = {}) => { if (await doing.run("edit", op, { day, id: x.id, ...more })) onClose(); };
  const save = (e: FormEvent) => {
    e.preventDefault();
    const more = { ...(title.trim() && title !== x.title ? { title } : {}), ...(at && at !== time(x.at) ? { at } : {}), ...(minutes !== x.minutes ? { minutes } : {}) };
    if (Object.keys(more).length) void run("edit", more); else onClose();
  };
  return (
    <form className="dp-edit" aria-label={`Change ${x.title}`} onSubmit={save}>
      <label className="dp-edit__name"><span>What</span><input value={title} maxLength={80} onChange={(e) => setTitle(e.target.value)} enterKeyHint="done" /></label>
      <div className="dp-edit__two">
        <label><span>Starts</span><input type="time" value={at} onChange={(e) => setAt(e.target.value)} /></label>
        <div role="group" aria-label="How long"><span>Takes</span><div className="dp-step">
          <button type="button" aria-label="15 minutes less" disabled={minutes <= 15} onClick={() => setMinutes(Math.max(15, minutes - 15))}><Minus size={17} aria-hidden="true" /></button>
          <output>{long(minutes)}</output>
          <button type="button" aria-label="15 minutes more" disabled={minutes >= 600} onClick={() => setMinutes(minutes + 15)}><Plus size={17} aria-hidden="true" /></button></div></div>
      </div>
      <div className="dp-edit__acts">
        <Button type="submit" variant="primary" disabled={doing.busy !== ""}>{doing.busy.startsWith("edit") ? <Loader2 size={16} className="spin-when-motion" aria-hidden="true" /> : null} Save</Button>
        {!x.habit && <button type="button" className="ph-pill" disabled={doing.busy !== ""} onClick={() => void run("other_day")}>{today ? "Tomorrow" : "Do it today"}</button>}
        <button type="button" className="ph-pill dp-edit__out" disabled={doing.busy !== ""} onClick={() => void run("remove")}><Trash2 size={16} aria-hidden="true" /> {x.habit ? "Not this day" : "Delete"}</button>
      </div>
      <Told doing={doing} where="edit" wrong />
    </form>
  );
}

function Item({ x, day, today, open, onOpen, doing }: { x: PlanItem; day: string; today: boolean; open: boolean; onOpen: () => void; doing: Doing }) {
  const done = x.state === "done", moved = x.state === "moved";
  const what = <><strong>{x.title}</strong><span>{moved ? (x.habit ? "Not today" : "Goes to tomorrow") : long(x.minutes)}{x.piece ? `, ${x.piece[0]} of ${x.piece[1]}` : ""}{x.habit && !moved && <Repeat size={12} aria-label="every day" />}</span></>;
  return (
    <li className={`dp-row ${done ? "is-done" : moved ? "is-moved" : ""} ${open ? "is-open" : ""}`} style={{ "--tint": TINT[x.kind], "--tall": Math.min(1, x.minutes / 120) } as CSSProperties}>
      <time dateTime={new Date(x.at * 1000).toISOString()}>{moved ? "" : clock(x.at)}</time>
      <div className="dp-row__card">
        {x.state === "open" ? <button type="button" className="dp-row__name" aria-expanded={open} onClick={onOpen}>{what}</button> : <span className="dp-row__name">{what}</span>}
        <div className="dp-row__side">
          {x.state === "open" && <button type="button" className="dp-pen" aria-label={`Change or delete: ${x.title}`} aria-expanded={open} onClick={onOpen}>{open ? <X size={17} aria-hidden="true" /> : <Pencil size={16} aria-hidden="true" />}</button>}
          {today && !moved && <button type="button" className="dp-tick" role="checkbox" aria-checked={done} aria-label={`Done: ${x.title}`} disabled={doing.busy !== ""} onClick={() => void doing.run("list", done ? "undo" : "done", { id: x.id })}><Check size={17} aria-hidden="true" /></button>}
        </div>
        {open && x.state === "open" && <Edit x={x} day={day} today={today} doing={doing} onClose={onOpen} />}
      </div>
    </li>
  );
}

/** Everything that has a time that day, yours and your calendar's, with a line where you are now. */
function Line({ day, today, now, doing }: { day: PlanDay; today: boolean; now: number; doing: Doing }) {
  const [open, setOpen] = useState("");
  const rows: { at: number; node: ReactNode }[] = [
    ...day.items.map((x) => ({ at: x.at, node: <Item key={x.id} x={x} day={day.day} today={today} open={open === x.id} onOpen={() => setOpen((o) => (o === x.id ? "" : x.id))} doing={doing} /> })),
    ...day.events.map((e) => ({ at: e.at, node: <li key={`e${e.at}${e.title}`} className="dp-row dp-row--event"><time dateTime={new Date(e.at * 1000).toISOString()}>{clock(e.at)}</time><div className="dp-row__card"><span className="dp-row__name"><strong>{e.title}</strong><span>Calendar, until {clock(e.until)}</span></span></div></li> })),
  ].sort((a, b) => a.at - b.at);
  if (!rows.length) return null;
  const here = rows.findIndex((r) => r.at > now), mark = <li key="now" className="dp-here" aria-label={`Now, ${clock(now)}`}><i aria-hidden="true" /></li>;
  const nodes = rows.map((r) => r.node);
  if (today) nodes.splice(here === -1 ? nodes.length : here, 0, mark);
  return <ol className="dp-line" aria-label={today ? "Today" : "Tomorrow"}>{nodes}</ol>;
}

/** The one place where you write, for everything: a whole day, one more thing, a change, or something for every day. */
function Say({ day, word, empty, open, doing, onDay }: { day: PlanDay; word: string; empty: boolean; open: string[]; doing: Doing; onDay: (day: string | undefined, wasEmpty: boolean) => void }) {
  const [text, setText] = useState("");
  const go = async (op: string, more: Record<string, unknown> = {}) => { const after = await doing.run("say", op, { day: day.day, ...more }); if (after) { setText(""); onDay(after.day, empty); } };
  return (
    <form className={`dp-say ${empty ? "" : "dp-say--small"}`} onSubmit={(e: FormEvent) => { e.preventDefault(); if (text.trim()) void go("tell", { text }); }}>
      <label htmlFor="dp-text">{empty ? `What do you want to do ${word}?` : "Add or change something"}</label>
      {empty && <p className="meta">Write it as it comes. I take it apart and give everything its time.</p>}
      <textarea id="dp-text" rows={empty ? 3 : 1} value={text} maxLength={1500} placeholder={empty ? "Morning jog at 8, then I want to study system design and NLP, call mom in the evening" : "Dinner at 8:30, jog at 7, gym every day at 6"} onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); e.currentTarget.form?.requestSubmit(); } }} enterKeyHint="send" />
      {empty && open.length > 0 && <p className="meta">Still open, and I take it along: {open.join(", ")}</p>}
      {(empty || text.trim() !== "" || doing.busy.startsWith("tell")) && <div className="dp-say__acts">
        <Button type="submit" variant="primary" disabled={doing.busy !== "" || !text.trim()}>{doing.busy.startsWith("tell") ? <><Loader2 size={16} className="spin-when-motion" aria-hidden="true" /> Thinking it through</> : empty ? "Plan it" : "Do it"}</Button>
        {empty && <button type="button" className="ph-pill" disabled={doing.busy !== ""} onClick={() => void go("suggest")}><Wand2 size={15} aria-hidden="true" /> You decide</button>}
        {empty && <button type="button" className="ph-pill" disabled={doing.busy !== ""} onClick={() => void go("chill")}><Leaf size={15} aria-hidden="true" /> Chill day</button>}
      </div>}
      <Told doing={doing} where="say" wrong />
    </form>
  );
}

/** XENIO noticed things that people do again and again. It asks once. */
function Often({ things, doing }: { things: string[]; doing: Doing }) {
  const [off, setOff] = useState<number[]>([]);
  const which = things.map((_, i) => i).filter((i) => !off.includes(i));
  return (
    <section className="dp-often" aria-label="Every day?">
      <p><Repeat size={16} aria-hidden="true" /> {things.length > 1 ? "Do you want these every day?" : `Do you want ${things[0]} every day?`}</p>
      {things.length > 1 && <div className="dp-often__which">{things.map((t, i) => <button key={t} type="button" aria-pressed={!off.includes(i)} onClick={() => setOff(off.includes(i) ? off.filter((o) => o !== i) : [...off, i])}><Check size={14} aria-hidden="true" />{t.replace(/^(the|your) /, "")}</button>)}</div>}
      <div className="dp-say__acts"><button type="button" className="ph-pill dp-often__yes" disabled={doing.busy !== "" || !which.length} onClick={() => void doing.run("often", "habit_yes", { which })}>Every day</button>
        <button type="button" className="ph-pill" disabled={doing.busy !== ""} onClick={() => void doing.run("often", "habit_no")}>Only this time</button></div>
    </section>
  );
}

/** Without a day yet. */
function Todo({ state, day, word, doing }: { state: PlanState; day: string; word: string; doing: Doing }) {
  const rows = state.todo.filter((t) => !t.planned);
  if (!rows.length) return null;
  return (
    <section aria-labelledby="dp-todo"><h2 className="dp-h" id="dp-todo">Without a day yet<span>{rows.length}</span></h2>
      <ul className="dp-todo">{rows.map((t) => (
        <li key={t.id || t.title}><button type="button" className="dp-tick" aria-label={`Done: ${t.title}`} disabled={doing.busy !== "" || !t.id} onClick={() => void doing.run("todo", "todo_done", { id: t.id })}><Check size={17} aria-hidden="true" /></button>
          <span>{t.title}{t.due && <small>{new Date(`${t.due.slice(0, 10)}T12:00`).toLocaleDateString([], { day: "numeric", month: "short" })}</small>}</span>
          <button type="button" className="ph-pill" aria-label={`Do it ${word}: ${t.title}`} disabled={doing.busy !== "" || !t.id} onClick={() => void doing.run("todo", "todo_plan", { id: t.id, day })}>{word === "today" ? "Today" : "Tomorrow"}</button>
          <button type="button" className="dp-pen" aria-label={`Delete: ${t.title}`} disabled={doing.busy !== "" || !t.id} onClick={() => void doing.run("todo", "todo_drop", { id: t.id })}><Trash2 size={16} aria-hidden="true" /></button></li>))}</ul>
      <Told doing={doing} where="todo" />
    </section>
  );
}

const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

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
          <button type="button" className="ph-pill" disabled={doing.busy !== ""} onClick={() => void doing.run("daily", "habit_drop", { id: h.id })}><Trash2 size={15} aria-hidden="true" /> Stop it</button>
        </div>
      </div>}
    </li>
  );
}

/** Gym, a walk: what stands in every plan by itself. */
function Daily({ habits, doing }: { habits: Habit[]; doing: Doing }) {
  const [open, setOpen] = useState("");
  if (!habits.length) return <Told doing={doing} where="daily" />;
  return (
    <section aria-labelledby="dp-daily"><h2 className="dp-h" id="dp-daily">Every day<span>{habits.length}</span></h2>
      <ul className="dp-habits">{habits.map((h) => <HabitRow key={h.id} h={h} open={open === h.id} onOpen={() => setOpen(open === h.id ? "" : h.id)} doing={doing} />)}</ul>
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

export function DayPlan({ state, act }: { state: PlanState; act: PlanAct }) {
  const doing = useDoing(act);
  const [now, setNow] = useState(() => Date.now() / 1000);
  const [which, setWhich] = useState<"today" | "tomorrow">(() => (!state.today.planned && new Date().getHours() >= 17 ? "tomorrow" : "today"));
  const [sure, setSure] = useState(false);
  useEffect(() => { const id = window.setInterval(() => setNow(Date.now() / 1000), 20_000); return () => window.clearInterval(id); }, []);
  const day = state[which], today = which === "today", open = day.items.filter((x) => x.state === "open"), late = today && open.some((x) => x.at + x.minutes * 60 <= now);
  const [top, setTop] = useState(true); // what came of your words: above the list when that is new, else beside the line where you wrote
  const show = (iso: string | undefined, wasEmpty: boolean) => { const to = iso === undefined ? which : iso === state.tomorrow.day ? "tomorrow" : "today"; setTop(wasEmpty || to !== which); setWhich(to); };
  const empty = !day.items.length, ask = state.ask ?? [];
  const pick = (to: "today" | "tomorrow") => { setWhich(to); setSure(false); doing.clear(); };
  const say = <Say key={day.day} day={day} word={which} empty={empty && !day.chill} open={day.planned ? [] : state.open} doing={doing} onDay={show} />;
  return (
    <div className="dp"><div className="dp-wide"><div className="dp-main">
      <div className="dp-pick" role="tablist" aria-label="Which day">{(["today", "tomorrow"] as const).map((w) => (
        <button key={w} type="button" role="tab" aria-selected={which === w} aria-label={w === "today" ? "Today" : "Tomorrow"} onClick={() => pick(w)}>{w === "today" ? "Today" : "Tomorrow"}<small>{new Date(`${state[w].day}T12:00`).toLocaleDateString([], { weekday: "short", day: "numeric" })}</small></button>))}</div>
      {today && day.planned && <Now day={day} now={now} doing={doing} />}
      {!today && day.chill && empty && <section className="dp-now dp-now--calm"><p className="dp-now__label"><Moon size={15} aria-hidden="true" /> Tomorrow</p><h2>Chill day</h2><p>Sleep in. I stay quiet, unless something cannot wait.</p></section>}
      {empty && say}
      {top && <Told doing={doing} where="say" fine />}
      <Line day={day} today={today} now={now} doing={doing} />
      <Told doing={doing} where="list" /><Told doing={doing} where="edit" fine day={day.day} />
      {ask.length > 0 && <Often key={ask.join()} things={ask} doing={doing} />}
      <Told doing={doing} where="often" />
      {!empty && say}
      {!top && <Told doing={doing} where="say" fine day={day.day} />}
      {open.length > 0 && <div className="dp-more">
        {today && <button type="button" className={`ph-pill ${late ? "dp-more__late" : ""}`} disabled={doing.busy !== ""} onClick={() => void doing.run("list", "late")}>I am running late</button>}
        {today && open.length > 1 && <button type="button" className="ph-pill" disabled={doing.busy !== ""} onClick={() => void doing.run("list", "easy")}>Make it lighter</button>}
        <button type="button" className="ph-pill" disabled={doing.busy !== ""} onClick={() => { if (!sure) setSure(true); else { setSure(false); void doing.run("list", "drop", { day: day.day }); } }} onBlur={() => setSure(false)}>{sure ? "Really clear all of it?" : "Clear the day"}</button>
      </div>}
    </div><div className="dp-side">
      <Daily habits={state.habits ?? []} doing={doing} />
      <Todo state={state} day={day.day} word={which} doing={doing} />
      <Week state={state} doing={doing} />
    </div></div></div>
  );
}
