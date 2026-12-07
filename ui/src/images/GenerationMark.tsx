import { useEffect, useRef } from "react";
import { useReducedMotion } from "../motion/motion";

/**
 * A picture being made, as a field of dots (2026-12-07: "try something else for generation like something actually cool").
 * The idea of a dot field comes from Be UI's "Image Generation" (beui.dev, found on 21st.dev); this is XENIO's own
 * canvas version, in its colours and with no motion library.
 *
 * - While it is made, a ripple runs out from the middle over the dots, quicker at each real stage (2026-12-08: the user
 *   kept only this; no glow that wanders or follows the pointer). A click sends a ripple out from where it landed. It says nothing about how far along the work is: the provider does not report that.
 * - When the picture arrives (``reveal``), every dot takes the colour of the picture where it sits and grows until the
 *   dots become the picture; ``onRevealed`` then lets the sharp picture take over.
 * - For reduced motion: one still frame, and no reveal.
 */

const GAP = 11;
const PALETTE: [number, number, number][] = [[111, 157, 255], [181, 140, 255], [111, 227, 212]];
const SPEED: Record<string, number> = { preparing: 0.35, sending: 0.6, generating: 0.85, receiving: 1.6 };
const REVEAL_MS = 900;
const TAP_MS = 1600;

function mix(a: number[], b: number[], t: number): number[] {
  return [a[0]! + (b[0]! - a[0]!) * t, a[1]! + (b[1]! - a[1]!) * t, a[2]! + (b[2]! - a[2]!) * t];
}

function tint(x: number, y: number, w: number, h: number): number[] {
  const t = (x / Math.max(1, w)) * 0.6 + (y / Math.max(1, h)) * 0.4;  // blue at the top left, violet, then teal
  return t < 0.5 ? mix(PALETTE[0]!, PALETTE[1]!, t * 2) : mix(PALETTE[1]!, PALETTE[2]!, (t - 0.5) * 2);
}

/** The picture, one colour per dot. Null when it cannot be read (it then simply fades in). */
function sample(url: string, columns: number, rows: number): Promise<Uint8ClampedArray | null> {
  return new Promise((done) => {
    const img = new Image();
    img.onload = () => {
      try {
        const c = document.createElement("canvas");
        c.width = columns; c.height = rows;
        const g = c.getContext("2d");
        if (!g) return done(null);
        g.drawImage(img, 0, 0, columns, rows);
        done(g.getImageData(0, 0, columns, rows).data);
      } catch { done(null); }
    };
    img.onerror = () => done(null);
    img.src = url;
  });
}

