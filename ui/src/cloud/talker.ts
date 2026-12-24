// The page's side of a talk with XENIO Cloud: your microphone, your words on their way, what it is doing, its answer, its voice.
// Everything is decided on the server (app/cloud/talk.py); a broken line costs a moment and never a question asked twice.
import { restAudio, startRecording, unlockAudio, type Recording } from "../voice/audio";
import { appRecorder, inApp } from "./app";
import { ask, Broken, say, type Said, type Step, type TalkState } from "./link";
import { Mouth } from "./mouth";

export type Phase = "idle" | "listening" | "sending" | "working" | "speaking";
export interface Now {
  phase: Phase;
  messages: Said[];
  /** the earlier chat that you go on with */
  about: { id: string; title: string } | null;
  /** what you said, as it was heard */
  heard: string;
  /** what it is doing, and with which of its tools */
  doing: string;
  tool: string;
  /** what it did before that, for this question */
  steps: string[];
  /** the answer so far */
  words: string;
  error: string | null;
  /** the line broke, and it is trying again */
  weak: boolean;
  /** the answer that came while you were here: the older ones are in the conversation */
  fresh: number;
}

const QUIET = { heard: "", doing: "", tool: "", steps: [], words: "", weak: false } satisfies Partial<Now>;
export const WAITS = [600, 1500, 3000, 5000, 8000]; // between one try and the next
const STILL_NEW = 600; // seconds in which an answer that you missed still stands on the first screen
const pause = (ms: number) => new Promise((r) => window.setTimeout(r, ms));
const name = () => `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 10)}`;

export class Talker {
  private now: Now = { phase: "idle", messages: [], about: null, error: null, fresh: 0, ...QUIET };
  private watchers = new Set<() => void>();
  private recording: Recording | null = null;
  private turn = 0; // whatever belongs to an older one is over
  private line: AbortController | null = null;
  private written = { at: 0, size: 0 };
  /** replaceable in tests */
  recorder: typeof startRecording = appRecorder() ?? startRecording;

  /** ``changed``: something was done, so the rest of the page is old. */
  constructor(readonly mouth: Mouth, private readonly changed: () => void = () => undefined) {}

  get = (): Now => this.now;
  subscribe = (w: () => void) => { this.watchers.add(w); return () => { this.watchers.delete(w); }; };
  private set(more: Partial<Now>): void { this.now = { ...this.now, ...more }; this.watchers.forEach((w) => w()); }

  get last(): number { return this.now.messages.at(-1)?.n ?? 0; }

  /** What was said before, and what is being answered right now (the page was opened again in the middle of it). */
  async load(): Promise<void> {
    if (this.now.phase !== "idle" || this.loading) return;
    this.loading = true;
    try {
      const mine = this.turn;
      let state = await ask<TalkState>("/api/talk"), waited = false;
      while (mine === this.turn && state.live) {
        waited = true;
        this.set({ phase: "working", messages: state.messages, about: state.about ?? null, ...state.live });
        await pause(1200);
        state = await ask<TalkState>("/api/talk").catch(() => state);
      }
      if (mine !== this.turn) return;
      const last = state.messages.at(-1);
      const missed = last?.who === "xenio" && last.n !== this.last && Date.now() / 1000 - last.at < STILL_NEW;
      this.set({ messages: state.messages, about: state.about ?? null, fresh: waited || missed ? last?.n ?? 0 : this.now.fresh, ...(waited ? { phase: "idle", ...QUIET } : {}) });
      if (waited) this.changed();
    } finally {
      this.loading = false;
    }
  }
  private loading = false;

  /** The one big button. */
  press(): void {
    if (this.now.phase === "listening") this.recording?.stop();
    else if (this.now.phase === "speaking") this.hush();
    else if (this.now.phase === "idle") void this.listen();
    else void this.stop();
  }

  /** From outside the page: a call that you took, or the widget. It listens, whatever it was saying; what it is working on goes on. */
  called(): void {
    if (this.now.phase === "speaking") { this.mouth.stop(); void this.listen(); } else if (this.now.phase === "idle") void this.listen();
  }

  /** You said its name. It may have been another word: then it is quiet again without a complaint. */
  named(): void { if (this.now.phase === "idle") void this.listen(true); }

  async listen(answering = false): Promise<void> {
    if (this.recorder === startRecording) void unlockAudio(); // inside the tap: later there is none to ask with
    if (!answering) this.mouth.unlock();
    const mine = ++this.turn;
    this.set({ phase: "listening", error: null, ...QUIET });
    let sound: Blob | null = null;
    try {
      const recording = await this.recorder({ small: true, ...(this.now.messages.at(-1)?.long ? { silenceSeconds: 3.2, noSpeechSeconds: 20 } : answering ? { noSpeechSeconds: 6 } : {}) });
      if (mine !== this.turn) { recording.cancel(); return; }
      this.recording = recording;
      sound = await recording.done;
    } catch (e) {
      if (mine === this.turn) this.set({ phase: "idle", error: answering ? null : (e as Error).message });
      return;
    } finally {
      if (mine === this.turn) { this.recording = null; if (inApp()) restAudio(); } // an older app without ears of its own
    }
    if (mine !== this.turn) return;
    if (sound) await this.go(sound, true);
    else this.set({ phase: "idle" });
  }

