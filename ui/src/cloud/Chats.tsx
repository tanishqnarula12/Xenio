// Your chats on the phone: those you had here, and those of your Mac, which brings them to the server (app/cloud/chats.py). Find one, read it, go on with it.
import { ArrowUp, ChevronRight, History, Loader2, Mic, Pin, Search, SquarePen, X } from "lucide-react";
import { useEffect, useLayoutEffect, useMemo, useRef, useState, type ComponentType, type CSSProperties, type FormEvent } from "react";
import { type ChatPart, PARTS, partOf } from "../chats";
import { feel } from "../phone/door";
import { ask, type Said, WORDS } from "./link";
import { openChat } from "./places";
import type { Talker } from "./talker";

type Rich = ComponentType<{ text: string; className?: string }>;
const rich = () => import("../components/RichText").then((m): Rich => m.RichText); // tables, code and diagrams: only fetched when a chat is read

export interface ChatRow { id: string; title: string; at: number; pinned: boolean; n: number; text: string; kind?: string }
interface Chat { id: string; title: string; at: number; messages: { who: "you" | "xenio"; at: number; text: string }[] }

const DAY = 86_400_000;
const midnight = (d: Date) => new Date(d).setHours(0, 0, 0, 0);
export function when(at: number, now = new Date()): string {
  const d = new Date(at * 1000), days = Math.round((midnight(now) - midnight(d)) / DAY);
  if (days <= 0) return "Today";
  if (days === 1) return "Yesterday";
  if (days < 7) return "This week";
  return d.toLocaleDateString([], { month: "long", ...(d.getFullYear() === now.getFullYear() ? {} : { year: "numeric" }) });
}
const short = (at: number) => {
  const d = new Date(at * 1000), days = Math.round((midnight(new Date()) - midnight(d)) / DAY);
  return days < 1 ? d.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }) : days < 7 ? d.toLocaleDateString([], { weekday: "short" }) : d.toLocaleDateString([], { day: "numeric", month: "short" });
};
/** Without the marks of its writing: a line in a list is only words. */
const plain = (text: string) => text.replace(/```\w*|[*_`#>|]+/g, "").replace(/\s+/g, " ").trim();

function Marked({ text, find }: { text: string; find: string }) {
  const at = find ? text.toLowerCase().indexOf(find.toLowerCase()) : -1;
  return at < 0 ? <>{text}</> : <>{text.slice(0, at)}<mark>{text.slice(at, at + find.length)}</mark>{text.slice(at + find.length)}</>;
}

let part: ChatPart = "chat"; // as long as the app is open
let kept: ChatRow[] | null = null; // coming back to the list, it stands there at once, and is asked for again
export const forget = () => { kept = null; };

/** The list. ``now``: the chat that you are in. */
export function Chats({ now, onNow, onNew }: { now: Said[]; onNow: () => void; onNew: () => void }) {
  const [rows, setRows] = useState<ChatRow[] | null>(kept);
  const [query, setQuery] = useState("");
  const [shown, setShown] = useState(part);
  const [asked, setAsked] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [again, setAgain] = useState(0);
  useEffect(() => { const id = window.setTimeout(() => setAsked(query.trim()), query.trim() ? 220 : 0); return () => window.clearTimeout(id); }, [query]);
  useEffect(() => {
    let here = true;
    const load = () => ask<{ chats: ChatRow[] }>("/api/chats", { op: "list", q: asked }).then(({ chats }) => { if (!here) return; setRows(chats); setError(null); if (!asked) kept = chats; }, (e: Error) => { if (here) setError(e.message); });
    void load();
    const id = window.setInterval(() => { if (document.visibilityState === "visible" && !asked) void load(); }, 20_000); // what you say on the Mac comes in by itself
    return () => { here = false; window.clearInterval(id); };
  }, [asked, again]);
  const groups = useMemo(() => {
    const out: { name: string; rows: ChatRow[] }[] = [];
    for (const r of (rows ?? []).filter((x) => asked || partOf(x.kind) === shown)) {
      const name = r.pinned ? "Pinned" : when(r.at);
      if (out.at(-1)?.name === name) out.at(-1)!.rows.push(r); else out.push({ name, rows: [r] });
    }
    return out;
  }, [rows, asked, shown]);
  const last = now.at(-1), first = now.find((m) => m.who === "you") ?? now[0];
  let n = 0;
  return (
    <div className="cc">
      <div className="cc-find">
        <Search size={18} aria-hidden="true" />
        <input type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search in all chats" aria-label="Search in all chats" enterKeyHint="search" autoComplete="off" maxLength={100} />
        {query && <button type="button" className="cc-find__x" aria-label="Clear the search" onClick={() => setQuery("")}><X size={17} aria-hidden="true" /></button>}
      </div>
      {!asked && (
        <div className="cc-top">
          {last && first && <button type="button" className="cc-now" onClick={() => { feel(); onNow(); }}><i aria-hidden="true" /><span><small>Now</small><strong>{plain(first.text)}</strong><span>{plain(last.text)}</span></span><ChevronRight size={18} aria-hidden="true" /></button>}
          <button type="button" className="cc-new" onClick={() => { feel(); onNew(); }}><SquarePen size={18} aria-hidden="true" /> New chat</button>
        </div>
      )}
      {!asked && (
        <div className="cc-parts" role="tablist" aria-label="Which chats">
          {PARTS.map((p) => <button key={p.id} type="button" role="tab" aria-selected={shown === p.id} onClick={() => { feel(5); part = p.id; setShown(p.id); }}>{p.name}</button>)}
        </div>
      )}
      {error && <p className="error-text" role="alert">{error} <button type="button" className="ph-pill" onClick={() => setAgain((x) => x + 1)}>Try again</button></p>}
      {!rows && !error && <ul className="cc-rows cc-rows--wait" aria-label="Getting your chats">{[72, 54, 63, 48, 58].map((w) => <li key={w}><span style={{ width: `${w}%` }} /><span /></li>)}</ul>}
      {rows && !asked && rows.length > 0 && !groups.length && <p className="cl-none">{PARTS.find((p) => p.id === shown)!.none}</p>}
      {rows?.length === 0 && <p className="cl-none">{asked ? `Nothing with “${asked}”.` : last ? "Your earlier chats stand here." : "No chats yet. Those from your Mac come by themselves while it is on."}</p>}
      {groups.map((g) => (
        <section key={g.name} aria-label={g.name}>
          <h2 className="cc-day">{g.name === "Pinned" && <Pin size={13} aria-hidden="true" />}{g.name}</h2>
          <ul className="cc-rows">
            {g.rows.map((r) => (
              <li key={r.id} style={{ "--i": Math.min(n++, 9) } as CSSProperties}>
                <a href={`#chat/${r.id}`} onClick={(e) => { e.preventDefault(); feel(5); openChat(r.id); }}>
                  <strong><Marked text={r.title} find={asked} /></strong><time dateTime={new Date(r.at * 1000).toISOString()}>{short(r.at)}</time><span><Marked text={plain(r.text)} find={asked} /></span></a></li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}

/** Pictures are searched for on the Mac: here only their place is said. */
const readable = (text: string) => text.replace(/```(?:images?|pictures)\n[\s\S]*?(?:```|$)/g, "*Pictures: open this chat on your Mac to see them.*");

/** One chat, to read. What you write under it goes on with it. */
export function ReadChat({ id, talker, onTitle, onGone }: { id: string; talker: Talker; onTitle: (title: string) => void; onGone: (talk: boolean) => void }) {
  const [read, setRead] = useState<{ chat: Chat; RichText: Rich } | null>(null);
  const chat = read?.chat ?? null, Words = read?.RichText as Rich;
  const [error, setError] = useState<string | null>(null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [again, setAgain] = useState(0);
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => {
    let here = true;
    Promise.all([ask<Chat>("/api/chats", { op: "read", id }), rich()]).then(([c, RichText]) => { if (!here) return; setError(null); setRead({ chat: c, RichText }); onTitle(c.title); }, (e: Error) => { if (here) setError(e.message); });
    return () => { here = false; };
  }, [id, onTitle, again]);
  useLayoutEffect(() => { if (chat) end.current?.scrollIntoView({ block: "end" }); }, [chat]); // it opens where you two stopped
  const go = async (words: string) => {
    if (busy) return;
    feel();
    setBusy(true);
    const well = await talker.carry(id);
    setBusy(false);
    if (!well) { setError("Your server did not answer. Nothing is lost, try again."); return; }
    forget();
    onGone(!words);
    if (words) void talker.type(words); else talker.press();
  };
  return (
    <>
      <div className="cc-read">
        {error && <p className="error-text" role="alert">{error} {!chat && <button type="button" className="ph-pill" onClick={() => setAgain((x) => x + 1)}>Try again</button>}</p>}
        {!chat && !error && <p className="state-note" role="status"><Loader2 size={16} className="spin-when-motion" aria-hidden="true" /> One moment</p>}
        {chat && <ol className="cl-talked">{chat.messages.map((m, i) => {
          const before = chat.messages[i - 1], day = m.at > 0 && (!before || midnight(new Date(before.at * 1000)) !== midnight(new Date(m.at * 1000)));
          return (
            <li key={i} className={`cl-said cl-said--${m.who}`}>
              {day && <p className="cl-said__day">{new Date(m.at * 1000).toLocaleDateString([], { weekday: "long", day: "numeric", month: "long" })}</p>}
              <span className="sr-only">{m.who === "you" ? "You: " : "XENIO: "}</span>
              {m.who === "you" ? <p className="cl-said__text">{m.text}</p> : <Words text={readable(m.text)} className="cc-rich" />}
            </li>
          );
        })}</ol>}
        <div ref={end} />
      </div>
      {chat && (
        <form className="ph-tell cl-tell cc-on" onSubmit={(e: FormEvent) => { e.preventDefault(); if (text.trim()) void go(text.trim()); }}>
          <History size={18} aria-hidden="true" />
          <input value={text} onChange={(e) => setText(e.target.value)} placeholder="Go on with this chat" aria-label="Go on with this chat" enterKeyHint="send" autoComplete="off" maxLength={WORDS} disabled={busy} />
          {text.trim() ? <button type="submit" className="ph-tell__send" aria-label="Send" disabled={busy}><ArrowUp size={18} aria-hidden="true" /></button>
            : <button type="button" className="ph-tell__send" aria-label="Go on by talking" disabled={busy} onClick={() => void go("")}>{busy ? <Loader2 size={18} className="spin-when-motion" aria-hidden="true" /> : <Mic size={18} aria-hidden="true" />}</button>}
        </form>
      )}
    </>
  );
}
