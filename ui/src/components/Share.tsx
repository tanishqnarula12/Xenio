import { Check, Download, FileCode2, FolderOpen, Globe, Link2, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { createRoot } from "react-dom/client";
import type { Message } from "../api/types";
import type { AppController } from "../state/controller";
import { AppProvider, useApp } from "../state/context";
import type { Store } from "../state/store";
import { MessageView } from "./Conversation";
import { VerticalDiagrams } from "./RichText";
import { XenioMark } from "./XenioMark";

/**
 * Share a whole chat (2026-12-07: "something where I can flex XENIO, as it is only on my machine"). XENIO has no server
 * to host a link, so it makes the next best thing: one page of the whole conversation, drawn exactly as the chat draws it
 * (diagrams, grids, coloured code, pictures), with everything inside the file. It opens in any browser, can be sent to
 * anyone, or put on any static host. Nothing is uploaded by XENIO; the page runs no script and fetches nothing.
 */

const READY_TIMEOUT = 15_000;
const STRIP = [".msg__tools", ".msg__tool-error", ".diagram-frame__zoom", ".next-steps", ".term__actions", ".working", ".live-tools",
  ".msg-edit", ".quiz__actions", ".image-card__actions", "[data-share=skip]"];

const SHARE_CSS = `
html, body { margin: 0; background: #08090b; height: auto; }
body { color: var(--ink); font: 400 16px/1.55 var(--font, -apple-system, system-ui, sans-serif); -webkit-font-smoothing: antialiased; -webkit-text-size-adjust: 100%; }
.share-page.chat-page { height: auto; min-height: 0; display: block; }
.share-doc { max-width: 820px; margin: 0 auto; padding: 64px 28px 72px; position: relative; }
.share-doc::before { content: ""; position: absolute; inset: 0 0 auto 0; height: 360px; pointer-events: none;
  background: radial-gradient(60% 100% at 50% 0%, rgba(169,200,255,.14), transparent 70%); }
.share-doc__head { position: relative; display: grid; gap: 14px; margin-bottom: 44px; padding-bottom: 28px; border-bottom: 1px solid rgba(255,255,255,.08); }
.share-doc__brand { display: inline-flex; align-items: center; gap: 10px; color: var(--ink); font-weight: 600; letter-spacing: .32em; font-size: 13px; }
.share-doc__title { margin: 0; font-size: clamp(24px, 4vw, 34px); line-height: 1.2; letter-spacing: -.02em; font-weight: 650; overflow-wrap: anywhere; }
.share-doc__meta { margin: 0; color: var(--ink-2); font-size: 14px; }
.share-doc__meta b { color: var(--xenon); font-weight: 600; }
.share-doc .transcript { max-width: none; }
.share-doc .msg__tools { display: none; }
.share-doc__foot { margin-top: 56px; padding-top: 24px; border-top: 1px solid rgba(255,255,255,.08); display: flex; align-items: center; justify-content: center;
  gap: 10px; color: var(--ink-3); font-size: 13px; }
.share-doc__foot strong { color: var(--ink); letter-spacing: .2em; font-weight: 600; }
.share-doc .webpic__frame { cursor: default; }
.share-doc .diagram__hint, .share-doc .diagram--phone { display: none; }

/* On a phone: the reading column fills the screen, and a wide diagram keeps its real size and scrolls sideways instead of
   shrinking to an unreadable strip (2026-12-07, a chat opened from WhatsApp). */
@media (max-width: 700px) {
  .share-doc { padding: 36px 16px 48px; }
  .share-doc__head { margin-bottom: 28px; padding-bottom: 20px; }
  .share-doc .msg--assistant { grid-template-columns: 1fr; }
  .share-doc .msg--assistant > .msg__mark { display: none; }
  .share-doc .msg-mine { max-width: 92%; }
  .share-doc .diagram-frame { overflow-x: auto; -webkit-overflow-scrolling: touch; }
  .share-doc .diagram[data-wide] { width: max-content; }
  .share-doc .diagram[data-wide] svg { width: var(--natural-w) !important; max-width: none !important; height: auto !important; }
  .share-doc .diagram-frame:has(.diagram[data-wide]) + .diagram__hint { display: block; }
  .share-doc .diagram--desk { display: none; }
  .share-doc .diagram--phone { display: flex; justify-content: center; }
  .share-doc .diagram--phone svg { width: 100% !important; max-width: 100% !important; height: auto !important; max-height: none !important; }
  .share-doc .diagram__hint { margin: 6px 0 0; font-size: 12px; color: var(--ink-3); text-align: center; }
  .share-doc .term__code { font-size: 13px; padding: 12px 14px; }
  .share-doc .compare, .share-doc table { display: block; overflow-x: auto; }
}

/* As a PDF: a page as wide as a phone's reading column, dark like the app, nothing cut in half. */
@page { size: 150mm 250mm; margin: 0; }
@media print {
  html, body { background: #08090b !important; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
  .share-doc { max-width: none; padding: 26px 22px 30px; }
  .share-doc::before { display: none; }
  .share-doc__head { margin-bottom: 22px; padding-bottom: 16px; }
  .share-doc .msg--assistant { grid-template-columns: 1fr; }
  .share-doc .msg--assistant > .msg__mark { display: none; }
  .share-doc .rich { font-size: 14px !important; }
  .share-doc .term__code { font-size: 11.5px; padding: 10px 12px; white-space: pre-wrap; overflow-wrap: anywhere; }
  .share-doc .diagram-frame, .share-doc .term, .share-doc .matrix, .share-doc .compare, .share-doc .webpic, .share-doc table, .share-doc .msg-mine { break-inside: avoid; }
  .share-doc .rich__heading { break-after: avoid; }
  .share-doc .diagram--desk { display: none; }
  .share-doc .diagram--phone { display: flex; justify-content: center; }
  .share-doc .diagram--phone svg { width: auto !important; max-width: 100% !important; height: auto !important; max-height: 215mm !important; }
  .share-doc * { animation: none !important; transition: none !important; }
}

/* Motion, CSS only (the page runs no script). Emil Kowalski's rules (design-instinct): a strong ease-out, short, transform
   and opacity only, a little blur to soften it, nothing for those who asked for less. Only the header: the words of the
   chat are never hidden waiting for an animation. */
@keyframes share-in { from { opacity: 0; transform: translateY(12px); filter: blur(6px); } to { opacity: 1; transform: none; filter: none; } }
@media screen and (prefers-reduced-motion: no-preference) {
  .share-doc__head > * { animation: share-in .7s cubic-bezier(.23,1,.32,1) both; }
  .share-doc__head > :nth-child(2) { animation-delay: .08s; }
  .share-doc__head > :nth-child(3) { animation-delay: .16s; }
}
`;

/** The page's heading: how the chat began, in full (the list's name stops at 64 characters). */
export function shareHeading(title: string, messages: Message[]): string {
  const first = messages.find((m) => m.role === "user")?.text.replace(/\s+/g, " ").trim() ?? "";
  if (!first) return title;
  if (first.length <= 200) return first;
  return first.slice(0, 200).replace(/\s+\S*$/, "") + "…";
}

function ShareDocument({ title, messages, when }: { title: string; messages: Message[]; when: string }) {
  const answers = messages.filter((m) => m.role === "assistant").length;
  const questions = messages.length - answers;
  return (
    <div className="chat-page share-page">
      <article className="share-doc">
        <header className="share-doc__head">
          <span className="share-doc__brand"><XenioMark size={20} /> XENIO</span>
          <h1 className="share-doc__title">{shareHeading(title, messages)}</h1>
          <p className="share-doc__meta">A conversation with <b>XENIO</b> · {when} · {questions} {questions === 1 ? "question" : "questions"}, {answers} {answers === 1 ? "answer" : "answers"}</p>
        </header>
        <div className="transcript">
          {messages.map((m) => <MessageView key={m.id} message={m} />)}
        </div>
        <footer className="share-doc__foot"><XenioMark size={16} /> Made with <strong>XENIO</strong></footer>
      </article>
    </div>
  );
}

function escapeHtml(text: string): string {
  return text.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]!);
}

