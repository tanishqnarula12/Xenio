/** Speaking a message instead of typing it: each time you pause, what you said until then is written down, so the words come while you still talk.
 *  Nothing is sent. The pieces are transcribed side by side and handed over in the order in which they were said. */
import { encodeWav, Hush, LONGEST, type Mic, openMic, type Recording, type startRecording } from "../voice/audio";

export interface Dictation {
  /** 0..1, the microphone now */
  level: () => number;
  /** You are done: what is still being written down comes, then `done`. */
  stop: () => void;
  /** Nothing more comes. */
  cancel: () => void;
  /** the microphone is closed, by you or because nobody spoke any more */
  closed: Promise<void>;
  done: Promise<void>;
}

export interface DictateOptions {
  write: (sound: Blob) => Promise<string>;
  onWords: (text: string) => void;
  onProblem: (message: string) => void;
  mic?: Mic;
  now?: () => number;
}

/** Seconds of quiet that end a piece, seconds without a word that end it all, and the seconds of sound kept from before a word. */
export const PAUSE = 1.1, FORGOTTEN = 12, BEFORE = 0.45;
const SPOKEN = 0.22; // less than this was a cough or a chair

export async function dictate({ write, onWords, onProblem, mic: given, now = () => performance.now() }: DictateOptions): Promise<Dictation> {
  const mic = given ?? await openMic();
  const began = now(), ends = new Hush(PAUSE * 1000);
  let piece: Float32Array[] = [], first = 0, loudFor = 0, lastWord = 0, over = false, dropped = false;
  let line: Promise<void> = Promise.resolve();
  let close!: () => void, finish!: () => void;
  const closed = new Promise<void>((r) => { close = r; }), done = new Promise<void>((r) => { finish = r; });

  const cut = () => {
    const sound = piece, spoke = loudFor >= SPOKEN;
    piece = []; first = 0; loudFor = 0;
    if (!spoke) return;
    const wav = encodeWav(sound, mic.rate);
    const words = write(wav).catch(() => write(wav)).then((text) => text.trim(), (e: Error) => e); // a weak line gets a second chance
    line = line.then(async () => {
      const got = await words;
      if (dropped) return;
      if (got instanceof Error) onProblem(`One part could not be written down: ${got.message}`);
      else if (got) onWords(got);
    });
  };
  const end = (keep: boolean) => {
    if (over) return;
    over = true;
    mic.hear(null);
    if (!given) mic.close();
    if (keep) cut(); else dropped = true;
    close();
    void line.then(finish);
  };

  mic.hear((samples) => {
    const at = now() - began, seconds = samples.length / mic.rate;
    piece.push(samples);
    if (ends.loud(mic.level(), at, first > 0)) {
      first ||= Math.max(1, at);
      loudFor += seconds;
      lastWord = at;
    }
    if (first) { if (ends.over(first, at)) cut(); }
    else for (let kept = piece.reduce((n, x) => n + x.length, 0) / mic.rate; kept - piece[0]!.length / mic.rate > BEFORE; kept -= piece.shift()!.length / mic.rate); // silence is not sent
    if (at - lastWord > FORGOTTEN * 1000 || at > LONGEST * 1000) end(true);
  });
  return { level: () => (over ? 0 : mic.level()), stop: () => end(true), cancel: () => end(false), closed, done };
}

/** With the phone's own recorder, which gives one recording when you are done. */
export async function dictateWhole(recorder: typeof startRecording, options: Parameters<typeof startRecording>[0], { write, onWords, onProblem }: DictateOptions): Promise<Dictation> {
  const r: Recording = await recorder(options);
  let dropped = false;
  const closed = r.done.then(() => undefined, () => undefined);
  const done = r.done.then(async (sound) => {
    const text = sound && !dropped ? (await write(sound)).trim() : "";
    if (text && !dropped) onWords(text);
  }).catch((e: Error) => { if (!dropped) onProblem(e.message); });
  return { level: r.level, stop: r.stop, cancel: () => { dropped = true; r.cancel(); }, closed, done };
}

/** The new words behind what stands there. */
export const joined = (before: string, words: string): string => (before && !/\s$/.test(before) ? `${before} ${words}` : before + words);
