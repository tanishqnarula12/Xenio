// The agent's look, one vertex shader over one gl.POINTS call. Every phase is a pattern of light over the same form, with
// a weight of its own, so any phase can fade into any other. Adapted from movin's "Particle Agent" (THIRD_PARTY_NOTICES.md);
// the colours, the voice that travels (heardAt), the speaking ribbon and the steady gaze are XENIO's.

import { EYE, LIFT } from "./shape";
import { BANDS } from "./song";

/** Loudness samples kept: the last HISTORY_SECONDS of the voice, newest first. */
export const HISTORY = 24;
export const STRANDS = 6;

const f = (x: number) => x.toFixed(4);

export const VERT = `
attribute vec3 aPos;
attribute vec3 aNor;
attribute vec3 aSeed;
attribute float aKind;  // 0: the surface. 1: an eye. 2: free light (the ring overhead, or the voice's ribbon). 3: the aura

uniform vec2 uCenter;
uniform vec2 uScale;
uniform float uSize;
uniform float uDensity; // light per grain: less when the figure is drawn small
uniform float uTime;
uniform vec2 uBody;     // yaw, pitch of the whole figure
uniform vec3 uHead;     // extra yaw, pitch, roll of the head, bending at the neck
uniform vec3 uPointer;  // xy in shape units; z: presence 0..1
uniform vec2 uRipple;   // seconds since it started, strength

uniform vec3 uKey;
uniform vec3 uRim;
uniform vec3 uSpark;

uniform float uAttend;
uniform float uHear;
uniform float uThink;
uniform float uGrid;
uniform float uRows;
uniform float uBars;
uniform float uScan;    // looking at your screen
uniform float uAct;     // pressing and typing on your Mac
uniform float uCode;    // running commands, writing files
uniform float uMake;    // making a picture, a lesson, a document
uniform float uAsk;     // waiting for your yes or no
uniform float uBands[${BANDS}]; // the song's notes, low to high
uniform float uPump;    // its bass now
uniform float uKick;    // its latest beat, 1 and dying away
uniform float uSince;   // seconds since that beat
uniform float uSong;    // 1: the song is really heard; 0: the bars only sway
uniform float uCrew;    // how many agents are at work
uniform float uEyes;
uniform float uGaze;    // 1: the eyes run along a line; 0: they hold yours
uniform float uShed;
uniform float uSpeak;
uniform float uLoad;
uniform float uDone;
uniform float uGlitch;
uniform float uAura;    // how strong the aura is
uniform float uSleep;
uniform float uHist[${HISTORY}]; // the voice's loudness, newest first
uniform float uReach;   // how far out the voice's strands run: 1.62, or the edge of a narrower canvas
uniform float uLoud;    // the voice this instant, 0..1
uniform float uBeat;    // its latest syllable, 1 and dying away
uniform float uHistAt;  // how far into the newest sample we are, 0..1
uniform float uOrder;   // Ultra effort: how far the grains have fallen into line, 0..1

varying float vAlpha;
varying vec3 vColor;

const float CAMERA = 5.0;
const float CHIN = ${f(LIFT)};
const float MOUTH = ${f(LIFT + 0.3)};
const vec2 EYE = vec2(${f(EYE.x)}, ${f(EYE.y)});
const float LINES = 25.0; // of them in one unit of height, at Ultra
const vec2 EYE_HALF = vec2(${f(EYE.halfWidth)}, ${f(EYE.halfHeight)});

float hash(float n) { return fract(sin(n * 12.9898) * 43758.5453); }

// How loud the voice was when the sound now at distance u (0 at its source, 1 at the far end) left it. This is what makes
// a syllable travel: nothing here is made up, a silence travels too.
float heardAt(float u) {
  float p = clamp(u, 0.0, 1.0) * ${f(HISTORY - 3)} + 1.0 - uHistAt;
  int i = int(floor(p));
  float a = 0.0;
  float b = 0.0;
  for (int k = 0; k < ${HISTORY}; k++) {
    if (k == i) a = uHist[k];
    if (k == i + 1) b = uHist[k];
  }
  return mix(a, b, fract(p));
}

// how loud the song is at u: 0 its lowest notes, 1 its highest
float noteAt(float u) {
  float p = clamp(u, 0.0, 1.0) * ${f(BANDS - 1)};
  int i = int(floor(p));
  float a = 0.0;
  float b = 0.0;
  for (int k = 0; k < ${BANDS}; k++) {
    if (k == i) a = uBands[k];
    if (k == i + 1) b = uBands[k];
  }
  return mix(a, b, smoothstep(0.0, 1.0, fract(p)));
}

vec3 turn(vec3 v, vec2 by) {
  float cy = cos(by.x), sy = sin(by.x), cp = cos(by.y), sp = sin(by.y);
  vec3 a = vec3(cy * v.x + sy * v.z, v.y, -sy * v.x + cy * v.z);
  return vec3(a.x, cp * a.y - sp * a.z, sp * a.y + cp * a.z);
}


// THE FREE LIGHT'S FORMATIONS. Every phase that has one is worked out for each free grain and weighed in, so when the phase
// changes the light flies from one shape to the next.
vec3 sumPos;
vec3 sumColor;
float sumWeight;
float sumLight;

void form(float weight, vec3 p, float light, vec3 color) {
  sumPos += p * weight;
  sumColor += color * weight;
  sumWeight += weight;
  sumLight += light * weight;
}

// 1 where a point is hidden by the head or the body in front of it
float hiddenBehind(vec3 p) {
  vec2 inHead = vec2(p.x / 0.44, (p.y - CHIN - 0.5) / 0.56);
  float head = smoothstep(1.0, 0.84, dot(inHead, inHead));
  float body = smoothstep(0.0, -0.12, p.y - CHIN + 0.24 + 0.32 * max(abs(p.x) - 0.2, 0.0)) * smoothstep(1.0, 0.94, abs(p.x));
  return max(head, body) * smoothstep(0.03, -0.05, p.z);
}

// the plan's tree, root nearest the head: node 0, its two parts, their two parts each
vec2 planNode(float n) {
  if (n < 0.5) return vec2(0.56, 0.0);
  if (n < 2.5) return vec2(0.86, n < 1.5 ? 0.3 : -0.3);
  return vec2(1.2, n < 3.5 ? 0.45 : n < 4.5 ? 0.15 : n < 5.5 ? -0.15 : -0.45);
}

void formations() {
  vec3 mid = vec3(0.0, CHIN + 0.5, 0.0);
  float wide = min(1.0, uReach / 1.4); // a narrow window draws them narrower
  float side = aSeed.x < 0.5 ? -1.0 : 1.0;
  float u = fract(aSeed.x * 2.0); // the place along, on its own side
  float edge = aSeed.y * 2.0 - 1.0;
  float soft = 1.0 - edge * edge;

  if (uThink > 0.004) { // THINKING: three orbits round the head, clear of the face, a comet of light on each
    float orbit = floor(aSeed.z * 3.0);
    float lean = (orbit - 1.0) * 0.52 + 0.1 * sin(uTime * 0.5 + orbit);
    float a = aSeed.x * 6.283;
    float run = fract(aSeed.x - uTime * (0.3 + 0.05 * orbit) - orbit * 0.37);
    float tail = pow(run, 4.0);
    float r = 0.84 + 0.1 * abs(orbit - 1.0) + edge * (0.006 + 0.022 * tail);
    vec3 p = mid + r * (cos(a) * vec3(cos(lean), sin(lean), 0.0) + sin(a) * vec3(sin(lean) * 0.6, -cos(lean) * 0.6, 0.85));
    p.x *= wide;
    vec2 onFace = vec2(p.x / 0.4, (p.y - CHIN - 0.55) / 0.5);
    float face = smoothstep(1.0, 0.7, dot(onFace, onFace)); // it passes faintly over the face
    form(uThink, p, soft * (0.17 + 1.5 * tail) * (1.0 - 0.75 * face) * (1.0 - hiddenBehind(p)), mix(orbit < 0.5 ? uRim : orbit < 1.5 ? uKey : uSpark, uSpark, tail));
  }
  if (uGrid > 0.004) { // SEARCHING: rings go out from it, a beam sweeps round, and what it passes lights up
    float a = aSeed.x * 6.283;
    float sweep = uTime * 0.2;
    float r, light;
    vec3 color;
    if (aSeed.z < 0.8) {
      float age = fract(uTime * 0.13 + floor(aSeed.z * 6.25) / 5.0);
      r = 0.5 + 0.95 * age + edge * 0.007;
      light = soft * smoothstep(0.0, 0.15, age) * (1.0 - age * age) * (0.3 + 1.25 * pow(fract(sweep - aSeed.x), 5.0));
      color = mix(uSpark, uRim, age);
    } else {
      float id = floor(aSeed.x * 22.0);
      float lap = fract(sweep - hash(id));
      a = hash(id) * 6.283 + edge * 0.028;
      r = 0.68 + 0.7 * hash(id + 40.0) + (aSeed.z - 0.9) * 0.36;
      light = pow(1.0 - lap, 3.0) * 1.3;
      color = mix(uSpark, vec3(1.0), 0.3);
    }
    vec3 p = mid + vec3(cos(a) * r * wide, sin(a) * r * 0.36 - 0.1, sin(a) * -r * 0.93);
    form(uGrid, p, light * (1.0 - hiddenBehind(p)), color);
  }
  if (uGaze > 0.004) { // READING: the page's lines go by on both sides, the one at eye level lit
    float row = floor(aSeed.z * 13.0);
    float climb = fract(row / 13.0 + uTime * 0.05);
    float x = u * (0.45 + 0.17 * hash(row + side * 5.0));
    float word = step(0.24, fract(x * 7.0 + hash(row + side) * 5.0)) * step(0.1, hash(floor(x * 7.0 + hash(row + side) * 5.0) + row));
    float y = -0.72 + 1.44 * climb;
    float here = exp(-pow((mid.y + y - EYE.y) * 11.0, 2.0));
    vec3 p = mid + vec3(side * (0.6 + x) * wide, y + edge * 0.013, -0.42 * x);
    form(uGaze, p, word * sin(climb * 3.1416) * (0.3 + 1.1 * here), mix(uKey, uSpark, here * 0.9));
  }
  if (uScan > 0.004) { // LOOKING AT YOUR SCREEN: a frame round it, and a line of light that goes up and down
    float at = sin(uTime * 1.7);
    vec3 p;
    float light;
    if (aSeed.z < 0.45) {
      float top = aSeed.y < 0.5 ? -1.0 : 1.0;
      float arm = fract(aSeed.y * 2.0) * 2.0;
      p = arm < 1.0 ? vec3(0.8 - 0.2 * arm, 0.76, 0.0) : vec3(0.8, 0.76 - 0.2 * (arm - 1.0), 0.0);
      p = vec3(p.x * side * wide, p.y * top, 0.2) + vec3(u - 0.5, aSeed.z * 2.2 - 0.5, 0.0) * 0.014;
      light = 0.6 + 0.2 * sin(uTime * 3.4);
    } else {
      float behind = pow(aSeed.y, 3.0) * 0.26 * -sign(cos(uTime * 1.7));
      p = vec3((aSeed.x * 2.0 - 1.0) * 0.76 * wide, at * 0.7 + behind, 0.36);
      light = aSeed.y < 0.4 ? 0.85 : 0.35 * (1.0 - aSeed.y);
    }
    form(uScan, mid + p, light, mix(uSpark, uKey, aSeed.z < 0.45 ? 0.5 : 0.0));
  }
  if (uAct > 0.004) { // ACTING ON YOUR MAC: a spark runs to a place, a ring closes on it, and it is pressed
    float id = floor(aSeed.z * 3.0);
    float turnNo = uTime * 0.62 + id / 3.0;
    float k = floor(turnNo) + id * 7.0;
    float t = fract(turnNo);
    float hand = mod(k + id, 2.0) < 0.5 ? -1.0 : 1.0;
    vec3 spot = mid + vec3(hand * (0.72 + 0.42 * hash(k)) * wide, -0.42 + 0.92 * hash(k + 9.0), 0.1);
    vec3 from = mid + vec3(hand * 0.44 * wide, -0.02, 0.0);
    float press = smoothstep(0.42, 0.5, t);
    float leave = 1.0 - smoothstep(0.72, 1.0, t);
    float a = aSeed.x * 6.283;
    vec3 p;
    float light;
    if (aSeed.y < 0.42) { // the ring closes, then a wave leaves the spot
      float r = mix(mix(0.3, 0.075, smoothstep(0.08, 0.42, t)), 0.075 + 0.5 * (t - 0.5), press);
      p = spot + vec3(cos(a), sin(a), 0.0) * (r + (aSeed.y - 0.21) * 0.03);
      light = smoothstep(0.05, 0.2, t) * leave * 0.95;
    } else if (aSeed.y < 0.62) { // the spot itself, flashing as it is pressed
      p = spot + vec3(cos(a), sin(a), 0.0) * 0.034 * sqrt(fract(aSeed.y * 37.0)) * (1.0 + 0.7 * press * leave);
      light = smoothstep(0.1, 0.3, t) * leave * (0.35 + 1.2 * press);
    } else {
      float s = aSeed.x;
      vec3 bow = mix(from, spot, 0.5) + vec3(0.0, 0.2, 0.18);
      p = mix(mix(from, bow, s), mix(bow, spot, s), s) + (fract(aSeed.y * 53.0) - 0.5) * vec3(0.012);
      light = 0.13 * leave + 1.25 * exp(-pow((s - t * 2.4) * 6.0, 2.0)) * step(s, t * 2.4 + 0.05);
    }
    form(uAct, p, light, mix(uKey, uSpark, 0.3 + 0.7 * press));
  }
  if (uCode > 0.004) { // COMMANDS AND CODE: columns of signs fall on both sides
    float column = floor(aSeed.z * 13.0);
    float lot = hash(column + side * 31.0);
    float cell = floor(u * 26.0);
    vec2 dot5 = floor(vec2(fract(u * 26.0) * 3.0, fract(aSeed.y * 9.0) * 5.0));
    float ink = step(0.42, hash(cell * 3.1 + column * 7.7 + dot5.x * 1.3 + dot5.y * 2.9 + floor(uTime * 3.0 + lot * 9.0)));
    float fall = 1.0 - fract(cell / 26.0 + uTime * (0.16 + 0.2 * lot) + lot);
    float y = -0.8 + 1.65 * cell / 26.0;
    vec3 p = mid + vec3(side * (0.6 + 0.052 * column + dot5.x * 0.011) * wide, y + dot5.y * 0.0085, -0.12 * lot);
    form(uCode, p, ink * (pow(fall, 5.0) * 1.3 + 0.07) * smoothstep(-0.8, -0.5, y) * smoothstep(0.85, 0.6, y), mix(uKey, uSpark, pow(fall, 9.0)));
  }
  if (uRows > 0.004) { // PLANNING: the work divides into parts, and those into theirs
    float cycle = fract(uTime * 0.13) * 5.2;
    float gone = 1.0 - smoothstep(4.7, 5.2, cycle);
    float n = 1.0 + floor(aSeed.z * 6.0);
    float depth = n < 2.5 ? 1.0 : 2.0;
    vec2 a = planNode(floor((n - 1.0) * 0.5));
    vec2 b = planNode(n);
    vec2 q;
    float light;
    if (aSeed.y < 0.55) {
      float s = u;
      q = vec2(mix(a.x + 0.045, b.x - 0.045, s), mix(a.y, b.y, smoothstep(0.25, 0.75, s))) + (fract(aSeed.y * 71.0) - 0.5) * 0.008;
      light = step(depth - 0.7 + s * 0.7, cycle) * (0.42 + 0.7 * exp(-pow((fract(uTime * 0.6) - s) * 5.0, 2.0)));
    } else {
      float root = step(aSeed.z, 0.12);
      vec2 node = root > 0.5 ? planNode(0.0) : b;
      float angle = u * 6.283;
      float ringAt = aSeed.y < 0.82 ? 0.042 : 0.02 * sqrt(fract(aSeed.y * 91.0));
      q = node + vec2(cos(angle), sin(angle)) * ringAt;
      float born = root > 0.5 ? 0.0 : depth;
      light = smoothstep(born, born + 0.15, cycle) * (0.75 + 1.2 * exp(-pow((cycle - born - 0.15) * 3.0, 2.0)));
    }
    form(uRows, mid + vec3(q.x * side * wide, q.y, 0.05), light * gone, mix(uSpark, uKey, depth * 0.35));
  }
  if (uShed > 0.004) { // COORDINATING: one small figure for each agent really at work, and what passes between them
    float id = floor(aSeed.z * uCrew);
    float place = (id + 0.5) / uCrew;
    float a = 3.1416 * mix(1.02, -0.02, place);
    vec3 spot = mid + vec3(cos(a) * 1.16 * wide, sin(a) * 0.78 - 0.08 + 0.02 * sin(uTime * 1.1 + id * 2.0), 0.0);
    float round = aSeed.x * 6.283;
    float busy = 0.75 + 0.25 * sin(uTime * 2.6 + id * 1.9);
    if (aSeed.y < 0.26) {
      vec3 p = spot + vec3(cos(round) * 0.05, 0.06 + sin(round) * 0.062, 0.0) + (fract(aSeed.y * 43.0) - 0.5) * 0.012;
      form(uShed, p, busy, uSpark);
    } else if (aSeed.y < 0.5) {
      float arch = aSeed.x * 3.1416;
      vec3 p = spot + vec3(cos(arch) * 0.115, -0.09 + sin(arch) * 0.07, 0.0) + (fract(aSeed.y * 43.0) - 0.5) * 0.012;
      form(uShed, p, busy * 0.8, uKey);
    } else {
      vec3 away = normalize(spot - mid);
      vec3 p = mix(mid + away * vec3(0.5, 0.62, 0.0), spot - away * 0.15, aSeed.x) + (fract(aSeed.y * 97.0) - 0.5) * vec3(0.012);
      float packet = pow(fract(aSeed.x * 1.5 * (aSeed.y < 0.78 ? -1.0 : 1.0) + uTime * 0.7 + id * 0.37), 7.0);
      form(uShed, p, 0.08 + 1.3 * packet, mix(uRim, uSpark, packet));
    }
  }
  if (uMake > 0.004) { // MAKING SOMETHING: three ribbons of colour wind up around it
    float strand = floor(aSeed.z * 3.0);
    float h = aSeed.x;
    float a = strand * 2.094 + h * 8.0 - uTime * 1.1;
    float r = (1.02 - 0.42 * h) * wide + edge * 0.05 * (0.4 + h);
    vec3 p = mid + vec3(cos(a) * r, -0.72 + 1.56 * h + sin(a) * 0.05 + edge * 0.02, sin(a) * r);
    float wave = pow(fract(h - uTime * 0.35 + strand * 0.33), 2.0);
    form(uMake, p, soft * sin(h * 3.1416) * (0.35 + 0.9 * wave) * (1.0 - hiddenBehind(p)),
      mix(mix(uRim, uSpark, smoothstep(0.1, 0.6, h)), uKey, smoothstep(0.55, 1.0, h) * 0.8));
  }
  if (uBars > 0.004) { // MUSIC: bars of light stand round it, one for each note: the bass at the shoulders, the highest at the crown
    vec2 q;
    float light;
    float note = 0.0;
    if (aSeed.y < 0.17 && aSeed.z < 0.75) { // every beat throws a ring outward
      float a = aSeed.x * 6.283;
      float r = 0.78 + 1.15 * uSince * (1.0 - 0.45 * min(uSince, 1.0)) + (aSeed.z - 0.375) * 0.03;
      q = vec2(cos(a), sin(a)) * r;
      light = uSong * 0.9 * exp(-uSince * 4.6);
      note = 0.7;
    } else {
      float bar = floor(u * 34.0);
      note = (bar + 0.5) / 34.0;
      float a = mix(-0.62, 1.555, note);
      float sway = 0.3 * pow(0.5 + 0.5 * sin(uTime * (2.0 + 2.2 * hash(bar)) + hash(bar + 3.0) * 6.283), 2.0);
      float tall = 0.035 + mix(sway, 0.46 * noteAt(note), uSong);
      vec2 dir = vec2(cos(a), sin(a));
      float w = fract(aSeed.y * 23.0) * 2.0 - 1.0;
      q = dir * (0.73 + 0.05 * uSong * uKick + tall * aSeed.z) + vec2(-dir.y, dir.x) * w * 0.014;
      q.x *= side;
      light = 0.42 + 0.62 * aSeed.z + 0.4 * uSong * uKick;
    }
    vec3 p = mid + vec3(q.x * wide, q.y, -0.2);
    form(uBars, p, smoothstep(-0.62, -0.4, q.y) * light, mix(uRim, uSpark, note));
  }
  if (uAsk > 0.004) { // WAITING FOR YOU: a halo that calls, a ring at a time
    float a = aSeed.x * 6.283;
    float call = fract(uTime * 0.42);
    float still = step(aSeed.z, 0.55);
    float r = mix(0.74 + 0.5 * call, 0.72, still) + edge * mix(0.01, 0.016, still);
    vec3 p = mid + vec3(cos(a) * r * wide, sin(a) * r, -0.25);
    form(uAsk, p, soft * mix((1.0 - call) * 0.8, 0.55 + 0.25 * sin(uTime * 2.6), still) * smoothstep(-0.55, -0.3, sin(a) * r), mix(uKey, uSpark, still));
  }
}

void main() {
  vec3 n0 = normalize(aNor + 0.0001);
  float surface = 1.0 - step(0.5, aKind);
  float isEye = step(0.5, aKind) * (1.0 - step(1.5, aKind));
  float isFree = step(1.5, aKind) * (1.0 - step(2.5, aKind));
  float isAura = step(2.5, aKind);

  float hy = aPos.y - CHIN;
  float head = smoothstep(0.08, 0.26, hy);
  float front = smoothstep(0.0, 0.6, n0.z);
  float around = atan(aPos.x, aPos.z);
  vec3 home = aPos;
  float glow = 0.0;
  float lift = 0.0;

  // ATTENTIVE: the face warms a little.
  glow += uAttend * head * front * 0.2;

  // RIPPLE: a ring spreading from the middle of the face, for a click, the talk button, a finished job.
  float reach = distance(aPos, vec3(0.0, CHIN + 0.5, 0.35));
  float ring = exp(-pow((reach - uRipple.x * 1.7) * 8.0, 2.0)) * exp(-uRipple.x * 2.2) * uRipple.y;
  glow += ring * 0.8;
  lift += ring * 0.05;

  // THINKING: bands of streaks circle the head at their own speeds, both ways; waves climb the body toward it.
  float band = floor(hy * 10.0);
  float streak = pow(0.5 + 0.5 * sin(around * 2.0 + uTime * (hash(band) - 0.5) * 5.0 + hash(band + 7.0) * 6.283), 5.0);
  float climb = pow(0.5 + 0.5 * sin(aPos.y * 7.0 - uTime * 4.5), 10.0);
  glow += uThink * mix(climb * 0.55, streak * 1.1, head);
  lift += uThink * head * streak * 0.02 * aSeed.z;

  // RESEARCH: latitude and longitude, turning slowly.
  float lat = smoothstep(0.9, 1.0, abs(sin(hy * 22.0)));
  float lon = smoothstep(0.9, 1.0, abs(sin(around * 4.0 + uTime * 0.5)));
  glow += uGrid * max(lat, lon) * mix(0.35, 1.0, head) * 0.9;

  // PLAN: a beam travels down the front and leaves lines of writing behind it.
  float row = floor(aPos.y * 14.0);
  float inked = step(fract(aPos.y * 14.0), 0.3) * step(0.12, hash(row + 3.0));
  float belowChin = CHIN - aPos.y;
  float pageHalf = max(0.4 * smoothstep(0.1, -0.05, belowChin), clamp(0.16 + (belowChin - 0.1) * 1.9, 0.2, 1.0));
  float across = mix(aPos.x / (pageHalf * 1.8), around / 3.7, head) + 0.5;
  float text = inked * step(0.0, across) * step(across, 0.7 + 0.3 * hash(row));
  float page = mix(front, smoothstep(-0.45, 0.0, n0.z), head);
  float beamY = 1.15 - min(fract(uTime * 0.28) / 0.6, 1.0) * 2.4;
  float beam = exp(-pow((aPos.y - beamY) * 14.0, 2.0));
  glow += uRows * page * (text * smoothstep(beamY, beamY + 0.05, aPos.y) * mix(0.66, 0.42, head) + beam * 0.6);

  // LOOKING AT YOUR SCREEN: the line of light passes over the figure too, and what it passed stays lit for a moment.
  float scanAt = CHIN + 0.5 + 0.7 * sin(uTime * 1.7);
  float passed = (aPos.y - scanAt) * -sign(cos(uTime * 1.7));
  glow += uScan * front * (exp(-pow((aPos.y - scanAt) * 17.0, 2.0)) * 1.1 + step(0.0, passed) * exp(-passed * 5.0) * 0.35);

  // ACTING: pulses leave the chest for the sides, one for each press.
  float fromChest = distance(aPos, vec3(0.0, CHIN - 0.45, 0.3));
  glow += uAct * surface * pow(0.5 + 0.5 * sin(fromChest * 7.0 - uTime * 7.8), 7.0) * exp(-fromChest * 0.55) * mix(0.35, 0.95, front);

  // CODE: the falling signs run down the figure as well.
  float codeCol = floor(aPos.x * 19.0);
  float codeRow = floor(aPos.y * 24.0);
  float codeFall = 1.0 - fract(codeRow / 24.0 * 0.7 + uTime * (0.2 + 0.25 * hash(codeCol)) + hash(codeCol + 5.0));
  glow += uCode * front * step(0.25, fract(aPos.x * 19.0)) * step(0.3, fract(aPos.y * 24.0)) * step(0.3, hash(codeCol * 3.0 + codeRow)) * pow(codeFall, 4.0) * 1.15;

  // MAKING: colour winds up the figure.
  float wind = pow(0.5 + 0.5 * sin(around * 1.5 + aPos.y * 7.0 - uTime * 2.6), 6.0);
  glow += uMake * surface * wind * mix(0.75, 0.55, head);

  // MUSIC: columns rising and falling on the body, each with a bright cap; the face stays clear.
  float cell = aPos.x * 8.0 + 0.5;
  float played = noteAt(abs(floor(cell)) / 8.0);
  float level = -1.0 + (0.45 + 0.55 * mix(0.5 + 0.5 * sin(uTime * 1.6 + hash(floor(cell)) * 6.283), played * 0.8, uSong)) * 2.0;
  float cap = exp(-pow((aPos.y - level) * 18.0, 2.0));
  glow += uBars * (1.0 - head) * front * step(0.18, fract(cell)) * (step(aPos.y, level) * 0.4 + cap * 0.9);

  // HEARING: your voice enters at both ears and runs across the face and down into the shoulders, as loud as it was.
  float fromEar = distance(vec3(abs(aPos.x), aPos.yz), vec3(0.34, CHIN + 0.5, 0.0));
  float heard = heardAt(fromEar / 1.6);
  float earRing = pow(0.5 + 0.5 * sin(fromEar * 34.0 - uTime * 9.0), 2.0) * exp(-fromEar * 0.9);
  glow += uHear * surface * (0.06 + earRing * (0.06 + heard * 1.15) + exp(-fromEar * fromEar * 34.0) * (0.3 + uLoud * 1.3));
  lift += uHear * earRing * heard * 0.012;
  lift += uHear * step(aSeed.x, 0.1) * heard * heard * 0.3 * aSeed.z;

  // SPEAKING: every syllable leaves the mouth and rolls out over the face, the neck and the shoulders.
  float fromMouth = distance(aPos, vec3(0.0, MOUTH, 0.34));
  float said = heardAt(fromMouth / 1.7);
  float sayRing = pow(0.5 + 0.5 * sin(fromMouth * 15.0 - uTime * 8.0), 2.0);
  float carry = exp(-fromMouth * 0.45) * mix(0.5, 1.0, front);
  glow += uSpeak * surface * carry * (0.05 + said * (0.14 + 0.42 * sayRing));
  lift += uSpeak * said * sayRing * 0.01 * carry;
  // a few grains are thrown off the surface by a loud syllable and fall back as it passes
  lift += uSpeak * step(aSeed.x, 0.05) * said * said * (0.06 + 0.24 * aSeed.z) * (1.0 - front);
  float now = uHist[0];
  // the mouth is a soft light that opens with the voice, and nothing else is drawn on the face
  vec2 lips = vec2(aPos.x / 0.17, (aPos.y - MOUTH) / (0.045 + 0.06 * now));
  glow += uSpeak * surface * front * exp(-dot(lips, lips)) * (0.12 + 0.75 * now);

  // THE WHOLE FIGURE takes the voice in, as the orb does: it swells with the loudness and jumps with each syllable.
  float voiced = max(uHear, uSpeak);
  home = vec3(0.0, -0.4, 0.0) + (home - vec3(0.0, -0.4, 0.0)) * (1.0 + voiced * (0.03 * uLoud + 0.022 * uBeat) + uBars * uSong * (0.02 * uPump + 0.035 * uKick));

  // EYES: they open from a closed line and blink; reading, they jump along a line of text and back. The head's own grains
  // are drawn in to them, so they are made of the head and not laid on it.
  float blinkAt = fract(uTime * 0.23);
  float shut = smoothstep(0.0, 0.03, blinkAt) * (1.0 - smoothstep(0.03, 0.09, blinkAt));
  float open = uEyes * (1.0 - 0.93 * shut);
  float gaze = (floor(fract(uTime * 0.42) * 5.0) / 4.0 - 0.5) * 0.05 * uEyes * uGaze;
  if (isEye > 0.5) {
    home.y = EYE.y + (home.y - EYE.y) * open;
    home.x += gaze;
  }
  vec2 fromEye = vec2(abs(aPos.x - gaze) - EYE.x, aPos.y - EYE.y);
  vec2 eyeSq = EYE_HALF * EYE_HALF;
  float halo = exp(-(fromEye.x * fromEye.x / (3.2 * eyeSq.x) + fromEye.y * fromEye.y / (10.0 * eyeSq.y)));
  float drawn = open * exp(-(fromEye.x * fromEye.x / (2.0 * eyeSq.x) + fromEye.y * fromEye.y / (4.4 * eyeSq.y))) * front * head * surface;
  float lineX = clamp(fromEye.x, -EYE_HALF.x * 0.8, EYE_HALF.x * 0.8);
  float outer = smoothstep(EYE.x - 1.7 * EYE_HALF.x, EYE.x - 0.9 * EYE_HALF.x, abs(aPos.x - gaze));
  float bridge = exp(-(aPos.x * aPos.x / (0.5 * EYE.x * EYE.x) + fromEye.y * fromEye.y / (14.0 * eyeSq.y)));
  home.x += sign(aPos.x - gaze + 0.0001) * (lineX - fromEye.x) * drawn * 0.55 * outer;
  home.y -= fromEye.y * drawn * 0.55 * outer;
  glow += drawn * 0.7 + open * (halo * 0.45 + bridge * 0.22) * front * head * surface;
  lift -= open * halo * outer * front * head * 0.03;
  vec2 inEye = vec2(abs(aPos.x) - EYE.x, aPos.y - EYE.y) / EYE_HALF;
  float core = exp(-(inEye.x * inEye.x * 1.1 + inEye.y * inEye.y * 2.6));

  // ERROR: a few slices at a time slip sideways and flare.
  float slice = floor(aPos.y * 16.0);
  float beat = floor(uTime * 7.0);
  float slip = (hash(slice + beat * 1.7) - 0.5) * step(0.72, hash(slice * 3.1 + beat));
  home.x += uGlitch * slip * 0.22 * surface;
  glow += uGlitch * abs(slip) * 0.9;

  // ASLEEP: a slow swell, in and out.
  home *= 1.0 + uSleep * 0.012 * sin(uTime * 1.2);

  // SENDING: a third of the grains on the sides of the head keep leaving it, lifting and fading.
  float leaving = uShed * step(aSeed.x, 0.32) * head * surface * smoothstep(0.1, 0.3, abs(aPos.x));
  float trip = fract(uTime * 0.25 + aSeed.y);
  home += leaving * 0.9 * vec3(sign(aPos.x) * trip * (0.5 + aSeed.z),
    trip * trip * 0.35 + (aSeed.z - 0.5) * trip * 0.3, (aSeed.x - 0.16) * trip);
  glow += leaving * (1.0 - trip) * 0.6;
  float fade = 1.0 - leaving * trip;

  // FREE LIGHT, OVERHEAD: a comet while XENIO starts, a whole ring when something is done. A circle about a tipped axis
  // that swings round, always clear of the crown, hidden where it passes behind the head.
  float overhead = max(uLoad, uDone);
  sumPos = vec3(0.0);
  sumColor = vec3(0.0);
  sumWeight = 0.0;
  sumLight = 0.0;
  float isComet = uLoad / max(uLoad + uDone, 0.0001);
  float tip = 0.2;
  float swing = uTime * 0.4;
  vec3 axis = vec3(sin(tip) * cos(swing), cos(tip), sin(tip) * sin(swing));
  vec3 ringU = normalize(cross(vec3(0.0, 1.0, 0.0), axis));
  vec3 ringV = cross(axis, ringU);
  vec3 ringC = vec3(0.0, CHIN + 1.17 + 0.015 * sin(uTime * 0.9), 0.0);
  float ringR = overhead * 0.42;
  vec3 fromRing = aPos - ringC;
  float off = dot(fromRing, axis);
  vec3 inPlane = fromRing - off * axis;
  float gap = max(abs(length(inPlane) - ringR) - 0.016, 0.0);
  float thrown = pow(fract(atan(dot(inPlane, ringV), dot(inPlane, ringU)) / 6.283 - uTime * 0.32), 2.5);
  glow += overhead * surface * exp(-(gap * gap + off * off) / 0.03) * mix(0.5, 1.3 * thrown, isComet);

  // THE AURA: grains keep leaving the outline of the figure, curl as they rise and fade out, thrown further by a loud
  // voice. A few are motes that circle the figure slowly instead.
  float auraLight = 0.0;
  float age = 0.0;
  if (isAura > 0.5) {
    float pace = 0.1 + 0.16 * aSeed.y;
    age = fract(uTime * pace + aSeed.z);
    float life = floor(uTime * pace + aSeed.z);
    float lot = hash(aSeed.x * 91.0 + life);
    float force = 0.18 + 0.34 * lot * lot + 0.42 * heardAt(age) + voiced * 0.3 * uBeat + uBars * uSong * (0.16 * uPump + 0.3 * uKick);
    vec2 outward = normalize(n0.xy + 0.0001);
    float curl = sin(uTime * 0.7 + aPos.y * 5.0 + aSeed.x * 3.0) + 0.6 * sin(uTime * 0.43 - aPos.x * 7.0 + lot * 6.283);
    vec2 path = outward * age * force + vec2(-outward.y, outward.x) * curl * 0.11 * age * age + vec2(0.0, 0.16 * age * age);
    home = aPos + vec3(path, 0.02 * curl * age);
    auraLight = uAura * smoothstep(0.0, 0.07, age) * pow(1.0 - age, 1.7) * (0.34 + 0.75 * lot * lot) * (1.0 + 1.3 * heardAt(age) + voiced * 0.8 * uLoud + uBars * uSong * (0.7 * uPump + 1.1 * uKick))
      * smoothstep(-0.78, -0.2, aPos.y);
    if (aSeed.x < 0.05) {
      float a = aSeed.y * 6.283 + uTime * (0.08 + 0.1 * aSeed.z) * (aSeed.z > 0.5 ? 1.0 : -1.0);
      float r = 0.62 + 0.75 * lot;
      home = vec3(cos(a) * r, CHIN + 0.35 + (aSeed.z - 0.5) * 1.7 + 0.05 * sin(uTime * 0.6 + aSeed.y * 9.0), sin(a) * r * 0.7);
      auraLight = uAura * (0.35 + 0.4 * sin(uTime * (0.5 + aSeed.y) + aSeed.z * 20.0)) * smoothstep(0.0, 0.15, age) * smoothstep(1.0, 0.85, age);
      auraLight *= mix(1.0, 0.0, smoothstep(0.1, -0.1, home.z) * smoothstep(0.5, 0.3, abs(home.x)));
    }
  }

  float free = 0.0;
  float along = 0.0;
  if (isFree > 0.5) {
    float angle = aSeed.x * 6.283;
    float edge = aSeed.y * 2.0 - 1.0;
    float run = fract(aSeed.x - uTime * 0.32);
    float tail = pow(run, 2.5);
    float width = 0.016 * mix(1.0, (0.25 + 1.5 * tail) * sqrt(smoothstep(1.0, 0.965, run)), isComet);
    float radius = ringR + overhead * edge * width;
    vec3 loop = ringC + radius * (cos(angle) * ringU + sin(angle) * ringV) + axis * (aSeed.z - 0.5) * 0.008;
    float body = 1.0 - edge * edge;
    float ringLight = overhead * mix(body * (0.75 + 0.2 * sin(angle - uTime * 1.1)), body * (0.04 + 1.5 * tail), isComet);
    vec2 inHead = vec2(loop.x / 0.48, (loop.y - CHIN - 0.52) / 0.56);
    float hidden = smoothstep(0.02, -0.06, loop.z) * smoothstep(1.0, 0.86, dot(inHead, inHead));
    ringLight *= (1.0 - hidden) * mix(0.55, 1.0, smoothstep(-0.3, 0.2, loop.z));

    // THE VOICE'S RIBBON: strands that leave the head to both sides, level with the mouth, so the face stays clear.
    // Their height at any point is how loud the voice was when that piece of it was said, so real words roll outward, and
    // a pause is a flat, fading thread.
    float s = aSeed.x * 2.0 - 1.0;
    along = abs(s);
    float strand = floor(aSeed.z * ${f(STRANDS)});
    float loud = heardAt(along * 0.96);
    float env = smoothstep(0.0, 0.26, along) * (1.0 - smoothstep(0.5, 1.0, along));
    float quick = sin(along * (17.0 + strand * 2.6) - uTime * (8.0 + strand * 0.7) + strand * 1.9);
    float slow = sin(along * 5.0 - uTime * 2.1 + strand * 1.05);
    float height = env * (0.012 + 0.4 * loud) * (quick * 0.55 + slow * 0.75) * (1.0 - strand * 0.09);
    float spray = step(0.74, fract(aSeed.y * 7.13));
    float loose = (fract(aSeed.y * 31.7) - 0.5) * mix(0.007 + 0.012 * loud, 0.05 + 0.3 * loud, spray) * env;
    vec3 ribbon = vec3(sign(s) * mix(0.43, uReach, along), MOUTH + 0.1 + height + loose + 0.05 * along * along,
      0.02 + 0.1 * env * sin(strand * 1.7 + along * 6.0 - uTime * 2.0));
    float ribbonLight = uSpeak * (1.0 - smoothstep(0.42, 1.0, along)) * (0.12 + 0.95 * loud) * mix(0.8, 0.42, spray);

    // YOUR VOICE, COMING IN: the same strands the other way round, from both sides into the ears. What you say now is
    // at the outer end and runs in to the head.
    float came = heardAt((1.0 - along) * 0.55);
    float inEnv = smoothstep(0.0, 0.3, along) * (1.0 - smoothstep(0.55, 1.0, along));
    float inQuick = sin(along * (19.0 + strand * 2.2) + uTime * (10.0 + strand * 0.8) + strand * 2.3);
    float inSlow = sin(along * 6.0 + uTime * 2.6 + strand * 1.05);
    float inHeight = inEnv * (0.014 + 0.46 * came) * (inQuick * 0.5 + inSlow * 0.7) * (1.0 - strand * 0.09);
    float inLoose = (fract(aSeed.y * 31.7) - 0.5) * mix(0.007 + 0.012 * came, 0.05 + 0.34 * came, spray) * inEnv;
    vec3 inflow = vec3(sign(s) * mix(0.43, uReach, along), CHIN + 0.5 + inHeight + inLoose,
      0.02 + 0.12 * inEnv * sin(strand * 1.7 + along * 6.0 + uTime * 2.0));
    float inflowLight = uHear * (1.0 - smoothstep(0.5, 1.0, along)) * (0.14 + 0.95 * came) * mix(0.8, 0.42, spray);

    float comes = uHear / max(uHear + uSpeak, 0.0001);
    float strandTint = fract(aSeed.z * ${f(STRANDS)} * 0.381);
    vec3 ribbonColor = mix(mix(vec3(1.0), uSpark, smoothstep(0.0, 0.14, along)), mix(uRim, uKey, strandTint * 0.55), smoothstep(0.08, 0.62, along + strandTint * 0.22 - 0.1));
    vec3 ringColor = mix(uSpark, uKey, 0.35 + 0.35 * sin(aSeed.x * 6.283 + uTime * 0.6));
    formations();
    form(voiced, mix(ribbon, inflow, comes), (ribbonLight + inflowLight) / max(voiced, 0.0001), ribbonColor);
    form(overhead, loop, ringLight / max(overhead, 0.0001), ringColor);
    home = sumPos / max(sumWeight, 0.0001);
    sumColor /= max(sumWeight, 0.0001);
    free = sumLight;
  }

  // Each grain wanders a hair around its place, so the figure is never perfectly still.
  vec3 drift = vec3(sin(uTime * (0.5 + aSeed.x) + aSeed.y * 6.283), cos(uTime * (0.4 + aSeed.y) + aSeed.z * 6.283),
    sin(uTime * (0.45 + aSeed.z) + aSeed.x * 6.283));
  // ULTRA: every grain of the surface falls into line, the crown first. The lines are where slanted planes cut the figure, so they
  // bend round the face and the shoulders, and they climb slowly into the head. No light is added: it is the same dust, in order.
  float inLine = 0.0;
  float shown = 1.0; // the lines end where the figure lies flat to the cut (its crown): no loose grains there
  if (uOrder > 0.001 && surface > 0.5) {
    inLine = smoothstep(0.0, 1.0, uOrder * 1.9 - 0.9 * clamp((1.0 - aPos.y) * 0.5 + 0.12 * (aSeed.y - 0.5), 0.0, 1.0));
    vec3 cut = normalize(vec3(0.05 * sin(uTime * 0.11), 0.9, 0.43));
    float height = dot(aPos, cut) * LINES - uTime * 0.32;
    vec3 along = cut - n0 * dot(cut, n0); // it slides on the surface, never off it
    float slope = dot(along, along);
    home += along * ((floor(height) + 0.5 - height) / LINES / max(slope, 0.16)) * inLine;
    shown = mix(1.0, smoothstep(0.1, 0.3, slope), inLine);
    lift += inLine * 0.018 * pow(0.5 + 0.5 * sin(dot(aPos, cut) * 3.2 - uTime * 0.9), 6.0); // a slow swell goes up through them
  }
  vec3 p = home + (drift * 0.007 * (1.0 - 0.9 * inLine) + n0 * lift) * surface;

  // POSE: the head turns about the base of the neck, the turn fading out down it so it bends; then the whole figure.
  float bend = smoothstep(-0.05, 0.3, hy);
  vec3 pivot = vec3(0.0, CHIN + 0.02, 0.0);
  p = turn(p - pivot, uHead.xy * bend);
  vec3 n = turn(n0, uHead.xy * bend);
  float cr = cos(uHead.z * bend), sr = sin(uHead.z * bend);
  p = vec3(cr * p.x - sr * p.y, sr * p.x + cr * p.y, p.z) + pivot;
  n = vec3(cr * n.x - sr * n.y, sr * n.x + cr * n.y, n.z);
  p = turn(p, uBody);
  n = turn(n, uBody);

  float persp = CAMERA / (CAMERA - p.z);
  vec2 screen = p.xy * persp;
  vec2 away = screen - uPointer.xy;
  float near = exp(-dot(away, away) * 14.0) * uPointer.z;
  screen += normalize(away + 0.0001) * near * 0.09;
  vec2 at = uCenter + screen * uScale;
  gl_Position = vec4(at, 0.0, 1.0);
  // the light thins out before the canvas ends, so no edge ever shows as a cut
  float edge = smoothstep(1.0, 0.74, at.y) * smoothstep(1.0, 0.86, abs(at.x));

  // LIGHTING: a black, glossy solid. Dark where it faces you, bright along the rim, one soft light from above-left, a
  // faint bounce under the jaw. What faces away is almost gone, which is what makes points read as a solid.
  vec3 toCamera = normalize(vec3(-p.xy, CAMERA - p.z));
  float facing = dot(n, toCamera);
  float rim = pow(1.0 - clamp(abs(facing), 0.0, 1.0), 2.4);
  float key = max(dot(n, normalize(vec3(-0.5, 0.8, 0.55))), 0.0);
  float bounce = max(dot(n, normalize(vec3(0.0, -0.85, 0.5))), 0.0);
  float light = 0.08 + 0.45 * key * key + 1.1 * rim + 0.7 * pow(bounce, 3.0);
  // while a pattern shows, the rest of the surface steps back for it
  light *= 1.0 - 0.3 * max(max(max(max(uGrid, uRows), max(uBars, uThink)), max(max(uHear, uEyes), uSpeak)), max(max(uScan, uAct), max(uCode, uMake)));
  float lit = glow + near * 0.45;
  light += lit;
  light *= 1.0 + surface * (voiced * (0.3 * uLoud + 0.25 * uBeat) + uBars * uSong * (0.25 * uPump + 0.5 * uKick));
  light = mix(light, 0.9 * open * core, isEye);
  light *= mix(1.0, 0.36 + 0.14 * sin(uTime * 1.2), uSleep);
  light *= fade * mix(0.1, 1.0, smoothstep(-0.2, 0.15, facing));
  // THE HEM: from the chest down the body fades into the dark and is gone before the surface stops
  float hem = mix(smoothstep(-1.0, -0.3, aPos.y), smoothstep(-0.98, -0.6, aPos.y), uRows);
  light *= hem;
  light *= 0.85 + 0.15 * sin(uTime * 1.3 + aSeed.x * 40.0);
  light *= shown;
  light = mix(light, free, isFree);
  light = mix(light, max(auraLight, 0.0) * (1.0 - uOrder * (aSeed.x < 0.05 ? 1.0 : 0.72)), isAura); // at Ultra the loose dust steps back
  light *= uDensity;

  // COLOUR: two lights of two colours, one from each side, and the pattern's own on top; where the light piles up it
  // goes toward white, as real light does.
  float sideLight = smoothstep(-0.55, 0.75, n.x * 0.85 - n.y * 0.55 + 0.18 * sin(uTime * 0.35));
  vec3 color = mix(uKey, uRim, sideLight * 0.92);
  color = mix(color, uSpark, clamp(lit * 1.3, 0.0, 0.92));
  color = mix(color, uSpark, step(0.94, aSeed.y) * 0.6);
  color = mix(color, mix(uSpark, vec3(1.0), 0.35), isEye);
  color = mix(color, sumColor, isFree);
  // the aura turns slowly through the phase's own colours, round the figure and out along each grain's way
  float hue = 0.5 + 0.5 * sin(atan(home.y - 0.3, home.x) * 1.5 + uTime * 0.32);
  vec3 auraColor = mix(mix(uKey, uRim, smoothstep(0.1, 0.8, hue)), uSpark, smoothstep(0.25, 0.9, age * 0.75 + 0.35 * (1.0 - hue)) * 0.75);
  color = mix(color, auraColor, isAura);
  vColor = mix(color, vec3(1.0), 0.45 * smoothstep(1.0, 1.9, light) * (1.0 - isFree));

  gl_PointSize = max(1.0, uSize * (0.8 + 0.7 * min(light, 1.6)) * persp * (0.75 + 0.5 * aSeed.y) * (1.0 + 0.35 * isFree + isAura * (0.25 + 1.3 * step(aSeed.x, 0.05))));
  vAlpha = clamp(light, 0.0, 1.0) * edge;
}
`;

export const FRAG = `
precision mediump float;
varying float vAlpha;
varying vec3 vColor;
void main() {
  float a = smoothstep(0.5, 0.25, length(gl_PointCoord - 0.5)) * vAlpha;
  gl_FragColor = vec4(vColor * a, a);
}
`;
