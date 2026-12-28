import { AudioLines, CalendarCheck2, Ghost, GraduationCap, History, Mail, MessageSquarePlus, Moon, MoreHorizontal, MousePointer2, Pencil, Pin, PinOff, Search, Share, Trash2 } from "lucide-react";
import { ShareDialog } from "../components/Share";
import { useEffect, useRef, useState, type CSSProperties } from "react";
import { createPortal } from "react-dom";
import type { ChatSummary } from "../api/types";
import { agentLook, type RGB } from "../agent/look";
import { type ChatPart, PARTS, partOf } from "../chats";
import { Composer, PendingApprovals, Transcript } from "../components/Conversation";
import { GrantChip, PlansToStart } from "../components/Decisions";
import { Button, IconButton, Loaded } from "../components/ui";
import { useOrbState } from "../components/useOrbState";
import { useApp, useAppState } from "../state/context";
import { href } from "../state/router";
import { useResource } from "../state/useResource";
import { greeting } from "./greeting";

const css = (c: RGB) => `rgb(${c.join(" ")})`;
/** One tap instead of an empty page: what XENIO is asked for most. */
const STARTS = [["What does my day look like?", CalendarCheck2], ["Is there anything new in my mail?", Mail], ["Quiz me on something I learned", GraduationCap]] as const;

/** The empty chat's greeting, by the hour, as Claude's: calm, one line. */
function whenOf(iso: string, now = new Date()): string {
  const day = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const days = Math.round((day(now) - day(new Date(iso))) / 86_400_000);
  if (days <= 0) return "Today";
  if (days === 1) return "Yesterday";
  if (days < 8) return "Previous 7 days";
  if (days < 31) return "Previous 30 days";
  return "Earlier";
}

/** What a chat was, beside its name where it is not plain from the part it stands in. */
const MARKS = { phantom: [Ghost, "Phantom Mode"], reflex: [MousePointer2, "Reflex"], evening: [Moon, "Evening call"] } as const;

/** Your conversations, as in Claude or ChatGPT: pinned ones on top, then newest first, each named by its topic (a model names it after the
 *  first answer). They stand in three parts: yours, those in which XENIO worked on your screen (Reflex, Phantom Mode), and your evening calls. A search
 *  looks through the words of all of them. */
