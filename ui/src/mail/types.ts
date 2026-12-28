/** The mailroom (app/mail/room.py) as the pages see it, on the Mac, the phone and XENIO Cloud alike. Times are seconds since 1970. */
export type LetterState = "waiting" | "holding" | "failed" | "unsure" | "sending" | "sent" | "declined";
export type Importance = "urgent" | "important" | "normal" | "low" | "";

export interface Letter {
  id: string; kind: "reply" | "new" | "nudge" | "cold" | "follow" | "try"; company?: string; state: LetterState; to_address: string; subject: string; body: string; origin: string; why: string; send_at: number | null;
  made: number; changed: number; sent: number | null; error: string; from: { sender: string; summary: string; importance: Importance; at: number } | null; steps: { at: number; what: string }[];
  /** The PDF that goes with it, who of your outreach it is for, and its conversation in Gmail; "" when there is none. */
  attach: string; prospect: string; thread: string;
}
export interface InMail { id: string; thread: string; sender: string; address: string; subject: string; at: number; importance: Importance; summary: string; deadline: string; did: string; remind: number | null; /** ordinary, and something you would be glad to hear */ good?: number }
export interface MailRule { id?: string; when: string; do: "reply" | "tell" | "ignore"; text: string }
export interface MailSettings { on: boolean; alone: boolean; hold_minutes: number; name: string; instructions: string; rules: MailRule[]; quiet_from: string; quiet_to: string; tz: string; /** rupees a month, for the model */ budget: number; /** calls and interviews go into your calendar */ calendar: boolean }
export interface CloudServer { linked: boolean; address: string; busy: boolean; step: string; link: string; error: string; problem: string; phone_on: boolean; update: boolean; heard: number | null }
export interface MailState {
  version: string; on: boolean; account: string; can_read: boolean; can_send: boolean; /** XENIO may look at your Google Sheets */ can_sheets?: boolean; problem: string; looked: number | null; now: number; settings: MailSettings;
  waiting: Letter[]; done: Letter[]; mail: InMail[]; where?: "mac" | "cloud"; cloud?: { address: string; heard: number | null; since: number } | null; allowing?: boolean;
  /** Only the Mac's own window has it. */
  server?: CloudServer;
  campaigns?: Campaign[]; digest?: Digest; me?: Me; /** rupees, this month */ spent?: number;
  /** your interviews, in short; one whole comes with the op "prep" */
  preps?: Interview[]; prep?: Prep;
  /** what it does at this moment; missing from an older server */
  work?: Work | null;
  made?: string; campaign?: CampaignDetail; letters?: SentLetter[]; sheet?: Sheet; me_read?: MeRead; saved?: string;
}

/** A step of the mailroom (app/mail/work.py): one that goes on, since ``at``, or one that ended then. */
export interface Doing { n: number; step: "gmail" | "read" | "write" | "dates" | "tell" | "sent" | "sheet" | "find"; who: string; way: "" | "alone" | "yes"; at: number }
export interface Work { now: Doing[]; ended: Doing[] }

/** What matters in your mail right now (app/mail/digest.py): one list for the brief, the pages and "what needs my attention?". */
export type NeedKind = "google" | "allow" | "paused" | "clash" | "date" | "todo" | "letter" | "failed" | "due" | "mail" | "ask" | "start" | "asked" | "missing" | "sheet";
export interface Need {
  rank: number; kind: string; title: string; text: string; id: string; /** what one press does about it, or what it opens */ do: "" | "letter" | "campaign" | "allow" | "seen" | "date_in";
  /** the answer that goes with it, its conversation in Gmail, its entry in your calendar; "" when there is none */
  letter: string; thread: string; link?: string;
  /** Only on Today, whose list is of the whole day (app/daily_brief.py). */
  href?: string; action?: string;
}
export interface DayCount { sent: number; first: number; follow: number; alone: number; yours: number; answered: number; interested: number; read: number; important: number }
export interface Matter { id: string; thread: string; sender: string; summary: string; importance: Importance; deadline: string; at: number }
export interface Digest { needs: Need[]; n: number; say: string; did: string; next: string; matters: Matter[]; coming: Agreed[]; today: DayCount; yesterday: DayCount; /** which letters are answered, counted (app/mail/learn.py) */ works?: string; week?: string }
/** A time that is agreed, or one that XENIO asks you about first (app/mail/diary.py). */
export interface Agreed {
  id: string; prospect: string; who: string; person: string; role: string; what: string; about: string; start: number; minutes: number; whole: boolean; place: string; state: "fixed" | "ask"; link: string; why: string; thread: string;
  title: string; when: string; /** it stands in your calendar */ kept: boolean; over: boolean;
}

/** Who you are, once for all campaigns (app/mail/me.py). */
export type Links = Record<"site" | "github" | "linkedin", string>;
export interface Me { about: string; links: Links; resume: string; read: number | null; /** false on XENIO Cloud: a PDF is read on the Mac */ reads_pdf: boolean }
export interface MeRead { about: string; sources: { what: string; ok: boolean; say: string }[] }

