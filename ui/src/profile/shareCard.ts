import type { DsaAward, DsaProfile } from "../api/types";
import { XENIO_PATH } from "../components/XenioMark";

/**
 * The shareable profile card (2026-12-08: "in sharable image format flexing xenio"). Drawn on a canvas here, from the
 * learner's own record only, as a 1200x630 PNG (the size link previews and most feeds use). Nothing is uploaded.
 */

export const CARD_W = 1200;
export const CARD_H = 630;

export type Tier = "bronze" | "silver" | "gold" | "legend";

export const TIERS: Record<string, Tier> = {
  first_solve: "bronze", no_hints: "bronze", first_medium: "bronze", explainer: "bronze", streak_3: "bronze", comeback: "bronze", polyglot: "bronze",
  first_hard: "silver", streak_7: "silver", solves_10: "silver", clean_5: "silver", stage_1: "silver", easy_25: "silver", medium_25: "silver",
  sheet_section: "silver", sheet_25: "silver",
  teacher: "gold", streak_30: "gold", solves_50: "gold", easy_50: "gold", medium_50: "gold", hard_10: "gold", classics_25: "gold", stage_7: "gold",
  sheet_50: "gold",
  solves_100: "legend", hard_25: "legend", classics_all: "legend", sheet_100: "legend", streak_100: "legend",
};
const TIER_RANK: Record<Tier, number> = { bronze: 1, silver: 2, gold: 3, legend: 4 };
export const TIER_COLOR: Record<Tier, [string, string]> = {
  bronze: ["#e0a27a", "#8a5233"], silver: ["#e6ebf2", "#8a94a3"], gold: ["#ffd873", "#b9842a"], legend: ["#c9b5ff", "#5f8cff"],
};
export const LEVEL_COLOR = { Easy: "#4fd1b5", Medium: "#f2c14e", Hard: "#f46a6a" } as const;

export function tierOf(key: string): Tier {
  return TIERS[key] ?? "bronze";
}

/** Earned achievements, best first (then newest). */
export function bestAwards(awards: DsaAward[]): DsaAward[] {
  return awards.filter((a) => a.earned)
    .sort((a, b) => TIER_RANK[tierOf(b.key)] - TIER_RANK[tierOf(a.key)] || (b.earned ?? "").localeCompare(a.earned ?? ""));
}

function round(ctx: CanvasRenderingContext2D, x: number, y: number, w: number, h: number, r: number) {
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
}

const FONT = `-apple-system, BlinkMacSystemFont, "SF Pro Display", "Segoe UI", system-ui, sans-serif`;

