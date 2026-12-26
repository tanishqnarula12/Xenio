// Outreach: you say what you want and give a sheet or a list; XENIO finds where to write, writes each one its own letter, follows up, tells you who
// answered and has your reply ready. Nothing goes before you pressed Start, and the page says exactly what Start does. The same on the Mac, the phone
// and XENIO Cloud.
import { ArrowLeft, Check, ChevronDown, ExternalLink, FileSpreadsheet, FileText, Loader2, Pause, Play, Plus, Send, Sparkles, Trash2, X } from "lucide-react";
import { useEffect, useId, useRef, useState, type ChangeEvent, type FormEvent } from "react";
import { Button, Section, Status, Time, type Tone } from "../components/ui";
import { count, inGmail, iso, rupees, soon, upload } from "./bits";
import { AllowSheets, asGiven, Companies, hasCompanies, NOTHING, SampleSheet, Words, type Given } from "./Companies";
import { LetterCard } from "./LetterCard";
import { Day, Needs } from "./Needs";
import type { Campaign, CampaignDetail, CampaignNumbers, CampaignWishes, Followed, Letter, MailAct, MailSettings, MailState, Prospect, SentLetter, Upload } from "./types";
import { NOBODY, You } from "./You";

const WARM_UP = 10; // letters on the first day of a new sender (app/mail/outreach.py)
const JOB = /\b(intern\w*|jobs?|roles?|position|hiring|placement|full[- ]time|part[- ]time|vacanc\w*|apply|application|opening|trainee|fresher)\b/i;

const STATE: Record<Campaign["state"], [Tone, string]> = { draft: ["neutral", "Draft"], running: ["running", "Running"], paused: ["attention", "Paused"], done: ["ok", "Finished"] };
const STANCE: Record<string, string> = { yes: "Interested", no: "Said no", later: "Asks for later", question: "Has a question", other: "Answered", "": "Answered" };

const wait = (s: Pick<MailSettings, "hold_minutes">) => Math.max(10, s.hold_minutes); // HOLD_LEAST in app/mail/room.py

/** What Start does, in full: pressing it is your yes to all of this. */
export function promise(c: Campaign, s: Pick<MailSettings, "alone" | "hold_minutes">): string {
  const n = c.numbers;
  return `XENIO writes to ${n.looking ? "up to " : ""}${n.reach}, at most ${c.per_day} a day${c.weekdays ? " on working days" : ""} between ${c.from_time} and ${c.to_time}${c.per_day > WARM_UP ? ", and fewer on the first days" : ""}. `
    + (n.wait ? "At one company it writes to one person first, and to a colleague only if the first stays quiet. " : "")
    + (c.sheet ? `Companies that are added to “${c.sheet.name}” later get their letters the same way. ` : "")
    + (c.attach ? `${c.attach} goes with each first letter. ` : "")
    + (c.follow ? `Who stays quiet gets up to ${count(c.follow, "follow-up")}. ` : "There are no follow-ups. ")
    + (c.each_first ? "Every letter waits for your yes first. " : "These letters do not ask you again. ")
    + (c.alone && s.alone ? `When a company answers, XENIO replies by itself if it surely knows the answer, and you have ${wait(s)} minutes to stop it. Money, offers, promises and what it does not know wait for you.`
      : "When a company answers, the reply waits for your yes.");
}

function cost(c: Campaign): string {
  const more = c.state === "done" ? 0 : c.estimate;
  if (!c.spent && !more) return "";
  if (c.spent + more < 1) return "Costs less than ₹1 in all.";
  return `Cost so far ${rupees(c.spent)}${more > 0 ? `, about ${rupees(Math.max(1, more))} to come` : ""}.`;
}

function words(p: Prospect): [string, Tone | ""] {
  switch (p.state) {
    case "new": return ["Looking them up", "running"];
    case "found": return p.waits_for ? ["Only if needed", ""] : ["Letter comes next", ""];
    case "ready": return p.waits_for ? ["Only if needed", ""] : ["Letter ready", ""];
    case "asked": return ["Waits for your yes", "attention"];
    case "going": return ["Going out", "running"];
    case "sent": return [p.step > 1 ? `Followed up${p.step > 2 ? ` ${p.step - 1} times` : ""}` : "Written", ""];
    case "silent": return ["No answer", ""];
    case "answered": return [STANCE[p.stance] ?? "Answered", p.stance === "yes" || p.stance === "question" ? "ok" : ""];
    case "bounced": return ["Came back", "danger"];
    case "needs": return ["Needs you", "attention"];
    case "skipped": return ["Skipped", ""];
  }
}

/** Nothing more goes to these: they can be taken out of the list. */
const can_go = (p: Prospect) => p.state === "bounced" || p.state === "skipped";

