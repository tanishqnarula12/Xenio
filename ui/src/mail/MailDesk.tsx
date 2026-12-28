// The mail desk: what waits for your yes, what came in, and what went out. The same on the Mac, the phone and XENIO Cloud's own page;
// where it runs only changes who `act` talks to.
import { Ban, ChevronDown, Clock3, CornerUpLeft, Heart, Loader2, MailCheck, MailQuestion, PenLine, Plus, RefreshCw, Reply, Siren, Star, Trash2 } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Button, Empty, Section, Status, Time } from "../components/ui";
import { inGmail, iso, rupees } from "./bits";
import { Compose, empty, type Draft } from "./Compose";
import { Flow, type Place } from "./Flow";
import { LetterCard } from "./LetterCard";
import { Day, Needs } from "./Needs";
import { Outreach } from "./Outreach";
import { Interviews } from "./Prep";
import type { InMail, Letter, MailAct, MailRule, MailState, Work } from "./types";

const NOBODY = /(^|[._+-])(no|do[._-]?not)[._-]?reply|mailer[._-]?daemon/i; // nobody reads answers there

const DID: Record<string, string> = { asks: "answer ready", answering: "being answered", answered: "answered", ignored: "ignored by your rule", yourself: "you answered", not_wanted: "you usually do not answer",
  auto: "automatic answer", bounced: "came back", said_no: "they said no" };

function Came({ mail, account, answer }: { mail: InMail; account: string; answer?: () => void }) {
  const strong = mail.importance === "urgent" || mail.importance === "important";
  const Icon = mail.importance === "urgent" ? Siren : Star;
  return (
    <li className={`ml-in ${strong ? "ml-in--strong" : ""}`}>
      <span className="ml-in__mark">{strong ? <Icon size={15} aria-label={mail.importance === "urgent" ? "Urgent" : "Important"} /> : mail.good ? <Heart size={15} className="ml-in__good" aria-label="Good to hear" /> : null}</span>
      <div><p>{mail.thread && account ? <a href={inGmail(account, mail.thread)} target="_blank" rel="noreferrer" title="Open in Gmail"><strong>{mail.sender || mail.address}</strong></a> : <strong>{mail.sender || mail.address}</strong>} {DID[mail.did] && <span className="ml-in__did">{DID[mail.did]}</span>}</p>
        <p>{mail.summary || mail.subject}</p>
        {mail.deadline && <p className="ml-in__due"><Clock3 size={13} aria-hidden="true" /> {mail.deadline}{mail.remind ? `, reminder ${new Date(mail.remind * 1000).toLocaleString([], { weekday: "short", hour: "numeric", minute: "2-digit" })}` : ""}</p>}</div>
      <div className="ml-in__side"><Time iso={iso(mail.at)} />
        {answer && <Button variant="quiet" aria-label={`Answer ${mail.sender || mail.address}`} title="Answer" onClick={answer}><Reply size={16} aria-hidden="true" /></Button>}</div>
    </li>
  );
}

function Gone({ letter, lit }: { letter: Letter; lit: boolean }) {
  const [open, setOpen] = useState(lit);
  const sent = letter.state === "sent";
  useEffect(() => { if (lit) setOpen(true); }, [lit]);
  return (
    <li id={letter.id} tabIndex={-1} className={`ml-gone ${lit ? "is-lit" : ""}`}>
      <button type="button" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        {sent ? <MailCheck size={16} aria-hidden="true" /> : letter.state === "sending" ? <Loader2 size={16} className="spin-when-motion" aria-hidden="true" /> : <Ban size={16} aria-hidden="true" />}
        <span><strong>{letter.from?.sender || letter.to_address}</strong><span>{letter.subject}</span></span>
        <span className="ml-gone__when">{sent ? (letter.origin === "alone" || letter.origin === "auto" ? "By itself" : letter.kind === "cold" || letter.kind === "follow" ? "Outreach" : "Your yes") : letter.state === "sending" ? "Going out" : letter.error === "withdrawn" ? "Taken back" : "Dropped"} <Time iso={iso(letter.sent ?? letter.changed)} /></span>
        <ChevronDown size={15} aria-hidden="true" className="ml-gone__open" />
      </button>
      {open && (
        <div className="ml-gone__more"><p className="ml-gone__body">{letter.body}</p>
          <ol>{letter.steps.map((s, i) => <li key={i}><Time iso={iso(s.at)} /> <span>{s.what}</span></li>)}</ol></div>
      )}
    </li>
  );
}

