import { useCallback, useEffect, useRef, useState } from "react";

const WAITS = [60, 1000, 4000, 15_000];

/** What is drawn on the graphics chip can be taken away at any time: the Mac slept, memory ran out, macOS started that part of itself again. The canvas
 *  then stays empty for good, and only a new one can draw. (2026-12-26: the box under the floating orb was there, the orb was not.)
 *  `life` counts the canvases: make a new one for each. Call `lost` when one stops drawing; it waits longer each time that this happens at once. */
export function useAgain(): readonly [life: number, lost: () => void] {
  const [life, setLife] = useState(0);
  const kept = useRef({ timer: 0, tries: 0, born: 0 });
  useEffect(() => { kept.current.born = Date.now(); }, [life]);
  useEffect(() => {
    const k = kept.current;
    return () => { window.clearTimeout(k.timer); k.timer = 0; };
  }, []);
  const lost = useCallback(() => {
    const k = kept.current;
    if (k.timer) return;
    if (Date.now() - k.born > 10_000) k.tries = 0;
    k.timer = window.setTimeout(() => { k.timer = 0; setLife((n) => n + 1); }, WAITS[Math.min(k.tries++, WAITS.length - 1)]);
  }, []);
  return [life, lost];
}