export function GenerationMark({ state, reveal, onRevealed }: { state: string; reveal?: string | null; onRevealed?: () => void }) {
  const reduced = useReducedMotion();
  const canvas = useRef<HTMLCanvasElement>(null);
  const stateRef = useRef(state);
  stateRef.current = state;
  const revealed = useRef(onRevealed);
  revealed.current = onRevealed;

  useEffect(() => {
    const el = canvas.current;
    let g: CanvasRenderingContext2D | null = null;
    try { g = el?.getContext("2d") ?? null; } catch { g = null; }  // none in tests
    if (!el || !g) { if (reveal) revealed.current?.(); return; }
    const ctx = g;
    let frame = 0, width = 0, height = 0, columns = 0, rows = 0, offX = 0, offY = 0;
    let picture: Uint8ClampedArray | null = null;
    let taps: { x: number; y: number; at: number }[] = [];  // ripples from where it was clicked (2026-12-08)
    let revealStart = 0;

    const size = () => {
      const box = el.getBoundingClientRect();
      width = box.width || 300; height = box.height || 300;
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      el.width = Math.round(width * dpr); el.height = Math.round(height * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      columns = Math.ceil(width / GAP) + 1; rows = Math.ceil(height / GAP) + 1;
      offX = (width - (columns - 1) * GAP) / 2; offY = (height - (rows - 1) * GAP) / 2;
    };

    const draw = (now: number) => {
      const t = now / 1000;
      ctx.clearRect(0, 0, width, height);
      const speed = SPEED[stateRef.current] ?? 0.8;
      const far = Math.hypot(width, height) / 2;
      const ring = ((t * speed * 0.45) % 1.25) * far;  // a ripple from the middle, then a pause
      const p = revealStart ? Math.min(1, (now - revealStart) / REVEAL_MS) : 0;
      taps = taps.filter((tap) => now - tap.at < TAP_MS);
      const grow = 1 - Math.pow(1 - p, 3);  // ease out

      for (let r = 0; r < rows; r += 1) {
        for (let c = 0; c < columns; c += 1) {
          const ax = offX + c * GAP, ay = offY + r * GAP;
          const dx = ax - width / 2, dy = ay - height / 2;
          const d = Math.hypot(dx, dy);
          const wave = Math.exp(-((d - ring) ** 2) / 420) + Math.exp(-((d - ring + 46) ** 2) / 300) * 0.3;  // the ring, and a faint one behind it
          let tapWave = 0;
          for (const tap of taps) {  // a ring from the click, fading as it spreads
            const age = (now - tap.at) / TAP_MS;
            const from = Math.hypot(ax - tap.x, ay - tap.y);
            tapWave += Math.exp(-((from - age * far * 1.4) ** 2) / 380) * (1 - age);
          }
          const lift = Math.min(1, wave + tapWave);
          const push = lift * 5;  // dots lean outward as the ring passes
          const x = ax + (d ? (dx / d) * push : 0), y = ay + (d ? (dy / d) * push : 0);
          let colour = mix([150, 156, 168], tint(ax, ay, width, height), lift);
          let alpha = 0.14 + lift * 0.8;
          let radius = 0.7 + lift * 1.5;
          if (picture && revealStart) {  // every dot becomes the picture where it sits
            const i = (Math.min(rows - 1, r) * columns + Math.min(columns - 1, c)) * 4;
            colour = mix(colour, [picture[i]!, picture[i + 1]!, picture[i + 2]!], grow);
            alpha = alpha + (1 - alpha) * grow;
            radius = radius + (GAP * 0.72 - radius) * grow;
          }
          ctx.fillStyle = `rgba(${colour[0]! | 0}, ${colour[1]! | 0}, ${colour[2]! | 0}, ${alpha})`;
          ctx.beginPath();
          ctx.arc(revealStart ? ax + (x - ax) * (1 - grow) : x, revealStart ? ay + (y - ay) * (1 - grow) : y, radius, 0, Math.PI * 2);
          ctx.fill();
        }
      }
      if (revealStart && p >= 1) { running = false; revealed.current?.(); return; }
      running = !reduced;
      if (running) frame = requestAnimationFrame(draw);
    };

    size();
    let running = false;
    // a new size wipes the canvas: draw it again at once (with reduced motion no next frame comes to do it)
    const watch = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(() => { size(); if (!running) draw(performance.now()); });
    watch?.observe(el);
    let gone = false;
    if (reveal && !reduced) {
      void sample(reveal, columns, rows).then((data) => {
        if (gone) return;
        if (!data) { revealed.current?.(); return; }
        picture = data; revealStart = performance.now();
      });
    } else if (reveal) revealed.current?.();
    const frameEl = el.closest(".image-frame") ?? el;
    const tap = (e: Event) => {
      const pe = e as PointerEvent;
      if (revealStart || (pe.target as Element | null)?.closest?.("button")) return;  // Cancel stays Cancel
      const box = el.getBoundingClientRect();
      taps = [...taps, { x: pe.clientX - box.left, y: pe.clientY - box.top, at: performance.now() }].slice(-6);
    };
    if (!reduced) frameEl.addEventListener("pointerdown", tap);
    draw(performance.now());
    return () => {
      gone = true;
      cancelAnimationFrame(frame);
      watch?.disconnect();
      frameEl.removeEventListener("pointerdown", tap);
    };
  }, [reduced, reveal]);

  return (
    <div className={`genmark genmark--${state} ${reduced ? "genmark--still" : ""} ${reveal ? "genmark--revealing" : ""}`} aria-hidden="true">
      <canvas ref={canvas} className="genmark__dots" />
    </div>
  );
}
