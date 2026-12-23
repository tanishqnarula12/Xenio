import { AlarmClock, Bell, Brain, CheckSquare, ChevronRight, Code2, Download, Ear, GraduationCap, LogOut, Mail, Sunrise, Swords, UserRound, Video, type LucideIcon } from "lucide-react";
import { useEffect, useState, useSyncExternalStore, type CSSProperties } from "react";
import { count } from "../mail/bits";
import { useApp } from "../state/context";
import { href, type PageId } from "../state/router";
import { useResource } from "../state/useResource";
import { door, feel, install, notesOff, notesOn, notesPossible, type PhoneMe } from "./door";
import type { EarState, PhoneEars } from "./useEars";

type Place = { page: PageId; label: string; icon: LucideIcon; tint: string };
const GROUPS: Place[][] = [
  [{ page: "tasks", label: "Tasks", icon: CheckSquare, tint: "#7cc4ff" }, { page: "schedules", label: "Reminders", icon: AlarmClock, tint: "#ffb27a" }, { page: "meetings", label: "Meetings", icon: Video, tint: "#8fe3b0" }],
  [{ page: "practice", label: "DSA", icon: Code2, tint: "#79e6d6" }, { page: "learn", label: "Learn", icon: GraduationCap, tint: "#c9b2ff" }],
  [{ page: "warroom", label: "War Room", icon: Swords, tint: "#ff9aa8" }, { page: "memory", label: "Memory", icon: Brain, tint: "#f3b5ff" }, { page: "profile", label: "Profile", icon: UserRound, tint: "#a9c8ff" }],
];

const HEY: Record<EarState, string> = {
  on: "Listening while XENIO is on your screen", off: "Works while XENIO is on your screen", ask: "Works while XENIO is on your screen", tap: "Touch the page once and it listens",
  blocked: "Allow the microphone for XENIO in your phone's settings", failed: "The microphone is in use. Try again",
};

/** The one thing for today, as the brief picked it. */
function TodayCard() {
  const { app } = useApp();
  const brief = useResource((s) => app.api.brief(false, s), ["brief", "mail"]).data;
  return (
    <a className="ph-today" href={href("today")}>
      <span className="ph-today__label"><Sunrise size={16} aria-hidden="true" /> Today</span>
      <strong>{brief?.one_thing.title ?? "Your day, in one look"}</strong>
      <span>{(brief?.needs?.length ?? 0) > 1 ? `And ${count(brief!.needs!.length - 1, "more thing needs", "more things need")} you` : brief?.lines[0] ?? brief?.one_thing.why ?? ""}</span>
    </a>
  );
}

export function More({ ears, me, onMe, waiting, letters = 0 }: { ears: PhoneEars; me: PhoneMe | null; onMe: (me: PhoneMe) => void; waiting: number; letters?: number }) {
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [leaving, setLeaving] = useState(false);
  const canInstall = useSyncExternalStore(install.subscribe, install.ready, () => false);
  useEffect(() => { void door.me().then(onMe, () => undefined); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const toggle = async () => {
    if (!me) return;
    feel();
    setBusy(true);
    setProblem(null);
    try {
      if (me.notes) await notesOff(); else await notesOn(me.push_key);
      onMe(await door.me());
    } catch (e) {
      setProblem((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="ph-page">
      <h1>Menu</h1>
      <TodayCard />
      <ul className="ph-rows">
        <li><a href={href("approvals")}><span className="ph-tint" style={{ "--tint": "#ffd36e" } as CSSProperties}><Bell size={18} aria-hidden="true" /></span><strong>Inbox</strong>{waiting > 0 && <b aria-label={`${waiting} new`}>{waiting}</b>}<ChevronRight size={18} aria-hidden="true" /></a></li>
        <li><a href={href("mail")}><span className="ph-tint" style={{ "--tint": "#9fd0ff" } as CSSProperties}><Mail size={18} aria-hidden="true" /></span><strong>Mail</strong>{letters > 0 && <b aria-label={`${letters} waiting for your yes`}>{letters}</b>}<ChevronRight size={18} aria-hidden="true" /></a></li>
      </ul>
      {GROUPS.map((group) => (
        <ul className="ph-rows" key={group[0]!.page}>
          {group.map(({ page, label, icon: Icon, tint }) => (
            <li key={page}><a href={href(page)}><span className="ph-tint" style={{ "--tint": tint } as CSSProperties}><Icon size={18} aria-hidden="true" /></span><strong>{label}</strong><ChevronRight size={18} aria-hidden="true" /></a></li>
          ))}
        </ul>
      ))}
      <h2>This phone</h2>
      <ul className="ph-rows ph-rows--set">
        <li>
          <Bell size={18} aria-hidden="true" />
          <span><strong>Notifications</strong><span className="meta">{notesPossible() ? "Reminders, questions, answers" : "Open XENIO in Chrome to use them"}</span></span>
          <button type="button" role="switch" className="ph-switch" aria-checked={me?.notes === true && notesPossible()} aria-label="Notifications" disabled={busy || !me || !notesPossible()} onClick={() => void toggle()}><i /></button>
        </li>
        <li>
          <Ear size={18} aria-hidden="true" />
          <span><strong>“Hey XENIO”</strong><span className="meta">{HEY[ears.state]}</span></span>
          <button type="button" role="switch" className="ph-switch" aria-checked={ears.state === "on" || ears.state === "tap"} aria-label="Hey XENIO"
            onClick={() => { feel(); if (ears.state === "on" || ears.state === "tap") ears.turnOff(); else ears.turnOn(); }}><i /></button>
        </li>
        {problem && <li className="error-text" role="alert">{problem}</li>}
        {!install.done() && (
          <li>
            <Download size={18} aria-hidden="true" />
            <span><strong>Install the app</strong><span className="meta">{canInstall ? "Its own icon, full screen" : "In Chrome: the ⋮ menu, then Add to home screen"}</span></span>
            {canInstall && <button type="button" className="ph-pill ph-pill--main" onClick={() => { feel(); void install.ask(); }}>Install</button>}
          </li>
        )}
        <li>
          <LogOut size={18} aria-hidden="true" />
          <span><strong>{me?.name ?? "This phone"}</strong><span className="meta">{leaving ? "It has to be allowed on your Mac again to come back." : "Allowed on your Mac"}</span></span>
          {leaving ? (
            <span className="ph-rows__two"><button type="button" className="ph-pill ph-pill--danger" onClick={() => void door.leave().then(() => location.reload(), (e: Error) => setProblem(e.message))}>Sign out</button>
              <button type="button" className="ph-pill" onClick={() => setLeaving(false)}>Stay</button></span>
          ) : <button type="button" className="ph-pill" onClick={() => setLeaving(true)}>Sign out</button>}
        </li>
      </ul>
    </div>
  );
}
