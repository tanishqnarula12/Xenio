import { ArrowUp, Quote, RotateCcw, Sparkles, TextSelect, X } from "lucide-react";
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type RefObject } from "react";
import { createPortal } from "react-dom";
import type { DsaLessonTalk } from "../api/types";
import { useReveal } from "../components/Reveal";
import { RichText } from "../components/RichText";
import { Thinking } from "./code";

/**
 * Mark and ask (2026-12-22: "mark and ask in teach mode so i can ask a specific thing ... like a side panel"). Select any words in a lesson
 * and a small bubble offers to ask about exactly those; the panel beside the lesson keeps the words, your question and XENIO's answer, step by
 * step. The marked words stay lit in the lesson while you ask. Layout after assistant-ui's Quote and chatcn's Selection Toolbar (21st.dev).
 */
const MARK = "xenio-mark";
const LONGEST = 1200;
const PANEL = "[data-ask-panel]";

/** a key pressed in the panel is for the panel, never the lesson's own shortcuts */
export const inAskPanel = (target: EventTarget | null) => target instanceof Element && target.closest(PANEL) !== null;

type Marks = { set: (name: string, value: unknown) => void; delete: (name: string) => void };
const marks = (): Marks | undefined => (typeof CSS === "undefined" ? undefined : (CSS as unknown as { highlights?: Marks }).highlights);
function light(range: Range | null) {
  const Highlight = (globalThis as unknown as { Highlight?: new (r: Range) => unknown }).Highlight;
  if (range && Highlight) marks()?.set(MARK, new Highlight(range)); else marks()?.delete(MARK);
}

export interface Marked { text: string; range: Range }
interface Bubble extends Marked { x: number; y: number; below: boolean }

/** What is selected inside `box`, and where its bubble goes. */
function readSelection(box: HTMLElement | null): Bubble | null {
  const sel = window.getSelection();
  if (!box || !sel || sel.isCollapsed || sel.rangeCount === 0) return null;
  const range = sel.getRangeAt(0);
  if (!box.contains(range.commonAncestorContainer)) return null;
  const text = sel.toString().replace(/\n{3,}/g, "\n\n").trim();
  if (text.length < 2) return null;
  const r = range.getBoundingClientRect?.() ?? { left: 0, width: 0, top: 0, bottom: 0 };
  const below = r.top < 120;  // no room above, under the header: it goes below the words
  return { text: text.slice(0, LONGEST), range: range.cloneRange(), below, y: below ? r.bottom + 8 : r.top - 8, x: Math.min(window.innerWidth - 130, Math.max(130, r.left + r.width / 2)) };
}

/** The bubble over the selected words. */
export function MarkBubble({ box, onAsk, onExplain }: { box: RefObject<HTMLElement | null>; onAsk: (m: Marked) => void; onExplain: (m: Marked) => void }) {
  const [at, setAt] = useState<Bubble | null>(null);
  useEffect(() => {
    let frame = 0;
    const settle = () => { cancelAnimationFrame(frame); frame = requestAnimationFrame(() => setAt(readSelection(box.current))); };
    const up = (e: Event) => { if (!inAskPanel(e.target)) settle(); };
    const gone = () => { if (window.getSelection()?.isCollapsed ?? true) setAt(null); };
    const hide = () => setAt(null);  // it would float away from its words
    document.addEventListener("pointerup", up);
    document.addEventListener("keyup", up);
    document.addEventListener("selectionchange", gone);
    window.addEventListener("scroll", hide, true);
    window.addEventListener("resize", hide);
    return () => {
      cancelAnimationFrame(frame);
      document.removeEventListener("pointerup", up); document.removeEventListener("keyup", up); document.removeEventListener("selectionchange", gone);
      window.removeEventListener("scroll", hide, true); window.removeEventListener("resize", hide);
    };
  }, [box]);
  if (!at) return null;
  const take = (then: (m: Marked) => void) => () => { const m = { text: at.text, range: at.range }; setAt(null); window.getSelection()?.removeAllRanges(); then(m); };
  return createPortal(
    <div className={`mk-bubble ${at.below ? "is-below" : ""}`} data-ask-panel style={{ left: at.x, top: at.y }} role="toolbar" aria-label="About the words you marked"
      onPointerDown={(e) => e.preventDefault() /* the selection stays while the button is pressed */}>
      <button type="button" onClick={take(onAsk)}><Sparkles size={13} aria-hidden="true" /> Ask XENIO</button>
      <span className="mk-bubble__line" aria-hidden="true" />
      <button type="button" onClick={take(onExplain)}>Explain this</button>
    </div>, document.body);
}

function Reply({ text, turn, fresh }: { text: string; turn: string; fresh: boolean }) {
  return <RichText text={useReveal(text, turn, fresh)} />;
}

const ABOUT_MARK = ["In simpler words", "Show me a tiny example", "Why is that true?"];
const ABOUT_STEP = ["What's the one idea here?", "Trace a small example with me", "When would I use this?"];

