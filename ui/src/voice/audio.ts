// Voice in the page: the microphone (recorded here, transcribed by XENIO's own STT) and speech playback (XENIO's own
// TTS). No speech service or key is touched from the browser. Levels come from real audio through Web Audio
// analysers; they feed the orb and nothing else.

import { toWebm } from "./opus";

export type VoiceErrorKind = "denied" | "missing" | "unsupported" | "silent" | "failed";

export class VoiceError extends Error {
  readonly kind: VoiceErrorKind;
  constructor(kind: VoiceErrorKind, message: string) {
    super(message);
    this.name = "VoiceError";
    this.kind = kind;
  }
}

const TARGET_RATE = 16_000;
let shared: AudioContext | null = null;

/** One audio context for the page, created or resumed inside a click (browsers require a user gesture). */
export async function unlockAudio(): Promise<AudioContext | null> {
  const Ctor = window.AudioContext ?? (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
  if (!Ctor) return null;
  shared ??= new Ctor();
  if (shared.state === "suspended") {
    try { await shared.resume(); } catch { /* resumed by the next gesture */ }
  }
  return shared;
}

/** Nobody talks now. A context that runs holds the speaker open, though it is silent: a phone then takes that for music. */
export function restAudio(): void { if (shared?.state === "running") void shared.suspend().catch(() => undefined); }

/** Sound is running; false until the first touch, where the browser wants one. */
export const audioReady = (): boolean => shared?.state === "running";

function rms(analyser: AnalyserNode, buffer: Float32Array<ArrayBuffer>): number {
  analyser.getFloatTimeDomainData(buffer);
  let sum = 0;
  for (const v of buffer) sum += v * v;
  return Math.min(1, Math.sqrt(sum / buffer.length) * 9);
}

/** 16 kHz, 16 bits: what XENIO's ears and speech recognition take. */
export function toPcm(chunks: Float32Array[], inputRate: number): Int16Array<ArrayBuffer> {
  const total = chunks.reduce((n, c) => n + c.length, 0);
  const ratio = inputRate / TARGET_RATE;
  const length = Math.floor(total / ratio);
  const pcm = new Int16Array(length);
  let read = 0;
  const flat = new Float32Array(total);
  for (const c of chunks) { flat.set(c, read); read += c.length; }
  for (let i = 0; i < length; i++) { // average each window: a simple, alias-reducing downsample
    const start = Math.floor(i * ratio), end = Math.min(total, Math.floor((i + 1) * ratio));
    let acc = 0;
    for (let j = start; j < end; j++) acc += flat[j]!;
    const v = Math.max(-1, Math.min(1, acc / Math.max(1, end - start)));
    pcm[i] = v < 0 ? v * 0x8000 : v * 0x7fff;
  }
  return pcm;
}

export function encodeWav(chunks: Float32Array[], inputRate: number): Blob {
  const pcm = toPcm(chunks, inputRate);
  const header = new DataView(new ArrayBuffer(44));
  const text = (o: number, s: string) => { for (let i = 0; i < s.length; i++) header.setUint8(o + i, s.charCodeAt(i)); };
  text(0, "RIFF"); header.setUint32(4, 36 + pcm.byteLength, true); text(8, "WAVE"); text(12, "fmt ");
  header.setUint32(16, 16, true); header.setUint16(20, 1, true); header.setUint16(22, 1, true);
  header.setUint32(24, TARGET_RATE, true); header.setUint32(28, TARGET_RATE * 2, true);
  header.setUint16(32, 2, true); header.setUint16(34, 16, true); text(36, "data"); header.setUint32(40, pcm.byteLength, true);
  return new Blob([header.buffer, pcm.buffer], { type: "audio/wav" });
}

export interface Recording {
  /** 0..1 loudness of the live microphone */
  level: () => number;
  /** stop now and hand over what was said */
  stop: () => void;
  /** stop now and throw it away */
  cancel: () => void;
  /** the sound as a file (its type says which kind), or null when cancelled */
  done: Promise<Blob | null>;
}

export interface RecordOptions {
  maxSeconds?: number;
  silenceSeconds?: number; // after speech, at least this much quiet ends the recording; after a long sentence it takes more (see enough)
  noSpeechSeconds?: number; // nothing heard at all: give up
  /** ten times smaller where the browser can (WebM), for a phone whose words travel over its own connection; else a WAV */
  small?: boolean;
  /** a microphone that is open already ("Hey XENIO" is listening): used, and left open */
  mic?: Mic;
  /** what was just said, up to and with "Hey XENIO": kept at the front, so a request in the same breath loses nothing */
  before?: Float32Array[];
}

/** An open microphone. One listener at a time gets its sound. */
export interface Mic {
  readonly rate: number;
  level: () => number;
  hear: (listener: ((samples: Float32Array) => void) | null) => void;
  /** still giving sound: the phone can take a microphone away (a call, another app) */
  live: () => boolean;
  close: () => void;
}

export async function openMic(processing: MediaTrackConstraints = { echoCancellation: true, noiseSuppression: true }): Promise<Mic> {
  if (!navigator.mediaDevices?.getUserMedia) {
    throw new VoiceError("unsupported", "This browser cannot use a microphone here. Type your request instead.");
  }
  const context = await unlockAudio();
  if (!context) throw new VoiceError("unsupported", "This browser has no audio support. Type your request instead.");
  let stream: MediaStream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: { ...processing, channelCount: 1 } });
  } catch (error) {
    const name = error instanceof DOMException ? error.name : "";
    if (name === "NotAllowedError" || name === "SecurityError") {
      throw new VoiceError("denied", "Microphone access is blocked. Allow it for this page in your browser's site settings " +
        "(and for the browser in System Settings > Privacy & Security > Microphone), or type instead.");
    }
    if (name === "NotFoundError" || name === "OverconstrainedError") {
      throw new VoiceError("missing", "No microphone was found. Connect one, or type your request instead.");
    }
    throw new VoiceError("failed", "The microphone could not be started. Type your request instead.");
  }
  const source = context.createMediaStreamSource(stream);
  const analyser = context.createAnalyser();
  analyser.fftSize = 1024;
  const levelBuffer = new Float32Array(analyser.fftSize);
  // ScriptProcessor is deprecated but works everywhere (Safari included); it only copies samples out
  const processor = context.createScriptProcessor(4096, 1, 1);
  const mute = context.createGain();
  mute.gain.value = 0;
  source.connect(analyser);
  source.connect(processor);
  processor.connect(mute).connect(context.destination);
  let closed = false;
  return {
    rate: context.sampleRate,
    level: () => (closed ? 0 : rms(analyser, levelBuffer)),
    hear: (listener) => { processor.onaudioprocess = listener ? (e) => listener(new Float32Array(e.inputBuffer.getChannelData(0))) : null; },
    live: () => !closed && context.state === "running" && stream.getAudioTracks().every((t) => t.readyState === "live" && !t.muted),
    close: () => {
      if (closed) return;
      closed = true;
      processor.onaudioprocess = null;
      source.disconnect();
      processor.disconnect();
      mute.disconnect();
      stream.getTracks().forEach((t) => t.stop());
    },
  };
}

