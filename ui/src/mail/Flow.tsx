// How the mailroom works, drawn: where mail comes from, what XENIO does with it, and where it waits for you. The numbers are the mailroom's own; a light runs along a
// line only where something went that way. After "Interactive Workflow Blueprint" by @automateflows (21st.dev), as a map of what is there instead of an editor.
import { BellRing, Check, Globe, Inbox, PenLine, Timer, type LucideIcon } from "lucide-react";
import { useEffect, useRef, useState, type CSSProperties } from "react";
import { XenioMark } from "../components/XenioMark";
import type { Doing, MailState, Work } from "./types";
import { useWork } from "./useWork";

const logo = {
  gmail: new URL("../assets/logos/gmail.svg", import.meta.url).href,
  sheets: new URL("../assets/logos/google-sheets.svg", import.meta.url).href,
  calendar: new URL("../assets/logos/google-calendar.svg", import.meta.url).href,
  android: new URL("../assets/logos/android.svg", import.meta.url).href,
  apple: new URL("../assets/logos/apple.svg", import.meta.url).href,
};
export type Place = "inbox" | "waiting" | "settings" | "coming" | "outreach" | "sent";
type Id = "gmail" | "read" | "tell" | "devices" | "dates" | "write" | "alone" | "yes" | "sent" | "sheet" | "find";
interface Step {
  id: Id; col: number; row: number; /** whose step it is */ who: "xenio" | "you" | "out"; title: string; text: string; logos?: string[]; icon?: LucideIcon;
  n?: number; /** what the number counts */ of?: string; to: Place; calls?: boolean; off?: boolean;
}
interface Line { from: Id; to: Id; live: boolean; label?: string }

const ago = (seconds: number) => (seconds < 90 ? "just now" : seconds < 5400 ? `${Math.round(seconds / 60)} min ago` : `${Math.round(seconds / 3600)} hours ago`);