function ChatList({ onPicked, onNew }: { onPicked: () => void; onNew: () => void }) {
  const { app } = useApp();
  const busy = useAppState((s) => Boolean(s.assistant?.turn));
  const [typed, setTyped] = useState("");
  const [query, setQuery] = useState("");
  const [picked, setPicked] = useState<ChatPart | null>(null); // until you choose: the part with the chat you are in
  const [asking, setAsking] = useState<string | null>(null);
  const [menu, setMenu] = useState<string | null>(null);
  const [renaming, setRenaming] = useState<string | null>(null);
  const [clearing, setClearing] = useState(false);
  useEffect(() => { const t = setTimeout(() => setQuery(typed.trim()), 250); return () => clearTimeout(t); }, [typed]);
  const list = useResource((signal) => app.api.chats(query, signal), ["chats"], [query]);
  const failed = (title: string) => (e: Error) => app.store.notify({ tone: "danger", title, message: e.message });
  const open = (chat: ChatSummary) => {
    if (busy) return;
    void app.api.changeChat(chat.id, "open").then(onPicked, failed("That chat could not be opened"));
  };
  const remove = (id: string) => {
    setAsking(null);
    void app.api.changeChat(id, "delete").catch(failed("That chat could not be deleted"));
  };
  const pin = (chat: ChatSummary) => {
    setMenu(null);
    void app.api.changeChat(chat.id, chat.pinned ? "unpin" : "pin").catch(failed(chat.pinned ? "That chat could not be unpinned" : "That chat could not be pinned"));
  };
  const rename = (chat: ChatSummary, title: string) => {
    setRenaming(null);
    const name = title.trim();
    if (!name || name === chat.title) return;
    void app.api.renameChat(chat.id, name).catch(failed("That chat could not be renamed"));
  };
  const part = picked ?? partOf(list.data?.chats.find((c) => c.id === list.data?.current)?.kind);
  return (
    <aside className="chat-side" aria-label="Your chats">
      <Button variant="quiet" className="chat-side__new" onClick={onNew}><MessageSquarePlus size={16} aria-hidden="true" /> New chat</Button>
      <label className="chat-side__search">
        <Search size={14} aria-hidden="true" />
        <input type="search" value={typed} placeholder="Search" aria-label="Search your chats" onChange={(e) => setTyped(e.target.value)} />
      </label>
      {!query && (
        <div className="chat-filter" role="tablist" aria-label="Which chats">
          {PARTS.map((p) => (
            <button key={p.id} type="button" role="tab" aria-selected={part === p.id} title={p.what} className="chat-filter__tab" onClick={() => { setPicked(p.id); setMenu(null); }}>{p.name}</button>
          ))}
        </div>
      )}
      <div className="chat-side__list">
        <Loaded resource={list} what="your chats">
          {(data) => {
            const shown = query ? data.chats : data.chats.filter((c) => partOf(c.kind) === part);
            if (!shown.length) return <p className="meta chat-group">{query ? "No chat has those words." : PARTS.find((p) => p.id === part)!.none}</p>;
            let group = "";
            return shown.map((chat) => {
              const when = chat.pinned ? "Pinned" : whenOf(chat.updated);
              const heading = when !== group ? when : null;
              group = when;
              const mark = chat.kind && chat.kind !== "chat" && (query || part === "reflex") ? MARKS[chat.kind] : null;
              const Mark = mark?.[0];
              return (
                <div key={chat.id}>
                  {heading && <p className="chat-group">{chat.pinned && <Pin size={11} aria-hidden="true" />}{heading}</p>}
                  {asking === chat.id ? (
                    <div className="chat-item__confirm" role="group" aria-label={`Delete ${chat.title}?`}>
                      <span>Delete this chat?</span>
                      <Button variant="quiet" onClick={() => remove(chat.id)}>Delete</Button>
                      <Button variant="quiet" onClick={() => setAsking(null)}>Keep</Button>
                    </div>
                  ) : renaming === chat.id ? (
                    <form className="chat-item chat-item--rename" onSubmit={(e) => { e.preventDefault(); rename(chat, String(new FormData(e.currentTarget).get("title") ?? "")); }}>
                      <input name="title" className="chat-item__input" defaultValue={chat.title} maxLength={80} aria-label="Chat name" autoFocus
                        onFocus={(e) => e.currentTarget.select()} onBlur={(e) => rename(chat, e.currentTarget.value)}
                        onKeyDown={(e) => { if (e.key === "Escape") { e.preventDefault(); setRenaming(null); } }} />
                    </form>
                  ) : (
                    <div className={`chat-item ${chat.id === data.current ? "chat-item--current" : ""} ${menu === chat.id ? "chat-item--menu" : ""}`}>
                      <button type="button" className="chat-item__open" aria-disabled={busy} aria-current={chat.id === data.current ? "true" : undefined} title={mark ? `${chat.title} · ${mark[1]}` : chat.title} onClick={() => open(chat)}>
                        {Mark && <Mark size={13} className="chat-item__kind" aria-label={mark![1]} />}
                        <span className="chat-item__title" key={chat.title}>{chat.title}</span>
                      </button>
                      <IconButton className="chat-item__more" label={`More for ${chat.title}`} icon={MoreHorizontal} aria-haspopup="menu" aria-expanded={menu === chat.id}
                        onClick={() => setMenu((v) => v === chat.id ? null : chat.id)} />
                      {menu === chat.id && (
                        <ChatMenu onClose={() => setMenu(null)} items={[
                          { label: chat.pinned ? "Unpin" : "Pin", icon: chat.pinned ? PinOff : Pin, run: () => pin(chat) },
                          { label: "Rename", icon: Pencil, run: () => { setMenu(null); setRenaming(chat.id); } },
                          { label: "Delete", icon: Trash2, run: () => { setMenu(null); setAsking(chat.id); }, danger: true },
                        ]} />
                      )}
                    </div>
                  )}
                </div>
              );
            });
          }}
        </Loaded>
      </div>
      <div className="chat-side__foot">
        <span>Kept on this Mac only.</span>
        {clearing ? (
          <span role="group" aria-label="Delete all chats?">Delete every chat? <button type="button" onClick={() => { setClearing(false); void app.api.deleteAllChats().catch(failed("The chats could not be deleted")); }}>Yes, delete all</button> · <button type="button" onClick={() => setClearing(false)}>Keep them</button></span>
        ) : <button type="button" onClick={() => setClearing(true)}>Delete all chats</button>}
      </div>
    </aside>
  );
}

interface MenuItem { label: string; icon: typeof Pin; run: () => void; danger?: boolean }

