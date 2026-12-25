// XENIO's own app on your phone (native/phone) opens this page too. It lends it the phone's voice, which such a page has not got by itself,
// and says what was touched outside: a call you took, a widget, a notification. In a browser nothing of this is there.
import { useSyncExternalStore } from "react";
import { VoiceError, type Recording, type RecordOptions } from "../voice/audio";
import { go, home, PLACES, type Door } from "./places";

interface Native {
  ready(): void; voices(): string; say(id: string, text: string, lang: string, rate: number, volume: number): void; hush(): void;
  info(): string; set(key: string, yes: boolean): void; ask(what: string): void; test(what: string): void; join(): void; tune?(on: boolean): void; pin?(which: string): void;
  /** not in an older app */ listen?(id: string, nobody: number, calm?: boolean): void; enough?(id: string): void; deaf?(id: string): void; wake?(on: boolean): void; every?(how: Every): void; call?(): void; see?(which: string, yes: boolean): void;
  /** your Mac's page inside the app: opened from XENIO's own page, and what it may ask for itself (MacBridge.java) */ mac?(address: string, place: string): void; home?(): void; root?(yes: boolean): void; save?(name: string, kind: string, data: string): void;
  /** XENIO's own voice on this phone (Mouth.java): with yes or no it is fetched or taken off, without it says how far it is. Not in an older app */ mouth?(yes?: boolean): string | void;
}
export type Every = "off" | "charging" | "always";
export interface AppInfo { version: string; /** the phone's own name, on your Mac's page */ name?: string; id: string; loud: boolean; earphones: boolean; night: boolean; calls: boolean; /** not in an older app */ louder?: boolean; /** Android lets it show notifications, and a call over the whole screen */ notes: boolean; full: boolean; battery: boolean; joined: boolean; why: string;
  /** Not in an older app. "Hey XENIO": wanted, possible on this phone, and it may use the microphone */ wake?: boolean; wakes?: boolean; hears?: boolean; /** also when the app is not open */ every?: Every;
  /** you talk in a call without unlocking the phone */ unlocked?: boolean; /** it may see the other apps' notifications, does so, and in which apps */ sees?: boolean; others?: boolean; apps?: { id: string; name: string; on: boolean }[]; /** how the last call reached the locked phone, and whether it may open over other apps */ ring?: "" | "came" | "quiet" | "hidden"; over?: boolean;
  /** XENIO's own voice, kept on this phone for when there is no internet */ mouth?: Mouth }
/** ``on``: it is there and quick enough. ``slow``: this phone is not. ``no``: ``why`` it did not work. ``talks``: also in a talk, not only short notes. */
export interface Mouth { is: "" | "get" | "unpack" | "try" | "on" | "slow" | "no"; can: boolean; why: string; size: number; speed: number; talks: boolean; got?: number; waits?: boolean }
type Said = { t: "say"; id: string; is: "start" | "word" | "end" | "error"; at?: number } | { t: "go"; place: string } | { t: "info" } | { t: "back" } | { t: "music"; on: boolean } | { t: "wake" } | { t: "away" } | Ear;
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
  set: (key: "loud" | "earphones" | "night" | "calls" | "louder" | "wake" | "unlocked" | "others", yes: boolean) => native()?.set(key, yes),
  /** Not in an older app. */
  pins: (): boolean => native()?.pin !== undefined,
  pin: (which: string) => native()?.pin?.(which),
  ask: (what: "notes" | "full" | "battery" | "voice" | "over" | "quiet" | "ears" | "others" | "about") => native()?.ask(what),
  test: (what: "call" | "note") => native()?.test(what),
  join: () => native()?.join(),
  ready: () => native()?.ready(),
  /** XENIO has nothing to do: the phone listens for its name, if you want that. */
  wake: (on: boolean) => native()?.wake?.(on),
  /** Fetches XENIO's own voice for this phone, or takes it off again. */
  mouth: (yes: boolean) => { native()?.mouth?.(yes); look(); },
  /** How far that is now. */
  hears: () => { const now = native()?.mouth?.(); if (info && now) { info = { ...info, mouth: JSON.parse(now) as Mouth }; watchers.forEach((w) => w()); } },
  see: (which: string, yes: boolean) => native()?.see?.(which, yes),
  every: (how: Every) => native()?.every?.(how),
  /** One call about everything that needs you. Not in an older app. */
  calls: (): boolean => native()?.call !== undefined,
  call: () => native()?.call?.(),
  /** Your Mac opens inside the app. Not in an older one. */
  macs: (): boolean => native()?.mac !== undefined,
  mac: (address: string, place = "") => native()?.mac?.(address, place),
  /** From your Mac's page back to XENIO's own. */
  home: () => native()?.home?.(),
  root: (yes: boolean) => native()?.root?.(yes),
};

