// The engine behind the agent: it holds the grains (springs that assemble the figure and let it take a knock), eases every
// phase, pose and colour into the next, and draws. The look itself is in shader.ts, the phases in look.ts.
//
// Rules, as for the orb: it never invents activity (its loudness is the microphone's, XENIO's voice's or the arriving
// words', or zero), it does not run while off screen or hidden, and with reduced motion it draws one still frame per phase.
// The springs cost the most, so once every grain has arrived they stop and only the GPU works.

import type { AgentLook, Figure, RGB } from "./look";
import { FRAG, HISTORY, STRANDS, VERT } from "./shader";
import { BANDS, type Song } from "./song";
import { Voice } from "./voice";
import { buildBust, buildEyes, buildOutline, LIFT } from "./shape";

/** The light patterns, by the uniform that carries each one's weight. */
const WEIGHTS = ["uAttend", "uHear", "uThink", "uGrid", "uRows", "uBars", "uEyes", "uGaze", "uShed", "uSpeak", "uLoad", "uDone",
  "uGlitch", "uSleep", "uScan", "uAct", "uCode", "uMake", "uAsk"] as const;
type Weight = (typeof WEIGHTS)[number];

/** How the head is held (radians: + pitch looks down, + roll tips the crown to the viewer's left) and how much of
 *  following the pointer survives. */
interface Pose { yaw: number; pitch: number; roll: number; follow: number }
const REST: Pose = { yaw: 0, pitch: 0, roll: 0, follow: 1 };

const FIGURES: Record<Figure, { on: Weight[]; pose: Pose }> = {
  idle: { on: [], pose: REST },
  attentive: { on: ["uAttend"], pose: { yaw: 0, pitch: 0.16, roll: 0, follow: 0.4 } },
  hearing: { on: ["uHear"], pose: { yaw: 0, pitch: 0.05, roll: 0.12, follow: 0.2 } },
  thinking: { on: ["uThink"], pose: { yaw: 0.34, pitch: -0.16, roll: 0, follow: 0.15 } },
  research: { on: ["uGrid"], pose: { yaw: -0.2, pitch: -0.04, roll: 0, follow: 0.3 } },
  reading: { on: ["uEyes", "uGaze"], pose: { yaw: 0, pitch: 0.1, roll: 0, follow: 0.4 } },
  scanning: { on: ["uScan", "uEyes"], pose: { yaw: 0, pitch: 0, roll: 0, follow: 0.2 } },
  asking: { on: ["uEyes", "uAsk"], pose: { yaw: 0, pitch: 0, roll: 0.09, follow: 0.7 } },
  plan: { on: ["uRows"], pose: { yaw: 0, pitch: 0.06, roll: 0, follow: 0.4 } },
  acting: { on: ["uAct"], pose: { yaw: 0, pitch: 0.05, roll: 0, follow: 0.4 } },
  coding: { on: ["uCode"], pose: { yaw: 0, pitch: 0.09, roll: 0, follow: 0.3 } },
  making: { on: ["uMake"], pose: { yaw: 0.12, pitch: -0.1, roll: 0.03, follow: 0.3 } },
  music: { on: ["uBars"], pose: { yaw: 0, pitch: 0.02, roll: 0.06, follow: 0.4 } },
  sending: { on: ["uShed"], pose: { yaw: 0, pitch: -0.08, roll: 0, follow: 0.3 } },
  speaking: { on: ["uSpeak"], pose: { yaw: 0, pitch: -0.05, roll: 0, follow: 0.25 } },
  loading: { on: ["uLoad"], pose: { yaw: 0, pitch: -0.06, roll: 0, follow: 0.6 } },
  done: { on: ["uDone"], pose: { yaw: 0, pitch: -0.07, roll: 0, follow: 0.6 } },
  error: { on: ["uGlitch"], pose: { yaw: 0, pitch: 0.04, roll: -0.1, follow: 0.3 } },
  asleep: { on: ["uSleep"], pose: { yaw: 0, pitch: 0.34, roll: 0.1, follow: 0 } },
};