/** The app's own styles, as written: the page looks exactly like the chat. Read from the source, not from the browser's parsed
rules: Chrome writes a `font` shorthand that uses a variable back out empty (the page came out in a serif). */
async function pageCss(): Promise<string> {
  const parts: string[] = [];
  for (const node of Array.from(document.querySelectorAll<HTMLStyleElement | HTMLLinkElement>("style, link[rel=stylesheet]"))) {
    if (node instanceof HTMLStyleElement) { parts.push(node.textContent ?? ""); continue; }
    try {
      const url = new URL(node.href, location.href);
      if (url.origin !== location.origin) continue;
      parts.push(await (await fetch(url)).text());
    } catch {
      const sheet = node.sheet;
      try { if (sheet) parts.push(Array.from(sheet.cssRules).map((r) => r.cssText).join("\n")); } catch { /* not readable: left out */ }
    }
  }
  return parts.join("\n").replace(/@font-face\s*\{[^}]*\}/g, "").replace(/<\/style/gi, "<\\/style");
}

function pending(root: HTMLElement): boolean {
  if (root.querySelector(".diagram--loading, .webpics--loading, .webpic__loading, [aria-busy=true]")) return true;
  return Array.from(root.querySelectorAll("img")).some((img) => !img.complete);
}

async function settle(root: HTMLElement): Promise<void> {
  const end = Date.now() + READY_TIMEOUT;
  let quietSince = 0;
  while (Date.now() < end) {
    await new Promise((r) => setTimeout(r, 150));
    if (pending(root)) { quietSince = 0; continue; }
    if (!quietSince) quietSince = Date.now();
    if (Date.now() - quietSince > 500) return;  // nothing changed for a moment: drawn
  }
}

