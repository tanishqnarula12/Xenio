/** The daily brief as a card under XENIO's reply ("play today's brief"): the one thing, Play brief, and Today. */
import { ArrowRight, Sunrise } from "lucide-react";
import { PlayBrief } from "../pages/PlayBrief";
import { useApp } from "../state/context";
import { href } from "../state/router";
import { useResource } from "../state/useResource";

export function BriefCard() {
  const { app } = useApp();
  const brief = useResource((s) => app.api.brief(false, s), ["brief"]);
  const b = brief.data;
  if (brief.error) return <p className="meta">The brief could not be loaded: {brief.error}</p>;
  if (!b) return <div className="brief-card brief-card--loading" aria-busy="true"><Sunrise size={14} aria-hidden="true" /> Getting your brief…</div>;
  return (
    <section className={`brief-card brief-card--${b.part}`} aria-label="Today's brief">
      <span className="brief-card__label"><Sunrise size={13} aria-hidden="true" /> {b.date}</span>
      <span className="brief-card__one"><span className="meta">Your one thing</span><strong>{b.one_thing.title}</strong></span>
      <div className="brief-card__actions">
        <PlayBrief text={b.spoken} auto={false} compact />
        <a className="brief-card__open" href={href("today")}>Open Today <ArrowRight size={13} aria-hidden="true" /></a>
      </div>
    </section>
  );
}