// ---- the phone's ears ----
const ears = new Map<string, (said: Ear) => void>();
const WHY = {
  denied: () => new VoiceError("denied", "XENIO may not use the microphone. Allow it in the phone's settings for this app, or type instead."),
  silent: () => new VoiceError("silent", "I heard nothing. Say it again, or type it."),
  failed: () => new VoiceError("failed", "The microphone is busy. Try it again, or type instead."),
};
const file = (sound: string): Blob => { const raw = atob(sound); return new Blob([Uint8Array.from(raw, (c) => c.charCodeAt(0))], { type: raw.startsWith("RIFF") ? "audio/wav" : "audio/mp4" }); };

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
    const wait = (options.noSpeechSeconds ?? 9) * 1000;
    if ((options.silenceSeconds ?? 0) > 2) { try { native()!.listen!(id, wait, true); return; } catch { /* an older app: it waits as always */ } }
    native()!.listen!(id, wait);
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

/** What keeps a call away from your locked screen, and that you can change: or null. */
export const unseen = (i: AppInfo | null): "notes" | "full" | "over" | null => (!i?.calls ? null : !i.notes ? "notes" : !i.full ? "full" : i.ring === "hidden" && i.over === false ? "over" : null);
/** It listens for its name while it has nothing to do. */
export const wakes = (i: AppInfo | null): boolean => i?.wake === true && i.wakes === true && i.hears === true;

/** ``talk``: a call was taken, or the widget touched: XENIO listens. ``back``: the app is in front again. ``named``: you said "Hey XENIO". */
export function meetApp(talk: () => void, back: () => void, named: () => void = talk): void {
  if (!inApp()) return;
  look();
  window.xenioApp = (said) => {
    if (said.t === "info") look();
    else if (said.t === "back") back();
    else if (said.t === "wake") named();
    else if (said.t === "music") { music = said.on; watchers.forEach((w) => w()); }
    else if (said.t === "ear") ears.get(said.id)?.(said);
    else if (said.t === "go") { if (said.place === "talk") { home(); talk(); } else if (PLACES.some((p) => p === said.place)) go(said.place as Door); }
    else if (said.t === "say") {
      const w = saying.get(said.id);
      if (!w) return;
      if (said.is === "end" || said.is === "error") saying.delete(said.id);
      if (said.is === "word") w.onboundary?.({ name: "word", charIndex: said.at ?? 0 });
      else w[`on${said.is}`]?.(new Event(said.is));
    }
  };
}
/** Your Mac's page, open inside the app. ``go``: to one of its pages. ``away``: you went back to XENIO. ``named``: you said "Hey XENIO". */
export function meetMac(on: { go: (page: string) => void; back: () => void; away: () => void; named: () => void }): void {
  if (!inApp()) return;
  look();
  window.xenioApp = (said) => {
    if (said.t === "info") look();
    else if (said.t === "back") on.back();
    else if (said.t === "away") on.away();
    else if (said.t === "wake") on.named();
    else if (said.t === "go") on.go(said.place);
    else if (said.t === "ear") ears.get(said.id)?.(said);
  };
}

/** A download goes to the phone's own folder: a page inside an app has none. */
export function keepFiles(): void {
  if (!native()?.save) return;
  document.addEventListener("click", (e) => {
    const link = (e.target as Element | null)?.closest?.("a[download]");
    if (!(link instanceof HTMLAnchorElement) || !(link.href.startsWith("blob:") || new URL(link.href).origin === location.origin)) return;
    e.preventDefault();
    void (async () => {
      const file = await fetch(link.href), bytes = new Uint8Array(await file.arrayBuffer());
      let text = "";
      for (let i = 0; i < bytes.length; i += 8192) text += String.fromCharCode(...bytes.subarray(i, i + 8192));
      native()?.save?.(link.download || "XENIO", (file.headers.get("Content-Type") ?? "").split(";")[0]!, btoa(text));
    })().catch(() => native()?.save?.(link.download || "XENIO", "", "%")); // it then says that it did not work
  }, true);
}

/** Before anything else of the page runs. */
export function lendVoice(): void {
  if (!inApp()) return;
  Object.defineProperty(window, "speechSynthesis", { value: voice, configurable: true });
  Object.defineProperty(window, "SpeechSynthesisUtterance", { value: Words, configurable: true });
}