const GROUPS = [
  { id: "needs", label: "Needs you", has: (p: Prospect, waits: boolean) => p.state === "needs" || p.state === "asked" || waits || (p.date?.state === "ask" && !p.date.over) },
  { id: "talks", label: "Calls and interviews", has: (p: Prospect) => Boolean(p.date && p.date.what !== "Due" && !p.date.over) },
  { id: "answered", label: "Answered", has: (p: Prospect) => p.state === "answered" },
  { id: "written", label: "Written to", has: (p: Prospect) => p.state === "sent" || p.state === "silent" || p.state === "going" },
  { id: "next", label: "Next", has: (p: Prospect) => p.state === "ready" || p.state === "found" || p.state === "new" },
  { id: "other", label: "Came back or skipped", has: can_go },
] as const;

function Bar({ n }: { n: CampaignNumbers }) {
  const part = (k: number) => `${n.all ? (100 * k) / n.all : 0}%`;
  const said = [`${n.written} of ${n.all} written to`, n.answered ? `${n.answered} answered` : "", n.interested ? `${n.interested} interested` : "", n.talks ? count(n.talks, "call or interview", "calls and interviews") : "", n.bounced ? `${n.bounced} came back` : ""].filter(Boolean);
  return (
    <span className="or-bar">
      <span className="or-bar__track" aria-hidden="true"><span style={{ width: part(n.written) }} /><span className="or-bar__said" style={{ width: part(n.answered) }} /></span>
      <span className="meta">{said.join(" · ")}</span>
    </span>
  );
}

/** The PDF of the first letter: your resume, another one only for this campaign, or none. */
function Attached({ resume, name, own, onOwn, send, onSend, onError }: {
  resume: string; name: string; own: boolean; onOwn: (pdf: Upload | null) => void; send: boolean; onSend: (yes: boolean) => void; onError: (words: string | null) => void;
}) {
  const picker = useRef<HTMLInputElement>(null);
  const pick = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    onError(null);
    try { onOwn(await upload(file, "pdf")); } catch (err) { onError((err as Error).message); }
  };
  return (
    <div className="or-form__row">
      {own ? <span><FileText size={15} aria-hidden="true" /> {name} <span className="meta">goes with the first letter</span></span>
        : resume ? <label className="choice"><input type="checkbox" checked={send} onChange={(e) => onSend(e.target.checked)} /> Send {resume} with the first letter</label>
          : <span className="meta">Your resume can go with the first letter: add it under About you.</span>}
      {own ? <Button variant="quiet" aria-label={`Do not send ${name}`} onClick={() => onOwn(null)}><X size={15} aria-hidden="true" /></Button>
        : <Button variant="quiet" onClick={() => picker.current?.click()}><Plus size={15} aria-hidden="true" /> {resume ? "Another PDF" : "Attach a PDF"}</Button>}
      <input ref={picker} type="file" hidden accept=".pdf,application/pdf" aria-label="A PDF" onChange={(e) => void pick(e)} />
    </div>
  );
}

