// My day in XENIO's window on the Mac: a page of its own, and one line about it on the Today page. The plan is kept on your server, so here and on
// your phone it is the same one. When it cannot be shown, the page says why and what to do (2026-12-26: it was just not there).
import { ArrowRight, CalendarCheck2, CloudOff, Loader2 } from "lucide-react";
import { useEffect, useState } from "react";
import { PageHeader } from "../components/ui";
import { useApp } from "../state/context";
import { href } from "../state/router";
import { useResource } from "../state/useResource";
import { DayPlan } from "./DayPlan";
import type { PlanAct, PlanDay, PlanHere } from "./types";

function useMyDay() {
  const { app } = useApp();
  const res = useResource(() => app.api.plan(), ["mail"]);
  const [here, setHere] = useState<PlanHere | null>(null);
  useEffect(() => { if (res.data) setHere(res.data); }, [res.data]);
  const waits = here !== null && !here.on;
  useEffect(() => { const t = window.setInterval(() => { if (document.visibilityState === "visible") res.reload(); }, waits ? 8_000 : 30_000); return () => window.clearInterval(t); }, [res.reload, waits]);
  const act: PlanAct = async (op, more) => {
    const after = await app.api.plan(op, more);
    if (!after.on) throw new Error("There is no server that keeps your day");
    setHere(after);
    return after;
  };
  return { here, act, error: res.error };
}

const WHY = {
  none: ["My day lives on your own server", "That is how it is the same here and on your phone, and how XENIO can remind you while this Mac sleeps. It takes one setup.", "Set up XENIO Cloud"],
  old: ["Your server needs an update first", "It runs an older XENIO that cannot plan your day yet. Press Update the server there, and your day shows here by itself.", "Open XENIO Cloud"],
  away: ["Your server does not answer right now", "Mostly that is the internet. I keep asking, and your day shows here by itself.", ""],
} as const;

export function MyDayPage() {
  const { here, act, error } = useMyDay();
  const why = here && !here.on ? WHY[here.why ?? "away"] : !here && error ? WHY.away : null;
  return (
    <div className="dp-page">
      <PageHeader title="My day" intro={here?.on && here.away ? "Your server does not answer right now. This is how it was." : "Say it in one go, the way you think it. I sort it into a day."} />
      {here?.on ? <div className="td-day"><DayPlan state={here} act={act} /></div>
        : why ? <section className="dp-away" aria-labelledby="dp-away-h"><CloudOff size={22} aria-hidden="true" /><div><h2 id="dp-away-h">{why[0]}</h2><p>{why[1]}</p>{why[2] && <a className="btn btn--primary" href={href("settings", "cloud")}>{why[2]}</a>}</div></section>
          : <p className="state-note" role="status"><Loader2 size={16} className="spin-when-motion" aria-hidden="true" /> One moment</p>}
    </div>
  );
}

const at = (seconds: number) => new Date(seconds * 1000).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });

/** Your day in one line: what you are at, or what comes next. */
function inShort(day: PlanDay, now: number): [string, string] {
  const open = day.items.filter((x) => x.state === "open"), done = day.items.filter((x) => x.state === "done").length;
  const on = open.find((x) => x.at <= now && now < x.at + x.minutes * 60), next = open.find((x) => x.at > now);
  const count = day.items.length ? `${done} of ${day.items.length} done` : "";
  if (on) return [on.title, `Now, until ${at(on.at + on.minutes * 60)}. ${count}`];
  if (next) return [next.title, `Next, at ${at(next.at)}. ${count}`];
  if (open.length) return [`${open.length} still open`, count];
  if (day.chill && !day.items.length) return ["Chill day", "Nothing is planned"];
  return day.items.length ? ["All done for today", count] : ["Nothing planned yet", "Say what today or tomorrow is for"];
}

/** On the Today page. Without a server there is nothing to say about it. */
export function MyDayLine({ now }: { now: Date }) {
  const { here } = useMyDay();
  if (!here || (!here.on && here.why === "none")) return null;
  const [what, more] = here.on ? inShort(here.today, now.getTime() / 1000) : [WHY[here.why ?? "away"][0], "Open it to see what to do"];
  return (
    <a className="dp-short" href={href("myday")} aria-label={`My day: ${what}. ${more}`}>
      <CalendarCheck2 size={20} aria-hidden="true" /><span><span className="dp-short__label">My day</span><strong>{what}</strong><span className="meta">{more}</span></span><ArrowRight size={16} aria-hidden="true" />
    </a>
  );
}
