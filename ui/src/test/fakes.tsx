import type { Agreed, DayCount, Digest, Letter, MailOp, MailState, Need } from "../mail/types";
import { render } from "@testing-library/react";
import { vi } from "vitest";
import { App } from "../App";
import type { StreamStatus, XenioApi } from "../api/client";
import type { Agent, Approval, AssistantSnapshot, RunDetail, Snapshot, BackupStatus, XenioEvent } from "../api/types";
import { AppController } from "../state/controller";
import { AppProvider } from "../state/context";
import { Store } from "../state/store";

export const assistant = (patch: Partial<AssistantSnapshot> = {}): AssistantSnapshot => ({
  state: "IDLE", connection: "connected", paused: false, approvals: 0, turn: null, tool: null, error: null,
  background: { state: null, runs: 0, agents: 0 }, ...patch,
});

export const snapshot = (patch: Partial<Snapshot> = {}): Snapshot => ({
  api: 1, name: "Xenio", assistant: assistant(), conversation: [], approvals: [], seq: 1,
  hermes: { name: "hermes-agent", version: "0.22.2" }, voice: { stt: true, tts: true }, platform: "darwin", demo: false, ...patch,
});

export const approval = (patch: Partial<Approval> = {}): Approval => ({
  id: "abc123", action: "terminal.install", description: "run: pip install requests", risk: "CONFIRM_REQUIRED", strict: false,
  source: "hermes", requested_at: new Date().toISOString().slice(0, 19),
  expires_at: new Date(Date.now() + 90_000).toISOString().slice(0, 19), status: "pending", ...patch,
});

export const run = (patch: Partial<RunDetail> = {}): RunDetail => ({
  id: "run-1", request: "Add due dates", mode: "change", status: "running", project: "tracker", created: "2026-10-18T10:00:00",
  updated: "2026-10-18T10:05:00", plan_summary: "", risks: [],
  tasks: [
    { id: "backend", title: "Store the date", role: "backend", description: "", depends_on: [], allowed_paths: [], status: "succeeded", attempts: 1, failure: "" },
    { id: "frontend", title: "Show the date", role: "frontend", description: "", depends_on: ["backend"], allowed_paths: [], status: "running", attempts: 1, failure: "" },
    { id: "tests", title: "Test it", role: "tester", description: "", depends_on: ["backend"], allowed_paths: [], status: "running", attempts: 1, failure: "" },
    { id: "review", title: "Review", role: "reviewer", description: "", depends_on: ["frontend", "tests"], allowed_paths: [], status: "pending", attempts: 0, failure: "" },
  ],
  events: [], baseline_tests: [], final_tests: [], scope_violations: [], test_tampering: [], security_findings: [], reviews: {},
  turns: [], answer: "", outcome: "", verified: false, diff_stat: "", approvals_needed: [], report_path: "",
  running: [{ task: "frontend", role: "frontend", model: "m" }, { task: "tests", role: "tester", model: "m" }], live: true, ...patch,
});

export const agent = (patch: Partial<Agent> = {}): Agent => ({
  id: "backend", name: "Backend engineer", description: "Server code", capabilities: ["read", "edit"], tools: ["read_file"],
  model: "Hermes main model", state: "idle", current: [], blocked: [], ...patch,
});

export const letter = (patch: Partial<Letter> = {}): Letter => ({
  id: "L1", kind: "reply", state: "waiting", to_address: "asha@example.org", subject: "Re: Lab", body: "Yes, that works.\nSam", origin: "xenio", why: "it needs a real answer from you", send_at: null,
  made: 1000, changed: 1000, sent: null, error: "", from: { sender: "Asha", summary: "Asks if Friday is fine.", importance: "normal", at: 900 }, steps: [{ at: 1000, what: "written by XENIO" }],
  attach: "", prospect: "", thread: "", ...patch,
});
export const mailState = (patch: Partial<MailState> = {}): MailState => ({
  version: "1", on: false, account: "sam@example.com", can_read: true, can_send: true, problem: "", looked: null, now: 1000, waiting: [], done: [], mail: [], where: "mac", cloud: null, allowing: false,
  settings: { on: false, alone: true, hold_minutes: 3, name: "Sam", instructions: "", rules: [], quiet_from: "23:00", quiet_to: "07:00", tz: "", budget: 150, calendar: true },
  me: { about: "", links: { site: "", github: "", linkedin: "" }, resume: "", read: null, reads_pdf: true }, spent: 0,
  server: { linked: false, address: "", busy: false, step: "", link: "", error: "", problem: "", phone_on: true, update: false, heard: null }, ...patch,
});

