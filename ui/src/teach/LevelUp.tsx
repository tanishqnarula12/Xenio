// Level ups and XP you can see (2026-12-14: "I didn't even know I levelled up, I just saw I'm on level 2"). The sidebar's profile chip
// already follows the coach's XP on every page; this watches it. More XP than last seen: a small "+N XP" floats up from the chip.
// A higher level: a short celebration (the ring fills, the level rolls over, light bursts on the beat), closed with Esc, a click or the button.
// What was last seen is kept in this browser, so each level is celebrated once. Reduced motion: a plain fade, no sparks.
import { gsap } from "gsap";
import { Sparkles } from "lucide-react";
import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import type { DsaProfile } from "../api/types";
import { MOTION, useReducedMotion } from "../motion/motion";

type Xp = DsaProfile["xp"];
export const SEEN_KEY = "xenio.dsa.seen";
const SPARKS = 12;

function readSeen(): { level: number; points: number } | null {
  try {
    const v = JSON.parse(localStorage.getItem(SEEN_KEY) ?? "null");
    return v && typeof v.level === "number" && typeof v.points === "number" ? v : null;
  } catch { return null; }
}
function writeSeen(xp: Xp) {
  try { localStorage.setItem(SEEN_KEY, JSON.stringify({ level: xp.level, points: xp.points })); } catch { /* private mode: nothing kept */ }
}

/** What changed since the XP was last seen here: the points gained and a level reached, if any. The first time, nothing (it is noted). */
export function useXpChange(xp: Xp | undefined): { gained: number; level: Xp | null; clearLevel: () => void; tick: number } {
  const [gained, setGained] = useState(0);
  const [level, setLevel] = useState<Xp | null>(null);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    if (!xp) return;
    const seen = readSeen();
    writeSeen(xp);
    if (!seen) return;
    if (xp.points > seen.points) { setGained(xp.points - seen.points); setTick((t) => t + 1); }
    if (xp.level > seen.level) setLevel(xp);
  }, [xp?.points, xp?.level]);  // eslint-disable-line react-hooks/exhaustive-deps
  return { gained, level, clearLevel: () => setLevel(null), tick };
}

/** "+N XP" rising from the profile chip, once per gain. */
export function XpGain({ amount, tick }: { amount: number; tick: number }) {
  const el = useRef<HTMLSpanElement>(null);
  const reduced = useReducedMotion();
  useLayoutEffect(() => {
    if (!tick || !el.current) return;
    const ctx = gsap.context(() => {
      const chip = el.current?.closest(".me-chip");
      if (reduced) {
        gsap.fromTo(el.current, { autoAlpha: 0 }, { autoAlpha: 1, duration: MOTION.base, yoyo: true, repeat: 1, repeatDelay: 1.2 });
        return;
      }
      gsap.timeline()
        .fromTo(el.current, { autoAlpha: 0, y: 6, scale: 0.9 }, { autoAlpha: 1, y: -14, scale: 1, duration: MOTION.slow, ease: MOTION.ease })
        .to(el.current, { autoAlpha: 0, y: -26, duration: MOTION.slow, ease: MOTION.easeIn }, "+=1.1");
      if (chip) gsap.fromTo(chip, { boxShadow: "0 0 0 0 rgba(128,170,255,0)" }, { boxShadow: "0 0 0 4px rgba(128,170,255,.28)", duration: 0.35, yoyo: true, repeat: 1, ease: "sine.inOut" });
    });
    return () => ctx.revert();
  }, [tick, reduced]);
  if (!tick) return null;
  return <span ref={el} className="xp-gain tabular" role="status" aria-live="polite">+{amount} XP</span>;
}

/** The celebration for a new level. One lead (the badge: the ring fills, the old number rolls out, the new one lands as the ring closes);
 *  every accent (shockwave, rays, sparks, a thump) lands on that same beat; the text and the bar follow it, overlapping. Afterwards only the
 *  aura and the card's edge keep turning, slowly. Reduced motion: an opacity fade, nothing moving. */
