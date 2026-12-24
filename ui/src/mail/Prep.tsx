// Interviews: what XENIO read up on, a practice interview on a call, how that went answer by answer, and what to do until the day. The same on the Mac and on the phone.
import { ChevronDown, ChevronLeft, ChevronRight, Loader2, PhoneCall, Plus, RefreshCw } from "lucide-react";
import { useEffect, useId, useState, type FormEvent, type ReactNode } from "react";
import { Button, Empty, Section } from "../components/ui";
import { count } from "./bits";
import type { Interview, MailAct, MailState, Part, Prep, PrepAnswer, PrepRound, Shape } from "./types";

const SHAPES: { id: Shape; name: string; long: string; what: string }[] = [
  { id: "whole", name: "Whole interview", long: "20 min", what: "You, your project, the work, the basics, a problem out loud, a design, how you work, why them. Then you ask." },
  { id: "technical", name: "Technical", long: "15 min", what: "Your project in depth, the work itself, the basics, a problem out loud and a design." },
  { id: "hr", name: "HR", long: "10 min", what: "Who you are, why them, and how you work with others. Then you ask." },
  { id: "short", name: "Short", long: "8 min", what: "Who you are, your project, one question about the work and one about you." },
];
const PARTS: [Part, string][] = [["you", "About you"], ["project", "Your project"], ["role", "The work itself"], ["basics", "The basics"], ["problem", "A problem, out loud"], ["design", "Design"], ["situation", "How you work"], ["company", "Why them"]];
const low = (score: number) => (score && score < 5 ? "is-low" : undefined);

/** A row that opens. */
function Fold({ head, mark, children }: { head: ReactNode; mark?: ReactNode; children: ReactNode }) {
  const [open, setOpen] = useState(false), id = useId();
  return (
    <li className="iv-fold">
      <button type="button" aria-expanded={open} aria-controls={id} onClick={() => setOpen((o) => !o)}><span>{head}</span>{mark}<ChevronDown size={16} aria-hidden="true" /></button>
      <div id={id} className="iv-fold__in" hidden={!open}>{children}</div>
    </li>
  );
}

function Practise({ x, act, calls }: { x: Prep; act: MailAct; calls: boolean }) {
  const [shape, setShape] = useState<Shape>("whole");
  const [coach, setCoach] = useState(false);
  const [state, setState] = useState<"" | "busy" | "rings">("");
  const [error, setError] = useState<string | null>(null);
  const one = SHAPES.find((s) => s.id === shape)!;
  const go = async () => {
    setState("busy");
    setError(null);
    try { await act("prep_call", { id: x.id, shape, coach }); setState("rings"); window.setTimeout(() => setState(""), 8000); } catch (e) { setState(""); setError((e as Error).message); }
  };
  return (
    <section className="iv-call" aria-labelledby="iv-call-h">
      <h2 id="iv-call-h">Practise with me</h2>
      <p>I call you and play the interviewer. I dig into what you say, and at the end I tell you how it went.</p>
      <div className="iv-shapes" role="radiogroup" aria-label="Which round">
        {SHAPES.map((s) => <button key={s.id} type="button" role="radio" aria-checked={shape === s.id} className={shape === s.id ? "is-on" : undefined} onClick={() => setShape(s.id)}><strong>{s.name}</strong><span>{s.long}</span></button>)}
      </div>
      <p className="iv-call__what" aria-live="polite">{one.what}</p>
      <label className="choice"><input type="checkbox" checked={coach} onChange={(e) => setCoach(e.target.checked)} /> Coach me after each answer</label>
      <Button variant="primary" disabled={state !== "" || !x.can_practise} onClick={() => void go()}>
        {state === "busy" ? <Loader2 size={17} className="spin-when-motion" aria-hidden="true" /> : <PhoneCall size={17} aria-hidden="true" />} {state === "rings" ? (calls ? "I am calling you" : "Your phone rings now") : "Call me now"}</Button>
      {error && <p className="error-text" role="alert">{error}</p>}
    </section>
  );
}