/** How strong the aura is, where it is not the usual 0.8. */
const AURAS: Partial<Record<Figure, number>> = { idle: 0.62, attentive: 0.85, hearing: 1, speaking: 1.1, asking: 1, done: 1.1, error: 0.9, asleep: 0.14 };

/** The patterns with a formation of free light around the figure (shader.ts). */
const FREE_LIGHT: Weight[] = ["uHear", "uSpeak", "uLoad", "uDone", "uThink", "uGrid", "uGaze", "uScan", "uAct", "uCode", "uRows", "uShed", "uMake", "uBars", "uAsk"];
/** The phases in which it is at work: the light behind it breathes, slowly, as the voice does to it when there is one. */
const AT_WORK: Weight[] = ["uThink", "uGrid", "uGaze", "uScan", "uAct", "uCode", "uRows", "uShed", "uMake", "uBars", "uAsk"];

const QUIET = new Float32Array(BANDS);

const EYES = 2400;
const AURA = 16000;
const FREE = 30000; // the ring overhead and the voice's ribbon
/** The voice takes this long to travel from the mouth to the end of the ribbon. */
const HISTORY_SECONDS = 0.95;
const SAMPLE = HISTORY_SECONDS / (HISTORY - 3);
/** Shape units from the top of the box (clear of the ring overhead) to the bottom of it (where the body has faded out). */
const ABOVE = 1.36;
const BELOW = 0.98;
const WIDE = 2.5;

const clamp = (x: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, x));
const unit = (c: RGB): [number, number, number] => [c[0] / 255, c[1] / 255, c[2] / 255];

export interface AgentOptions {
  reduced: boolean;
  /** how many grains the body is made of */
  grains: number;
  /** every frame: how loud the voice is while one is heard (0..1), and its latest syllable (1, dying away) */
  onVoice?: (loud: number, beat: number) => void;
  /** the graphics chip took the drawing away: only a new canvas can draw again */
  onLost?: () => void;
}

export class AgentEngine {
  private readonly gl: WebGLRenderingContext;
  private readonly at: Record<string, WebGLUniformLocation | null> = {};
  private readonly buffer: WebGLBuffer | null;
  private readonly solid: number; // the body and the eyes: what the springs carry
  private readonly always: number; // those and the aura: drawn in every phase
  private readonly count: number;
  private readonly target: Float32Array;
  private readonly normal: Float32Array;
  private readonly pos: Float32Array;
  private readonly vel: Float32Array;
  private readonly stiff: Float32Array;
  private settled = false;
  private stale = true; // the positions changed since they were last uploaded

  private figure: Figure = "idle";
  private crew = 3;
  private readonly weights: Record<Weight, number> = Object.fromEntries(WEIGHTS.map((w) => [w, 0])) as Record<Weight, number>;
  private readonly pose: Pose = { ...REST };
  private aura = 0;
  private order = 0; // Ultra: how far the grains have fallen into line, and where that is going
  private orderTo = 0;
  private colors: { now: number[]; to: number[] } | null = null;
  private level: (() => number) | null = null;
  private readonly voice = new Voice();
  private song: Song | null = null;
  private readonly history = new Float32Array(HISTORY);
  private sinceSample = 0;

  private frame = { width: 0, height: 0, cx: 0, cy: 0, unit: 100 };
  private step = 1;
  private dpr = 1;
  private time = 0;
  private pointer = { x: 0, y: 0, on: false };
  private eased = { x: 0, y: 0, presence: 0, lookX: 0, lookY: 0 };
  private rippleAge = 100;
  private rippleStrength = 0;

  private raf = 0;
  private last = 0;
  private seen = true;
  private alive = true;
  private readonly watcher: IntersectionObserver | null;

