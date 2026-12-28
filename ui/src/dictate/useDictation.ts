import { useCallback, useEffect, useRef, useState } from "react";
import { useApp } from "../state/context";
import { unlockAudio } from "../voice/audio";
import { type Dictation, dictate, dictateWhole, joined } from "./dictation";

export type DictationPhase = "off" | "starting" | "open" | "writing";
/** What stood in the box before, and each piece as it came. */
export interface Said { before: string; pieces: string[] }

/** Speaking into the message box. ``text`` and ``put`` are the box's own words. */
export function useDictation(text: string, put: (text: string) => void) {
  const { app } = useApp();
  const [phase, setPhase] = useState<DictationPhase>("off");
  const [said, setSaid] = useState<Said>({ before: "", pieces: [] });
  const [problem, setProblem] = useState<string | null>(null);
  const [seconds, setSeconds] = useState(0);
  const live = useRef<Dictation | null>(null);
  const turn = useRef(0); // a microphone that opens after you gave up is closed again
  const box = useRef({ text, put });
  box.current = { text, put };
  const start0 = useRef("");

  const hold = useCallback((on: boolean) => { if (!app.phone) void app.api.voiceDictating(on).catch(() => {}); }, [app]);

  const start = useCallback(async () => {
    const mine = ++turn.current;
    setProblem(null);
    setPhase("starting");
    start0.current = box.current.text;
    setSaid({ before: box.current.text, pieces: [] });
    app.stopSpeaking();
    void unlockAudio();
    const options = {
      write: async (sound: Blob) => (await app.api.transcribe(sound)).text,
      onWords: (words: string) => {
        if (mine !== turn.current) return;
        const before = box.current.text, next = joined(before, words);
        box.current.text = next; // two pieces may come at once
        box.current.put(next);
        setSaid((s) => (joined(s.before, s.pieces.reduce(joined, "")).trimEnd() === before.trimEnd() ? { ...s, pieces: [...s.pieces, words] } : { before, pieces: [words] })); // you typed meanwhile
      },
      onProblem: (message: string) => { if (mine === turn.current) setProblem(message); },
    };
    try {
      const mic = app.openMic?.() ?? undefined;
      hold(true);
      const d = app.phone ? await dictateWhole(app.recorder, { small: true, ...(mic ? { mic } : {}) }, options) : await dictate({ ...options, mic });
      if (mine !== turn.current) { d.cancel(); return; }
      live.current = d;
      setSeconds(0);
      setPhase("open");
      void d.closed.then(() => { hold(false); if (mine === turn.current) setPhase("writing"); });
      void d.done.then(() => { if (mine === turn.current) { live.current = null; setPhase("off"); } });
    } catch (e) {
      hold(false);
      if (mine !== turn.current) return;
      setProblem((e as Error).message);
      setPhase("off");
    }
  }, [app, hold]);

  /** Resolves once every word stands in the box. */
  const finish = useCallback(async () => { const d = live.current; d?.stop(); await d?.done; }, []);
  /** Away with it: the box is as it was before you spoke. */
  const cancel = useCallback(() => {
    turn.current++;
    live.current?.cancel();
    live.current = null;
    setPhase("off");
    setProblem(null);
    box.current.put(start0.current);
  }, []);

  useEffect(() => {
    if (phase !== "open") return;
    const began = Date.now(), id = window.setInterval(() => setSeconds(Math.floor((Date.now() - began) / 1000)), 250);
    return () => window.clearInterval(id);
  }, [phase]);
  useEffect(() => () => { turn.current++; live.current?.cancel(); }, []);
  const level = useCallback(() => live.current?.level() ?? 0, []);
  return { phase, on: phase !== "off", said, problem, seconds, start, finish, cancel, level };
}
