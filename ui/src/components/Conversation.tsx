import { ModelPicker } from "./ModelPicker";
import { ArrowUp, AudioLines, Check, ChevronDown, Copy, FileText, GitBranch, Globe, ListChecks, Mic, MicOff, Paperclip, Pencil, RefreshCw, Square, Volume2, VolumeX, X } from "lucide-react";
import { PhantomBanner } from "./Phantom";
import { useEffect, useLayoutEffect, useRef, useState, type ChangeEvent, type ClipboardEvent, type DragEvent, type FormEvent, type KeyboardEvent, type ReactNode } from "react";
import type { Effort, Message, ToolActivity, UploadedFile } from "../api/types";
import { Dictating } from "../dictate/Dictating";
import { useDictation } from "../dictate/useDictation";
import { ImageCard } from "../images/ImageCard";
import { DsaCard } from "../teach/Dsa";
import { DsaReportCard } from "../teach/DsaReports";
import { DsaPaceCard } from "../teach/Pace";
import { LessonCard } from "../teach/LessonView";
import { useApp, useAppState } from "../state/context";
import { friendlyTool } from "../orb/machine";
import { ApprovalCard } from "./ApprovalCard";
import { BriefCard } from "./BriefCard";
import { RichText, safeUrl } from "./RichText";
import { useReveal } from "./Reveal";
import { Status } from "./ui";
import { useOrbState } from "./useOrbState";
import { XenioMark } from "./XenioMark";

function ActionLine({ line, times = 1 }: { line: string; times?: number }) {
  const m = /^\s*\[(done|FAILED|declined|NOT CONFIRMED)\]\s*(.*)$/i.exec(line);
  if (!m) return <li className="meta">{line}</li>;
  const kind = m[1]!.toLowerCase();
  const tone = kind === "done" ? "ok" : kind === "failed" ? "danger" : kind === "not confirmed" ? "attention" : "neutral";
  const word = kind === "done" ? "Done" : kind === "failed" ? "Failed" : kind === "not confirmed" ? "Not confirmed" : "Declined";
  return <li><Status tone={tone}>{word}</Status> <span className="action-text">{stepWords(m[2]!)}{times > 1 && <span className="action-times"> ×{times}</span>}</span></li>;
}

/** A step in people's words: "browser_exec: Reading the docs" is "Reading the docs", "web_extract: https://…" is "Reading a web page: https://…". */
export function stepWords(step: string): string {
  const m = /^([a-z][a-z0-9]*(?:_[a-z0-9]+)+|terminal|process|patch|memory):\s*(.+)$/s.exec(step);
  if (!m) return step;
  const [, tool, rest] = m as unknown as [string, string, string];
  const words = rest.replace(new RegExp(`\\b${tool} failed: `), "");
  const known = friendlyTool(tool);
  return known === tool.replace(/^xenio_/, "").replace(/_/g, " ") ? words : `${known.charAt(0).toUpperCase()}${known.slice(1)}: ${words}`;
}

const STEPS_SHOWN = 3; // more than these fold into one line: a long job covered the whole page with its steps (2026-12-26)

/** What XENIO did for an answer: a few steps as they are, many as one quiet line that opens. What did not work is said on that line too. */
function Steps({ steps }: { steps: string[] }) {
  const rows = steps.reduce<{ line: string; times: number }[]>((all, line) => {
    const before = all.at(-1);
    if (before?.line === line) before.times += 1;
    else all.push({ line, times: 1 });
    return all;
  }, []);
  const list = <ul className="actions" aria-label="What XENIO did">{rows.map((r, i) => <ActionLine key={i} line={r.line} times={r.times} />)}</ul>;
  if (rows.length <= STEPS_SHOWN) return list;
  const count = (kind: RegExp) => steps.filter((s) => kind.test(s)).length;
  const notes = [[count(/^\s*\[failed\]/i), "didn't work"], [count(/^\s*\[not confirmed\]/i), "not confirmed"], [count(/^\s*\[declined\]/i), "declined"]] as const;
  return (
    <details className="sources steps">
      <summary className="sources__summary">
        <ListChecks size={13} aria-hidden="true" />
        <span>{steps.length} steps</span>
        {notes.map(([n, words]) => n > 0 && <span key={words} className="sources__sites">{n} {words}</span>)}
        <ChevronDown size={13} className="steps__open" aria-hidden="true" />
      </summary>
      {list}
    </details>
  );
}

