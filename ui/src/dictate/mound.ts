/** The heap of signs that grows out of the message box while you speak. After "Glyph Mound Voice Input" by @kedhareswer (21st.dev), with XENIO's own rules:
 *  it is as high as your voice is loud (each syllable rolls outward from the middle), it wears the blue to violet of the figure on Home, and nothing glows. */
const FAINT = ".,:;~-=+'", LOW = "()/|1?ijltfrxvnuczj", MID = "JUYXCLQ0Zmwqpdbkhao", HIGH = "*#%&8$BMW@";
const CELL = 5.4, ROW = 7.8, ROWS = 9, TALL = 64;
const BLUE = [169, 200, 255], VIOLET = [185, 154, 255];
const HISTORY = 48, EACH = 1 / 60; // of loudness, one for each frame

const clamp = (x: number) => (x < 0 ? 0 : x > 1 ? 1 : x);
const smooth = (x: number) => { const t = clamp(x); return t * t * (3 - 2 * t); };
const noise = (a: number, b: number, c: number) => { const s = Math.sin(a * 12.9898 + b * 78.233 + c * 37.719) * 43758.5453; return s - Math.floor(s); };
const sign = (v: number) => { const from = v < 0.12 ? FAINT : v < 0.38 ? LOW : v < 0.62 ? MID : HIGH; return from[(Math.random() * from.length) | 0]!; };

/** Your loudness as the heap takes it: up at once, down slowly, and never flat while the microphone is open. */
export function follow(was: number, level: number, dt: number): number {
  const to = clamp(level * 1.5) ** 0.7;
  return was + (to - was) * Math.min(1, dt * (to > was ? 22 : 5));
}

interface Grain { born: number; dur: number; x0: number; y0: number; cx: number; cy: number; x1: number; y1: number; size: number }

export class Mound {
  private readonly ctx: CanvasRenderingContext2D | null;
  private readonly heard = new Float32Array(HISTORY);
  private signs: string[] = [];
  private grains: Grain[] = [];
  private w = 0;
  private h = 0;
  private dpr = 1;
  private t = 0;
  private since = 0;
  private up = 0;
  private loud = 0;
  private raf = 0;
  private last = 0;
  /** "open": it listens. "writing": low, while the last words are written down. "gone": it sinks. */
  phase: "open" | "writing" | "gone" = "open";

  constructor(private readonly canvas: HTMLCanvasElement, private readonly level: () => number, private readonly still: boolean) {
    this.ctx = canvas.getContext("2d");
    this.size();
    this.last = performance.now();
    if (this.ctx) this.raf = requestAnimationFrame(this.tick);
  }

  size(): void {
    this.dpr = Math.min(window.devicePixelRatio || 1, 2);
    this.w = this.canvas.clientWidth;
    this.h = this.canvas.clientHeight;
    this.canvas.width = Math.round(this.w * this.dpr);
    this.canvas.height = Math.round(this.h * this.dpr);
  }

  /** Words have come: grains leave the heap and settle where each of them stands (boxes in the canvas's own pixels, one after the other). */
  fly(words: { x: number; y: number; width: number; height: number; after: number }[]): void {
    if (this.still) return;
    for (const word of words.slice(0, 40)) {
      for (let k = 0, n = Math.min(22, 8 + Math.round(word.width / 5)); k < n; k++) {
        const x0 = this.middle() + (Math.random() - 0.5) * this.w * 0.16, y0 = this.h - 8 - this.height(x0) * 0.8;
        const x1 = word.x + Math.random() * word.width, y1 = word.y + (0.2 + 0.6 * Math.random()) * word.height;
        this.grains.push({ born: this.t + word.after + Math.random() * 0.12, dur: 0.38 + Math.random() * 0.2, x0, y0, x1, y1, cx: (x0 + x1) / 2 + (Math.random() - 0.4) * 46, cy: Math.min(y0, y1) - 4 - Math.random() * 20, size: 1.2 + Math.random() });
      }
    }
  }

  stop(): void { cancelAnimationFrame(this.raf); }