async function inline(src: string): Promise<string | null> {
  try {
    const blob = await (await fetch(src)).blob();
    return await new Promise((resolve) => { const r = new FileReader(); r.onload = () => resolve(String(r.result)); r.onerror = () => resolve(null); r.readAsDataURL(blob); });
  } catch {
    return null;
  }
}

/** One page of the whole chat, every picture inside it. */
async function drawn(chat: { title: string; messages: Message[] }, store: Store, app: AppController, when: string, vertical: boolean) {
  const host = document.createElement("div");
  host.setAttribute("aria-hidden", "true");
  host.style.cssText = `position:fixed;left:-20000px;top:0;width:${vertical ? 420 : 880}px;pointer-events:none;`;
  document.body.appendChild(host);
  const root = createRoot(host);
  root.render(<AppProvider store={store} app={app}><VerticalDiagrams.Provider value={vertical}><ShareDocument title={chat.title} messages={chat.messages} when={when} /></VerticalDiagrams.Provider></AppProvider>);
  await settle(host);
  return { host, done: () => { root.unmount(); host.remove(); } };
}

const viewWidth = (svg: Element | null) => {
  const box = svg?.getAttribute("viewBox")?.split(/[\s,]+/).map(Number);
  return box && box.length === 4 ? { w: box[2]!, h: box[3]! } : null;
};