const DO: Record<MailRule["do"], string> = { reply: "answer with", tell: "always tell me", ignore: "leave me alone" };

function Rules({ rules, save }: { rules: MailRule[]; save: (rules: MailRule[]) => Promise<void> }) {
  const [adding, setAdding] = useState(false);
  const [rule, setRule] = useState<MailRule>({ when: "", do: "reply", text: "" });
  const add = async (e: FormEvent) => {
    e.preventDefault();
    await save([...rules, rule]);
    setRule({ when: "", do: "reply", text: "" });
    setAdding(false);
  };
  return (
    <div className="ml-rules">
      <h3>Your rules</h3>
      {!rules.length && !adding && <p className="meta">For example: when someone asks for my DSA sheet, answer with this link. Your own words go out by themselves, after the wait.</p>}
      <ul>{rules.map((r, i) => (
        <li key={r.id ?? i}><p>When an email <b>{r.when}</b>, {DO[r.do]}{r.do === "reply" && <>: <q>{r.text}</q></>}</p>
          <Button variant="quiet" aria-label={`Remove the rule: ${r.when}`} onClick={() => void save(rules.filter((_, k) => k !== i))}><Trash2 size={15} aria-hidden="true" /></Button></li>
      ))}</ul>
      {adding ? (
        <form onSubmit={(e) => void add(e)} className="ml-write" aria-label="New rule">
          <label><span className="meta">When an email</span><input value={rule.when} maxLength={200} autoFocus placeholder="asks for my DSA sheet" onChange={(e) => setRule({ ...rule, when: e.target.value })} /></label>
          <label><span className="meta">XENIO should</span><select value={rule.do} onChange={(e) => setRule({ ...rule, do: e.target.value as MailRule["do"] })}>
            <option value="reply">answer with my words</option><option value="tell">always tell me</option><option value="ignore">leave me alone about it</option></select></label>
          {rule.do === "reply" && <label><span className="meta">My words</span><textarea rows={3} maxLength={1500} value={rule.text} onChange={(e) => setRule({ ...rule, text: e.target.value })} /></label>}
          <div className="ml-letter__do"><Button variant="quiet" onClick={() => setAdding(false)}>Cancel</Button><Button type="submit" variant="primary" disabled={!rule.when.trim() || (rule.do === "reply" && !rule.text.trim())}>Add rule</Button></div>
        </form>
      ) : <Button onClick={() => setAdding(true)}><Plus size={15} aria-hidden="true" /> Add a rule</Button>}
    </div>
  );
}