/** Nobody talks longer in one go; it only ends a microphone that somebody forgot. */
export const LONGEST = 300;

/** When have you finished speaking? What counts as quiet is the lowest level of the last seconds: a street is never as quiet as a desk, and nobody speaks without a gap. Who has spoken for a while thinks longer
 *  between two sentences, so the pause that ends it grows with it. The app has the same (native/phone, Words.Hush). Levels are 0..1, times are milliseconds since it began. */
export class Hush {
  private lows: number[] = [];
  private second = -1;
  private peak = 0;
  private last = 0;
  constructor(private readonly least = 1300) {}

  loud(level: number, at: number, spoke: boolean): boolean {
    const second = Math.floor(at / 1000);
    if (second !== this.second) { this.second = second; this.lows = [...this.lows.slice(-4), level]; } else this.lows.push(Math.min(level, this.lows.pop() ?? level));
    const floor = Math.min(...this.lows, at < 2000 ? 0.05 : 0.3);
    this.peak = Math.max(level, this.peak * 0.99);
    const loud = level > (spoke ? Math.max(0.04, Math.min(floor * 3, Math.max(floor * 1.7, this.peak * 0.15))) : Math.max(0.05, Math.min(0.3, floor * 2.2)));
    if (loud) this.last = at;
    return loud;
  }

  over(first: number, at: number): boolean {
    return at - this.last > Math.max(this.least, Math.min(2500, 1300 + Math.max(0, this.last - first - 4000) * 0.2));
  }
}