/** One page of the whole chat, every picture inside it. Wide flowcharts carry a second, top-to-bottom drawing for phones. */
export async function buildSharePage(chat: { title: string; messages: Message[] }, store: Store, app: AppController): Promise<string> {
  const when = new Date().toLocaleDateString(undefined, { day: "numeric", month: "long", year: "numeric" });
  const wide = await drawn(chat, store, app, when, false);
  const tall = chat.messages.some((m) => /```mermaid[\s\S]*?(?:flowchart|graph)\s+(?:LR|RL)/.test(m.text ?? "")) ? await drawn(chat, store, app, when, true) : null;
  try {
    const host = wide.host;
    const page = host.firstElementChild!.cloneNode(true) as HTMLElement;
    page.querySelectorAll(STRIP.join(",")).forEach((el) => el.remove());
    const live = Array.from(host.querySelectorAll("img"));
    const copies = Array.from(page.querySelectorAll("img"));
    await Promise.all(copies.map(async (img, i) => {
      const src = live[i]?.currentSrc || img.getAttribute("src") || "";
      if (src.startsWith("data:")) return;
      const data = src ? await inline(src) : null;
      if (data) img.setAttribute("src", data); else img.remove();
    }));
    page.querySelectorAll("details.sources").forEach((box) => box.setAttribute("open", ""));  // a page to read: its sources shown
    page.querySelectorAll("button").forEach((button) => {  // a page to read: what was a control is just what it showed
      const div = document.createElement("div");
      div.className = button.className;
      div.append(...Array.from(button.childNodes));
      button.replaceWith(div);
    });
    const phones = tall ? Array.from(tall.host.querySelectorAll(".diagram")) : [];
    page.querySelectorAll<HTMLElement>(".diagram").forEach((box, i) => {
      const size = viewWidth(box.querySelector("svg"));
      if (!size || size.w <= 560) return;
      const other = phones[i]?.querySelector("svg");
      const otherSize = viewWidth(other ?? null);
      if (other && otherSize && otherSize.w < size.w * 0.75) {  // the same diagram, drawn to fit a phone
        const phone = document.createElement("div");
        phone.className = "diagram diagram--phone";
        phone.setAttribute("role", "img");
        phone.setAttribute("aria-label", box.getAttribute("aria-label") ?? "A diagram");
        phone.append(other.cloneNode(true));
        box.classList.add("diagram--desk");
        box.after(phone);
        return;
      }
      box.setAttribute("data-wide", "");  // no other drawing: on a phone it scrolls sideways at a size that can be read
      box.style.setProperty("--natural-w", `${Math.round(Math.min(size.w, 1000))}px`);
      const hint = document.createElement("p");
      hint.className = "diagram__hint";
      hint.textContent = "Swipe sideways to see the whole diagram";
      (box.closest(".diagram-frame") ?? box).after(hint);
    });
    page.querySelectorAll("[aria-live], [aria-busy]").forEach((el) => { el.removeAttribute("aria-live"); el.removeAttribute("aria-busy"); });
    const motion = ".msg--arrived .rich > *, .msg--writing .rich > * { animation: none; }";  // the chat's own entrance is not the page's
    return `<!doctype html>\n<html lang="en" data-share="1"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">`
      + `<meta name="generator" content="XENIO"><title>${escapeHtml(chat.title)} · XENIO</title><style>${await pageCss()}\n${SHARE_CSS}\n${motion}</style></head>`
      + `<body>${page.outerHTML}</body></html>`;
  } finally {
    wide.done();
    tall?.done();
  }
}

/** The chat as Markdown: for a message, a note, a gist. */
export function chatMarkdown(chat: { title: string; messages: Message[] }): string {
  const parts = [`# ${chat.title}`, "_A conversation with XENIO_"];
  for (const m of chat.messages) {
    if (!m.text) continue;
    parts.push(m.role === "user" ? `**You:**\n\n${m.text}` : `**XENIO:**\n\n${m.text.replace(/<<next:[^>]*>>\s*$/, "").trim()}`);
  }
  return parts.join("\n\n---\n\n") + "\n";
}

type Stage = { kind: "idle" } | { kind: "working"; what: string } | { kind: "saved"; saved: string; name: string; format: "pdf" | "html" } | { kind: "error"; message: string };