// Looking something up is how an answer was found, not something XENIO did for them: the sources say it (2026-12-07).
const LOOKUP = /^\s*\[done\]\s*(?:web_search|web_extract)\b/i;
// A list of links the model wrote at the end, when the pages are already listed under the answer.
const SOURCES_LINE = /\n+[ \t]*(?:[*_#>-]+\s*)?sources?\s*(?:[*_]+)?\s*:[^]*$/i;

export function withoutSourcesLine(text: string): string {
  const cut = text.replace(SOURCES_LINE, "");
  return cut.trim() ? cut : text;
}

function siteOf(url: string | null): string {
  if (!url) return "";
  try { return new URL(url).hostname.replace(/^www\./, ""); } catch { return ""; }
}

/** One quiet line under the answer, like ChatGPT: "Searched the web · 5 sources"; open it for the pages. */
function Sources({ sources, searched }: { sources: { title: string; url: string }[]; searched: boolean }) {
  const pages = sources.map((s) => ({ ...s, url: safeUrl(s.url) }));
  const sites = [...new Set(pages.map((p) => siteOf(p.url)).filter(Boolean))];
  return (
    <details className="sources">
      <summary className="sources__summary">
        <Globe size={13} aria-hidden="true" />
        <span>{searched ? "Searched the web · " : ""}{pages.length} {pages.length === 1 ? "source" : "sources"}</span>
        {sites.length > 0 && <span className="sources__sites">{sites.slice(0, 2).join(", ")}{sites.length > 2 ? ` +${sites.length - 2}` : ""}</span>}
      </summary>
      <ol className="sources__list" aria-label="Sources">
        {pages.map((p, i) => (
          <li key={i}>
            {p.url ? <a href={p.url} target="_blank" rel="noopener noreferrer"><span className="sources__site">{siteOf(p.url)}</span><span className="sources__title">{p.title || p.url}</span></a>
              : <span className="sources__title">{p.title}</span>}
          </li>
        ))}
      </ol>
    </details>
  );
}

const MAX_MESSAGE = 32_000; // app/ui/controller.py MAX_MESSAGE

interface MessageControls {
  /** the newest answer: it can be asked for again */
  last?: boolean;
  /** messages come after this one: editing it replaces them */
  later?: number;
  /** XENIO is answering: nothing can change under it */
  busy?: boolean;
}

/** Your message, changed in place and sent again (2026-12-07: "edit the prompt like in ChatGPT or Claude"). */
function EditMessage({ message, later, onDone }: { message: Message; later: number; onDone: () => void }) {
  const { app } = useApp();
  const [text, setText] = useState(message.text);
  const [error, setError] = useState("");
  const [sending, setSending] = useState(false);
  const box = useRef<HTMLTextAreaElement>(null);
  useLayoutEffect(() => {
    const el = box.current;
    if (!el) return;
    el.focus();
    el.setSelectionRange(el.value.length, el.value.length);
  }, []);
  useLayoutEffect(() => {
    const el = box.current;
    if (el) { el.style.height = "auto"; el.style.height = `${Math.min(el.scrollHeight, 320)}px`; }
  }, [text]);
  const send = async () => {
    const words = text.trim();
    if (!words || sending) return;
    if (words === message.text.trim()) { onDone(); return; }
    setSending(true);
    setError("");
    try {
      await app.api.editMessage(message.id, words);
      onDone();
    } catch (e) {
      setError(e instanceof Error ? e.message : "That could not be sent");
      setSending(false);
    }
  };
  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Escape") { e.preventDefault(); onDone(); }
    else if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); void send(); }
  };
  return (
    <div className="msg-edit">
      <textarea ref={box} className="msg-edit__box" value={text} maxLength={MAX_MESSAGE} aria-label="Edit your message" onChange={(e) => setText(e.target.value)} onKeyDown={onKey} rows={1} />
      {later > 0 && <p className="msg-edit__note">Sending replaces the {later === 1 ? "answer" : `${later} messages`} after this.</p>}
      {error && <p className="msg-edit__error" role="alert">{error}</p>}
      <div className="msg-edit__actions">
        <button type="button" className="btn btn--quiet" onClick={onDone} disabled={sending}>Cancel</button>
        <button type="button" className="btn btn--primary" onClick={() => void send()} disabled={sending || !text.trim()}>{sending ? "Sending…" : "Send"}</button>
      </div>
    </div>
  );
}