export const need = (patch: Partial<Need> = {}): Need => ({ rank: 2, kind: "letter", title: "Acme is interested", text: "They ask when you can talk. My answer waits for your yes.", id: "L1", do: "letter", letter: "", thread: "t1", link: "", ...patch });
export const agreed = (patch: Partial<Agreed> = {}): Agreed => ({
  id: "d1", prospect: "P1", who: "Acme", person: "Priya", role: "Backend intern", what: "Interview", about: "", start: Date.UTC(2027, 0, 4, 5, 30) / 1000, minutes: 45, whole: false, place: "https://meet.google.com/abc-defg-hij", state: "fixed",
  link: "https://www.google.com/calendar/event?eid=1", why: "", thread: "t1", title: "Interview with Acme", when: "Monday at 11 AM", kept: true, over: false, ...patch,
});
export const counts = (patch: Partial<DayCount> = {}): DayCount => ({ sent: 0, first: 0, follow: 0, alone: 0, yours: 0, answered: 0, interested: 0, read: 0, important: 0, ...patch });
export const digest = (patch: Partial<Digest> = {}): Digest => ({ needs: [], n: 0, say: "", did: "", next: "", matters: [], coming: [], today: counts(), yesterday: counts(), ...patch });

/** A XENIO that answers from fixtures; every method is a spy. emit() pushes an event down the live stream. */
export class FakeApi implements XenioApi {
  readonly demo = false;
  listeners: ((e: XenioEvent) => void)[] = [];
  status: ((s: StreamStatus) => void)[] = [];
  seq = 1;
  snap = snapshot();
  snapshot = vi.fn(async () => this.snap);
  foundry = vi.fn(async (_s?: AbortSignal): Promise<import("../api/types").FoundryOverview> => ({ available: true, can_think: true, workflows: [], agents: [], skills: [], seats: ["glm-5-2"] }));
  foundryState = vi.fn(async (_id: string, _s?: AbortSignal): Promise<import("../api/types").FoundryState> => { throw new Error("no workflow"); });
  foundryDo = vi.fn(async (_c: string, _b?: Record<string, unknown>): Promise<Record<string, unknown>> => ({ id: "w1" }));
  async foundryPicture(): Promise<ArrayBuffer> { return new ArrayBuffer(0); }
  async foundryFile(): Promise<ArrayBuffer> { return new ArrayBuffer(0); }
  post: MailState = mailState();
  mail = vi.fn(async (_s?: AbortSignal): Promise<MailState> => this.post);
  plan = vi.fn(async (_op?: string, _extra?: Record<string, unknown>): Promise<import("../plan/types").PlanHere> => ({ on: false }));
  mailWork = vi.fn(async (): Promise<{ work: import("../mail/types").Work | null }> => ({ work: null }));
  mailOp = vi.fn(async (_op: MailOp, _extra?: Record<string, unknown>): Promise<MailState> => this.post);
  cloud = vi.fn(async (_op: "begin" | "update" | "leave", _extra?: { line?: string; anyway?: boolean }): Promise<MailState> => this.post);
  cloudScript = vi.fn(async () => ({ script: "bash" }));
  chat = vi.fn(async (_text: string, _via: "text" | "voice", _quiet?: boolean) => ({ turn: "t1" }));
  cancel = vi.fn(async () => ({ cancelled: true }));
  phantomAnswer = vi.fn(async (_id: string, go: boolean) => ({ ok: true, go }));
  phantomStop = vi.fn(async () => ({ stopped: true }));
  phantomChoose = vi.fn(async (_choice: string) => ({ ok: true }));
  auraDemo = vi.fn(async () => ({ ok: true, seconds: 8 }));
  meetingTeam = vi.fn(async (_meeting: string, ask: string, specialist = "") => ({ job: { id: "job-1", kind: "job" as const, status: "queued", evidence: [], version: 1, ask, specialist } }));
  meetingApprove = vi.fn(async (_meeting: string, id: string, yes: boolean) => ({ item: { id, kind: "approval" as const, status: yes ? "done" : "declined", evidence: [], version: 3 } }));
  meetingCommand = vi.fn(async (_meeting: string, text: string) => ({ kind: "answer", reply: `answer to ${text}` }));
  meetingEdit = vi.fn(async (_meeting: string, id: string, changes: Record<string, string | null>) => ({ item: { id, kind: "note" as const, status: "discussion", evidence: [], version: 2, edited_by: "user", ...changes } }));
  meetingRename = vi.fn(async (meeting: string, title: string) => ({ meeting: { id: meeting, title } }));
  meetingJob = vi.fn(async (_meeting: string, id: string, action: string) => ({ job: { id, kind: "job" as const, status: action === "resume" ? "queued" : action === "pause" ? "paused" : "cancelled", evidence: [], version: 4 } }));
  meetingEvents = vi.fn(async (meeting: string, _since?: number) => ({ meeting, events: [] as import("../api/types").MeetingEvent[] }));
  board: import("../pages/Whiteboard").BoardState = { meeting: "p1", items: [], version: 0, history: [], miro: { connected: false, linked: false, url: "", name: "", error: "", sent: 0, failed: 0 } };
  meetingBoard = vi.fn(async (meeting: string) => ({ ...this.board, meeting }));
  meetingBoardOp = vi.fn(async (_meeting: string, _op: string, item: Record<string, unknown>, _base?: number) => ({ item }));
  meetingBoardRestore = vi.fn(async (_meeting: string, _seq: number) => ({ changed: 1 }));
  meetingBoardMiro = vi.fn(async (meeting: string, _body: Record<string, unknown>) => ({ ...this.board, meeting, miro: { connected: true, linked: true, url: "https://miro.com/app/board/uXjVBoard=/", name: "Planning", error: "", sent: 3, failed: 0 } }));
  participation: import("../api/types").Participation = { mode: "silent", level: "medium", notify: "important", private_voice: false, public_voice: false,
    wake: "voice", quiet_until: 0, kinds: { questions: true, owners: true, contradictions: true, context: true, deadlines: true, research: true, agenda: true, risks: true, watch: true }, watch: [], agenda: [] };
  meetingParticipation = vi.fn(async (meeting: string) => ({ meeting, settings: this.participation, supported: { public_voice: false, public_voice_why: "XENIO has no way to speak into a meeting on this Mac", private_voice: true } }));
  meetingParticipationSet = vi.fn(async (meeting: string, changes: Partial<import("../api/types").Participation>, _asDefault?: boolean) => {
    this.participation = { ...this.participation, ...changes };
    return { meeting, settings: this.participation, supported: { public_voice: false, public_voice_why: "XENIO has no way to speak into a meeting on this Mac", private_voice: true } };
  });
  meetingNudge = vi.fn(async (_meeting: string, id: string) => ({ item: { id, kind: "nudge" as const, status: "dismissed", evidence: [], version: 2 } }));
  meetingUpcoming = vi.fn(async (_fresh?: boolean) => ({ connected: false, why: "Google Calendar is not set up in this XENIO", events: [] as import("../api/types").UpcomingEvent[] }));
  meetingBriefing = vi.fn(async (_event: string, _fresh?: boolean): Promise<import("../api/types").Briefing> => { throw new Error("no briefing in this test"); });
  catalog: import("../api/types").ModelCatalog = { current: "openrouter:nvidia/nemotron-3.5-super-vl:free", in_use: "openrouter:nvidia/nemotron-3.5-super-vl:free", listed_at: 1,
    measured: [{ id: "openrouter:nvidia/nemotron-3.5-super-vl:free", label: "Nemotron 3.5 Super (free)", provider: "OpenRouter", seconds: 2.5, free: true, expires: true, note: "", effort: "medium", thinks: "graded" },
               { id: "custom:nabh:deepseek-v4-pro", label: "DeepSeek V4 Pro", provider: "Nabh", seconds: 5, free: false, expires: false, note: "", effort: "high", thinks: "switch" }],
    more: [{ id: "openrouter:acme/new:free", label: "New thing", provider: "OpenRouter", seconds: null, free: true, expires: true, note: "not measured here", effort: "medium", thinks: "graded" }] };
  models = vi.fn(async () => this.catalog);
  chooseModel = vi.fn(async (model: string) => { this.catalog = { ...this.catalog, current: model, in_use: model }; return this.catalog; });
  chooseEffort = vi.fn(async (effort: import("../api/types").Effort) => {
    this.catalog = { ...this.catalog, measured: this.catalog.measured.map((m) => (m.id === this.catalog.in_use ? { ...m, effort } : m)) };
    return this.catalog;
  });
  meetingList = vi.fn(async () => ({ meetings: [] as import("../api/types").MeetingSummary[], live: "" }));
  meetingTranscript = vi.fn(async (_meeting?: string) => ({ meeting: null as { id: string; title: string } | null, lines: [] as import("../api/types").MeetingLine[], items: [] as import("../api/types").MeetingItem[] }));
  meetingCapture = vi.fn(async (action: string) => ({ session: "m1", state: action === "start" ? "starting" : action === "pause" ? "paused" : action === "stop" ? "stopped" : "capturing",
    app: "", error: "", seconds: 0, started: null, sources: { meeting: { chunks: 0, seconds: 0, level: 0, gaps: 0, dropped: 0, fresh: false },
      mic: { chunks: 0, seconds: 0, level: 0, gaps: 0, dropped: 0, fresh: false } } }) as unknown as import("../api/types").MeetingCapture);
  newConversation = vi.fn(async () => ({ ok: true }));
  chats = vi.fn(async (_query: string, _signal?: AbortSignal) => ({ chats: [] as import("../api/types").ChatSummary[], current: null as string | null }));
  changeChat = vi.fn(async (_id: string, _action: "open" | "delete" | "pin" | "unpin") => ({ ok: true }));
  renameChat = vi.fn(async (_id: string, title: string) => ({ ok: true, title }));
  deleteAllChats = vi.fn(async () => ({ ok: true, removed: 0 }));
  editMessage = vi.fn(async (_m: string, _t: string) => ({ turn: "t9" }));
  regenerate = vi.fn(async (_m: string) => ({ turn: "t9" }));
  branch = vi.fn(async (_m: string) => ({ ok: true, id: "chat_00000000000000b1" }));
  chatAll = vi.fn(async (id: string): Promise<{ id: string; title: string; messages: import("../api/types").Message[] }> => ({ id, title: "A chat", messages: [] }));
  saveShare = vi.fn(async (_t: string, _h: string, format: "pdf" | "html" = "html") => ({ saved: `~/Downloads/XENIO - A chat.${format}`, name: `XENIO - A chat.${format}`, format }));
  openShare = vi.fn(async (_n: string, _r: boolean) => ({ ok: true }));
  setPaused = vi.fn(async () => ({}));
  dismissError = vi.fn(async () => ({}));
  approvals = vi.fn(async () => ({ pending: [] as Approval[], history: [] as Approval[] }));
  decide = vi.fn(async (id: string, decision: "approve" | "approve_task" | "deny") => ({ id, decision }));
  runs = vi.fn(async () => ({ available: true, runs: [] as ReturnType<typeof toSummary>[] }));
  run = vi.fn(async (_id: string) => run());
  runReport = vi.fn(async () => ({ run: "run-1", status: "done", report: "# Report" }));
  runAction = vi.fn(async () => ({}));
  agents = vi.fn(async (): Promise<{ available: boolean; reason?: string; agents: Agent[] }> => ({ available: true, agents: [] }));
  tasks = vi.fn(async () => ({ tasks: [] as import("../api/types").PersonalTask[], counts: {} as Record<string, number> }));
  createTask = vi.fn(async (t: { title: string }) => ({ id: 9, title: t.title, status: "pending" as const, priority: "normal" as const, source: "user", created: "", updated: "" }));
  updateTask = vi.fn(async (id: number) => ({ id, title: "x", status: "done" as const, priority: "normal" as const, source: "user", created: "", updated: "" }));
  deleteTask = vi.fn(async (id: number) => ({ id, title: "x", status: "pending" as const, priority: "normal" as const, source: "user", created: "", updated: "" }));
  projects = vi.fn(async () => ({ projects: [] as import("../api/types").Project[], current: null as string | null,
    workspace: [] as import("../api/types").WorkspaceProject[], workspace_path: null as string | null }));
  schedules = vi.fn(async (): Promise<{ available: boolean; jobs: import("../api/types").ScheduledJob[]; ticking?: boolean;
    reminders?: import("../api/types").Reminder[]; note?: string }> => ({ available: true, jobs: [], ticking: true, reminders: [] }));
  memory = vi.fn(async (_q: string): Promise<import("../api/types").MemoryList> => ({ available: true, editable: false, entries: [] }));
  changeMemory = vi.fn(async (c: import("../api/types").MemoryChange): Promise<import("../api/types").MemoryChanged> => ({ ok: true, store: "user", action: c.action }));
  image = vi.fn(async (id: string): Promise<import("../api/types").ImageJob> => ({ id, state: "generating", prompt: "a boat", size: "1024x1024" }));
  imageFile = vi.fn(async (_id: string): Promise<ArrayBuffer> => new ArrayBuffer(8));
  webImages = vi.fn(async (query: string): Promise<{ query: string; images: import("../api/types").WebImage[] }> => ({ query, images: [] }));
  webImageFile = vi.fn(async (_id: string): Promise<ArrayBuffer> => new ArrayBuffer(8));
  changeImage = vi.fn(async (id: string, _c: Record<string, unknown>): Promise<import("../api/types").ImageJob & { jobs?: import("../api/types").ImageJob[]; saved?: string }> => ({ id, state: "generating", prompt: "a boat", size: "1024x1024" }));
  upload = vi.fn(async (f: File): Promise<import("../api/types").UploadedFile> => ({ id: "f1", name: f.name, size: f.size, kind: "text", mime: "" }));
  dsa = vi.fn(async (): Promise<import("../api/types").DsaStatus> => { throw new Error("no DSA in this test"); });
  dsaReport = vi.fn(async (_p: "week" | "month"): Promise<import("../api/types").DsaReport> => { throw new Error("no DSA in this test"); });
  dsaPace = vi.fn(async (): Promise<import("../api/types").DsaPace> => { throw new Error("no DSA in this test"); });
  dsaDay = vi.fn(async (_d: string): Promise<import("../api/types").DsaDay> => { throw new Error("no DSA in this test"); });
  dsaProblems = vi.fn(async (): Promise<{ problems: import("../api/types").DsaListItem[] }> => { throw new Error("no DSA in this test"); });
  dsaProfile = vi.fn(async (): Promise<import("../api/types").DsaProfile> => { throw new Error("no DSA in this test"); });
  dsaProblem = vi.fn(async (_id: number): Promise<import("../api/types").DsaProblem> => { throw new Error("no DSA in this test"); });
  learning = vi.fn(async (): Promise<import("../api/types").LearningOverview> => ({ topics: [], modes: { teach: "Teach me" }, default_mode: "teach", writer: true, style: "", due: [] }));
  learningTopic = vi.fn(async (_id: number): Promise<import("../api/types").LearningTopic> => { throw new Error("no topic"); });
  lesson = vi.fn(async (_id: number): Promise<import("../api/types").Lesson> => { throw new Error("no lesson"); });
  changeLearning = vi.fn(async (_c: Record<string, unknown>): Promise<import("../api/client").LearningResult> => ({ ok: true }));
  profile = vi.fn(async (): Promise<import("../api/types").ProfileData> => ({ available: true, protected_by: "the macOS Keychain", categories: { identity: "Identity and contact" }, suggestions: [], entries: [], last_form: null }));
  changeProfile = vi.fn(async (_c: import("../api/types").ProfileChange): Promise<{ ok: boolean; value?: string; deleted?: boolean }> => ({ ok: true }));
  context = vi.fn(async (): Promise<import("../api/types").ContextBrief> => ({ focus: null, ambiguous: false, candidates: [],
    project: null, work: [], tasks: [], fix_next: [], problems: [], not_included: [], ms: 1 }));
  activity = vi.fn(async (_limit?: number, _signal?: AbortSignal, _offset?: number, _kind?: string):
    Promise<{ events: XenioEvent[]; more?: boolean; next_offset?: number }> => ({ events: [] as XenioEvent[] }));
  audit = vi.fn(async (): Promise<{ calls: import("../api/types").ToolCall[] }> => ({ calls: [] }));
  desktopStats = vi.fn(async (): Promise<import("../api/types").DesktopStats> => ({ stages: {}, perception_levels: {}, looks: 0,
    answered_without_a_model: 0, vision_answers_reused: 0,
    actions: { total: 0, failed: 0, verified: 0, unverified: 0, not_as_expected: 0, recovered: 0, cancelled: 0 } }));
  setSkill = vi.fn(async (name: string, enabled: boolean) => ({ name, enabled }));
  runDiff = vi.fn(async (id: string): Promise<import("../api/types").RunDiff> => ({ run: id, files: [], diff: "" }));
  startRun = vi.fn(async () => ({ status: "started", note: "Planning in the background" }));
  summonOrb = vi.fn(async () => ({ ok: true }));
  health = vi.fn(async () => ({ checks: [] as import("../api/types").HealthCheck[], checked_at: "2026-10-18T10:00:00", platform: "darwin" }));
  tools = vi.fn(async (): Promise<{ tools: import("../api/types").ToolInfo[]; skills: import("../api/types").SkillInfo[];
    health: Record<string, import("../api/types").HealthCheck> }> => ({ tools: [], skills: [], health: {} }));
  settings = vi.fn(async () => ({ motion: "system" as const, speak_replies: false, orb_detail: "auto" as const, notifications: true, transcript_lines: 50 }));
  saveSettings = vi.fn(async (c: object) => ({ ...(await this.settings()), ...c }));
  transcribe = vi.fn(async () => ({ text: "what time is it" }));
  speak = vi.fn(async () => new ArrayBuffer(8));
  endGrant = vi.fn(async () => ({ grant: null }));
  createReminder = vi.fn(async (text: string, when: string) => ({ id: "abc123", text, when }));
  deleteReminder = vi.fn(async (id: string) => ({ id, text: "x" }));
  location = vi.fn(async (): Promise<{ location: import("../api/types").UserLocation | null }> => ({ location: null }));
  saveLocation = vi.fn(async (c: { label: string }) => ({ location: { label: c.label, lat: null, lon: null, source: "settings" as const, updated: "" } }));
  overlayStatus = vi.fn(async (_status: Record<string, string | boolean | number>) => ({ ok: true }));
  overlayMetric = vi.fn(async (_name: string, _ms: number) => ({ ok: true }));
  voiceListen = vi.fn(async () => ({ listening: true }));
  async remote(): Promise<import("../api/types").RemoteStatus> {
    return { on: false, awake: false, screen: false, state: "off", link: null, address: null, why: null, adding: 0, asking: [], devices: [] };
  }
  backup = vi.fn(async (_op: string, _extra?: { passphrase?: string; on?: boolean }): Promise<BackupStatus> => ({ drive: true, account: "owner@example.com",
    drive_problem: "", passphrase: false, daily: true, running: false, connecting: false, last_ok: "", last_name: "", last_size: 0, last_error: "",
    last_try: "", keep: 14, backups: [] }));
  brief = vi.fn(async (_fresh?: boolean, _signal?: AbortSignal): Promise<import("../api/types").DailyBriefData> => fakeBrief());
  briefOp = vi.fn(async (_op: string, _extra?: object): Promise<import("../api/types").DailyBriefData | { ok: boolean }> => ({ ok: true }));
  notes: import("../api/types").NotificationItem[] = [];
  notifications = vi.fn(async (): Promise<import("../api/types").NotificationCentre> =>
    ({ items: this.notes, unread: this.notes.filter((n) => !n.read).length, available: true }));
  notificationsOp = vi.fn(async (op: "read" | "clear", ids?: number[]): Promise<import("../api/types").NotificationCentre> => {
    this.notes = op === "clear" ? [] : this.notes.map((n) => (!ids || ids.includes(n.id) ? { ...n, read: true } : n));
    return this.notifications();
  });
  voiceDictating = vi.fn(async (on: boolean) => ({ dictating: on }));
  voiceFinish = vi.fn(async () => ({ finished: true }));
  voiceHands = vi.fn(async (on: boolean) => ({ hands: on }));
  voiceLevel = vi.fn(async () => ({ level: 0.4, phase: "listening" as string | null }));
  subscribe = vi.fn((_since: number, onEvent: (e: XenioEvent) => void, onStatus: (s: StreamStatus) => void) => {
    this.listeners.push(onEvent);
    this.status.push(onStatus);
    onStatus("open");
    return () => {};
  });