export function drawCard(ctx: CanvasRenderingContext2D, p: DsaProfile, name: string, picture: HTMLImageElement | null = null) {
  const W = CARD_W, H = CARD_H;
  // ground and glow
  ctx.fillStyle = "#08090b";
  ctx.fillRect(0, 0, W, H);
  let g = ctx.createRadialGradient(180, 60, 0, 180, 60, 620);
  g.addColorStop(0, "rgba(120,160,255,0.30)");
  g.addColorStop(1, "rgba(120,160,255,0)");
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, W, H);
  g = ctx.createRadialGradient(W - 120, H, 0, W - 120, H, 520);
  g.addColorStop(0, "rgba(201,181,255,0.18)");
  g.addColorStop(1, "rgba(201,181,255,0)");
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, W, H);
  ctx.strokeStyle = "rgba(255,255,255,0.035)";
  ctx.lineWidth = 1;
  for (let x = 0; x < W; x += 40) { ctx.beginPath(); ctx.moveTo(x + 0.5, 0); ctx.lineTo(x + 0.5, H); ctx.stroke(); }
  for (let y = 0; y < H; y += 40) { ctx.beginPath(); ctx.moveTo(0, y + 0.5); ctx.lineTo(W, y + 0.5); ctx.stroke(); }
  round(ctx, 1, 1, W - 2, H - 2, 28);
  ctx.strokeStyle = "rgba(255,255,255,0.10)";
  ctx.stroke();

  // brand
  ctx.save();
  ctx.translate(56, 46);
  ctx.scale(30 / 512, 30 / 512);
  ctx.fillStyle = "#f5f5f7";
  ctx.fill(new Path2D(XENIO_PATH));
  ctx.restore();
  ctx.fillStyle = "#f5f5f7";
  ctx.font = `650 20px ${FONT}`;
  ctx.textBaseline = "middle";
  if ("letterSpacing" in ctx) (ctx as unknown as { letterSpacing: string }).letterSpacing = "4px";
  ctx.fillText("XENIO", 98, 62);
  if ("letterSpacing" in ctx) (ctx as unknown as { letterSpacing: string }).letterSpacing = "0px";
  ctx.fillStyle = "#8b909a";
  ctx.font = `500 16px ${FONT}`;
  ctx.textAlign = "right";
  ctx.fillText("DSA profile", W - 56, 62);
  ctx.textAlign = "left";

  // who (with the learner's picture, when there is one)
  let nx = 56;
  if (picture) {
    ctx.save();
    ctx.beginPath(); ctx.arc(56 + 44, 150, 44, 0, Math.PI * 2); ctx.closePath(); ctx.clip();
    ctx.drawImage(picture, 56, 106, 88, 88);
    ctx.restore();
    ctx.strokeStyle = "#a9c8ff"; ctx.lineWidth = 3;
    ctx.beginPath(); ctx.arc(56 + 44, 150, 45.5, 0, Math.PI * 2); ctx.stroke();
    nx = 168;
  }
  ctx.fillStyle = "#f5f5f7";
  ctx.font = `700 58px ${FONT}`;
  ctx.textBaseline = "alphabetic";
  ctx.fillText(name.length > 18 ? `${name.slice(0, 17)}…` : name, nx, picture ? 150 : 168);
  ctx.fillStyle = "#a9c8ff";
  ctx.font = `600 24px ${FONT}`;
  ctx.fillText(`Level ${p.xp.level} · ${p.xp.title}`, picture ? nx + 2 : 58, picture ? 188 : 210);
  ctx.fillStyle = "#8b909a";
  ctx.font = `500 20px ${FONT}`;
  ctx.fillText(`${p.xp.points.toLocaleString()} XP${p.xp.next ? ` · ${(p.xp.next - p.xp.points).toLocaleString()} to the next level` : " · top level"}`, 58, 242);
  // XP bar
  const share = p.xp.next ? Math.max(0, Math.min(1, (p.xp.points - p.xp.floor) / (p.xp.next - p.xp.floor))) : 1;
  round(ctx, 58, 262, 520, 8, 4);
  ctx.fillStyle = "rgba(255,255,255,0.08)";
  ctx.fill();
  if (share > 0) {
    round(ctx, 58, 262, Math.max(8, 520 * share), 8, 4);
    const bar = ctx.createLinearGradient(58, 0, 578, 0);
    bar.addColorStop(0, "#a9c8ff");
    bar.addColorStop(1, "#c9b5ff");
    ctx.fillStyle = bar;
    ctx.fill();
  }

  // solved ring
  const cx = 1010, cy = 200, r = 92;
  const solved = p.xp.solved ?? { Easy: 0, Medium: 0, Hard: 0 };
  const total = solved.Easy + solved.Medium + solved.Hard;
  ctx.lineCap = "round";
  ctx.lineWidth = 14;
  ctx.strokeStyle = "rgba(255,255,255,0.08)";
  ctx.beginPath(); ctx.arc(cx, cy, r, 0, Math.PI * 2); ctx.stroke();
  let start = -Math.PI / 2;
  const gap = total > 1 ? 0.06 : 0;
  for (const level of ["Easy", "Medium", "Hard"] as const) {
    if (!solved[level]) continue;
    const sweep = (solved[level] / total) * Math.PI * 2;
    ctx.strokeStyle = LEVEL_COLOR[level];
    ctx.beginPath(); ctx.arc(cx, cy, r, start + gap / 2, start + Math.max(sweep - gap / 2, gap / 2 + 0.001)); ctx.stroke();
    start += sweep;
  }
  ctx.lineCap = "butt";
  ctx.textAlign = "center";
  ctx.fillStyle = "#f5f5f7";
  ctx.font = `700 52px ${FONT}`;
  ctx.fillText(String(total), cx, cy + 12);
  ctx.fillStyle = "#8b909a";
  ctx.font = `500 17px ${FONT}`;
  ctx.fillText("solved", cx, cy + 40);
  ctx.textAlign = "left";
  let lx = 880;
  for (const level of ["Easy", "Medium", "Hard"] as const) {
    ctx.fillStyle = LEVEL_COLOR[level];
    ctx.beginPath(); ctx.arc(lx + 6, 330, 6, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = "#c9ccd3";
    ctx.font = `500 17px ${FONT}`;
    const label = `${level} ${solved[level]}`;
    ctx.fillText(label, lx + 18, 336);
    lx += 18 + ctx.measureText(label).width + 22;
  }

  // stat tiles
  const tiles: [string, string][] = [
    [`${p.streak.current}`, p.streak.current === 1 ? "day streak" : "day streak"],
    [`${p.streak.best}`, "best streak"],
    [`${p.active_days}`, "active days"],
    [`${p.solved ? Math.round((p.hint_free / p.solved) * 100) : 0}%`, "without hints"],
  ];
  tiles.forEach(([big, small], i) => {
    const x = 56 + i * 150, y = 306;
    round(ctx, x, y, 136, 92, 16);
    ctx.fillStyle = "rgba(255,255,255,0.045)";
    ctx.fill();
    ctx.fillStyle = i === 0 && p.streak.current > 0 ? "#ffb35c" : "#f5f5f7";
    ctx.font = `700 34px ${FONT}`;
    ctx.fillText(big, x + 18, y + 50);
    ctx.fillStyle = "#8b909a";
    ctx.font = `500 15px ${FONT}`;
    ctx.fillText(small, x + 18, y + 76);
  });

  // the last 26 weeks
  const weeks = 26, cell = 13, step = 17;
  const days = p.year.slice(-weeks * 7);
  const firstDow = days.length ? new Date(`${days[0]!.day}T12:00:00`).getDay() : 0;
  const hx = 56, hy = 440;
  ctx.fillStyle = "#8b909a";
  ctx.font = `500 15px ${FONT}`;
  ctx.fillText("Last 6 months", hx, hy - 12);
  days.forEach((d, i) => {
    const slot = i + firstDow;
    const col = Math.floor(slot / 7), row = slot % 7;
    if (col >= weeks + 1) return;
    round(ctx, hx + col * step, hy + row * step, cell, cell, 3);
    ctx.fillStyle = d.solved >= 4 ? "#a9c8ff" : d.solved === 3 ? "rgba(169,200,255,0.75)" : d.solved === 2 ? "rgba(169,200,255,0.5)"
      : d.solved === 1 ? "rgba(169,200,255,0.28)" : "rgba(255,255,255,0.06)";
    ctx.fill();
  });

  // achievements
  const earned = bestAwards(p.awards);
  const ax = 560, ay = 440;
  ctx.fillStyle = "#8b909a";
  ctx.font = `500 15px ${FONT}`;
  ctx.fillText(`Achievements · ${earned.length} of ${p.awards.length}`, ax, ay - 12);
  let px = ax, py = ay;
  for (const a of earned.slice(0, 6)) {
    ctx.font = `600 16px ${FONT}`;
    const w = ctx.measureText(a.name).width + 44;
    if (px + w > W - 56) { px = ax; py += 44; }
    if (py > ay + 44) break;
    const [light, dark] = TIER_COLOR[tierOf(a.key)];
    round(ctx, px, py, w, 34, 17);
    const pill = ctx.createLinearGradient(px, py, px + w, py + 34);
    pill.addColorStop(0, `${dark}66`);
    pill.addColorStop(1, `${dark}22`);
    ctx.fillStyle = pill;
    ctx.fill();
    ctx.strokeStyle = `${light}88`;
    ctx.lineWidth = 1;
    ctx.stroke();
    ctx.fillStyle = light;
    ctx.beginPath(); ctx.arc(px + 18, py + 17, 5, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = "#f5f5f7";
    ctx.fillText(a.name, px + 30, py + 23);
    px += w + 10;
  }
  if (!earned.length) {
    ctx.fillStyle = "#c9ccd3";
    ctx.font = `500 17px ${FONT}`;
    ctx.fillText("The first one is a solve away.", ax, ay + 22);
  }

  // the promise
  ctx.fillStyle = "#6b7079";
  ctx.font = `500 15px ${FONT}`;
  ctx.fillText("Every solve typed by hand on XENIO · no pasted or copied solutions count", 56, H - 34);
}

/** The card as a PNG, or null where the browser cannot draw (it then says so). */
export async function renderCard(p: DsaProfile, name: string, scale = 2): Promise<Blob | null> {
  const canvas = document.createElement("canvas");
  canvas.width = CARD_W * scale;
  canvas.height = CARD_H * scale;
  let ctx: CanvasRenderingContext2D | null = null;
  try { ctx = canvas.getContext("2d"); } catch { ctx = null; }
  if (!ctx) return null;
  ctx.scale(scale, scale);
  let picture: HTMLImageElement | null = null;
  if (p.avatar) {
    picture = await new Promise<HTMLImageElement | null>((resolve) => {
      const img = new Image();
      img.onload = () => resolve(img);
      img.onerror = () => resolve(null);
      img.src = p.avatar!;
    });
  }
  drawCard(ctx, p, name, picture);
  return new Promise((resolve) => canvas.toBlob((b) => resolve(b), "image/png"));
}
