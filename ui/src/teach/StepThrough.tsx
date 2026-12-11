import { ChevronLeft, ChevronRight, ChevronsLeft, ChevronsRight, Footprints, Pause, Play } from "lucide-react";
import { createContext, useContext, useEffect, useMemo, useState, type KeyboardEvent } from "react";
import type { DsaTrace, DsaTraceCall, DsaTraceValue } from "../api/types";
import { ErrorNote } from "../components/ui";
import { useApp } from "../state/context";
import { highlight } from "./code";
import type { DsaSession } from "./Dsa";

/**
 * The step-through visualizer (2026-12-11): the learner's own Python (Python's tracer) or C++ (instrumented from clang's syntax tree,
 * app/teacher/stepper_cpp.py), run once in the sandbox, then played back line by line. Every value drawn is a value the code really had: arrays as cells (with i, j, left, right ... as pointers under them),
 * maps filling row by row, linked lists, trees, and the recursion tree growing call by call. No model is asked anything.
 */

const POINTER = /^(i|j|k|l|r|lo|hi|low|high|left|right|mid|start|end|slow|fast|idx|index|ptr|cur|curr|pos|row|col|front|back|head|tail)$|_(i|j|idx|index|ptr|pos)$|^(i|j)\d$/i;
const SPEEDS = [{ ms: 1100, name: "Slow" }, { ms: 600, name: "Normal" }, { ms: 250, name: "Fast" }];

/** values written as the traced language writes them: None / True in Python, nullptr / true in C++ */
interface Words { none: string; yes: string; no: string; emptySet: string }
const PY: Words = { none: "None", yes: "True", no: "False", emptySet: "set()" };
const CPP: Words = { none: "nullptr", yes: "true", no: "false", emptySet: "{}" };
const WordsOf = createContext<Words>(PY);

function fmt(v: unknown, w: Words = PY): string {
  if (v === null || v === undefined) return w.none;
  if (v === true) return w.yes;
  if (v === false) return w.no;
  if (typeof v === "string") return JSON.stringify(v);
  if (typeof v === "number") return String(v);
  if (Array.isArray(v)) return `[${v.map((x) => fmt(x, w)).join(", ")}]`;
  if (typeof v === "object" && "repr" in (v as object)) return String((v as { repr: string }).repr);
  return String(v);
}

/** one value, as the traced language would print it */
export function shown(t: DsaTraceValue | null | undefined, w: Words = PY): string {
  const f = (x: unknown) => fmt(x, w);
  if (!t) return w.none;
  switch (t.kind) {
    case "none": return w.none;
    case "bool": return t.value ? w.yes : w.no;
    case "num": return String(t.value);
    case "str": return JSON.stringify(t.value);
    case "list": return f(t.value) + (t.length > t.value.length ? ` … (${t.length})` : "");
    case "set": return t.value.length ? `{${t.value.map(f).join(", ")}}` : w.emptySet;
    case "dict": return `{${t.value.map(([k, v]) => `${f(k)}: ${f(v)}`).join(", ")}}`;
    case "linked": return t.value.length ? t.value.map(f).join(" → ") + (t.cycle ? " ↺" : "") : w.none;
    case "tree": return f(t.value);
    default: return String(t.value);
  }
}

/** the plain value, to compare with the reference answer */
function plain(t: DsaTraceValue | null): unknown {
  return t ? t.value : null;
}

const key = (v: unknown) => JSON.stringify(v);
const flat = (xs: unknown[]) => xs.every((x) => !Array.isArray(x) && !(x !== null && typeof x === "object"));

function Cells({ items, before, pointers, total, chars }: { items: unknown[]; before?: unknown[]; pointers: { name: string; at: number }[]; total: number; chars?: boolean }) {
  const shownCount = items.length;
  const w = useContext(WordsOf);
  return (
    <div className="st-cells" role="list">
      {items.map((x, i) => {
        const here = pointers.filter((p) => p.at === i);
        const changed = before !== undefined && (i >= before.length || key(before[i]) !== key(x));
        return (
          <div key={i} className="st-cell" role="listitem">
            <span className={`st-cell__v ${changed ? "is-changed" : ""}`}>{chars ? String(x) : fmt(x, w)}</span>
            <span className="st-cell__i tabular">{i}</span>
            {here.length > 0 && <span className="st-ptr">{here.map((p) => p.name).join(" ")}</span>}
          </div>
        );
      })}
      {pointers.filter((p) => p.at === shownCount && shownCount === total).length > 0 && (
        <div className="st-cell st-cell--end" role="listitem"><span className="st-cell__v">·</span><span className="st-cell__i tabular">{shownCount}</span>
          <span className="st-ptr">{pointers.filter((p) => p.at === shownCount).map((p) => p.name).join(" ")}</span></div>
      )}
      {total > shownCount && <span className="meta st-more">+{total - shownCount} more</span>}
    </div>
  );
}

