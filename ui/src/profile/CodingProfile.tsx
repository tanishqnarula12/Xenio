import {
  Award, Brain, Camera, Check, Copy, Download, Flame, Heart, Layers, Map as MapIcon, Pencil, RotateCcw, Share2, ShieldCheck, Target, Trophy, Type, X, Zap,
  type LucideIcon,
} from "lucide-react";
import { useEffect, useLayoutEffect, useMemo, useRef, useState, type FormEvent } from "react";
import type { DsaAward, DsaProfile } from "../api/types";
import { Button, ErrorNote, IconButton } from "../components/ui";
import { useApp } from "../state/context";
import { href } from "../state/router";
import { useResource } from "../state/useResource";
import { DayDetail, dayName } from "../teach/DayDetail";
import { bestAwards, LEVEL_COLOR, renderCard, TIER_COLOR, tierOf, type Tier } from "./shareCard";

const TIER_WORDS: Record<Tier, string> = { bronze: "Bronze", silver: "Silver", gold: "Gold", legend: "Legendary" };

function iconOf(key: string): LucideIcon {
  if (key.startsWith("streak")) return Flame;
  if (key.startsWith("sheet")) return Layers;
  if (key.startsWith("stage")) return MapIcon;
  if (key.startsWith("classics")) return Target;
  if (key === "explainer" || key === "teacher") return Brain;
  if (key === "no_hints" || key === "clean_5") return ShieldCheck;
  if (key === "comeback") return RotateCcw;
  if (key === "polyglot") return Type;
  if (key.startsWith("easy") || key.startsWith("medium") || key.startsWith("hard") || key === "first_medium" || key === "first_hard") return Zap;
  return Trophy;
}

export function initials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  return ((parts[0]?.[0] ?? "X") + (parts[1]?.[0] ?? "")).toUpperCase();
}

/** The avatar with the XP ring around it (progress to the next level). */
/** A picture the learner chose, shrunk on this Mac to a 256 px square JPEG before it is saved (small, and no metadata survives). */
export async function shrinkPicture(file: File): Promise<string> {
  if (!/^image\/(png|jpeg|webp|heic|heif|gif)$/.test(file.type)) throw new Error("choose a picture: PNG, JPEG or WebP");
  if (file.size > 25_000_000) throw new Error("that picture is too large");
  const url = URL.createObjectURL(file);
  try {
    const img = await new Promise<HTMLImageElement>((resolve, reject) => {
      const el = new Image();
      el.onload = () => resolve(el);
      el.onerror = () => reject(new Error("that picture could not be read"));
      el.src = url;
    });
    for (const [px, q] of [[256, 0.86], [200, 0.78], [160, 0.7]] as const) {
      const canvas = document.createElement("canvas");
      canvas.width = canvas.height = px;
      const ctx = canvas.getContext("2d");
      if (!ctx) throw new Error("this browser cannot resize pictures");
      const side = Math.min(img.naturalWidth, img.naturalHeight);
      ctx.drawImage(img, (img.naturalWidth - side) / 2, (img.naturalHeight - side) / 2, side, side, 0, 0, px, px);
      const out = canvas.toDataURL("image/jpeg", q);
      if (out.length < 190_000) return out;
    }
    throw new Error("that picture stays too large even when shrunk");
  } finally {
    URL.revokeObjectURL(url);
  }
}

export function Avatar({ name, share, size = 96, src }: { name: string; share: number; size?: number; src?: string | null }) {
  const r = size / 2 - 4, c = 2 * Math.PI * r;
  return (
    <div className="cp-avatar" style={{ width: size, height: size }}>
      <svg width={size} height={size} aria-hidden="true">
        <defs>
          <linearGradient id={`cp-ring-${size}`} x1="0" x2="1" y1="0" y2="1"><stop offset="0" stopColor="#a9c8ff" /><stop offset="1" stopColor="#c9b5ff" /></linearGradient>
        </defs>
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="rgba(255,255,255,.08)" strokeWidth="3" />
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke={`url(#cp-ring-${size})`} strokeWidth="3" strokeLinecap="round"
          strokeDasharray={`${c * Math.max(0.001, Math.min(1, share))} ${c}`} transform={`rotate(-90 ${size / 2} ${size / 2})`} />
      </svg>
      {src ? <img className="cp-avatar__face cp-avatar__img" src={src} alt="" /> : <span className="cp-avatar__face" style={{ fontSize: size * 0.32 }}>{initials(name)}</span>}
    </div>
  );
}

