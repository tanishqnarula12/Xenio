import { gsap } from "gsap";
import { Activity, Bot, Code2, CalendarCheck2, CalendarClock, CheckSquare, Cpu, Database, GitBranch, GraduationCap, Home, Mail, Maximize2, MessageSquare, MessagesSquare, PanelLeftClose, PanelLeftOpen, PanelRightClose, PanelRightOpen, PlugZap, Settings, ShieldCheck, Sunrise, UserRound, Wrench, X, type LucideIcon, Swords, Video } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { MOTION, useReducedMotion } from "../motion/motion";
import { Orb } from "../orb/Orb";
import { useApp, useAppState } from "../state/context";
import { setLayout, useLayout } from "../state/layout";
import { BOTTOM_PAGES, href, PAGES, type PageId } from "../state/router";
import { initials } from "../profile/CodingProfile";
import { LevelUpCelebration, useXpChange, XpGain } from "../teach/LevelUp";
import { useResource } from "../state/useResource";
import { HandsAura } from "./HandsAura";
import { NotificationCentre } from "./NotificationCentre";
import { XenioMark } from "./XenioMark";
import { Composer, PendingApprovals, Transcript } from "./Conversation";
import { IconButton, Status, Time } from "./ui";
import { useOrbState } from "./useOrbState";

const ICONS: Record<PageId, LucideIcon> = {
  home: Home, today: Sunrise, myday: CalendarCheck2, mail: Mail, chat: MessagesSquare, warroom: Swords, meetings: Video, agents: Bot, orchestration: GitBranch, tasks: CheckSquare, schedules: CalendarClock, tools: Wrench,
  memory: Database, learn: GraduationCap, practice: Code2, profile: UserRound, activity: Activity, approvals: ShieldCheck, integrations: PlugZap, system: Cpu, settings: Settings,
};

function ConnectionStatus() {
  const stream = useAppState((s) => s.stream);
  const assistant = useAppState((s) => s.assistant);
  const demo = useAppState((s) => s.snapshot?.demo ?? false);
  if (demo) return <Status tone="attention">Demo data</Status>;
  if (stream === "unauthorized") return <Status tone="danger">Not signed in</Status>;
  if (stream === "retrying" || stream === "closed") return <Status tone="danger">Reconnecting to XENIO</Status>;
  if (!assistant || stream === "connecting") return <Status tone="running">Connecting</Status>;
  if (assistant.connection !== "connected") return <Status tone="danger">Hermes {assistant.connection}</Status>;
  return <Status tone="ok">Connected</Status>;
}

/** The floating orb's quick chat, opened from here (it floats over every app, this window included). */
function QuickChatButton() {
  const { app } = useApp();
  const running = useAppState((s) => s.snapshot?.overlay?.running === true);
  if (!running) return null;
  return (
    <IconButton label="Quick chat (the floating orb's chat)" icon={MessageSquare}
      onClick={() => void app.api.summonOrb("chat").catch((e: Error) =>
        app.store.notify({ tone: "danger", title: "The quick chat did not open", message: e.message }))} />
  );
}

/** While the live stream is down, say so - and how old the shown state is - instead of passing it off as current. */
function StaleBanner() {
  const stream = useAppState((s) => s.stream);
  const last = useAppState((s) => s.lastEventAt);
  if (stream !== "retrying" && stream !== "closed") return null;
  return (
    <p className="banner banner--attention stale-banner" role="status">
      Live updates paused: reconnecting to XENIO. What you see was current {last ? <Time iso={last} /> : "when the page loaded"};
      nothing shown here changes until XENIO answers again.
    </p>
  );
}

function Sidebar({ page, rail }: { page: PageId; rail: boolean }) {
  const approvals = useAppState((s) => s.approvals.length);
  const { app } = useApp();
  const mail = useResource((s) => app.api.mail(s), ["mail"]).data;
  const letters = mail?.waiting.filter((l) => l.state !== "holding").length ?? 0;
  const name = useAppState((s) => s.snapshot?.name ?? "Xenio");
  return (
    <nav className="sidebar" aria-label="Mission Control">
      <a className="wordmark" href={href("home")} aria-label={name.toUpperCase()}>
        <XenioMark size={22} className="wordmark__mark" />
        <span className="wordmark__full" aria-hidden={rail}>{name.toUpperCase()}</span>
      </a>
      <ul>
        {PAGES.filter((p) => (p.id !== "myday" || page === "myday" || mail?.where !== "mac") && /* it lives on your server */ (!("hidden" in p) || (p.id === "approvals" && approvals > 0) || p.id === page) && !(BOTTOM_PAGES as readonly string[]).includes(p.id)).map((p) => {
          const Icon = ICONS[p.id];
          const current = p.id === page;
          return (
            <li key={p.id}>
              <a href={href(p.id)} className={`nav-link ${current ? "nav-link--current" : ""}`} aria-current={current ? "page" : undefined}
                title={rail ? p.label : undefined}>
                <Icon size={17} aria-hidden="true" />
                <span className="nav-link__label">{p.label}</span>
                {p.id === "approvals" && approvals > 0 && (
                  <span className="nav-count" aria-label={`${approvals} waiting`}>{approvals}</span>
                )}
                {p.id === "mail" && letters > 0 && <span className="nav-count" aria-label={`${letters} waiting for your yes`}>{letters}</span>}
              </a>
            </li>
          );
        })}
      </ul>
      <SidebarFooter page={page} rail={rail} />
    </nav>
  );
}