  private middle(): number { return this.w * (0.5 + (this.still ? 0 : 0.02 * Math.sin(this.t * 0.9))); }

  private height(x: number): number {
    const half = Math.min(230, this.w * 0.36), far = Math.abs(x - this.middle()) / half;
    if (far >= 1) return 0;
    const pile = 0.62 * (1 - far) ** 1.15 + 0.38 * Math.exp(-((far / 0.45) ** 2));
    const at = far * (HISTORY - 1), i = at | 0, was = this.heard[i]! + ((this.heard[i + 1] ?? 0) - this.heard[i]!) * (at - i);
    return TALL * this.up * pile * (this.phase === "open" ? 0.2 + 0.8 * was : 0.2);
  }

  private readonly tick = (now: number) => {
    this.raf = requestAnimationFrame(this.tick);
    const dt = Math.min(0.05, (now - this.last) / 1000);
    this.last = now;
    if (document.hidden) return;
    this.t += dt;
    this.up += ((this.phase === "gone" ? 0 : 1) - this.up) * Math.min(1, dt * (this.phase === "gone" ? 9 : 6));
    this.loud = follow(this.loud, this.phase === "open" ? this.level() : 0, dt);
    for (this.since += dt; this.since >= EACH; this.since -= EACH) this.heard.copyWithin(1, 0);
    this.heard[0] = this.loud;
    this.draw();
  };

  private draw(): void {
    const { ctx, w, h, t } = this;
    if (!ctx || !w) return;
    ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);
    ctx.font = "500 8px ui-monospace, 'SF Mono', Menlo, monospace";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    const half = Math.min(230, w * 0.36), mid = this.middle(), from = Math.max(0, Math.floor((mid - half) / CELL)), to = Math.min(Math.floor(w / CELL), Math.ceil((mid + half) / CELL));
    const beat = this.still ? 0 : Math.floor(t * 12);
    for (let c = from; c < to; c++) {
      const x = (c + 0.5) * CELL, tall = this.height(x), side = clamp((x - mid + half) / (2 * half)), foot = this.up * Math.exp(-(((x - mid) / (half * 0.86)) ** 8));
      const rgb = `${Math.round(BLUE[0]! + (VIOLET[0]! - BLUE[0]!) * side)},${Math.round(BLUE[1]! + (VIOLET[1]! - BLUE[1]!) * side)},${Math.round(BLUE[2]! + (VIOLET[2]! - BLUE[2]!) * side)}`;
      for (let r = 0; r < ROWS; r++) {
        const y = r * ROW + ROW / 2, deep = tall - y;
        let v = deep > 0 ? clamp(deep / 34 + 0.26) : -1;
        if (r === 0 && foot > 0.2) v = Math.max(v, 0.1 + 0.16 * foot);
        if (v < 0) break;
        const n = noise(c, r, beat);
        if (r > 0 && n < 0.14 * (1 - v)) continue;
        v = clamp(v * (0.72 + 0.42 * n));
        const i = c * ROWS + r;
        if (!this.signs[i] || (!this.still && Math.random() < 0.22)) this.signs[i] = sign(v);
        ctx.fillStyle = `rgba(${rgb},${((0.16 + 0.8 * v) * Math.min(1, this.up * 1.6)).toFixed(2)})`;
        ctx.fillText(this.signs[i]!, x, h - 7 - y);
      }
    }
    this.grains = this.grains.filter((g) => t - g.born < g.dur * 1.4);
    for (const g of this.grains) {
      const u = (t - g.born) / g.dur;
      if (u < 0) continue;
      const q = smooth(u), a = 1 - q, x = a * a * g.x0 + 2 * a * q * g.cx + q * q * g.x1, y = a * a * g.y0 + 2 * a * q * g.cy + q * q * g.y1;
      ctx.fillStyle = `rgba(207,224,255,${(0.9 * (u <= 1 ? Math.min(1, u * 6) : 1 - (u - 1) / 0.4)).toFixed(2)})`;
      ctx.fillRect(x - g.size / 2, y - g.size / 2, g.size, g.size);
    }
  }
}