export function MessageView({ message, arrived = false, last = false, later = 0, busy = false }: { message: Message; arrived?: boolean } & MessageControls) {
  const text = message.role === "assistant" ? (message.sources?.length ? withoutSourcesLine(message.text ?? "") : message.text ?? "") : "";
  const actions = (message.actions ?? []).filter((a) => !LOOKUP.test(a));
  const searched = actions.length < (message.actions?.length ?? 0);
  const shown = useReveal(text, message.turn || message.id, arrived);
  const writing = shown.length < text.length;
  const [editing, setEditing] = useState(false);
  if (message.role === "user") {
    if (editing) return <div className="msg-mine msg-mine--editing"><EditMessage message={message} later={later} onDone={() => setEditing(false)} /></div>;
    return (
      <div className="msg-mine">
        <div className="msg msg--user">
          {message.via === "voice" && <span className="msg__aloud" title="Said aloud"><Mic size={12} aria-hidden="true" /><span className="sr-only">Said aloud</span></span>}
          <p className="msg__text">{message.text}</p>
          {!!message.files?.length && <ul className="msg__files" aria-label="Files added">{message.files.map((f) => <li key={f.id} className="file-chip"><FileText size={13} aria-hidden="true" /><span>{f.name}</span></li>)}</ul>}
        </div>
        <div className="msg__tools msg__tools--mine">
          <CopyButton text={message.text} label="Copy your message" />
          {!busy && !message.files?.length && <button type="button" className="msg__tool" onClick={() => setEditing(true)} aria-label="Edit your message" title="Edit"><Pencil size={14} aria-hidden="true" /><span>Edit</span></button>}
        </div>
      </div>
    );
  }
  return (
    <div className={`msg msg--assistant ${message.ok === false && !message.cancelled ? "msg--failed" : ""} ${arrived ? "msg--arrived" : ""} ${writing ? "msg--writing" : ""}`}>
      <span className="msg__mark" aria-hidden="true"><XenioMark size={16} /></span>
      <div className="msg__body">
      {message.cancelled && <Status tone="neutral">Stopped</Status>}
      {message.ok === false && !message.cancelled && <Status tone="danger">This request failed</Status>}
      {message.text ? <RichText text={shown} /> : !message.cancelled && <p className="meta">No answer came back.</p>}
      {!writing && message.attachments?.map((card) => (card.kind === "lesson" ? <LessonCard key={`l${card.id}`} id={Number(card.id)} />
        : card.kind === "dsa" ? <DsaCard key={`d${card.id}`} id={Number(card.id)} />
        : card.kind === "brief" ? <BriefCard key={`b${card.id}`} />
        : card.kind === "dsa_pace" ? <DsaPaceCard key="pace" />
        : card.kind === "dsa_report" ? <DsaReportCard key={`r${card.id}`} period={card.id === "month" ? "month" : "week"} /> : <ImageCard key={`i${card.id}`} id={String(card.id)} />))}
      {!writing && !!actions.length && <Steps steps={actions} />}
      {!writing && !!message.sources?.length && <Sources sources={message.sources} searched={searched} />}
      {!writing && <AnswerTools message={message} last={last} busy={busy} />}
      </div>
    </div>
  );
}