  /** null where WebGL is not available: the page stands without the figure. */
  static create(canvas: HTMLCanvasElement, options: AgentOptions): AgentEngine | null {
    let gl: WebGLRenderingContext | null = null;
    try {
      gl = canvas.getContext("webgl", { alpha: true, antialias: false, premultipliedAlpha: true });
    } catch {
      return null;
    }
    const program = gl && link(gl);
    return gl && program ? new AgentEngine(canvas, gl, program, options) : null;
  }

  private constructor(private readonly canvas: HTMLCanvasElement, gl: WebGLRenderingContext, program: WebGLProgram,
    private readonly options: AgentOptions) {
    this.gl = gl;
    gl.useProgram(program);
    const { grains, reduced } = options;
    this.solid = grains + EYES;
    this.always = this.solid + AURA;
    this.count = this.always + FREE;
    const n = this.count;
    this.target = new Float32Array(n * 3);
    this.normal = new Float32Array(n * 3);
    const bust = buildBust(grains), eyes = buildEyes(EYES), aura = buildOutline(bust, AURA);
    this.target.set(bust.pos);
    this.target.set(eyes.pos, grains * 3);
    this.target.set(aura.pos, this.solid * 3);
    this.normal.set(bust.nor);
    this.normal.set(aura.nor, this.solid * 3);
    this.normal.set(eyes.nor, grains * 3);
    const kind = new Float32Array(n);
    kind.fill(1, grains, this.solid);
    kind.fill(3, this.solid, this.always);
    kind.fill(2, this.always);
    const seed = new Float32Array(n * 3);
    for (let i = 0; i < n * 3; i++) seed[i] = Math.random();
    // free light is placed by the shader; it rests at the crown, evenly spread along its run so a line has no gaps
    for (let i = 0; i < FREE; i++) {
      const j = (this.always + i) * 3;
      this.target[j + 1] = LIFT + 0.86;
      this.normal[j + 1] = 1;
      seed[j] = (Math.floor(i / STRANDS) + Math.random()) / (FREE / STRANDS);
      seed[j + 2] = ((i % STRANDS) + Math.random() * 0.999) / STRANDS;
    }
    this.pos = this.target.slice();
    this.vel = new Float32Array(this.solid * 3);
    this.stiff = new Float32Array(this.solid);
    for (let i = 0; i < this.solid; i++) this.stiff[i] = 14 + Math.random() * 26; // the spread staggers the arrival
    this.settled = reduced;
    // it arrives as loose dust that assembles into the figure
    if (!reduced) for (let i = 0; i < this.solid * 3; i++) this.pos[i] = this.target[i]! + (Math.random() - 0.5) * 2.6;

    const attribute = (name: string, data: Float32Array, usage: number, size = 3) => {
      const buffer = gl.createBuffer();
      const location = gl.getAttribLocation(program, name);
      gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
      gl.bufferData(gl.ARRAY_BUFFER, data, usage);
      gl.enableVertexAttribArray(location);
      gl.vertexAttribPointer(location, size, gl.FLOAT, false, 0, 0);
      return buffer;
    };
    this.buffer = attribute("aPos", this.pos, gl.DYNAMIC_DRAW);
    attribute("aNor", this.normal, gl.STATIC_DRAW);
    attribute("aSeed", seed, gl.STATIC_DRAW);
    attribute("aKind", kind, gl.STATIC_DRAW, 1);
    for (const name of ["uCenter", "uScale", "uSize", "uDensity", "uTime", "uBody", "uHead", "uPointer", "uRipple", "uKey", "uRim",
      "uSpark", "uHistAt", "uAura", "uCrew", "uPump", "uKick", "uSince", "uSong", "uReach", "uLoud", "uBeat", "uOrder", ...WEIGHTS]) this.at[name] = gl.getUniformLocation(program, name);
    this.at.uBands = gl.getUniformLocation(program, "uBands[0]") ?? gl.getUniformLocation(program, "uBands");
    this.at.uHist = gl.getUniformLocation(program, "uHist[0]") ?? gl.getUniformLocation(program, "uHist");
    gl.disable(gl.DEPTH_TEST);
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    gl.clearColor(0, 0, 0, 0);

    this.watcher = typeof IntersectionObserver === "function"
      ? new IntersectionObserver((entries) => { this.seen = entries.some((e) => e.isIntersecting); this.sync(); }) : null;
    this.watcher?.observe(canvas);
    document.addEventListener("visibilitychange", this.sync);
    canvas.addEventListener("webglcontextlost", this.onLost);
    this.sync();
  }