export function ShareDialog({ onClose }: { onClose: () => void }) {
  const { app, store } = useApp();
  const [stage, setStage] = useState<Stage>({ kind: "idle" });
  const [copied, setCopied] = useState(false);
  const first = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    first.current?.focus();
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const current = async () => {
    const { current: id } = await app.api.chats("");
    if (!id) throw new Error("There is nothing to share yet: write something first.");
    const chat = await app.api.chatAll(id);
    if (!chat.messages.length) throw new Error("This chat has no messages yet.");
    return chat;
  };
  const make = async (format: "pdf" | "html") => {
    try {
      setStage({ kind: "working", what: "Reading the whole chat…" });
      const chat = await current();
      setStage({ kind: "working", what: `Drawing ${chat.messages.length} messages, diagrams and pictures…` });
      const html = await buildSharePage(chat, store, app);
      setStage({ kind: "working", what: format === "pdf" ? "Making the PDF…" : "Saving…" });
      const out = await app.api.saveShare(chat.title, html, format);
      setStage({ kind: "saved", saved: out.saved, name: out.name, format });
    } catch (e) {
      setStage({ kind: "error", message: e instanceof Error ? e.message : "The page could not be made" });
    }
  };
  const copyMarkdown = async () => {
    try {
      await navigator.clipboard.writeText(chatMarkdown(await current()));
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch (e) {
      setStage({ kind: "error", message: e instanceof Error ? e.message : "It could not be copied" });
    }
  };
  const open = (reveal: boolean) => {
    if (stage.kind !== "saved") return;
    app.api.openShare(stage.name, reveal).catch((e: Error) => setStage({ kind: "error", message: e.message }));
  };
  const working = stage.kind === "working";

  return createPortal(
    <div className="scrim" onClick={(e) => { if (e.target === e.currentTarget && !working) onClose(); }}>
      <div className="dialog share-dialog" role="dialog" aria-modal="true" aria-labelledby="share-title">
        <div className="share-dialog__top">
          <span className="share-dialog__mark" aria-hidden="true"><XenioMark size={22} /></span>
          <button type="button" className="icon-btn" aria-label="Close" onClick={onClose} disabled={working}><X size={16} aria-hidden="true" /></button>
        </div>
        <h2 id="share-title" className="dialog__title">Share this chat</h2>
        <p className="share-dialog__text">The whole conversation, with its diagrams, grids, code and pictures, in one file you can send anywhere.
          A PDF opens on any phone, straight from WhatsApp or mail. It is saved in your Downloads: nothing is uploaded.</p>
        {stage.kind === "working" && <p className="share-dialog__status" role="status"><span className="share-dialog__spin" aria-hidden="true" />{stage.what}</p>}
        {stage.kind === "error" && <p className="share-dialog__error" role="alert">{stage.message}</p>}
        {stage.kind === "saved" && (
          <div className="share-dialog__saved" role="status">
            <Check size={16} aria-hidden="true" /><span>Saved to <b>{stage.saved}</b></span>
          </div>
        )}
        <div className="share-dialog__actions">
          {stage.kind === "saved" ? (
            <>
              <button type="button" className="btn btn--secondary" onClick={() => open(true)}><FolderOpen size={15} aria-hidden="true" /> Show in Finder</button>
              <button ref={first} type="button" className="btn btn--primary" onClick={() => open(false)}><Link2 size={15} aria-hidden="true" /> {stage.format === "pdf" ? "Open the PDF" : "Open the page"}</button>
            </>
          ) : (
            <>
              <button type="button" className="btn btn--secondary" onClick={() => void copyMarkdown()} disabled={working}>
                {copied ? <Check size={15} aria-hidden="true" /> : <FileCode2 size={15} aria-hidden="true" />} {copied ? "Copied" : "Markdown"}
              </button>
              <button type="button" className="btn btn--secondary" onClick={() => void make("html")} disabled={working}><Globe size={15} aria-hidden="true" /> Web page</button>
              <button ref={first} type="button" className="btn btn--primary" onClick={() => void make("pdf")} disabled={working}>
                <Download size={15} aria-hidden="true" /> {working ? "Making it…" : "Save as PDF"}
              </button>
            </>
          )}
        </div>
      </div>
    </div>,
    document.body,
  );
}