export function LevelUpCelebration({ xp, onClose }: { xp: Xp; onClose: () => void }) {
  const root = useRef<HTMLDivElement>(null);
  const reduced = useReducedMotion();
  const gid = useId().replace(/:/g, "");
  const share = xp.next ? Math.max(0, Math.min(1, (xp.points - xp.floor) / (xp.next - xp.floor))) : 1;
  const R = 54, C = 2 * Math.PI * R;
  const from = Math.max(1, xp.level - 1);

  useEffect(() => {
    const keys = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", keys);
    return () => window.removeEventListener("keydown", keys);
  }, [onClose]);

  useLayoutEffect(() => {
    if (!root.current) return;
    const ctx = gsap.context(() => {
      const q = gsap.utils.selector(root);
      if (reduced) {
        gsap.set(q(".lvl-num--old, .lvl-shock, .lvl-spark"), { autoAlpha: 0 });
        gsap.from(q(".lvl-scrim, .lvl-card"), { autoAlpha: 0, duration: MOTION.base });
        return;
      }
      const BEAT = 1.0;  // the ring closes here; everything that isn't support lands on it
      const tl = gsap.timeline({ defaults: { ease: MOTION.ease } });
      tl.from(q(".lvl-scrim"), { autoAlpha: 0, duration: MOTION.base }, 0)
        .from(q(".lvl-card"), { autoAlpha: 0, scale: 0.94, y: 16, duration: MOTION.slow }, 0.05)
        .fromTo(q(".lvl-ring__fill"), { strokeDashoffset: C }, { strokeDashoffset: 0, duration: 0.85, ease: "power2.inOut" }, 0.15)
        .from(q(".lvl-aura"), { autoAlpha: 0, scale: 0.6, duration: 0.9 }, 0.2)
        // the odometer: the old level leaves upward, the new one rises into place as the ring closes
        .to(q(".lvl-num--old"), { yPercent: -100, autoAlpha: 0, duration: 0.28, ease: "power2.in" }, BEAT - 0.2)
        .fromTo(q(".lvl-num--new"), { yPercent: 100, autoAlpha: 0, scale: 0.85 }, { yPercent: 0, autoAlpha: 1, scale: 1, duration: 0.5, ease: "back.out(1.8)" }, BEAT - 0.08)
        // the beat
        .fromTo(q(".lvl-badge"), { scale: 1 }, { scale: 1.07, duration: 0.12, ease: "power2.out", yoyo: true, repeat: 1 }, BEAT)
        .fromTo(q(".lvl-shock"), { scale: 0.85, autoAlpha: 0.75 }, { scale: 2.1, autoAlpha: 0, duration: 0.8, ease: "power2.out" }, BEAT)
        .fromTo(q(".lvl-rays"), { autoAlpha: 0, scale: 0.7, rotate: -20 }, { autoAlpha: 0.55, scale: 1, rotate: 0, duration: 0.9 }, BEAT - 0.05)
        // support, overlapping the lead with uneven gaps
        .from(q(".lvl-kicker"), { autoAlpha: 0, y: 8, duration: MOTION.base }, 0.5)
        .from(q(".lvl-text h2"), { autoAlpha: 0, y: 10, duration: 0.4 }, 0.58)
        .from(q(".lvl-text .meta"), { autoAlpha: 0, y: 8, duration: MOTION.base }, 0.72)
        .from(q(".lvl-bar"), { autoAlpha: 0, duration: MOTION.base }, 0.8)
        .fromTo(q(".lvl-bar span"), { scaleX: 0 }, { scaleX: 1, duration: 0.7, ease: "power2.out" }, BEAT + 0.05)
        .from(q(".lvl-text .btn"), { autoAlpha: 0, y: 6, duration: MOTION.base }, 0.95)
        .fromTo(q(".lvl-text h2"), { backgroundPosition: "100% 0" }, { backgroundPosition: "0% 0", duration: 1.1, ease: "power1.inOut" }, BEAT + 0.15);
      // sparks: uneven angles, distances and starts, so the burst reads as light, not a clock face
      q(".lvl-spark").forEach((s, i) => {
        const angle = (i / SPARKS) * Math.PI * 2 + Math.sin(i * 7.3) * 0.22;
        const dist = 74 + ((i * 37) % 5) * 9;
        const at = BEAT + ((i * 13) % 4) * 0.025;
        tl.fromTo(s, { x: 0, y: 0, scale: 0.4, autoAlpha: 0 },
          { x: Math.cos(angle) * dist, y: Math.sin(angle) * dist, scale: 1, autoAlpha: 1, duration: 0.55, ease: "expo.out" }, at)
          .to(s, { autoAlpha: 0, scale: 0.2, duration: 0.45, ease: "power1.in" }, at + 0.45);
      });
      // after the entrance: only the aura and rays drift, slowly enough to be felt rather than watched
      gsap.to(q(".lvl-aura"), { rotate: 360, duration: 14, ease: "none", repeat: -1 });
      gsap.to(q(".lvl-rays"), { rotate: "-=360", duration: 40, ease: "none", repeat: -1, delay: BEAT + 0.9 });
    }, root);
    return () => ctx.revert();
  }, [reduced, C]);

  return createPortal(
    <div className="lvl" ref={root} role="dialog" aria-modal="true" aria-labelledby="lvl-title">
      <div className="lvl-scrim" onClick={onClose} />
      <div className={`lvl-card${reduced ? "" : " lvl-card--live"}`}>
        <div className="lvl-badge" aria-hidden="true">
          <span className="lvl-rays" />
          <span className="lvl-aura" />
          <span className="lvl-shock" />
          <svg viewBox="0 0 128 128" className="lvl-ring">
            <defs>
              <linearGradient id={`lvlg${gid}`} x1="0" y1="0" x2="1" y2="1">
                <stop offset="0" stopColor="#a9c8ff" /><stop offset=".55" stopColor="#c9b5ff" /><stop offset="1" stopColor="#ffd58a" />
              </linearGradient>
            </defs>
            <circle cx="64" cy="64" r={R} className="lvl-ring__track" />
            <circle cx="64" cy="64" r={R} className="lvl-ring__fill" stroke={`url(#lvlg${gid})`} strokeDasharray={C} strokeDashoffset={0} transform="rotate(-90 64 64)" />
          </svg>
          <span className="lvl-nums">
            {from !== xp.level && <span className="lvl-num lvl-num--old tabular">{from}</span>}
            <span className="lvl-num lvl-num--new tabular">{xp.level}</span>
          </span>
          {Array.from({ length: SPARKS }, (_, i) => <span key={i} className={`lvl-spark lvl-spark--${i % 3}`} />)}
        </div>
        <div className="lvl-text">
          <p className="lvl-kicker"><Sparkles size={14} aria-hidden="true" /> Level up</p>
          <h2 id="lvl-title">Level {xp.level} · {xp.title}</h2>
          <p className="meta tabular">{xp.points} XP{xp.next ? ` · ${xp.next - xp.points} to level ${xp.level + 1}` : " · the top level"}</p>
          <div className="lvl-bar" aria-hidden="true"><span style={{ width: `${share * 100}%` }} /></div>
          <button type="button" className="btn btn--primary" autoFocus onClick={onClose}>Keep going</button>
        </div>
      </div>
    </div>,
    document.body,
  );
}