  /** What to be, and in which colours. Everything eases from where it is now, so any phase can interrupt any other. */
  show(look: AgentLook): void {
    const to = [...unit(look.key), ...unit(look.rim), ...unit(look.spark)];
    if (!this.colors) this.colors = { now: [...to], to };
    this.colors.to = to;
    if (look.figure === "done" && this.figure !== "done") this.ripple(1.6);
    this.figure = look.figure;
    this.crew = clamp(look.crew ?? 3, 2, 7);
    if (!this.options.reduced) return;
    this.colors.now = [...to];
    this.ease(1);
    this.draw();
  }

  /** Real loudness, 0..1, read every frame; null is silence. */
  listen(level: (() => number) | null): void {
    this.level = level;
  }

  /** The most effort there is: the grains fall into line, and out of it again. */
  settle(inLine: boolean): void {
    this.orderTo = inLine ? 1 : 0;
    if (!this.options.reduced) return;
    this.order = this.orderTo;
    this.draw();
  }

  /** The song that is playing, or null: its beats move the figure while it shows the music. */
  dance(song: Song | null): void {
    this.song = song;
  }

  /** The pointer in the canvas's own CSS pixels, or null once it has left. */
  look(at: { x: number; y: number } | null): void {
    if (at) this.pointer = { ...at, on: true };
    else this.pointer.on = false;
  }

  /** A ring of light out from the face: 1 is the talk button, 1.6 a finished job. */
  ripple(strength: number): void {
    if (this.options.reduced) return;
    this.rippleAge = 0;
    this.rippleStrength = strength;
  }

  /** Knock every grain off the surface; the springs pull them back. */
  knock(): void {
    if (this.options.reduced) return;
    for (let i = 0; i < this.solid; i++) {
      const kick = 0.5 + Math.random() * 1.1;
      for (let j = i * 3, end = j + 3; j < end; j++) this.vel[j]! += this.normal[j]! * kick;
    }
    this.settled = false;
  }

  /** The box it stands in, in CSS pixels, and its share of it (1 fills it). It stands on the bottom of the box; the
   *  canvas reaches `above` further up, for its light only. */
  resize(width: number, height: number, step: number, above = 0): void {
    if (!width || !height) return;
    this.step = step;
    this.dpr = Math.min(window.devicePixelRatio || 1, 2);
    const w = Math.max(1, Math.round(width * this.dpr)), h = Math.max(1, Math.round((height + above) * this.dpr));
    if (this.canvas.width !== w || this.canvas.height !== h) {
      this.canvas.width = w;
      this.canvas.height = h;
      this.gl.viewport(0, 0, w, h);
    }
    const size = Math.min(height / (ABOVE + BELOW), width / WIDE) * this.step;
    this.frame = { width, height: height + above, cx: width / 2, cy: above + height - BELOW * size, unit: size };
    if (!this.raf) this.draw(); // resizing clears the canvas
  }

  destroy(): void {
    this.alive = false;
    this.sync();
    this.watcher?.disconnect();
    document.removeEventListener("visibilitychange", this.sync);
    this.canvas.removeEventListener("webglcontextlost", this.onLost);
    this.gl.getExtension("WEBGL_lose_context")?.loseContext();
  }

  private readonly onLost = () => { this.alive = false; this.sync(); this.options.onLost?.(); };

  private readonly sync = () => {
    const want = this.alive && this.seen && !document.hidden && !this.options.reduced;
    if (want && !this.raf) {
      this.last = performance.now();
      this.raf = requestAnimationFrame(this.tick);
    } else if (!want && this.raf) {
      cancelAnimationFrame(this.raf);
      this.raf = 0;
    }
  };

