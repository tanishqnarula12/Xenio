/** How hard XENIO thinks, from Low to Ultra. The thumb goes with the finger and springs into a stop; the colour in the track grows with it. */
import { useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent, type MouseEvent, type PointerEvent } from "react";
import type { Effort } from "../api/types";
import { useReducedMotion } from "../motion/motion";
import { LAST, resist, restingStop, spring } from "./feel";

export const EFFORTS: readonly { id: Effort; name: string; says: string }[] = [
  { id: "low", name: "Low", says: "Quick, short answers." },
  { id: "medium", name: "Medium", says: "A good balance for most things." },
  { id: "high", name: "High", says: "Thinks longer before it answers." },
  { id: "extra", name: "Extra", says: "Thinks it through and checks the facts." },
  { id: "ultra", name: "Ultra", says: "Everything it has. Slow, and very careful." },
];
export const stopOf = (effort: Effort): number => Math.max(0, EFFORTS.findIndex((e) => e.id === effort));

const KEYS: Record<string, number> = { ArrowRight: 1, ArrowUp: 1, ArrowLeft: -1, ArrowDown: -1, PageUp: 1, PageDown: -1, Home: -LAST, End: LAST };

export function EffortSlider({ effort, onChange, onUltra }: {
  effort: Effort; onChange: (effort: Effort) => void; onUltra: () => void;
}) {
  const still = useReducedMotion();
  const track = useRef<HTMLDivElement>(null);
  const thumb = useRef<HTMLSpanElement>(null);
  const [stop, setStop] = useState(() => stopOf(effort));
  // everything that moves, outside React: it changes with every frame
  const at = useRef({ x: stopOf(effort) / LAST, v: 0, to: stopOf(effort) / LAST, lively: false, held: false, beside: false, grip: 0, finger: 0, pace: 0, seen: 0, stop: stopOf(effort), lit: effort === "ultra" });
  const told = useRef(onUltra);
  told.current = onUltra;

  /** Puts the thumb where it is, and says so when it passes a stop or reaches the end. */
  const show = () => {
    const s = at.current, bar = track.current;
    if (!bar || !thumb.current) return;
    const stretch = still ? 0 : Math.min(0.16, Math.abs(s.v) * 0.035);
    bar.style.setProperty("--at", String(resist(s.x)));
    thumb.current.style.transform = `translateX(${resist(s.x) * (bar.offsetWidth - bar.offsetHeight)}px) scale(${1 + stretch}, ${1 - stretch * 0.6})`;
    const near = Math.min(LAST, Math.max(0, Math.round(s.x * LAST)));
    if (near !== s.stop) {
      s.stop = near;
      setStop(near);
      if (!still) bar.querySelector(`[data-stop="${near}"]`)?.animate?.([{ transform: "scale(2.6)", opacity: 1 }, { transform: "scale(1)" }], { duration: 320, easing: "cubic-bezier(0.22, 1, 0.36, 1)" });
    }
    const top = s.x >= 0.985;
    if (top === s.lit) return;
    s.lit = top;
    if (top && !still) told.current();
  };

  useLayoutEffect(() => {
    if (!track.current) return;
    show();
    const watch = typeof ResizeObserver === "function" ? new ResizeObserver(show) : null;
    watch?.observe(track.current);
    if (still) return () => watch?.disconnect();
    let frame = 0, last = performance.now();
    const tick = (now: number) => {
      const dt = Math.min(0.05, (now - last) / 1000), s = at.current;
      last = now;
      if (s.held) { // one to one; a press beside the thumb brings it under the finger first
        const before = s.x;
        if (s.beside) s.grip *= Math.exp(-dt * 26);
        s.x = s.finger + s.grip;
        if (dt > 0) s.v += ((s.x - before) / dt - s.v) * 0.35;
      } else [s.x, s.v] = spring(s.x, s.v, s.to, dt, s.lively);
      show();
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => { cancelAnimationFrame(frame); watch?.disconnect(); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [still]);

  /** Off to a stop, by a key, a tap or a let-go; without motion it is simply there. */
  const go = (next: number, lively = false) => {
    const s = at.current;
    Object.assign(s, { held: false, to: next / LAST, lively });
    if (still) { s.x = s.to; s.v = 0; show(); }
    if (EFFORTS[next]!.id !== effort) onChange(EFFORTS[next]!.id);
  };
  useEffect(() => { // another model, or changed elsewhere
    const s = at.current;
    if (s.held || s.to === stopOf(effort) / LAST) return;
    Object.assign(s, { to: stopOf(effort) / LAST, lively: false });
    if (still) { s.x = s.to; show(); }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [effort]);

  const place = (e: PointerEvent) => {
    const box = track.current!.getBoundingClientRect();
    return (e.clientX - box.left - box.height / 2) / Math.max(1, box.width - box.height);
  };
  const down = (e: PointerEvent<HTMLDivElement>) => {
    if (e.button !== 0) return;
    e.currentTarget.setPointerCapture?.(e.pointerId);
    const s = at.current, p = place(e);
    Object.assign(s, { held: true, finger: p, grip: s.x - p, beside: Math.abs(s.x - p) > 0.07, pace: 0, seen: performance.now() });
    if (still) { s.x = p; show(); }
  };
  /** Dragging must not select the page's words (Safari paints them, and the light, blue); the slider still takes the keyboard. */
  const press = (e: MouseEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.currentTarget.focus({ preventScroll: true });
  };
  const move = (e: PointerEvent) => {
    const s = at.current;
    if (!s.held) return;
    const to = place(e), now = performance.now(), dt = Math.max(0.004, (now - s.seen) / 1000);
    s.pace += ((to - s.finger) / dt - s.pace) * 0.6;
    s.finger = to;
    s.seen = now;
    if (still) { s.x = s.finger; show(); }
  };
  const up = () => {
    const s = at.current;
    if (!s.held) return;
    const speed = still || performance.now() - s.seen > 90 ? 0 : Math.max(-6, Math.min(6, s.pace)); // held still before it was let go: no throw
    go(restingStop(still || s.beside ? s.finger : s.finger + s.grip, speed), Math.abs(speed) > 0.8);
  };
  const key = (e: KeyboardEvent) => {
    const by = KEYS[e.key];
    if (by === undefined) return;
    e.preventDefault();
    go(Math.min(LAST, Math.max(0, Math.round(at.current.to * LAST) + by)));
  };

  const now = EFFORTS[stop]!;
  return (
    <div className="effort" data-level={now.id}>
      <p className="effort__head">
        <span className="effort__title">Effort</span>
        <span className="effort__word" key={now.id} aria-hidden="true">{now.id === "ultra" && !still
          ? [...now.name].map((c, i) => <i key={i} style={{ animationDelay: `${i * 38}ms` }}>{c}</i>) : now.name}</span>
      </p>
      <p className="effort__says" key={`${now.id}-says`}>{now.says}</p>
      <div ref={track} className="effort__track" role="slider" tabIndex={0} aria-label="Effort" aria-valuemin={0} aria-valuemax={LAST} aria-valuenow={stop} aria-valuetext={now.name}
        onMouseDown={press} onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up} onLostPointerCapture={up} onKeyDown={key}>
        <span className="effort__fill" aria-hidden="true" />
        <span className="effort__stops" aria-hidden="true">{EFFORTS.map((e, i) => <i key={e.id} data-stop={i} data-passed={i <= stop ? "" : undefined} />)}</span>
        <span ref={thumb} className="effort__thumb" aria-hidden="true"><i /></span>
      </div>
      <p className="effort__ends" aria-hidden="true"><span>Faster</span><span>Smarter</span></p>
    </div>
  );
}