/** Profile and Settings at the bottom, as the big chat apps do: who you are (name, DSA level) and the gear. */
function SidebarFooter({ page, rail }: { page: PageId; rail: boolean }) {
  const { app } = useApp();
  const profile = useResource((s) => app.api.dsaProfile(s), ["learning"], []);
  const name = profile.data?.handle || "Your profile";
  const level = profile.data ? `Lv ${profile.data.xp.level} · ${profile.data.xp.title}` : "Profile";
  const change = useXpChange(profile.data?.xp);  // 2026-12-14: XP gained and level ups, seen as they happen
  return (
    <div className="sidebar-foot">
      <a href={href("profile")} className={`me-chip ${page === "profile" ? "me-chip--current" : ""}`} aria-current={page === "profile" ? "page" : undefined}
        title={rail ? `${name} · ${level}` : undefined} aria-label="Profile">
        <span className="me-chip__avatar" aria-hidden="true">
          {profile.data?.avatar ? <img src={profile.data.avatar} alt="" /> : profile.data?.handle ? initials(profile.data.handle) : <UserRound size={16} />}
        </span>
        <span className="me-chip__text">
          <strong>{name}</strong>
          <span>{level}</span>
        </span>
        <XpGain amount={change.gained} tick={change.tick} />
      </a>
      {change.level && <LevelUpCelebration xp={change.level} onClose={change.clearLevel} />}
      <a href={href("settings")} className={`icon-btn sidebar-foot__gear ${page === "settings" ? "is-current" : ""}`} aria-label="Settings" title="Settings"
        aria-current={page === "settings" ? "page" : undefined}>
        <Settings size={17} aria-hidden="true" />
      </a>
    </div>
  );
}

/** The menu as an icon rail: the viewer's choice, kept apart for the Chat page (folded there by default, so the chat list is the one sidebar). */
function railOn(layout: ReturnType<typeof useLayout>, page: PageId): boolean {
  return (page === "chat" ? layout.chatSidebar : layout.sidebar) === "rail";
}

function TopBar({ page, onMenu }: { page: PageId; onMenu: () => void }) {
  const label = PAGES.find((p) => p.id === page)?.label ?? "";
  const layout = useLayout();
  const rail = railOn(layout, page);
  const key = page === "chat" ? "chatSidebar" : "sidebar";
  return (
    <header className="topbar">
      <button type="button" className="menu-btn" onClick={onMenu} aria-label="Show navigation">Menu</button>
      <IconButton className="sidebar-toggle" label={rail ? "Expand the sidebar" : "Collapse the sidebar"}
        icon={rail ? PanelLeftOpen : PanelLeftClose} aria-pressed={rail}
        onClick={() => setLayout({ [key]: rail ? "open" : "rail" })} />
      <p className="topbar__where" aria-hidden="true">{label}</p>
      <div className="topbar__right">
        <div id="topbar-slot" className="topbar__slot" />{/* a page's own buttons (the chat's) */}
        <ConnectionStatus />
        <QuickChatButton />
        <NotificationCentre />{/* on every page, before the side-panel button: reminders, schedules, the team, Phantom Mode */}
        <HandsAura />{/* hands mode, top right on every page */}
        {page === "home" && (
          <IconButton label={layout.side ? "Hide the side panel (focus on the conversation)" : "Show the side panel"}
            icon={layout.side ? PanelRightClose : PanelRightOpen} aria-pressed={!layout.side}
            onClick={() => setLayout({ side: !layout.side })} />
        )}
      </div>
    </header>
  );
}

