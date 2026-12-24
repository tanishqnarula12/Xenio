// A letter of your own: you write it and send it, with one press. XENIO can write it for you, too; then it waits for your yes like every other.
import { Loader2, Paperclip, Send, Sparkles } from "lucide-react";
import { useId, useState, type FormEvent } from "react";
import { Button } from "../components/ui";
import type { MailAct, MailState } from "./types";

/** ``mail``: the email it answers. ``key``: this very letter, so that Send twice on a weak line is still one letter. */
export interface Draft { key: string; mail: string; name: string; to: string; subject: string; body: string; request: string; attach: boolean; own: boolean }
export const empty = (): Draft => ({ key: Array.from(crypto.getRandomValues(new Uint8Array(12)), (b) => b.toString(16).padStart(2, "0")).join(""), mail: "", name: "", to: "", subject: "", body: "", request: "", attach: false, own: true });

const ADDRESS = /^[^\s@<>]+@[^\s@<>]+\.[a-z]{2,24}$/i;

/** ``onDone``: with a sentence when it went, without one when you closed it; then your words are still there the next time. */
export function Compose({ draft, change, mail, act, onDone }: { draft: Draft; change: (d: Draft) => void; mail: MailState; act: MailAct; onDone: (what?: string) => void }) {
  const id = useId(), [busy, setBusy] = useState<"" | "send" | "keep" | "write">(""), [error, setError] = useState<string | null>(null);
  const set = (part: Partial<Draft>) => change({ ...draft, ...part });
  const to = draft.to.trim(), who = draft.name || to, resume = mail.me?.resume ?? "", answers = Boolean(draft.mail);
  const go = async (what: "send" | "keep" | "write") => {
    if (busy) return;
    setBusy(what);
    setError(null);
    const letter = { to, ...(answers ? { mail: draft.mail } : { subject: draft.subject }), ...(resume && !answers ? { attach: draft.attach } : {}) };
    try {
      await act("write", what === "write" ? { to, request: draft.request } : { ...letter, body: draft.body, key: draft.key, ...(what === "send" ? { send: true } : {}) });
      onDone(what === "send" ? `Sent to ${who}.` : what === "keep" ? "Kept. It waits below for your Send." : "Written. Read it below, then send it.");
    } catch (e) { setError((e as Error).message); setBusy(""); }
  };
  const ready = ADDRESS.test(to) && Boolean((draft.own ? draft.body : draft.request).trim());
  const submit = (e: FormEvent) => { e.preventDefault(); if (ready && (!draft.own || mail.can_send)) void go(draft.own ? "send" : "write"); };
  const spin = <Loader2 size={15} className="spin-when-motion" aria-hidden="true" />;
  return (
    <form className="ml-write" onSubmit={submit} noValidate aria-label={answers ? `Answer to ${who}` : "New email"}>
      {answers ? <p className="ml-letter__to"><span className="meta">Answer to</span> <strong>{who}</strong> <span className="meta">{draft.subject}</span></p> : (
        <div className="segmented ml-write__who" role="group" aria-label="Who writes it">
          <button type="button" aria-pressed={draft.own} className={draft.own ? "is-on" : ""} onClick={() => set({ own: true })}>I write it</button>
          <button type="button" aria-pressed={!draft.own} className={draft.own ? "" : "is-on"} onClick={() => set({ own: false })}><Sparkles size={14} aria-hidden="true" /> XENIO writes it</button>
        </div>
      )}
      {!answers && <label><span className="meta">To</span><input value={draft.to} onChange={(e) => set({ to: e.target.value })} inputMode="email" autoCapitalize="none" autoCorrect="off" autoComplete="email" placeholder="name@example.com" autoFocus /></label>}
      {draft.own ? (
        <>
          {!answers && <label><span className="meta">Subject</span><input value={draft.subject} maxLength={200} onChange={(e) => set({ subject: e.target.value })} /></label>}
          <label><span className="meta">Message</span><textarea className="ml-write__body" value={draft.body} rows={8} maxLength={6000} autoFocus={answers} onChange={(e) => set({ body: e.target.value })} aria-describedby={`${id}-note`} /></label>
          {resume && !answers && <label className="choice"><input type="checkbox" checked={draft.attach} onChange={(e) => set({ attach: e.target.checked })} /> <Paperclip size={14} aria-hidden="true" /> Attach {resume}</label>}
          <p className="meta" id={`${id}-note`}>{mail.can_send ? `It goes from ${mail.account || "your Gmail"}, exactly as you write it.` : "XENIO may not send email yet. Allow it above, then Send works."}</p>
        </>
      ) : <label><span className="meta">What should it say?</span><textarea value={draft.request} rows={3} maxLength={2000} onChange={(e) => set({ request: e.target.value })} placeholder="Ask if the lab is open on Friday" /></label>}
      {error && <p className="error-text" role="alert">{error}</p>}
      <div className="ml-letter__do"><Button variant="quiet" onClick={() => onDone()}>Close</Button>
        {draft.own ? (
          <><Button disabled={Boolean(busy) || !ready} onClick={() => void go("keep")}>{busy === "keep" && spin} Keep for later</Button>
            <Button type="submit" variant="primary" disabled={Boolean(busy) || !ready || !mail.can_send}>{busy === "send" ? spin : <Send size={15} aria-hidden="true" />} Send</Button></>
        ) : <Button type="submit" variant="primary" disabled={Boolean(busy) || !ready}>{busy === "write" ? spin : <Sparkles size={15} aria-hidden="true" />} Write it</Button>}
      </div>
    </form>
  );
}