/** Under an answer: copy it, ask for a new one (the newest), or go on from here in a new chat. */
function AnswerTools({ message, last, busy }: { message: Message; last: boolean; busy: boolean }) {
  const { app } = useApp();
  const [error, setError] = useState("");
  const kept = Boolean(message.id) && !message.cancelled;
  const run = (work: () => Promise<unknown>) => { setError(""); work().catch((e: unknown) => setError(e instanceof Error ? e.message : "That did not work")); };
  return (
    <>
      <div className="msg__tools">
        {message.text && <CopyButton text={message.text} label="Copy the answer" />}
        {kept && last && !busy && <button type="button" className="msg__tool" onClick={() => run(() => app.api.regenerate(message.id))} aria-label="Get a new answer" title="Get a new answer"><RefreshCw size={14} aria-hidden="true" /><span>Retry</span></button>}
        {kept && !busy && <button type="button" className="msg__tool" onClick={() => run(() => app.api.branch(message.id))} aria-label="Branch in a new chat" title="Go on from here in a new chat"><GitBranch size={14} aria-hidden="true" /><span>Branch</span></button>}
      </div>
      {error && <p className="msg__tool-error" role="alert">{error}</p>}
    </>
  );
}

/** Copy a message as it was written. It says so for a moment once it is copied. */
function CopyButton({ text, label }: { text: string; label: string }) {
  const [copied, setCopied] = useState(false);
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      window.clearTimeout(timer.current);
      timer.current = window.setTimeout(() => setCopied(false), 1600);
    } catch {
      setCopied(false);
    }
  };
  return (
    <button type="button" className="msg__tool" onClick={() => void copy()} aria-label={copied ? "Copied" : label}>
      {copied ? <Check size={14} aria-hidden="true" /> : <Copy size={14} aria-hidden="true" />}<span>{copied ? "Copied" : "Copy"}</span>
    </button>
  );
}

function LiveTools({ tools }: { tools: ToolActivity[] }) {
  if (!tools.length) return null;
  return (
    <ul className="live-tools" aria-label="What XENIO is doing">
      {tools.slice(-4).map((t) => (
        <li key={t.id}>
          <Status tone={t.status === "failed" ? "danger" : t.unconfirmed ? "attention" : t.status === "completed" ? "ok" : "running"}>
            {friendlyTool(t.title.split(":")[0] ?? t.title)}{t.unconfirmed ? " (not confirmed)" : ""}
          </Status>
        </li>
      ))}
    </ul>
  );
}

/** What XENIO is really doing while it answers: the tool it is running, "Writing" once words arrive, else "Thinking". */
export function workingLabel(tools: ToolActivity[], writing: boolean): string {
  const running = [...tools].reverse().find((t) => t.status !== "completed" && t.status !== "failed");
  if (running) {
    const words = friendlyTool(running.title.split(":")[0] ?? running.title);
    return words.charAt(0).toUpperCase() + words.slice(1);
  }
  return writing ? "Writing" : "Thinking";
}

const DOING: ReadonlySet<string> = new Set(["SEARCHING", "EXECUTING", "PLANNING", "ORCHESTRATING", "WAITING_APPROVAL"]);

function WorkingLine({ tools, writing }: { tools: ToolActivity[]; writing: boolean }) {
  const orb = useOrbState(); // the same words as the orb, at the same moment
  const label = DOING.has(orb.state) ? orb.label : workingLabel(tools, writing);
  const net = useAppState((s) => (writing ? undefined : s.assistant?.net)); // it is the internet, not XENIO: said, so nobody has to guess
  const [shown, setShown] = useState<{ cur: string; prev: string | null; n: number }>({ cur: label, prev: null, n: 0 });
  useEffect(() => { setShown((s) => (s.cur === label ? s : { cur: label, prev: s.cur, n: s.n + 1 })); }, [label]);
  return (
    <p className="working" role="status" aria-live="polite">
      {shown.prev !== null && <span key={`p${shown.n}`} className="working__label working__label--out" aria-hidden="true">{shown.prev}</span>}
      <span key={`c${shown.n}`} className="working__label working__label--in">{shown.cur}<span className="working__dots" aria-hidden="true"><i /><i /><i /></span></span>
      {net && <span className="working__net">{net}</span>}
    </p>
  );
}

/** What the reply offers next, one tap away. They go when the next thing starts. */
function NextSteps({ choices, quiet }: { choices: string[]; quiet: boolean }) {
  const { app } = useApp();
  const busy = useAppState((s) => Boolean(s.assistant?.turn));
  if (busy) return null;
  return (
    <div className="next-steps" role="group" aria-label="What next?">
      {choices.map((choice) => <button type="button" key={choice} className="next-step" onClick={() => void app.send(choice, "text", quiet)}>{choice}</button>)}
    </div>
  );
}

