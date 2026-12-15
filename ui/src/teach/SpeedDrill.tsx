// The speed drill (2026-12-12): read a problem, name its pattern and its Big-O in 60 seconds, no code. Only on what the learner has
// studied, the current topic mixed with the earlier ones (app/teacher/speed.py); a pattern not studied yet is never a card or a choice.
// Picked answers are marked at once; an optional sentence (typed or said) is read once at the end.
import { ArrowLeft, Check, Mic, RotateCcw, Square, Timer, Trophy, X, Zap } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { RichText } from "../components/RichText";
import { ErrorNote, Loading } from "../components/ui";
import { useApp } from "../state/context";
import { href } from "../state/router";
import { startRecording, type Recording } from "../voice/audio";

interface Result {
  pattern: string; time_answer: string; pattern_ok: boolean; time_ok: boolean; seconds: number; points: number; said: string; timed_out: boolean;
  asked_pattern: boolean; idea: string; stage: string; time: string; space: string; key_idea: string; title: string; said_ok?: boolean; tip?: string;
}
interface Card { i: number; statement: string; constraints: string; level: string; patterns: string[]; times: string[]; topic: string; result?: Result }
interface Drill {
  id: number; seconds: number; fast: number; cards: Card[]; finished: boolean; score: number; correct: number; total: number;
  topics: { current?: string[]; earlier?: string[] };
  summary: { max: number; average_seconds: number; missed: string[]; best_before: number | null; new_best: boolean } | null;
}
interface History {
  drills: { id: number; at: string; score: number; correct: number; total: number; average_seconds: number }[];
  best: number | null; patterns: { idea: string; seen: number; right: number }[]; cards: number; seconds: number;
  studied: { current: string[]; earlier: string[] };
}

function Topics({ current, earlier }: { current: string[]; earlier: string[] }) {
  if (!current.length) return null;
  return (
    <div className="sd-topics" aria-label="What this drill covers">
      <span className="meta">Current topic</span>
      {current.map((t) => <span key={t} className="sd-chip sd-chip--now">{t}</span>)}
      {earlier.length > 0 && <><span className="meta">Earlier</span>{earlier.map((t) => <span key={t} className="sd-chip">{t}</span>)}</>}
    </div>
  );
}

