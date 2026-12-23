// The agent's form, as a point cloud: a faceless head, neck and shoulders, and two eyes that stay dark until a phase
// opens them. Adapted from "Particle Agent" by movin (https://21st.dev/@movin/components/particle-agent; see
// ui/THIRD_PARTY_NOTICES.md): the cross-sections, the sampling by surface area and the eyes are theirs.
//
// One unit is one head height, +y is up, +z faces the viewer. The normals are the look: a grain is bright where the
// surface turns away from the camera (the rim) and nearly dark where it faces it, so the cloud reads as a dark, glossy
// solid outlined in light.

export interface Shape {
  pos: Float32Array;
  nor: Float32Array;
}

type Vec3 = [number, number, number];

/** Seeded, so every visit draws the same figure. */
function mulberry(seed: number): () => number {
  let a = seed;
  return () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/** Smoothstep; works with the edges in either order. */
function smooth(a: number, b: number, x: number): number {
  const t = Math.min(1, Math.max(0, (x - a) / (b - a)));
  return t * t * (3 - 2 * t);
}

/** A max() that rounds the crease where two profiles meet. */
function smoothMax(a: number, b: number, k: number): number {
  const h = Math.max(k - Math.abs(a - b), 0) / k;
  return Math.max(a, b) + h * h * k * 0.25;
}

function normalize([x, y, z]: Vec3): Vec3 {
  const l = Math.hypot(x, y, z) || 1;
  return [x / l, y / l, z / l];
}

function collect(count: number, each: (i: number) => [Vec3, Vec3]): Shape {
  const pos = new Float32Array(count * 3);
  const nor = new Float32Array(count * 3);
  for (let i = 0; i < count; i++) {
    const [p, n] = each(i);
    pos.set(p, i * 3);
    nor.set(n, i * 3);
  }
  return { pos, nor };
}

// In head heights: the head runs from y = 0 at the chin to y = 1 at the crown.
const TOP = 1;
const BOTTOM = -1.1;
/** Lifts the figure so its middle, not its chin, sits on the origin. The shader needs it to find the chin. */
export const LIFT = 0.05;
const NECK = 0.16;
const SHOULDER = 1.0;
const COLLAR = -0.1; // where the shoulders start to leave the neck

/** The rounded outline at one height: `rx` wide, `rz` deep. The head is an egg, the body a neck that slopes to shoulders. */
function section(y: number): { rx: number; rz: number; cz: number; n: number } {
  const t = (y - 0.5) / 0.5;
  let hx = 0, hz = 0;
  if (Math.abs(t) < 1) {
    const c = Math.sqrt(1 - t * t);
    hx = 0.37 * c * (1 + 0.3 * t);
    hz = 0.42 * c * (1 + 0.2 * t);
  }
  let bx = 0, bz = 0;
  if (y < 0.3) {
    const slope = NECK + (COLLAR - y) * 1.9;
    bx = -smoothMax(-smoothMax(NECK, slope, 0.16), -SHOULDER, 0.3);
    bz = NECK + 0.14 * smooth(COLLAR, COLLAR - 0.5, y);
  }
  return {
    rx: smoothMax(hx, bx, 0.03), // a tight blend: the jaw stays a distinct shape in front of the neck
    rz: smoothMax(hz, bz, 0.03),
    cz: -0.03 + 0.07 * smooth(-0.1, 0.25, y), // the head sits a little forward of the spine
    n: 2 + 0.6 * smooth(COLLAR - 0.05, COLLAR - 0.55, y), // 2 is an ellipse; higher squares the shoulders off
  };
}

function surfacePoint(y: number, theta: number): Vec3 {
  const { rx, rz, cz, n } = section(y);
  const c = Math.cos(theta), s = Math.sin(theta), e = 2 / n;
  return [rx * Math.sign(c) * Math.abs(c) ** e, y, cz + rz * Math.sign(s) * Math.abs(s) ** e];
}

export function buildBust(count: number): Shape {
  const rand = mulberry(7);
  // by surface area, not by height: the tops of the shoulders are nearly level and would be left bare
  const STEPS = 600;
  const dy = (TOP - BOTTOM) / STEPS;
  const cdf = new Float32Array(STEPS);
  let total = 0;
  for (let i = 0; i < STEPS; i++) {
    const a = section(TOP - i * dy), b = section(TOP - (i + 1) * dy);
    total += (a.rx + a.rz + b.rx + b.rz) * Math.hypot(dy, (b.rx + b.rz - a.rx - a.rz) / 2);
    cdf[i] = total;
  }
  const EPS = 0.004;
  return collect(count, () => {
    const pick = rand() * total;
    let lo = 0, hi = STEPS - 1;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (cdf[mid]! < pick) lo = mid + 1;
      else hi = mid;
    }
    const y = TOP - (lo + rand()) * dy;
    // evenly along the outline: equal steps of theta bunch up at the shoulder tips
    const { rx, rz } = section(y);
    const big = Math.max(rx, rz) || 1;
    let theta = 0;
    for (let tries = 0; tries < 12; tries++) {
      theta = rand() * Math.PI * 2;
      if (rand() * big <= Math.hypot(rx * Math.sin(theta), rz * Math.cos(theta))) break;
    }
    const p = surfacePoint(y, theta);
    const a = surfacePoint(y, theta + EPS), b = surfacePoint(y, theta - EPS);
    const c = surfacePoint(y + EPS, theta), d = surfacePoint(y - EPS, theta);
    const u: Vec3 = [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
    const v: Vec3 = [c[0] - d[0], c[1] - d[1], c[2] - d[2]];
    let n = normalize([u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]]);
    const out = p[0] * n[0] + (Math.max(0, y - 0.5) + 0.05) * n[1] + (p[2] - section(y).cz) * n[2];
    if (out < 0) n = [-n[0], -n[1], -n[2]];
    p[1] += LIFT;
    return [p, n];
  });
}