  emit(type: string, data: Record<string, unknown>): void {
    const event: XenioEvent = { v: 1, seq: ++this.seq, id: `e${this.seq}`, type, at: "2026-10-18T10:00:00", data };
    this.listeners.forEach((l) => l(event));
  }
}

export const toSummary = (r: RunDetail) => ({
  id: r.id, request: r.request, mode: r.mode, status: r.status, project: r.project, created: r.created, updated: r.updated,
  verified: r.verified, outcome: r.outcome, live: r.live, running: r.running,
  tasks: r.tasks.reduce<Record<string, number>>((a, t) => ({ ...a, [t.status]: (a[t.status] ?? 0) + 1 }), {}),
});

export async function renderApp(api: FakeApi, page = "home") {
  window.location.hash = `#/${page}`;
  const store = new Store();
  const app = new AppController(api, store);
  await app.init();
  const utils = render(<AppProvider store={store} app={app}><App /></AppProvider>);
  return { ...utils, store, app };
}

/** jsdom has no Fullscreen API: a working one (requestFullscreen really sets document.fullscreenElement), or one that refuses. Returns undo. */
export function fakeFullscreen(refuse = false): () => void {
  let current: Element | null = null;
  const proto = Element.prototype as unknown as Record<string, unknown>;
  const had = proto.requestFullscreen;
  Object.defineProperty(document, "fullscreenElement", { configurable: true, get: () => current });
  Object.defineProperty(document, "fullscreenEnabled", { configurable: true, get: () => !refuse });
  proto.requestFullscreen = function (this: Element) {
    if (refuse) return Promise.reject(new TypeError("not allowed"));
    current = this; document.dispatchEvent(new Event("fullscreenchange"));
    return Promise.resolve();
  };
  (document as unknown as Record<string, unknown>).exitFullscreen = () => { current = null; document.dispatchEvent(new Event("fullscreenchange")); return Promise.resolve(); };
  return () => {
    proto.requestFullscreen = had;
    delete (document as unknown as Record<string, unknown>).fullscreenElement;
    delete (document as unknown as Record<string, unknown>).fullscreenEnabled;
    delete (document as unknown as Record<string, unknown>).exitFullscreen;
  };
}

