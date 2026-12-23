import { useEffect, useRef } from "react";
import { Voice } from "../agent/voice";

const BARS = [0.55, 0.85, 1, 0.75, 0.5];

/** The voice in the talk button: five bars that stand as high as it is loud, the newest sound in the middle. Quiet is a
 *  row of dots, so it never looks as if it heard something it did not. */
export function VoiceBars({ level, reduced }: { level: (() => number) | null; reduced: boolean }) {
  const root = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    if (!level || reduced) return;
    const voice = new Voice();
    const past = new Array<number>(16).fill(0);
    let last = performance.now(), id = 0;
    const tick = (now: number) => {
      voice.feed(level(), Math.min(0.05, (now - last) / 1000));
      last = now;
      past.pop();
      past.unshift(voice.loud);
      const bars = root.current?.children;
      if (bars) BARS.forEach((tall, i) => { (bars[i] as HTMLElement).style.transform = `scaleY(${(0.16 + 0.84 * tall * past[Math.abs(i - 2) * 5]!).toFixed(3)})`; });
      id = requestAnimationFrame(tick);
    };
    id = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(id);
  }, [level, reduced]);
  return <span className="voice-bars" ref={root} aria-hidden="true">{BARS.map((_, i) => <i key={i} />)}</span>;
}
