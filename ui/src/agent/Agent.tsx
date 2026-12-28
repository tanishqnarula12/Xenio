import { useEffect, useRef, useState } from "react";
import type { OrbState } from "../api/types";
import { useAgain } from "../orb/again";
import { AgentEngine } from "./engine";
import type { AgentLook } from "./look";
import { followSong, Song } from "./song";

interface AgentProps {
  /** the phase, for tests and styles; `look` is what it looks like */
  state: OrbState;
  label: string;
  look: AgentLook;
  reducedMotion: boolean;
  detail?: "auto" | "low" | "high";
  /** real loudness, 0..1 (the microphone, XENIO's voice, the arriving words); null is silence */
  level?: (() => number) | null;
  /** its share of the box it stands in */
  size?: number;
  /** goes up by one each time it should answer with a ripple (the talk button pressed) */
  tap?: number;
  /** a song is playing on the Mac: it is listened to, and its beats move the figure */
  music?: boolean;
  /** Ultra effort: its grains stand in line */
  ultra?: boolean;
  /** each frame while that song is heard: how strong its bass is, and its last beat, both 0..1 */
  onPulse?: (bass: number, beat: number) => void;
}

/** XENIO's agent on Home: a figure made of light that shows the phase it is in. The words beside it say the same thing,
 *  so nothing depends on seeing it. The floating orb over your apps is orb/Orb.tsx, and stays the orb. */
export function Agent({ state, label, look, reducedMotion, detail = "auto", level = null, size = 1, tap = 0, music = false, ultra = false, onPulse }: AgentProps) {
  const box = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement | null>(null);
  const engine = useRef<AgentEngine | null>(null);
  const song = useRef<Song | null>(null);
  const measured = useRef<(() => void) | null>(null);
  const [drawable, setDrawable] = useState(true);
  const [life, lost] = useAgain();
  const now = useRef({ look, level, size, ultra, onPulse });
  now.current = { look, level, size, ultra, onPulse };

  useEffect(() => {
    const host = box.current;
    if (!host) return;
    // a canvas of its own for each engine: a canvas whose drawing context was given back cannot get another
    const el = document.createElement("canvas");
    el.className = "agent-figure__canvas";
    el.setAttribute("aria-hidden", "true");
    host.appendChild(el);
    canvas.current = el;
    const grains = detail === "low" || window.innerWidth < 640 ? 30000 : detail === "high" ? 90000 : 70000;
    // the light behind the figure swells with the voice too: only transform and opacity, so it costs no layout or paint
    const glow = document.createElement("div");
    glow.className = "agent-figure__glow";
    glow.setAttribute("aria-hidden", "true");
    host.prepend(glow);
    let lit = -1;
    let still = true;
    const onVoice = (loud: number, beat: number) => {
      const s = song.current, felt = s && s.heard > 0.02 ? s.heard : 0;
      if (now.current.onPulse && (felt || !still)) { now.current.onPulse(felt && s!.pump * felt, felt && s!.kick * felt); still = !felt; }
      const next = Math.round((loud * 0.8 + loud * beat * 0.2) * 100) / 100;
      if (next === lit) return;
      lit = next;
      glow.style.opacity = String(next);
      glow.style.transform = `scale(${0.82 + next * 0.3})`;
    };
    const made = AgentEngine.create(el, { reduced: reducedMotion, grains, onVoice, onLost: lost });
    engine.current = made;
    setDrawable(made !== null);
    if (life && !made) lost(); // not yet: later once more
    const above = () => Math.max(0, el.clientHeight - host.clientHeight); // how far the canvas reaches over the box (app.css)
    const measure = () => made?.resize(host.clientWidth, host.clientHeight, now.current.size, above());
    made?.show(now.current.look);
    made?.listen(now.current.level);
    made?.dance(song.current);
    made?.settle(now.current.ultra);
    measured.current = measure;
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(host);
    // it looks at the pointer wherever it is in the window, and forgets it when it leaves
    const onMove = (e: PointerEvent) => {
      if (e.pointerType === "touch") return; // on a phone it stays as it is: it does not follow the finger (2026-12-22, the user's choice)
      const r = el.getBoundingClientRect();
      made?.look({ x: e.clientX - r.left, y: e.clientY - r.top });
    };
    const onOut = () => made?.look(null);
    window.addEventListener("pointermove", onMove, { passive: true });
    document.documentElement.addEventListener("pointerleave", onOut);
    window.addEventListener("blur", onOut);
    return () => {
      observer.disconnect();
      window.removeEventListener("pointermove", onMove);
      document.documentElement.removeEventListener("pointerleave", onOut);
      window.removeEventListener("blur", onOut);
      made?.destroy();
      el.remove();
      glow.remove();
      engine.current = null;
    };
  }, [reducedMotion, detail, life, lost]);

  useEffect(() => { engine.current?.show(look); }, [look]);
  useEffect(() => { engine.current?.listen(level); }, [level]);
  useEffect(() => { engine.current?.settle(ultra); }, [ultra]);
  useEffect(() => {
    if (!music || reducedMotion) return;
    song.current ??= new Song();
    engine.current?.dance(song.current);
    return followSong(song.current); // the last bars die away by themselves
  }, [music, reducedMotion]);
  useEffect(() => { measured.current?.(); }, [size]);
  useEffect(() => { if (tap) engine.current?.ripple(1); }, [tap]);

  return (
    <div className={`agent-figure ${drawable ? "" : "agent-figure--still"}`} ref={box} role="img" aria-label={`XENIO: ${label}`}
      data-state={state} data-figure={look.figure}
      onPointerDown={() => { engine.current?.knock(); engine.current?.ripple(1.2); }} />
  );
}
