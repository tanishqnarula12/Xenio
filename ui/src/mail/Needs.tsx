// What needs you, the most important first, and what is coming up. One list for Today, for Mail and for XENIO Cloud: one press does it, or opens it.
import { AtSign, CalendarCheck, CalendarPlus, CalendarX2, Check, ChevronRight, Clock3, FileSpreadsheet, Flame, KeyRound, ListChecks, Loader2, MailQuestion, MailX, PauseCircle, Play, Send, ShieldCheck, Siren, UserRoundCheck, Video, type LucideIcon } from "lucide-react";
import { useState } from "react";
import { Button } from "../components/ui";
import { inGmail, iso } from "./bits";
import type { Agreed, MailAct, MailOp, Need } from "./types";

/** An item's icon and the colour of its tile. */
export const LOOK: Record<string, [LucideIcon, "" | "attention" | "danger" | "ok" | "day" | "streak"]> = {
  google: [KeyRound, "attention"], allow: [KeyRound, "attention"], paused: [PauseCircle, "attention"], clash: [CalendarX2, "attention"], failed: [MailX, "danger"], mail: [Siren, "danger"],
  due: [Clock3, "attention"], todo: [UserRoundCheck, "attention"], date: [CalendarCheck, "day"], ask: [CalendarPlus, "day"], letter: [MailQuestion, "ok"], start: [Play, ""], asked: [Send, ""], missing: [AtSign, ""], sheet: [FileSpreadsheet, "attention"],
  meeting: [Video, "day"], approval: [ShieldCheck, "attention"], task: [ListChecks, "danger"], streak: [Flame, "streak"],
};

/** Where an item leads: to a letter or a campaign on the Mail page, or to a page (``out``: Gmail or your calendar). */
export type Place = { id: string; words: string } | { href: string; words: string; out: boolean };
export function place(x: Need, account: string): Place | null {
  if (x.do === "letter" || x.do === "campaign") return { id: x.id, words: x.do === "letter" ? "Read it" : "Open it" };
  if (x.letter) return { id: x.letter, words: "Read my answer" };
  if (x.href && x.href !== "#/mail") return { href: x.href, words: x.action ?? "Open it", out: false };
  if (x.link?.startsWith("https://")) return { href: x.link, words: "In your calendar", out: true };
  if (x.thread && account) return { href: inGmail(account, x.thread), words: "In Gmail", out: true };
  return x.href ? { href: x.href, words: "Open Mail", out: false } : null;
}

const PRESS: Partial<Record<Need["do"], [MailOp, string][]>> = { seen: [["seen", "Done"]], date_in: [["date_out", "No"], ["date_in", "Put it in"]], allow: [["allow", "Open Google"]] };

/** What one press does about it. ``mac``: this is the Mac's own window, the only place where Google can ask you something. */
export function Press({ x, act, mac = false }: { x: Pick<Need, "id" | "do" | "title">; act: MailAct; mac?: boolean }) {
  const [busy, setBusy] = useState<MailOp | null>(null);
  const [error, setError] = useState<string | null>(null);
  const buttons = x.do === "allow" && !mac ? undefined : PRESS[x.do];
  if (!buttons) return null;
  const press = async (op: MailOp) => {
    setBusy(op);
    setError(null);
    try { await act(op, x.id ? { id: x.id } : undefined); } catch (e) { setError((e as Error).message); } finally { setBusy(null); }
  };
  return (
    <div className="nd__do">
      {buttons.map(([op, words]) => (
        <Button key={op} variant={op === "date_out" ? "quiet" : "secondary"} disabled={busy !== null} aria-label={`${words}: ${x.title}`} onClick={() => void press(op)}>
          {busy === op ? <Loader2 size={15} className="spin-when-motion" aria-hidden="true" /> : op === "seen" ? <Check size={15} aria-hidden="true" /> : null} {words}</Button>
      ))}
      {error && <p className="error-text" role="alert">{error}</p>}
    </div>
  );
}