/** The steps and lines for this mailroom, as it stands now. */
export function flowOf(mail: MailState): { steps: Step[]; lines: Line[] } {
  const today = mail.digest?.today, s = mail.settings, waiting = mail.waiting.filter((l) => l.state !== "holding").length, going = mail.waiting.length - waiting;
  const open = (mail.campaigns ?? []).filter((c) => c.state !== "done"), all = open.reduce((n, c) => n + c.numbers.all, 0), written = open.reduce((n, c) => n + c.numbers.written, 0);
  const runs = open.some((c) => c.state === "running"), followed = open.some((c) => c.sheet), coming = mail.digest?.coming.length ?? 0;
  const read = today?.read ?? 0, important = today?.important ?? 0, alone = today?.alone ?? 0, sent = today?.sent ?? 0, yours = today?.yours ?? 0, cold = (today?.first ?? 0) + (today?.follow ?? 0);
  return {
    steps: [
      { id: "gmail", col: 0, row: 1, who: "out", title: "Your Gmail", text: mail.looked ? `Checked ${ago(mail.now - mail.looked)}${mail.where === "cloud" ? ", even with your Mac off" : ""}.` : "Checked all day.", logos: [logo.gmail], to: "inbox" },
      { id: "read", col: 1, row: 1, who: "xenio", title: "Reads and sorts", text: "What is urgent, what matters, what is junk.", icon: Inbox, n: read, of: "read today", to: "inbox" },
      { id: "tell", col: 2, row: 0, who: "xenio", title: "Tells you", text: "Only what matters, in a sentence.", icon: BellRing, n: important, of: "mattered today", to: "inbox" },
      { id: "devices", col: 3, row: 0, who: "out", title: "Your devices", text: "A note, or a call when it is urgent.", logos: [logo.android, logo.apple], to: "settings" },
      { id: "dates", col: 2, row: 1, who: "xenio", title: "Keeps dates", text: s.calendar ? "Calls and interviews go into your calendar." : "Asks you before a date goes in.", logos: [logo.calendar], n: coming, of: "coming up", to: "coming" },
      { id: "write", col: 2, row: 2, who: "xenio", title: "Writes answers", text: "In your words, with what it knows about you.", icon: PenLine, to: "waiting" },
      { id: "alone", col: 3, row: 1, who: "xenio", title: "Goes by itself", text: s.alone ? `Simple mail and your own rules, after ${s.hold_minutes} min.` : "Switched off: every answer asks you first.", icon: Timer, n: s.alone ? alone + going : undefined, of: "today", to: "settings", off: !s.alone },
      { id: "yes", col: 3, row: 2, who: "you", title: "Your yes", text: waiting ? "Read it, change it, send it." : "Nothing waits for you.", icon: Check, n: waiting, of: "waiting", to: "waiting", calls: waiting > 0 },
      { id: "sent", col: 4, row: 1.5, who: "out", title: "Sent", text: "From your own address, never twice.", logos: [logo.gmail], n: sent, of: "sent today", to: "sent" },
      { id: "sheet", col: 0, row: 3, who: "out", title: "Your sheet", text: followed ? "New companies are seen within 10 minutes." : "Companies that you want to write to.", logos: [logo.sheets], n: all, of: all === 1 ? "address" : "addresses", to: "outreach" },
      { id: "find", col: 1, row: 3, who: "xenio", title: "First letters", text: "Checks website and address, then writes.", icon: Globe, n: written, of: "written to", to: "outreach" },
    ],
    lines: [
      { from: "gmail", to: "read", live: read > 0 }, { from: "read", to: "tell", live: important > 0 }, { from: "tell", to: "devices", live: important > 0 },
      { from: "read", to: "dates", live: coming > 0 }, { from: "read", to: "write", live: waiting + going + alone + yours > 0 },
      { from: "write", to: "alone", live: s.alone && alone + going > 0 }, { from: "write", to: "yes", live: waiting + yours > 0 },
      { from: "alone", to: "sent", live: s.alone && alone > 0 }, { from: "yes", to: "sent", live: yours + cold > 0 },
      { from: "sheet", to: "find", live: runs }, { from: "find", to: "yes", live: runs, label: "you press Start once" },
      { from: "sent", to: "gmail", live: (today?.answered ?? 0) > 0, label: "their answers come back" },
    ],
  };
}

const TALL = 104, PITCH = 130, TOP = 66, SIDE = 20, LEAST = 640, MAP = 980; // narrower than LEAST it is a list; up to MAP it scrolls sideways

interface Box { x: number; y: number }
/** The way of a line between two steps; the two long ones go round what stands between. */
export function wayOf(line: Line, at: (id: Id) => Box, wide: number, gap: number): string {
  const a = at(line.from), b = at(line.to), x1 = a.x + wide, y1 = a.y + TALL / 2, x2 = b.x, y2 = b.y + TALL / 2;
  if (line.from === "sent") { // over the top, back to where it began
    const up = 26, r = 16, sx = a.x + wide / 2, gx = b.x + wide / 2;
    return `M${sx},${a.y} V${up + r} Q${sx},${up} ${sx - r},${up} H${gx + r} Q${gx},${up} ${gx},${up + r} V${b.y}`;
  }
  if (line.from === "find") { // straight below the answers, then up to your yes
    const turn = x2 - gap;
    return `M${x1},${y1} H${turn} C${turn + gap * 0.75},${y1} ${x2 - gap * 0.75},${y2 + 14} ${x2},${y2 + 14}`;
  }
  const bend = (x2 - x1) * 0.55;
  return `M${x1},${y1} C${x1 + bend},${y1} ${x2 - bend},${y2} ${x2},${y2}`;
}

