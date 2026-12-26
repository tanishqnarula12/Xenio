// How the thumb moves: with the finger, one to one, while it is held; let go, it carries on at the finger's speed and springs into the nearest stop.

export const LAST = 4; // five stops, 0 to 4

/** Past the ends it follows less and less, instead of hitting a wall. */
export function resist(x: number): number {
  const over = x < 0 ? -x : x > 1 ? x - 1 : 0;
  if (!over) return x;
  const give = (0.06 * over) / (0.06 + over);
  return x < 0 ? -give : 1 + give;
}

/** Where a thumb let go at this place and speed (tracks per second) comes to rest: the stop nearest to where it would have slid. */
export function restingStop(x: number, speed: number): number {
  return Math.min(LAST, Math.max(0, Math.round((x + speed * 0.09) * LAST)));
}

/** One step of a spring. `lively`: after a flick it may overshoot a little; after a press or a key it never does. */
export function spring(x: number, v: number, to: number, dt: number, lively: boolean): [number, number] {
  const stiff = 420, damp = 2 * Math.sqrt(stiff) * (lively ? 0.72 : 1), n = Math.max(1, Math.ceil(dt / 0.004));
  for (let i = 0; i < n; i++) {
    v += (stiff * (to - x) - damp * v) * (dt / n);
    x += v * (dt / n);
  }
  return Math.abs(to - x) < 0.0006 && Math.abs(v) < 0.01 ? [to, 0] : [x, v];
}
