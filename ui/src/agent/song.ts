// The song that is playing, as the agent feels it: the bass, the beats and sixteen bands of the real sound, measured by XENIO
// Orb (native/orb/MusicTap.swift) and handed to this window about 30 times a second. Only numbers come: no sound is kept or
// sent. In the Android app the phone's own music is measured the same way (native/phone, Tune.java). Where it cannot be heard (a normal browser, or without the Screen & System Audio Recording permission) `heard` stays
// 0 and the bars only sway.

export const BANDS = 16;
const LOST_MS = 600; // no word from the listener for this long: it is not being heard

type Bridge = { messageHandlers?: { xenioMusic?: { postMessage: (on: boolean) => void } } };
type Phone = { tune?: (on: boolean) => void };
declare global {
  interface Window { xenioMusic?: (pump: number, beat: boolean, bands: number[]) => void }
}

export class Song {
  /** 0..1: the bass now, against the song's own loudest */
  pump = 0;
  /** 1 on a beat, gone in a quarter of a second */
  kick = 0;
  /** seconds since the last beat */
  since = 10;
  /** 0..1: whether it is really being heard */
  heard = 0;
  readonly bands = new Float32Array(BANDS);
  private readonly to = { pump: 0, bands: new Float32Array(BANDS) };
  private at = -Infinity;
  private beats = 0;

  /** A measurement has come. */
  take(pump: number, beat: boolean, bands: readonly number[], now: number): void {
    this.at = now;
    this.to.pump = pump;
    for (let i = 0; i < BANDS; i++) this.to.bands[i] = bands[i] ?? 0;
    if (beat) this.beats++;
  }

  /** Every frame: quick to rise, slower to fall, so a hit is a hit and nothing flickers. */
  feed(dt: number, now: number): void {
    const live = now - this.at < LOST_MS;
    const by = (rate: number) => 1 - Math.exp(-dt * rate);
    const toward = (from: number, to: number) => from + (to - from) * by(to > from ? 38 : 9);
    this.heard += ((live ? 1 : 0) - this.heard) * by(live ? 6 : 2.5);
    this.pump = toward(this.pump, live ? this.to.pump : 0);
    for (let i = 0; i < BANDS; i++) this.bands[i] = toward(this.bands[i]!, live ? this.to.bands[i]! : 0);
    this.since += dt;
    this.kick *= Math.exp(-dt / 0.16);
    if (this.beats) {
      this.beats = 0;
      this.kick = 1;
      this.since = 0;
    }
  }
}

/** Listens for as long as Home is really on screen; returns how to stop. */
export function followSong(song: Song): () => void {
  const line = (window.webkit as Bridge | undefined)?.messageHandlers?.xenioMusic;
  const phone = (window as { XenioApp?: Phone }).XenioApp;
  const tell = (on: boolean) => { line?.postMessage(on); phone?.tune?.(on); };
  const receive = (pump: number, beat: boolean, bands: number[]) => song.take(pump, beat, bands, performance.now());
  window.xenioMusic = receive;
  const ask = () => tell(!document.hidden);
  const leave = () => tell(false);
  ask();
  document.addEventListener("visibilitychange", ask);
  window.addEventListener("pagehide", leave);
  return () => {
    document.removeEventListener("visibilitychange", ask);
    window.removeEventListener("pagehide", leave);
    if (window.xenioMusic === receive) delete window.xenioMusic;
    leave();
  };
}