function Answer({ a }: { a: PrepAnswer }) {
  return (
    <Fold head={a.q} mark={a.score > 0 && <b className={low(a.score)} aria-label={`${a.score} of 10`}>{a.score}</b>}>
      <p className="iv-said"><span className="meta">You said</span>{a.a || "Nothing: you left it out."}</p>
      {a.tip && <p><span className="meta">Better</span>{a.tip}</p>}
      {a.stronger && <p className="iv-strong"><span className="meta">It could sound like this</span>{a.stronger}</p>}
    </Fold>
  );
}

const NAMES: Record<Shape, string> = { whole: "Whole interview", technical: "Technical round", hr: "HR round", short: "Short round" };

function Rounds({ rounds }: { rounds: PrepRound[] }) {
  const [at, setAt] = useState(rounds.length - 1);
  useEffect(() => setAt(rounds.length - 1), [rounds.length]);
  const r = rounds[Math.min(at, rounds.length - 1)]!, day = (n: number) => new Date(n * 1000).toLocaleDateString([], { weekday: "short", day: "numeric", month: "short" });
  return (
    <Section title="How it went" id="iv-rounds">
      {rounds.length > 1 && <div className="iv-past" role="group" aria-label="Your practice interviews">{rounds.map((x, i) => (
        <button key={x.at} type="button" aria-pressed={i === at} onClick={() => setAt(i)}><b>{x.score || "–"}</b><span>{day(x.at)}</span></button>
      ))}</div>}
      <div className="iv-went">
        <p className="iv-score">{r.score > 0 && <><b>{r.score}</b><span>of 10</span></>}<span className="meta">{NAMES[r.shape]}, {day(r.at)}</span></p>
        {r.say && <p className="iv-went__say">{r.say}</p>}
        {r.parts.length > 1 && <ul className="iv-bars" aria-label="Each part, of 10">{r.parts.map((p) => (
          <li key={p.part} className={low(p.score)}><span>{p.name}</span><i aria-hidden="true"><i style={{ transform: `scaleX(${p.score / 10})` }} /></i><b>{p.score}</b></li>
        ))}</ul>}
        {r.better.length > 0 && <><h3>Work on this</h3><ol>{r.better.map((b) => <li key={b}>{b}</li>)}</ol></>}
        {r.good.length > 0 && <><h3>This was good</h3><ul>{r.good.map((g) => <li key={g}>{g}</li>)}</ul></>}
      </div>
      <h3 className="iv-sub">Every answer</h3>
      <ul className="iv-folds">{r.answers.map((a, i) => <Answer key={`${r.at}-${i}`} a={a} />)}</ul>
    </Section>
  );
}

function Felt({ x, act }: { x: Prep; act: MailAct }) {
  const [text, setText] = useState(x.felt);
  const [state, setState] = useState<"" | "busy" | "kept">("");
  const [error, setError] = useState<string | null>(null);
  const keep = async (e: FormEvent) => { e.preventDefault(); setState("busy"); setError(null); try { await act("prep_felt", { id: x.id, text }); setState("kept"); } catch (err) { setState(""); setError((err as Error).message); } };
  return (
    <form className="ml-write" onSubmit={(e) => void keep(e)} aria-label="How it went">
      <label><span className="meta">How did it go? What did they ask, and what was hard? I use it for the next one.</span><textarea rows={4} maxLength={1500} value={text} onChange={(e) => { setText(e.target.value); setState(""); }} /></label>
      {error && <p className="error-text" role="alert">{error}</p>}
      <div className="ml-letter__do"><Button type="submit" variant="primary" disabled={state !== "" || !text.trim() || text === x.felt}>{state === "kept" ? "Kept" : "Keep it"}</Button></div>
    </form>
  );
}

