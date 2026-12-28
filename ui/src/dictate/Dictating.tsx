import { useEffect, useLayoutEffect, useRef, type RefObject } from "react";
import { useReducedMotion } from "../motion/motion";
import { Mound } from "./mound";
import type { DictationPhase, Said } from "./useDictation";

const EACH = 0.05; // seconds between two words of a piece

/** What you see in the message box while you speak: the heap at its foot, and your words as they settle. The words themselves stand in the box below it. */
export function Dictating({ phase, said, level, input }: { phase: DictationPhase; said: Said; level: () => number; input: RefObject<HTMLTextAreaElement | null> }) {
  const still = useReducedMotion();
  const canvas = useRef<HTMLCanvasElement>(null), words = useRef<HTMLDivElement>(null), mound = useRef<Mound | null>(null);
  const flown = useRef(said.pieces.length);
  useEffect(() => {
    const el = canvas.current!;
    const m = mound.current = new Mound(el, level, still);
    const watch = typeof ResizeObserver === "function" ? new ResizeObserver(() => m.size()) : null;
    watch?.observe(el);
    return () => { watch?.disconnect(); m.stop(); };
  }, [level, still]);
  useEffect(() => { if (mound.current) mound.current.phase = phase === "off" ? "gone" : phase === "writing" ? "writing" : "open"; }, [phase]);
  useLayoutEffect(() => {
    const box = words.current!, from = input.current;
    if (from) { from.scrollTop = from.scrollHeight; box.scrollTop = from.scrollTop; box.style.maxHeight = `${from.clientHeight}px`; }
    if (said.pieces.length <= flown.current) { flown.current = said.pieces.length; return; }
    flown.current = said.pieces.length;
    const at = canvas.current!.getBoundingClientRect();
    mound.current?.fly([...box.querySelectorAll<HTMLElement>(`[data-piece="${said.pieces.length - 1}"]`)].map((w, i) => {
      const r = w.getBoundingClientRect();
      return { x: r.left - at.left, y: r.top - at.top, width: r.width, height: r.height, after: i * EACH };
    }));
  }, [said, input]);
  return (
    <>
      <canvas ref={canvas} className="dictate__heap" aria-hidden="true" />
      <div ref={words} className="dictate__words" aria-hidden="true">
        {said.before}
        {said.pieces.map((piece, p) => (
          <span key={p}>{(p || said.before) && !(p === 0 && /\s$/.test(said.before)) ? " " : ""}{piece.split(/ +/).map((w, i) => (
            <span key={i}>{i > 0 && " "}<i data-piece={p} style={{ animationDelay: `${(still ? 0 : 0.3) + i * EACH}s` }}>{w}</i></span>))}</span>
        ))}
      </div>
    </>
  );
}
