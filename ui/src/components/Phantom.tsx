import { useEffect, useState, type Ref } from "react";
import { Ghost, Square } from "lucide-react";
import type { PhantomOffer, PhantomSession } from "../api/types";
import { useApp, useAppState } from "../state/context";

/** Seconds left on the offer, ticking: the card answers "no" by itself when it runs out (the backend decides that). */
function useSecondsLeft(expiresAt: number): number {
  const left = () => Math.max(0, expiresAt * 1000 - Date.now()) / 1000;
  const [seconds, setSeconds] = useState(left);
  useEffect(() => {
    const id = window.setInterval(() => setSeconds(left()), 200);
    return () => window.clearInterval(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [expiresAt]);
  return seconds;
}

/** Phantom Mode's offer: 30 seconds to say Go. Only Go starts it; running out, or Not now, means nothing happens. */
export function PhantomOfferCard({ offer, onAnswer, boxRef }: { offer: PhantomOffer; onAnswer: (go: boolean) => void; boxRef?: Ref<HTMLDivElement> }) {
  const seconds = useSecondsLeft(offer.expires_at);
  const [sent, setSent] = useState<boolean | null>(null);
  const r = 17, around = 2 * Math.PI * r;
  const what = offer.kind === "chat"
    ? <>Chat with <b>{offer.who}</b> on {offer.where} as you, on its own, for up to {offer.minutes} min.</>
    : <>Work on its own, step by step, for up to {offer.minutes} min.</>;
  const answer = (go: boolean) => { setSent(go); onAnswer(go); };
  return (
    <div className="phantom phantom--offer" ref={boxRef} role="alertdialog" aria-labelledby="phantom-title" aria-describedby="phantom-what">
      <div className="phantom__top">
        <span className="phantom__ring" aria-label={`${Math.ceil(seconds)} seconds left`} role="timer">
          <svg viewBox="0 0 40 40" aria-hidden="true">
            <circle cx="20" cy="20" r={r} className="phantom__ring-track" />
            <circle cx="20" cy="20" r={r} className="phantom__ring-left" strokeDasharray={around}
              strokeDashoffset={around * (1 - seconds / Math.max(1, offer.seconds))} />
          </svg>
          <span>{Math.ceil(seconds)}</span>
        </span>
        <div>
          <h3 id="phantom-title" className="phantom__title"><Ghost size={15} aria-hidden="true" /> Phantom Mode</h3>
          <p id="phantom-what" className="phantom__what">{what}</p>
        </div>
      </div>
      {offer.goal && <p className="phantom__goal">“{offer.goal}”</p>}
      <p className="phantom__rules">
        {offer.kind === "chat"
          ? "It never sends money, codes or links, never makes things up about you, and asks you what only you can answer."
          : "Small steps go ahead without asking; real decisions, sign-ins and payments still come to you."} Stop any time.
      </p>
      <div className="phantom__actions">
        <button type="button" className="phantom__btn" onClick={() => answer(false)} disabled={sent !== null || seconds <= 0}>Not now</button>
        <button type="button" className="phantom__btn phantom__btn--go" onClick={() => answer(true)} disabled={sent !== null || seconds <= 0} autoFocus>
          {sent === true ? "Starting…" : seconds <= 0 ? "Time ran out" : "Go Phantom"}
        </button>
      </div>
    </div>
  );
}

const STATUS: Record<PhantomSession["status"], string> = {
  starting: "Starting", watching: "Watching", reading: "Reading", replying: "Replying", waiting_for_you: "Needs you",
  flagged: "Paused", ended: "Ended",
};

/** Phantom Mode at work: what it is doing, the last few lines of the chat (or of the work), and Stop. */
export function PhantomLive({ session, onStop, onChoose, boxRef }: { session: PhantomSession; onStop: () => void;
  onChoose?: (choice: "take_over" | "together") => void; boxRef?: Ref<HTMLDivElement> }) {
  const needs = session.status === "waiting_for_you" || session.status === "flagged";
  const header = session.kind === "chat" ? `${session.who} · ${session.where}${session.together ? " · with XENIO" : ""}` : "Working on its own";
  return (
    <div className={`phantom phantom--live ${needs ? "phantom--needs" : ""}`} ref={boxRef} aria-live="polite">
      <div className="phantom__head">
        <span className="phantom__dot" aria-hidden="true" />
        <span className="phantom__title"><Ghost size={14} aria-hidden="true" /> Phantom Mode</span>
        <span className="phantom__who">{header}</span>
        {session.status !== "ended" && (
          <button type="button" className="phantom__stop" onClick={onStop} aria-label="Stop Phantom Mode">
            <Square size={11} aria-hidden="true" /> Stop
          </button>
        )}
      </div>
      <p className="phantom__say"><b>{STATUS[session.status]}</b>{session.say && session.say !== STATUS[session.status] ? ` · ${session.say}` : ""}</p>
      {needs && (session.question || session.flag) && (
        <p className="phantom__ask">{session.question || `${session.flag?.why}${session.flag?.message ? `: “${session.flag.message}”` : ""}`}{session.caught ? "" : " Tell XENIO what to say, or stop it."}</p>
      )}
      {session.caught && onChoose && (  /* they asked whether it is a bot: it never denies it; you choose */
        <div className="phantom__actions">
          <button type="button" className="phantom__btn" onClick={() => onChoose("take_over")}>Take over</button>
          <button type="button" className="phantom__btn phantom__btn--go" onClick={() => onChoose("together")}>XENIO joins openly</button>
        </div>
      )}
      {session.log.length > 0 && (
        <div className="phantom__log">
          {session.log.slice(-4).map((line, i) => (
            <span key={i} className={`phantom__line phantom__line--${line.dir}`}>
              <i>{session.kind === "task" ? "Step" : line.dir === "in" ? session.who.split(" ")[0] : "You"}</i> {line.text}
            </span>
          ))}
        </div>
      )}
      <p className="phantom__foot">
        {session.status === "ended" ? `Ended: ${session.ended}` : session.kind === "chat" ? `${session.sent} of ${session.max_messages} messages` : `${Math.ceil(session.left_s / 60)} min left at most`}
        {session.summary ? ` · ${session.summary}` : ""}
      </p>
    </div>
  );
}

/** Phantom Mode wherever you are in XENIO: its offer while it waits for you, then the session while it runs. */
export function PhantomBanner({ boxRef }: { boxRef?: Ref<HTMLDivElement> }) {
  const { app } = useApp();
  const phantom = useAppState((s) => s.assistant?.phantom ?? null);
  const answer = (go: boolean) => {
    if (!phantom?.offer) return;
    void app.api.phantomAnswer(phantom.offer.id, go).catch((error: unknown) =>
      app.store.notify({ tone: "danger", title: "Phantom Mode", message: error instanceof Error ? error.message : String(error) }));
  };
  const stop = () => { void app.api.phantomStop().catch(() => {}); };
  const choose = (choice: "take_over" | "together") => {
    void app.api.phantomChoose(choice).catch((error: unknown) =>
      app.store.notify({ tone: "danger", title: "Phantom Mode", message: error instanceof Error ? error.message : String(error) }));
  };
  if (phantom?.offer) return <PhantomOfferCard offer={phantom.offer} onAnswer={answer} boxRef={boxRef} />;
  if (phantom?.session && phantom.session.status !== "ended") return <PhantomLive session={phantom.session} onStop={stop} onChoose={choose} boxRef={boxRef} />;
  return null;
}

export function usePhantomShowing(): boolean {
  return useAppState((s) => Boolean(s.assistant?.phantom?.offer || (s.assistant?.phantom?.session && s.assistant.phantom.session.status !== "ended")));
}