/** What a campaign is made of: used to begin one and to change it. */
function Wishes({ given, mail, act, onSubmit, submit, list, onCancel }: {
  given: CampaignWishes; mail: MailState; act: MailAct; submit: string; list: boolean; onCancel: () => void; onSubmit: (wishes: Record<string, unknown>) => Promise<unknown>;
}) {
  const id = useId(), me = mail.me ?? NOBODY, alone = mail.settings.alone;
  const [w, setW] = useState(given);
  const [who, setWho] = useState<Given>(NOTHING);
  const [own, setOwn] = useState<Upload | null | undefined>(undefined); // undefined: as it was
  const [send, setSend] = useState<boolean | null>(null); // null: XENIO's guess
  const [more, setMore] = useState(!list);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const set = <K extends keyof CampaignWishes>(key: K, value: CampaignWishes[K]) => setW((x) => ({ ...x, [key]: value }));
  const has_own = own === undefined ? w.attach_is === "own" : own !== null;
  const resume = send ?? (list ? JOB.test(w.goal) : w.attach_is === "me");
  const known = Boolean(me.about || w.about.trim());
  const missing = list ? [!w.goal.trim() && "what you want", !hasCompanies(who) && "who to write to", !known && "something about you"].filter((x) => typeof x === "string") : w.goal.trim() ? [] : ["what you want"];
  const go = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    const { attach: _attach, attach_is: _is, sheet: _sheet, ...wishes } = w as CampaignWishes & Pick<Campaign, "sheet">;
    const pdf = own ? { attach: own } : has_own ? {} : { resume: Boolean(me.resume) && resume };
    try { await onSubmit({ ...wishes, ...(list ? asGiven(who) : {}), ...pdf }); } catch (err) { setError((err as Error).message); setBusy(false); }
  };
  return (
    <form className="ml-write or-form" aria-label={list ? "New campaign" : "Change the campaign"} onSubmit={(e) => void go(e)}>
      <label><span>What do you want from them?</span>
        <textarea rows={2} maxLength={1500} value={w.goal} onChange={(e) => set("goal", e.target.value)} placeholder="A summer internship as a backend developer, May to July" autoFocus={list && known} /></label>
      {list && <Companies act={act} mail={mail} given={who} onGiven={setWho} />}
      <Attached resume={me.resume} name={own?.name ?? w.attach} own={has_own} onOwn={setOwn} send={resume} onSend={setSend} onError={setError} />
      <button type="button" className="or-more" aria-expanded={more} onClick={() => setMore((m) => !m)}><ChevronDown size={15} aria-hidden="true" /> How it goes out
        {!more && <span className="meta">{w.per_day} a day, {w.follow ? count(w.follow, "follow-up") : "no follow-ups"}, {w.each_first ? "each asks you first" : "you say yes once"}{w.alone && alone ? ", answers by itself" : ""}</span>}</button>
      {more && (
        <div className="or-form__more">
          <div className="or-form__pair">
            <label><span>Letters a day, at most</span><select value={w.per_day} onChange={(e) => set("per_day", Number(e.target.value))}>{[...new Set([5, 10, 15, 20, 30, w.per_day])].sort((a, b) => a - b).map((n) => <option key={n}>{n}</option>)}</select></label>
            <label><span>Follow-ups</span><select value={w.follow} onChange={(e) => set("follow", Number(e.target.value))}><option value={0}>None</option><option value={1}>One, after 4 days</option><option value={2}>Two, after 4 and 6 days</option><option value={3}>Three, after 4, 6 and 8 days</option></select></label>
            <label><span>From</span><input type="time" value={w.from_time} onChange={(e) => e.target.value && set("from_time", e.target.value)} /></label>
            <label><span>Until</span><input type="time" value={w.to_time} onChange={(e) => e.target.value && set("to_time", e.target.value)} /></label>
          </div>
          <label className="choice"><input type="checkbox" checked={w.weekdays} onChange={(e) => set("weekdays", e.target.checked)} /> Only on working days, not on weekends and public holidays</label>
          <label className="choice"><input type="checkbox" checked={w.each_first} onChange={(e) => set("each_first", e.target.checked)} /> Ask me before every single letter</label>
          <label className="choice"><input type="checkbox" checked={w.alone && alone} disabled={!alone} aria-describedby={`${id}-alone`} onChange={(e) => set("alone", e.target.checked)} /> Answer companies by itself when it surely knows the answer</label>
          <p className="meta or-form__hint" id={`${id}-alone`}>{alone ? `From your facts, your resume and your free calendar, with ${wait(mail.settings)} minutes to stop each one. Money, offers, promises and what it does not know always wait for you.` : "Answering by itself is off in Mail settings, for all your mail."}</p>
          <label><span>Anything about the text?</span><input value={w.how} maxLength={800} onChange={(e) => set("how", e.target.value)} placeholder="Short, and mention my open-source work" /></label>
          <label><span>More about you, only for this campaign</span><textarea rows={2} maxLength={4000} value={w.about} onChange={(e) => set("about", e.target.value)} placeholder="I can start on 5 May and work from anywhere" /></label>
          <label><span>Name of the campaign</span><input value={w.name} maxLength={80} onChange={(e) => set("name", e.target.value)} placeholder="Internships" /></label>
        </div>
      )}
      {error && <p className="error-text" role="alert">{error}</p>}
      <div className="ml-letter__do"><Button variant="quiet" onClick={onCancel}>Cancel</Button>
        <Button type="submit" variant="primary" disabled={busy || missing.length > 0} aria-describedby={`${id}-go`}>
          {busy ? <Loader2 size={15} className="spin-when-motion" aria-hidden="true" /> : list ? <Sparkles size={15} aria-hidden="true" /> : <Check size={15} aria-hidden="true" />} {submit}</Button></div>
      <p className="meta or-form__still" id={`${id}-go`}>{missing.length ? `Still needed: ${missing.join(", ")}.` : list ? "Nothing is sent yet. You read the first letters, then you press Start." : ""}</p>
    </form>
  );
}

/** ``tell``: where what went wrong is said, when that is not at the top of the list. */
type Do = (op: Parameters<MailAct>[0], extra?: Record<string, unknown>, tell?: (why: string) => void) => Promise<MailState | null>;

/** Who it is for and which role, when the letter should know something else. */
function Details({ p, busy, save }: { p: Prospect; busy: boolean; save: (change: Record<string, string>) => Promise<void> }) {
  const [w, setW] = useState({ person: p.person, role: p.role, note: p.note });
  const field = (key: keyof typeof w, label: string, example: string) => <label><span className="meta">{label}</span><input value={w[key]} maxLength={key === "note" ? 600 : 80} placeholder={example} onChange={(e) => setW((x) => ({ ...x, [key]: e.target.value }))} /></label>;
  return (
    <form className="or-one__know" aria-label={`What the letter to ${p.company} should know`} onSubmit={(e) => { e.preventDefault(); void save(w); }}>
      {field("person", "Who it is for", "Priya Sharma")}{field("role", "Role", "Backend intern")}{field("note", "Anything else", "We met at the college fest")}
      <Button type="submit" disabled={busy || (w.person === p.person && w.role === p.role && w.note === p.note)}>{p.body ? "Write it again" : "Keep it"}</Button>
    </form>
  );
}