export function Ring({ solved }: { solved: Record<"Easy" | "Medium" | "Hard", number> }) {
  const total = solved.Easy + solved.Medium + solved.Hard;
  const r = 62, c = 2 * Math.PI * r;
  let offset = 0;
  return (
    <div className="cp-ring">
      <svg width="160" height="160" viewBox="0 0 160 160" role="img" aria-label={`${total} solved: ${solved.Easy} Easy, ${solved.Medium} Medium, ${solved.Hard} Hard`}>
        <circle cx="80" cy="80" r={r} fill="none" stroke="rgba(255,255,255,.07)" strokeWidth="10" />
        {(["Easy", "Medium", "Hard"] as const).map((level) => {
          if (!solved[level]) return null;
          const len = (solved[level] / total) * c;
          const el = <circle key={level} cx="80" cy="80" r={r} fill="none" stroke={LEVEL_COLOR[level]} strokeWidth="10"
            strokeDasharray={`${Math.max(len - (total > 1 ? 4 : 0), 1)} ${c}`} strokeDashoffset={-offset} transform="rotate(-90 80 80)" strokeLinecap="round" />;
          offset += len;
          return el;
        })}
      </svg>
      <div className="cp-ring__mid"><strong className="tabular">{total}</strong><span>solved</span></div>
    </div>
  );
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

function YearHeat({ year }: { year: DsaProfile["year"] }) {
  const { cells, months, cols } = useMemo(() => {
    const first = year.length ? new Date(`${year[0]!.day}T12:00:00`).getDay() : 0;
    const cells = [...Array.from({ length: first }, () => null), ...year];
    const cols = Math.ceil(cells.length / 7);
    const months: { col: number; name: string }[] = [];
    let last = -1;
    cells.forEach((d, i) => {
      if (!d) return;
      const m = Number(d.day.slice(5, 7)) - 1;
      const col = Math.floor(i / 7);
      if (m !== last && (!months.length || col - months[months.length - 1]!.col >= 3)) { months.push({ col, name: MONTHS[m]! }); last = m; }
      else if (m !== last) last = m;
    });
    return { cells, months, cols };
  }, [year]);
  const total = year.reduce((n, d) => n + d.solved, 0);
  const saved = year.filter((d) => d.saved).length;
  const [picked, setPicked] = useState<string | null>(null);
  const scroll = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => { if (scroll.current) scroll.current.scrollLeft = scroll.current.scrollWidth; }, []); // too narrow for a year: now first, not a year ago
  return (
    <div className="cp-heat">
      <p className="cp-heat__title"><strong className="tabular">{total}</strong> solve{total === 1 ? "" : "s"} in the past year</p>
      <div className="cp-heat__scroll" ref={scroll}>
        <div className="cp-heat__months" style={{ gridTemplateColumns: `repeat(${cols}, var(--cp-cell))` }} aria-hidden="true">
          {months.map((m) => <span key={`${m.col}-${m.name}`} style={{ gridColumn: `${m.col + 1} / span 3` }}>{m.name}</span>)}
        </div>
        <div className="cp-heat__grid" role="group" aria-label={`${total} problems solved in the past year: pick a day to see what you did`}>
          {cells.map((d, i) => d
            ? <button type="button" key={d.day} title={`${d.day}: ${d.solved} solved${d.solved >= 5 ? " · on fire" : ""}${d.saved ? " · covered by a lifeline" : ""}`} aria-label={`${dayName(d.day)}: ${d.solved} solved${d.saved ? ", covered by a lifeline" : ""}`}
                aria-pressed={picked === d.day} onClick={() => setPicked((v) => v === d.day ? null : d.day)}
                className={`cp-heat__day lvl-${Math.min(d.solved, 4)} ${d.solved >= 5 ? "is-fire" : ""} ${d.saved ? "is-saved" : ""} ${picked === d.day ? "is-picked" : ""}`}
                style={{ animationDelay: `${Math.min(i, 400) * 2}ms` }}>{d.solved >= 5 ? <Flame size={11} aria-hidden="true" /> : d.saved && <Heart size={10} aria-hidden="true" />}</button>
            : <span key={`pad-${i}`} className="cp-heat__day is-pad" />)}
        </div>
      </div>
      <div className="cp-heat__legend meta" aria-hidden="true">{saved > 0 && <span className="cp-heat__saved"><span className="cp-heat__day is-saved"><Heart size={10} /></span> {saved} day{saved === 1 ? "" : "s"} saved by a lifeline</span>}Less {[0, 1, 2, 3, 4].map((n) => <span key={n} className={`cp-heat__day lvl-${n}`} />)} More</div>
      {picked && <DayDetail day={picked} onClose={() => setPicked(null)} />}
    </div>
  );
}