/** The reply as it comes, written out word by word (components/Reveal.tsx). */
function LiveText({ text, turn }: { text: string; turn: string }) {
  return <RichText text={useReveal(text, turn, true)} />;
}

/** `empty`: what shows before the first message (Home offers things to try). */
export function Transcript({ limit, quiet = false, empty }: { limit?: number; quiet?: boolean; empty?: ReactNode }) {
  const conversation = useAppState((s) => s.conversation);
  const streaming = useAppState((s) => s.streaming);
  const arrived = useAppState((s) => s.arrived);
  const tools = useAppState((s) => s.tools);
  const box = useRef<HTMLDivElement>(null);
  const shown = limit ? conversation.slice(-limit) : conversation;
  const turnOn = useAppState((s) => Boolean(s.assistant?.turn));
  const busy = Boolean(streaming) || turnOn;
  const lastAnswer = shown.map((m) => m.role).lastIndexOf("assistant");
  const known = useRef<Set<string> | null>(null); // answers already there when this opened do not animate in
  if (known.current === null) known.current = new Set(conversation.map((m) => m.id));

  // keep the newest words in view by scrolling the transcript's own scroll area - never the page (that would push
  // the orb and the rest of the screen away)
  useLayoutEffect(() => {
    let el: HTMLElement | null = box.current;
    while (el && !(el.scrollHeight > el.clientHeight && /(auto|scroll)/.test(getComputedStyle(el).overflowY))) {
      if (el === document.body) return;
      el = el.parentElement;
    }
    if (el && el !== document.body && el !== document.documentElement) el.scrollTop = el.scrollHeight;
  }, [shown.length, streaming?.text]);

  // a diagram or a picture finishes after its words: the newest stays in view, with what the reply offers next, unless you have scrolled up to read
  const present = shown.length > 0 || Boolean(streaming);
  useEffect(() => {
    let el: HTMLElement | null = box.current?.parentElement ?? null;
    while (el && el !== document.body && !/(auto|scroll)/.test(getComputedStyle(el).overflowY)) el = el.parentElement;
    if (!box.current || !el || el === document.body) return;
    const scroller = el;
    let following = true;
    const onScroll = () => { following = scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight < 80; };
    const observer = new ResizeObserver(() => { if (following) scroller.scrollTop = scroller.scrollHeight; });
    scroller.addEventListener("scroll", onScroll, { passive: true });
    observer.observe(box.current);
    return () => { scroller.removeEventListener("scroll", onScroll); observer.disconnect(); };
  }, [present]);

  if (!shown.length && !streaming) {
    return empty ?? <p className="transcript__empty">Ask XENIO anything, or tell it what to do on your Mac.</p>;
  }
  return (
    <div className="transcript" ref={box}>
      {shown.map((m, i) => <MessageView key={m.id} message={m} arrived={m.role === "assistant" && m.id === arrived && !known.current!.has(m.id)}
        last={i === lastAnswer} later={shown.length - 1 - i} busy={busy} />)}
      {!streaming && shown.at(-1)?.role === "assistant" && !!shown.at(-1)?.next?.length && <NextSteps choices={shown.at(-1)!.next!} quiet={quiet} />}
      {streaming && (
        <div className="msg msg--assistant msg--live msg--writing" aria-live="polite" aria-busy="true">
          <span className="msg__mark msg__mark--live" aria-hidden="true"><XenioMark size={16} /></span>
          <div className="msg__body">
            <WorkingLine tools={tools} writing={Boolean(streaming.text)} />
            <LiveTools tools={tools} />
            {streaming.text ? <LiveText text={streaming.text} turn={streaming.turn} /> : null}
          </div>
        </div>
      )}
    </div>
  );
}

export function PendingApprovals({ compact = false }: { compact?: boolean }) {
  const approvals = useAppState((s) => s.approvals);
  if (!approvals.length) return null;
  return (
    <div className="pending-approvals" aria-live="assertive">
      {approvals.map((a) => <ApprovalCard key={a.id} approval={a} compact={compact} />)}
    </div>
  );
}