/** One person at one company: the letter while it can still be changed, what came back with your reply ready, and what went out. */
function Person({ p, letter, mail, run, open: first, act, onDelete, onSent }: { p: Prospect; letter: Letter | undefined; mail: MailState; run: Do; open: boolean; act: MailAct; onDelete: ((p: Prospect) => void) | null; onSent: (id: string) => void }) {
  const [open, setOpen] = useState(first);
  const [subject, setSubject] = useState(p.subject), [body, setBody] = useState(p.body), [address, setAddress] = useState("");
  const [sent, setSent] = useState<SentLetter[] | null>(null);
  const [telling, setTelling] = useState(false);
  const [past, setPast] = useState(false); // what you wrote, under a reply that waits
  const [busy, setBusy] = useState(false), [sending, setSending] = useState(false), [gone, setGone] = useState(false), [wrong, setWrong] = useState("");
  const [was, setWas] = useState({ subject: p.subject, body: p.body });
  // only when XENIO wrote it anew, and not in an effect: that ran once more just after the letter opened, and could take away the first words you typed
  if (was.subject !== p.subject || was.body !== p.body) { setWas({ subject: p.subject, body: p.body }); setSubject(p.subject); setBody(p.body); }
  useEffect(() => { if (first) setOpen(true); }, [first]);
  useEffect(() => {
    if (!open || !p.step) return;
    let on = true;
    act("prospect_letters", { id: p.id }).then((s) => { if (on) setSent((s.letters ?? []).filter((l) => l.state === "sent")); }, () => undefined);
    return () => { on = false; };
  }, [open, p.id, p.step, p.state, act]);
  const go = async (extra: Record<string, unknown>) => { setBusy(true); setWrong(""); await run("prospect", { id: p.id, ...extra }, setWrong); setBusy(false); };
  const send = async () => {
    setBusy(true); setSending(true); setWrong(""); setGone(false);
    const went = await run("prospect_send", { id: p.id, ...(body !== p.body ? { body } : {}), ...(subject !== p.subject && p.state !== "sent" ? { subject } : {}) }, setWrong);
    setBusy(false); setSending(false);
    if (went) { setGone(true); onSent(p.id); }
  };
  const [said, tone] = words(p);
  const reply = letter?.from ? letter : undefined, by_itself = letter?.state === "holding" && letter.send_at ? letter.send_at : null;
  const date = p.date ?? null, ahead = date && !date.over ? date : null;
  const todo = p.thread ? (mail.digest?.needs ?? []).filter((x) => x.do === "seen" && x.thread === p.thread) : [];
  const at = p.state === "answered" ? p.answered : p.state === "sent" || p.state === "silent" || p.state === "bounced" ? p.sent : null;
  const text = Boolean(p.body) && (p.state === "ready" || p.state === "needs" || p.state === "sent");
  const changed = subject !== p.subject || body !== p.body;
  const can_stop = ["new", "found", "ready", "needs", "asked", "sent"].includes(p.state);
  const early = p.state === "new" || p.state === "found" || p.state === "ready" || p.state === "needs";
  const day = p.next_at ? new Date(p.next_at * 1000).toLocaleDateString([], { weekday: "long", day: "numeric", month: "short" }) : "";
  return (
    <li className={`or-one ${open ? "is-open" : ""}`}>
      <button type="button" className="or-one__row" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        <span className="or-one__who"><strong>{p.company}</strong><span className="meta">{(can_go(p) && p.why.charAt(0).toUpperCase() + p.why.slice(1)) || [p.person, p.role].filter(Boolean).join(", ") || p.address || p.site || p.why}</span></span>
        <span className={`or-one__state ${tone ? `or-one__state--${tone}` : ""}`}>{said}{by_itself ? <span>Answers {soon(by_itself)}</span> : reply ? <span className="or-one__state--attention">Reply ready</span> : ahead ? <span>{ahead.what} {ahead.when}</span> : at ? <Time iso={iso(at)} /> : null}</span>
        <ChevronDown size={15} aria-hidden="true" className="ml-gone__open" />
      </button>
      {onDelete && can_go(p) && <button type="button" className="or-one__delete" aria-label={`Delete ${p.company}`} title="Delete" onClick={() => onDelete(p)}><Trash2 size={16} aria-hidden="true" /></button>}
      {open && (
        <div className="or-one__more">
          {(p.address || p.title) && <p className="meta">{[p.title, p.address].filter(Boolean).join(" · ")}</p>}
          {p.former && <p className="meta">Your list said {p.former}. XENIO uses this one instead: it is on their website.</p>}
          {p.proof === "none" && early && <p className="meta">Their website does not show this address, so XENIO writes to them last.</p>}
          {p.answer && <p className="or-one__answer">{p.answer}</p>}
          {p.why && p.state !== "sent" && <p>{p.why.charAt(0).toUpperCase() + p.why.slice(1)}.</p>}
          {todo.length > 0 && <Needs items={todo.map((x) => ({ ...x, letter: "" }))} account={mail.account} act={act} onOpen={() => undefined} />}
          {date && <div className="nd"><ul><Day d={date} act={act} /></ul></div>}
          {p.waits_for && early && <p>XENIO writes to {p.waits_for} first, and to this one only if {p.waits_for} stays quiet.</p>}
          {letter && <ul className="ml-letters"><LetterCard letter={letter} mail={mail} act={act} bare /></ul>}
          {(p.state === "needs" || p.state === "bounced") && (
            <form className="or-one__fix" onSubmit={(e) => { e.preventDefault(); void go({ address }); }}>
              <input aria-label={`Where to write to ${p.company}`} inputMode="email" autoCapitalize="none" autoCorrect="off" placeholder={p.address || "their email address"} value={address} onChange={(e) => setAddress(e.target.value)} />
              <Button type="submit" disabled={busy || !address.trim()}>Use this one</Button>
              {p.state === "needs" && p.address && !p.why.includes("asked not") && !p.body && <Button disabled={busy} onClick={() => void go({ anyway: true })}>Write there anyway</Button>}
            </form>
          )}
          {text && (
            <div className="ml-letter__paper">
              {p.state === "sent" ? <p className="meta">The next follow-up{day ? `, ${day} at the earliest` : ""}</p>
                : <input className="ml-letter__subject" aria-label={`Subject for ${p.company}`} value={subject} maxLength={120} onChange={(e) => setSubject(e.target.value)} />}
              <textarea aria-label={`Letter to ${p.company}`} rows={5} maxLength={6000} value={body} onChange={(e) => setBody(e.target.value)} />
            </div>
          )}
          {!text && p.state === "sent" && day && <p className="meta">If they stay quiet, a follow-up goes {day} at the earliest.</p>}
          {telling && early && <Details p={p} busy={busy} save={async (change) => { await go(change); setTelling(false); }} />}
          {letter && !past && sent && sent.length > 0 && <button type="button" className="link-button" onClick={() => setPast(true)}>Show what went out before</button>}
          {(!letter || past) && sent && sent.length > 0 && <ol className="or-one__sent">{sent.map((l) => <li key={l.id}><p className="meta">{l.origin === "auto" ? "XENIO answered by itself" : "You wrote"} <Time iso={iso(l.sent)} /></p><p className="ml-gone__body">{l.body}</p></li>)}</ol>}
          {gone && !text && <p className="or-one__went" role="status"><Check size={16} aria-hidden="true" /> Sent to {p.address}.</p>}
          {wrong && <p className="error-text" role="alert"><Words>{`${wrong.charAt(0).toUpperCase()}${wrong.slice(1)}.`}</Words></p>}
          <div className="or-one__do">
            {text && p.address && <Button variant="primary" className="or-one__send" disabled={busy || !body.trim() || !mail.can_send} title={mail.can_send ? "It goes at once, also outside the campaign's hours" : "Allow sending first"} aria-label={`Send now to ${p.company}`} onClick={() => void send()}>
              {sending ? <Loader2 size={15} className="spin-when-motion" aria-hidden="true" /> : <Send size={15} aria-hidden="true" />} Send now</Button>}
            {text && changed && <Button disabled={busy || !body.trim()} onClick={() => void go(p.state === "sent" ? { body } : { subject, body })}>Keep my words</Button>}
            {p.waits_for && early && p.address && <Button disabled={busy} onClick={() => void go({ anyway: true })}>Write to them now too</Button>}
            {early && !telling && <Button variant="quiet" onClick={() => setTelling(true)}>Change name or role</Button>}
            {p.thread && mail.account && <a className="btn btn--quiet" href={inGmail(mail.account, p.thread)} target="_blank" rel="noreferrer">Open in Gmail <ExternalLink size={14} aria-hidden="true" /></a>}
            {p.state === "skipped" ? <Button disabled={busy} onClick={() => void go({ back: true })}>Put it back</Button>
              : can_stop && <Button variant="quiet" className="or-one__skip" disabled={busy} onClick={() => void go({ skip: true })}>{p.step ? "No more follow-ups" : "Skip this one"}</Button>}
          </div>
        </div>
      )}
    </li>
  );
}

