// The DSA coach (app/teacher/dsa.py, 2026-12-08): "learn DSA with XENIO in a way I can code ... something that keeps me disciplined".
// A problem to solve by writing real code, checked in the sandbox against every test, and a page that keeps the streak honest.
import { Award, Brain, Check, ChevronDown, Code2, ExternalLink, Eye, Flame, Lightbulb, ListChecks, Lock, MessageSquareCode, Play, RotateCcw, Send, X } from "lucide-react";
import { type ClipboardEvent, type DragEvent, type FormEvent, type KeyboardEvent, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import type { CodeRun, DsaAskResult, DsaChatMessage, DsaComplexity, DsaFixResult, DsaCheck, DsaExplainResult, DsaProblem, DsaRunResult, DsaStatus, DsaSubmitResult } from "../api/types";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { RichText } from "../components/RichText";
import { ErrorNote } from "../components/ui";
import { useApp, useOptionalApp } from "../state/context";
import { href } from "../state/router";
import { editKey, highlight, LANGUAGE_NAMES, RUN_LINE, TerminalBar, Thinking } from "./code";
import { ExplainBack } from "./ExplainBack";

export const KIND_WORDS: Record<DsaProblem["kind"], string> = { daily: "Today's problem", review: "Today's problem · review", extra: "Extra problem", test: "Weekly test" };
const SAVE_MS = 1200;
/** a paste this long is refused in the coach's editor: a solve counts only if it was written here (app/teacher/dsa.py) */
export const PASTE_MAX = 20;
export const FILE_EXT: Record<string, string> = { python: "py", cpp: "cpp", javascript: "js", c: "c" };

function starterFor(problem: DsaProblem, language: string): string {
  return problem.starter[language] ?? "";
}

/** LeetCode's testcases: one JSON value per parameter, starting from the examples */
export function exampleCases(problem: DsaProblem): string[][] {
  return problem.examples.map((ex) => ex.args ?? []).filter((a) => a.length > 0);
}

/** The working state of one problem, shared by the chat card and the full-screen workspace: the code, the honesty counts
 *  (typed vs pasted), run, submit, hints, the solution and explain-it-back. */
export function useDsaSession(first: DsaProblem, compact = false) {
  const ctx = useOptionalApp();
  const [problem, setProblem] = useState(first);
  const [language, setLanguage] = useState(first.language in first.languages ? first.language : Object.keys(first.languages)[0] ?? "python");
  const [code, setCode] = useState(first.code || starterFor(first, language));
  const [input, setInput] = useState(first.examples[0]?.input ?? "");
  const [run, setRun] = useState<CodeRun | null>(null);
  const [checked, setChecked] = useState<DsaSubmitResult | null>(null);
  const [busy, setBusy] = useState<"run" | "submit" | "hint" | "reveal" | "upgrade" | "ask" | "fix" | "format" | "complexity" | null>(null);
  const [analysis, setAnalysis] = useState<DsaComplexity | null>(null);  // your code's complexity, for the code it was asked about
  const [analyzing, setAnalyzing] = useState(false);  // the automatic analysis after an accepted submission (Run and Submit stay free)
  const [undo, setUndo] = useState<string | null>(null);  // the code before XENIO's last fix, until it is undone or edited further
  const [cases, setCases] = useState<string[][]>(() => exampleCases(first));
  const [judged, setJudged] = useState<DsaRunResult | null>(null);
  const [chat, setChat] = useState<DsaChatMessage[]>(first.chat ?? []);
  const [askedHint, setAskedHint] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [translating, setTranslating] = useState("");    // the language the solution is being written in
  const [untranslated, setUntranslated] = useState("");  // why it could not be, shown with the solution (never a message left on the page)
  const [confirming, setConfirming] = useState(false);
  const [open, setOpen] = useState(!compact || first.status === "open");
  const touched = useRef(Boolean(first.code));
  const typed = useRef(0);   // characters written here since XENIO was last told
  const pasted = useRef(0);
  const [pasteNote, setPasteNote] = useState(false);
  const [explanation, setExplanation] = useState("");
  const [explained, setExplained] = useState<DsaExplainResult | null>(null);
  const spent = useRef(0);   // seconds on this problem, while the page is on screen, since XENIO was last told
  const [elapsed, setElapsed] = useState(first.seconds ?? 0);
  const counts = () => {
    const out = { typed: typed.current, pasted: pasted.current, ...(spent.current ? { seconds: spent.current } : {}) };
    typed.current = 0; pasted.current = 0; spent.current = 0;
    return out;
  };
  const lines = useMemo(() => code.split("\n").length, [code]);
  const over = problem.status !== "open";

  // time is counted only while the page is visible: away from it, the clock stops
  useEffect(() => {
    if (problem.status !== "open" || compact) return;
    const tick = setInterval(() => {
      if (document.visibilityState !== "visible") return;
      spent.current += 1;
      setElapsed((n) => n + 1);
    }, 1000);
    return () => clearInterval(tick);
  }, [problem.status, compact]);
  useEffect(() => {  // and handed to XENIO about once a minute, even while just reading
    if (!ctx || compact) return;
    const flush = setInterval(() => {
      if (spent.current >= 30) void ctx.app.api.changeLearning({ action: "dsa_save", id: problem.id, language, code, ...counts() }).catch(() => undefined);
    }, 60_000);
    return () => clearInterval(flush);
  });

  // a draft is kept, so the card comes back as you left it (no event: a draft changes no record)
  useEffect(() => {
    if (!ctx || !touched.current) return;
    const t = setTimeout(() => { void ctx.app.api.changeLearning({ action: "dsa_save", id: problem.id, language, code, ...counts() }).catch(() => undefined); }, SAVE_MS);
    return () => clearTimeout(t);
  }, [ctx, problem.id, language, code]);

  const api = ctx?.app.api;
  const act = async <T,>(kind: NonNullable<typeof busy>, call: () => Promise<T>, then: (out: T) => void) => {
    if (!api) return;
    setBusy(kind); setError(null);
    try { then(await call()); } catch (e) { setError((e as Error).message); } finally { setBusy(null); }
  };
  const functionStyle = problem.style === "function";
  const execute = () => functionStyle
    ? act("run", () => api!.changeLearning({ action: "dsa_run", id: problem.id, language, code, cases }) as unknown as Promise<{ result: DsaRunResult }>,
      (out) => { setChecked(null); setRun(null); setJudged(out.result); })
    : act("run", () => api!.changeLearning({ action: "run_code", language, code, stdin: input }), (out) => { setChecked(null); setJudged(null); setRun(out.result ?? null); });
  /** an open problem from before the LeetCode-style judge, written again as class Solution (the old draft is kept by XENIO) */
  const upgrade = () => act("upgrade", () => api!.changeLearning({ action: "dsa_upgrade", id: problem.id }) as unknown as Promise<{ problem: DsaProblem }>, (out) => {
    const next = out.problem;
    const lang = language in next.languages ? language : next.language;
    setProblem(next); setLanguage(lang); setCode(starterFor(next, lang)); setCases(exampleCases(next)); touched.current = false;
    setRun(null); setJudged(null); setChecked(null); setChat(next.chat ?? []);
  });
  /** XENIO fixes the small mistakes in your code and writes the fix into the editor (only small fixes while the problem is open) */
  const fixCode = () => {
    const before = code;
    setChat((c) => [...c, { role: "you", text: "Fix the small mistakes in my code", at: new Date().toISOString() }]);
    return act("fix", () => api!.changeLearning({ action: "dsa_fix", id: problem.id, code, language }) as unknown as Promise<DsaFixResult>, (out) => {
      if (out.code !== before) { setCode(out.code); setUndo(before); touched.current = true; setJudged(null); setChecked(null); }
      setProblem(out.problem); setChat(out.problem.chat ?? []);
      if (out.counted_as_hint) setAskedHint(true);
    }).then(() => setChat((c) => (c.length && c[c.length - 1]!.role === "you" ? c.slice(0, -1) : c)));  // a refused fix leaves no question behind
  };
  const undoFix = () => { if (undo !== null) { setCode(undo); setUndo(null); } };
  /** neatly formatted by a real formatter (clang-format, ruff): no model, nothing run; Undo puts yours back */
  const formatCode = () => {
    const before = code;
    return act("format", () => api!.changeLearning({ action: "dsa_format", id: problem.id, code, language }) as unknown as Promise<{ code: string }>, (out) => {
      if (out.code && out.code !== before) { setCode(out.code); setUndo(before); touched.current = true; }
    });
  };
  /** LeetCode's Analyze Complexity: your code's time and space, beside the expected ones (one Ask XENIO question) */
  const analyze = () => act("complexity", () => api!.changeLearning({ action: "dsa_complexity", id: problem.id, code, language }) as unknown as Promise<DsaComplexity>,
    (out) => { setAnalysis(out); setProblem(out.problem); setChat(out.problem.chat ?? []); });
  /** the solution in the language being written, once the problem is over (translated once, checked against every test, then kept) */
  const solutionIn = async (lang: string) => {
    if (!api || translating) return;
    setTranslating(lang); setUntranslated("");
    const fetch = () => api.changeLearning({ action: "dsa_solution", id: problem.id, language: lang }) as unknown as Promise<{ problem: DsaProblem }>;
    try {
      const out = await fetch().catch(fetch);  // the models may be busy for a moment: once more before saying so
      setProblem((p) => (p.id === out.problem.id ? { ...p, solutions: out.problem.solutions } : p));
    } catch (e) { setUntranslated((e as Error).message); } finally { setTranslating(""); }
  };
  /** Ask XENIO, like an AI assistant: while open it coaches (no solution, counts as a hint); once over it walks through everything */
  const ask = (text: string) => {
    const words = text.trim();
    if (!words) return Promise.resolve();
    setChat((c) => [...c, { role: "you", text: words, at: new Date().toISOString() }]);
    return act("ask", () => api!.changeLearning({ action: "dsa_ask", id: problem.id, text: words, code, language }) as unknown as Promise<DsaAskResult>,
      (out) => { setProblem(out.problem); setChat(out.problem.chat ?? []); if (out.counted_as_hint) setAskedHint(true); });
  };
  const submit = (extra: { mode?: string; away?: number } = {}) => act("submit", () => api!.changeLearning({ action: "dsa_submit", id: problem.id, language, code, ...counts(), ...extra }) as unknown as Promise<DsaSubmitResult>,
    (out) => {
      setRun(null); setJudged(null); setChecked(out); setProblem(out.problem); setAnalysis(null);
      if (out.all_passed && functionStyle && api) {  // accepted: its complexity shows by itself, as on LeetCode (no Ask question used)
        setAnalyzing(true);
        void (api.changeLearning({ action: "dsa_complexity", id: problem.id, code, language, auto: true }) as unknown as Promise<DsaComplexity>)
          .then((a) => setAnalysis(a)).catch(() => undefined).finally(() => setAnalyzing(false));
      }
    });
  /** the problem as XENIO now has it (an interview started, a re-solve begun or given up); with its code when XENIO changed that too */
  const adopt = (next: DsaProblem, withCode = false) => {
    setProblem(next); setChat(next.chat ?? []);
    if (withCode) {
      const lang = next.language in next.languages ? next.language : language;
      setLanguage(lang); setCode(next.code || starterFor(next, lang)); touched.current = false;
      setRun(null); setJudged(null); setChecked(null); setAnalysis(null); setUndo(null);
    }
  };
  const hint = () => act("hint", () => api!.changeLearning({ action: "dsa_hint", id: problem.id }) as unknown as Promise<{ problem: DsaProblem }>, (out) => setProblem(out.problem));
  const reveal = () => act("reveal", () => api!.changeLearning({ action: "dsa_reveal", id: problem.id }) as unknown as Promise<{ problem: DsaProblem }>, (out) => setProblem(out.problem));
  const explain = (e: FormEvent) => {
    e.preventDefault();
    void act("submit", () => api!.changeLearning({ action: "dsa_explain", id: problem.id, text: explanation.trim() }) as unknown as Promise<DsaExplainResult>,
      (out) => { setExplained(out); setProblem(out.problem); });
  };
  const edit = (next: string) => {
    if (next.length > code.length) typed.current += next.length - code.length;
    setCode(next);
    setUndo(null);  // your own edit after a fix: Undo would throw it away
    setAnalysis(null);  // the analysis was of the code before this edit
    touched.current = true;
  };
  const reset = () => { setCode(starterFor(problem, language)); touched.current = false; setRun(null); setJudged(null); setChecked(null); };
  const onPaste = (e: ClipboardEvent<HTMLTextAreaElement>) => {
    const text = e.clipboardData.getData("text");
    if (text.length > PASTE_MAX) { e.preventDefault(); setPasteNote(true); return; }
    e.preventDefault();  // a short paste is allowed, and counted as pasted, not typed
    const el = e.currentTarget, at = el.selectionStart, end = el.selectionEnd;
    pasted.current += text.length;
    setCode(`${code.slice(0, at)}${text}${code.slice(end)}`);
    touched.current = true;
    requestAnimationFrame(() => { el.selectionStart = el.selectionEnd = at + text.length; });
  };
  const onDrop = (e: DragEvent<HTMLTextAreaElement>) => { e.preventDefault(); setPasteNote(true); };
  const switchTo = (next: string) => {
    if (!touched.current || code === starterFor(problem, language)) { setCode(starterFor(problem, next)); touched.current = false; }
    setLanguage(next);
  };
  const review = () => {
    const name = LANGUAGE_NAMES[language] ?? language;
    const failing = checked?.results.find((r) => !r.passed);
    let text = `Review my code for the DSA problem "${problem.title}" (${problem.concept}). Don't give me the full solution: point out what is wrong or slow, and the next step.`;
    if (failing && !failing.secret) text += `\n\nIt fails "${failing.name}": input ${failing.stdin.trim().slice(0, 200)}, expected ${failing.expected.slice(0, 120)}, got ${(failing.got || failing.error || "nothing").slice(0, 200)}.`;
    text += `\n\n\`\`\`${language === "cpp" ? "cpp" : language}\n${code.slice(0, 6000)}\n\`\`\`\n(${name})`;
    void ctx?.app.send(text, "text", true);
  };
  const caret = useRef<{ el: HTMLTextAreaElement; at: number } | null>(null);
  useLayoutEffect(() => {
    const want = caret.current;
    if (want) { want.el.selectionStart = want.el.selectionEnd = want.at; caret.current = null; }
  }, [code]);
  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (!e.metaKey && !e.ctrlKey && !e.altKey && !e.nativeEvent.isComposing && (e.key !== "Enter" || !e.shiftKey)) {
      const el = e.currentTarget;
      const out = editKey(code, el.selectionStart, el.selectionEnd, e.key, language);
      if (out) {
        e.preventDefault();
        if (out.code === code) { el.selectionStart = el.selectionEnd = out.caret; return; }  // typed over a closer: only the caret moves
        caret.current = { el, at: out.caret };  // put right after React writes the new text, before the next key
        edit(out.code);
        return;
      }
    }
    if (e.key === "Tab" && !e.shiftKey) {
      e.preventDefault();
      const el = e.currentTarget, s = el.selectionStart, end = el.selectionEnd;
      edit(`${code.slice(0, s)}    ${code.slice(end)}`);
      requestAnimationFrame(() => { el.selectionStart = el.selectionEnd = s + 4; });
    }
    if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); void (e.shiftKey ? submit() : execute()); }
    if (e.key === "Escape") e.currentTarget.blur();
  };

  return {
    ready: Boolean(ctx), elapsed, problem, language, code, input, setInput, run, checked, busy, error, confirming, setConfirming, open, setOpen, lines, over,
    pasteNote, setPasteNote, explanation, setExplanation, explained, execute, submit, hint, reveal, explain, edit, onPaste, onDrop, switchTo, review, onKey, reset,
    functionStyle, cases, setCases, judged, upgrade, chat, ask, askedHint, solutionIn, translating, untranslated, dismiss: () => setError(null), fixCode, undoFix, canUndo: undo !== null, formatCode, analyze, analysis, analyzing,
    adopt,
  };
}