/** Where the aura leaves the figure: grains of the body that lie on its outline as seen from the front, above the hem. */
export function buildOutline(bust: Shape, count: number): Shape {
  const edge: number[] = [];
  for (let i = 0; i < bust.pos.length / 3; i++) if (Math.abs(bust.nor[i * 3 + 2]!) < 0.38 && bust.pos[i * 3 + 1]! > -0.8) edge.push(i);
  const rand = mulberry(29);
  return collect(edge.length ? count : 0, () => {
    const i = edge[Math.floor(rand() * edge.length)]! * 3;
    return [[bust.pos[i]!, bust.pos[i + 1]!, bust.pos[i + 2]!], [bust.nor[i]!, bust.nor[i + 1]!, bust.nor[i + 2]!]];
  });
}

/** Centre of the right eye (the left is its mirror) and the slit's half-size. */
export const EYE = { x: 0.15, y: LIFT + 0.47, halfWidth: 0.066, halfHeight: 0.02 };

/** Two almond slits just proud of the head, each its own small crowd of grains, so they turn and tilt with it. */
export function buildEyes(count: number): Shape {
  const rand = mulberry(83);
  return collect(count, (i) => {
    const side = i % 2 === 0 ? 1 : -1;
    let u = 0, v = 0;
    do {
      u = rand() * 2 - 1;
      v = rand() * 2 - 1;
    } while (Math.abs(v) > (1 - u * u) ** 0.7);
    const x = side * (EYE.x + u * EYE.halfWidth);
    const y = EYE.y + v * EYE.halfHeight + 0.012 * u; // the outer corners lift
    const { rx, rz, cz, n } = section(y - LIFT);
    const depth = (1 - Math.min(0.999, Math.abs(x) / rx) ** n) ** (1 / n);
    return [[x, y, cz + rz * depth + 0.006], normalize([x / (rx * rx), 0, depth / rz])];
  });
}
