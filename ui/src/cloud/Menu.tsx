// The menu of XENIO Cloud's page, made like the one of XENIO on your phone.
import { AlarmClock, BriefcaseBusiness, ChevronRight, Download, Laptop, Mail, MessageCircle, MessagesSquare, Settings2, Smartphone, Sunrise, type LucideIcon } from "lucide-react";
import { useSyncExternalStore, type CSSProperties } from "react";
import { feel, install } from "../phone/door";
import { inApp, useAppInfo } from "./app";
import type { CloudState } from "./link";
import { go, type Door } from "./places";

const tint = (c: string) => ({ "--tint": c }) as CSSProperties;

function Row({ to, label, icon: Icon, color, n = 0, what = "", calm = false }: { calm?: boolean; to: Door; label: string; icon: LucideIcon; color: string; n?: number; what?: string }) {
  return (
    <li><a href={`#${to}`} onClick={(e) => { e.preventDefault(); feel(5); go(to); }}><span className="ph-tint" style={tint(color)}><Icon size={18} aria-hidden="true" /></span><strong>{label}</strong>
      {n > 0 && <b className={calm ? "is-calm" : undefined} aria-label={`${n} ${what}`}>{n}</b>}<ChevronRight size={18} aria-hidden="true" /></a></li>
  );
}

export function CloudMenu({ state }: { state: CloudState | null }) {
  const canInstall = useSyncExternalStore(install.subscribe, install.ready, () => false);
  const info = useAppInfo();
  const needs = state?.mail.digest?.needs ?? [], letters = state?.mail.waiting.filter((l) => l.state !== "holding").length ?? 0;
  return (
    <>
      <a className="ph-today" href="#today" onClick={(e) => { e.preventDefault(); feel(5); go("today"); }}>
        <span className="ph-today__label"><Sunrise size={16} aria-hidden="true" /> Today</span>
        <strong>{needs[0]?.title ?? state?.today.lines[0] ?? "Your day, in one look"}</strong>
        {needs.length > 1 && <span>And {needs.length - 1} more {needs.length === 2 ? "thing needs" : "things need"} you</span>}
      </a>
      <ul className="ph-rows">
        <Row to="mail" label="Mail" icon={Mail} color="#9fd0ff" n={letters} what="waiting for your yes" />
        {(state?.heard?.on || info?.sees !== undefined) && <Row to="messages" label="Messages" icon={MessageCircle} color="#8fe3b0" n={state?.heard?.n ?? 0} what="that matter" calm />}
        <Row to="interviews" label="Interviews" icon={BriefcaseBusiness} color="#ffd479" n={state?.mail.preps?.filter((x) => !x.over).length ?? 0} what="coming up" calm />
        <Row to="reminders" label="Reminders" icon={AlarmClock} color="#ffb27a" />
        <Row to="chats" label="Chats" icon={MessagesSquare} color="#c9b2ff" />
        {info && <Row to="app" label="This app" icon={Settings2} color="#a5e8c4" n={[info.notes, info.full, info.battery, info.joined].filter((x) => !x).length} what="to allow" />}
      </ul>
      <ul className="ph-rows ph-rows--set">
        <li><Laptop size={18} aria-hidden="true" /><span><strong>{state?.mac ? "Your Mac is on" : "Your Mac is away"}</strong><span className="meta">{state?.mac ? "XENIO there can do more" : "I look after your mail, calendar and reminders"}</span></span>
          {state?.mac && state.phone && <a className="ph-pill cl-pill" href={state.phone}>Open</a>}</li>
        {!inApp() && state?.app && <li><Smartphone size={18} aria-hidden="true" /><span><strong>XENIO Mobile, the app for Android</strong><span className="meta">It talks while the phone is locked, rings when it needs you, and has widgets</span></span>
          <a className="ph-pill cl-pill" href="/xenio.apk" download="XENIO-Mobile.apk">Get it</a></li>}
        {!inApp() && !state?.app && !install.done() && <li><Download size={18} aria-hidden="true" /><span><strong>Install the app</strong><span className="meta">{canInstall ? "Its own icon, full screen" : "In Chrome: the \u22ee menu, then Add to home screen"}</span></span>
          {canInstall && <button type="button" className="ph-pill" onClick={() => { feel(); void install.ask(); }}>Install</button>}</li>}
      </ul>
    </>
  );
}
