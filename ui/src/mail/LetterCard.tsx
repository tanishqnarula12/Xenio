// One letter that waits for your yes, with everything to change it. In the mail list, and right at the company it is for.
import { AlertTriangle, Clock3, ExternalLink, Hand, Loader2, Paperclip, PenLine, Send, Trash2, X } from "lucide-react";
import { useEffect, useId, useState, type FormEvent } from "react";
import { Button, Time } from "../components/ui";
import { inGmail, iso, soon } from "./bits";
import type { Letter, MailAct, MailState } from "./types";

const BLANK = /\[[^\]\n]{2,80}\]/;
const HOW = ["Shorter", "Warmer", "More formal"];

/** Seconds left, by the clock of whoever sends it: the phone's own may be off. */
function useLeft(until: number | null, now: number): number {
  const [start] = useState(() => ({ at: performance.now(), now }));
  const [, tick] = useState(0);
  useEffect(() => {
    if (until === null) return;
    const id = window.setInterval(() => tick((n) => n + 1), 1000);
    return () => window.clearInterval(id);
  }, [until]);
  return until === null ? 0 : Math.max(0, Math.round(until - start.now - (performance.now() - start.at) / 1000));
}

/** ``bare``: who it is for stands above it already. ``lit``: you came for this one. */
export function LetterCard({ letter, mail, act, bare = false, lit = false }: { letter: Letter; mail: MailState; act: MailAct; bare?: boolean; lit?: boolean }) {
  const id = useId(), resume = mail.me?.resume ?? "";
  const [body, setBody] = useState(letter.body);
  const [subject, setSubject] = useState(letter.subject);
  const [how, setHow] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { setBody(letter.body); setSubject(letter.subject); }, [letter.body, letter.subject]);
  const holding = letter.state === "holding";
  const left = useLeft(holding ? letter.send_at : null, mail.now);
  const blank = BLANK.exec(body)?.[0];
  const changed = body !== letter.body || subject !== letter.subject;
  const go = async (what: string, op: Parameters<MailAct>[0], extra: Record<string, unknown> = {}) => {
    setBusy(what);
    setError(null);
    try { await act(op, { id: letter.id, ...extra }); setHow(null); } catch (e) { setError((e as Error).message); } finally { setBusy(null); }
  };
  const rewrite = (words: string) => void (async () => {
    if (changed) await act("change", { id: letter.id, body, subject }).catch(() => undefined);
    await go("rewrite", "rewrite", { how: words });
  })();
  const who = letter.from?.sender || letter.company || letter.to_address;
  const starts = letter.kind === "new" || letter.kind === "cold"; // it opens a conversation, so its subject is yours to set
  const offer = letter.kind === "reply" && letter.prospect && resume;
  return (
    <li id={bare ? undefined : letter.id} tabIndex={-1} className={`ml-letter ${holding ? "ml-letter--holding" : ""} ${bare ? "ml-letter--bare" : ""} ${lit ? "is-lit" : ""}`} aria-label={`${letter.kind === "reply" ? "Answer" : "Email"} to ${who}`}>
      {!bare && (
        <div className="ml-letter__why">
          <p><strong>{who}</strong> {letter.from && <Time iso={iso(letter.from.at)} />}
            {letter.from && letter.thread && mail.account && <a href={inGmail(mail.account, letter.thread)} target="_blank" rel="noreferrer">Read their email <ExternalLink size={12} aria-hidden="true" /></a>}</p>
          {letter.from?.summary && <p>{letter.from.summary}</p>}
        </div>
      )}
      <div className="ml-letter__paper">
        <p className="ml-letter__to"><span className="meta">To</span> {letter.to_address}</p>
        {starts ? <input className="ml-letter__subject" aria-label="Subject" value={subject} maxLength={200} onChange={(e) => setSubject(e.target.value)} />
          : <p className="ml-letter__to"><span className="meta">Subject</span> {letter.subject}</p>}
        <textarea aria-label="The letter" value={body} rows={4} maxLength={6000} onChange={(e) => setBody(e.target.value)} aria-describedby={`${id}-note`} />
        {letter.attach ? (
          <p className="ml-letter__pdf"><Paperclip size={14} aria-hidden="true" /> <span>{letter.attach}</span>
            {letter.kind !== "cold" && <button type="button" className="link-button" disabled={busy !== null} onClick={() => void go("attach", "change", { attach: false })}>Leave it out</button>}</p>
        ) : offer && (
          <p className="ml-letter__pdf"><button type="button" className="link-button" disabled={busy !== null} onClick={() => void go("attach", "change", { attach: true })}><Paperclip size={14} aria-hidden="true" /> Add {resume}</button></p>
        )}
        {how !== null ? (
          <form className="ml-how" onSubmit={(e: FormEvent) => { e.preventDefault(); if (how.trim()) rewrite(how); }}>
            <input aria-label="How should it change?" placeholder="Say no, but kindly" value={how} autoFocus maxLength={400} onChange={(e) => setHow(e.target.value)} />
            <Button type="submit" disabled={busy !== null || !how.trim()}>Change it</Button>
            <Button variant="quiet" aria-label="Leave it as it is" onClick={() => setHow(null)}><X size={15} aria-hidden="true" /></Button>
          </form>
        ) : (
          <div className="ml-tones" role="group" aria-label="Let XENIO change it">
            {HOW.map((h) => <button key={h} type="button" disabled={busy !== null} onClick={() => rewrite(h.toLowerCase())}>{h}</button>)}
            <button type="button" disabled={busy !== null} onClick={() => setHow("")}><PenLine size={13} aria-hidden="true" /> In your words</button>
            {busy === "rewrite" && <Loader2 size={15} className="spin-when-motion" aria-label="XENIO is rewriting it" />}
          </div>
        )}
      </div>
      <p className="ml-letter__note" id={`${id}-note`}>
        {holding ? <><Clock3 size={14} aria-hidden="true" /> <span>Goes by itself {left > 3600 && letter.send_at ? <b>{soon(letter.send_at)}</b> : <>in <b>{Math.floor(left / 60)}:{String(left % 60).padStart(2, "0")}</b></>}{letter.why && `: ${letter.why}`}</span></>
          : letter.state === "unsure" ? <><AlertTriangle size={14} aria-hidden="true" /> <span>It may have gone already. {letter.error} Send looks there first.</span></>
            : letter.state === "failed" ? <><AlertTriangle size={14} aria-hidden="true" /> <span>It did not go: {letter.error}</span></>
              : blank ? <><PenLine size={14} aria-hidden="true" /> <span>Fill in <b>{blank}</b> first</span></>
                : letter.kind === "cold" || letter.kind === "follow" ? <><Send size={14} aria-hidden="true" /> <span>{letter.kind === "cold" ? "First letter for" : "Follow-up for"} {letter.why}</span></>
                : letter.kind === "nudge" ? <><Clock3 size={14} aria-hidden="true" /> <span>A follow-up: {letter.why}</span></>
                : letter.kind === "reply" && letter.why ? <><Hand size={14} aria-hidden="true" /> <span>Asks you because {letter.why}</span></> : null}
      </p>
      {error && <p className="error-text" role="alert">{error}</p>}
      <div className="ml-letter__do">
        <Button variant="quiet" disabled={busy !== null} onClick={() => void go("drop", "drop")}><Trash2 size={15} aria-hidden="true" /> Drop</Button>
        {holding && <Button disabled={busy !== null} onClick={() => void go("stop", "stop")}><Hand size={15} aria-hidden="true" /> Stop</Button>}
        <Button variant="primary" disabled={busy !== null || Boolean(blank) || !body.trim() || !mail.can_send} title={mail.can_send ? undefined : "Allow sending first"}
          onClick={() => void go("send", "send", changed ? { body, ...(starts ? { subject } : {}) } : {})}>
          {busy === "send" ? <Loader2 size={15} className="spin-when-motion" aria-hidden="true" /> : <Send size={15} aria-hidden="true" />} {holding ? "Send now" : "Send"}</Button>
      </div>
    </li>
  );
}