export async function startRecording(options: RecordOptions = {}): Promise<Recording> {
  const { maxSeconds = LONGEST, silenceSeconds = 1.3, noSpeechSeconds = 8, before = [], small = false } = options;
  const mic = options.mic ?? await openMic();
  const chunks: Float32Array[] = [...before];
  let finished = false;
  let heardAt = 0;
  let loudFor = 0; // after "Hey XENIO", the last of its own sound is not yet your request
  const ends = new Hush(silenceSeconds * 1000);
  const started = performance.now();
  let resolve!: (blob: Blob | null) => void;
  let reject!: (error: VoiceError) => void;
  const done = new Promise<Blob | null>((res, rej) => { resolve = res; reject = rej; });

  const finish = (keep: boolean, reason?: VoiceError) => {
    if (finished) return;
    finished = true;
    mic.hear(null);
    if (!options.mic) mic.close();
    if (reason) reject(reason);
    else if (!keep || !chunks.length) resolve(null);
    else if (!small) resolve(encodeWav(chunks, mic.rate));
    else void toWebm(toPcm(chunks, mic.rate)).then((file) => resolve(file ?? encodeWav(chunks, mic.rate)));
  };

  mic.hear((samples) => {
    chunks.push(samples);
    const now = performance.now();
    if (ends.loud(mic.level(), now - started, heardAt > 0)) {
      loudFor += samples.length / mic.rate;
      if (!before.length || loudFor > 0.25) heardAt ||= now;
    }
    if (heardAt && ends.over(heardAt - started, now - started)) finish(true);
    else if (!heardAt && now - started > noSpeechSeconds * 1000) {
      finish(false, new VoiceError("silent", "Nothing was heard. Check the microphone, or type your request."));
    } else if (now - started > maxSeconds * 1000) finish(true);
  });

  return { level: () => (finished ? 0 : mic.level()), stop: () => finish(true), cancel: () => finish(false), done };
}

/** Two soft notes: "I heard you", for when you are not looking. */
export function ping(): void {
  const context = shared;
  if (!context || context.state !== "running") return;
  const t = context.currentTime;
  [[784, 0], [1175, 0.07]].forEach(([pitch, wait]) => {
    const tone = context.createOscillator(), gain = context.createGain(), at = t + wait!;
    tone.frequency.value = pitch!;
    gain.gain.setValueAtTime(0, at);
    gain.gain.linearRampToValueAtTime(0.12, at + 0.012);
    gain.gain.exponentialRampToValueAtTime(0.0008, at + 0.17);
    tone.connect(gain).connect(context.destination);
    tone.start(at);
    tone.stop(at + 0.18);
  });
}

/** Speech playback: SPEAKING is reported only between the audio really starting and really ending. */
export class Speaker {
  private source: AudioBufferSourceNode | null = null;
  private analyser: AnalyserNode | null = null;
  private buffer = new Float32Array(1024);

  level = (): number => (this.analyser ? rms(this.analyser, this.buffer) / 1.8 : 0);

  async play(wav: ArrayBuffer, events: { onStart: () => void; onEnd: () => void }): Promise<void> {
    this.stop();
    const context = await unlockAudio();
    if (!context) throw new VoiceError("unsupported", "This browser cannot play XENIO's voice; the answer is shown as text.");
    let decoded: AudioBuffer;
    try {
      decoded = await context.decodeAudioData(wav.slice(0));
    } catch {
      throw new VoiceError("failed", "XENIO's voice could not be played; the answer is shown as text.");
    }
    if (context.state !== "running") {
      throw new VoiceError("failed", "The browser blocked audio until you click somewhere on the page; the answer is shown as text.");
    }
    const source = context.createBufferSource();
    const analyser = context.createAnalyser();
    analyser.fftSize = 1024;
    source.buffer = decoded;
    source.connect(analyser).connect(context.destination);
    this.source = source;
    this.analyser = analyser;
    await new Promise<void>((resolve) => {
      source.onended = () => {
        if (this.source === source) { this.source = null; this.analyser = null; }
        events.onEnd();
        resolve();
      };
      source.start();
      events.onStart();
    });
  }

  stop(): void {
    const playing = this.source;
    this.source = null;
    this.analyser = null;
    try { playing?.stop(); } catch { /* already stopped */ }
  }
}