  type(text: string): Promise<void> {
    this.recording?.cancel();
    this.mouth.stop();
    return this.go(text.trim(), false);
  }

  private async go(said: string | Blob, spoken: boolean): Promise<void> {
    const mine = ++this.turn, key = name(), stop = new AbortController();
    this.line = stop;
    this.set({ phase: "sending", error: null, ...QUIET, heard: typeof said === "string" ? said : "" });
    let last: Step | null = null;
    for (let tries = 0; !last; tries++) {
      try {
        last = await say(said, spoken, key, (step) => { if (mine === this.turn) this.step(step); }, stop.signal);
      } catch (e) {
        if (mine !== this.turn) return;
        if (!(e instanceof Broken) || tries >= WAITS.length) { this.set({ phase: "idle", error: (e as Error).message, ...QUIET }); return; }
        this.set({ weak: true });
        await pause(WAITS[tries]!);
        if (mine !== this.turn) return;
      }
    }
    if (mine !== this.turn) return;
    this.line = null;
    if (last.unheard) { this.set({ phase: "idle", error: `${last.unheard}.`, messages: last.messages ?? this.now.messages, ...QUIET }); return; }
    const messages = last.messages ?? [], answer = messages.at(-1);
    this.set({ messages, about: last.about === undefined ? this.now.about : last.about, fresh: answer?.n ?? 0, ...QUIET, phase: spoken && answer?.who === "xenio" && this.mouth.possible ? "speaking" : "idle" });
    this.changed();
    if (this.now.phase !== "speaking" || !answer) return;
    await this.mouth.say(answer.text);
    if (mine !== this.turn) return;
    if (/\?["”’)]*\s*$/.test(answer.text) && document.visibilityState === "visible" && !this.silenced) { await pause(120); if (mine === this.turn) void this.listen(true); return; } // it asked you something
    this.silenced = false;
    this.set({ phase: "idle" });
  }

  /** you pressed Stop while it spoke: then it does not listen for an answer either */
  private silenced = false;

  private step(step: Step): void {
    if (step.over) return;
    const { doing, words, steps, heard } = this.now;
    const next: Partial<Now> = { phase: "working", weak: false };
    if (step.heard) next.heard = step.heard;
    else if (!heard && step.tool === "hear") next.phase = "sending";
    if (step.doing !== undefined && step.doing !== doing) {
      Object.assign(next, { doing: step.doing, tool: step.tool ?? "" });
      if (doing && doing !== steps.at(-1) && this.now.tool !== "hear") next.steps = [...steps, doing];
    }
    if (step.words !== undefined) next.words = step.words;
    if (step.more) {
      next.words = (step.words ?? words) + step.more;
      this.written = { at: performance.now(), size: step.more.length };
    }
    this.set(next);
  }

  /** Stops all of it, here and there. What was done already stays done, and is said. */
  async stop(): Promise<void> {
    const mine = ++this.turn;
    this.recording?.cancel();
    this.recording = null;
    this.mouth.stop();
    this.line?.abort();
    this.set({ phase: "idle", error: null, ...QUIET });
    try {
      const { messages } = await ask<TalkState>("/api/talk/stop", {});
      if (mine === this.turn) this.set({ messages, fresh: messages.at(-1)?.who === "xenio" ? messages.at(-1)!.n : 0 });
    } catch { /* the answer comes, and nobody waits for it */ }
    this.changed();
  }

  /** Quiet: it stops speaking, and does not go on listening. */
  hush(): void { this.silenced = true; this.mouth.stop(); }

  async answer(id: string, yes: boolean): Promise<void> {
    this.set({ error: null });
    try {
      const { messages } = await ask<TalkState>("/api/talk/answer", { id, yes });
      this.set({ messages, fresh: messages.at(-1)?.n ?? 0 });
    } catch (e) { this.set({ error: (e as Error).message }); }
    this.changed();
  }

  /** Another chat. The one before stays in the list. */
  clear = (): Promise<boolean> => this.fresh("/api/talk/clear", {});
  /** Goes on with an earlier one. */
  carry = (id: string): Promise<boolean> => this.fresh("/api/chats", { op: "carry", id });

  private async fresh(path: string, body: unknown): Promise<boolean> {
    if (this.now.phase !== "idle") await this.stop();
    try {
      const { messages, about } = await ask<TalkState>(path, body);
      this.set({ messages, about: about ?? null, fresh: 0, error: null });
      return true;
    } catch (e) { this.set({ error: (e as Error).message }); return false; }
  }

  /** How loud it is right now: you, its voice, or the words as they arrive. */
  level = (): number => {
    if (this.now.phase === "listening") return this.recording?.level() ?? 0;
    if (this.now.phase === "speaking") return this.mouth.level();
    const since = performance.now() - this.written.at;
    return since > 900 ? 0 : Math.min(0.85, 0.3 + this.written.size / 90) * Math.exp(-since / 260);
  };

  close(): void {
    this.turn += 1;
    this.recording?.cancel();
    this.mouth.stop();
    this.line?.abort();
  }
}
