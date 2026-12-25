// What the page asks XENIO Cloud (app/cloud/service.py). A phone's line breaks all the time, so a question carries a name of its own:
// asked again with the same one, it is the same question, and its answer is there or still on its way.
import type { MailState } from "../mail/types";

export interface Said {
  n: number; at: number; who: "you" | "xenio"; text: string;
  /** what really happened, as the server saw it: never the model's words */
  did?: string[];
  letter?: string;
  ask?: { id: string; text: string; yes: string; no?: string } | null;
  links?: { title: string; url: string }[];
  wrong?: boolean;
  /** an interview question: you think while you answer, so the microphone waits longer */
  long?: boolean;
}
/** As much as one message takes (app/cloud/talk.py): nobody types that much, and a long text that you put in is not cut. */
export const WORDS = 12_000;
export interface TalkState { messages: Said[]; /** the earlier chat that this one carries on */ about?: { id: string; title: string } | null; live: { heard: string; doing: string; tool: string; words: string } | null }
/** One line of an answer that is being made. */
export interface Step extends Partial<TalkState> { doing?: string; tool?: string; heard?: string; words?: string; more?: string; over?: boolean; unheard?: string }

export interface CloudState {
  mail: MailState; mac: boolean; phones: number; calendar_problem: string; talk_n?: number;
  /** XENIO on your Mac, while that is on */
  phone?: string;
  /** the server has XENIO's Android app to hand out */
  app?: boolean;
  /** the other notifications on your phone (Messages.tsx) */
  heard?: { on: boolean; n: number };
  reminders: { id: string; text: string; at: number; home: "mac" | "cloud"; once: boolean }[];
  today: { lines: string[]; events: { id?: string; title: string; start: string; end?: string; location?: string }[] };
}

/** The line broke: worth another try, with the same question. */
export class Broken extends Error {}

const AWAY = "Your server did not answer. Is Tailscale on, on this phone?";
const QUIET_MS = 25_000; // the server says something at least every ten seconds

export async function ask<T>(path: string, body?: unknown): Promise<T> {
  let answer: Response;
  try {
    answer = await fetch(path, { method: body === undefined ? "GET" : "POST", headers: body === undefined ? {} : { "Content-Type": "application/json" }, body: body === undefined ? undefined : JSON.stringify(body),
      cache: "no-store", signal: AbortSignal.timeout(60_000) });
  } catch {
    throw new Error(AWAY);
  }
  const said = (await answer.json().catch(() => ({}))) as T & { error?: string };
  if (!answer.ok) throw new Error(said.error ?? `Your server answered ${answer.status}`);
  return said;
}

/** Says something to XENIO, in writing or as a recording, and hands over each step until the answer is there. Gives the last one. */
export async function say(said: string | Blob, spoken: boolean, key: string, onStep: (step: Step) => void, stop?: AbortSignal): Promise<Step> {
  const line = new AbortController();
  const end = () => line.abort();
  if (stop?.aborted) throw new Broken(AWAY);
  stop?.addEventListener("abort", end, { once: true });
  let timer = window.setTimeout(end, 60_000); // a recording may take a while to go up
  try {
    const sound = typeof said !== "string";
    const answer = await fetch(sound ? `/api/talk?key=${encodeURIComponent(key)}` : "/api/talk", { method: "POST", cache: "no-store", signal: line.signal,
      headers: { "Content-Type": sound ? said.type || "audio/wav" : "application/json" }, body: sound ? said : JSON.stringify({ text: said, spoken, key }) })
      .catch(() => { throw new Broken(AWAY); });
    if (!answer.ok) {
      const why = ((await answer.json().catch(() => ({}))) as { error?: string }).error;
      throw answer.status >= 502 && answer.status <= 504 ? new Broken(AWAY) : new Error(why ?? `Your server answered ${answer.status}`);
    }
    if (!answer.body) throw new Broken(AWAY);
    const reader = answer.body.getReader(), words = new TextDecoder();
    let rest = "";
    for (;;) {
      window.clearTimeout(timer);
      timer = window.setTimeout(end, QUIET_MS);
      const { value, done } = await reader.read().catch(() => { throw new Broken(AWAY); });
      rest += words.decode(value, { stream: !done });
      const lines = rest.split("\n");
      rest = lines.pop() ?? "";
      for (const one of lines) {
        if (!one.trim()) continue;
        const step = JSON.parse(one) as Step;
        onStep(step);
        if (step.over) return step;
      }
      if (done) throw new Broken(AWAY);
    }
  } finally {
    window.clearTimeout(timer);
    stop?.removeEventListener("abort", end);
  }
}
