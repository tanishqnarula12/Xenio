import { ArrowRight, ChevronLeft, Menu, MessageSquare, Zap } from "lucide-react";
import { Suspense, useEffect, useMemo, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { agentLook } from "../agent/look";
import { useAgentPhase } from "../agent/phase";
import { Page } from "../App";
import { app as native, inApp, meetMac } from "../cloud/app";
import { ErrorBoundary } from "../components/ErrorBoundary";
import { Notices } from "../components/Shell";
import { Loading } from "../components/ui";
import { useReducedMotion } from "../motion/motion";
import { useApp, useAppState } from "../state/context";
import { href, PAGES, useRoute, type PageId } from "../state/router";
import { useResource } from "../state/useResource";
import { cloudAddress, rememberCloud } from "./away";
import { door, feel, type PhoneMe } from "./door";
import { Inbox } from "./Inbox";
import { MacScreen } from "./MacScreen";
import { More } from "./More";
import { PhoneHome } from "./PhoneHome";
import { useEars } from "./useEars";
import "../styles/phone.css";

const css = (c: readonly number[]) => `rgb(${c.join(" ")})`;
type Tab = "home" | "chat" | "inbox" | "more";
/** the Mac's own pages keep their addresses; two of them have a phone's version */
const tabOf = (page: PageId): Tab => (page === "home" ? "home" : page === "chat" ? "chat" : page === "approvals" ? "inbox" : "more");

/** Said only when something is wrong: a working line needs no words. When the Mac stays silent, the way to XENIO Cloud. */
function Trouble() {
  const stream = useAppState((s) => s.stream);
  const connection = useAppState((s) => s.assistant?.connection);
  const loadError = useAppState((s) => s.loadError);
  const looking = Boolean(loadError) || stream === "retrying" || stream === "closed";
  const [since, setSince] = useState(false);
  useEffect(() => { if (!looking) return; const id = window.setTimeout(() => setSince(true), 5000); return () => { window.clearTimeout(id); setSince(false); }; }, [looking]);
  const cloud = looking && since ? cloudAddress() : "";
  if (looking && since && inApp()) return <button type="button" className="ph-trouble ph-trouble--go" onClick={() => native.home()}>Your Mac is away. Back to XENIO <ArrowRight size={15} aria-hidden="true" /></button>;
  if (cloud) return <a className="ph-trouble ph-trouble--go" href={cloud}>Your Mac is away. Open XENIO Mobile <ArrowRight size={15} aria-hidden="true" /></a>;
  const text = looking ? "Looking for your Mac" : stream === "connecting" || !connection ? "Connecting" : connection !== "connected" ? "XENIO is waking up" : null;
  return text ? <p className="ph-trouble" role="status"><i aria-hidden="true" />{text}</p> : null;
}

/** XENIO on your phone. The page is the phone's own; everything it shows and does happens on your Mac. */
export function PhoneApp({ first = null }: { first?: PhoneMe | null }) {
  const { app } = useApp();
  const route = useRoute();
  const tab = tabOf(route.page);
  const phase = useAgentPhase();
  const reduced = useReducedMotion();
  const { tool, hands, writing, agents, music } = phase;
  const look = useMemo(() => agentLook(phase.state, { tool, hands, writing, near: false, agents, music }), [phase.state, tool, hands, writing, agents, music]);
  const ears = useEars();
  const [act, setAct] = useState(false);
  const [seeing, setSeeing] = useState(false);
  const [me, setMe] = useState<PhoneMe | null>(first);
  const approvals = useAppState((s) => s.approvals.length);
  const unread = useResource((s) => app.api.notifications(s), ["notifications"]).data?.unread ?? 0;
  const mail = useResource((s) => app.api.mail(s), ["mail"]).data;
  const letters = mail?.waiting.filter((l) => l.state !== "holding").length ?? 0;
  const main = useRef<HTMLElement>(null);
  const title = route.page === "settings" || route.page === "approvals" ? "" : route.page === "schedules" ? "Reminders" : PAGES.find((p) => p.id === route.page)?.label ?? "";
  const waiting = approvals + letters || unread;
  const back: PageId = tab === "chat" || route.page === "settings" ? "home" : tab === "more" && route.param && route.page !== "mail" ? route.page : "settings"; // out of a problem or a lesson: to its list

  useEffect(() => { document.documentElement.dataset.motion = reduced ? "reduced" : "full"; }, [reduced]);
  useEffect(() => { main.current?.scrollTo?.(0, 0); }, [route.page]);
  useEffect(() => { app.act = act; }, [app, act]);
  useEffect(() => { if (mail) rememberCloud(mail.cloud?.address ?? ""); }, [mail]);
  useEffect(() => { void door.me().then(setMe, () => undefined); }, []);
  const root = tab === "home" && !seeing;
  useEffect(() => { native.root(root); }, [root]); // the phone's way back then leaves this page
  useEffect(() => meetMac({ go: (page) => { setSeeing(false); location.hash = `#/${page}`; }, back: () => window.dispatchEvent(new Event("online")), named: () => window.dispatchEvent(new Event("xenio:named")),
    away: () => { app.cancelListening(); app.stopSpeaking(); } }), [app]);
  useEffect(() => { // a notification was tapped while XENIO was open
    const go = (e: MessageEvent) => { const page = (e.data as { page?: unknown } | null)?.page; if (typeof page === "string") location.hash = `#/${page === "inbox" ? "approvals" : page}`; };
    navigator.serviceWorker?.addEventListener("message", go);
    return () => navigator.serviceWorker?.removeEventListener("message", go);
  }, []);

  const menu = <a className="ph-round" href={href("settings")} aria-label={waiting ? `Menu, ${waiting} waiting` : "Menu"} onClick={() => feel(5)}><Menu size={21} aria-hidden="true" />{waiting > 0 && <i aria-hidden="true">{waiting > 9 ? "9+" : waiting}</i>}</a>;
  let body: ReactNode;
  if (tab === "home") body = <PhoneHome ears={ears} phase={phase} look={look} act={act} onAct={() => setAct((a) => !a)} onScreen={() => setSeeing(true)} />;
  else if (tab === "inbox") body = <Inbox />;
  else if (route.page === "settings") body = <More ears={ears} me={me} onMe={setMe} waiting={approvals || unread} letters={letters} />;
  else body = <div className={tab === "chat" ? "ph-chat" : "ph-page ph-page--mac"}><ErrorBoundary what="This page" resetKey={route}><Suspense fallback={<Loading what="the page" />}><Page route={route} /></Suspense></ErrorBoundary></div>;

  return (
    <div className={`ph ph--${tab}`} style={{ "--phase": css(look.key), "--phase-rim": css(look.rim), "--phase-spark": css(look.spark) } as CSSProperties}>
      <div className="ph-aura" aria-hidden="true" />
      {tab === "home" ? (
        <header className="ph-top">
          {inApp() ? <button type="button" className="ph-round ph-round--bare" aria-label="Back to XENIO" onClick={() => { feel(5); native.home(); }}><ChevronLeft size={25} aria-hidden="true" /></button> : menu}
          <button type="button" className="ph-reflex" aria-pressed={act} onClick={() => { feel(act ? 6 : [6, 40, 12]); setAct((a) => !a); }}
            aria-label={act ? "Reflex is on: XENIO acts on your Mac at once" : "Turn on Reflex: XENIO acts on your Mac at once"}><Zap size={15} aria-hidden="true" /> Reflex</button>
          <span className="ph-top__two"><a className="ph-round" href={href("chat")} aria-label="Chat" onClick={() => feel(5)}><MessageSquare size={20} aria-hidden="true" /></a>{inApp() && menu}</span>
        </header>
      ) : (
        <header className="ph-top">
          <a className="ph-round ph-round--bare" href={href(back)} aria-label={back === "home" ? "Back to XENIO" : back === "settings" ? "Back to the menu" : `Back to ${title}`}><ChevronLeft size={25} aria-hidden="true" /></a>
          <p className="ph-top__where">{title}</p>
          <div id="topbar-slot" className="ph-top__slot" />
        </header>
      )}
      <main id="main" className="ph-main" ref={main} tabIndex={-1} key={tab === "home" ? "home" : route.page}>{body}</main>
      <Trouble />
      <Notices />
      {seeing && <MacScreen onClose={() => setSeeing(false)} act={act} onAct={() => setAct((a) => !a)} />}
    </div>
  );
}
