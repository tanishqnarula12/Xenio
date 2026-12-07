import { useEffect, useRef, useState } from "react";

/**
 * An answer is written out word by word, the way ChatGPT and Claude show one (2026-12-07: "everything is coming up in one
 * way and making it look sluggish"). The model sends its text in bursts, sometimes all of it at once; the screen reveals
 * what has arrived at a steady pace that speeds up when much is waiting, so it never lags far behind and never jumps.
 *
 * The live reply and the finished message share one place per turn: when the answer is done, the finished message goes on
 * from the same word instead of starting over or appearing whole.
 */

const shownByTurn = new Map<string, number>();
const MIN_SPEED = 90;     // characters a second: a short "Hey! How can I help?" still reads as written
const MAX_SPEED = 1800;   // a long answer that arrived at once is written out in about a second or two
const CATCH_UP = 2.5;     // the speed grows with what is waiting

function reducedMotion(): boolean {
  if (typeof window === "undefined") return true;
  if (document.documentElement.dataset.motion === "reduced") return true;
  return typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

/** The end of a word at or after ``at``: never half a word on screen. */
function wordEnd(text: string, at: number): number {
  if (at >= text.length) return text.length;
  const rest = /\s/.exec(text.slice(at, at + 40));
  return rest ? at + rest.index : Math.min(text.length, at + 40);
}

/** How much of ``text`` to show now. ``on`` false: all of it at once (an answer that was already there). */
export function useReveal(text: string, turn: string, on: boolean): string {
  const [count, setCount] = useState(() => (on && !reducedMotion() ? Math.min(shownByTurn.get(turn) ?? 0, text.length) : text.length));
  const target = useRef(text);
  target.current = text;
  const at = useRef(count);
  const running = useRef(false);

  useEffect(() => {
    if (!on || reducedMotion()) { at.current = text.length; setCount(text.length); return; }
    if (running.current || at.current >= text.length) return;
    running.current = true;
    let frame = 0;
    let last = performance.now();
    const step = (now: number) => {
      const dt = Math.min(0.05, (now - last) / 1000);
      last = now;
      const left = target.current.length - at.current;
      if (left <= 0) { running.current = false; return; }
      at.current = Math.min(target.current.length, at.current + Math.max(1, Math.min(MAX_SPEED, Math.max(MIN_SPEED, left * CATCH_UP)) * dt));
      shownByTurn.set(turn, at.current);
      setCount(at.current);
      frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
    return () => { cancelAnimationFrame(frame); running.current = false; };
  }, [text.length, turn, on]);  // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => () => { if (shownByTurn.size > 50) shownByTurn.clear(); }, []);
  return count >= text.length ? text : text.slice(0, wordEnd(text, Math.floor(count)));
}

/** Whether the reveal is still writing: the finished message's extras (sources, copy) wait for its words. */
export function revealing(shown: string, text: string): boolean {
  return shown.length < text.length;
}
