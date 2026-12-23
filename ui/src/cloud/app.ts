// XENIO's own app on your phone (native/phone) opens this page too. It lends it the phone's voice, which such a page has not got by itself,
// and says what was touched outside: a call you took, a widget, a notification. In a browser nothing of this is there.
import { useSyncExternalStore } from "react";
import { VoiceError, type Recording, type RecordOptions } from "../voice/audio";
import { go, home, PLACES, type Door } from "./places";

interface Native {
  ready(): void; voices(): string; say(id: string, text: string, lang: string, rate: number, volume: number): void; hush(): void;
  info(): string; set(key: string, yes: boolean): void; ask(what: string): void; test(what: string): void; join(): void; tune?(on: boolean): void; pin?(which: string): void;
  /** not in an older app */ listen?(id: string, nobody: number): void; enough?(id: string): void; deaf?(id: string): void;
}
export interface AppInfo { version: string; id: string; loud: boolean; earphones: boolean; night: boolean; calls: boolean; /** not in an older app */ louder?: boolean; /** Android lets it show notifications, and a call over the whole screen */ notes: boolean; full: boolean; battery: boolean; joined: boolean; why: string }
type Said = { t: "say"; id: string; is: "start" | "word" | "end" | "error"; at?: number } | { t: "go"; place: string } | { t: "info" } | { t: "back" } | { t: "music"; on: boolean } | Ear;
type Ear = { t: "ear"; id: string; is: "on" | "level" | "done" | "silent" | "denied" | "failed"; at?: number; sound?: string };

declare global { interface Window { XenioApp?: Native; xenioApp?: (said: Said) => void } }

const native = (): Native | undefined => window.XenioApp;
export const inApp = (): boolean => native() !== undefined;

// ---- what it says about itself ----
let info: AppInfo | null = null;
const watchers = new Set<() => void>();
function look(): void {
  try { info = JSON.parse(native()!.info()) as AppInfo; } catch { info = null; }
  watchers.forEach((w) => w());
}
export const useAppInfo = (): AppInfo | null => useSyncExternalStore((w) => { watchers.add(w); return () => { watchers.delete(w); }; }, () => info, () => null);
/** Some app on this phone plays music. */
let music = false;
export const useMusic = (): boolean => useSyncExternalStore((w) => { watchers.add(w); return () => { watchers.delete(w); }; }, () => music, () => false);
export const app = {
  set: (key: "loud" | "earphones" | "night" | "calls" | "louder", yes: boolean) => native()?.set(key, yes),
  /** Not in an older app. */
  pins: (): boolean => native()?.pin !== undefined,
  pin: (which: string) => native()?.pin?.(which),
  ask: (what: "notes" | "full" | "battery" | "voice") => native()?.ask(what),
  test: (what: "call" | "note") => native()?.test(what),
  join: () => native()?.join(),
  ready: () => native()?.ready(),
};

// ---- the phone's ears ----
const ears = new Map<string, (said: Ear) => void>();
const WHY = {
  denied: () => new VoiceError("denied", "XENIO may not use the microphone. Allow it in the phone's settings for this app, or type instead."),
  silent: () => new VoiceError("silent", "I heard nothing. Say it again, or type it."),
  failed: () => new VoiceError("failed", "The microphone is busy. Try it again, or type instead."),
};
const file = (sound: string): Blob => new Blob([Uint8Array.from(atob(sound), (c) => c.charCodeAt(0))], { type: "audio/mp4" });

/** Records with the phone's own recorder: nothing is lost while the figure is drawn, and the first word is there. Null in a browser and in an older app. */
export function appRecorder(): ((options?: RecordOptions) => Promise<Recording>) | null {
  if (!native()?.listen) return null;
  return (options = {}) => new Promise((started, failed) => {
    const id = `e${++n}`;
    let level = 0, done!: (sound: Blob | null) => void, broke!: (why: VoiceError) => void;
    const sound = new Promise<Blob | null>((yes, no) => { done = yes; broke = no; });
    sound.catch(() => undefined); // it may break before anybody waits for it
    const over = () => { level = 0; ears.delete(id); };
    ears.set(id, (said) => {
      if (said.is === "on") started({ level: () => level, stop: () => native()?.enough?.(id), cancel: () => { over(); native()?.deaf?.(id); done(null); }, done: sound });
      else if (said.is === "level") level = said.at ?? 0;
      else { over(); if (said.is === "done") done(file(said.sound ?? "")); else { broke(WHY[said.is]()); failed(WHY[said.is]()); } }
    });
    native()!.listen!(id, (options.noSpeechSeconds ?? 9) * 1000);
  });
}

// ---- the phone's voice, as a browser would offer it ----
class Words extends EventTarget {
  lang = ""; rate = 1; pitch = 1; volume = 1; voice: SpeechSynthesisVoice | null = null;
  onstart: ((e: Event) => void) | null = null; onend: ((e: Event) => void) | null = null; onerror: ((e: Event) => void) | null = null;
  onboundary: ((e: { name: string; charIndex: number }) => void) | null = null;
  constructor(public text = "") { super(); }
}
const saying = new Map<string, Words>();
let n = 0, tongues: string[] = [];
const voice = {
  get speaking() { return saying.size > 0; }, pending: false, paused: false,
  getVoices: () => {
    if (!tongues.length) tongues = (native()?.voices() ?? "").split(",").filter(Boolean); // asked for before each sentence: the phone is asked once
    return tongues.map((lang, i) => ({ lang, name: lang, voiceURI: lang, default: i === 0, localService: true }));
  },
  speak(w: Words) {
    if (!w.text.trim()) return; // a page says "nothing" once to be allowed to speak: here it always is
    const id = `p${++n}`;
    saying.set(id, w);
    native()!.say(id, w.text, w.voice?.lang ?? w.lang, w.rate, w.volume);
  },
  cancel() { if (saying.size) { saying.clear(); native()?.hush(); } },
  pause() { /* never asked for */ }, resume() { /* never asked for */ }, addEventListener() { /* the voices are known at once */ }, removeEventListener() { /* so nothing changes */ },
};

/** ``talk``: a call was taken, or the widget touched: XENIO listens. ``left``: the app is in front again. */
export function meetApp(talk: () => void, back: () => void): void {
  if (!inApp()) return;
  look();
  window.xenioApp = (said) => {
    if (said.t === "info") look();
    else if (said.t === "back") back();
    else if (said.t === "music") { music = said.on; watchers.forEach((w) => w()); }
    else if (said.t === "ear") ears.get(said.id)?.(said);
    else if (said.t === "go") { if (said.place === "talk") { home(); talk(); } else if (PLACES.some((p) => p === said.place)) go(said.place as Door); }
    else {
      const w = saying.get(said.id);
      if (!w) return;
      if (said.is === "end" || said.is === "error") saying.delete(said.id);
      if (said.is === "word") w.onboundary?.({ name: "word", charIndex: said.at ?? 0 });
      else w[`on${said.is}`]?.(new Event(said.is));
    }
  };
}
/** Before anything else of the page runs. */
export function lendVoice(): void {
  if (!inApp()) return;
  Object.defineProperty(window, "speechSynthesis", { value: voice, configurable: true });
  Object.defineProperty(window, "SpeechSynthesisUtterance", { value: Words, configurable: true });
}