function Tree({ values }: { values: unknown[] }) {
  const w = useContext(WordsOf);
  // level order, as LeetCode writes trees: [1, 2, 3, null, 4]; placed by position so the shape shows
  const levels: (unknown | undefined)[][] = [];
  type Node = { v: unknown; left?: Node | null; right?: Node | null };
  if (!values.length || values[0] === null) return <span className="meta">empty tree</span>;
  const root: Node = { v: values[0] };
  const queue: Node[] = [root];
  let i = 1;
  while (queue.length && i < values.length) {
    const n = queue.shift()!;
    if (i < values.length) { n.left = values[i] === null ? null : { v: values[i] }; if (n.left) queue.push(n.left); i++; }
    if (i < values.length) { n.right = values[i] === null ? null : { v: values[i] }; if (n.right) queue.push(n.right); i++; }
  }
  const walk = (n: Node | null | undefined, depth: number, slot: number) => {
    if (depth > 5) return;
    levels[depth] ??= Array.from({ length: 2 ** depth }, () => undefined);
    if (!n) return;
    levels[depth]![slot] = n.v;
    walk(n.left, depth + 1, slot * 2);
    walk(n.right, depth + 1, slot * 2 + 1);
  };
  walk(root, 0, 0);
  while (levels.length && levels[levels.length - 1]!.every((x) => x === undefined)) levels.pop();
  return (
    <div className="st-tree">
      {levels.map((row, d) => (
        <div key={d} className="st-tree__row" style={{ gridTemplateColumns: `repeat(${row.length}, minmax(0, 1fr))` }}>
          {row.map((v, s) => <span key={s} className={v === undefined ? "st-tree__gap" : "st-tree__node"}>{v === undefined ? "" : fmt(v, w)}</span>)}
        </div>
      ))}
    </div>
  );
}