/** The Google Sheet that it follows: when XENIO looked last, what was new, and what is wrong with it. */
function Follows({ x, busy, run, act, mail }: { x: Followed; busy: string | null; run: Do; act: MailAct; mail: MailState }) {
  const [asked, setAsked] = useState(false);
  return (
    <div className={`or-follows ${x.problem ? "is-stuck" : ""}`}>
      <FileSpreadsheet size={18} aria-hidden="true" />
      <div>
        <p><a href={x.url} target="_blank" rel="noreferrer">{x.name}</a>{!x.problem && <span className="meta">XENIO looks into it every 10 minutes, last <Time iso={iso(x.read)} />.{x.added_at ? <> {count(x.added, "new company", "new companies")} came in <Time iso={iso(x.added_at)} />.</> : ""}</span>}</p>
        {x.problem && <p><Words>{`${x.problem.charAt(0).toUpperCase()}${x.problem.slice(1)}.`}</Words></p>}
        {x.locked && !mail.can_sheets && <AllowSheets act={act} mail={mail} />}
        {asked && <div className="or-follows__do"><span>No new companies are taken from it any more. Those already here stay.</span><Button disabled={busy !== null} onClick={() => void run("campaign_sheet", { off: true })}>Stop following it</Button><Button variant="quiet" onClick={() => setAsked(false)}>Go on</Button></div>}
      </div>
      {!asked && <div className="or-follows__do"><Button disabled={busy !== null} onClick={() => void run("campaign_sheet")}>{busy === "campaign_sheet" ? <Loader2 size={15} className="spin-when-motion" aria-hidden="true" /> : null} Look now</Button>
        <Button variant="quiet" aria-label={`Stop following ${x.name}`} onClick={() => setAsked(true)}><X size={15} aria-hidden="true" /></Button></div>}
    </div>
  );
}

