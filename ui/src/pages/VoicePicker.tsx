// Which voice XENIO speaks with (issue 1): press Play to hear one, choose it, and it is used from the next reply on.
import { ChevronDown, Loader2, Play, Square } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { UiSettings, VoiceInfo } from "../api/types";
import { useApp } from "../state/context";
import { Speaker } from "../voice/audio";

const GROUPS = [["af", "American, female"], ["am", "American, male"], ["bf", "British, female"], ["bm", "British, male"]] as const;
const LINE = "Hi, I'm XENIO. This is how I sound.";

/** "af_heart" is called Heart. */
export const nameOf = (voice: string) => { const name = voice.split("_").slice(1).join(" ") || voice; return name.charAt(0).toUpperCase() + name.slice(1); };

export function VoicePicker({ settings, voice, save }: { settings: UiSettings; voice: VoiceInfo; save: (changes: Partial<UiSettings>) => Promise<void> }) {
  const { app } = useApp();
  const speaker = useRef(new Speaker()), round = useRef(0);
  const [open, setOpen] = useState(false);
  const [sample, setSample] = useState<{ of: string; plays: boolean } | null>(null);
  const [error, setError] = useState("");
  useEffect(() => { const s = speaker.current; return () => { round.current++; s.stop(); }; }, []);
  const all = voice.voices ?? [], chosen = settings.voice || voice.default_voice || "";
  if (!all.length) return null;
  const kind = GROUPS.find(([id]) => chosen.startsWith(`${id}_`))?.[1];

  const play = async (of: string) => {
    const mine = ++round.current; // a second press stops it, and a press on another one takes its place
    speaker.current.stop();
    if (sample?.of === of) { setSample(null); return; }
    setError("");
    setSample({ of, plays: false });
    const over = () => { if (round.current === mine) setSample(null); };
    try {
      const wav = await app.api.speak(LINE, undefined, of);
      if (round.current !== mine) return;
      await speaker.current.play(wav, { onStart: () => { if (round.current === mine) setSample({ of, plays: true }); }, onEnd: over });
    } catch (e) {
      if (round.current === mine) setError(e instanceof Error ? e.message : String(e));
      over();
    }
  };
  const hear = ({ of }: { of: string }) => {
    const on = sample?.of === of;
    return (
      <button type="button" className="vp-play" aria-label={on ? `Stop ${nameOf(of)}` : `Hear ${nameOf(of)}`} onClick={() => void play(of)}>
        {!on ? <Play size={14} aria-hidden="true" /> : sample.plays ? <Square size={12} aria-hidden="true" /> : <Loader2 size={14} className="spin-when-motion" aria-hidden="true" />}
      </button>
    );
  };

  return (
    <div className="vp" role="group" aria-labelledby="vp-h">
      <div className="vp-now">
        {hear({ of: chosen })}
        <span><strong id="vp-h">XENIO's voice: {nameOf(chosen)}</strong>{kind && <span className="meta">{kind}</span>}</span>
        <button type="button" className="btn btn--secondary" aria-expanded={open} aria-controls="vp-all" onClick={() => setOpen(!open)}>{open ? "Close" : "Change voice"} <ChevronDown size={14} aria-hidden="true" className={open ? "vp-up" : ""} /></button>
      </div>
      {error && <p className="error-text" role="alert">{error}</p>}
      {open && <div id="vp-all" className="vp-all">
        {GROUPS.map(([id, title]) => {
          const some = all.filter((v) => v.startsWith(`${id}_`));
          return some.length > 0 && (
            <fieldset key={id}><legend>{title}</legend>
              <div className="vp-grid">{some.map((v) => (
                <div key={v} className={`vp-one ${v === chosen ? "is-on" : ""}`}>
                  <label><input type="radio" name="xenio-voice" value={v} checked={v === chosen} onChange={() => void save({ voice: v })} /> {nameOf(v)}</label>
                  {hear({ of: v })}
                </div>))}</div>
            </fieldset>
          );
        })}
        <p className="meta">Used from the next reply on, and on your phone too. Hindi and German replies keep their own voice.</p>
      </div>}
    </div>
  );
}
