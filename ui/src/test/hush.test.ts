import { describe, expect, it } from "vitest";
import { Hush } from "../voice/audio";

/** Levels every 85 ms: when it is over, or null. */
function end(levels: number[], least?: number): number | null {
  const h = new Hush(least);
  let first = 0;
  for (let i = 0; i < levels.length; i++) {
    const at = (i + 1) * 85;
    if (h.loud(levels[i]!, at, first > 0)) first ||= at;
    if (first && h.over(first, at)) return at;
  }
  return null;
}
const talk = (n: number) => Array.from({ length: n }, (_, i) => [0.5, 0.8, 0.3, 0.02, 0.6][i % 5]!), still = (n: number) => Array<number>(n).fill(0.01);

describe("when you have finished speaking", () => {
  it("ends a short order at once", () => expect(end([...talk(20), ...still(60)])).toBeLessThan(20 * 85 + 1500));
  it("lets you think in the middle of a long answer", () => expect(end([...talk(300), ...still(22), ...talk(300), ...still(60)])).toBeGreaterThan(622 * 85));
  it("follows a voice that drops", () => expect(end([...talk(400).map((x, i) => Math.max(0.015, x * (1 - (i / 400) * 0.7))), ...still(60)])).toBeGreaterThan(400 * 85 + 1200));
  it("ends in a noisy street too", () => expect(end([...talk(300).map((x) => Math.max(0.15, x)), ...Array<number>(80).fill(0.16)])).toBeLessThan(300 * 85 + 3000));
  it("waits longer in an interview", () => expect(end([...talk(20), ...still(60)], 3200)).toBeGreaterThan(20 * 85 + 3100));
  it("hears nobody in a quiet room", () => expect(end(still(200))).toBeNull());
});