function titleCase(phrase: string): string {
  return phrase.replace(/\b\w/g, (c) => c.toUpperCase());
}

/**
 * quiet: the quick chat's composer - typed requests are answered on screen only (XENIO still speaks spoken ones).
 * idleHint replaces the line under the box while nothing is being heard or said.
 */
export function Composer({ autoFocus = false, quiet = false, idleHint, disclaimer = false }: { autoFocus?: boolean; quiet?: boolean; idleHint?: ReactNode; disclaimer?: boolean }) {
  const brand = useAppState((s) => s.snapshot?.name ?? "Xenio").toUpperCase();
  const { app } = useApp();
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const assistant = useAppState((s) => s.assistant);
  const voice = useAppState((s) => s.voice);
  const voiceError = useAppState((s) => s.voiceError);
  const voiceInfo = useAppState((s) => s.snapshot?.voice);
  const speakReplies = useAppState((s) => s.settings?.speak_replies ?? false);
  const input = useRef<HTMLTextAreaElement>(null);
  const picker = useRef<HTMLInputElement>(null);
  const [files, setFiles] = useState<UploadedFile[]>([]);
  const [uploading, setUploading] = useState<string[]>([]);
  const [fileError, setFileError] = useState<string | null>(null);
  const [dropping, setDropping] = useState(false);
  const [effort, setEffort] = useState<Effort>("medium");
  const [typing, setTyping] = useState(false);
  const [nudge, setNudge] = useState(false);
  const typingTimer = useRef<number | undefined>(undefined);
  const nudgeTimer = useRef<number | undefined>(undefined);
  useEffect(() => () => { window.clearTimeout(typingTimer.current); window.clearTimeout(nudgeTimer.current); }, []);
  const busy = Boolean(assistant?.turn);
  const engine = voiceInfo?.engine === true;
  const sttReady = engine || (voiceInfo?.stt ?? false);
  const listening = voice.listening || assistant?.voice === "listening";
  const hands = assistant?.hands === true;
  const transcribing = voice.transcribing || assistant?.voice === "transcribing";
  const speaking = voice.speaking || assistant?.voice === "speaking";
  const wakePhrase = voiceInfo?.wake ? titleCase(voiceInfo.wake_phrase ?? "hey xenio") : null;
  const connected = assistant?.connection === "connected";
  const paused = Boolean(assistant?.paused);

  useEffect(() => {
    if (autoFocus) input.current?.focus();
  }, [autoFocus]);

  const words = useRef(text); // also what was put there a moment ago, before the page shows it
  words.current = text;
  const put = (next: string) => { words.current = next; setText(next); };
  const dictation = useDictation(text, put);
  const [settling, setSettling] = useState(false); // the last words are still coming to rest
  useEffect(() => {
    if (dictation.on) { setSettling(true); return; }
    const id = window.setTimeout(() => setSettling(false), 1100);
    return () => window.clearTimeout(id);
  }, [dictation.on]);
  const spoken = dictation.on || settling;

  const submit = async (e?: FormEvent) => {
    e?.preventDefault();
    if (dictation.on) { await dictation.finish(); if (!words.current.trim()) return; } // "send" while you speak: the last words first
    const text = words.current;
    const tooLong = text.length > MAX_MESSAGE;
    if (!text.trim() && !files.length && !sending && !uploading.length) { setNudge(true); window.clearTimeout(nudgeTimer.current); nudgeTimer.current = window.setTimeout(() => setNudge(false), 320); return; } // an empty send gets a small shake, not silence
    if ((!text.trim() && !files.length) || sending || uploading.length || tooLong) return;
    setSending(true);
    const ok = await app.send(text, "text", quiet, files.map((f) => f.id));
    setSending(false);
    if (ok) { setText(""); setFiles([]); }
    input.current?.focus();
  };

  const addFiles = async (list: File[]) => {
    if (!list.length) return;
    setFileError(null);
    for (const file of list.slice(0, Math.max(0, 5 - files.length))) {
      setUploading((u) => [...u, file.name]);
      try {
        const saved = await app.api.upload(file);
        setFiles((f) => [...f, saved]);
      } catch (error) {
        setFileError(`${file.name}: ${(error as Error).message}`);
      } finally {
        setUploading((u) => u.filter((n) => n !== file.name));
      }
    }
    if (list.length + files.length > 5) setFileError("At most 5 files in one message.");
  };
  const onPick = (e: ChangeEvent<HTMLInputElement>) => { const list = Array.from(e.target.files ?? []); e.target.value = ""; void addFiles(list); };
  const onDrop = (e: DragEvent<HTMLFormElement>) => { e.preventDefault(); setDropping(false); void addFiles(Array.from(e.dataTransfer.files)); };
  const onPaste = (e: ClipboardEvent<HTMLTextAreaElement>) => {
    const pasted = Array.from(e.clipboardData.files);
    if (pasted.length) { e.preventDefault(); void addFiles(pasted); }
  };

  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Escape" && dictation.on) { e.preventDefault(); e.stopPropagation(); dictation.cancel(); return; }
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      void submit();
    }
  };

  const tooLong = text.length > MAX_MESSAGE;  // said, never cut: a paste past a hidden limit lost its end without a word
  const hint = tooLong ? `This message is ${text.length.toLocaleString()} characters; XENIO takes up to ${MAX_MESSAGE.toLocaleString()}. Shorten it, or add the rest as a file.`
    : !connected ? "XENIO is not connected; your message cannot be sent yet."
    : paused ? "XENIO is paused. Resume it to send." : null;

  return (
    <>
    <PhantomBanner />
    <form className={`composer ${dropping ? "composer--drop" : ""}`} onSubmit={submit} aria-label="Talk to XENIO" data-effort={effort} data-typing={typing ? "" : undefined} data-busy={busy ? "" : undefined} data-dictating={dictation.on ? dictation.phase : undefined} data-spoken={spoken ? "" : undefined}
      onDragOver={(e) => { if (e.dataTransfer.types.includes("Files")) { e.preventDefault(); setDropping(true); } }} onDragLeave={() => setDropping(false)} onDrop={onDrop}>
      {voiceError && <p className="voice-error" role="alert">{voiceError}</p>}
      {fileError && <p className="voice-error" role="alert">{fileError}</p>}
      {dictation.problem && <p className="voice-error" role="alert">{dictation.problem}</p>}
      {(files.length > 0 || uploading.length > 0) && (
        <ul className="composer__files" aria-label="Files to send">
          {files.map((f) => <li key={f.id} className="file-chip"><FileText size={13} aria-hidden="true" /><span>{f.name}</span><button type="button" aria-label={`Remove ${f.name}`} onClick={() => setFiles((all) => all.filter((x) => x.id !== f.id))}><X size={13} aria-hidden="true" /></button></li>)}
          {uploading.map((name) => <li key={name} className="file-chip file-chip--busy" role="status"><span>Adding {name}…</span></li>)}
        </ul>
      )}
      {hint && <p className="meta composer__hint" id="composer-hint">{hint}</p>}
      <div className="composer__row" data-nudge={nudge ? "" : undefined}>
        <span className="composer__light" aria-hidden="true"><i /></span><span className="composer__ultra" aria-hidden="true" />
        {spoken && <Dictating phase={dictation.phase} said={dictation.said} level={dictation.level} input={input} />}
        <label htmlFor="composer-input" className="sr-only">Message XENIO</label>
        <textarea id="composer-input" ref={input} rows={1} value={text} placeholder={dictation.on ? (dictation.phase === "writing" ? "Writing it down…" : "Listening…") : busy ? "Add something while XENIO works…" : "Ask or tell XENIO…"}
          onChange={(e) => { setText(e.target.value); setTyping(true); window.clearTimeout(typingTimer.current); typingTimer.current = window.setTimeout(() => setTyping(false), 320); }} onKeyDown={onKey} onPaste={onPaste}
          aria-describedby={hint ? "composer-hint" : undefined} />
        <div className="composer__pit" aria-hidden="true" />
        {dictation.on ? (
          <div className="composer__tools">
            <button type="button" className="icon-btn composer__tool" onClick={() => { dictation.cancel(); input.current?.focus(); }} aria-label="Cancel dictation" title="Cancel, and leave the message as it was (Esc)"><X size={17} aria-hidden="true" /></button>
            <span className="composer__grow" />
            <span className="dictate__time" role="status">{dictation.phase === "writing" ? "Writing" : dictation.phase === "starting" ? "" : <><i aria-hidden="true" />{Math.floor(dictation.seconds / 60)}:{String(dictation.seconds % 60).padStart(2, "0")}</>}</span>
            <button type="button" className="dictate__done" disabled={dictation.phase !== "open"} onClick={() => { void dictation.finish(); input.current?.focus(); }} aria-label="Stop dictation" title="Done: read it over, then send">
              <Check size={17} strokeWidth={2.4} aria-hidden="true" />
            </button>
            <button type="submit" className="send-btn" data-ready="" disabled={dictation.phase === "starting" || sending || !connected || paused || busy || uploading.length > 0} aria-label="Send" title="Send it now"><ArrowUp size={17} aria-hidden="true" /></button>
          </div>
        ) : <div className="composer__tools">
          <input ref={picker} type="file" multiple hidden aria-label="Add files" onChange={onPick} />
          <button type="button" className="icon-btn composer__tool" onClick={() => picker.current?.click()} aria-label="Add files" title="Add files: PDFs, documents, photos, code"><Paperclip size={17} aria-hidden="true" /></button>
          <ModelPicker onEffort={setEffort} />
          <span className="composer__grow" />
          <button type="button" className="icon-btn composer__tool" onClick={() => { input.current?.focus(); void dictation.start(); }} disabled={!sttReady || listening || transcribing || hands || !connected}
            aria-label="Dictate" title="Dictate: speak, and it is written here for you to read and send"><Mic size={17} aria-hidden="true" /></button>
          {speaking ? (
            <button type="button" className="icon-btn composer__tool" onClick={() => app.stopSpeaking()} aria-label="Stop speaking" title="Stop speaking">
              <VolumeX size={17} aria-hidden="true" />
            </button>
          ) : (
            <button type="button" className={`icon-btn composer__tool ${listening ? "icon-btn--active" : ""}`}
              onClick={() => void app.toggleListening()} aria-pressed={listening}
              disabled={!sttReady || transcribing || (!connected && !listening)}
              aria-label={listening ? "Stop listening and send" : sttReady ? "Speak to XENIO" : "Voice input is not set up"}
              title={listening ? "Stop listening and send" : sttReady ? "Speak to XENIO: it is sent when you stop talking" : "Voice input is not set up in XENIO"}>
              {listening ? <MicOff size={17} aria-hidden="true" /> : <AudioLines size={17} aria-hidden="true" />}
            </button>
          )}
          {busy ? (
            <button type="button" className="icon-btn icon-btn--stop" onClick={() => void app.cancel()} aria-label="Stop XENIO" title="Stop XENIO">
              <Square size={14} aria-hidden="true" />
            </button>
          ) : (
            <button type="submit" className="send-btn" data-ready={text.trim() || files.length ? "" : undefined} disabled={(!text.trim() && !files.length) || tooLong || uploading.length > 0 || sending || !connected || paused} aria-label="Send">
              <ArrowUp size={17} aria-hidden="true" />
            </button>
          )}
        </div>}
      </div>
      <p className="meta composer__foot">
        {hands ? <>Reflex is on: just say it and XENIO does it on your Mac. Esc or moving your mouse pauses it.</>
          : listening ? "Listening… stop talking to send, or press the microphone again."
          : transcribing ? "Turning your words into text…"
          : speaking ? "Speaking. Say \u201cXenio, stop\u201d or press the speaker button to stop."
          : idleHint ? idleHint
          : wakePhrase ? <>Say <strong>“{wakePhrase}”</strong> or press the microphone to talk{speakReplies ? " \u00b7 replies are spoken" : ""}</>
          : speakReplies ? <><Volume2 size={13} aria-hidden="true" /> Replies are spoken aloud</> : "Enter to send, Shift+Enter for a new line"}
      </p>
      {disclaimer && <p className="composer__disclaimer">{brand} can make mistakes. Check important info.</p>}
    </form>
    </>
  );
}