function Value({ name, v, before, pointers }: { name: string; v: DsaTraceValue; before?: DsaTraceValue; pointers: { name: string; at: number }[] }) {
  const w = useContext(WordsOf);
  const same = before !== undefined && before.kind === v.kind ? before : undefined;
  const changed = before === undefined || key(before) !== key(v);
  if ((v.kind === "list" && v.value.length && flat(v.value)) || (v.kind === "list" && !v.value.length)) {
    const mine = pointers.filter((p) => p.at <= v.length);
    return (
      <div className="st-var st-var--wide">
        <span className="st-var__name">{name} <span className="meta">{v.type === "list" ? "" : v.type} len {v.length}</span></span>
        {v.value.length ? <Cells items={v.value} before={same?.kind === "list" ? same.value : undefined} pointers={mine} total={v.length} /> : <span className="st-chip">[]</span>}
      </div>
    );
  }
  if (v.kind === "list" && v.value.every((r) => Array.isArray(r))) {
    const rows = v.value as unknown[][];
    const old = same?.kind === "list" ? (same.value as unknown[][]) : undefined;
    return (
      <div className="st-var st-var--wide">
        <span className="st-var__name">{name} <span className="meta">{v.length} × {rows[0]?.length ?? 0}</span></span>
        <div className="st-grid">{rows.map((r, i) => <div key={i} className="st-grid__row"><span className="st-cell__i tabular">{i}</span><Cells items={r} before={old?.[i]} pointers={[]} total={r.length} /></div>)}</div>
      </div>
    );
  }
  if (v.kind === "str" && pointers.length && v.length <= 40 && v.length > 0) {
    return (
      <div className="st-var st-var--wide">
        <span className="st-var__name">{name} <span className="meta">len {v.length}</span></span>
        <Cells items={[...v.value]} before={same?.kind === "str" ? [...same.value] : undefined} pointers={pointers.filter((p) => p.at <= v.length)} total={v.length} chars />
      </div>
    );
  }
  if (v.kind === "dict") {
    const old = new Map((same?.kind === "dict" ? same.value : []).map(([k, x]) => [key(k), key(x)]));
    return (
      <div className="st-var st-var--wide">
        <span className="st-var__name">{name} <span className="meta">{v.type === "dict" ? "" : v.type} {v.length} key{v.length === 1 ? "" : "s"}</span></span>
        {v.value.length ? (
          <table className="st-map"><tbody>
            {v.value.map(([k, x]) => {
              const was = old.get(key(k));
              return <tr key={key(k)} className={same === undefined ? "" : was === undefined ? "is-new" : was !== key(x) ? "is-changed" : ""}><td>{fmt(k, w)}</td><td aria-hidden="true">→</td><td>{fmt(x, w)}</td></tr>;
            })}
          </tbody></table>
        ) : <span className="st-chip">{"{}"}</span>}
        {v.length > v.value.length && <span className="meta">+{v.length - v.value.length} more</span>}
      </div>
    );
  }
  if (v.kind === "set") {
    const old = new Set((same?.kind === "set" ? same.value : []).map(key));
    return (
      <div className="st-var st-var--wide">
        <span className="st-var__name">{name} <span className="meta">set of {v.length}</span></span>
        <div className="st-set">{v.value.length ? v.value.map((x) => <span key={key(x)} className={`st-chip ${same !== undefined && !old.has(key(x)) ? "is-new" : ""}`}>{fmt(x, w)}</span>) : <span className="st-chip">{w.emptySet}</span>}</div>
      </div>
    );
  }
  if (v.kind === "linked") {
    return (
      <div className="st-var st-var--wide">
        <span className="st-var__name">{name} <span className="meta">linked list</span></span>
        <div className="st-linked">{v.value.length ? v.value.map((x, i) => <span key={i} className="st-linked__node">{fmt(x, w)}</span>) : <span className="st-chip">{w.none}</span>}
          {v.value.length > 0 && <span className="meta">{v.cycle ? "↺ back into the list" : `→ ${w.none}`}</span>}</div>
      </div>
    );
  }
  if (v.kind === "tree") {
    return (
      <div className="st-var st-var--wide">
        <span className="st-var__name">{name} <span className="meta">tree</span></span>
        <Tree values={v.value} />
      </div>
    );
  }
  return <div className="st-var"><span className="st-var__name">{name}</span><span className={`st-chip ${changed && before !== undefined ? "is-changed" : ""}`}>{shown(v, w)}</span></div>;
}

function CallTree({ calls, at, now, path }: { calls: DsaTraceCall[]; at: number; now: number | null; path: Set<number> }) {
  const w = useContext(WordsOf);
  const kids = useMemo(() => {
    const m = new Map<number | null, DsaTraceCall[]>();
    for (const c of calls) m.set(c.parent, [...(m.get(c.parent) ?? []), c]);
    return m;
  }, [calls]);
  const node = (c: DsaTraceCall) => {
    if (c.start > at) return null;
    const done = c.done !== undefined && c.done <= at;
    const args = Object.entries(c.args).map(([k, v]) => `${k}=${shown(v, w)}`).join(", ");
    return (
      <li key={c.id}>
        <span className={`st-call ${c.id === now ? "is-now" : path.has(c.id) ? "is-path" : done ? "is-done" : ""}`}>
          {c.fn}({args.length > 60 ? `${args.slice(0, 60)}…` : args}){done && c.ret ? <b> → {shown(c.ret, w)}</b> : null}
        </span>
        {(kids.get(c.id) ?? []).some((k) => k.start <= at) && <ul>{(kids.get(c.id) ?? []).map(node)}</ul>}
      </li>
    );
  };
  return <ul className="st-calls" aria-label="Calls so far">{(kids.get(null) ?? []).map(node)}</ul>;
}

