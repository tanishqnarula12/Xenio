import { ErrorBoundary } from "./components/ErrorBoundary";
import { lazy, Suspense, useEffect, useRef } from "react";
import { Shell } from "./components/Shell";
import { Loading } from "./components/ui";
import { arrive, useGsap, useReducedMotion } from "./motion/motion";
import { HomePage } from "./pages/Home";
import { useAppState } from "./state/context";
import { useRoute, type Route, PAGES } from "./state/router";
import { sayComputer } from "./state/words";

// Home is the first screen; every other page loads when it is first opened.
const TodayPage = lazy(() => import("./pages/Today").then((m) => ({ default: m.TodayPage })));
const MyDayPage = lazy(() => import("./plan/MyDayPage").then((m) => ({ default: m.MyDayPage })));
const MailPage = lazy(() => import("./pages/Mail").then((m) => ({ default: m.MailPage })));
const ChatPage = lazy(() => import("./pages/Chat").then((m) => ({ default: m.ChatPage })));
const WarRoomPage = lazy(() => import("./pages/WarRoom").then((m) => ({ default: m.WarRoomPage })));
const MeetingsPage = lazy(() => import("./pages/Meetings").then((m) => ({ default: m.MeetingsPage })));
const AgentsPage = lazy(() => import("./pages/Agents").then((m) => ({ default: m.AgentsPage })));
const OrchestrationPage = lazy(() => import("./pages/Orchestration").then((m) => ({ default: m.OrchestrationPage })));
const TasksPage = lazy(() => import("./pages/Tasks").then((m) => ({ default: m.TasksPage })));
const SchedulesPage = lazy(() => import("./pages/Schedules").then((m) => ({ default: m.SchedulesPage })));
const ToolsPage = lazy(() => import("./pages/Tools").then((m) => ({ default: m.ToolsPage })));
const MemoryPage = lazy(() => import("./pages/Memory").then((m) => ({ default: m.MemoryPage })));
const LearnPage = lazy(() => import("./pages/Learn").then((m) => ({ default: m.LearnPage })));
const PracticePage = lazy(() => import("./teach/Practice").then((m) => ({ default: m.PracticePage })));
const ProfilePage = lazy(() => import("./pages/Profile").then((m) => ({ default: m.ProfilePage })));
const ActivityPage = lazy(() => import("./pages/Activity").then((m) => ({ default: m.ActivityPage })));
const ApprovalsPage = lazy(() => import("./pages/Approvals").then((m) => ({ default: m.ApprovalsPage })));
const IntegrationsPage = lazy(() => import("./pages/SystemPages").then((m) => ({ default: m.IntegrationsPage })));
const SystemPage = lazy(() => import("./pages/SystemPages").then((m) => ({ default: m.SystemPage })));
const SettingsPage = lazy(() => import("./pages/SystemPages").then((m) => ({ default: m.SettingsPage })));

export function Page({ route }: { route: Route }) {
  switch (route.page) {
    case "home": return <HomePage />;
    case "today": return <TodayPage />;
    case "myday": return <MyDayPage />;
    case "chat": return <ChatPage />;
    case "mail": return <MailPage param={route.param} />;
    case "agents": return <AgentsPage />;
    case "warroom": return <WarRoomPage workflowId={route.param} />;
    case "meetings": return <MeetingsPage />;
    case "orchestration": return <OrchestrationPage runId={route.param} />;
    case "tasks": return <TasksPage />;
    case "schedules": return <SchedulesPage />;
    case "tools": return <ToolsPage />;
    case "memory": return <MemoryPage />;
    case "learn": return <LearnPage param={route.param} />;
    case "practice": return <PracticePage param={route.param} />;
    case "profile": return <ProfilePage />;
    case "activity": return <ActivityPage />;
    case "approvals": return <ApprovalsPage />;
    case "integrations": return <IntegrationsPage />;
    case "system": return <SystemPage />;
    case "settings": return <SettingsPage part={route.param} />;
  }
}

export function App() {
  const route = useRoute();
  const loadError = useAppState((s) => s.loadError);
  const stream = useAppState((s) => s.stream);
  const page = useRef<HTMLDivElement>(null);
  const reduced = useReducedMotion();
  const textSize = useAppState((s) => s.settings?.text_size ?? "default");
  useEffect(() => { document.documentElement.dataset.motion = reduced ? "reduced" : "full"; }, [reduced]);
  useEffect(() => { document.documentElement.dataset.textSize = textSize; }, [textSize]);
  const platform = useAppState((s) => s.snapshot?.platform ?? "darwin");
  useEffect(() => sayComputer(platform), [platform]);
  useGsap(page, (reduced) => { if (page.current) arrive(page.current, reduced); }, [route.page]);
  useEffect(() => {
    document.title = route.page === "home" ? "XENIO" : `${PAGES.find((p) => p.id === route.page)?.label ?? route.page} · XENIO`;
    document.getElementById("main")?.focus({ preventScroll: true });
  }, [route.page]);

  if (stream === "unauthorized") return <SignIn reason="This page's session key is not valid any more (XENIO was restarted)." />;
  return (
    <Shell page={route.page}>
      {loadError && <p className="banner banner--danger" role="alert">XENIO could not be reached: {loadError}. It retries on its own.</p>}
      <div ref={page} key={route.page} className="page">
        <ErrorBoundary what="This page" resetKey={route}><Suspense fallback={<Loading what="the page" />}><Page route={route} /></Suspense></ErrorBoundary>
      </div>
    </Shell>
  );
}

export function SignIn({ reason }: { reason?: string }) {
  return (
    <main className="signin">
      <h1>Open XENIO from its own link</h1>
      {reason && <p>{reason}</p>}
      <p>For your safety this interface only works with the private address XENIO prints when it starts. Run this in the
        XENIO folder, then open the address it shows (it opens by itself unless you used --no-browser):</p>
      <pre><code>.venv/bin/python -m app.main --ui</code></pre>
    </main>
  );
}
