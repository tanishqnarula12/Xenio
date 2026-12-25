// What was said between you and XENIO Cloud: a turn with all that came of it, and the whole conversation.
import { ArrowUpRight, Check, CornerUpLeft, Loader2 } from "lucide-react";
import { useState } from "react";
import { Button } from "../components/ui";
import type { Said } from "./link";

/** What really happened, one line each. */
export function Did({ did }: { did: string[] }) {
  return <ul className="cl-did" aria-label="Done">{did.map((d) => <li key={d}><Check size={15} aria-hidden="true" /><span>{d}</span></li>)}</ul>;
}

export function Links({ links }: { links: NonNullable<Said["links"]> }) {
  return (
    <ul className="cl-links" aria-label="Where it read that">
      {links.filter((l) => /^https?:\/\//i.test(l.url) && URL.canParse(l.url)).map((l) => (
        <li key={l.url}><a href={l.url} target="_blank" rel="noreferrer"><span>{l.title || l.url}</span><small>{new URL(l.url).hostname.replace(/^www\./, "")}</small><ArrowUpRight size={14} aria-hidden="true" /></a></li>
      ))}
    </ul>
  );
}

/** A question that only you can answer. */
export function Ask({ ask, onAnswer }: { ask: NonNullable<Said["ask"]>; onAnswer: (id: string, yes: boolean) => Promise<void> }) {
  const [busy, setBusy] = useState<boolean | null>(null);
  const go = async (yes: boolean) => { setBusy(yes); await onAnswer(ask.id, yes); setBusy(null); };
  return (
    <div className="cl-ask" role="group" aria-label="XENIO asks you">
      <p>{ask.text}</p>
      <div>
        <Button variant="quiet" disabled={busy !== null} onClick={() => void go(false)}>{ask.no ?? "Leave it"}</Button>
        <Button variant="primary" disabled={busy !== null} onClick={() => void go(true)}>{busy && <Loader2 size={15} className="spin-when-motion" aria-hidden="true" />}{ask.yes}</Button>
      </div>
    </div>
  );
}

const time = (at: number) => new Date(at * 1000).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
const day = (at: number) => {
  const d = new Date(at * 1000), days = Math.round((new Date().setHours(0, 0, 0, 0) - new Date(d).setHours(0, 0, 0, 0)) / 86_400_000);
  return days === 0 ? "Today" : days === 1 ? "Yesterday" : d.toLocaleDateString([], { weekday: "long", day: "numeric", month: "long" });
};

/** The whole conversation, the newest at the bottom. ``onLetter``: read a letter that it wrote. */
export function Talked({ messages, onLetter, onAnswer }: { messages: Said[]; onLetter: (id: string) => void; onAnswer: (id: string, yes: boolean) => Promise<void> }) {
  if (!messages.length) return <p className="cl-none">Nothing yet. Say or type something, and it stands here.</p>;
  return (
    <ol className="cl-talked">
      {messages.map((m, i) => {
        const before = messages[i - 1], first = !before || day(before.at) !== day(m.at);
        return (
          <li key={m.n} className={`cl-said cl-said--${m.who}`}>
            {first && <p className="cl-said__day">{day(m.at)}</p>}
            <p className="cl-said__text"><span className="sr-only">{m.who === "you" ? "You: " : "XENIO: "}</span>{m.text}</p>
            {m.did && m.did.length > 0 && <Did did={m.did} />}
            {m.links && m.links.length > 0 && <Links links={m.links} />}
            {m.ask && <Ask ask={m.ask} onAnswer={onAnswer} />}
            {m.letter && <button type="button" className="cl-said__letter" onClick={() => onLetter(m.letter!)}><CornerUpLeft size={14} aria-hidden="true" /> Read the letter</button>}
            {(first || m.at - before.at > 900) && <time className="cl-said__time" dateTime={new Date(m.at * 1000).toISOString()}>{time(m.at)}</time>}
          </li>
        );
      })}
    </ol>
  );
}