function Settings({ mail, act }: { mail: MailState; act: MailAct }) {
  const s = mail.settings;
  const [name, setName] = useState(s.name);
  const [told, setTold] = useState(s.instructions);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { setName(s.name); setTold(s.instructions); }, [s.name, s.instructions]);
  const save = async (change: Record<string, unknown>) => { setError(null); try { await act("settings", change); } catch (e) { setError((e as Error).message); } };
  return (
    <div className="ml-settings">
      <label className="choice"><input type="checkbox" checked={s.alone} onChange={(e) => void save({ alone: e.target.checked })} /> Answer simple mail by itself</label>
      <p className="meta">A short thank-you or “got it” to someone you wrote to before, a few kind words to a real person who wrote you something nice (at most three a day to people you do not know yet), and your own rules below. Never a promise, a date, a number or a link in XENIO's words. At most ten a day. A campaign answers its companies by its own setting.</p>
      {s.alone && <label className="field-inline">Wait before it goes <select value={s.hold_minutes} onChange={(e) => void save({ hold_minutes: Number(e.target.value) })}>
        {[...new Set([1, 3, 5, 10, 30, s.hold_minutes])].sort((a, b) => a - b).map((m) => <option key={m} value={m}>{m} min</option>)}</select></label>}
      <label className="choice"><input type="checkbox" checked={s.calendar ?? true} onChange={(e) => void save({ calendar: e.target.checked })} /> Put calls and interviews in my calendar</label>
      <p className="meta">As soon as you and a company agree on a time by mail. It moves when they move it, and is marked when they call it off. Without this, XENIO asks you first.</p>
      <Rules rules={s.rules} save={(rules) => save({ rules })} />
      <label className="field-label" htmlFor="ml-name">Sign letters as</label>
      <input id="ml-name" value={name} maxLength={60} onChange={(e) => setName(e.target.value)} onBlur={() => name !== s.name && void save({ name })} />
      <label className="field-label" htmlFor="ml-told">What XENIO should know about your mail</label>
      <textarea id="ml-told" rows={3} maxLength={2000} value={told} placeholder="Mail from my college is always important. I answer in English." onChange={(e) => setTold(e.target.value)} onBlur={() => told !== s.instructions && void save({ instructions: told })} />
      <div className="field-inline"><span>Quiet from</span><input type="time" aria-label="Quiet from" value={s.quiet_from} onChange={(e) => e.target.value && void save({ quiet_from: e.target.value })} />
        <span>to</span><input type="time" aria-label="Quiet until" value={s.quiet_to} onChange={(e) => e.target.value && void save({ quiet_to: e.target.value })} /></div>
      <p className="meta">At night only urgent mail makes a sound; the rest comes as one note in the morning.</p>
      <label className="field-inline">Spend at most <select value={s.budget} onChange={(e) => void save({ budget: Number(e.target.value) })}>
        {[...new Set([50, 100, 150, 300, 500, 1000, s.budget])].sort((a, b) => a - b).map((n) => <option key={n} value={n}>₹{n}</option>)}</select> a month</label>
      <p className="meta">For reading and writing your mail with the model at Nabh Cloud. So far this month: {rupees(mail.spent ?? 0)}. At the limit XENIO stops and tells you.</p>
      {error && <p className="error-text" role="alert">{error}</p>}
      <Button variant="quiet" onClick={() => void save({ on: false })}>Stop reading my mail</Button>
    </div>
  );
}