/** A daily brief with every section filled, for the Today page's tests. */
export function fakeBrief(over: Partial<import("../api/types").DailyBriefData> = {}): import("../api/types").DailyBriefData {
  return {
    made: "2026-12-11T08:00:00+05:30", day: "2026-12-11", date: "Friday, 11 December", part: "morning", name: "", took: 0.6, seen: false,
    lines: ["2 events left today, first Standup at 10 AM.", "1 important email from Priya.", "DSA: day 5 of your streak is waiting."],
    one_thing: { kind: "streak", title: "Keep your 4-day streak", why: "Solve Two Sum before midnight.", href: "#/practice/1", action: "Solve it" },
    spoken: "Good morning. It's Friday, 11 December. Your one thing: Keep your 4-day streak.",
    settings: { on: true, time: "08:00", speak: true, name: "" },
    sections: {
      schedule: { available: true, events: [
        { id: "e1", title: "Standup", start: "2026-12-11T10:00:00+05:30", end: "2026-12-11T10:15:00+05:30", link: "https://calendar.google.com/x" },
        { id: "e2", title: "Design review", start: "2026-12-11T15:00:00+05:30", end: "2026-12-11T16:00:00+05:30" }] },
      inbox: { available: true, account: "owner@gmail.com", messages: [{ id: "m1", from: "Priya Shah", subject: "Offer letter", snippet: "Please sign by Monday", date: "" }] },
      dsa: { available: true, started: true, streak: { current: 4, best: 6, today: 0, goal: 1, done_today: false, at_risk: true },
        today: { id: 1, title: "Two Sum", level: "Easy", concept: "Hash map", status: "todo" },
        plan: [{ title: "Valid Anagram", done: true, type: "drill", why: "off-by-one" }, { title: "Group Anagrams", done: false, type: "resolve", why: "re-solve", id: 7 }],
        resolves_due: 2, resolves: [{ id: 7, title: "Group Anagrams", level: "Medium" }], rating: 1240, level: { level: 2, title: "Apprentice" } },
      tasks: { available: true, counts: { open: 2, overdue: 1 }, top: [{ id: 1, title: "Pay rent", overdue: true, due: "2026-12-10" }, { id: 2, title: "Call bank" }] },
      reminders: { available: true, items: [{ text: "call mom", at: "2026-12-11T18:00:00+05:30" }] },
      heads_up: { available: true, items: [{ tone: "warn", text: "Last backup was 3 days ago", href: "#/settings" }] },
    },
    ...over,
  };
}