function One({ id, seen, act, calls }: { id: string; seen: Interview; act: MailAct; calls: boolean }) {
  const [x, setX] = useState<Prep | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [again, setAgain] = useState(false);
  useEffect(() => {
    let on = true;
    act("prep", { id }).then((s) => { if (on && s.prep) { setX(s.prep); setAgain(false); setError(null); } }, (e: Error) => { if (on) setError(e.message); });
    return () => { on = false; };
  }, [id, act, seen.changed, seen.start, seen.ready, seen.can_practise]);
  if (!x || x.id !== id) return error ? <p className="error-text" role="alert">{error}</p> : <p className="state-note" role="status"><Loader2 size={16} className="spin-when-motion" aria-hidden="true" /> One moment</p>;
  const s = x.sheet, at = new Date(x.start * 1000);
  const facts = [`${x.minutes} min`, x.person && `with ${x.person}`, !/^https?:/i.test(x.place) && x.place].filter(Boolean).join(", ");
  return (
    <article className="iv" aria-labelledby="iv-h">
      <header className="iv-head">
        <time className="nd__leaf" dateTime={at.toISOString()}><span>{at.toLocaleDateString([], { month: "short" })}</span><b>{at.getDate()}</b></time>
        <div><h2 id="iv-h">{x.who}</h2><p>{[x.role || x.what, x.when].join(", ")}</p><p className="meta">{facts}</p></div>
      </header>
      {error && <p className="error-text" role="alert">{error}</p>}
      {x.over && <Felt x={x} act={act} />}
      {!s && !x.over && <p className="state-note" role="status"><Loader2 size={16} className="spin-when-motion" aria-hidden="true" /> {x.waits}.</p>}
      {s && !x.over && <Practise x={x} act={act} calls={calls} />}
      {x.rounds.length > 0 && <Rounds rounds={x.rounds} />}
      {x.plan.length > 0 && <Section title="Until then" id="iv-plan"><ol className="iv-plan">{x.plan.map((p) => <li key={p.day}><strong>{p.day}</strong><span>{p.do}</span></li>)}</ol></Section>}
      {s && <>
        <Section title="What they may ask" id="iv-ask">
          {PARTS.map(([part, name]) => { const qs = s.questions.filter((q) => q.kind === part); return qs.length > 0 && (
            <div key={part} className="iv-part"><h3 className="iv-sub">{name}</h3><ul className="iv-folds">{qs.map((q) => <Fold key={q.q} head={q.q}><p>{q.hint || "Answer it with something that you did yourself."}</p></Fold>)}</ul></div>
          ); })}
        </Section>
        {s.you.length > 0 && <Section title="What of yours fits" id="iv-you"><ul className="iv-points">{s.you.map((y) => <li key={y.point}><strong>{y.point}</strong><span>{y.why}</span></li>)}</ul></Section>}
        {(s.company || s.know.length > 0) && <Section title={`What ${x.who} does`} id="iv-them"><div className="iv-text">{s.company && <p>{s.company}</p>}{s.know.length > 0 && <ul>{s.know.map((k) => <li key={k}>{k}</li>)}</ul>}
          {s.site && <p className="meta">From their page, <a href={`https://${s.site.replace(/^https?:\/\//, "")}`} target="_blank" rel="noreferrer">{s.site.replace(/^https?:\/\//, "")}</a></p>}</div></Section>}
        {s.ask.length > 0 && <Section title="What you can ask them" id="iv-yours"><div className="iv-text"><ul>{s.ask.map((k) => <li key={k}>{k}</li>)}</ul></div></Section>}
        {!x.over && <Button variant="quiet" className="iv-again" disabled={again} onClick={() => { setAgain(true); act("prep_again", { id }).then((r) => { if (r.prep) setX(r.prep); }, (e: Error) => { setAgain(false); setError(e.message); }); }}><RefreshCw size={15} aria-hidden="true" className={again ? "spin-when-motion" : undefined} /> Read up on them again</Button>}
      </>}
    </article>
  );
}

function Add({ act, onDone }: { act: MailAct; onDone: (id: string | null) => void }) {
  const [who, setWho] = useState(""), [role, setRole] = useState(""), [start, setStart] = useState(""), [place, setPlace] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const add = async (e: FormEvent) => { e.preventDefault(); setBusy(true); setError(null); try { onDone((await act("prep_add", { who, role, start, place })).prep?.id ?? null); } catch (err) { setError((err as Error).message); setBusy(false); } };
  return (
    <form className="ml-write" onSubmit={(e) => void add(e)} aria-label="New interview">
      <label><span className="meta">With which company?</span><input value={who} maxLength={80} onChange={(e) => setWho(e.target.value)} autoComplete="off" autoFocus /></label>
      <label><span className="meta">For which work?</span><input value={role} maxLength={80} onChange={(e) => setRole(e.target.value)} autoComplete="off" placeholder="Backend intern" /></label>
      <label><span className="meta">When?</span><input type="datetime-local" value={start} onChange={(e) => setStart(e.target.value)} /></label>
      <label><span className="meta">Where, or the link to join</span><input value={place} maxLength={300} onChange={(e) => setPlace(e.target.value)} autoComplete="off" /></label>
      {error && <p className="error-text" role="alert">{error}</p>}
      <div className="ml-letter__do"><Button variant="quiet" onClick={() => onDone(null)}>Cancel</Button><Button type="submit" variant="primary" disabled={busy || !who.trim() || !start}>{busy && <Loader2 size={15} className="spin-when-motion" aria-hidden="true" />} Prepare me</Button></div>
    </form>
  );
}

/** ``calls``: this page is open in XENIO's own app, which will ring. */
export function Interviews({ mail, act, calls = false }: { mail: MailState; act: MailAct; calls?: boolean }) {
  const [open, setOpen] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const all = mail.preps ?? [], ahead = all.filter((x) => !x.over);
  const one = all.find((x) => x.id === open) ?? (all.length === 1 ? all[0] : undefined);
  if (!mail.on) return <Empty>Start XENIO&apos;s mail first. It finds your interviews in your mail and your calendar.</Empty>;
  if (adding) return <Add act={act} onDone={(id) => { setAdding(false); if (id) setOpen(id); }} />;
  const add = <Button onClick={() => setAdding(true)}><Plus size={16} aria-hidden="true" /> Add an interview</Button>;
  if (one) return (
    <>
      {all.length > 1 && <button type="button" className="iv-back" onClick={() => setOpen(null)}><ChevronLeft size={18} aria-hidden="true" /> All interviews</button>}
      <One key={one.id} id={one.id} seen={one} act={act} calls={calls} />
      {all.length === 1 && <div className="iv-add">{add}</div>}
    </>
  );
  return (
    <>
      {all.length ? <>
        <p className="iv-intro">{ahead.length ? `${count(ahead.length, "interview")} ahead of you.` : "Nothing ahead of you."}</p>
        <ul className="iv-list">{all.map((x) => { const at = new Date(x.start * 1000); return (
          <li key={x.id}><button type="button" onClick={() => setOpen(x.id)}>
            <span className="nd__leaf" aria-hidden="true"><span>{at.toLocaleDateString([], { month: "short" })}</span><b>{at.getDate()}</b></span>
            <span><strong>{x.who}</strong><span>{[x.role, x.when].filter(Boolean).join(", ")}</span><span className="meta">{x.over ? "Over. How did it go?" : !x.ready ? x.waits : x.score ? `Last practice: ${x.score} of 10` : "Your page is ready"}</span></span>
            <ChevronRight size={18} aria-hidden="true" /></button></li>
        ); })}</ul>
      </> : <div className="iv-none"><h2>No interview yet</h2><p>When a company invites you by mail, or one stands in your calendar, I read up on them, tell you what they may ask, and practise it with you on a call.</p></div>}
      <div className="iv-add">{add}</div>
    </>
  );
}