/** What it does now, on the card itself; and what it did last, for the line above. */
const SAYS: Record<Doing["step"], (who: string) => [string, string]> = {
  gmail: () => ["Looking for new mail…", ""],
  read: (w) => [w ? `Reading the mail from ${w}…` : "Opening a new mail…", `read a mail${w && ` from ${w}`}`],
  write: (w) => [w ? `Writing to ${w}…` : "Writing a letter…", `wrote ${w ? `to ${w}` : "a letter"}`],
  dates: (w) => [w ? `The time with ${w}…` : "Your calendar…", `looked after a date${w && ` with ${w}`}`],
  tell: (w) => [w ? `Telling you about ${w}…` : "Telling you…", `told you${w && ` about ${w}`}`],
  sent: (w) => [w ? `Going out to ${w}…` : "Going out…", `sent a letter${w && ` to ${w}`}`],
  sheet: () => ["Looking for new companies…", "looked into your sheet"],
  find: (w) => [w ? `Getting ready for ${w}…` : "Getting a letter ready…", `got ready for ${w || "a company"}`],
};
const WAY: Record<Doing["step"], (way: string) => [Id, Id][]> = {
  gmail: () => [], read: () => [["gmail", "read"]], write: () => [["read", "write"]], dates: () => [["read", "dates"]], tell: () => [["read", "tell"], ["tell", "devices"]],
  sent: (way) => (way === "alone" ? [["write", "alone"], ["alone", "sent"]] : [["yes", "sent"]]), sheet: () => [], find: () => [["sheet", "find"]],
};

const WHO = { xenio: "XENIO", you: "You", out: "" } as const;

function Card({ step, go, style, dim, over, doing }: { step: Step; doing?: string; go: (to: Place) => void; style?: CSSProperties; dim?: boolean; over?: (on: boolean) => void }) {
  const Icon = step.icon;
  return (
    <button type="button" className="fl-step" data-who={step.who} data-calls={step.calls ? "" : undefined} data-off={step.off ? "" : undefined} data-dim={dim ? "" : undefined} data-doing={doing ? "" : undefined} style={style} onClick={() => go(step.to)}
      onPointerEnter={() => over?.(true)} onPointerLeave={() => over?.(false)} onFocus={() => over?.(true)} onBlur={() => over?.(false)}>
      {doing && <span className="fl-step__light" aria-hidden="true"><i /></span>}
      <span className="fl-step__head">
        <span className="fl-step__tile" data-two={(step.logos?.length ?? 0) > 1 ? "" : undefined} aria-hidden="true">
          {step.logos ? step.logos.map((src) => <img key={src} src={src} alt="" draggable={false} />) : Icon && <Icon size={17} strokeWidth={step.who === "you" ? 2.6 : 1.9} />}
        </span>
        <span className="fl-step__name"><strong>{step.title}</strong>{WHO[step.who] && <small>{step.who === "xenio" && <XenioMark size={9} />}{WHO[step.who]}</small>}</span>
      </span>
      <span className="fl-step__text" key={doing ?? ""}>{doing ?? step.text}</span>
      {step.n !== undefined && <span className="fl-step__n"><b key={step.n}>{step.n}</b> {step.of}</span>}
    </button>
  );
}

