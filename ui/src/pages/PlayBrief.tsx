/** "Play brief": the daily brief read out on XENIO's own voice, played in this page. Bars move while it speaks.
 * Used on Today and on Home. */
import { Pause, Play } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useApp, useAppState } from "../state/context";
import { Speaker } from "../voice/audio";

export function PlayBrief({ text, auto, compact = false }: { text: string; auto: boolean; compact?: boolean }) {
  const { app } = useApp();
  const speaker = useRef(new Speaker());
  const [state, setState] = useState<"idle" | "loading" | "playing">("idle");
  const [error, setError] = useState("");
  const play = async () => {
    if (state !== "idle") { speaker.current.stop(); setState("idle"); return; }
    setError("");
    setState("loading");
    try {
      const wav = await app.api.speak(text);
      await speaker.current.play(wav, { onStart: () => setState("playing"), onEnd: () => setState("idle") });
    } catch (e) {
      setState("idle");
      setError(e instanceof Error ? e.message : String(e));
    }
  };
  useEffect(() => () => speaker.current.stop(), []);
  // XENIO started talking (a reply, a reminder): the page stops, so two voices never play at once (2026-12-16)
  // Only a start counts: pressing Play while XENIO talks quiets XENIO (the server hushes it), not the page.
  const talking = useAppState((s) => s.assistant?.state === "SPEAKING");
  const wasTalking = useRef(talking);
  useEffect(() => {
    const started = talking && !wasTalking.current;
    wasTalking.current = talking;
    if (started && state === "playing") { speaker.current.stop(); setState("idle"); }
  }, [talking, state]);
  return (
    <div className="td-play-wrap">
      <button type="button" className={`td-play is-${state} ${auto ? "td-play--hint" : ""} ${compact ? "td-play--compact" : ""}`} onClick={() => void play()}
        aria-label={state === "idle" ? "Read the brief out loud" : "Stop reading"}>
        <span className="td-play__icon">{state === "idle" ? <Play size={16} aria-hidden="true" /> : <Pause size={16} aria-hidden="true" />}</span>
        <span className="td-play__bars" aria-hidden="true">{[0, 1, 2, 3, 4].map((i) => <i key={i} style={{ animationDelay: `${i * 0.11}s` }} />)}</span>
        <span>{state === "loading" ? "Getting ready…" : state === "playing" ? "Listening" : "Play brief"}</span>
      </button>
      {error && <span className="td-play__err" role="alert">{error}</span>}
    </div>
  );
}