/** A sheet of companies as XENIO understood it (app/mail/sheet.py). Nothing of it is kept until a campaign is made. */
export type Kind = "company" | "person" | "title" | "address" | "role" | "site" | "note";
export interface Sheet { name: string; tab: string; columns: { title: string; kind: Kind | "" }[]; rows: string[][]; left_out: number; examples: number; /** the Google Sheet it was read from, and its tab */ url?: string; gid?: string }
export interface Upload { name: string; data: string }

/** An interview that XENIO gets you ready for (app/mail/prep.py). */
export interface Interview {
  id: string; who: string; role: string; what: string; start: number; title: string; when: string; days: number; over: boolean; can_practise: boolean; /** why there is no page yet */ waits: string;
  ready: boolean; /** of 10, in the last practice; 0 when there was none */ score: number; /** another number: something in it is new */ changed: number;
}
export type Part = "you" | "project" | "role" | "basics" | "problem" | "design" | "situation" | "company" | "ask";
export type Shape = "whole" | "technical" | "hr" | "short";
export interface PrepAnswer { q: string; a: string; score: number; tip: string; part: Part; /** it was asked because of what you had said */ more?: boolean; /** how you could have said it */ stronger?: string }
export interface PrepRound { at: number; score: number; shape: Shape; parts: { part: Part; name: string; score: number }[]; good: string[]; better: string[]; say: string; answers: PrepAnswer[] }
export interface PrepSheet {
  company: string; know: string[]; you: { point: string; why: string }[]; questions: { q: string; kind: Part; hint: string }[]; ask: string[]; topics: string[]; dsa: string[]; site: string; at: number;
}
export interface Prep extends Omit<Interview, "ready" | "score" | "changed"> { minutes: number; person: string; place: string; prospect: string; sheet: PrepSheet | null; rounds: PrepRound[]; felt: string; plan: { day: string; do: string }[] }

/** Campaigns (app/mail/outreach.py): first letters to a list of companies, their follow-ups and what came back. */
export type Stance = "yes" | "no" | "later" | "question" | "other" | "";
export type ProspectState = "new" | "found" | "ready" | "asked" | "going" | "sent" | "silent" | "answered" | "bounced" | "needs" | "skipped";
export interface CampaignNumbers {
  all: number; written: number; answered: number; interested: number; quiet: number; bounced: number; needs: number; ready: number; asked: number; looking: number; to_go: number; skipped: number;
  /** "4 companies", or "6 people at 4 companies" */
  reach: string;
  /** how many wait because a colleague is written to first */
  wait: number;
  /** how many agreed to a call or an interview */
  talks: number;
}
export interface CampaignWishes {
  name: string; goal: string; about: string; how: string; per_day: number; follow: number; weekdays: boolean; from_time: string; to_time: string; each_first: boolean; attach: string;
  /** whose PDF ``attach`` is: the resume of your profile, or this campaign's own */
  attach_is: "me" | "own" | "";
  /** answers that XENIO surely knows go by themselves */
  alone: boolean;
}
/** The Google Sheet that a campaign looks into every 10 minutes for new companies (app/mail/link.py). */
export interface Followed { name: string; tab: string; url: string; read: number; problem: string; /** Google has not been asked yet */ locked: boolean; added: number; added_at: number | null }
export interface Campaign extends CampaignWishes {
  sheet?: Followed | null;
  id: string; state: "draft" | "running" | "paused" | "done"; why: string; made: number; started: number | null; numbers: CampaignNumbers; outlook: string; today: string; spent: number; estimate: number;
}
export interface Prospect {
  id: string; company: string; person: string; title: string; role: string; address: string; site: string; note: string; state: ProspectState; step: number; next_at: number | null; subject: string; body: string; why: string;
  stance: Stance; answer: string; sent: number | null; answered: number | null; thread: string;
  /** the colleague who is written to first */
  waits_for: string;
  /** the next call or interview with them, or the last one */
  date: Agreed | null;
  /** the address of your list, when XENIO writes to another one from their website */
  former?: string;
  /** "site": their website shows this address, "none": it does not, "away": the website did not answer */
  proof?: "" | "site" | "you" | "none" | "away" | "bad";
}
export interface CampaignDetail { id: string; next_at: number | null; people: Prospect[] }
export interface SentLetter { id: string; kind: Letter["kind"]; state: LetterState; subject: string; body: string; origin: string; sent: number | null }

export type MailOp = "send" | "change" | "rewrite" | "stop" | "drop" | "write" | "look" | "settings" | "allow" | "seen" | "date_in" | "date_out" | "sample" | "sheet" | "me" | "me_read" | "prep" | `prep_${"add" | "again" | "felt" | "call"}` | "prospect" | "prospect_letters" | "prospect_delete" | "prospect_send" | "campaign"
  | `campaign_${"new" | "change" | "add" | "again" | "try" | "start" | "pause" | "end" | "delete" | "sheet"}`;
export type MailAct = (op: MailOp, extra?: Record<string, unknown>) => Promise<MailState>;
