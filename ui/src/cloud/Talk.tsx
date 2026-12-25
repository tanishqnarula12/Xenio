// The first thing you see while your Mac is away: XENIO itself. Tap and talk, or type; what it did stands under its words.
import { ArrowUp, CalendarDays, Check, Keyboard, LockKeyhole, Menu, MessagesSquare, Mic, PhoneCall, Square, WifiOff, X } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { Agent } from "../agent/Agent";
import { agentLook, type AgentLook } from "../agent/look";
import type { OrbState } from "../api/types";
import { VoiceBars } from "../components/VoiceBars";
import { IconButton } from "../components/ui";
import { LetterCard } from "../mail/LetterCard";
import type { MailAct } from "../mail/types";
import { greeting } from "../pages/greeting";
import { feel } from "../phone/door";
import { app, unseen, useAppInfo, useMusic, wakes } from "./app";
import { WORDS, type CloudState } from "./link";
import type { Now, Talker } from "./talker";
import { Ask, Did, Links } from "./Words";

const QUICK = ["How does my day look?", "What needs my attention?", "Who replied to me?", "When is my next interview?", "Any new important mail?", "What's on my list?", "Will it rain today?"];
const LOOKS = /^(look_|find_|read_|search_|weather|outreach)/;

/** The phase that the figure shows, and its name. ``yours``: what waits for you, in two or three words. ``away``: the server does not answer. */
export function phaseOf(now: Now, yours: string, away: boolean, done: boolean, music = false): { state: OrbState; label: string } {
  if (now.phase === "listening") return { state: "LISTENING", label: "Listening" };
  if (now.phase === "speaking") return { state: "SPEAKING", label: "Speaking" };
  if (now.weak) return { state: "CONNECTING", label: "Trying again" };
  if (now.phase === "sending") return { state: "PROCESSING", label: "One moment" };
  if (now.phase === "working") return !now.doing ? { state: "THINKING", label: now.words ? "Writing" : "Thinking" } : { state: LOOKS.test(now.tool) ? "SEARCHING" : "EXECUTING", label: now.doing };
  if (away) return { state: "DISCONNECTED", label: "Not connected" };
  if (now.error) return { state: "ERROR", label: "That did not work" };
  if (yours) return { state: "WAITING_APPROVAL", label: yours };
  return done ? { state: "COMPLETED", label: "Done" } : { state: "IDLE", label: music ? "Vibing" : "Ready" };
}

export const css = (c: readonly number[]) => `rgb(${c.join(" ")})`;

/** The screen is longer than the phone: then its buttons stand over what is under them. */
function useLong(): [(el: HTMLElement | null) => void, boolean] {
  const [el, setEl] = useState<HTMLElement | null>(null);
  const [long, setLong] = useState(false);
  useEffect(() => {
    if (!el) return;
    const seen = new ResizeObserver(() => setLong(el.offsetHeight > window.innerHeight + 8));
    seen.observe(el);
    return () => seen.disconnect();
  }, [el]);
  return [setEl, long];
}

/** "Done" is a moment, not a state to stay in. */
function useDone(now: Now): boolean {
  const last = now.messages.at(-1), n = now.phase === "idle" && last && last.n === now.fresh && (last.did?.length || last.letter) ? last.n : 0;
  const [seen, setSeen] = useState(0);
  useEffect(() => { if (!n) return; feel([10, 50, 14]); const id = window.setTimeout(() => setSeen(n), 2600); return () => window.clearTimeout(id); }, [n]);
  return n > 0 && seen !== n;
}

function Type({ talker, onClose }: { talker: Talker; onClose: () => void }) {
  const [text, setText] = useState("");
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => { input.current?.focus(); }, []);
  const go = (words: string) => { if (!words.trim()) return; feel(); void talker.type(words); setText(""); onClose(); };
  return (
    <section className="ph-type" aria-label="Type">
      <ul className="ph-quick" aria-label="Often asked">{QUICK.map((q) => <li key={q}><button type="button" onPointerDown={(e) => e.preventDefault()} onClick={() => go(q)}>{q}</button></li>)}</ul>
      <div className="ph-type__row"><IconButton label="Close the keyboard" icon={X} onClick={onClose} />
        <form className="ph-tell cl-tell" onSubmit={(e: FormEvent) => { e.preventDefault(); go(text); }}>
          <input ref={input} value={text} onChange={(e) => setText(e.target.value)} placeholder="Ask, or tell me what to do" aria-label="Tell XENIO" enterKeyHint="send" autoComplete="off" maxLength={WORDS} />
          <button type="submit" className="ph-tell__send" aria-label="Send" disabled={!text.trim()} onPointerDown={(e) => e.preventDefault()}><ArrowUp size={18} aria-hidden="true" /></button>
        </form></div>
    </section>
  );
}