function CampaignPage({ c, mail, act, back }: { c: Campaign; mail: MailState; act: MailAct; back: () => void }) {
  const [detail, setDetail] = useState<CampaignDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [near, setNear] = useState(false); // about one of the companies: said at the list, where you pressed
  const [busy, setBusy] = useState<string | null>(null);
  const [group, setGroup] = useState<string | null>(null);
  const [how, setHow] = useState(c.how);
  const [adding, setAdding] = useState<Given | null>(null);
  const [changing, setChanging] = useState(false);
  const [ending, setEnding] = useState(false);
  const [tried, setTried] = useState(false);
  const [signed, setSigned] = useState("");
  const [clearing, setClearing] = useState(false);
  const [deleted, setDeleted] = useState<Prospect[]>([]);
  const [just, setJust] = useState<string[]>([]); // sent by you a moment ago: they stay where you pressed, also when they belong to another list now
  useEffect(() => { setHow(c.how); }, [c.how]);
  useEffect(() => {
    let on = true;
    act("campaign", { id: c.id }).then((s) => { if (on && s.campaign) setDetail(s.campaign); }, (e: Error) => { if (on) setError(e.message); });
    return () => { on = false; };
  }, [c.id, mail.version, act]);
  const run: Do = async (op, extra, tell) => {
    setBusy(op);
    setNear(op.startsWith("prospect"));
    setError(null);
    try {
      const next = await act(op, { id: c.id, ...extra });
      if (next.campaign) setDetail(next.campaign);
      return next;
    } catch (e) { (tell ?? setError)((e as Error).message); return null; } finally { setBusy(null); }
  };
  const sign = async () => {
    setBusy("settings");
    setError(null);
    try { await act("settings", { name: signed.trim() }); } catch (e) { setError((e as Error).message); } finally { setBusy(null); }
  };
  const remove = async (who: Prospect[]) => {
    setClearing(false);
    if (await run("prospect_delete", { ids: who.map((p) => p.id) })) setDeleted(who);
  };
  const undo = async () => { if (await run("prospect_delete", { ids: deleted.map((p) => p.id), back: true })) setDeleted([]); };
  const n = c.numbers, people = detail?.people ?? [], draft = c.state === "draft";
  const letters = new Map(mail.waiting.filter((l) => l.prospect).map((l) => [l.prospect, l]));
  const asked = new Set((mail.digest?.needs ?? []).filter((x) => x.do === "seen").map((x) => x.thread));
  const waits = (p: Prospect) => (letters.has(p.id) && letters.get(p.id)!.state !== "holding") || (p.thread !== "" && asked.has(p.thread));
  const groups = GROUPS.map((g) => ({ ...g, people: people.filter((p) => g.has(p, waits(p))) })).filter((g) => g.people.length);
  const usual = groups.find((g) => (draft ? g.id === "next" : g.id === "needs" || g.id === "answered")) ?? groups[0];
  const shown = groups.find((g) => g.id === group) ?? (group === "all" ? null : usual);
  const list = shown ? people.filter((p) => shown.people.includes(p) || just.includes(p.id)) : people;
  const at_once = new Set((draft ? people.filter((p) => p.state === "ready" && !p.waits_for) : people.filter(waits)).slice(0, 3).map((p) => p.id));
  const [tone, label] = STATE[c.state];
  const costs = cost(c);
  return (
    <div className="or-page">
      <button type="button" className="or-back" onClick={back}><ArrowLeft size={15} aria-hidden="true" /> All campaigns</button>
      <header className="or-head">
        <div><h2>{c.name}</h2><Status tone={tone}>{label}</Status></div>
        {c.state === "running" && <Button disabled={busy !== null} onClick={() => void run("campaign_pause")}><Pause size={15} aria-hidden="true" /> Pause</Button>}
        {c.state === "paused" && <Button variant="primary" disabled={busy !== null} onClick={() => void run("campaign_start")}><Play size={15} aria-hidden="true" /> Continue</Button>}
      </header>
      <p className="or-outlook" aria-live="polite">{draft && n.looking > 0 && <Loader2 size={15} className="spin-when-motion" aria-hidden="true" />} {c.outlook}</p>
      {!draft && <Bar n={n} />}
      {c.today && <p className="or-today"><strong>Today</strong> {c.today}</p>}
      {error && !near && <p className="error-text" role="alert"><Words>{error}</Words></p>}
      {c.sheet && <Follows x={c.sheet} busy={busy} run={run} act={act} mail={mail} />}
      {draft && !mail.settings.name && (
        <div className="or-start">
          <form className="ml-how" onSubmit={(e) => { e.preventDefault(); void sign(); }}>
            <input aria-label="Your name, for under the letters" placeholder="Your full name" autoComplete="name" value={signed} maxLength={60} onChange={(e) => setSigned(e.target.value)} />
            <Button type="submit" variant="primary" disabled={busy !== null || !signed.trim()}>{busy === "settings" ? <Loader2 size={15} className="spin-when-motion" aria-hidden="true" /> : null} Sign with this name</Button>
          </form>
          <p>XENIO needs the name that goes under your letters. The first ones are written again with it, then you can start.</p>
        </div>
      )}
      {draft && n.ready > 0 && mail.settings.name && (
        <div className="or-start">
          <form className="ml-how" onSubmit={(e) => { e.preventDefault(); void run("campaign_again", { how }); }}>
            <input aria-label="How should the letters change?" placeholder="Change all of them: shorter, mention my open-source work" value={how} maxLength={800} onChange={(e) => setHow(e.target.value)} />
            <Button type="submit" disabled={busy !== null || (!how.trim() && how === c.how)}>{busy === "campaign_again" ? <Loader2 size={15} className="spin-when-motion" aria-hidden="true" /> : null} Write them again</Button>
          </form>
          <p>{promise(c, mail.settings)}</p>
          <div className="or-start__go"><Button variant="primary" disabled={busy !== null} onClick={() => void run("campaign_start")}>{busy === "campaign_start" ? <Loader2 size={15} className="spin-when-motion" aria-hidden="true" /> : <Send size={15} aria-hidden="true" />} Start</Button>
            <Button disabled={busy !== null || !mail.can_send} title={mail.can_send ? undefined : "Allow sending first"} onClick={() => { setTried(false); void run("campaign_try").then((ok) => setTried(Boolean(ok))); }}>{busy === "campaign_try" ? <Loader2 size={15} className="spin-when-motion" aria-hidden="true" /> : null} Send one to me first</Button>
            <span className="meta" role="status">{tried ? `Sent to ${mail.account}. Look at it in your inbox, then come back.` : costs}</span></div>
        </div>
      )}
      <Section title="Companies" id="or-people" action={c.state !== "done" || people.length ? <button type="button" className="link-button" onClick={() => setAdding((a) => (a ? null : NOTHING))}>Add more</button> : undefined}>
        {adding && (
          <form className="ml-write or-form" aria-label="More companies" onSubmit={(e) => { e.preventDefault(); void run("campaign_add", asGiven(adding)).then((ok) => { if (ok) setAdding(null); }); }}>
            <Companies act={act} mail={mail} given={adding} onGiven={setAdding} />
            {c.state !== "draft" && <p className="meta">They get their letters like the others, without asking you again{c.each_first ? " before they are in your queue" : ""}.</p>}
            <div className="ml-letter__do"><Button variant="quiet" onClick={() => setAdding(null)}>Cancel</Button><Button type="submit" variant="primary" disabled={busy !== null || !hasCompanies(adding)}>Add them</Button></div>
          </form>
        )}
        {people.length > 0 && groups.length > 1 && (
          <div className="chips or-chips" role="group" aria-label="Which companies">
            {groups.map((g) => <button key={g.id} type="button" className={`chip ${shown?.id === g.id ? "chip--on" : ""}`} aria-pressed={shown?.id === g.id} onClick={() => { setGroup(g.id); setClearing(false); setJust([]); }}>{g.label} {g.people.length}</button>)}
            <button type="button" className={`chip ${shown ? "" : "chip--on"}`} aria-pressed={!shown} onClick={() => setGroup("all")}>All {people.length}</button>
          </div>
        )}
        {error && near && <p className="error-text" role="alert"><Words>{error}</Words></p>}
        <p className="or-gone" role="status">{deleted.length > 0 && <>{deleted.length === 1 ? `${deleted[0]!.company} is deleted.` : `${deleted.length} companies are deleted.`} <button type="button" className="link-button" disabled={busy !== null} onClick={() => void undo()}>Undo</button></>}</p>
        {shown?.id === "other" && list.length > 1 && (clearing ? (
          <div className="or-clear"><p>Delete all {list.length} from this list? Your sheet stays as it is, and XENIO does not take them from it again.</p>
            <Button variant="danger" disabled={busy !== null} onClick={() => void remove(list)}>Delete {list.length}</Button><Button variant="quiet" onClick={() => setClearing(false)}>Keep them</Button></div>
        ) : <div className="or-clear"><Button variant="quiet" disabled={busy !== null} onClick={() => setClearing(true)}><Trash2 size={15} aria-hidden="true" /> Delete all {list.length}</Button></div>)}
        {!detail ? !error && <p className="ml-none"><Loader2 size={16} className="spin-when-motion" aria-hidden="true" /> One moment</p>
          : <ul className="or-people">{list.map((p) => <Person key={p.id} p={p} letter={letters.get(p.id)} mail={mail} run={run} act={act} open={at_once.has(p.id)} onDelete={busy === null ? (x) => void remove([x]) : null} onSent={(id) => { setJust((all) => [...all, id]); setGroup(shown?.id ?? "all"); }} />)}</ul>}
      </Section>
      {changing ? <Wishes given={c} mail={mail} act={act} list={false} submit="Keep it" onCancel={() => setChanging(false)} onSubmit={async (w) => { const next = await act("campaign_change", { id: c.id, ...w }); if (next.campaign) setDetail(next.campaign); setChanging(false); }} />
        : ending ? (
          <div className="pa-step"><p>{draft ? "The draft and what XENIO found out are deleted. Nothing was sent." : "No more letters or follow-ups go out. Answers that still come are told to you as before."}</p>
            <div className="button-row"><Button variant="danger" disabled={busy !== null} onClick={() => void run(draft ? "campaign_delete" : "campaign_end").then((ok) => { if (ok) { setEnding(false); if (draft) back(); } })}>{draft ? "Delete the draft" : "End it"}</Button>
              <Button variant="quiet" onClick={() => setEnding(false)}>Keep it</Button></div></div>
        ) : (
          <div className="button-row"><Button onClick={() => setChanging(true)}>Change what it says and when</Button>
            {c.state !== "done" && <Button variant="quiet" onClick={() => setEnding(true)}>{draft ? "Delete" : "End the campaign"}</Button>}</div>
      )}
      {!draft && costs && <p className="meta">{costs}</p>}
    </div>
  );
}

