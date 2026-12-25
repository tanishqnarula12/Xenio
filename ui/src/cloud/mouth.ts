// XENIO's voice while your Mac is away: the phone's own, so it costs no internet and starts at once. The page cannot hear that voice, so the
// figure moves by the words themselves: open sounds are loud, stops are quiet, and each word the phone reports sets the time right again.

const A_LETTER = 66, A_STOP = 260; // milliseconds, at the voice's normal pace
const STARTS_WITHIN = 3500, MADE_WITHIN = 26000; // a phone without a voice says nothing, not even that it failed. In the app your server makes the sound first

const loud = (c: string): number => (/[aeiouyàáâäèéêëìíîïòóôöùúûü\u0904-\u0914\u093e-\u094c]/i.test(c) ? 0.8 : /[\s.,!?;:।\-–]/.test(c) ? 0 : /[bdgjlmnrvwz\u0915-\u0939]/i.test(c) ? 0.42 : 0.2);

/** When each letter is said, from the start, in milliseconds. */
export function timing(text: string): number[] {
  let at = 0;
  return Array.from({ length: text.length }, (_, i) => { const now = at; at += /[.,!?;:।]/.test(text[i]!) ? A_STOP : A_LETTER; return now; });
}

/** The voice that fits the words: Hindi in its own letters is read by a Hindi voice, the rest by the one this phone uses for English. */
export function voiceFor<V extends Pick<SpeechSynthesisVoice, "lang" | "default" | "localService">>(text: string, voices: V[], own = navigator.language): { lang: string; voice: V | null } {
  const hindi = (text.match(/[\u0900-\u097f]/g)?.length ?? 0) > text.length / 4;
  const german = !hindi && /[äöüß]|\b(?:ich|nicht|und|ist|der|die|das)\b.*\b(?:ich|nicht|und|ist|der|die|das)\b/i.test(text);
  const wanted = hindi ? ["hi"] : german ? ["de"] : [own.startsWith("en") ? own : "en-IN", "en-IN", "en-GB", "en-US", "en"];
  const lang = (v: V) => v.lang.replace("_", "-").toLowerCase();
  for (const w of wanted) {
    const fits = voices.filter((v) => lang(v).startsWith(w.toLowerCase()));
    const best = fits.find((v) => v.default) ?? fits.find((v) => v.localService) ?? fits[0];
    if (best) return { lang: best.lang.replace("_", "-"), voice: best };
  }
  return { lang: hindi ? "hi-IN" : german ? "de-DE" : wanted[0]!, voice: null };
}

/** A long sentence, cut where one breathes: at a comma. */
function breaths(text: string): string[] {
  const out: string[] = [];
  while (text.length > 90) {
    const near = text.slice(0, 90), cut = Math.max(near.lastIndexOf(", "), near.lastIndexOf("; "), near.lastIndexOf(": "));
    if (cut < 30) break;
    out.push(text.slice(0, cut + 2));
    text = text.slice(cut + 2);
  }
  return [...out, text];
}

/** Short pieces: a phone stops in the middle of a long one. The first two are small, so that it is heard soon and goes on without a gap. The server cuts the same way (app/mail/aloud.py). */
export function pieces(text: string): string[] {
  const out: string[] = [];
  for (const part of (text.match(/[^.!?।\n]+[.!?।]*["”’)]*\s*|\n+/g) ?? []).flatMap(breaths)) {
    if (!part.trim()) continue;
    if (out.length && (out.at(-1)! + part).length < (out.length === 1 ? 70 : out.length === 2 ? 90 : 160)) out[out.length - 1] += part;
    else out.push(part);
  }
  return out.map((p) => p.trim());
}

export class Mouth {
  /** ``soon`` hears all that will be said: in the app your server then makes the next sound while this one plays. */
  constructor(private soon: ((pieces: string[]) => void) | null = null) {}
  private piece = "";
  private when: number[] = [];
  private from = 0; // performance.now() at the piece's first letter
  private turn = 0;
  private finish: (() => void) | null = null;

  private get synth(): SpeechSynthesis | null { return typeof speechSynthesis !== "undefined" && typeof SpeechSynthesisUtterance !== "undefined" ? speechSynthesis : null; }
  get possible(): boolean { return this.synth !== null; }

  /** Inside a tap: a phone lets a page speak later only when it was touched. */
  unlock(): void {
    const synth = this.synth;
    if (!synth) return;
    synth.getVoices(); // they are loaded when they are first asked for
    if (synth.speaking) return;
    const nothing = new SpeechSynthesisUtterance(" ");
    nothing.volume = 0;
    synth.speak(nothing);
  }

  level = (): number => {
    if (!this.piece) return 0;
    const at = performance.now() - this.from;
    let i = Math.min(this.when.length - 1, Math.max(0, Math.floor(at / A_LETTER)));
    while (i > 0 && this.when[i]! > at) i -= 1;
    return at > this.when.at(-1)! + 600 ? 0.12 : loud(this.piece[i] ?? " ");
  };

  /** Reads it aloud. Done when it was said, when it was stopped, or when this phone turns out to have no voice (then false). */
  async say(text: string): Promise<boolean> {
    this.stop();
    const synth = this.synth, mine = ++this.turn;
    if (!synth) return false;
    synth.cancel();
    const all = pieces(text);
    this.soon?.(all);
    for (const piece of all) {
      const ok = await new Promise<boolean>((resolve) => {
        const words = new SpeechSynthesisUtterance(piece), { lang, voice } = voiceFor(piece, synth.getVoices());
        let timer = window.setTimeout(() => end(false), this.soon ? MADE_WITHIN : STARTS_WITHIN);
        const end = (said: boolean) => { window.clearTimeout(timer); this.piece = ""; this.finish = null; resolve(said); };
        words.lang = lang;
        if (voice) words.voice = voice;
        words.rate = 1.05;
        words.onstart = () => {
          this.when = timing(piece);
          this.from = performance.now();
          this.piece = piece;
          window.clearTimeout(timer);
          timer = window.setTimeout(() => end(true), this.when.at(-1)! * 2 + 6000); // a phone that forgets to say that it is done
        };
        words.onboundary = (e) => { if (e.name !== "sentence" && this.when[e.charIndex] !== undefined) this.from = performance.now() - this.when[e.charIndex]!; };
        words.onend = () => end(true);
        words.onerror = () => end(false);
        this.finish = () => end(true);
        synth.speak(words);
      });
      if (mine !== this.turn) return true;
      if (!ok) return false;
    }
    return true;
  }

  stop(): void {
    this.turn += 1;
    this.synth?.cancel();
    this.finish?.();
  }
}