export function TalkHome({ talker, now, state, away, reduced, act, shown, onLook, onMenu, onWords, onToday }: {
  talker: Talker; now: Now; state: CloudState | null; away: string | null; reduced: boolean; act: MailAct; /** Home is what you see */ shown: boolean; onLook: (look: AgentLook) => void; onMenu: () => void; onWords: () => void; onToday: () => void;
}) {
  const [taps, setTaps] = useState(0);
  const [typing, setTyping] = useState(false);
  const [screen, long] = useLong();
  const wall = useRef<HTMLDivElement>(null), ring = useRef<HTMLSpanElement>(null);
  /** The room moves with the song: only see-through and size, so it costs the phone next to nothing. */
  const pulse = useCallback((bass: number, beat: number) => {
    if (wall.current) wall.current.style.opacity = (0.35 * bass + 0.65 * beat).toFixed(2);
    if (ring.current) { ring.current.style.opacity = (0.15 * bass + 0.7 * beat).toFixed(2); ring.current.style.transform = `scale(${(1.34 - 0.3 * beat).toFixed(3)})`; }
  }, []);
  const last = now.messages.at(-1);
  const answer = now.phase !== "sending" && now.phase !== "working" && now.phase !== "listening" && last?.who === "xenio" && last.n === now.fresh ? last : null;
  const letter = answer?.letter ? state?.mail.waiting.find((l) => l.id === answer.letter) : undefined;
  const sent = answer?.letter && !letter ? state?.mail.done.find((l) => l.id === answer.letter && l.state === "sent") : undefined;
  const done = useDone(now);
  const plays = useMusic() && shown;
  const info = useAppInfo(), hidden = unseen(info), calm = now.phase === "idle" && !answer && !now.error && !away;
  const phase = phaseOf(now, answer?.ask ? "Your call" : letter ? "Ready to send" : "", away !== null, done, plays);
  const music = plays && phase.state === "IDLE";
  const look = useMemo(() => agentLook(phase.state, { tool: now.tool, writing: now.phase === "working" && !now.doing && now.words !== "", music }), [phase.state, now.tool, now.phase, now.doing, now.words !== "", music]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { onLook(look); }, [look, onLook]);
  const needs = state?.mail.digest?.needs.length ?? 0;
  const busy = now.phase === "sending" || now.phase === "working";
  const hello = greeting();
  const steps = busy ? now.steps.slice(-3) : []; // what it does right now is the heading
  const talk = now.phase === "listening" ? { label: "Stop and send", icon: Mic, mode: "on" } : now.phase === "speaking" ? { label: "Stop speaking", icon: Square, mode: "stop" }
    : busy ? { label: "Stop XENIO", icon: Square, mode: "stop" } : { label: "Talk to XENIO", icon: Mic, mode: "" };
  const Icon = talk.icon;
  return (
    <section ref={screen} className={`cl-home ${answer && (letter || answer.ask || answer.links?.length) ? "cl-home--full" : ""} ${letter ? "cl-home--letter" : ""} ${long ? "cl-home--long" : ""}`} aria-labelledby="cl-state">
      <header className="ph-top">
        <button type="button" className="ph-round" aria-label="Menu" onClick={() => { feel(5); onMenu(); }}><Menu size={21} aria-hidden="true" /></button>
        {state?.phone && app.macs() ? <button type="button" className="ph-reflex cl-tomac" aria-label={state.mac ? "My Mac, it is on" : "My Mac, it is away"} onClick={() => { feel(); if (now.phase === "speaking") talker.press(); app.mac(state.phone!); }}><i className={state.mac ? "is-on" : undefined} aria-hidden="true" /> My Mac</button>
          : <p className="cl-where">XENIO Mobile</p>}
        <button type="button" className="ph-round" aria-label="Chat" onClick={() => { feel(5); onWords(); }}><MessagesSquare size={20} aria-hidden="true" /></button>
      </header>
      <div className="ph-stage"><Agent state={phase.state} label={phase.label} look={look} reducedMotion={reduced} level={talker.level} tap={taps} music={music} onPulse={pulse} /></div>
      <div ref={wall} className="cl-beat" aria-hidden="true" />
      <div className="ph-words">
        <h1 id="cl-state" aria-live="polite" key={phase.label}>{phase.label}</h1>
        {now.error ? <p className="ph-said ph-said--error" role="alert">{now.error}</p>
          : now.weak ? <p className="ph-said"><WifiOff size={16} aria-hidden="true" /> The internet is weak here. Nothing is lost.</p>
          : busy && now.words ? <p className="ph-said ph-said--xenio cl-answer" aria-live="off">{now.words}</p>
          : busy && now.heard ? <p className="ph-said ph-said--you"><span className="sr-only">You said: </span><span className="ph-said__words">{now.heard}</span></p>
          : answer ? <p className="ph-said ph-said--xenio cl-answer" aria-live="polite">{answer.text}</p>
          : <p className="ph-said">{now.phase === "listening" ? "I send it when you stop." : busy ? "" : away ?? (state?.mac ? "Your Mac is on. I am here too." : <><span>{hello}{/[?!]$/.test(hello) ? "" : "."}</span> <span>Your Mac is away, I am here.</span></>)}</p>}
        {calm && wakes(info) && <p className="cl-name">Say “Hey XENIO”</p>}
      </div>
      <div className="ph-act">
        {calm && hidden && <button type="button" className="cl-lock" onClick={() => { feel(); app.ask(hidden); }}><LockKeyhole size={18} aria-hidden="true" /><span><strong>My calls do not reach your lock screen</strong><span className="meta">Touch here, and switch it on for XENIO Mobile</span></span></button>}
        {calm && !hidden && needs > 1 && app.calls() && <button type="button" className="cl-lock" onClick={() => { feel(); app.call(); }}><PhoneCall size={18} aria-hidden="true" /><span><strong>{needs} things need you</strong><span className="meta">Go through them on a call</span></span></button>}
        {steps.length > 0 && <ol className="ph-steps" aria-label="What XENIO did so far">{steps.map((s, i) => <li key={`${now.steps.length - steps.length + i}-${s}`} className="is-done"><Check size={14} aria-hidden="true" /><span>{s}</span></li>)}</ol>}
        {answer?.did && answer.did.length > 0 && <Did did={answer.did} />}
        {sent && <Did did={[`Sent to ${sent.to_address}`]} />}
        {answer?.links && answer.links.length > 0 && <Links links={answer.links} />}
        {answer?.ask && <Ask ask={answer.ask} onAnswer={(id, yes) => talker.answer(id, yes)} />}
        {letter && state && <ul className="cl-letter"><LetterCard key={letter.id} letter={letter} mail={state.mail} act={act} /></ul>}
      </div>
      {typing ? <Type talker={talker} onClose={() => setTyping(false)} /> : (
        <nav className="ph-keys cl-keys" aria-label="XENIO">
          <button type="button" className="ph-key" aria-label="Type" onClick={() => { feel(); setTyping(true); }}><Keyboard size={24} aria-hidden="true" /><span>Type</span></button>
          <button type="button" className={`ph-talk talk-btn ${talk.mode ? `talk-btn--${talk.mode}` : ""}`} aria-label={talk.label} aria-pressed={now.phase === "listening"} disabled={away !== null && now.phase === "idle"}
            onClick={() => { feel(now.phase === "listening" ? 6 : 14); setTaps((n) => n + 1); talker.press(); }}>
            <span className="talk-btn__ring" aria-hidden="true" /><span ref={ring} className="cl-ring" aria-hidden="true" />
            {now.phase === "listening" || now.phase === "speaking" ? <VoiceBars level={talker.level} reduced={reduced} /> : <Icon className="talk-btn__icon" size={talk.mode === "stop" ? 22 : 30} aria-hidden="true" />}
          </button>
          <button type="button" className="ph-key" aria-label={needs ? `Today, ${needs} for you` : "Today"} onClick={() => { feel(); onToday(); }}><span className="cl-key__badge"><CalendarDays size={24} aria-hidden="true" />{needs > 0 && <i aria-hidden="true">{needs > 9 ? "9+" : needs}</i>}</span><span>Today</span></button>
        </nav>
      )}
    </section>
  );
}