/** A chat's small menu: Pin, Rename, Delete. Arrow keys move, Esc or a click outside closes it. */
function ChatMenu({ items, onClose }: { items: MenuItem[]; onClose: () => void }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    ref.current?.querySelector<HTMLButtonElement>("button")?.focus();
    const away = (e: PointerEvent) => { if (!ref.current?.parentElement?.contains(e.target as Node)) onClose(); };
    document.addEventListener("pointerdown", away);
    return () => document.removeEventListener("pointerdown", away);
  }, [onClose]);
  const keys = (e: React.KeyboardEvent) => {
    const all = [...(ref.current?.querySelectorAll<HTMLButtonElement>("button") ?? [])];
    const at = all.indexOf(document.activeElement as HTMLButtonElement);
    if (e.key === "Escape") { e.preventDefault(); onClose(); }
    else if (e.key === "ArrowDown") { e.preventDefault(); all[(at + 1) % all.length]?.focus(); }
    else if (e.key === "ArrowUp") { e.preventDefault(); all[(at - 1 + all.length) % all.length]?.focus(); }
  };
  return (
    <div className="chat-menu" role="menu" ref={ref} onKeyDown={keys}>
      {items.map(({ label, icon: Icon, run, danger }) => (
        <button key={label} type="button" role="menuitem" className={`chat-menu__item ${danger ? "chat-menu__item--danger" : ""}`} onClick={run}>
          <Icon size={14} aria-hidden="true" /> {label}
        </button>
      ))}
    </div>
  );
}

/**
 * A normal chat, for when talking is not what is wanted: the whole conversation on one page, no orb, and typed replies stay on screen. It is the same
 * conversation as Home and the floating orb, through the same requests. What XENIO is doing is said in words above the box, only while it is doing it.
 */
export function ChatPage() {
  const { app } = useApp();
  const empty = useAppState((s) => s.conversation.length === 0 && !s.streaming);
  const busy = useAppState((s) => Boolean(s.assistant?.turn));
  const approvals = useAppState((s) => s.approvals.length);
  const answering = useAppState((s) => Boolean(s.streaming)); // the answer shows what XENIO is doing, beside its mark
  const { sentence, state } = useOrbState();
  const connected = useAppState((s) => s.assistant?.connection === "connected" && !s.assistant.paused);
  const look = agentLook(state);
  const [side, setSide] = useState(() => window.innerWidth > 820);
  const [slot, setSlot] = useState<HTMLElement | null>(null);
  const [sharing, setSharing] = useState(false);
  useEffect(() => setSlot(document.getElementById("topbar-slot")), []);
  const newConversation = () => void app.api.newConversation().catch((e: Error) =>
    app.store.notify({ tone: "danger", title: "Could not start a new conversation", message: e.message }));

  return (
    <div className={`chat-layout ${side ? "chat-layout--side" : ""} ${empty ? "chat-layout--empty" : ""}`}
      style={{ "--phase": css(look.key), "--phase-rim": css(look.rim), "--phase-spark": css(look.spark) } as CSSProperties}>
    {side && <ChatList onPicked={() => { if (window.innerWidth <= 820) setSide(false); }} onNew={() => { newConversation(); if (window.innerWidth <= 820) setSide(false); }} />}
    <div className="chat-page">
      <h1 className="sr-only">Chat</h1>
      {sharing && <ShareDialog onClose={() => setSharing(false)} />}
      {(() => {
        const bar = (
          <>
            <IconButton label={side ? "Hide your chats" : "Show your chats"} icon={History} aria-pressed={side} onClick={() => setSide((v) => !v)} />
            <IconButton label="New conversation" icon={MessageSquarePlus} onClick={newConversation} />
            <IconButton label="Share this chat" icon={Share} onClick={() => setSharing(true)} />
            <a className="icon-btn" href={href("home")} aria-label="Talk to XENIO" title="Talk to XENIO"><AudioLines size={18} aria-hidden="true" /></a>
          </>
        );
        return slot ? createPortal(bar, slot) : <div className="chat-page__bar">{bar}</div>;  // in the top bar: no row of its own
      })()}
      <div className="chat-page__scroll">
        <div className="chat-page__column">
          {empty ? (
            <div className="chat-page__empty">
              <p className="chat-page__hello">{greeting()}</p>
            </div>
          ) : <Transcript quiet />}
        </div>
      </div>
      <div className="chat-page__dock">
        <div className="chat-page__column">
          <div className="decision-tray" aria-label="Needs your decision">
            <GrantChip />
            {approvals > 0 && <PendingApprovals compact />}
            <PlansToStart />
          </div>
          {busy && !approvals && !answering && <p className="chat-status" role="status"><span className="chat-status__dot" aria-hidden="true" /> {sentence}</p>}
          <Composer autoFocus quiet disclaimer idleHint={<span className="sr-only">Enter to send, Shift+Enter for a new line. Replies stay on screen here.</span>} />
          {empty && <div className="chat-starts">{STARTS.map(([ask, Icon], i) => (
            <button key={ask} type="button" className="chat-start" style={{ animationDelay: `${120 + i * 40}ms` }} disabled={!connected || busy} onClick={() => void app.send(ask, "text", true)}><Icon size={15} aria-hidden="true" />{ask}</button>
          ))}</div>}
        </div>
      </div>
    </div>
    </div>
  );
}