export function SpeedDrillPage() {
  const { app } = useApp();
  const [history, setHistory] = useState<History | null>(null);
  const [drill, setDrill] = useState<Drill | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);
  const call = useCallback((body: Record<string, unknown>) => app.api.changeLearning({ action: "dsa_speed", ...body }) as unknown as Promise<unknown>, [app]);

  const load = useCallback(() => { call({ op: "history" }).then((h) => setHistory(h as History), (e: Error) => setError(e.message)); }, [call]);
  useEffect(load, [load]);

  const start = async () => {
    setStarting(true); setError(null);
    try { setDrill(await call({ op: "start" }) as Drill); } catch (e) { setError((e as Error).message); } finally { setStarting(false); }
  };

  if (drill) return <DrillRun drill={drill} setDrill={setDrill} call={call} again={() => { setDrill(null); load(); }} />;
  return (
    <div className="sd">
      <a className="px-ws__back" href={href("practice")}><ArrowLeft size={14} aria-hidden="true" /> Problems</a>
      <header className="sd-head">
        <h1><Zap size={20} aria-hidden="true" /> Speed drill</h1>
        <p className="meta">Read the problem, then name its pattern and its time complexity in {history?.seconds ?? 60} seconds. No code. It trains the
          first two minutes of an interview, where going blank happens. Only on what you've studied.</p>
      </header>
      {error && <ErrorNote message={error} />}
      {!history ? <Loading what="your drills" /> : (
        <>
          {history.studied.current.length ? <Topics current={history.studied.current} earlier={history.studied.earlier} />
            : <p className="sd-empty">Study a pattern first (a lesson in Teach &amp; Solve, or a problem solved). The drill only asks about what you've studied.</p>}
          <button type="button" className="btn btn--primary sd-start" disabled={starting || !history.studied.current.length} onClick={() => void start()}>
            <Timer size={15} aria-hidden="true" /> {starting ? "Getting the cards ready…" : `Start · ${history.cards} cards`}
          </button>
          {starting && <p className="meta">The first time, XENIO writes cards on your patterns (about 20 seconds); after that they're kept.</p>}
          {history.drills.length > 0 && (
            <section className="sd-history" aria-label="Your drills">
              <h2>Your drills {history.best !== null && <span className="meta">· best {history.best}</span>}</h2>
              <ol>{history.drills.slice(0, 6).map((d) => (
                <li key={d.id}><b className="tabular">{d.score}</b> <span className="meta">· {d.correct}/{d.total} fully right · {d.average_seconds}s a card ·{" "}
                  {new Date(d.at).toLocaleDateString(undefined, { day: "numeric", month: "short" })}</span></li>
              ))}</ol>
              {history.patterns.length > 0 && (
                <div className="sd-patterns">{history.patterns.map((p) => (
                  <span key={p.idea} className={`sd-chip ${p.right / p.seen < 0.6 ? "is-weak" : ""}`}>{p.idea} <b className="tabular">{p.right}/{p.seen}</b></span>
                ))}</div>
              )}
            </section>
          )}
        </>
      )}
    </div>
  );
}

function DrillRun({ drill, setDrill, call, again }: { drill: Drill; setDrill: (d: Drill) => void; call: (b: Record<string, unknown>) => Promise<unknown>; again: () => void }) {
  const at = drill.cards.findIndex((c) => !c.result);
  const [showing, setShowing] = useState<number | null>(null);  // the card whose answer is shown
  const [pattern, setPattern] = useState("");
  const [time, setTime] = useState("");
  const [said, setSaid] = useState("");
  const [left, setLeft] = useState(drill.seconds);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [listening, setListening] = useState(false);
  const rec = useRef<Recording | null>(null);
  const began = useRef(Date.now());
  const index = showing ?? at;
  const card = index >= 0 ? drill.cards[index] : undefined;
  const { app } = useApp();

  useEffect(() => { began.current = Date.now(); setLeft(drill.seconds); setPattern(""); setTime(""); setSaid(""); }, [at, drill.seconds]);

  const lockIn = useCallback(async () => {
    if (!card || card.result || busy) return;
    rec.current?.cancel();
    setBusy(true); setError(null);
    try {
      const out = await call({ op: "answer", id: drill.id, index: card.i, pattern, time, said, seconds: (Date.now() - began.current) / 1000 }) as { drill: Drill };
      setDrill(out.drill);
      setShowing(card.i);
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }, [card, busy, call, drill.id, pattern, time, said, setDrill]);

  useEffect(() => {
    if (showing !== null || at < 0) return;
    const t = setInterval(() => {
      const l = Math.max(0, drill.seconds - Math.floor((Date.now() - began.current) / 1000));
      setLeft(l);
      if (l === 0) void lockIn();
    }, 250);
    return () => clearInterval(t);
  }, [showing, at, drill.seconds, lockIn]);

  const listen = async () => {
    if (listening) { rec.current?.stop(); return; }
    try {
      const r = await startRecording({ maxSeconds: 30, silenceSeconds: 1.6, noSpeechSeconds: 8 });
      rec.current = r; setListening(true);
      const wav = await r.done;
      rec.current = null; setListening(false);
      if (!wav) return;
      const { text } = await app.api.transcribe(wav);
      if (text.trim()) setSaid((s) => (s ? `${s} ${text.trim()}` : text.trim()));
    } catch (e) { rec.current = null; setListening(false); setError((e as Error).message); }
  };

  const finish = async () => {
    setBusy(true);
    try { setDrill(await call({ op: "finish", id: drill.id }) as Drill); setShowing(null); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };

  if (drill.finished && drill.summary) return <DrillDone drill={drill} again={again} />;
  if (!card) {  // every card answered
    return (
      <div className="sd"><p>All {drill.total} cards answered.</p>
        <button type="button" className="btn btn--primary" disabled={busy} onClick={() => void finish()}>{busy ? "Reading your answers…" : "See how you did"}</button>
        {error && <ErrorNote message={error} />}</div>
    );
  }
  const r = card.result;
  const last = drill.cards.every((c) => c.result);
  const ready = (card.patterns.length === 0 || pattern) && time;
  return (
    <div className="sd" onKeyDown={(e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); if (r) setShowing(null); else void lockIn(); } }}>
      <div className="sd-bar">
        <span className="meta tabular">Card {index + 1} of {drill.total}</span>
        <span className={`sd-topic sd-topic--${card.topic}`}>{card.topic === "current" ? "Current topic" : "Earlier topic"}</span>
        <span className="meta">{card.level}</span>
        <span className="sd-score tabular"><Trophy size={13} aria-hidden="true" /> {drill.cards.reduce((n, c) => n + (c.result?.points ?? 0), 0)}</span>
        {!r && <span className={`sd-clock tabular ${left <= 10 ? "is-low" : ""}`} role="timer" aria-label="Seconds left"><Timer size={14} aria-hidden="true" /> {left}s</span>}
      </div>
      {!r && <div className="sd-progress" aria-hidden="true"><span style={{ width: `${(100 * left) / drill.seconds}%` }} /></div>}
      <article className="sd-card">
        <RichText text={card.statement} />
        {card.constraints && <p className="meta sd-constraints">{card.constraints}</p>}
      </article>
      {!r ? (
        <div className="sd-answer">
          {card.patterns.length > 0 && (
            <fieldset className="sd-choices"><legend>Which pattern solves it?</legend>
              {card.patterns.map((p) => (
                <button key={p} type="button" className={`sd-choice ${pattern === p ? "is-on" : ""}`} aria-pressed={pattern === p} onClick={() => setPattern(p)}>{p}</button>
              ))}
            </fieldset>
          )}
          <fieldset className="sd-choices sd-choices--o"><legend>Best time complexity?</legend>
            {card.times.map((t) => (
              <button key={t} type="button" className={`sd-choice tabular ${time === t ? "is-on" : ""}`} aria-pressed={time === t} onClick={() => setTime(t)}>{t}</button>
            ))}
          </fieldset>
          <label className="sd-say"><span>The idea in one sentence <span className="meta">(optional, read at the end)</span></span>
            <span className="sd-say__row">
              <input value={said} onChange={(e) => setSaid(e.target.value)} placeholder="e.g. Keep what I've seen so each check is O(1)" maxLength={400} />
              <button type="button" className={`px-icon ${listening ? "is-on" : ""}`} onClick={() => void listen()} aria-label={listening ? "Done speaking" : "Say it out loud"}>
                {listening ? <Square size={14} aria-hidden="true" /> : <Mic size={14} aria-hidden="true" />}</button>
            </span>
          </label>
          <button type="button" className="btn btn--primary" disabled={busy || !ready} onClick={() => void lockIn()}>Lock in <kbd>⌘↵</kbd></button>
          {card.patterns.length === 0 && <p className="meta">One pattern studied so far, so no pattern question yet: the Big-O and the idea.</p>}
        </div>
      ) : (
        <div className="sd-reveal" role="status">
          <p className="sd-verdicts">
            {r.asked_pattern && <span className={r.pattern_ok ? "is-ok" : "is-no"}>{r.pattern_ok ? <Check size={14} aria-hidden="true" /> : <X size={14} aria-hidden="true" />} Pattern</span>}
            <span className={r.time_ok ? "is-ok" : "is-no"}>{r.time_ok ? <Check size={14} aria-hidden="true" /> : <X size={14} aria-hidden="true" />} Big-O</span>
            <span className="meta tabular">{r.timed_out ? "time ran out" : `${r.seconds}s`} · +{r.points}</span>
          </p>
          <dl className="sd-facts">
            <div><dt>It was</dt><dd>{r.title}</dd></div>
            <div><dt>Pattern</dt><dd>{r.idea}{r.stage ? <span className="meta"> · {r.stage}</span> : null}</dd></div>
            <div><dt>Complexity</dt><dd className="tabular">Time {r.time}{r.space ? ` · Space ${r.space}` : ""}</dd></div>
            {r.key_idea && <div><dt>Key idea</dt><dd>{r.key_idea}</dd></div>}
            {!r.pattern_ok && r.pattern && <div><dt>You picked</dt><dd>{r.pattern}</dd></div>}
          </dl>
          {last ? <button type="button" className="btn btn--primary" disabled={busy} onClick={() => void finish()} autoFocus>{busy ? "Reading your answers…" : "See how you did"}</button>
            : <button type="button" className="btn btn--primary" onClick={() => setShowing(null)} autoFocus>Next card <kbd>⌘↵</kbd></button>}
        </div>
      )}
      {error && <ErrorNote message={error} />}
    </div>
  );
}

function DrillDone({ drill, again }: { drill: Drill; again: () => void }) {
  const s = drill.summary!;
  return (
    <div className="sd">
      <header className="sd-done">
        <p className="sd-done__score"><b className="tabular">{drill.score}</b><span className="meta"> / {s.max}</span></p>
        <p>{drill.correct} of {drill.total} fully right · {s.average_seconds}s a card{s.new_best ? " · new best!" : ""}</p>
        <Topics current={drill.topics.current ?? []} earlier={drill.topics.earlier ?? []} />
        {s.missed.length > 0 && <p className="meta">Look at these again: {s.missed.join(", ")}.</p>}
      </header>
      <ol className="sd-list">
        {drill.cards.map((c) => c.result && (
          <li key={c.i} className={c.result.pattern_ok && c.result.time_ok ? "is-ok" : "is-no"}>
            <b>{c.result.title}</b> <span className="meta">· {c.result.idea} · {c.result.time}</span>
            {c.result.said && <p className="meta">You said: “{c.result.said}”{c.result.tip ? <> · <span className={c.result.said_ok ? "sd-tip-ok" : ""}>{c.result.tip}</span></> : null}</p>}
          </li>
        ))}
      </ol>
      <div className="sd-actions">
        <button type="button" className="btn btn--primary" onClick={again}><RotateCcw size={14} aria-hidden="true" /> Drill again</button>
        <a className="btn btn--quiet" href={href("practice")}>Back to problems</a>
      </div>
    </div>
  );
}
