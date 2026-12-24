import { ArrowUp, Check, Download, Ear, Keyboard, Loader2, Mic, Monitor, Play, Square, X, Zap } from "lucide-react";
import { useEffect, useRef, useState, useSyncExternalStore, type FormEvent } from "react";
import { Agent } from "../agent/Agent";
import type { AgentLook } from "../agent/look";
import type { useAgentPhase } from "../agent/phase";
import type { ToolActivity } from "../api/types";
import { PendingApprovals } from "../components/Conversation";
import { GrantChip, PlansToStart } from "../components/Decisions";
import { PhantomBanner } from "../components/Phantom";
import { IconButton } from "../components/ui";
import { useReducedMotion } from "../motion/motion";
import { friendlyTool } from "../orb/machine";
import { greeting } from "../pages/greeting";
import { useSubtitle, VoiceBars } from "../pages/Home";
import { useApp, useAppState } from "../state/context";
import { href } from "../state/router";
import { feel, install } from "./door";
import type { PhoneEars } from "./useEars";

const QUICK = ["Pause the music", "Next song", "Turn it up", "Open YouTube", "What's on my calendar today?", "Read my new email", "What's left on my list?"];
const SONG = ["Pause the music", "Next song", "Turn it down", "Turn it up", "Who sings this?"];

const words = (title: string) => {
  const text = friendlyTool(title.split(":")[0] ?? title);
  return text.charAt(0).toUpperCase() + text.slice(1);
};

/** What XENIO is doing on the Mac, step by step, while it does it. */
export function Steps({ tools }: { tools: ToolActivity[] }) {
  return (
    <ol className="ph-steps" aria-label="What XENIO is doing on your Mac">
      {tools.slice(-3).map((t) => {
        const done = t.status === "completed", failed = t.status === "failed";
        const Icon = done ? Check : failed ? X : Loader2;
        return (
          <li key={t.id} className={done ? "is-done" : failed ? "is-failed" : "is-now"}>
            <Icon size={14} className={done || failed ? "" : "spin-when-motion"} aria-hidden="true" />
            <span>{words(t.title)}</span><span className="sr-only">{done ? "done" : failed ? "did not work" : "now"}</span>
          </li>
        );
      })}
    </ol>
  );
}

function InstallCard() {
  const canInstall = useSyncExternalStore(install.subscribe, install.ready, () => false);
  const [later, setLater] = useState(() => { try { return localStorage.getItem("xenio.install-later") === "1"; } catch { return false; } });
  if (!canInstall || later) return null;
  return (
    <div className="ph-card">
      <Download size={18} aria-hidden="true" /><p><strong>Make XENIO an app</strong><span>Its own icon, full screen</span></p>
      <button type="button" className="ph-pill ph-pill--main" onClick={() => { feel(); void install.ask(); }}>Install</button>
      <IconButton label="Not now" icon={X} onClick={() => { setLater(true); try { localStorage.setItem("xenio.install-later", "1"); } catch { /* asked again next time */ } }} />
    </div>
  );
}

/** Asked once: the phone wants a tap before it lets a page use the microphone. */
function HeyCard({ ears }: { ears: PhoneEars }) {
  return (
    <div className="ph-card">
      <Ear size={18} aria-hidden="true" /><p><strong>Say “Hey XENIO”</strong><span>Talk without touching</span></p>
      <button type="button" className="ph-pill ph-pill--main" onClick={() => { feel(); ears.turnOn(); }}>Turn on</button>
      <IconButton label="Not now" icon={X} onClick={ears.turnOff} />
    </div>
  );
}

/** Tell your Mac something in writing. The bolt is Reflex: on, it goes straight to XENIO's hands. */
export function Tell({ act, onAct, onDone, focus = false }: { act: boolean; onAct: () => void; onDone?: () => void; focus?: boolean }) {
  const { app } = useApp();
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const busy = useAppState((s) => Boolean(s.assistant?.turn));
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => { if (focus) input.current?.focus(); }, [focus]);
  const send = async (e: FormEvent) => {
    e.preventDefault();
    if (!text.trim() || sending) return;
    feel();
    setSending(true);
    if (await app.send(text)) { setText(""); input.current?.blur(); onDone?.(); }
    setSending(false);
  };
  return (
    <form className={`ph-tell ${act ? "ph-tell--act" : ""}`} onSubmit={(e) => void send(e)}>
      <button type="button" className="ph-tell__act" aria-pressed={act} onPointerDown={(e) => e.preventDefault()} onClick={() => { feel(act ? 6 : [6, 40, 12]); onAct(); }}
        aria-label={act ? "Reflex is on: XENIO acts on your Mac's screen at once" : "Switch Reflex on: XENIO acts on your Mac's screen at once"}><Zap size={18} aria-hidden="true" /></button>
      <input ref={input} value={text} onChange={(e) => setText(e.target.value)} placeholder={act ? "Do this on my Mac" : "Ask, or tell your Mac"} aria-label="Tell XENIO"
        enterKeyHint="send" autoComplete="off" maxLength={32000} />
      {busy && !text.trim() ? <button type="button" className="ph-tell__send ph-tell__send--stop" aria-label="Stop XENIO" onClick={() => { feel(); void app.cancel(); }}><Square size={13} aria-hidden="true" /></button>
        : <button type="submit" className="ph-tell__send" aria-label="Send" disabled={sending || !text.trim()} onPointerDown={(e) => e.preventDefault()}><ArrowUp size={18} aria-hidden="true" /></button>}
    </form>
  );
}

