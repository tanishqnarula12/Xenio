import { ArrowLeft, ArrowRight, BookOpen, Check, ChevronRight, CircleDashed, Lightbulb, Lock, Play, RotateCcw, Sparkles, Target, X } from "lucide-react";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import type { DsaLesson, DsaLessonAnswer, DsaLessonStep, DsaLessonTalk, DsaPath, DsaPathStep } from "../api/types";
import { RichText } from "../components/RichText";
import { ErrorNote, Loading } from "../components/ui";
import { useApp } from "../state/context";
import { useResource } from "../state/useResource";
import { editKey, highlight, LANGUAGE_NAMES, Thinking } from "./code";
import { AskPanel, inAskPanel, MarkBubble, useMark, type Marked } from "./MarkAsk";

/**
 * Teach & Solve (2026-12-09: "first build my core understanding and then solve ... not the whole topic at once"). The roadmap,
 * pattern by pattern. Each pattern starts with a lesson of small steps: one idea, then one quick exercise (a choice, true or false, a
 * value to predict, or a few lines of code judged like the coach's problems); the next step opens only after a right answer. Then
 * the pattern's problems, small ones first. Every exercise's answer was checked by XENIO before it was shown (app/teacher/dsa.py).
 */
type Start = (label: string, payload: Record<string, unknown>) => Promise<void>;