export function StepThrough({ s }: { s: DsaSession }) {
  const { app } = useApp();
  const [caseAt, setCaseAt] = useState(0);
  const [trace, setTrace] = useState<DsaTrace | null>(null);
  const [lines, setLines] = useState<string[]>([]);  // the code that was traced (the editor may have moved on)
  const [at, setAt] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(600);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const traceable = s.language === "python" || s.language === "cpp";  // C++ since 2026-12-11
  const [tracedIn, setTracedIn] = useState(s.language);
  const words = tracedIn === "cpp" ? CPP : PY;
  const last = trace ? trace.steps.length - 1 : 0;

  useEffect(() => {
    if (!playing || !trace) return;
    if (at >= last) { setPlaying(false); return; }
    const t = setTimeout(() => setAt((a) => Math.min(a + 1, last)), speed);
    return () => clearTimeout(t);
  }, [playing, at, last, trace, speed]);

  const run = async () => {
    setBusy(true); setError(null); setPlaying(false);
    try {
      const out = await app.api.changeLearning({ action: "dsa_trace", id: s.problem.id, language: s.language, code: s.code, case: s.cases[caseAt] }) as unknown as { trace: DsaTrace };
      setTrace(out.trace); setLines(s.code.split("\n")); setTracedIn(s.language); setAt(0);
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  const onKey = (e: KeyboardEvent<HTMLDivElement>) => {
    if (!trace || (e.target as HTMLElement).tagName === "SELECT") return;
    if (e.key === "ArrowRight") { e.preventDefault(); setPlaying(false); setAt((a) => Math.min(a + 1, last)); }
    if (e.key === "ArrowLeft") { e.preventDefault(); setPlaying(false); setAt((a) => Math.max(a - 1, 0)); }
  };

  const step = trace?.steps[at];
  const top = step?.stack[step.stack.length - 1];
  const before = useMemo(() => {  // the same call's variables one step back: what changed is lit
    if (!trace || !top) return undefined;
    for (let j = at - 1; j >= 0; j--) {
      const t = trace.steps[j]!.stack.at(-1);
      if (t && t.call === top.call) return t.vars ?? undefined;
    }
    return undefined;
  }, [trace, at, top]);
  const pointers = useMemo(() => Object.entries(top?.vars ?? {}).flatMap(([name, v]) =>
    v.kind === "num" && typeof v.value === "number" && Number.isInteger(v.value) && v.value >= 0 && POINTER.test(name) ? [{ name, at: v.value }] : []), [top]);
  const path = useMemo(() => new Set((step?.stack ?? []).map((f) => f.call)), [step]);
  const what = !step ? "" : step.event === "call" ? `Calls ${top?.fn ?? ""}` : step.event === "line" ? `About to run line ${step.line}`
    : step.event === "return" ? `${top?.fn ?? ""} returns ${shown(step.ret, words)}` : step.event === "exception" ? `${step.error} on line ${step.line}` : `Stopped: ${step.error}`;
  const doneRight = trace && trace.result && trace.expected !== null && trace.expected !== undefined ? key(plain(trace.result)) === key(trace.expected) : null;
  const anyOrder = s.problem.signature?.compare === "any_order";

  return (
    <WordsOf.Provider value={words}>
    <div className="st" onKeyDown={onKey}>
      <div className="st-head">
        <label className="sr-only" htmlFor={`st-case-${s.problem.id}`}>Testcase to step through</label>
        <select id={`st-case-${s.problem.id}`} className="px-timer" value={caseAt} onChange={(e) => setCaseAt(Number(e.target.value))}>
          {s.cases.map((_, i) => <option key={i} value={i}>Case {i + 1}</option>)}
        </select>
        <button type="button" className="px-btn px-btn--run" disabled={busy || !traceable || !s.code.trim() || !s.cases.length} onClick={() => void run()}>
          <Footprints size={14} aria-hidden="true" /> {busy ? "Tracing…" : trace ? "Trace again" : "Step through my code"}
        </button>
        <span className="meta">Your code, run once in the sandbox; every value shown is real. No AI.</span>
      </div>
      {!traceable && <p className="st-note">Step-through runs Python and C++: switch the language to watch your code run line by line.</p>}
      {error && <ErrorNote message={error} />}
      {trace && trace.error && !trace.steps.length && <ErrorNote message={trace.error} />}
      {trace && trace.steps.length > 0 && step && (
        <>
          <div className="st-controls" role="group" aria-label="Step controls">
            <button type="button" className="px-icon" onClick={() => { setPlaying(false); setAt(0); }} disabled={at === 0} aria-label="First step"><ChevronsLeft size={15} /></button>
            <button type="button" className="px-icon" onClick={() => { setPlaying(false); setAt((a) => Math.max(a - 1, 0)); }} disabled={at === 0} aria-label="Step back"><ChevronLeft size={15} /></button>
            <button type="button" className="px-icon st-play" onClick={() => { if (at >= last) setAt(0); setPlaying((p) => !p); }} aria-label={playing ? "Pause" : "Play"}>
              {playing ? <Pause size={15} /> : <Play size={15} />}</button>
            <button type="button" className="px-icon" onClick={() => { setPlaying(false); setAt((a) => Math.min(a + 1, last)); }} disabled={at >= last} aria-label="Step forward"><ChevronRight size={15} /></button>
            <button type="button" className="px-icon" onClick={() => { setPlaying(false); setAt(last); }} disabled={at >= last} aria-label="Last step"><ChevronsRight size={15} /></button>
            <input type="range" className="st-slider" min={0} max={last} value={at} onChange={(e) => { setPlaying(false); setAt(Number(e.target.value)); }} aria-label="Step" />
            <span className="meta tabular">{at + 1} / {last + 1}</span>
            <label className="sr-only" htmlFor={`st-speed-${s.problem.id}`}>Speed</label>
            <select id={`st-speed-${s.problem.id}`} className="px-timer" value={speed} onChange={(e) => setSpeed(Number(e.target.value))}>
              {SPEEDS.map((x) => <option key={x.ms} value={x.ms}>{x.name}</option>)}
            </select>
          </div>
          <p className={`st-now ${step.event === "error" || step.event === "exception" ? "is-bad" : step.event === "return" ? "is-ret" : ""}`} role="status">{what}</p>
          <div className="st-body">
            <pre className="st-code" aria-label="Your code, the line about to run marked">
              {lines.map((line, i) => (
                <div key={i} className={`st-code__line ${i + 1 === step.line ? (step.event === "error" || step.event === "exception" ? "is-bad" : "is-now") : ""}`}>
                  <span className="st-code__n tabular">{i + 1}</span><code>{highlight(line || " ", tracedIn)}</code>
                </div>
              ))}
            </pre>
            <div className="st-state">
              {step.stack.length > 1 && (
                <p className="meta st-stack">Call stack: {step.stack.map((f) => `${f.fn}:${f.line}`).join(" → ")}</p>
              )}
              <div className="st-vars" aria-label={`Variables in ${top?.fn ?? "the call"}`}>
                {top?.vars && Object.keys(top.vars).length ? Object.entries(top.vars).map(([name, v]) => (
                  <Value key={name} name={name} v={v} before={before ? (before[name] ?? undefined) : undefined}
                    pointers={v.kind === "list" || v.kind === "str" ? pointers.filter((p) => p.name !== name) : []} />
                )) : <span className="meta">No variables yet.</span>}
              </div>
              {trace.calls.length > 1 && (
                <div className="st-tree-box"><h4>Recursion tree</h4><CallTree calls={trace.calls} at={at} now={step.call} path={path} /></div>
              )}
              {trace.stdout && step.out > 0 && <pre className="st-out" aria-label="What it printed">{trace.stdout.slice(0, step.out)}</pre>}
            </div>
          </div>
          {at === last && (
            <p className={`st-end ${trace.error ? "is-bad" : doneRight === true ? "is-ok" : doneRight === false && !anyOrder ? "is-bad" : ""}`}>
              {trace.cut ? `Stopped after ${trace.steps.length} steps: a loop that never ends, or a big input. Try a smaller testcase.`
                : trace.error ? `It crashed: ${trace.error}`
                : <>Returned <code>{shown(trace.result, words)}</code>{trace.expected !== null && trace.expected !== undefined ? <> · expected <code>{fmt(trace.expected, words)}</code>{anyOrder ? " (any order)" : ""} {doneRight ? "✓" : anyOrder ? "" : "✗"}</> : null}</>}
            </p>
          )}
          <p className="meta">Input: {trace.input.join(", ")}</p>
        </>
      )}
    </div>
    </WordsOf.Provider>
  );
}
