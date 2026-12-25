// XENIO Cloud's own page, for when the Mac is off: XENIO to talk to; what needs you, today, reminders and mail are behind its menu.
// Served by app/cloud/service.py to your own devices only.
import { AlarmClock, ArrowUp, ChevronLeft, CornerUpLeft, History, Loader2, Mic, PhoneCall, Plus, SquarePen, Sunrise, X } from "lucide-react";
import { useCallback, useEffect, useLayoutEffect, useRef, useState, useSyncExternalStore, type CSSProperties, type FormEvent, type ReactNode } from "react";
import { agentLook, type AgentLook } from "../agent/look";
import { Button, Section } from "../components/ui";
import { MailDesk } from "../mail/MailDesk";
import { Needs } from "../mail/Needs";
import { Interviews } from "../mail/Prep";
import type { MailAct, MailState } from "../mail/types";
import { usePrefersReducedMotion } from "../motion/prefers";
import { feel } from "../phone/door";
import { app, inApp, meetApp, useAppInfo, wakes } from "./app";
import { AppSettings } from "./AppSettings";
import { Chats, forget, ReadChat } from "./Chats";
import { ask, type CloudState, WORDS } from "./link";
import { CloudMenu } from "./Menu";
import { Messages } from "./Messages";
import { Mouth } from "./mouth";
import { MyDay } from "./MyDay";
import { back, chatId, go, home, onPlace, openChat, place } from "./places";
import { css, TalkHome } from "./Talk";
import { Talker, type Now } from "./talker";
import { Talked } from "./Words";

const clock = (at: string | number) => new Date(typeof at === "number" ? at * 1000 : at).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
const day = (at: number) => {
  const d = new Date(at * 1000), now = new Date();
  const days = Math.round((new Date(d).setHours(0, 0, 0, 0) - new Date(now).setHours(0, 0, 0, 0)) / 86_400_000);
  return days === 0 ? "Today" : days === 1 ? "Tomorrow" : d.toLocaleDateString([], { weekday: "short", day: "numeric", month: "short" });
};