export function TeachSolve({ start, open, onFocus }: { start: Start; open: (id: number) => void; onFocus?: (on: boolean) => void }) {
  const { app } = useApp();
  const path = useResource(() => app.api.changeLearning({ action: "dsa_path" }) as unknown as Promise<{ path: DsaPath }>, ["learning"]);
  const [picked, setPicked] = useState<number | null>(null);
  const [learning, setLearning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const data = path.data?.path;
  const index = picked ?? data?.current ?? 0;
  const step = data?.steps[index];
  const stages = useMemo(() => {
    const out: { key: string; name: string; steps: { step: DsaPathStep; i: number }[] }[] = [];
    data?.steps.forEach((s, i) => {
      const last = out[out.length - 1];
      if (last && last.key === s.stage_key) last.steps.push({ step: s, i }); else out.push({ key: s.stage_key, name: s.stage, steps: [{ step: s, i }] });
    });
    return out;
  }, [data]);
  useEffect(() => { setError(null); }, [index]);
  const pathList = useRef<HTMLDivElement>(null);
  useEffect(() => {  // the path opens scrolled to today's pattern
    const box = pathList.current, today = box?.querySelector<HTMLElement>(".ts-idea.is-today");
    if (box && today) box.scrollTop = Math.max(0, today.offsetTop - box.offsetTop - box.clientHeight / 3);
  }, [data?.current, learning]);
  useEffect(() => { onFocus?.(learning); return () => onFocus?.(false); }, [learning, onFocus]);  // a lesson open: only the lesson on the page

  if (!data || !step) return path.error ? <ErrorNote message={path.error} /> : <Loading what="your path" />;
  const solve = () => void start(`A problem on ${step.idea}`, { action: "dsa_pattern_problem", stage: step.stage_key, idea: step.idea });

  if (learning) {
    return <PatternLesson stage={step.stage_key} idea={step.idea} language={data.language ?? "python"} back={() => { setLearning(false); path.reload(); }} solve={() => { setLearning(false); solve(); }} />;
  }

  const skip = async () => {
    setError(null);
    try { await app.api.changeLearning({ action: "dsa_lesson_skip", stage: step.stage_key, idea: step.idea }); path.reload(); } catch (e) { setError((e as Error).message); }
  };
  const isToday = index === data.current;
  const lesson = step.lesson;
  const next = step.problems.find((p) => p.status !== "solved" && p.status !== "revealed");
  const filled = (step.learned ? 1 : lesson.steps ? lesson.reached / lesson.steps : 0) + Math.min(step.solved, step.goal);
  return (
    <div className="ts">
      <section className="ts-today" aria-label={isToday ? "Today's step" : "This pattern"}>
        <div className="ts-today__head">
          <span className="ts-eyebrow">{isToday ? <><Target size={13} aria-hidden="true" /> Today's step</> : "Pattern"} · {index + 1} of {data.total}</span>
          {!isToday && <button type="button" className="btn btn--quiet btn--small" onClick={() => setPicked(null)}>Back to today's step</button>}
        </div>
        <h2 className="ts-title">{step.idea}</h2>
        <p className="meta">{step.stage}</p>
        <div className="ts-progress" role="progressbar" aria-label="Pattern progress" aria-valuemin={0} aria-valuemax={step.goal + 1} aria-valuenow={Math.round(filled * 10) / 10}>
          <span style={{ width: `${(100 * filled) / (step.goal + 1)}%` }} />
        </div>

        <div className="ts-steps">
          <div className={`ts-step ${step.learned ? "is-done" : "is-now"}`}>
            <span className="ts-step__n" aria-hidden="true">{step.learned ? <Check size={14} /> : "1"}</span>
            <div className="ts-step__body">
              <h3>Build the core idea {lesson.steps > 0 && <span className="meta tabular">{Math.min(lesson.reached, lesson.steps)} of {lesson.steps} steps</span>}
                {lesson.state === "done" ? <span className="px-tag px-tag--xp">XP earned</span> : lesson.state !== "skipped" && <span className="meta"> · finish it for up to 10 XP</span>}</h3>
              <p className="meta">Small steps: XENIO teaches one idea, you try one quick exercise (a choice, true or false, predict a value, or a few lines of code), and only then the next idea.</p>
              <div className="ts-actions">
                <button type="button" className={`btn btn--small ${step.learned ? "btn--quiet" : "btn--primary"}`} onClick={() => setLearning(true)}>
                  <BookOpen size={13} aria-hidden="true" /> {lesson.state === "none" ? "Start learning it" : lesson.state === "started" ? "Continue the lesson" : "Go through it again"}</button>
                {!step.learned && <button type="button" className="btn btn--quiet btn--small" onClick={() => void skip()}>I already know this</button>}
              </div>
            </div>
          </div>
          <div className={`ts-step ${step.solved >= step.goal ? "is-done" : step.learned ? "is-now" : "is-locked"}`}>
            <span className="ts-step__n" aria-hidden="true">{step.solved >= step.goal ? <Check size={14} /> : step.learned ? "2" : <Lock size={13} />}</span>
            <div className="ts-step__body">
              <h3>Solve it yourself <span className="meta tabular">{Math.min(step.solved, step.goal)} of {step.goal} solved</span></h3>
              <p className="meta">{step.learned ? "Problems on exactly this pattern, the small ones first: the interview classics, then new ones XENIO writes for it."
                : "Opens once you've built the core idea: problems make sense after the idea does."}</p>
              {step.learned && step.problems.length > 0 && (
                <ul className="ts-problems">
                  {step.problems.map((p, i) => (
                    <li key={`${p.number}-${p.problem}-${i}`}>
                      <button type="button" className="ts-problem" onClick={() => p.problem ? open(p.problem) : void start(p.title, { action: "dsa_practice", number: p.number, title: p.title })}>
                        {p.status === "solved" ? <Check size={14} className="ts-ok" aria-label="Solved" /> : p.status ? <CircleDashed size={14} aria-label="Tried" /> : <span className="ts-dot" aria-hidden="true" />}
                        <span className="ts-problem__t">{p.number ? <span className="tabular meta">{p.number}. </span> : null}{p.title}</span>
                        <span className={`px-level px-level--${p.level.toLowerCase()}`}>{p.level}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
              {step.learned && (
                <div className="ts-actions">
                  <button type="button" className="btn btn--primary btn--small" onClick={solve}><Play size={13} aria-hidden="true" /> {next ? `Solve ${next.title}` : "A new problem on this pattern"}</button>
                </div>
              )}
            </div>
          </div>
        </div>
        {error && <ErrorNote message={error} />}
      </section>

      <section className="ts-path" aria-label="The whole path">
        <h3 className="ts-path__h"><Sparkles size={14} aria-hidden="true" /> The path <span className="meta tabular">{data.done} of {data.total} patterns done</span></h3>
        <p className="meta ts-path__rule"><Lock size={12} aria-hidden="true" /> One step at a time: the next pattern opens when you finish today's (its lesson and {step.goal} problems).</p>
        <div className="ts-path__list" ref={pathList}>
        {stages.map((st, n) => {
          // a main topic (Arrays & hashing ...) heads its patterns; one not reached yet is just its header, locked (2026-12-09: "make a
          // differentiator: main topic, and the pattern under it")
          const locked = st.steps.every(({ step: s }) => s.locked);
          const doneCount = st.steps.filter(({ step: s }) => s.done).length;
          const current = st.steps.some(({ i }) => i === data.current);
          const state = locked ? "is-locked" : doneCount === st.steps.length ? "is-done" : current ? "is-current" : "";
          return (
            <div key={st.key} className={`ts-stage ${state}`} aria-label={`${n + 1}. ${st.name}${locked ? ": locked" : ""}`}>
              <div className="ts-stage__head">
                <span className="ts-stage__n" aria-hidden="true">{doneCount === st.steps.length && !locked ? <Check size={12} /> : n + 1}</span>
                <span className="ts-stage__title">{st.name}</span>
                <span className="ts-stage__meta tabular">{locked
                  ? <><Lock size={11} aria-hidden="true" /> {st.steps.length} pattern{st.steps.length === 1 ? "" : "s"}</>
                  : `${doneCount}/${st.steps.length} patterns`}</span>
              </div>
              {!locked && (
                <div className="ts-stage__ideas">
                  {st.steps.map(({ step: s, i }) => (
                    <button key={s.idea} type="button" className={`ts-idea ${s.done ? "is-done" : ""} ${i === data.current ? "is-today" : ""} ${i === index ? "is-on" : ""} ${s.locked ? "is-locked" : ""}`}
                      aria-current={i === index ? "true" : undefined} disabled={s.locked}
                      title={s.locked ? `Opens after you finish ${data.steps[data.current]?.idea ?? "today's pattern"}` : undefined}
                      onClick={() => { if (!s.locked) setPicked(i === data.current ? null : i); }}>
                      {s.done ? <Check size={13} aria-hidden="true" /> : i === data.current ? <Target size={13} aria-hidden="true" /> : s.locked ? <Lock size={11} aria-label="Locked" /> : <ChevronRight size={13} aria-hidden="true" />}
                      <span>{s.idea}</span>
                      <span className="meta tabular">{s.locked ? "" : `${s.learned ? "learned · " : ""}${Math.min(s.solved, s.goal)}/${s.goal}`}</span>
                    </button>
                  ))}
                </div>
              )}
            </div>
          );
        })}
        </div>
      </section>
    </div>
  );
}

/** One pattern's lesson, one small step at a time. */
const typing = (e: globalThis.KeyboardEvent) => {
  const t = e.target as HTMLElement | null;
  return !!t && (inAskPanel(t) || t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.tagName === "SELECT" || t.isContentEditable);
};

/** A lesson in focus mode (2026-12-09: "whole attention has to be on learning"): only the step being learned is on screen, a rail of
 *  steps on top, the Key idea pulled out, and nothing moves on by itself: Continue does. Esc goes back to the path. */
function PatternLesson({ stage, idea, language, back, solve }: { stage: string; idea: string; language: string; back: () => void; solve: () => void }) {
  const { app } = useApp();
  const [lesson, setLesson] = useState<DsaLesson | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [waited, setWaited] = useState(0);  // seconds on the first writing: shown, so a slow model never looks like a frozen page
  const [at, setAt] = useState<number | null>(null);  // the step on screen
  const top = useRef<HTMLDivElement>(null);
  const column = useRef<HTMLDivElement>(null);
  const [asking, setAsking] = useState(false);  // the panel beside the lesson
  const { mark, keep, drop } = useMark();
  const ask = (payload: Record<string, unknown>) => app.api.changeLearning({ stage, idea, ...payload });
  useEffect(() => {
    let live = true;
    setError(null); setWaited(0);
    const tick = setInterval(() => setWaited((w) => w + 1), 1000);
    (ask({ action: "dsa_learn" }) as unknown as Promise<{ lesson: DsaLesson }>).then((out) => { if (live) setLesson(out.lesson); })
      .catch((e) => { if (live) setError((e as Error).message); }).finally(() => clearInterval(tick));
    return () => { live = false; clearInterval(tick); };
  }, [stage, idea, attempt]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (lesson && at === null) setAt(Math.min(lesson.reached, lesson.total)); }, [lesson, at]);
  useEffect(() => { top.current?.scrollIntoView?.({ block: "start", behavior: "smooth" }); }, [at]);
  useEffect(() => {
    const key = (e: globalThis.KeyboardEvent) => {  // Esc closes the panel first, then the lesson
      if (e.key !== "Escape" || typing(e)) return;
      if (asking) { setAsking(false); drop(); } else back();
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [back, asking, drop]);

  useEffect(() => { drop(); }, [at, drop]);  // the marked words were of the step before

  const question = useCallback(async (text: string, quote: string) => {
    let spoken = language;
    try { spoken = localStorage.getItem(LANG_KEY) || language; } catch { /* the coach's language then */ }
    const out = await app.api.changeLearning({ action: "dsa_lesson_ask", stage, idea, index: at ?? 0, text, quote, language: spoken }) as unknown as { talk: DsaLessonTalk[] };
    setLesson((l) => (l ? { ...l, talk: out.talk } : l));
  }, [app, stage, idea, at, language]);
  const [explain, setExplain] = useState<Marked | null>(null);  // "Explain this": asked at once, once the panel is there

  const total = lesson?.total ?? 0;
  const view = at ?? 0;
  const step = lesson && view < lesson.steps.length ? lesson.steps[view] : undefined;
  const bar = (
    <div className="tsf-top">
      <button type="button" className="btn btn--quiet btn--small" onClick={back} title="Back to the path (Esc)"><ArrowLeft size={14} aria-hidden="true" /> Path</button>
      {lesson ? (
        <div className="tsf-railbox">
        <div className="tsf-rail" role="list" aria-label="Steps">
          {Array.from({ length: total }, (_, i) => {
            const done = i < lesson.reached, open = i < lesson.steps.length && i <= lesson.reached;
            return (
              <button key={i} type="button" role="listitem" disabled={!open} aria-current={i === view ? "step" : undefined}
                aria-label={`Step ${i + 1}${lesson.steps[i] ? `: ${lesson.steps[i]!.title}` : ""}${done ? " (done)" : open ? "" : " (locked)"}`}
                className={`tsf-dot ${done ? "is-done" : ""} ${i === view ? "is-on" : ""}`} onClick={() => setAt(i)} />
            );
          })}
        </div>
        <span className="meta tabular tsf-count">{view < total ? `Step ${view + 1} of ${total}` : "Done"}</span>
        </div>
      ) : <span />}
      <div className="tsf-side">
        <span className="meta tsf-where">{idea}</span>
        {step && <button type="button" className={`btn btn--quiet btn--small tsf-ask ${asking ? "is-on" : ""}`} aria-expanded={asking} onClick={() => { if (asking) drop(); setAsking(!asking); }}
          title="Ask about this step, or mark words in it first"><Sparkles size={13} aria-hidden="true" /> Ask</button>}
      </div>
    </div>
  );

  if (error && !lesson) {
    return (
      <div className="tsf">{bar}<div className="tsf-col"><ErrorNote message={error} />
        <button type="button" className="btn btn--primary btn--small ts-ready" onClick={() => setAttempt((a) => a + 1)}><RotateCcw size={13} aria-hidden="true" /> Try again</button></div>
      </div>
    );
  }
  if (!lesson) {
    return <div className="tsf">{bar}<div className="tsf-col"><Thinking label={`Preparing your lesson on ${idea}: planning it and writing the first step, with its exercise checked · ${waited} s (usually under a minute the first time; then it opens at once)`} /></div></div>;
  }
  return (
    <div className={`tsf ${asking && step ? "tsf--asking" : ""}`} ref={top}>
      {bar}
      {step && <MarkBubble box={column} onAsk={(m) => { keep(m); setAsking(true); }} onExplain={(m) => { setExplain(m); setAsking(true); }} />}
      {step && <AskPanel open={asking} close={() => { setAsking(false); drop(); }} where={`Step ${view + 1}: ${step.title}`} step={view} talk={lesson.talk ?? []} mark={mark} dropMark={drop}
        ask={question} now={explain?.text} asked={() => setExplain(null)} />}
      <div className="tsf-col" ref={column}>
        {view === 0 && lesson.hook && <p className="tsf-hook"><BookOpen size={14} aria-hidden="true" /> {lesson.hook}</p>}
        {step ? (
          <LessonStep key={view} index={view} step={step} current={view === lesson.reached} ask={ask} onLesson={setLesson} language={language}
            onContinue={view < lesson.reached ? () => setAt(view + 1) : undefined} last={view === total - 1} />
        ) : view >= total ? (
          <section className="ts-done">
            <h3><Check size={16} aria-hidden="true" /> You've built the core idea</h3>
            {lesson.recap.length > 0 && <ul>{lesson.recap.map((r, i) => <li key={i}><RichText text={r} /></li>)}</ul>}
            <p className="meta">Now put it to work: small problems on this pattern first, then bigger ones. The dots above take you back to any step.</p>
            <button type="button" className="btn btn--primary" onClick={solve}><Play size={14} aria-hidden="true" /> Solve the first problem</button>
          </section>
        ) : <Thinking label="Writing the next step" />}
      </div>
    </div>
  );
}

const LANG_KEY = "xenio.teachsolve.language";
const KEY_IDEA = /\n*\s*\*\*Key idea:?\*\*:?\s*([\s\S]+)$/i;

function LessonStep({ index, step, current, ask, onLesson, language, onContinue, last }: {
  index: number; step: DsaLessonStep; current: boolean; ask: (p: Record<string, unknown>) => Promise<unknown>; onLesson: (l: DsaLesson) => void; language: string;
  onContinue?: () => void; last?: boolean;
}) {
  const c = step.check;
  const right = Boolean(step.answered?.right);
  const [picked, setPicked] = useState<number | null>(null);
  const [text, setText] = useState("");
  const [feedback, setFeedback] = useState<DsaLessonAnswer | null>(null);
  const [busy, setBusy] = useState<"answer" | "again" | "reveal" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [revealed, setRevealed] = useState<string | null>(null);
  const [revealedIn, setRevealedIn] = useState("python");
  // the lesson is read first; its question shows when the learner says they have it (2026-12-09: "only questions, no lesson")
  const [ready, setReady] = useState(() => Boolean(step.answered));
  const langs = Object.keys(c.starters ?? {});
  // the language you last picked here, else the coach's (your setting), else the first: never one fixed language
  const [lang, setLang] = useState(() => {
    let mine = "";
    try { mine = localStorage.getItem(LANG_KEY) ?? ""; } catch { /* the coach's language then */ }
    return [mine, language].find((l) => l && langs.includes(l)) ?? langs[0] ?? "python";
  });
  const [code, setCode] = useState(() => c.starters?.[lang] ?? "");
  const run = async (kind: "answer" | "again" | "reveal", payload: Record<string, unknown>, then: (out: never) => void) => {
    setBusy(kind); setError(null);
    try { then(await ask({ index, ...payload }) as never); } catch (e) { setError((e as Error).message); } finally { setBusy(null); }
  };
  const [lessonXp, setLessonXp] = useState<number | null>(null);  // 2026-12-14: finishing a lesson earns XP
  const answer = (value: unknown) => run("answer", { action: "dsa_lesson_answer", answer: value }, (out: DsaLessonAnswer) => { setFeedback(out); if (out.lesson_xp) setLessonXp(out.lesson_xp); onLesson(out.lesson); });
  const tries = step.answered?.tries ?? 0;
  const why = c.why ?? feedback?.why;
  const key = KEY_IDEA.exec(step.teach);
  const body = key ? step.teach.slice(0, key.index) : step.teach;
  // keys: Enter reads on and continues, 1-4 pick an option (never while typing in a box)
  useEffect(() => {
    const onKey = (e: globalThis.KeyboardEvent) => {
      if (typing(e) || e.metaKey || e.ctrlKey || e.altKey || busy !== null) return;
      if (e.key === "Enter") {
        if (!ready && !right) { e.preventDefault(); setReady(true); } else if (right && onContinue) { e.preventDefault(); onContinue(); }
      } else if (ready && !right && c.kind === "choice" && /^[1-4]$/.test(e.key) && Number(e.key) <= (c.options?.length ?? 0)) {
        const k = Number(e.key) - 1;
        setPicked(k); void answer(k);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });
  return (
    <section className={`tsf-step ${right ? "is-right" : ""}`} aria-label={`Step ${index + 1}: ${step.title}`}>
      <h2 className="tsf-title">{step.title}</h2>
      <div className="ts-teach tsf-teach"><RichText text={body} /></div>
      {key && <aside className="tsf-key"><Lightbulb size={16} aria-hidden="true" /><div><b>Key idea</b><RichText text={key[1]!.trim().replace(/^\p{Ll}/u, (c) => c.toUpperCase())} /></div></aside>}
      {step.again && <div className="ts-again"><p className="ts-again__h"><Lightbulb size={14} aria-hidden="true" /> Explained another way</p><RichText text={step.again} /></div>}
      {busy === "again" && <Thinking label="Explaining it another way, with a small example" />}

      {!ready && !right ? (
        <div className="tsf-next">
          <button type="button" className="btn btn--primary" onClick={() => setReady(true)}><Check size={14} aria-hidden="true" /> Got it, check my understanding <kbd>Enter</kbd></button>
          <button type="button" className="btn btn--quiet btn--small" disabled={busy !== null} onClick={() => void run("again", { action: "dsa_lesson_again" }, (out: { lesson: DsaLesson }) => onLesson(out.lesson))}>
            <Lightbulb size={13} aria-hidden="true" /> {step.again ? "Explain it once more" : "I don't get it: explain it differently"}</button>
        </div>
      ) : (
        <div className="ts-check tsf-check">
          <p className="tsf-turn">Your turn · {c.kind === "code" ? "write it" : c.tf ? "true or false" : c.kind === "short" ? "predict" : "quick check"}</p>
          <div className="ts-check__q"><RichText text={c.question} /></div>
          {c.kind === "choice" && (
            <div className={`ts-options ${c.tf ? "ts-options--tf" : ""}`} role="group" aria-label="Options">
              {(c.options ?? []).map((o, k) => {
                const isAnswer = right && c.answer === k;
                const wrongPick = !right && feedback && !feedback.right && picked === k;
                return (
                  <button key={k} type="button" disabled={right || busy !== null} className={`ts-option ${isAnswer ? "is-right" : ""} ${wrongPick ? "is-wrong" : ""}`}
                    onClick={() => { setPicked(k); void answer(k); }}>
                    {isAnswer ? <Check size={14} aria-hidden="true" /> : wrongPick ? <X size={14} aria-hidden="true" /> : <span className="ts-option__k" aria-hidden="true">{k + 1}</span>}
                    <RichText text={o} />
                  </button>
                );
              })}
            </div>
          )}
          {c.kind === "short" && (
            <form className="ts-short" onSubmit={(e) => { e.preventDefault(); if (text.trim()) void answer(text.trim()); }}>
              <label className="sr-only" htmlFor={`ts-short-${index}`}>Your answer</label>
              <input id={`ts-short-${index}`} value={right ? String(c.answer ?? text) : text} disabled={right} placeholder="Your answer, then Enter" onChange={(e) => setText(e.target.value)} autoComplete="off" autoFocus={!right} />
              {!right && <button type="submit" className="btn btn--primary btn--small" disabled={busy !== null || !text.trim()}>Check</button>}
            </form>
          )}
          {c.kind === "code" && (
            <div className="ts-code">
              {(c.examples ?? []).length > 0 && (
                <div className="ts-code__ex">{c.examples!.map((e, k) => <p key={k} className="meta"><code>{e.input}</code> → <code>{e.output}</code></p>)}</div>
              )}
              <div className="ts-code__bar">
                <label className="sr-only" htmlFor={`ts-lang-${index}`}>Language</label>
                <select id={`ts-lang-${index}`} className="px-lang" value={lang} disabled={right} onChange={(e) => { setLang(e.target.value); setCode(c.starters?.[e.target.value] ?? ""); try { localStorage.setItem(LANG_KEY, e.target.value); } catch { /* fine */ } }}>
                  {langs.map((l) => <option key={l} value={l}>{LANGUAGE_NAMES[l] ?? l}</option>)}
                </select>
                <button type="button" className="px-icon" disabled={right} onClick={() => setCode(c.starters?.[lang] ?? "")} title="Back to the starter" aria-label="Back to the starter"><RotateCcw size={13} aria-hidden="true" /></button>
              </div>
              <CodeBox code={code} language={lang} onChange={setCode} label={`Code for step ${index + 1}`} readOnly={right} />
              {!right && <button type="button" className="btn btn--primary btn--small" disabled={busy !== null || !code.trim()} onClick={() => void answer({ code, language: lang })}>
                <Play size={13} aria-hidden="true" /> Check my code</button>}
              {lessonXp !== null && <p className="ts-xp" role="status"><Check size={14} aria-hidden="true" /> Lesson complete: +{lessonXp} XP</p>}
              {feedback?.result && !feedback.right && (
                <div className="ts-result">
                  <p className="ts-wrong"><X size={14} aria-hidden="true" /> {feedback.result.verdict === "compile" ? "It doesn't compile yet" : `${feedback.result.passed} of ${feedback.result.total} tests passed`}</p>
                  {feedback.result.compile_error && <pre className="px-err">{feedback.result.compile_error}</pre>}
                  {feedback.result.failing && !feedback.result.compile_error && (
                    <dl className="ts-fail"><dt>Input</dt><dd><code>{feedback.result.failing.stdin}</code></dd><dt>Expected</dt><dd><code>{feedback.result.failing.expected}</code></dd>
                      <dt>Yours</dt><dd><code>{feedback.result.failing.error || feedback.result.failing.got || "(nothing)"}</code></dd></dl>
                  )}
                </div>
              )}
            </div>
          )}
          {busy === "answer" && <Thinking label={c.kind === "code" ? "Running your code on the tests" : "Checking"} />}
          {!right && feedback && !feedback.right && c.kind !== "code" && (
            <p className="ts-wrong"><X size={14} aria-hidden="true" /> Not quite.{feedback.hint ? <> <RichText text={feedback.hint} /></> : " Read the step once more, or ask for it explained differently."}</p>
          )}
          {!right && feedback && !feedback.right && (
            <button type="button" className="btn btn--quiet btn--small" disabled={busy !== null} onClick={() => void run("again", { action: "dsa_lesson_again" }, (out: { lesson: DsaLesson }) => onLesson(out.lesson))}>
              <Lightbulb size={13} aria-hidden="true" /> Explain it differently</button>
          )}
          {right && (
            <div className="ts-right">
              <p><Check size={14} aria-hidden="true" /> {step.answered?.revealed ? "Here's the answer." : "Right!"}</p>
              {revealed && c.kind === "code" && <>{revealedIn !== lang && <p className="meta">Shown in {LANGUAGE_NAMES[revealedIn] ?? revealedIn}: a checked {LANGUAGE_NAMES[lang] ?? lang} version could not be made just now.</p>}
                <pre className="px-solution"><code>{highlight(revealed, revealedIn)}</code></pre></>}
              {why && <RichText text={why} />}
            </div>
          )}
          {!right && tries >= 2 && current && (
            <button type="button" className="btn btn--quiet btn--small" disabled={busy !== null} onClick={() => void run("reveal", { action: "dsa_lesson_reveal", ...(c.kind === "code" ? { language: lang } : {}) }, (out: { answer: string; language?: string; lesson: DsaLesson; lesson_xp?: number }) => { setRevealed(out.answer); setRevealedIn(out.language || "python"); if (out.lesson_xp) setLessonXp(out.lesson_xp); onLesson(out.lesson); })}>
              Show me the answer and move on</button>
          )}
          {error && <ErrorNote message={error} />}
        </div>
      )}
      {right && onContinue && (
        <div className="tsf-next">
          <button type="button" className="btn btn--primary" onClick={onContinue} autoFocus>{last ? "Finish the lesson" : "Continue"} <ArrowRight size={14} aria-hidden="true" /> <kbd>Enter</kbd></button>
        </div>
      )}
    </section>
  );
}

/** The same editor as the coach's: highlighted, brackets and quotes close themselves, Enter keeps the indent. */
function CodeBox({ code, language, onChange, label, readOnly }: { code: string; language: string; onChange: (c: string) => void; label: string; readOnly?: boolean }) {
  const caret = useRef<{ el: HTMLTextAreaElement; at: number } | null>(null);
  useLayoutEffect(() => {
    const want = caret.current;
    if (want) { want.el.selectionStart = want.el.selectionEnd = want.at; caret.current = null; }
  }, [code]);
  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.metaKey || e.ctrlKey || e.altKey || e.nativeEvent.isComposing || (e.key === "Enter" && e.shiftKey)) return;
    const el = e.currentTarget;
    if (e.key === "Tab" && !e.shiftKey) {
      e.preventDefault();
      caret.current = { el, at: el.selectionStart + 4 };
      onChange(`${code.slice(0, el.selectionStart)}    ${code.slice(el.selectionEnd)}`);
      return;
    }
    const out = editKey(code, el.selectionStart, el.selectionEnd, e.key, language);
    if (!out) return;
    e.preventDefault();
    if (out.code === code) { el.selectionStart = el.selectionEnd = out.caret; return; }
    caret.current = { el, at: out.caret };
    onChange(out.code);
  };
  const lines = Math.max(6, code.split("\n").length);
  return (
    <div className="term px-editor ts-editor">
      <div className="term__editor">
        <div className="term__gutter" aria-hidden="true">{Array.from({ length: lines }, (_, i) => <span key={i}>{i + 1}</span>)}</div>
        <div className="term__edit-area">
          <pre className="term__code term__code--under" aria-hidden="true"><code>{highlight(code, language)}{"\n"}</code></pre>
          <textarea aria-label={label} value={code} readOnly={readOnly} spellCheck={false} autoCapitalize="off" autoCorrect="off" onChange={(e) => onChange(e.target.value)} onKeyDown={onKey} />
        </div>
      </div>
    </div>
  );
}