/** Talk: tap and speak, it sends when you stop. While XENIO works or speaks, it stops it. */
function Talk({ level, onPress }: { level: (() => number) | null; onPress: () => void }) {
  const { app } = useApp();
  const assistant = useAppState((s) => s.assistant);
  const voice = useAppState((s) => s.voice);
  const canHear = useAppState((s) => s.snapshot?.voice.stt ?? false);
  const now = voice.listening ? { label: "Stop and send", icon: Mic, act: () => void app.toggleListening(), mode: "on" }
    : voice.speaking ? { label: "Stop speaking", icon: Square, act: () => app.stopSpeaking(), mode: "stop" }
    : assistant?.turn ? { label: "Stop XENIO", icon: Square, act: () => void app.cancel(), mode: "stop" }
    : assistant?.paused ? { label: "Resume XENIO", icon: Play, act: () => void app.api.setPaused(false), mode: "" }
    : { label: canHear ? "Talk to XENIO" : "Voice input is not set up", icon: Mic, act: () => void app.toggleListening(), mode: "" };
  const Icon = now.icon;
  return (
    <button type="button" className={`ph-talk talk-btn ${now.mode ? `talk-btn--${now.mode}` : ""}`} aria-label={now.label} aria-pressed={voice.listening}
      disabled={now.mode === "" && !assistant?.paused && (!canHear || voice.transcribing || assistant?.connection !== "connected")}
      onClick={() => { feel(voice.listening ? 6 : 14); onPress(); now.act(); }}>
      <span className="talk-btn__ring" aria-hidden="true" />
      {voice.listening || voice.speaking ? <VoiceBars level={level} /> : <Icon className="talk-btn__icon" size={now.mode === "stop" ? 22 : 30} aria-hidden="true" />}
    </button>
  );
}

/** Home on the phone: XENIO itself, and three buttons under it like a camera's. Everything else comes only when it is needed. */
export function PhoneHome({ ears, phase, look, act, onAct, onScreen }: { ears: PhoneEars; phase: ReturnType<typeof useAgentPhase>; look: AgentLook; act: boolean; onAct: () => void; onScreen: () => void }) {
  const { app } = useApp();
  const reduced = useReducedMotion();
  const tools = useAppState((s) => s.tools);
  const turn = useAppState((s) => Boolean(s.assistant?.turn));
  const voiceError = useAppState((s) => s.voiceError);
  const approvals = useAppState((s) => s.approvals.length);
  const subtitle = useSubtitle();
  const [taps, setTaps] = useState(0);
  const [typing, setTyping] = useState(false);
  const hello = greeting();
  const canHear = useAppState((s) => s.snapshot?.voice.stt === true);
  const idle = phase.state === "IDLE" && !phase.music;
  const line = !idle ? phase.sentence : ears.state === "on" ? "Say “Hey XENIO”" : ears.state === "tap" ? "Tap me once, then just say “Hey XENIO”" : `${hello}${/[?!]$/.test(hello) ? "" : "."}`;
  useEffect(() => { if (approvals) feel([12, 60, 12]); }, [approvals]);
  const quick = (q: string) => { feel(); setTaps((n) => n + 1); setTyping(false); void app.send(q); };
  return (
    <div className={`ph-home ${typing ? "ph-home--typing" : ""}`}>
      <section className="ph-stage" aria-labelledby="ph-state">
        <Agent state={phase.state} label={phase.label} look={look} reducedMotion={reduced} level={phase.level} tap={taps} music={false} />
      </section>
      <section className="ph-words">
        <h1 id="ph-state" aria-live="polite" key={phase.label}>{phase.label}</h1>
        {voiceError ? <p className="ph-said ph-said--error" role="alert">{voiceError}</p>
          : subtitle ? (
            <p className={`ph-said ph-said--${subtitle.who}`} aria-live={subtitle.live ? "off" : "polite"}>
              <span className="sr-only">{subtitle.who === "you" ? "You said: " : "XENIO: "}</span><span className="ph-said__words">{subtitle.text}</span>
              {subtitle.more && <a href={href("chat")}>See all of it</a>}
            </p>
          ) : <p className={`ph-said ${idle && ears.state === "on" ? "ph-said--hey" : ""}`}>{line}</p>}
      </section>
      <section className="ph-act" aria-label="Your Mac">
        <PhantomBanner />
        {approvals > 0 && <div className="ph-asks"><GrantChip /><PendingApprovals compact /></div>}
        <PlansToStart />
        {turn && tools.length > 0 ? <Steps tools={tools} /> : !approvals && !typing && (canHear && ears.state === "ask" ? <HeyCard ears={ears} /> : <InstallCard />)}
      </section>
      {typing ? (
        <section className="ph-type" aria-label="Type">
          <ul className="ph-quick" aria-label="Quick commands">
            {(phase.music ? SONG : QUICK).map((q) => <li key={q}><button type="button" onPointerDown={(e) => e.preventDefault()} onClick={() => quick(q)}>{q}</button></li>)}
          </ul>
          <div className="ph-type__row"><IconButton label="Close the keyboard" icon={X} onClick={() => setTyping(false)} /><Tell act={act} onAct={onAct} onDone={() => setTyping(false)} focus /></div>
        </section>
      ) : (
        <nav className="ph-keys" aria-label="XENIO">
          <button type="button" className="ph-key" onClick={() => { feel(); setTyping(true); }}><Keyboard size={24} aria-hidden="true" /><span>Type</span></button>
          <Talk level={phase.level} onPress={() => setTaps((n) => n + 1)} />
          <button type="button" className="ph-key" onClick={() => { feel(); onScreen(); }}><Monitor size={24} aria-hidden="true" /><span>My Mac</span></button>
        </nav>
      )}
    </div>
  );
}