function Item({ x, account, act, mac, onOpen }: { x: Need; account: string; act: MailAct; mac: boolean; onOpen: (id: string) => void }) {
  const to = place(x, account);
  const [Icon, tone] = LOOK[x.kind] ?? [ListChecks, ""];
  const does = x.do === "seen" || x.do === "date_in" || (x.do === "allow" && mac);
  return (
    <li className="nd__row">
      <span className={`nd__icon nd__icon--${tone || "plain"}`} aria-hidden="true"><Icon size={18} /></span>
      <div className="nd__text">
        {!to ? <strong>{x.title}</strong> : "id" in to ? <button type="button" className="nd__open" onClick={() => onOpen(to.id)}>{x.title}</button>
          : <a className="nd__open" href={to.href} {...(to.out ? { target: "_blank", rel: "noreferrer" } : {})}>{x.title}</a>}
        <p>{x.text}</p>
      </div>
      {does ? <Press x={x} act={act} mac={mac} /> : to && <span className="nd__go" aria-hidden="true"><span>{to.words}</span><ChevronRight size={16} /></span>}
    </li>
  );
}

const AT_ONCE = 5;

/** ``onOpen``: a letter or a campaign of the Mail page was asked for. */
export function Needs({ items, account, act, mac = false, onOpen }: { items: Need[]; account: string; act: MailAct; mac?: boolean; onOpen: (id: string) => void }) {
  const [all, setAll] = useState(false);
  const shown = all ? items : items.slice(0, AT_ONCE), more = items.length - AT_ONCE;
  return (
    <div className="nd">
      <ul>{shown.map((x) => <Item key={`${x.kind}-${x.id || x.title}`} x={x} account={account} act={act} mac={mac} onOpen={onOpen} />)}</ul>
      {more > 0 && <button type="button" className="nd__more" aria-expanded={all} onClick={() => setAll((a) => !a)}>{all ? "Show the first five" : `Show ${more} more`}</button>}
    </div>
  );
}

/** Where it is: a link says to which site it leads, because it came from somebody's email. */
function Where({ at }: { at: string }) {
  const url = /^https:\/\//i.test(at) && URL.canParse(at) ? new URL(at) : null;
  return url ? <a className="nd__join" href={url.href} target="_blank" rel="noreferrer">Join on {url.hostname}</a> : <>{at}</>;
}

/** One time that is agreed, with a calendar leaf. Without ``act`` it is only told. */
export function Day({ d, act }: { d: Agreed; act?: MailAct }) {
  const [sure, setSure] = useState(false);
  const at = new Date(d.start * 1000);
  const inCalendar = d.kept && d.link.startsWith("https://");
  const about = [d.what === "Due" ? "" : `${d.minutes} min`, d.role, d.what === "Due" ? "" : d.person].filter(Boolean).join(" · ");
  return (
    <li className="nd__row nd__row--day">
      <time className="nd__leaf" dateTime={iso(d.start) ?? undefined}><span>{at.toLocaleDateString([], { month: "short" })}</span><b>{at.getDate()}</b></time>
      <div className="nd__text">
        <strong>{d.title}</strong>
        <p>{d.when.charAt(0).toUpperCase() + d.when.slice(1)}{about && ` · ${about}`}</p>
        {(d.place || inCalendar) && <p className="nd__links">{d.place && <span><Where at={d.place} /></span>}{inCalendar && <a href={d.link} target="_blank" rel="noreferrer">In your calendar</a>}</p>}
        {!d.over && (d.why ? <p className="nd__warn">{d.why.charAt(0).toUpperCase() + d.why.slice(1)}.</p> : !d.kept && d.state === "fixed" && <p className="nd__warn">Not in your calendar yet.</p>)}
      </div>
      {d.over || !act ? null : !d.kept ? <Press x={{ id: d.id, do: "date_in", title: d.title }} act={act} />
        : sure ? <TakeOut d={d} act={act} onDone={() => setSure(false)} />
          : <div className="nd__do"><Button variant="quiet" aria-label={`Take it out: ${d.title}`} onClick={() => setSure(true)}>Take it out</Button></div>}
    </li>
  );
}

function TakeOut({ d, act, onDone }: { d: Agreed; act: MailAct; onDone: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const go = async () => { setBusy(true); setError(null); try { await act("date_out", { id: d.id }); onDone(); } catch (e) { setError((e as Error).message); setBusy(false); } };
  return (
    <div className="nd__do"><Button variant="quiet" disabled={busy} onClick={onDone}>Keep it</Button>
      <Button variant="danger" disabled={busy} autoFocus onClick={() => void go()}>Take it out of your calendar</Button>
      {error && <p className="error-text" role="alert">{error}</p>}</div>
  );
}