  private readonly tick = (now: number) => {
    const dt = clamp((now - this.last) / 1000, 0, 0.033);
    this.last = now;
    this.time += dt;
    this.rippleAge += dt;
    this.springs(dt);
    this.ease(Math.min(1, dt * 3.2));
    this.order += clamp(this.orderTo - this.order, -dt / 1.1, dt / 2.2); // into line in two seconds, out of it in one
    this.song?.feed(dt, now);
    this.hear(dt);
    this.follow(dt);
    this.draw();
    this.raf = requestAnimationFrame(this.tick);
  };

  private springs(dt: number): void {
    if (this.settled) return;
    const { pos, vel, target, stiff } = this;
    const damp = Math.exp(-dt * 7);
    let restless = 0;
    for (let i = 0; i < this.solid; i++) {
      const k = stiff[i]! * dt;
      for (let j = i * 3, end = j + 3; j < end; j++) {
        const gap = target[j]! - pos[j]!;
        const v = (vel[j]! + gap * k) * damp;
        vel[j] = v;
        pos[j]! += v * dt;
        const unrest = Math.abs(gap) + Math.abs(v);
        if (unrest > restless) restless = unrest;
      }
    }
    if (restless < 0.002) {
      pos.set(target.subarray(0, this.solid * 3));
      vel.fill(0);
      this.settled = true;
    }
    this.stale = true;
  }

  private ease(by: number): void {
    const { on, pose } = FIGURES[this.figure];
    for (const w of WEIGHTS) this.weights[w] += ((on.includes(w) ? 1 : 0) - this.weights[w]) * by;
    for (const k of ["yaw", "pitch", "roll", "follow"] as const) this.pose[k] += (pose[k] - this.pose[k]) * by;
    this.aura += ((AURAS[this.figure] ?? 0.8) - this.aura) * by;
    const c = this.colors;
    if (c) for (let i = 0; i < 9; i++) c.now[i]! += (c.to[i]! - c.now[i]!) * by;
  }

  /** This moment's loudness, kept for a second so it can travel, and passed on to the glow behind the figure. */
  private hear(dt: number): void {
    const { voice, weights: w } = this;
    voice.feed(this.level?.() ?? 0, dt);
    this.sinceSample += dt;
    while (this.sinceSample >= SAMPLE) {
      this.sinceSample -= SAMPLE;
      this.history.copyWithin(1, 0);
    }
    this.history[0] = voice.loud;
    const work = Math.max(...AT_WORK.map((name) => w[name])) * (0.34 + 0.08 * Math.sin(this.time * 1.5));
    const song = this.song, music = song ? w.uBars * song.heard * (0.25 + 0.5 * song.pump) : 0;
    this.options.onVoice?.(Math.max(voice.loud * Math.max(w.uHear, w.uSpeak), work, music), Math.max(voice.beat, music && song!.kick));
  }

  private follow(dt: number): void {
    const { x, y, on } = this.pointer;
    const { cx, cy, unit: u } = this.frame;
    const px = (x - cx) / u, py = -(y - cy) / u;
    const e = this.eased;
    e.presence += ((on ? 1 : 0) - e.presence) * Math.min(1, dt * 5);
    if (on) {
      const quick = Math.min(1, dt * 12);
      e.x += (px - e.x) * quick;
      e.y += (py - e.y) * quick;
    }
    const lazy = Math.min(1, dt * 3);
    e.lookX += ((on ? clamp(px / 3.5, -1, 1) : 0) - e.lookX) * lazy;
    e.lookY += ((on ? clamp(-(py - 0.5) / 3, -1, 1) : 0) - e.lookY) * lazy;
  }