export function Flow({ mail, go, watch }: { mail: MailState; go: (to: Place) => void; watch?: () => Promise<Work | null> }) {
  const { now, last } = useWork(mail.work, watch);
  const doing = new Map<Id, string>(now.map((d) => [d.step, SAYS[d.step](d.who)[0]])), ways = new Set(now.flatMap((d) => WAY[d.step](d.way).map((w) => w.join("-"))));
  const busy = now.find((d) => d.step !== "gmail") ?? now[0];
  const { steps, lines } = flowOf(mail);
  const board = useRef<HTMLDivElement>(null);
  const [room, setRoom] = useState(0);
  const [near, setNear] = useState<Id | null>(null);
  useEffect(() => {
    if (typeof ResizeObserver !== "function" || !board.current) return;
    const watch = new ResizeObserver(([e]) => setRoom(Math.floor(e!.contentRect.width)));
    watch.observe(board.current);
    return () => watch.disconnect();
  }, []);
  const map = room >= LEAST, width = Math.max(room, MAP), gap = Math.round(width * 0.042), wide = (width - 2 * SIDE - 4 * gap) / 5;
  const place = (s: Step): Box => ({ x: SIDE + s.col * (wide + gap), y: TOP + s.row * PITCH });
  const by = new Map(steps.map((s) => [s.id, s])), at = (id: Id) => place(by.get(id)!);
  const joined = near ? new Set<Id>([near, ...lines.flatMap((l) => (l.from === near ? [l.to] : l.to === near ? [l.from] : []))]) : null;
  return (
    <section className="fl" aria-label="How your mail works">
      <p className="fl-now" data-busy={busy ? "" : undefined}><i aria-hidden="true" /><span key={busy ? busy.n : "rest"}>{busy ? <><b>XENIO is working.</b> {SAYS[busy.step](busy.who)[0]}</>
        : mail.problem ? mail.problem : last ? <><b>All done.</b> It last {SAYS[last.step](last.who)[1]}, {ago(Math.max(0, mail.now - last.at))}.</> : <><b>Watching.</b> It starts by itself when a mail comes in.</>}</span></p>
      <div className="fl-board" ref={board} data-map={map ? "" : undefined}>
        {map ? (
          <div className="fl-map" style={{ width, height: TOP + 3 * PITCH + TALL + 22 }}>
            <svg className="fl-lines" width={width} height="100%" aria-hidden="true">
              <defs><linearGradient id="fl-blend" gradientUnits="userSpaceOnUse" x1={SIDE} x2={width - SIDE} y1="0" y2="0"><stop stopColor="#8fb6ff" /><stop offset="1" stopColor="#b99aff" /></linearGradient></defs>
              {lines.map((l) => {
                const d = wayOf(l, at, wide, gap), mine = near && (l.from === near || l.to === near);
                return (
                  <g key={`${l.from}-${l.to}`} data-live={l.live ? "" : undefined} data-doing={ways.has(`${l.from}-${l.to}`) ? "" : undefined} data-near={mine ? "" : undefined} data-dim={near && !mine ? "" : undefined}>
                    <path d={d} className="fl-line" />
                    {(l.live || ways.has(`${l.from}-${l.to}`)) && <path d={d} className="fl-light" pathLength={100} style={{ "--n": l.from === "sent" ? 1.4 : l.from === "find" ? 4 : 12, animationDuration: l.from === "sent" ? "9s" : l.from === "find" ? "5s" : "3s", animationDelay: `${-((l.from.length * 7 + l.to.length * 3) % 10) * 0.4}s` } as CSSProperties} />}
                  </g>
                );
              })}
            </svg>
            <span className="fl-label" style={{ left: width / 2, top: 26 }}>{lines.at(-1)!.label}</span>
            <span className="fl-label" style={{ left: SIDE + 2 * (wide + gap) + wide / 2, top: TOP + 3 * PITCH + TALL / 2 }}>{lines.at(-2)!.label}</span>
            {steps.map((s) => <Card key={s.id} step={s} go={go} doing={doing.get(s.id)} dim={Boolean(joined && !joined.has(s.id))} over={(on) => setNear(on ? s.id : null)} style={{ left: place(s).x, top: place(s).y, width: wide, height: TALL }} />)}
          </div>
        ) : ([["Mail that comes in", ["gmail", "read", "tell", "devices", "dates", "write", "alone", "yes", "sent"]], ["Letters to companies", ["sheet", "find"]]] as [string, Id[]][]).map(([name, ids]) => (
          <div key={name} className="fl-list"><h3>{name}</h3><ol>{ids.map((id) => <li key={id}><Card step={by.get(id)!} go={go} doing={doing.get(id)} /></li>)}</ol></div>
        ))}
      </div>
      <p className="fl-foot"><span><i data-who="xenio" /> XENIO does it</span><span><i data-who="you" /> You decide</span><span className="fl-foot__light"><i /> Something went this way today</span></p>
    </section>
  );
}