export type DsaSession = ReturnType<typeof useDsaSession>;

/** The solution in the language you are writing: Python is the reference; another language is translated once and shown only after it passed
 *  every test of the problem, then kept. */
export function SolutionCode({ s }: { s: DsaSession }) {
  const p = s.problem;
  const lang = s.functionStyle && s.language !== "python" ? s.language : "python";
  const code = lang === "python" ? p.solution : p.solutions?.[lang];
  const name = LANGUAGE_NAMES[lang] ?? lang;
  const asked = useRef("");
  const [python, setPython] = useState(false);  // the reference shown on purpose, never instead of the language being written
  const { solutionIn, translating } = s;
  useEffect(() => {
    const key = `${p.id}:${lang}`;
    if (!code && lang !== "python" && asked.current !== key && !translating) { asked.current = key; void solutionIn(lang); }
  }, [p.id, lang, code, translating, solutionIn]);
  if (!code) {
    return (
      <>
        <p className="px-example__h">A correct solution · {name}</p>
        {s.untranslated && !translating ? (
          <div className="px-notyet">
            <p>{s.untranslated.replace(/\.?$/, ".")}</p>
            <button type="button" className="btn btn--primary btn--small" onClick={() => void solutionIn(lang)}><RotateCcw size={13} aria-hidden="true" /> Write it in {name}</button>
            {!python && <button type="button" className="btn btn--quiet btn--small" onClick={() => setPython(true)}>Show the Python one meanwhile</button>}
          </div>
        ) : <Thinking label={`Writing it in ${name} and running it against all ${p.tests.length} tests`} />}
        {python && <><p className="px-example__h">The same solution · Python</p><pre className="px-solution"><code>{highlight(p.solution, "python")}</code></pre></>}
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

/** One problem: read it, write code, run it on your own input, submit against every test. */
export function DsaWorkbench({ problem: first, compact = false }: { problem: DsaProblem; compact?: boolean }) {
  const session = useDsaSession(first, compact);
  const { ready, problem, language, code, input, setInput, run, checked, busy, error, confirming, setConfirming, open, setOpen, lines, over,
    pasteNote, setPasteNote, setExplanation, explained, execute, submit, hint, reveal, explain, edit, onPaste, onDrop, switchTo, review, onKey, reset,
    functionStyle, judged } = session;
  void setPasteNote;
  if (!ready) return null;
  return (
    <article className={`dsa ${compact ? "dsa--compact" : ""} ${problem.status === "solved" ? "is-solved" : ""}`} aria-label={`DSA problem: ${problem.title}`}>
      <header className="dsa__head">
        <p className="dsa__kicker">{KIND_WORDS[problem.kind]} · {problem.stage}</p>
        <h4 className="dsa__title">{problem.title}</h4>
        <p className="dsa__tags">
          <span className={`dsa__level dsa__level--${problem.level.toLowerCase()}`}>{problem.level}</span>
          <span>{problem.concept}</span>
          {problem.status === "solved" && <span className="dsa__badge"><Check size={13} aria-hidden="true" /> Solved</span>}
          {problem.status === "revealed" && <span className="dsa__badge dsa__badge--muted">Solution shown · back for review</span>}
          {problem.points > 0 && <span className="dsa__badge">+{problem.points} XP</span>}
        </p>
        {problem.source && (
          <p className="dsa__source">
            {problem.source.startsWith("LeetCode") ? "Classic interview problem" : "Your sheet"} · {problem.source.replace(/^From your sheet: /, "")}, in XENIO's own words
            {problem.link ? <> · <a className="link" href={problem.link} target="_blank" rel="noreferrer noopener">Open the original <ExternalLink size={12} aria-hidden="true" /></a></>
              : <span className="meta"> · the original's link opens when you finish (its page shows solutions)</span>}
          </p>
        )}
        {compact && (
          <p className="dsa__card-actions">
            <a className="btn btn--primary btn--small" href={href("practice", String(problem.id))}><Code2 size={14} aria-hidden="true" /> Open in the editor</a>
            <button type="button" className="btn btn--quiet btn--small dsa__toggle" aria-expanded={open} onClick={() => setOpen((o) => !o)}><ChevronDown size={14} aria-hidden="true" /> {open ? "Hide" : "Solve here"}</button>
          </p>
        )}
      </header>
      {open && (
        <>
          <RichText text={problem.statement} className="dsa__statement" />
          <dl className="dsa__format">
            {problem.input_format && <><dt>Input</dt><dd><RichText text={problem.input_format} /></dd></>}
            {problem.output_format && <><dt>Output</dt><dd><RichText text={problem.output_format} /></dd></>}
            {problem.constraints.length > 0 && <><dt>Limits</dt><dd><ul>{problem.constraints.map((c) => <li key={c}><code>{c}</code></li>)}</ul></dd></>}
          </dl>
          <div className="dsa__examples">
            {problem.examples.map((ex, i) => (
              <figure key={i} className="dsa__example">
                <figcaption>Example {i + 1}</figcaption>
                <div className="dsa__io"><span>Input</span><pre>{ex.input}</pre></div>
                <div className="dsa__io"><span>Output</span><pre>{ex.output}</pre></div>
                {ex.explain && <p className="meta">{ex.explain}</p>}
              </figure>
            ))}
          </div>
          {problem.hints.length > 0 && (
            <ol className="dsa__hints" aria-label="Hints">{problem.hints.map((h, i) => <li key={i}><Lightbulb size={14} aria-hidden="true" /> <RichText text={h} /></li>)}</ol>
          )}
          <figure className="term">
            <TerminalBar label={`main.${FILE_EXT[language] ?? "txt"}`}>
              <label className="sr-only" htmlFor={`dsa-lang-${problem.id}`}>Language</label>
              <select id={`dsa-lang-${problem.id}`} className="term__select" value={language} onChange={(e) => switchTo(e.target.value)}>
                {Object.entries(problem.languages).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </select>
              <button type="button" className="term__btn" onClick={reset}><RotateCcw size={13} aria-hidden="true" /> Reset</button>
              <button type="button" className="term__btn term__btn--run" disabled={busy !== null} onClick={() => void execute()} title="Run on your input (⌘↵)"><Play size={13} aria-hidden="true" /> {busy === "run" ? "Running…" : "Run"}</button>
            </TerminalBar>
            <div className="term__editor">
              <div className="term__gutter" aria-hidden="true">{Array.from({ length: lines }, (_, i) => <span key={i}>{i + 1}</span>)}</div>
              <div className="term__edit-area">
                <pre className="term__code term__code--under" aria-hidden="true"><code>{highlight(code, language)}{"\n"}</code></pre>
                <textarea aria-label="Your code" value={code} spellCheck={false} autoCapitalize="off" autoCorrect="off" rows={Math.max(8, lines)}
                  onChange={(e) => edit(e.target.value)} onKeyDown={onKey} onPaste={onPaste} onDrop={onDrop} />
              </div>
            </div>
            {!functionStyle && <label className="term__input"><span>Input</span><textarea aria-label="Input for the program" value={input} rows={Math.max(1, Math.min(6, input.split("\n").length))} spellCheck={false} onChange={(e) => setInput(e.target.value)} /></label>}
            {(run || judged || busy === "run" || busy === "submit") && (
              <div className="term__out" role="status" aria-live="polite">
                <p className="term__prompt"><span>$</span> {RUN_LINE[language] ?? "run"}</p>
                {busy === "run" && <p className="meta">Running in the sandbox…</p>}
                {busy === "submit" && <p className="meta">Running your code against all {problem.tests.length} tests…</p>}
                {run?.stdout && <pre className="term__stdout">{run.stdout}</pre>}
                {run?.stderr && <pre className="term__err">{run.stderr}</pre>}
                {run?.note && <p className="term__status">{run.note}</p>}
                {run && !run.stdout && !run.stderr && !run.note && <p className="meta">The program printed nothing.</p>}
                {run && !run.note && <p className="term__status">{run.timed_out ? "Stopped: it ran for too long." : run.phase === "compile" ? "It did not compile." : `Exit ${run.exit} · ${run.ms} ms`}</p>}
                {judged && busy !== "run" && (judged.phase === "compile" ? <pre className="term__err">{judged.error}</pre> : judged.cases.map((c, i) => (
                  <p key={i} className={c.passed ? "term__status" : "term__err"}>
                    Case {i + 1}: {c.passed ? "✓ matches" : c.timed_out ? "✗ ran out of time" : c.error ? `✗ ${c.error.split("\n").slice(-1)[0]}` : `✗ returned ${c.output || "nothing"}, expected ${c.expected || "(XENIO's solution could not answer this input)"}`}
                  </p>
                )))}
              </div>
            )}
          </figure>
          {pasteNote && <p className="dsa__note" role="status"><Lock size={13} aria-hidden="true" /> Paste is off in the coach (short bits are fine): type it yourself. That is how it sticks, and only your own work earns points.</p>}
          <div className="dsa__actions">
            <button type="button" className="btn btn--primary" disabled={busy !== null || !code.trim()} onClick={() => void submit()} title="Submit (⌘⇧↵)">
              <Send size={14} aria-hidden="true" /> {busy === "submit" ? "Checking…" : over ? "Check again" : `Submit · ${problem.tests.length} tests`}
            </button>
            {!over && problem.hints_left > 0 && <button type="button" className="btn btn--quiet" disabled={busy !== null} onClick={() => void hint()}><Lightbulb size={14} aria-hidden="true" /> Hint ({problem.hints_left} left)</button>}
            <button type="button" className="btn btn--quiet" disabled={!code.trim()} onClick={review}><MessageSquareCode size={14} aria-hidden="true" /> Review my code</button>
            {!over && <button type="button" className="btn btn--quiet" disabled={busy !== null} onClick={() => setConfirming(true)}><Eye size={14} aria-hidden="true" /> Show the solution</button>}
          </div>
          {error && <ErrorNote message={error} />}
          {checked && <Results checked={checked} />}
          {problem.status === "solved" && problem.explained !== 1 && problem.explain_left > 0 && (
            <ExplainBack id={`dsa-why-${problem.id}`} busy={busy !== null} onText={setExplanation} onSubmit={explain} onPasteBlocked={() => setPasteNote(true)} pasteMax={PASTE_MAX} />
          )}
          {(explained || problem.feedback) && (
            <p className={`dsa__feedback ${problem.explained === 1 ? "is-ok" : ""}`} role="status">
              {problem.explained === 1 ? <Check size={14} aria-hidden="true" /> : <Brain size={14} aria-hidden="true" />} {explained?.feedback || problem.feedback}
              {explained?.awards.map((a) => <span key={a.key} className="dsa__award-new"><Award size={13} aria-hidden="true" /> {a.name}</span>)}
            </p>
          )}
          {over && problem.approach && (
            <details className="dsa__solution" open={problem.status === "revealed"}>
              <summary>The approach and a model solution</summary>
              <RichText text={problem.approach} />
              <SolutionCode s={session} />
            </details>
          )}
          <p className="meta term__safe">Your code runs on this Mac in a sandbox with no network and no access to your files. Failed tries cost nothing; a hint lowers the credit a little.</p>
        </>
      )}
      {confirming && (
        <ConfirmDialog title="Show the solution?" confirmLabel="Show it" onCancel={() => setConfirming(false)} onConfirm={() => { setConfirming(false); void reveal(); }}
          body="You can still solve it after: typed by you, it counts as solved, for 30% of the XP. The idea also comes back for review tomorrow. A hint or Review my code keeps more of the XP." />
      )}
    </article>
  );
}

export function Results({ checked }: { checked: DsaSubmitResult }) {
  const failing = checked.results.find((r) => !r.passed);
  return (
    <div className={`checks ${checked.all_passed ? "checks--ok" : ""}`} role="status">
      <p className="checks__head">
        {checked.all_passed ? <>All {checked.total} tests passed.{checked.solved_now && <> Solved! +{checked.points} XP · <Flame size={14} aria-hidden="true" /> {checked.streak.current}-day streak.</>}</>
          : checked.verdict === "compile" ? "Compile Error" : `${checked.passed} of ${checked.total} tests passed.`}
      </p>
      {checked.compile_error && <pre className="term__err">{checked.compile_error}</pre>}
      {checked.all_passed && !checked.counted && (
        <p className="dsa__note dsa__note--warn"><Lock size={13} aria-hidden="true" /> It doesn't count: {checked.why}. Write it yourself here and submit again to earn it.</p>
      )}
      {checked.awards?.length > 0 && <p className="dsa__awards-new">{checked.awards.map((a) => <span key={a.key} className="dsa__award-new"><Award size={13} aria-hidden="true" /> New achievement: {a.name}</span>)}</p>}
      <ul>
        {/* every test for a short list; for a big judge set (hundreds) only the one that failed, as LeetCode shows it */}
        {checked.results.filter((r) => !r.skipped && (checked.results.length <= 12 || r === failing)).map((r, i) => (
          <li key={i} className={r.passed ? "check--ok" : "check--no"}>
            {r.passed ? <Check size={14} aria-label="Passed" /> : <X size={14} aria-label="Failed" />}
            <span>{r.name}{r.secret ? <span className="meta"> · secret: what it checks is never shown</span> : r.hidden ? <span className="meta"> · hidden</span> : null}</span>
            {r === failing && <FailDetail r={r} />}
          </li>
        ))}
      </ul>
    </div>
  );
}

function FailDetail({ r }: { r: DsaCheck }) {
  return (
    <div className="check__detail">
      {!r.secret && <p>Input: <code>{r.stdin.trim()}</code></p>}
      {!r.secret && <p>Expected: <code>{r.expected}</code></p>}
      <p>{r.timed_out ? "It ran for too long: look for a faster approach." : r.error ? <>Error: <code>{r.error}</code></> : <>Got: <code>{r.got || "(nothing)"}</code></>}</p>
      {r.stdout && <p>Your prints: <code>{r.stdout}</code></p>}
    </div>
  );
}

/** In the chat: the problem as a card to code in. */
export function DsaCard({ id }: { id: number }) {
  const { app } = useApp();
  const [problem, setProblem] = useState<DsaProblem | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    app.api.dsaProblem(id).then((p) => { if (live) setProblem(p); }, (e: Error) => { if (live) setError(e.message); });
    return () => { live = false; };
  }, [app, id]);
  if (error) return <ErrorNote message={error} />;
  if (!problem) return <div className="dsa dsa--loading"><p className="meta">Opening the problem…</p></div>;
  return <DsaWorkbench problem={problem} compact />;
}

export function Sheets({ data, busy, change }: { data: DsaStatus; busy: boolean; change: (p: Record<string, unknown>) => Promise<void> }) {
  const [name, setName] = useState("");
  const [text, setText] = useState("");
  const [adding, setAdding] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  const add = async (e: FormEvent) => {
    e.preventDefault();
    await change({ action: "dsa_import", sheet: name.trim() || "My sheet", text });
    setText(""); setAdding(false);
  };
  return (
    <div className="dsa-sheets">
      <h3 className="dsa-track__h"><ListChecks size={15} aria-hidden="true" /> Your sheets</h3>
      {data.sheets.map((sh) => (
        <div key={sh.name} className="dsa-sheet">
          <div className="dsa-roadmap__row">
            <span className="dsa-roadmap__name">{sh.name}</span>
            <span className="dsa-roadmap__bar" aria-hidden="true"><span style={{ width: `${sh.total ? Math.round((sh.solved / sh.total) * 100) : 0}%` }} /></span>
            <span className="meta tabular">{sh.solved}/{sh.total}</span>
            <button type="button" className="btn btn--quiet btn--small" disabled={busy} onClick={() => void change({ action: "dsa_sheet_next", sheet: sh.name })}>Next problem</button>
          </div>
          <button type="button" className="btn btn--quiet btn--small" aria-expanded={open === sh.name} onClick={() => setOpen(open === sh.name ? null : sh.name)}>{open === sh.name ? "Hide the list" : "Show the list"}</button>
          {open === sh.name && (
            <ol className="dsa-sheet__items">
              {sh.items.map((i, n) => (
                <li key={i.id}>
                  {(n === 0 || sh.items[n - 1]!.section !== i.section) && i.section && <p className="dsa-sheet__section">{i.section}</p>}
                  <span className={`dsa-sheet__item is-${i.status || "new"}`}>
                    {i.status === "solved" ? <Check size={13} aria-label="Solved" /> : null}{i.title}
                    {i.status !== "solved" && <button type="button" className="btn btn--quiet btn--small" disabled={busy} onClick={() => void change({ action: "dsa_sheet_item", id: i.id })}>{i.status === "open" ? "Continue" : "Practice"}</button>}
                  </span>
                </li>
              ))}
            </ol>
          )}
        </div>
      ))}
      {adding ? (
        <form className="dsa-sheet__import" onSubmit={add} aria-label="Import a sheet">
          <label>Name <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Striver A2Z" maxLength={60} /></label>
          <label className="sr-only" htmlFor="dsa-sheet-text">The problems</label>
          <textarea id="dsa-sheet-text" rows={8} value={text} onChange={(e) => setText(e.target.value)}
            placeholder={"Copy the problem list from the sheet you follow and paste it here: one problem a line, names or links.\nStep 3: Arrays\nLargest Element in an Array\nhttps://leetcode.com/problems/two-sum/\nLeetCode 853 Car Fleet"} />
          <p className="meta">Kept only on this Mac. Each problem is written for you in XENIO's own words, checked with real tests, and linked to the original once you finish.</p>
          <div className="memory-edit__actions">
            <button type="submit" className="btn btn--primary" disabled={busy || !text.trim()}>Import</button>
            <button type="button" className="btn btn--quiet" onClick={() => setAdding(false)}>Cancel</button>
          </div>
        </form>
      ) : <button type="button" className="btn btn--quiet" onClick={() => setAdding(true)}><ListChecks size={14} aria-hidden="true" /> Import a sheet (Striver's A2Z, Love Babbar's, your own)</button>}
    </div>
  );
}

/** On the Learn page: the streak, today's problem, the roadmap, and the settings that keep it a habit. */