  private draw(): void {
    const { gl, at, weights: w, pose, eased: e } = this;
    const { width, height, cx, cy, unit: u } = this.frame;
    if (!width || !this.colors) return;
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.uniform2f(at.uCenter!, (cx / width) * 2 - 1, 1 - (cy / height) * 2);
    gl.uniform2f(at.uScale!, (u * 2) / width, (u * 2) / height);
    gl.uniform1f(at.uSize!, Math.max(1, u * 0.0056) * this.dpr);
    gl.uniform1f(at.uDensity!, clamp((u / 150) ** 0.9 * (70000 / this.options.grains) ** 0.35, 0.2, 1.25));
    gl.uniform1f(at.uTime!, this.time);
    const song = this.song, groove = song ? w.uBars * song.heard : 0;
    const nod = song ? groove * Math.min(1, song.since / 0.05) * Math.exp(-song.since / 0.17) : 0; // the head goes down with the beat
    gl.uniform3f(at.uHead!, pose.yaw + e.lookX * 0.5 * pose.follow, pose.pitch + e.lookY * 0.24 * pose.follow + this.voice.sway * 0.05 * w.uSpeak + nod * 0.1,
      pose.roll * (1 - groove) + groove * 0.07 * Math.sin(this.time * 1.9));
    gl.uniform2f(at.uBody!, e.lookX * 0.12 * pose.follow + Math.sin(this.time * 0.4) * 0.05,
      e.lookY * 0.05 * pose.follow + Math.sin(this.time * 0.31) * 0.02);
    gl.uniform3f(at.uPointer!, e.x, e.y, e.presence);
    gl.uniform2f(at.uRipple!, this.rippleAge, this.rippleStrength);
    const c = this.colors.now;
    gl.uniform3f(at.uKey!, c[0]!, c[1]!, c[2]!);
    gl.uniform3f(at.uRim!, c[3]!, c[4]!, c[5]!);
    gl.uniform3f(at.uSpark!, c[6]!, c[7]!, c[8]!);
    gl.uniform1fv(at.uHist!, this.history);
    gl.uniform1f(at.uAura!, this.aura);
    gl.uniform1f(at.uCrew!, this.crew);
    gl.uniform1f(at.uOrder!, this.order);
    gl.uniform1f(at.uSong!, song?.heard ?? 0);
    gl.uniform1f(at.uPump!, song?.pump ?? 0);
    gl.uniform1f(at.uKick!, song?.kick ?? 0);
    gl.uniform1f(at.uSince!, Math.min(song?.since ?? 10, 10));
    gl.uniform1fv(at.uBands!, song?.bands ?? QUIET);
    gl.uniform1f(at.uReach!, clamp((width / 2 / u) * 0.94, 0.7, 1.62));
    gl.uniform1f(at.uLoud!, this.voice.loud);
    gl.uniform1f(at.uBeat!, this.voice.sway);
    gl.uniform1f(at.uHistAt!, this.sinceSample / SAMPLE);
    for (const name of WEIGHTS) gl.uniform1f(at[name]!, w[name]);
    if (this.stale) {
      gl.bindBuffer(gl.ARRAY_BUFFER, this.buffer);
      gl.bufferSubData(gl.ARRAY_BUFFER, 0, this.pos);
      this.stale = false;
    }
    // the free light is only drawn while something uses it
    const free = FREE_LIGHT.some((name) => w[name] > 0.004);
    gl.drawArrays(gl.POINTS, 0, free ? this.count : this.always);
  }
}

function link(gl: WebGLRenderingContext): WebGLProgram | null {
  const program = gl.createProgram();
  if (!program) return null;
  for (const [type, source] of [[gl.VERTEX_SHADER, VERT], [gl.FRAGMENT_SHADER, FRAG]] as const) {
    const shader = gl.createShader(type);
    if (!shader) return null;
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
      console.warn("The agent could not be drawn:", gl.getShaderInfoLog(shader));
      return null;
    }
    gl.attachShader(program, shader);
  }
  gl.linkProgram(program);
  return gl.getProgramParameter(program, gl.LINK_STATUS) ? program : null;
}