function Badge({ award }: { award: DsaAward }) {
  const tier = tierOf(award.key);
  const Icon = iconOf(award.key);
  const [light, dark] = TIER_COLOR[tier];
  return (
    <li className={`cp-badge ${award.earned ? "is-earned" : "is-locked"} tier-${tier}`}
      title={`${award.what}${award.earned ? ` · earned ${award.earned.slice(0, 10)}` : " · not yet"}`}>
      <span className="cp-badge__medal" style={award.earned ? { background: `linear-gradient(145deg, ${light}, ${dark})` } : undefined}>
        <Icon size={22} aria-hidden="true" />
      </span>
      <strong>{award.name}</strong>
      <span className="meta">{award.earned ? TIER_WORDS[tier] : award.what}</span>
    </li>
  );
}

function PictureEdit({ name, share, src }: { name: string; share: number; src: string | null }) {
  const { app } = useApp();
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const save = async (avatar: string) => {
    setBusy(true); setError(null);
    try { await app.api.changeLearning({ action: "dsa_avatar", avatar }); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  const pick = async (file: File | undefined) => {
    if (!file) return;
    try { await save(await shrinkPicture(file)); } catch (e) { setError((e as Error).message); }
    if (input.current) input.current.value = "";
  };
  return (
    <div className="cp-pic">
      <button type="button" className="cp-pic__btn" onClick={() => input.current?.click()} disabled={busy} aria-label={src ? "Change your profile picture" : "Add a profile picture"}>
        <Avatar name={name} share={share} src={src} />
        <span className="cp-pic__over" aria-hidden="true"><Camera size={20} /></span>
      </button>
      <input ref={input} type="file" accept="image/png,image/jpeg,image/webp,image/heic" hidden onChange={(e) => void pick(e.target.files?.[0])} aria-label="Profile picture file" />
      {src && <button type="button" className="cp-pic__remove" disabled={busy} onClick={() => void save("")}>Remove</button>}
      {error && <ErrorNote message={error} />}
    </div>
  );
}

function NameEdit({ name, onDone }: { name: string; onDone: () => void }) {
  const { app } = useApp();
  const [value, setValue] = useState(name);
  const [error, setError] = useState<string | null>(null);
  const save = async (e: FormEvent) => {
    e.preventDefault();
    try {
      await app.api.changeLearning({ action: "dsa_settings", handle: value });
      onDone();
    } catch (err) {
      setError((err as Error).message);
    }
  };
  return (
    <form className="cp-name-edit" onSubmit={save} aria-label="Your profile name">
      <input value={value} maxLength={24} autoFocus placeholder="Your name or handle" onChange={(e) => setValue(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Escape") onDone(); }} />
      <IconButton label="Save the name" icon={Check} type="submit" />
      <IconButton label="Cancel" icon={X} onClick={onDone} />
      {error && <ErrorNote message={error} />}
    </form>
  );
}

function ShareDialog({ profile, name, onClose }: { profile: DsaProfile; name: string; onClose: () => void }) {
  const [blob, setBlob] = useState<Blob | null>(null);
  const [url, setUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  const [copied, setCopied] = useState<string | null>(null);
  useEffect(() => {
    let gone = false;
    let made: string | null = null;
    void renderCard(profile, name).then((b) => {
      if (gone) return;
      if (!b) { setFailed(true); return; }
      made = URL.createObjectURL(b);
      setBlob(b);
      setUrl(made);
    });
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => { gone = true; if (made) URL.revokeObjectURL(made); window.removeEventListener("keydown", onKey); };
  }, [profile, name, onClose]);
  const file = `xenio-dsa-${(name || "profile").toLowerCase().replace(/[^a-z0-9]+/g, "-")}.png`;
  const copy = async () => {
    if (!blob) return;
    try {
      await navigator.clipboard.write([new ClipboardItem({ "image/png": blob })]);
      setCopied("Copied: paste it anywhere.");
    } catch {
      setCopied("This browser would not copy pictures: download it instead.");
    }
  };
  return (
    <div className="scrim" onClick={onClose}>
      <div className="dialog cp-share" role="dialog" aria-modal="true" aria-label="Share your DSA profile" onClick={(e) => e.stopPropagation()}>
        <div className="cp-share__head">
          <h2 className="dialog__title">Share your profile</h2>
          <IconButton label="Close" icon={X} onClick={onClose} />
        </div>
        {failed ? <ErrorNote message="This browser could not draw the picture." />
          : url ? <img className="cp-share__img" src={url} alt={`${name}'s XENIO DSA profile card`} />
          : <div className="cp-share__img cp-share__img--wait" aria-busy="true">Drawing your card…</div>}
        <p className="meta">A 1200 × 630 picture made on this Mac from your own record. Nothing is uploaded.</p>
        <div className="dialog__actions">
          {copied && <span className="meta cp-share__said" role="status">{copied}</span>}
          <Button variant="secondary" disabled={!blob} onClick={() => void copy()}><Copy size={14} aria-hidden="true" /> Copy image</Button>
          {url ? <a className="btn btn--primary" href={url} download={file}><Download size={14} aria-hidden="true" /> Download PNG</a>
            : <Button variant="primary" disabled><Download size={14} aria-hidden="true" /> Download PNG</Button>}
        </div>
      </div>
    </div>
  );
}

function Bar({ label, value, total, color, plain = false }: { label: string; value: number; total: number; color?: string; plain?: boolean }) {
  const share = total ? Math.min(1, value / total) : 0;
  return (
    <div className="cp-bar">
      <div className="cp-bar__row"><span>{label}</span><span className="tabular meta">{value}{total && !plain ? ` / ${total}` : ""}</span></div>
      <div className="cp-bar__track"><span style={{ width: `${share * 100}%`, ...(color ? { background: color } : {}) }} /></div>
    </div>
  );
}

/** "20 Dec", with the year only when it is another one. */
function solvedOn(at: string): string {
  const day = new Date(`${at.slice(0, 10)}T12:00:00`);
  return day.toLocaleDateString(undefined, { day: "numeric", month: "short", ...(day.getFullYear() === new Date().getFullYear() ? {} : { year: "numeric" }) });
}

function Profile({ p }: { p: DsaProfile }) {
  const [editing, setEditing] = useState(false);
  const [sharing, setSharing] = useState(false);
  const name = p.handle || "You";
  const solved = p.xp.solved ?? { Easy: 0, Medium: 0, Hard: 0 };
  const share = p.xp.next ? (p.xp.points - p.xp.floor) / (p.xp.next - p.xp.floor) : 1;
  const earned = bestAwards(p.awards);
  const next = p.awards.filter((a) => !a.earned).slice(0, 3);
  const hintFree = p.solved ? Math.round((p.hint_free / p.solved) * 100) : 0;
  const since = p.since ? new Date(p.since).toLocaleDateString(undefined, { month: "short", year: "numeric" }) : null;
  const maxSkill = Math.max(1, ...p.skills.map((s) => s.solved));

  return (
    <div className="cp">
      <section className="cp-hero" aria-label="Your coding profile">
        <PictureEdit name={name} share={share} src={p.avatar ?? null} />
        <div className="cp-hero__who">
          {editing ? <NameEdit name={p.handle} onDone={() => setEditing(false)} /> : (
            <h2 className="cp-hero__name">
              {name}
              <IconButton label={p.handle ? "Change your profile name" : "Set your profile name"} icon={Pencil} onClick={() => setEditing(true)} />
            </h2>
          )}
          <p className="cp-hero__rank"><span className="cp-level">Lv {p.xp.level}</span> {p.xp.title}</p>
          <div className="cp-xp" aria-label={`${p.xp.points} XP`}>
            <div className="cp-xp__track"><span style={{ width: `${Math.max(0, Math.min(1, share)) * 100}%` }} /></div>
            <p className="meta tabular">{p.xp.points.toLocaleString()} XP{p.xp.next ? ` · ${(p.xp.next - p.xp.points).toLocaleString()} to level ${p.xp.level + 1}` : " · top level"}{since ? ` · coding since ${since}` : ""}</p>
          </div>
        </div>
        <div className="cp-hero__actions">
          <Button variant="primary" onClick={() => setSharing(true)}><Share2 size={14} aria-hidden="true" /> Share card</Button>
          <a className="btn btn--secondary" href={href("learn")}>Practise</a>
        </div>
      </section>

      <div className="cp-grid">
        <section className="cp-panel cp-solved" aria-label="Solved">
          <Ring solved={solved} />
          <div className="cp-solved__levels">
            {(["Easy", "Medium", "Hard"] as const).map((level) => (
              <div key={level} className="cp-level-row">
                <span style={{ color: LEVEL_COLOR[level] }}>{level}</span><strong className="tabular">{solved[level]}</strong>
              </div>
            ))}
            <p className="meta tabular">{p.tried} tried · {p.solved} solved honestly</p>
          </div>
        </section>

        <section className="cp-panel cp-stats" aria-label="Habits">
          <div className={`cp-stat ${p.streak.current ? "is-hot" : ""}`}><Flame size={18} aria-hidden="true" /><strong className="tabular">{p.streak.current}</strong><span>day streak</span></div>
          <div className="cp-stat"><Trophy size={18} aria-hidden="true" /><strong className="tabular">{p.streak.best}</strong><span>best streak</span></div>
          <div className="cp-stat"><ShieldCheck size={18} aria-hidden="true" /><strong className="tabular">{hintFree}%</strong><span>without hints</span></div>
          <div className="cp-stat"><Brain size={18} aria-hidden="true" /><strong className="tabular">{p.explained}</strong><span>explained back</span></div>
        </section>
      </div>

      <section className="cp-panel" aria-label="Activity"><YearHeat year={p.year} /></section>

      <section className="cp-panel" aria-labelledby="cp-badges-h">
        <div className="cp-panel__head">
          <h3 id="cp-badges-h"><Award size={16} aria-hidden="true" /> Achievements</h3>
          <span className="meta tabular">{earned.length} of {p.awards.length}</span>
        </div>
        {earned.length > 0 && <ul className="cp-badges">{earned.map((a) => <Badge key={a.key} award={a} />)}</ul>}
        {next.length > 0 && (
          <>
            <p className="cp-sub">Next up</p>
            <ul className="cp-badges">{next.map((a) => <Badge key={a.key} award={a} />)}</ul>
          </>
        )}
        <details className="cp-all">
          <summary>Every achievement</summary>
          <ul className="cp-badges">{p.awards.map((a) => <Badge key={a.key} award={a} />)}</ul>
        </details>
      </section>

      <div className="cp-grid">
        <section className="cp-panel" aria-labelledby="cp-skills-h">
          <div className="cp-panel__head"><h3 id="cp-skills-h">Skills</h3></div>
          {p.skills.length ? p.skills.map((s) => <Bar key={s.name} label={s.name} value={s.solved} total={maxSkill} plain />)
            : <p className="meta">Your skills show here as you solve.</p>}
        </section>
        <section className="cp-panel" aria-labelledby="cp-prog-h">
          <div className="cp-panel__head"><h3 id="cp-prog-h">Progress</h3></div>
          <Bar label="Roadmap stages mastered" value={p.stages.done} total={p.stages.total} />
          <Bar label="Classic interview problems" value={p.classics.solved} total={p.classics.total} color="#f2c14e" />
          {p.sheets.map((s) => <Bar key={s.name} label={s.name} value={s.solved} total={s.total} color="#4fd1b5" />)}
          {p.languages.length > 0 && (
            <p className="cp-langs">{p.languages.map((l) => <span key={l.name} className="cp-chip">{l.name} <b className="tabular">{l.solved}</b></span>)}</p>
          )}
        </section>
      </div>

      {p.recent.length > 0 && (
        <section className="cp-panel" aria-labelledby="cp-recent-h">
          <div className="cp-panel__head"><h3 id="cp-recent-h">Recent solves</h3></div>
          <ul className="cp-recent">
            {p.recent.map((r) => (
              <li key={r.id}>
                <span className="cp-dot" style={{ background: LEVEL_COLOR[r.level as keyof typeof LEVEL_COLOR] ?? "#8b909a" }} />
                <span className="cp-recent__title">{r.title}</span>
                {r.source && <span className="meta cp-recent__source">{r.source}</span>}
                <time className="meta tabular cp-recent__day" dateTime={r.solved_at.slice(0, 10)}>{solvedOn(r.solved_at)}</time>
              </li>
            ))}
          </ul>
        </section>
      )}
      {sharing && <ShareDialog profile={p} name={name} onClose={() => setSharing(false)} />}
    </div>
  );
}

export function CodingProfile() {
  const { app } = useApp();
  const profile = useResource((s) => app.api.dsaProfile(s), ["learning"], []);
  if (profile.error && !profile.data) return null; // the coach is not available here: the rest of the page still works
  if (!profile.data) return <div className="cp-hero cp-hero--wait" aria-busy="true" />;
  return <Profile p={profile.data} />;
}