/** The panel: this step's questions and answers, and a box that holds the marked words. */
export function AskPanel({ open, close, where, step, talk, mark, dropMark, ask, now, asked }: {
  open: boolean; close: () => void; where: string; step: number; talk: DsaLessonTalk[]; mark: string; dropMark: () => void;
  /** asks and resolves once the answer is in `talk`; rejects with the reason */
  ask: (text: string, quote: string) => Promise<void>;
  /** words to explain at once ("Explain this"), and what says they were taken */
  now?: string; asked?: () => void;
}) {
  const [text, setText] = useState("");
  const [waiting, setWaiting] = useState<{ step: number; text: string; quote: string } | null>(null);
  const [failed, setFailed] = useState<{ step: number; text: string; quote: string; why: string } | null>(null);
  const field = useRef<HTMLTextAreaElement>(null);
  const log = useRef<HTMLDivElement>(null);
  const seen = useRef<Set<string>>(new Set(talk.map((m) => m.at + m.text)));  // already there: shown whole; what arrives is written out
  const here = talk.filter((m) => m.step === step);
  const pending = waiting?.step === step ? waiting : null;
  const wrong = failed?.step === step ? failed : null;

  const send = useCallback(async (words: string, quote: string) => {
    if (waiting) return;
    const turn = { step, text: words.trim() || "Explain this part to me.", quote };
    setWaiting(turn); setFailed(null); setText("");
    try { await ask(turn.text, quote); } catch (e) { setFailed({ ...turn, why: (e as Error).message }); } finally { setWaiting(null); }
  }, [ask, step, waiting]);

  useEffect(() => { if (open && now && !waiting) { asked?.(); void send("Explain this part to me.", now); } }, [open, now, waiting, asked, send]);
  useEffect(() => { if (open) field.current?.focus({ preventScroll: true }); }, [open, mark]);
  useEffect(() => { const el = log.current; if (el) el.scrollTop = el.scrollHeight; }, [here.length, pending, wrong, open, step]);
  useLayoutEffect(() => {  // the box grows with what is written, up to a few lines
    const el = field.current;
    if (el) { el.style.height = "auto"; el.style.height = `${Math.min(140, el.scrollHeight)}px`; }
  }, [text]);

  const chips = mark ? ABOUT_MARK : ABOUT_STEP;
  return createPortal(
    <aside className={`mk-panel ${open ? "is-open" : ""}`} data-ask-panel aria-label="Ask XENIO about this step" inert={!open}
      onKeyDown={(e) => { if (e.key === "Escape") { e.stopPropagation(); e.nativeEvent.stopImmediatePropagation(); close(); } }}>
      <header className="mk-panel__head">
        <span className="mk-panel__mark" aria-hidden="true"><Sparkles size={15} /></span>
        <div><h2>Ask XENIO</h2><p className="meta">{where}</p></div>
        <button type="button" className="px-icon" onClick={close} aria-label="Close the panel" title="Close (Esc)"><X size={15} aria-hidden="true" /></button>
      </header>

      <div className="mk-log" ref={log} aria-live="polite">
        {here.length === 0 && !pending && !wrong && (
          <div className="mk-empty">
            <TextSelect size={20} aria-hidden="true" />
            <p><b>Mark what you don't get.</b></p>
            <p className="meta">Select any words in the lesson and ask about exactly those. Or just write your question below.</p>
          </div>
        )}
        {here.map((m, i) => m.role === "you"
          ? <Asked key={i} text={m.text} quote={m.quote} />
          : <div key={i} className="mk-reply"><Reply text={m.text} turn={`mark-${m.at}-${i}`} fresh={!seen.current.has(m.at + m.text)} /></div>)}
        {pending && <><Asked text={pending.text} quote={pending.quote} /><Thinking label={pending.quote ? "Reading the part you marked" : "Reading this step"} /></>}
        {wrong && !pending && (
          <><Asked text={wrong.text} quote={wrong.quote} />
            <div className="mk-failed" role="alert"><p>{wrong.why}</p>
              <button type="button" className="btn btn--quiet btn--small" onClick={() => void send(wrong.text, wrong.quote)}><RotateCcw size={12} aria-hidden="true" /> Try again</button></div></>
        )}
      </div>

      <div className="mk-chips">{chips.map((c) => <button key={c} type="button" className="px-chip" disabled={waiting !== null} onClick={() => { void send(c, mark); dropMark(); }}>{c}</button>)}</div>
      <form className="mk-box" onSubmit={(e) => { e.preventDefault(); if (text.trim() || mark) { void send(text, mark); dropMark(); } }}>
        {mark && (
          <div className="mk-quote"><Quote size={12} aria-hidden="true" /><p>{mark}</p>
            <button type="button" onClick={dropMark} aria-label="Remove the marked words"><X size={13} aria-hidden="true" /></button></div>
        )}
        <div className="mk-box__row">
          <label className="sr-only" htmlFor="mk-field">Your question</label>
          <textarea ref={field} id="mk-field" rows={1} value={text} placeholder={mark ? "What about it?" : "Ask about this step…"} onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); e.currentTarget.form?.requestSubmit(); } }} />
          <button type="submit" className="mk-send" disabled={waiting !== null || (!text.trim() && !mark)} aria-label="Send your question"><ArrowUp size={15} aria-hidden="true" /></button>
        </div>
      </form>
    </aside>, document.body);
}

function Asked({ text, quote }: { text: string; quote: string }) {
  return <div className="mk-asked">{quote && <blockquote>{quote}</blockquote>}<p>{text}</p></div>;
}

/** The marked words: kept lit in the lesson until they are asked about or dropped. */
export function useMark() {
  const [mark, setMark] = useState("");
  const keep = useCallback((m: Marked) => { light(m.range); setMark(m.text); }, []);
  const drop = useCallback(() => { light(null); setMark(""); }, []);
  useEffect(() => () => light(null), []);
  return { mark, keep, drop };
}