const NEW: CampaignWishes = { name: "", goal: "", about: "", how: "", per_day: 15, follow: 2, weekdays: true, from_time: "09:30", to_time: "17:30", each_first: false, attach: "", attach_is: "", alone: true };

/** ``open``: the campaign that is shown, null for the list. */
export function Outreach({ mail, act, open, onOpen }: { mail: MailState; act: MailAct; open: string | null; onOpen: (id: string | null) => void }) {
  const [making, setMaking] = useState(false);
  const all = mail.campaigns ?? [];
  const campaign = all.find((c) => c.id === open);
  if (campaign) return <CampaignPage key={campaign.id} c={campaign} mail={mail} act={act} back={() => onOpen(null)} />;
  if (making) {
    return (
      <div className="or-page">
        <button type="button" className="or-back" onClick={() => setMaking(false)}><ArrowLeft size={15} aria-hidden="true" /> All campaigns</button>
        <header className="or-head"><h2>New campaign</h2></header>
        <You mail={mail} act={act} first />
        <Wishes given={NEW} mail={mail} act={act} list submit="Write the first letters" onCancel={() => setMaking(false)}
          onSubmit={async (w) => { const next = await act("campaign_new", w); setMaking(false); onOpen(next.campaign?.id ?? null); }} />
      </div>
    );
  }
  if (!all.length) {
    return (
      <div className="ml-start">
        <Send size={28} aria-hidden="true" />
        <h2>Let XENIO write to companies for you</h2>
        <p>Upload your sheet of companies and say what you want. XENIO writes each one its own letter, for the role and the company, follows up with the quiet ones, tells you who answered and has your reply ready.</p>
        <p className="meta">Nothing goes out before you have read the first letters and pressed Start. XENIO looks the companies up on the open web and writes with its model at Nabh Cloud.</p>
        <div className="button-row"><Button variant="primary" onClick={() => setMaking(true)}><Plus size={15} aria-hidden="true" /> New campaign</Button><SampleSheet act={act} mac={Boolean(mail.server)} /></div>
      </div>
    );
  }
  return (
    <div className="or-all">
      <div className="ml-bar"><p>{[mail.digest?.did, mail.digest?.next].filter(Boolean).join(" ")}</p><Button variant="primary" onClick={() => setMaking(true)}><Plus size={15} aria-hidden="true" /> New campaign</Button></div>
      <You mail={mail} act={act} />
      <ul className="or-list">{all.map((c) => (
        <li key={c.id}><button type="button" className="or-card" onClick={() => onOpen(c.id)}>
          <span className="or-card__top"><strong>{c.name}</strong><Status tone={STATE[c.state][0]}>{STATE[c.state][1]}</Status></span>
          <span className="or-card__say">{c.outlook}</span>
          {(c.state === "running" || c.state === "paused") && <Bar n={c.numbers} />}
        </button></li>
      ))}</ul>
      {mail.digest?.works && (
        <section className="or-works" aria-labelledby="or-works">
          <h3 id="or-works">What works</h3>
          <p>{mail.digest.works}</p>
          <p className="meta">XENIO counts which letters are answered and writes more of those. Every Sunday you get the week in a few lines.</p>
        </section>
      )}
      <p className="meta or-ask">Ask XENIO any time, typed or spoken: “Who replied?”, “When is my interview?”, “How many mails did you send today?”, “What works best in my outreach?”, “What needs my attention?”</p>
    </div>
  );
}
