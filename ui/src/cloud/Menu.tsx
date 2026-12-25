// The menu of XENIO Cloud's page, made like the one of XENIO on your phone.
import { AlarmClock, BriefcaseBusiness, CalendarCheck2, ChevronRight, Laptop, Mail, MessageCircle, MessagesSquare, Settings2, Smartphone, Sunrise, type LucideIcon } from "lucide-react";
import type { CSSProperties } from "react";
import { feel } from "../phone/door";
import { app, inApp, useAppInfo } from "./app";
import type { CloudState } from "./link";
import { go, type Door } from "./places";

const tint = (c: string) => ({ "--tint": c }) as CSSProperties;

function Row({ to, label, icon: Icon, color, n = 0, what = "", calm = false }: { calm?: boolean; to: Door; label: string; icon: LucideIcon; color: string; n?: number; what?: string }) {
  return (
    <li><a href={`#${to}`} onClick={(e) => { e.preventDefault(); feel(5); go(to); }}><span className="ph-tint" style={tint(color)}><Icon size={18} aria-hidden="true" /></span><strong>{label}</strong>
      {n > 0 && <b className={calm ? "is-calm" : undefined} aria-label={`${n} ${what}`}>{n}</b>}<ChevronRight size={18} aria-hidden="true" /></a></li>
  );
}

/** Your Mac: its screen live, its approvals, and everything that XENIO can do there. It opens inside the app. */
function MyMac({ state }: { state: CloudState | null }) {
  if (!state) return null;
  const on = state.mac, there = Boolean(state.phone), what = !there ? "Switch it on there first: Settings, Phone" : on ? "On. Its screen, its approvals, and work for it" : "Away. I look after your mail, calendar and reminders";
  const face = <><span className="ph-tint" style={tint("#a9c8ff")}><Laptop size={18} aria-hidden="true" /></span><span className="cl-mac__text"><strong>My Mac</strong><span className="meta"><i className={on ? "is-on" : undefined} aria-hidden="true" />{what}</span></span></>;
  return !there ? <div className="cl-mac">{face}</div>
    : app.macs() ? <button type="button" className="cl-mac" onClick={() => { feel(); app.mac(state.phone!); }}>{face}<ChevronRight size={18} aria-hidden="true" /></button>
    : <a className="cl-mac" href={state.phone}>{face}<ChevronRight size={18} aria-hidden="true" /></a>;
}

export function CloudMenu({ state }: { state: CloudState | null }) {
  const info = useAppInfo();
  const needs = state?.mail.digest?.needs ?? [], letters = state?.mail.waiting.filter((l) => l.state !== "holding").length ?? 0;
  return (
    <>
      <a className="ph-today" href="#today" onClick={(e) => { e.preventDefault(); feel(5); go("today"); }}>
        <span className="ph-today__label"><Sunrise size={16} aria-hidden="true" /> Today</span>
        <strong>{needs[0]?.title ?? state?.today.lines[0] ?? "Your day, in one look"}</strong>
        {needs.length > 1 && <span>And {needs.length - 1} more {needs.length === 2 ? "thing needs" : "things need"} you</span>}
      </a>
      <MyMac state={state} />
      <ul className="ph-rows">
        <Row to="plan" label="My day" icon={CalendarCheck2} color="#9fb6ff" />
        <Row to="mail" label="Mail" icon={Mail} color="#9fd0ff" n={letters} what="waiting for your yes" />
        {(state?.heard?.on || info?.sees !== undefined) && <Row to="messages" label="Messages" icon={MessageCircle} color="#8fe3b0" n={state?.heard?.n ?? 0} what="that matter" calm />}
        <Row to="interviews" label="Interviews" icon={BriefcaseBusiness} color="#ffd479" n={state?.mail.preps?.filter((x) => !x.over).length ?? 0} what="coming up" calm />
        <Row to="reminders" label="Reminders" icon={AlarmClock} color="#ffb27a" />
        <Row to="chats" label="Chats" icon={MessagesSquare} color="#c9b2ff" />
        {info && <Row to="app" label="This app" icon={Settings2} color="#a5e8c4" n={[info.notes, info.full, info.battery, info.joined].filter((x) => !x).length} what="to allow" />}
      </ul>
      {!inApp() && state?.app && <ul className="ph-rows ph-rows--set">
        <li><Smartphone size={18} aria-hidden="true" /><span><strong>XENIO Mobile, the app for Android</strong><span className="meta">It talks while the phone is locked, rings when it needs you, and has your Mac and widgets in it</span></span>
          <a className="ph-pill cl-pill" href="/xenio.apk" download="XENIO-Mobile.apk">Get it</a></li>
      </ul>}
    </>
  );
}
