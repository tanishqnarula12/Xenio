// WhatsApp and the other notifications on your phone, looked through by XENIO (app/cloud/messages.py): what matters, with an answer ready for your yes, and the rest in one quiet list.
import { BellOff, Check, Loader2, MessageCircle, Send, Users, Wallet } from "lucide-react";
import { useCallback, useEffect, useId, useState, type FormEvent } from "react";
import { Button, Section } from "../components/ui";
import { feel } from "../phone/door";
import { app, inApp, useAppInfo } from "./app";
import { ask } from "./link";
import { go } from "./places";

export interface Heard {
  id: string; app: string; who: string; group: boolean; at: number; state: "" | "now" | "today" | "no" | "seen" | "done" | "answered"; say: string; asks: boolean; reply: string;
  /** its notification takes an answer */ can: boolean; last: { at: number; who: string; text: string }[];
}
export interface HeardState { on: number | null; open: Heard[]; rest: Heard[]; money: string; sent?: "sent" | "going" }

const clock = (at: number) => {
  const d = new Date(at * 1000), same = d.toDateString() === new Date().toDateString();
  return d.toLocaleString([], same ? { hour: "numeric", minute: "2-digit" } : { weekday: "short", hour: "numeric", minute: "2-digit" });
};

function Chat({ c, act }: { c: Heard; act: (body: Record<string, string>) => Promise<HeardState> }) {
  const [mine, setMine] = useState<string | null>(null); // what you typed; XENIO's answer shows only until then, and a new one never replaces your words
  const text = mine ?? c.reply;
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const id = useId();
  const run = async (body: Record<string, string>) => {
    feel();
    setBusy(true);
    setError(null);
    try { await act({ ...body, chat: c.id }); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  const send = (e: FormEvent) => { e.preventDefault(); if (text.trim() && !busy) void run({ op: "send", text }); };
  return (
    <li className="hd-chat">
      <header><strong id={id}>{c.who}</strong>{c.group && <Users size={14} aria-label="Group" />}<span className="meta">{c.app}, {clock(c.at)}</span></header>
      <p>{c.say}</p>
      <ul className="hd-said" aria-label={`Last messages of ${c.who}`}>{c.last.map((m, i) => <li key={`${m.at}-${i}`} className={m.who === "you" ? "is-you" : undefined}>{c.group && m.who !== "you" && <b>{m.who}</b>} {m.text}</li>)}</ul>
      {c.can ? (
        <form onSubmit={send} aria-labelledby={id}>
          <textarea rows={2} value={text} maxLength={1000} placeholder="Your answer" aria-label={`Answer ${c.who}`} onChange={(e) => setMine(e.target.value)} />
          <div className="button-row"><Button type="submit" variant="primary" disabled={busy || !text.trim()}>{busy ? <Loader2 size={15} className="spin-when-motion" aria-hidden="true" /> : <Send size={15} aria-hidden="true" />} Send</Button>
            <Button type="button" disabled={busy} onClick={() => void run({ op: "done" })}><Check size={15} aria-hidden="true" /> Settled</Button></div>
        </form>
      ) : <div className="button-row"><Button type="button" disabled={busy} onClick={() => void run({ op: "done" })}><Check size={15} aria-hidden="true" /> Settled</Button></div>}
      {error && <p className="error-text" role="alert">{error}</p>}
    </li>
  );
}

export function Messages() {
  const info = useAppInfo();
  const [state, setState] = useState<HeardState | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [sent, setSent] = useState("");
  const load = useCallback(() => ask<HeardState>("/api/heard").then((s) => { setState(s); setError(null); }, (e: Error) => setError(e.message)), []);
  useEffect(() => {
    void load();
    const id = window.setInterval(() => { if (document.visibilityState === "visible") void load(); }, 8000);
    return () => window.clearInterval(id);
  }, [load]);
  const act = useCallback(async (body: Record<string, string>) => { const s = await ask<HeardState>("/api/heard", body); setState(s); setSent(s.sent === "sent" ? "Sent." : s.sent ? "On its way. I tell you if your phone cannot send it." : ""); return s; }, []);
  if (!state) return error ? <p className="error-text" role="alert">{error}</p> : <p className="state-note" role="status"><Loader2 size={16} className="spin-when-motion" aria-hidden="true" /> One moment</p>;
  if (!state.on) {
    return (
      <div className="ml-start">
        <MessageCircle size={28} aria-hidden="true" />
        <h2>I go through your notifications</h2>
        <p>WhatsApp, your bank, your college: I tell you only what matters, and have your answer ready. Nothing is sent without your yes.</p>
        {info?.sees ? <p className="meta">It is on. The next notification on your phone comes here.</p>
          : inApp() && info?.sees === false ? <div className="button-row"><Button variant="primary" onClick={() => { feel(); go("app"); }}>Set it up</Button></div>
            : <p className="meta">Switch it on in XENIO Mobile on your phone: Menu, This app.</p>}
      </div>
    );
  }
  return (
    <>
      {error && <p className="error-text" role="alert">{error}</p>}
      <p className="meta hd-sent" role="status">{sent}</p>
      {state.money && <p className="hd-money"><Wallet size={17} aria-hidden="true" /> <span>{state.money}</span></p>}
      {state.open.length ? <Section title="Matters" id="hd-open"><ul className="hd-list">{state.open.map((c) => <Chat key={c.id} c={c} act={act} />)}</ul></Section>
        : <p className="cl-none">Nothing on your phone needs you.</p>}
      {state.rest.length > 0 && <Section title="The rest" id="hd-rest"><ul className="ph-rows ph-rows--set hd-rest">{state.rest.map((c) => (
        <li key={c.id}><BellOff size={17} aria-hidden="true" /><span><strong>{c.who}</strong><span className="meta">{c.last.at(-1)?.text}</span></span><span className="meta">{clock(c.at)}</span></li>))}</ul></Section>}
      <p className="meta">Say “any messages?” or “tell Priya I am coming at seven”. What I saw is forgotten after three days.{inApp() && info?.sees && <> <button type="button" className="link-button" onClick={() => { feel(5); go("app"); }}>Choose the apps</button></>}</p>
    </>
  );
}

/** In the app's settings: whether I may look, and into which apps. */
export function OtherApps() {
  const info = useAppInfo();
  const [sure, setSure] = useState(false);
  if (!info || info.sees === undefined) return null;
  const on = info.sees && info.others !== false;
  return (
    <section aria-labelledby="ca-others"><h2 className="ca-h" id="ca-others">Your other notifications</h2>
      <ul className="ph-rows ph-rows--set">
        {!info.sees ? (
          <li><MessageCircle size={18} aria-hidden="true" /><span><strong>Go through them for me</strong><span className="meta">WhatsApp, your bank, your college. I tell you only what matters, and answer when you say yes</span></span>
            <button type="button" className="ph-pill" aria-label="Allow: Go through my notifications" onClick={() => { feel(); setSure(true); app.ask("others"); }}>Allow</button></li>
        ) : (
          <li><label className="ca-row"><MessageCircle size={18} aria-hidden="true" /><span><strong>Go through them for me</strong><span className="meta">I tell you only what matters, and answer when you say yes</span></span>
            <input type="checkbox" role="switch" checked={on} onChange={(e) => { feel(5); app.set("others", e.target.checked); }} /></label></li>
        )}
        {on && info.apps?.map((a) => (
          <li key={a.id}><label className="ca-row hd-app"><span><strong>{a.name}</strong></span><input type="checkbox" role="switch" checked={a.on} onChange={(e) => { feel(5); app.see(a.id, e.target.checked); }} /></label></li>
        ))}
      </ul>
      {!info.sees && sure && <p className="meta ca-try__say">Android says “Restricted setting”? <button type="button" className="link-button" onClick={() => { feel(); app.ask("about"); }}>Open XENIO Mobile's app info</button>, touch the three dots at the top, then “Allow restricted settings”. After that press Allow here again.</p>}
      <p className="meta ca-try__say">They go to your own server. Chats are read by the model that reads your mail, for about 3 paise each. What your bank writes is read by no model, and codes for signing in never leave this phone.</p>
    </section>
  );
}