function Reminders({ state, onState }: { state: CloudState; onState: (s: CloudState) => void }) {
  const [text, setText] = useState("");
  const [when, setWhen] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const go = async (body: Record<string, string>) => {
    setBusy(true);
    setError(null);
    try { onState(await ask<CloudState>("/api/remind", body)); setText(""); setWhen(""); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <>
      {!state.reminders.length && <p className="cl-none">No reminders. Add one here, or just tell me.</p>}
      {state.reminders.length > 0 && <ul className="ph-rows ph-rows--set">{state.reminders.map((r) => (
        <li key={r.id}><AlarmClock size={18} aria-hidden="true" /><span><strong>{r.text}</strong><span className="meta">{day(r.at)}, {clock(r.at)}{r.once ? "" : " · repeats"}</span></span>
          <button type="button" className="icon-btn" aria-label={`Remove ${r.text}`} disabled={busy} onClick={() => void go({ drop: r.id })}><X size={17} aria-hidden="true" /></button></li>
      ))}</ul>}
      <form className="cl-remind" aria-label="New reminder" onSubmit={(e: FormEvent) => { e.preventDefault(); void go({ text, when }); }}>
        <input aria-label="Remind me to" placeholder="Remind me to" value={text} maxLength={200} onChange={(e) => setText(e.target.value)} />
        <input aria-label="When" placeholder="at 5 pm, in 20 minutes" value={when} maxLength={60} onChange={(e) => setWhen(e.target.value)} />
        <Button type="submit" variant="primary" disabled={busy || !text.trim() || !when.trim()}><Plus size={16} aria-hidden="true" /> Add</Button>
      </form>
      {error && <p className="error-text" role="alert">{error}</p>}
    </>
  );
}

/** The whole conversation over the page. Going back on the phone closes it. */
function Conversation({ talker, now, onLetter }: { talker: Talker; now: Now; onLetter: (id: string) => void }) {
  const [text, setText] = useState("");
  const out = useRef<HTMLButtonElement>(null), end = useRef<HTMLDivElement>(null);
  const busy = now.phase === "sending" || now.phase === "working";
  useEffect(() => { out.current?.focus({ preventScroll: true }); }, []);
  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [now.messages.length, now.words, busy]);
  useEffect(() => {
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") back(); };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, []);
  const send = (e: FormEvent) => { e.preventDefault(); if (!text.trim()) return; feel(); void talker.type(text); setText(""); };
  return (
    <div className="cl-sheet" role="dialog" aria-modal="true" aria-labelledby="cl-sheet-h">
      <header className="ph-top">
        <button type="button" ref={out} className="ph-round ph-round--bare" aria-label="Back" onClick={back}><ChevronLeft size={25} aria-hidden="true" /></button>
        <h2 className="ph-top__where" id="cl-sheet-h">Chat</h2>
        <span className="cl-top__two">
          <button type="button" className="ph-round" aria-label="Earlier chats" onClick={() => { feel(5); go("chats"); }}><History size={20} aria-hidden="true" /></button>
          <button type="button" className="ph-round" aria-label="New chat" disabled={!now.messages.length && !now.about} onClick={() => { feel(); forget(); void talker.clear(); }}><SquarePen size={19} aria-hidden="true" /></button>
        </span>
      </header>
      <div className="cl-sheet__in">
        {now.about && <button type="button" className="cl-about" onClick={() => { feel(5); openChat(now.about!.id); }}><CornerUpLeft size={14} aria-hidden="true" /><span>Going on with <strong>{now.about.title}</strong></span></button>}
        <Talked messages={now.messages} onLetter={onLetter} onAnswer={(id, yes) => talker.answer(id, yes)} />
        {busy && <div className="cl-live" aria-live="off">
          {now.heard && now.heard !== now.messages.at(-1)?.text && <p className="cl-said__text cl-live__you">{now.heard}</p>}
          {now.words ? <p className="cl-said__text">{now.words}</p> : <p className="cl-live__doing"><Loader2 size={14} className="spin-when-motion" aria-hidden="true" /> {now.doing || "Thinking"}</p>}
        </div>}
        {now.error && <p className="error-text" role="alert">{now.error}</p>}
        <div ref={end} />
      </div>
      <form className="ph-tell cl-tell" onSubmit={send}>
        <input value={text} onChange={(e) => setText(e.target.value)} placeholder="Ask, or tell me what to do" aria-label="Tell XENIO" enterKeyHint="send" autoComplete="off" maxLength={WORDS} />
        <button type="submit" className="ph-tell__send" aria-label="Send" disabled={!text.trim()}><ArrowUp size={18} aria-hidden="true" /></button>
      </form>
    </div>
  );
}

/** One place behind the menu, with the way back and the microphone at hand. */
function Page({ title, name, onTalk, children }: { title: string; name: string; onTalk: () => void; children: ReactNode }) {
  return (
    <>
      <header className="ph-top cl-top">
        <button type="button" className="ph-round ph-round--bare" aria-label="Back" onClick={() => { feel(5); back(); }}><ChevronLeft size={25} aria-hidden="true" /></button>
        <h1 className="ph-top__where">{title}</h1>
        <button type="button" className="ph-round" aria-label="Talk to XENIO" onClick={onTalk}><Mic size={20} aria-hidden="true" /></button>
      </header>
      <main className={`ph-page ph-page--mac cl-place cl-place--${name}`} key={name}>{children}</main>
    </>
  );
}
const TITLES = { menu: "Menu", today: "Today", plan: "My day", reminders: "Reminders", messages: "Messages", mail: "Mail", interviews: "Interviews", chats: "Chats", chat: "Chat", app: "This app" };

export function CloudPage() {
  const [state, setState] = useState<CloudState | null>(null);
  const [away, setAway] = useState<string | null>(null);
  const [open, setOpen] = useState<{ id: string } | null>(null);
  const [look, setLook] = useState<AgentLook>(() => agentLook("CONNECTING"));
  const reduced = usePrefersReducedMotion();
  const at = useSyncExternalStore(onPlace, place);
  const [title, setTitle] = useState("");
  const missed = useRef(0);
  const load = useCallback(() => ask<CloudState>("/api/state").then((s) => { missed.current = 0; setState(s); setAway(null); },
    (e: Error) => { missed.current += 1; setState((s) => { if (!s || missed.current > 1) setAway(e.message); return s; }); }), []);
  const [talker] = useState(() => new Talker(new Mouth(inApp() ? (pieces) => void ask("/api/voice", { ahead: pieces }).catch(() => undefined) : null), () => void load()));
  const now = useSyncExternalStore(talker.subscribe, talker.get);
  useEffect(() => {
    void load();
    const again = () => { if (document.visibilityState === "visible") void load(); };
    const id = window.setInterval(again, 8000);
    document.addEventListener("visibilitychange", again);
    return () => { window.clearInterval(id); document.removeEventListener("visibilitychange", again); talker.close(); };
  }, [load, talker]);
  useEffect(() => {
    if (!inApp()) return;
    meetApp(() => talker.called(), () => void load(), () => { feel(14); home(); talker.named(); });
    app.ready();
  }, [load, talker]);
  const listens = wakes(useAppInfo()), idle = now.phase === "idle";
  useEffect(() => { app.wake(listens && idle); }, [listens, idle]);
  const talked = state?.talk_n;
  useEffect(() => { if (talked !== undefined && talked !== talker.last) void talker.load().catch(() => undefined); }, [talked, talker]); // also what you said on another device
  const act = useCallback<MailAct>(async (op, extra) => {
    const mail = await ask<MailState>("/api/mail", { op, ...extra });
    setState((s) => (s ? { ...s, mail } : s));
    return mail;
  }, []);
  const asking = now.phase === "listening" || now.phase === "sending";
  useLayoutEffect(() => { window.scrollTo({ top: 0 }); }, [at]); // before a letter that you asked for scrolls into view
  useEffect(() => { if (!at) window.scrollTo({ top: 0, behavior: reduced ? "auto" : "smooth" }); }, [at, asking, now.fresh, reduced]); // its words begin at the top
  const read = (id: string) => { setOpen({ id }); go("mail"); };
  const talk = () => { feel(14); home(); if (talker.get().phase === "idle") talker.press(); };
  const wait = away ? <p className="error-text" role="alert">{away}</p> : <p className="state-note" role="status"><Loader2 size={16} className="spin-when-motion" aria-hidden="true" /> One moment</p>;
  return (
    <div className={`ph cl ${at ? "cl--place" : ""}`} style={{ "--phase": css(look.key), "--phase-rim": css(look.rim), "--phase-spark": css(look.spark) } as CSSProperties}>
      <div className="ph-aura" aria-hidden="true" />
      <div hidden={at !== ""}><TalkHome talker={talker} now={now} state={state} away={away} reduced={reduced} act={act} shown={at === ""} onLook={setLook} onMenu={() => go("menu")} onWords={() => go("said")} onToday={() => go("today")} /></div>
      {at === "said" ? <Conversation talker={talker} now={now} onLetter={read} /> : at !== "" && (
        <Page title={(at === "chat" && title) || TITLES[at]} name={at} onTalk={talk}>
          {at === "menu" ? <CloudMenu state={state} /> : at === "app" ? <AppSettings /> : at === "plan" ? <MyDay /> : at === "messages" ? <Messages /> : at === "chats" ? <Chats now={now.messages} onNow={() => go("said")} onNew={() => { forget(); void talker.clear(); home(); }} />
            : at === "chat" ? <ReadChat key={chatId()} id={chatId()} talker={talker} onTitle={setTitle} onGone={(talking) => { if (talking) home(); else go("said"); }} /> : !state ? wait : at === "mail" ? <MailDesk mail={state.mail} act={act} open={open} listed /> : at === "interviews" ? <Interviews mail={state.mail} act={act} calls={app.calls()} /> : at === "reminders" ? <Reminders state={state} onState={setState} /> : (
            <>
              <section className="ph-today cl-today" aria-labelledby="cl-today-h">
                <h2 className="ph-today__label" id="cl-today-h"><Sunrise size={16} aria-hidden="true" /> Your day</h2>
                {state.today.lines.map((l, i) => <p key={`${i}-${l}`}>{l}</p>)}
                {state.today.events.length > 0 && <ul>{state.today.events.map((e) => <li key={(e.id ?? e.title) + e.start}><time>{clock(e.start)}</time> <span>{e.title}{e.location ? <span className="meta"> {e.location}</span> : null}</span></li>)}</ul>}
                {state.calendar_problem && <p className="meta">The calendar could not be read: {state.calendar_problem}</p>}
              </section>
              {(state.mail.digest?.needs.length ?? 0) > 0 && <Section title="Needs you" id="cl-needs">{app.calls() && <button type="button" className="cl-lock cl-lock--today" onClick={() => app.call()}><PhoneCall size={18} aria-hidden="true" /><span><strong>Go through it on a call</strong><span className="meta">I tell you each one, and you answer</span></span></button>}<Needs items={state.mail.digest!.needs} account={state.mail.account} act={act} onOpen={read} /></Section>}
            </>
          )}
        </Page>
      )}
    </div>
  );
}
