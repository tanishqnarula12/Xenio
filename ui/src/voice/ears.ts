// "Hey XENIO" on the phone. The page keeps the microphone open while it is on screen, and only when there is a sound does it
// send that sound to your own Mac, which checks it with the same ears it has itself (app/ui/remote.py, hear). Nothing is kept.

import { openMic, toPcm, type Mic } from "./audio";

const BEFORE = 0.6; // seconds kept from before a sound began: "Hey" is quiet
const AFTER = 0.9; // and sent after it ended: the last syllable is only sure once it is over
const PIECE = 0.24;
const BACKLOG = 3; // on a slow line, only the newest of it is worth sending
const HEARD = 2; // of what was said up to now, kept for the recording that follows

export type Hear = (pcm: Int16Array<ArrayBuffer>, fresh: boolean) => Promise<{ wake: boolean }>;
const seconds = (chunks: Float32Array[], rate: number) => chunks.reduce((n, c) => n + c.length, 0) / rate;
const loudness = (s: Float32Array) => { let sum = 0; for (const v of s) sum += v * v; return Math.min(1, Math.sqrt(sum / s.length) * 9); };

export class Ears {
  mic: Mic | null = null;
  private opening: Promise<void> | null = null;
  private wanted = false;
  private paused = false;
  private recent: Float32Array[] = []; // the last moments, sent or not
  private waiting: Float32Array[] = []; // to be sent
  private floor = 1;
  private quiet = Infinity; // seconds since the last sound
  private fresh = true;
  private sending = false;
  private round = 0; // an answer from before a pause means nothing any more
  private failedUntil = 0;

  constructor(private hear: Hear, private onWake: (before: Float32Array[]) => void, private open: typeof openMic = openMic) {}

  /** Must be allowed the microphone (or inside a tap, where the phone may ask you). */
  start(): Promise<void> {
    this.wanted = true;
    if (this.mic?.live()) return Promise.resolve();
    this.opening ??= this.begin().finally(() => { this.opening = null; });
    return this.opening;
  }

  private async begin(): Promise<void> {
    this.mic?.close();
    this.mic = null;
    // no echo cancelling: it would turn an Android phone to call mode, and music on it to call quality
    const mic = await this.open({ echoCancellation: false, noiseSuppression: true, autoGainControl: true });
    if (!this.wanted) { mic.close(); return; }
    this.mic = mic;
    this.forget();
    if (!this.paused) mic.hear((s) => this.heard(s));
    void this.hear(new Int16Array(0), true).catch(() => undefined); // the Mac gets its ears ready before the first word
  }

  stop(): void {
    this.wanted = false;
    this.round += 1;
    this.mic?.close();
    this.mic = null;
  }

  /** While you are being recorded or XENIO speaks: the microphone stays, nobody listens for the name. */
  pause(on: boolean): void {
    if (this.paused === on) return;
    this.paused = on;
    this.round += 1;
    this.forget();
    if (!on) this.mic?.hear((s) => this.heard(s));
    // paused: whoever records next takes the sound over; until then it is dropped in heard()
  }

  private forget(): void {
    this.recent = []; this.waiting = []; this.quiet = Infinity; this.fresh = true;
  }

  private heard(samples: Float32Array): void {
    const mic = this.mic;
    if (!mic || this.paused) return;
    this.recent.push(samples);
    while (seconds(this.recent, mic.rate) > HEARD) this.recent.shift();
    const level = loudness(samples), long = samples.length / mic.rate;
    this.floor = Math.min(level, this.floor * 1.01 + 0.0003);
    const loud = level > Math.max(0.03, Math.min(0.25, this.floor * 1.8));
    const was = this.quiet;
    this.quiet = loud ? 0 : this.quiet + long;
    if (this.quiet > AFTER) { if (was <= AFTER) this.flush(true); return; }
    if (was > AFTER) { // a sound begins; what was said before it is not part of it
      this.fresh = true;
      let n = this.recent.length;
      while (n > 0 && seconds(this.recent.slice(n - 1), mic.rate) <= BEFORE) n -= 1;
      this.recent = this.recent.slice(Math.min(n, this.recent.length - 1));
      this.waiting = this.recent.slice();
    } else this.waiting.push(samples);
    while (seconds(this.waiting, mic.rate) > BACKLOG) this.waiting.shift();
    this.flush(false);
  }

  private flush(all: boolean): void {
    const mic = this.mic;
    if (!mic || this.sending || !this.waiting.length || performance.now() < this.failedUntil) return;
    if (!all && seconds(this.waiting, mic.rate) < PIECE) return;
    const pcm = toPcm(this.waiting, mic.rate), fresh = this.fresh, round = this.round;
    this.waiting = [];
    this.fresh = false;
    this.sending = true;
    this.hear(pcm, fresh).then(
      ({ wake }) => { this.sending = false; if (round !== this.round) return; if (wake) this.onWake(this.recent.slice()); else this.flush(this.quiet > AFTER); },
      () => { this.sending = false; this.fresh = true; this.failedUntil = performance.now() + 2000; });
  }
}
