// The voice as the figure feels it. The loudness is always the real one (the microphone, XENIO's voice, the arriving
// words); this only fits it to the voice and the room it is in, so a soft speaker moves the figure as much as a loud one,
// and a humming fan does not move it at all.

/** Below this the loudest thing heard is still treated as quiet, so silence is never blown up into a voice. */
const QUIET_PEAK = 0.2;
const FLOOR_MAX = 0.14;
const GATE = 0.015;

export class Voice {
  /** 0..1: quick to rise, slower to fall, so speech is pulses and not flicker */
  loud = 0;
  /** jumps to 1 on each syllable and dies away in a fifth of a second */
  beat = 0;
  /** the beat, softened: for anything heavy that should follow it, like the head */
  sway = 0;
  private peak = QUIET_PEAK;
  private floor = 0;
  private slow = 0;
  private sinceBeat = 1;
  private armed = true; // one beat for one rise: a held sound is not a row of syllables

  feed(level: number, dt: number): void {
    const raw = Math.max(0, Math.min(1, level || 0));
    const by = (rate: number) => 1 - Math.exp(-dt * rate);
    this.floor = Math.min(FLOOR_MAX, this.floor + (raw - this.floor) * by(raw < this.floor ? 10 : 0.2));
    this.peak += (Math.max(raw, QUIET_PEAK) - this.peak) * by(raw > this.peak ? 14 : 0.2);
    const heard = Math.max(0, Math.min(1, (raw - this.floor - GATE) / Math.max(0.08, this.peak - this.floor - GATE))) ** 0.8;
    this.loud += (heard - this.loud) * by(heard > this.loud ? 30 : 9);
    this.slow += (this.loud - this.slow) * by(6);
    this.sinceBeat += dt;
    this.beat *= Math.exp(-dt / 0.2);
    const rise = this.loud - this.slow;
    if (rise < 0.04) this.armed = true;
    if (rise > 0.16 && this.armed && this.sinceBeat > 0.12) {
      this.armed = false;
      this.beat = 1;
      this.sinceBeat = 0;
    }
    this.sway += (this.beat - this.sway) * by(14);
  }
}