export function Notices() {
  const { store } = useApp();
  const notices = useAppState((s) => s.notices);
  useEffect(() => {
    if (!notices.length) return;
    const latest = notices[notices.length - 1]!;
    const timer = setTimeout(() => store.dismiss(latest.id), latest.tone === "danger" || latest.tone === "attention" ? 12_000 : 7000);
    return () => clearTimeout(timer);
  }, [notices, store]);
  return (
    <div className="notices" role="region" aria-label="Notifications" aria-live="polite">
      {notices.map((n) => (
        <div key={n.id} className={`notice notice--${n.tone}`}>
          <div>
            <p className="notice__title">{n.title}</p>
            {n.message && <p className="notice__text">{n.message}</p>}
          </div>
          <IconButton label="Dismiss" icon={X} onClick={() => store.dismiss(n.id)} />
        </div>
      ))}
    </div>
  );
}

/** The floating orb and its panel: opens from the orb and closes back into it (same path both ways). */
function FloatingAssistant() {
  const [open, setOpen] = useState(false);
  const orb = useOrbState();
  const reduced = useReducedMotion();
  const detail = useAppState((s) => s.settings?.orb_detail ?? "auto");
  const approvals = useAppState((s) => s.approvals.length);
  const panel = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const timeline = useRef<gsap.core.Timeline | null>(null);

  useEffect(() => {
    const el = panel.current;
    if (!el) return;
    timeline.current?.kill();
    if (open) {
      el.hidden = false;
      timeline.current = reduced
        ? gsap.timeline().fromTo(el, { opacity: 0 }, { opacity: 1, duration: MOTION.fast })
        : gsap.timeline().fromTo(el, { opacity: 0, scale: 0.9, filter: "blur(6px)" },
          { opacity: 1, scale: 1, filter: "blur(0px)", duration: MOTION.base, ease: MOTION.ease, clearProps: "filter" });
      el.querySelector<HTMLTextAreaElement>("textarea")?.focus();
    } else if (!el.hidden) {
      // starts from wherever the opening animation is now (interruptible), and ends hidden
      timeline.current = gsap.timeline({ onComplete: () => { el.hidden = true; } }).to(el, reduced
        ? { opacity: 0, duration: MOTION.fast }
        : { opacity: 0, scale: 0.92, duration: MOTION.fast, ease: MOTION.easeIn });
    }
    return () => { timeline.current?.kill(); };
  }, [open, reduced]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") { setOpen(false); button.current?.focus(); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  return (
    <div className="floating">
      <div ref={panel} className="assistant-panel" role="dialog" aria-modal="false" aria-labelledby="assistant-title" hidden>
        <div className="assistant-panel__head">
          <Orb state={orb.state} label={orb.label} size={44} detail="low" reducedMotion={reduced} level={orb.level} agents={orb.agents} />
          <div className="assistant-panel__who">
            <h2 id="assistant-title">XENIO</h2>
            <p className="meta" aria-live="polite">{orb.sentence}</p>
          </div>
          <a className="icon-btn" href={href("home")} onClick={() => setOpen(false)} aria-label="Open Mission Control" title="Open Mission Control">
            <Maximize2 size={18} aria-hidden="true" />
          </a>
          <IconButton label="Close" icon={X} onClick={() => { setOpen(false); button.current?.focus(); }} />
        </div>
        <div className="assistant-panel__body">
          <PendingApprovals compact />
          <Transcript limit={30} />
        </div>
        <Composer />
      </div>
      <button ref={button} type="button" className={`orb-button ${approvals ? "orb-button--attention" : ""}`}
        onClick={() => setOpen((o) => !o)} aria-expanded={open} aria-label={`${open ? "Close" : "Open"} XENIO: ${orb.label}`}>
        <Orb state={orb.state} label={orb.label} size={58} detail={detail === "high" ? "auto" : "low"} reducedMotion={reduced}
          level={orb.level} agents={orb.agents} />
      </button>
    </div>
  );
}

export function Shell({ page, children }: { page: PageId; children: ReactNode }) {
  const [navOpen, setNavOpen] = useState(false);
  const demo = useAppState((s) => s.snapshot?.demo ?? false);
  const rail = railOn(useLayout(), page);
  useEffect(() => { setNavOpen(false); }, [page]);
  return (
    <div className={`shell ${navOpen ? "shell--nav-open" : ""} ${rail ? "shell--rail" : ""}`}>
      <a className="skip-link" href="#main">Skip to content</a>
      {demo && <p className="demo-banner" role="note">Demo data: this page is not connected to XENIO. Nothing shown here is real.</p>}
      <Sidebar page={page} rail={rail} />
      <div className="main-col">
        <TopBar page={page} onMenu={() => setNavOpen((o) => !o)} />
        <StaleBanner />
        <main id="main" className={`content ${page === "home" || page === "chat" ? "content--home" : page === "practice" ? "content--wide" : page === "today" || page === "myday" ? "content--day" : ""}`} tabIndex={-1}>{children}</main>
      </div>
      {page !== "home" && page !== "chat" && page !== "practice" && <FloatingAssistant />}
      <Notices />
    </div>
  );
}