/** ``first``: what stands there when you come. ``watch``: asks what the mailroom does now, for the map. ``open``: the letter or the campaign that a link asked for. ``listed``: the page shows what needs you already. */
export function MailDesk({ mail, act, extra, open = null, listed = false, first = "inbox", watch }: { mail: MailState; act: MailAct; first?: "inbox" | "flow"; watch?: () => Promise<Work | null>; extra?: ReactNode; open?: { id: string } | null; listed?: boolean }) {
  const [at, show] = useState<"inbox" | "outreach" | "interviews" | "flow">(open ? "inbox" : first), outreach = at === "outreach", interviews = at === "interviews" && !listed, flow = at === "flow" && !listed;
  const [campaign, setCampaign] = useState<string | null>(null);
  const [wanted, setWanted] = useState<{ id: string } | null>(null);
  const desk = useRef<HTMLDivElement>(null);
  const [writing, setWriting] = useState(false), [draft, setDraft] = useState<Draft>(empty), [sent, setSent] = useState("");
  const write = (to: Partial<Draft> = {}) => { // what you began stays, also when you look at something else meanwhile
    if ((to.mail ?? "") !== draft.mail) setDraft({ ...empty(), ...to });
    setSent("");
    setWriting(true);
    window.setTimeout(() => desk.current?.querySelector(".ml-write")?.scrollIntoView?.({ block: "center" }));
  };
  const [looking, setLooking] = useState(false);
  const [all, setAll] = useState(false);
  const [settings, setSettings] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const shown = all ? mail.mail : mail.mail.filter((m) => m.importance !== "low").slice(0, 8);
  useEffect(() => { if (open) setWanted(open); }, [open]);
  useEffect(() => {
    if (!wanted) return;
    const is_campaign = wanted.id.startsWith("K");
    show(is_campaign ? "outreach" : "inbox");
    if (is_campaign) { setCampaign(wanted.id); return; }
    const id = window.setTimeout(() => { // once the inbox stands there
      const card = [...(desk.current?.querySelectorAll<HTMLElement>("li[id]") ?? [])].find((x) => x.id === wanted.id);
      card?.scrollIntoView?.({ block: "center" });
      card?.focus({ preventScroll: true });
    });
    return () => window.clearTimeout(id);
  }, [wanted]);
  const look = async () => { setLooking(true); setError(null); try { await act("look"); } catch (e) { setError((e as Error).message); } window.setTimeout(() => setLooking(false), 1500); };
  const mine = mail.waiting.filter((l) => l.state !== "holding"), going = mail.waiting.filter((l) => l.state === "holding");
  if (!mail.can_read) return <Empty>Google is not connected yet. On your Mac, run <code>python -m app.main --connect-google</code> once; XENIO then reads your mail here.</Empty>;
  if (!mail.on) {
    return (
      <div className="ml-start">
        <MailQuestion size={28} aria-hidden="true" />
        <h2>Let XENIO look after your mail</h2>
        <p>It reads what comes in to {mail.account || "your mailbox"}, tells you what matters, and writes the answers. What needs you waits here for your yes.</p>
        <p className="meta">To understand an email, XENIO gives its text to its model at Nabh Cloud.</p>
        {error && <p className="error-text" role="alert">{error}</p>}
        <Button variant="primary" onClick={() => void act("settings", { on: true }).catch((e: Error) => setError(e.message))}>Start</Button>
        {extra}
      </div>
    );
  }
  const needs = (mail.campaigns ?? []).reduce((sum, c) => sum + (c.state === "done" ? 0 : c.numbers.needs), 0) + mine.filter((l) => l.prospect).length;
  const tabs = (
    <div className="segmented ml-tabs" role="tablist" aria-label="Mail">
      {!listed && <button type="button" role="tab" aria-selected={flow} className={flow ? "is-on" : ""} onClick={() => show("flow")}>Overview</button>}
      <button type="button" role="tab" aria-selected={!outreach && !interviews && !flow} className={outreach || interviews || flow ? "" : "is-on"} onClick={() => show("inbox")}>Inbox{(outreach || interviews || flow) && mine.length ? <b>{mine.length}</b> : null}</button>
      <button type="button" role="tab" aria-selected={outreach} className={outreach ? "is-on" : ""} onClick={() => show("outreach")}>Outreach{needs ? <b>{needs}</b> : null}</button>
      {!listed && <button type="button" role="tab" aria-selected={interviews} className={interviews ? "is-on" : ""} onClick={() => show("interviews")}>Interviews</button>}
    </div>
  );
  const go = (to: Place) => { // from the map to the thing itself
    show(to === "outreach" ? "outreach" : "inbox");
    if (to === "settings") setSettings(true);
    const id = { inbox: "ml-in", waiting: "ml-waiting", settings: "ml-settings", coming: "ml-coming", sent: "ml-done", outreach: "" }[to];
    if (id) window.setTimeout(() => (document.getElementById(id) ?? document.getElementById("ml-in"))?.scrollIntoView?.({ block: "start", behavior: "smooth" }));
  };
  if (flow) return <div className="ml">{tabs}{extra}<Flow mail={mail} go={go} watch={watch} /></div>;
  if (interviews) return <div className="ml">{tabs}<Interviews mail={mail} act={act} /></div>;
  if (outreach) return <div className="ml">{tabs}{extra}<Outreach mail={mail} act={act} open={campaign} onOpen={setCampaign} /></div>;
  const letters = (list: Letter[]) => <ul className="ml-letters">{list.map((l) => <LetterCard key={l.id} letter={l} mail={mail} act={act} lit={l.id === wanted?.id} />)}</ul>;
  const todo = listed ? [] : (mail.digest?.needs ?? []).filter((x) => x.do !== "letter" && !(x.kind === "allow" && extra)); // the letters stand right below
  const coming = mail.digest?.coming ?? [];
  const lost = wanted?.id.startsWith("L") && ![...mail.waiting, ...mail.done].some((l) => l.id === wanted.id);
  return (
    <div className="ml" ref={desk}>
      {tabs}
      <div className="ml-bar">
        <p>{mail.problem ? <Status tone="attention">{mail.problem}</Status> : <Status tone="ok">Watching {mail.account}</Status>}</p>
        <Button disabled={looking} onClick={() => void look()}><RefreshCw size={15} aria-hidden="true" className={looking ? "spin-when-motion" : undefined} /> Check now</Button>
        <Button variant="primary" onClick={() => write()}><PenLine size={15} aria-hidden="true" /> Write</Button>
      </div>
      {error && <p className="error-text" role="alert">{error}</p>}
      {extra}
      {writing && <Compose key={draft.mail} draft={draft} change={setDraft} mail={mail} act={act} onDone={(what) => { setWriting(false); if (what) { setSent(what); setDraft(empty()); } }} />}
      <p className="ml-none ml-sent" role="status">{sent}</p>
      {lost && <p className="ml-none" role="status">That letter does not wait any more.</p>}
      {todo.length > 0 && <Section title="Needs you" id="ml-needs"><Needs items={todo} account={mail.account} act={act} mac={Boolean(mail.server)} onOpen={(id) => setWanted({ id })} /></Section>}
      <Section title={mine.length ? `Waiting for your yes (${mine.length})` : "Waiting for your yes"} id="ml-waiting">
        {mine.length ? letters(mine)
          : <p className="ml-none"><CornerUpLeft size={16} aria-hidden="true" /> Nothing to answer. When an email needs one, the letter is here, ready to send.</p>}
      </Section>
      {going.length > 0 && <Section title="Going by itself" id="ml-going">{letters(going)}</Section>}
      {coming.length > 0 && <Section title="Coming up" id="ml-coming"><div className="nd"><ul>{coming.map((d) => <Day key={d.id} d={d} act={act} />)}</ul></div></Section>}
      <Section title="What came in" id="ml-in" action={mail.mail.length > shown.length || all ? <button type="button" className="link-button" onClick={() => setAll((a) => !a)}>{all ? "Show less" : `All ${mail.mail.length}`}</button> : undefined}>
        {shown.length ? <ul className="ml-ins">{shown.map((m) => <Came key={m.id} mail={m} account={mail.account} answer={m.address && !NOBODY.test(m.address) ? () => write({ mail: m.id, to: m.address, name: m.sender, subject: m.subject }) : undefined} />)}</ul> : <p className="ml-none">Nothing new since XENIO started looking.</p>}
      </Section>
      {mail.done.length > 0 && <Section title="Sent and dropped" id="ml-done"><ul className="ml-gones">{mail.done.map((l) => <Gone key={l.id} letter={l} lit={l.id === wanted?.id} />)}</ul></Section>}
      <Section title="Mail settings" id="ml-settings" fold={{ folded: !settings, onToggle: () => setSettings((o) => !o), summary: mail.settings.alone ? "Simple mail is answered by itself" : "Every answer asks you" }}><Settings mail={mail} act={act} /></Section>
    </div>
  );
}
