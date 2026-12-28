// The typed client for XENIO's local API (/api/v1). The page holds no secrets: only the per-start session token XENIO
// printed (it arrives in the URL fragment, which browsers never send to a server, and lives in this tab only).

import type { MailOp, MailState, Work } from "../mail/types";
import type { CodeRun, ImageJob, Message, WebImage } from "./types";
import type {
  Agent, Approval, ContextBrief, DesktopStats, DsaListItem, DsaProblem, DsaProfile, DsaDay, DsaPace, DsaReport, DsaStatus, HealthCheck, LearningOverview, LearningTopic, Lesson, MemoryChange, MemoryChanged, MemoryList, PersonalTask, UploadedFile, ProfileChange, ProfileData, Project, Reminder, RunDetail, RunDiff,
  RunSummary, ScheduledJob, SkillInfo, Snapshot, ToolCall, ToolInfo, UiSettings, UserLocation, BackupOp, BackupStatus, WorkspaceProject, XenioEvent,
} from "./types";

export type ActivityKind = "all" | "requests" | "engineering" | "approvals" | "scheduled" | "changes" | "system";

export interface ActivityPage {
  events: XenioEvent[];
  more?: boolean;
  next_offset?: number;
}

export interface RunRequest {
  request: string;
  project?: string;
  path?: string;
  mode?: "" | "change" | "plan" | "explain" | "review" | "test";
}

export interface LocationChange {
  label: string;
  lat?: number | null;
  lon?: number | null;
  source?: "settings" | "device";
  accuracy_m?: number | null;
}

export class ApiError extends Error {
  readonly status: number;
  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

export type StreamStatus = "connecting" | "open" | "retrying" | "unauthorized" | "closed";

export interface Unavailable {
  available: false;
  reason?: string;
}

export interface LearningResult { ok?: boolean; result?: CodeRun; lesson?: number; [key: string]: unknown }

export interface XenioApi {
  foundry(signal?: AbortSignal): Promise<import("./types").FoundryOverview>;
  foundryState(id: string, signal?: AbortSignal): Promise<import("./types").FoundryState>;
  foundryDo(command: string, body?: Record<string, unknown>): Promise<Record<string, unknown>>;
  foundryPicture(workflow: string, agent: string, signal?: AbortSignal): Promise<ArrayBuffer>;
  foundryFile(workflow: string, path: string, signal?: AbortSignal): Promise<ArrayBuffer>;
  readonly demo: boolean;
  snapshot(signal?: AbortSignal): Promise<Snapshot>;
  chat(text: string, via: "text" | "voice", quiet?: boolean, files?: string[]): Promise<{ turn: string }>;
  upload(file: File): Promise<UploadedFile>;
  image(id: string, signal?: AbortSignal): Promise<ImageJob>;
  imageFile(id: string, signal?: AbortSignal): Promise<ArrayBuffer>;
  webImages(query: string, signal?: AbortSignal): Promise<{ query: string; images: WebImage[] }>;
  webImageFile(id: string, signal?: AbortSignal): Promise<ArrayBuffer>;
  changeImage(id: string, change: Record<string, unknown>): Promise<ImageJob & { jobs?: ImageJob[]; saved?: string }>;
  learning(signal?: AbortSignal): Promise<LearningOverview>;
  learningTopic(id: number, signal?: AbortSignal): Promise<LearningTopic>;
  lesson(id: number, signal?: AbortSignal): Promise<Lesson>;
  dsa(signal?: AbortSignal): Promise<DsaStatus>;
  dsaProblem(id: number, signal?: AbortSignal): Promise<DsaProblem>;
  dsaProfile(signal?: AbortSignal): Promise<DsaProfile>;
  dsaProblems(signal?: AbortSignal): Promise<{ problems: DsaListItem[] }>;
  dsaReport(period: "week" | "month", signal?: AbortSignal): Promise<DsaReport>;
  dsaDay(day: string, signal?: AbortSignal): Promise<DsaDay>;
  dsaPace(signal?: AbortSignal): Promise<DsaPace>;
  changeLearning(change: Record<string, unknown>): Promise<LearningResult>;
  cancel(): Promise<{ cancelled: boolean }>;
  phantomAnswer(id: string, go: boolean): Promise<{ ok: boolean; go: boolean }>;
  phantomStop(): Promise<{ stopped: boolean }>;
  phantomChoose(choice: "take_over" | "together"): Promise<{ ok: boolean }>;
  auraDemo(): Promise<{ ok: boolean; seconds: number }>;
  meetingCapture(action: "start" | "pause" | "resume" | "stop" | "status", options?: { app?: string; mic?: boolean; event?: string }): Promise<import("./types").MeetingCapture>;
  meetingUpcoming(fresh?: boolean): Promise<import("./types").Upcoming>;
  models(): Promise<import("./types").ModelCatalog>;
  chooseModel(model: string): Promise<import("./types").ModelCatalog>;
  chooseEffort(effort: import("./types").Effort): Promise<import("./types").ModelCatalog>;
  meetingBriefing(event: string, fresh?: boolean): Promise<import("./types").Briefing>;
  meetingList(): Promise<{ meetings: import("./types").MeetingSummary[]; live: string }>;
  meetingTeam(meeting: string, ask: string, specialist?: string): Promise<{ job: import("./types").MeetingItem }>;
  meetingCommand(meeting: string, text: string): Promise<{ kind: string; reply?: string; item?: import("./types").MeetingItem; job?: import("./types").MeetingItem }>;
  meetingEdit(meeting: string, id: string, changes: Record<string, string | null>): Promise<{ item: import("./types").MeetingItem }>;
  meetingRename(meeting: string, title: string): Promise<{ meeting: { id: string; title: string } }>;
  meetingJob(meeting: string, id: string, action: "pause" | "cancel" | "resume"): Promise<{ job: import("./types").MeetingItem }>;
  meetingEvents(meeting: string, since?: number): Promise<{ meeting: string; events: import("./types").MeetingEvent[] }>;
  meetingBoard(meeting: string): Promise<import("../pages/Whiteboard").BoardState>;
  meetingParticipation(meeting: string): Promise<import("./types").ParticipationState>;
  meetingParticipationSet(meeting: string, changes: Partial<import("./types").Participation>, asDefault?: boolean): Promise<import("./types").ParticipationState>;
  meetingNudge(meeting: string, id: string): Promise<{ item: import("./types").MeetingItem }>;
  meetingBoardOp(meeting: string, op: "add" | "update" | "remove", item: Record<string, unknown>, baseVersion?: number): Promise<{ item: unknown }>;
  meetingBoardRestore(meeting: string, seq: number): Promise<{ changed: number }>;
  meetingBoardMiro(meeting: string, body: Record<string, unknown>): Promise<import("../pages/Whiteboard").BoardState>;
  meetingApprove(meeting: string, id: string, yes: boolean): Promise<{ item: import("./types").MeetingItem }>;
  meetingTranscript(meeting?: string): Promise<{ meeting: { id: string; title: string } | null; lines: import("./types").MeetingLine[]; items?: import("./types").MeetingItem[] }>;
  newConversation(): Promise<{ ok: boolean }>;
  chats(query: string, signal?: AbortSignal): Promise<{ chats: import("./types").ChatSummary[]; current: string | null }>;
  changeChat(id: string, action: "open" | "delete" | "pin" | "unpin"): Promise<{ ok: boolean }>;
  renameChat(id: string, title: string): Promise<{ ok: boolean; title: string }>;
  deleteAllChats(): Promise<{ ok: boolean; removed: number }>;
  editMessage(message: string, text: string): Promise<{ turn: string }>;
  regenerate(message: string): Promise<{ turn: string }>;
  branch(message: string): Promise<{ ok: boolean; id: string }>;
  chatAll(id: string): Promise<{ id: string; title: string; messages: Message[] }>;
  saveShare(title: string, html: string, format?: "pdf" | "html"): Promise<{ saved: string; name: string; format?: string }>;
  openShare(name: string, reveal: boolean): Promise<{ ok: boolean }>;
  setPaused(paused: boolean): Promise<unknown>;
  dismissError(): Promise<unknown>;
  approvals(signal?: AbortSignal): Promise<{ pending: Approval[]; history: Approval[] }>;
  decide(id: string, decision: "approve" | "approve_task" | "deny", confirmText?: string): Promise<{ id: string; decision: string }>;
  endGrant(): Promise<{ grant: null }>;
  createReminder(text: string, when: string): Promise<{ id: string; text: string; when: string }>;
  deleteReminder(id: string): Promise<{ id: string; text: string }>;
  location(signal?: AbortSignal): Promise<{ location: UserLocation | null }>;
  saveLocation(change: LocationChange): Promise<{ location: UserLocation | null }>;
  overlayStatus(status: Record<string, string | boolean | number>): Promise<{ ok: boolean }>;
  overlayMetric(name: string, ms: number): Promise<{ ok: boolean }>;
  runs(signal?: AbortSignal): Promise<{ available: boolean; reason?: string; runs: RunSummary[] }>;
  run(id: string, signal?: AbortSignal): Promise<RunDetail>;
  runReport(id: string, signal?: AbortSignal): Promise<{ run: string; status: string; report: string }>;
  runAction(id: string, action: "approve" | "cancel" | "apply" | "push" | "pull_request"): Promise<Record<string, unknown>>;
  agents(signal?: AbortSignal): Promise<{ available: boolean; reason?: string; agents: Agent[] }>;
  tasks(status?: string, signal?: AbortSignal): Promise<{ tasks: PersonalTask[]; counts: Record<string, number> }>;
  createTask(task: { title: string; priority?: string; due?: string; project?: string; description?: string }): Promise<PersonalTask>;
  updateTask(id: number, action: "complete" | "reopen"): Promise<PersonalTask>;
  deleteTask(id: number): Promise<PersonalTask>;
  projects(signal?: AbortSignal): Promise<{ projects: Project[]; current: string | null; workspace?: WorkspaceProject[]; workspace_path?: string | null }>;
  schedules(signal?: AbortSignal): Promise<{ available: boolean; jobs: ScheduledJob[]; reminders?: Reminder[]; ticking?: boolean; timezone?: string; note?: string }>;
  memory(query: string, signal?: AbortSignal): Promise<MemoryList>;
  changeMemory(change: MemoryChange): Promise<MemoryChanged>;
  profile(signal?: AbortSignal): Promise<ProfileData>;
  changeProfile(change: ProfileChange): Promise<{ ok: boolean; value?: string; deleted?: boolean }>;
  context(query?: string, signal?: AbortSignal): Promise<ContextBrief>;
  activity(limit?: number, signal?: AbortSignal, offset?: number, kind?: ActivityKind): Promise<ActivityPage>;
  audit(limit?: number, signal?: AbortSignal): Promise<{ calls: ToolCall[] }>;
  desktopStats(signal?: AbortSignal): Promise<DesktopStats>;
  setSkill(name: string, enabled: boolean): Promise<{ name: string; enabled: boolean }>;
  runDiff(id: string, signal?: AbortSignal): Promise<RunDiff>;
  startRun(request: RunRequest): Promise<{ status: string; note?: string; project?: string }>;
  summonOrb(mode?: "chat" | "voice"): Promise<{ ok: boolean }>;
  quit?(): Promise<unknown>;
  health(force?: boolean, signal?: AbortSignal): Promise<{ checks: HealthCheck[]; checked_at: string; platform: string }>;
  tools(signal?: AbortSignal): Promise<{ tools: ToolInfo[]; skills: SkillInfo[]; health: Record<string, HealthCheck> }>;
  settings(signal?: AbortSignal): Promise<UiSettings>;
  saveSettings(changes: Partial<UiSettings>): Promise<UiSettings>;
  transcribe(wav: Blob): Promise<{ text: string }>;
  /** `voice`: a sample of another one than XENIO's own */
  speak(text: string, signal?: AbortSignal, voice?: string): Promise<ArrayBuffer>;
  voiceListen(): Promise<{ listening: boolean }>;
  voiceFinish(): Promise<{ finished: boolean }>;
  voiceHands(on: boolean): Promise<{ hands: boolean }>;
  /** a message is being spoken into the box: "Xenio" in it does not wake XENIO */
  voiceDictating(on: boolean): Promise<{ dictating: boolean }>;
  voiceLevel(signal?: AbortSignal): Promise<{ level: number; phase: string | null }>;
  backup(op: BackupOp, extra?: { passphrase?: string; on?: boolean }): Promise<BackupStatus>;
  remote(op: import("./types").RemoteOp, extra?: { id?: string; on?: boolean }): Promise<import("./types").RemoteStatus>;
  mail(signal?: AbortSignal): Promise<MailState>;
  mailOp(op: MailOp, extra?: Record<string, unknown>): Promise<MailState>;
  /** what the mailroom does at this moment, a few words long */
  mailWork(): Promise<{ work: Work | null }>;
  cloud(op: "begin" | "update" | "leave", extra?: { line?: string; anyway?: boolean }): Promise<MailState>;
  cloudScript(): Promise<{ script: string }>;
  brief(fresh?: boolean, signal?: AbortSignal): Promise<import("./types").DailyBriefData>;
  /** your day, which your own server keeps; `on: false` without one */
  plan(op?: string, extra?: Record<string, unknown>): Promise<import("../plan/types").PlanHere>;
  briefOp(op: import("./types").BriefOp, extra?: Partial<import("./types").BriefSettings>): Promise<import("./types").DailyBriefData | { ok: boolean }>;
  notifications(signal?: AbortSignal): Promise<import("./types").NotificationCentre>;
  notificationsOp(op: "read" | "clear", ids?: number[]): Promise<import("./types").NotificationCentre>;
  subscribe(since: number, onEvent: (event: XenioEvent) => void, onStatus: (status: StreamStatus) => void): () => void;
}

const TOKEN_KEY = "xenio.session-token";

/** A window that XENIO opened by a command (Windows, Linux) has a code that works once; it is changed for the key here, and gone from the address at once. */
export async function onceKey(win: Window = window): Promise<string | null> {
  const code = /(?:^#|&)once=([A-Za-z0-9_-]{20,})/.exec(win.location.hash)?.[1];
  if (!code) return null;
  win.history.replaceState(null, "", win.location.pathname + win.location.search);
  try {
    const answer = await win.fetch("/api/v1/window/key", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ code }) });
    const key = answer.ok ? ((await answer.json()) as { key?: string }).key : "";
    if (!key) return null;
    win.sessionStorage.setItem(TOKEN_KEY, key);
    return key;
  } catch {
    return null;
  }
}

/** The session token: from the URL fragment XENIO opened (then removed from the address bar), else this tab's copy. */
export function readToken(win: Window = window): string | null {
  const match = /(?:^#|&)token=([A-Za-z0-9_-]{20,})/.exec(win.location.hash);
  if (match?.[1]) {
    try {
      win.sessionStorage.setItem(TOKEN_KEY, match[1]);
    } catch {
      /* storage blocked: keep it in memory for this page only */
    }
    const route = win.location.hash.replace(/(?:^#|&)token=[A-Za-z0-9_-]+/, "").replace(/^#?&?/, "");
    win.history.replaceState(null, "", win.location.pathname + win.location.search + (route ? `#${route}` : ""));
    return match[1];
  }
  try {
    return win.sessionStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

function withTimeout(ms: number, signal?: AbortSignal): AbortSignal {
  const timeout = AbortSignal.timeout(ms);
  return signal && "any" in AbortSignal ? AbortSignal.any([signal, timeout]) : (signal ?? timeout);
}

export class HttpApi implements XenioApi {
  readonly demo = false;
  private readonly base: string;
  /** null on your phone: it is known by a cookie no script can read (app/ui/remote.py) */
  private readonly token: string | null;
  /** the phone's Reflex switch: what is sent goes straight to XENIO's hands on the Mac */
  act = false;

  constructor(token: string | null, base = "/api/v1") {
    this.token = token;
    this.base = base;
  }

  private async request<T>(method: string, path: string, options: { body?: unknown; raw?: BodyInit; type?: string;
    signal?: AbortSignal; timeout?: number; binary?: boolean; headers?: Record<string, string> } = {}): Promise<T> {
    const headers: Record<string, string> = { ...(this.token === null ? {} : { Authorization: `Bearer ${this.token}` }), ...options.headers };
    let body: BodyInit | undefined;
    if (options.raw !== undefined) {
      body = options.raw;
      headers["Content-Type"] = options.type ?? "application/octet-stream";
    } else if (options.body !== undefined) {
      body = JSON.stringify(options.body);
      headers["Content-Type"] = "application/json";
    }
    let response: Response;
    try {
      response = await fetch(this.base + path, { method, headers, body, credentials: this.token === null ? "same-origin" : "omit", cache: "no-store",
        signal: withTimeout(options.timeout ?? 20_000, options.signal) });
    } catch (error) {
      if (error instanceof DOMException && error.name === "TimeoutError") {
        throw new ApiError("XENIO did not answer in time", 504);
      }
      if (error instanceof DOMException && error.name === "AbortError") throw error;
      throw new ApiError(this.token === null ? "Your Mac did not answer. Is it awake, with XENIO open?" : "XENIO is not reachable. Is `python -m app.main --ui` still running?", 0);
    }
    if (!response.ok) {
      let message = `XENIO answered ${response.status}`;
      try {
        const data = (await response.json()) as { error?: string };
        if (data.error) message = data.error;
      } catch {
        /* not JSON */
      }
      throw new ApiError(message, response.status);
    }
    return (options.binary ? await response.arrayBuffer() : await response.json()) as T;
  }

  snapshot(signal?: AbortSignal) { return this.request<Snapshot>("GET", "/snapshot", { signal }); }
  chat(text: string, via: "text" | "voice", quiet = false, files: string[] = []) {
    return this.request<{ turn: string }>("POST", "/chat", { body: { text, via, ...(quiet ? { quiet } : {}), ...(files.length ? { files } : {}), ...(this.act ? { act: true } : {}) } });
  }
  upload(file: File) {
    return this.request<UploadedFile>("POST", "/uploads", { raw: file, type: "application/octet-stream", timeout: 180_000, headers: { "X-File-Name": encodeURIComponent(file.name) } });
  }
  image(id: string, signal?: AbortSignal) { return this.request<ImageJob>("GET", `/images/${id}`, { signal }); }
  imageFile(id: string, signal?: AbortSignal) { return this.request<ArrayBuffer>("GET", `/images/${id}/file`, { signal, binary: true, timeout: 60_000 }); }
  webImages(query: string, signal?: AbortSignal) { return this.request<{ query: string; images: WebImage[] }>("GET", `/web-images?q=${encodeURIComponent(query)}`, { signal, timeout: 20_000 }); }
  webImageFile(id: string, signal?: AbortSignal) { return this.request<ArrayBuffer>("GET", `/web-images/${id}`, { signal, binary: true, timeout: 30_000 }); }
  changeImage(id: string, change: Record<string, unknown>) { return this.request<ImageJob & { jobs?: ImageJob[]; saved?: string }>("POST", `/images/${id}`, { body: change, timeout: 30_000 }); }
  learning(signal?: AbortSignal) { return this.request<LearningOverview>("GET", "/learning", { signal }); }
  learningTopic(id: number, signal?: AbortSignal) { return this.request<LearningTopic>("GET", `/learning/topics/${id}`, { signal }); }
  lesson(id: number, signal?: AbortSignal) { return this.request<Lesson>("GET", `/learning/lessons/${id}`, { signal }); }
  dsa(signal?: AbortSignal) { return this.request<DsaStatus>("GET", "/learning/dsa", { signal }); }
  dsaProblem(id: number, signal?: AbortSignal) { return this.request<DsaProblem>("GET", `/learning/dsa/${id}`, { signal }); }
  dsaReport(period: "week" | "month", signal?: AbortSignal) { return this.request<DsaReport>("GET", `/learning/dsa/report/${period}`, { signal }); }
  dsaPace(signal?: AbortSignal) { return this.request<DsaPace>("GET", "/learning/dsa/pace", { signal }); }
  dsaDay(day: string, signal?: AbortSignal) { return this.request<DsaDay>("GET", `/learning/dsa/day/${encodeURIComponent(day)}`, { signal }); }
  dsaProblems(signal?: AbortSignal) { return this.request<{ problems: DsaListItem[] }>("GET", "/learning/dsa/problems", { signal }); }
  dsaProfile(signal?: AbortSignal) { return this.request<DsaProfile>("GET", "/learning/dsa/profile", { signal }); }
  changeLearning(change: Record<string, unknown>) {
    // writing a lesson, and running or marking code, take longer than an ordinary request
    return this.request<LearningResult>("POST", "/learning", { body: change, timeout: change.action === "compose" || change.action === "add_material" || ["dsa_today", "dsa_more", "dsa_practice", "dsa_sheet_item", "dsa_sheet_next", "dsa_test", "dsa_upgrade", "dsa_ask", "dsa_solution", "dsa_fix", "dsa_complexity", "dsa_learn", "dsa_pattern_problem", "dsa_lesson_again"].includes(String(change.action)) ? 400_000 : 90_000 });
  }
  cancel() { return this.request<{ cancelled: boolean }>("POST", "/chat/cancel", { body: {} }); }
  phantomAnswer(id: string, go: boolean) { return this.request<{ ok: boolean; go: boolean }>("POST", "/phantom/answer", { body: { id, go } }); }
  phantomStop() { return this.request<{ stopped: boolean }>("POST", "/phantom/stop", { body: {} }); }
  phantomChoose(choice: "take_over" | "together") { return this.request<{ ok: boolean }>("POST", "/phantom/choose", { body: { choice } }); }
  auraDemo() { return this.request<{ ok: boolean; seconds: number }>("POST", "/aura/demo", { body: {} }); }
  meetingList() { return this.request<{ meetings: import("./types").MeetingSummary[]; live: string }>("GET", "/meetings"); }
  meetingTeam(meeting: string, ask: string, specialist = "") {
    return this.request<{ job: import("./types").MeetingItem }>("POST", "/meetings/team", { body: { meeting, ask, specialist } });
  }
  meetingCommand(meeting: string, text: string) {
    return this.request<{ kind: string; reply?: string; item?: import("./types").MeetingItem; job?: import("./types").MeetingItem }>("POST", "/meetings/command", { body: { meeting, text } });
  }
  meetingEdit(meeting: string, id: string, changes: Record<string, string | null>) {
    return this.request<{ item: import("./types").MeetingItem }>("POST", "/meetings/edit", { body: { meeting, id, changes } });
  }
  meetingRename(meeting: string, title: string) {
    return this.request<{ meeting: { id: string; title: string } }>("POST", "/meetings/edit", { body: { meeting, title } });
  }
  meetingJob(meeting: string, id: string, action: "pause" | "cancel" | "resume") {
    return this.request<{ job: import("./types").MeetingItem }>("POST", "/meetings/job", { body: { meeting, id, action } });
  }
  meetingEvents(meeting: string, since = 0) {
    return this.request<{ meeting: string; events: import("./types").MeetingEvent[] }>("GET", `/meetings/events?meeting=${encodeURIComponent(meeting)}&since=${since}`);
  }
  meetingParticipation(meeting: string) {
    return this.request<import("./types").ParticipationState>("GET", `/meetings/participation?meeting=${encodeURIComponent(meeting)}`);
  }
  meetingParticipationSet(meeting: string, changes: Partial<import("./types").Participation>, asDefault = false) {
    return this.request<import("./types").ParticipationState>("POST", "/meetings/participation", { body: { meeting, changes, as_default: asDefault } });
  }
  meetingNudge(meeting: string, id: string) {
    return this.request<{ item: import("./types").MeetingItem }>("POST", "/meetings/nudge", { body: { meeting, id, action: "dismiss" } });
  }
  meetingBoard(meeting: string) {
    return this.request<import("../pages/Whiteboard").BoardState>("GET", `/meetings/board?meeting=${encodeURIComponent(meeting)}`);
  }
  meetingBoardOp(meeting: string, op: "add" | "update" | "remove", item: Record<string, unknown>, baseVersion?: number) {
    return this.request<{ item: unknown }>("POST", "/meetings/board/op", { body: { meeting, op, item, ...(baseVersion != null ? { base_version: baseVersion } : {}) } });
  }
  meetingBoardRestore(meeting: string, seq: number) {
    return this.request<{ changed: number }>("POST", "/meetings/board/restore", { body: { meeting, seq } });
  }
  meetingBoardMiro(meeting: string, body: Record<string, unknown>) {
    return this.request<import("../pages/Whiteboard").BoardState>("POST", "/meetings/board/miro", { body: { meeting, ...body } });
  }
  meetingApprove(meeting: string, id: string, yes: boolean) {
    return this.request<{ item: import("./types").MeetingItem }>("POST", "/meetings/approve", { body: { meeting, id, yes } });
  }
  meetingTranscript(meeting = "") {
    return this.request<{ meeting: { id: string; title: string } | null; lines: import("./types").MeetingLine[]; items?: import("./types").MeetingItem[] }>("GET", `/meetings/transcript${meeting ? `?meeting=${encodeURIComponent(meeting)}` : ""}`);
  }
  models() { return this.request<import("./types").ModelCatalog>("GET", "/models"); }
  chooseModel(model: string) { return this.request<import("./types").ModelCatalog>("POST", "/models", { body: { model } }); }
  chooseEffort(effort: import("./types").Effort) { return this.request<import("./types").ModelCatalog>("POST", "/models/effort", { body: { effort } }); }
  meetingUpcoming(fresh = false) {
    return this.request<import("./types").Upcoming>("GET", `/meetings/upcoming${fresh ? "?fresh=1" : ""}`);
  }
  meetingBriefing(event: string, fresh = false) {
    return this.request<import("./types").Briefing>("GET", `/meetings/briefing?event=${encodeURIComponent(event)}${fresh ? "&fresh=1" : ""}`);
  }
  meetingCapture(action: "start" | "pause" | "resume" | "stop" | "status", options: { app?: string; mic?: boolean; event?: string } = {}) {
    return action === "status" ? this.request<import("./types").MeetingCapture>("GET", "/meetings/capture")
      : this.request<import("./types").MeetingCapture>("POST", "/meetings/capture", { body: { action, ...options } });
  }
  newConversation() { return this.request<{ ok: boolean }>("POST", "/chat/new", { body: {}, timeout: 70_000 }); }
  chats(query: string, signal?: AbortSignal) { return this.request<{ chats: import("./types").ChatSummary[]; current: string | null }>("GET", `/chats?q=${encodeURIComponent(query)}`, { signal }); }
  changeChat(id: string, action: "open" | "delete" | "pin" | "unpin") { return this.request<{ ok: boolean }>("POST", `/chats/${encodeURIComponent(id)}`, { body: { action } }); }
  renameChat(id: string, title: string) { return this.request<{ ok: boolean; title: string }>("POST", `/chats/${encodeURIComponent(id)}`, { body: { action: "rename", title } }); }
  deleteAllChats() { return this.request<{ ok: boolean; removed: number }>("POST", "/chats", { body: { action: "delete_all" } }); }
  editMessage(message: string, text: string) { return this.request<{ turn: string }>("POST", "/chat/edit", { body: { message, text }, timeout: 30_000 }); }
  regenerate(message: string) { return this.request<{ turn: string }>("POST", "/chat/regenerate", { body: { message }, timeout: 30_000 }); }
  branch(message: string) { return this.request<{ ok: boolean; id: string }>("POST", "/chat/branch", { body: { message } }); }
  chatAll(id: string) { return this.request<{ id: string; title: string; messages: Message[] }>("GET", `/chats/${encodeURIComponent(id)}/messages`, { timeout: 30_000 }); }
  saveShare(title: string, html: string, format: "pdf" | "html" = "html") { return this.request<{ saved: string; name: string; format?: string }>("POST", "/chats/share", { body: { title, html, format }, timeout: 150_000 }); }
  openShare(name: string, reveal: boolean) { return this.request<{ ok: boolean }>("POST", "/chats/share/open", { body: { name, reveal } }); }
  setPaused(paused: boolean) { return this.request("POST", "/assistant/pause", { body: { paused } }); }
  dismissError() { return this.request("POST", "/assistant/dismiss", { body: {} }); }
  approvals(signal?: AbortSignal) { return this.request<{ pending: Approval[]; history: Approval[] }>("GET", "/approvals", { signal }); }
  decide(id: string, decision: "approve" | "approve_task" | "deny", confirmText = "") {
    return this.request<{ id: string; decision: string }>("POST", `/approvals/${encodeURIComponent(id)}`,
      { body: { decision, confirm_text: confirmText } });
  }
  endGrant() { return this.request<{ grant: null }>("POST", "/approvals/grant/end", { body: {} }); }
  createReminder(text: string, when: string) {
    return this.request<{ id: string; text: string; when: string }>("POST", "/reminders", { body: { text, when } });
  }
  deleteReminder(id: string) { return this.request<{ id: string; text: string }>("DELETE", `/reminders/${encodeURIComponent(id)}`); }
  location(signal?: AbortSignal) { return this.request<{ location: UserLocation | null }>("GET", "/location", { signal }); }
  saveLocation(change: LocationChange) {
    return this.request<{ location: UserLocation | null }>("PUT", "/location", { body: change });
  }
  overlayStatus(status: Record<string, string | boolean | number>) {
    return this.request<{ ok: boolean }>("POST", "/overlay/status", { body: status });
  }
  overlayMetric(name: string, ms: number) { return this.request<{ ok: boolean }>("POST", "/overlay/metric", { body: { name, ms } }); }
  foundry(signal?: AbortSignal) { return this.request<import("./types").FoundryOverview>("GET", "/foundry", { signal }); }
  foundryState(id: string, signal?: AbortSignal) { return this.request<import("./types").FoundryState>("GET", `/foundry/workflows/${encodeURIComponent(id)}`, { signal, timeout: 30_000 }); }
  foundryPicture(workflow: string, agent: string, signal?: AbortSignal) { return this.request<ArrayBuffer>("GET", `/foundry/live/${encodeURIComponent(workflow)}/${encodeURIComponent(agent)}`, { signal, binary: true, timeout: 15_000 }); }
  foundryFile(workflow: string, path: string, signal?: AbortSignal) { return this.request<ArrayBuffer>("GET", `/foundry/file/${encodeURIComponent(workflow)}/${path.split("/").map(encodeURIComponent).join("/")}`, { signal, binary: true, timeout: 60_000 }); }
  foundryDo(command: string, body: Record<string, unknown> = {}) { return this.request<Record<string, unknown>>("POST", `/foundry/${encodeURIComponent(command)}`, { body, timeout: 300_000 }); }
  runs(signal?: AbortSignal) { return this.request<{ available: boolean; reason?: string; runs: RunSummary[] }>("GET", "/engineering/runs", { signal }); }
  run(id: string, signal?: AbortSignal) { return this.request<RunDetail>("GET", `/engineering/runs/${encodeURIComponent(id)}`, { signal }); }
  runReport(id: string, signal?: AbortSignal) {
    return this.request<{ run: string; status: string; report: string }>("GET", `/engineering/runs/${encodeURIComponent(id)}/report`, { signal });
  }
  runAction(id: string, action: "approve" | "cancel" | "apply" | "push" | "pull_request") {
    // apply/push/pull_request wait for the user's answer in Approvals: allow the gate's full time
    return this.request<Record<string, unknown>>("POST", `/engineering/runs/${encodeURIComponent(id)}/${action}`,
      { body: {}, timeout: 300_000 });
  }
  agents(signal?: AbortSignal) { return this.request<{ available: boolean; reason?: string; agents: Agent[] }>("GET", "/agents", { signal }); }
  tasks(status = "all", signal?: AbortSignal) {
    return this.request<{ tasks: PersonalTask[]; counts: Record<string, number> }>("GET", `/tasks?status=${encodeURIComponent(status)}`, { signal });
  }
  createTask(task: { title: string; priority?: string; due?: string; project?: string; description?: string }) {
    return this.request<PersonalTask>("POST", "/tasks", { body: task });
  }
  updateTask(id: number, action: "complete" | "reopen") { return this.request<PersonalTask>("POST", `/tasks/${id}`, { body: { action } }); }
  deleteTask(id: number) { return this.request<PersonalTask>("DELETE", `/tasks/${id}`); }
  projects(signal?: AbortSignal) {
    return this.request<{ projects: Project[]; current: string | null; workspace?: WorkspaceProject[]; workspace_path?: string | null }>(
      "GET", "/projects", { signal });
  }
  schedules(signal?: AbortSignal) {
    return this.request<{ available: boolean; jobs: ScheduledJob[]; reminders?: Reminder[]; ticking?: boolean; timezone?: string; note?: string }>(
      "GET", "/schedules", { signal });
  }
  memory(query: string, signal?: AbortSignal) {
    return this.request<MemoryList>("GET", `/memory?q=${encodeURIComponent(query)}`, { signal });
  }
  profile(signal?: AbortSignal) {
    return this.request<ProfileData>("GET", "/profile", { signal });
  }
  changeProfile(change: ProfileChange) {
    return this.request<{ ok: boolean; value?: string; deleted?: boolean }>("POST", "/profile", { body: change });
  }
  changeMemory(change: MemoryChange) {
    return this.request<MemoryChanged>("POST", "/memory", { body: change });
  }
  context(query = "", signal?: AbortSignal) { return this.request<ContextBrief>("GET", `/context?q=${encodeURIComponent(query)}`, { signal }); }
  activity(limit = 200, signal?: AbortSignal, offset = 0, kind: ActivityKind = "all") {
    return this.request<ActivityPage>("GET", `/activity?limit=${limit}&offset=${offset}&kind=${kind}`, { signal });
  }
  audit(limit = 200, signal?: AbortSignal) { return this.request<{ calls: ToolCall[] }>("GET", `/audit?limit=${limit}`, { signal }); }
  desktopStats(signal?: AbortSignal) { return this.request<DesktopStats>("GET", "/desktop-stats", { signal }); }
  setSkill(name: string, enabled: boolean) {
    return this.request<{ name: string; enabled: boolean }>("PUT", `/skills/${encodeURIComponent(name)}`, { body: { enabled }, timeout: 60_000 });
  }
  runDiff(id: string, signal?: AbortSignal) {
    return this.request<RunDiff>("GET", `/engineering/runs/${encodeURIComponent(id)}/diff`, { signal, timeout: 60_000 });
  }
  startRun(request: RunRequest) {
    return this.request<{ status: string; note?: string; project?: string }>("POST", "/engineering/runs", { body: request, timeout: 70_000 });
  }
  summonOrb(mode?: "chat" | "voice") { return this.request<{ ok: boolean }>("POST", "/overlay/summon", { body: mode ? { mode } : {} }); }
  quit() {
    return this.request<unknown>("POST", "/quit", { body: {} });
  }
  health(force = false, signal?: AbortSignal) {
    return this.request<{ checks: HealthCheck[]; checked_at: string; platform: string }>("GET", `/health${force ? "?force=1" : ""}`,
      { signal, timeout: 60_000 });
  }
  tools(signal?: AbortSignal) {
    return this.request<{ tools: ToolInfo[]; skills: SkillInfo[]; health: Record<string, HealthCheck> }>("GET", "/tools", { signal, timeout: 60_000 });
  }
  settings(signal?: AbortSignal) { return this.request<UiSettings>("GET", "/settings", { signal }); }
  saveSettings(changes: Partial<UiSettings>) { return this.request<UiSettings>("PUT", "/settings", { body: changes }); }
  transcribe(wav: Blob) {
    return this.request<{ text: string }>("POST", "/voice/transcribe", { raw: wav, type: wav.type || "audio/wav", timeout: 70_000 });
  }
  speak(text: string, signal?: AbortSignal, voice?: string) {
    return this.request<ArrayBuffer>("POST", "/voice/speak", { body: voice ? { text, voice } : { text }, binary: true, signal, timeout: 70_000 });
  }
  voiceListen() { return this.request<{ listening: boolean }>("POST", "/voice/listen", { body: {} }); }
  voiceFinish() { return this.request<{ finished: boolean }>("POST", "/voice/finish", { body: {} }); }
  voiceDictating(on: boolean) { return this.request<{ dictating: boolean }>("POST", "/voice/dictating", { body: { on } }); }
  voiceHands(on: boolean) { return this.request<{ hands: boolean }>("POST", "/voice/hands", { body: { on } }); }
  voiceLevel(signal?: AbortSignal) { return this.request<{ level: number; phase: string | null }>("GET", "/voice/level", { signal }); }
  brief(fresh = false, signal?: AbortSignal) {
    return this.request<import("./types").DailyBriefData>("GET", `/brief${fresh ? "?fresh=1" : ""}`, { signal, timeout: 30_000 });
  }
  plan(op = "", extra: Record<string, unknown> = {}) {
    return op ? this.request<import("../plan/types").PlanHere>("POST", "/plan", { body: { ...extra, op }, timeout: 45_000 }) : this.request<import("../plan/types").PlanHere>("GET", "/plan", { timeout: 15_000 });
  }
  notifications(signal?: AbortSignal) {
    return this.request<import("./types").NotificationCentre>("GET", "/notifications", { signal });
  }
  notificationsOp(op: "read" | "clear", ids?: number[]) {
    return this.request<import("./types").NotificationCentre>("POST", "/notifications", { body: ids ? { op, ids } : { op } });
  }
  briefOp(op: import("./types").BriefOp, extra: Partial<import("./types").BriefSettings> = {}) {
    return this.request<import("./types").DailyBriefData | { ok: boolean }>("POST", "/brief", { body: { op, ...extra }, timeout: 30_000 });
  }
  mail(signal?: AbortSignal) { return this.request<MailState>("GET", "/mail", { signal, timeout: 30_000 }); }
  mailWork() { return this.request<{ work: Work | null }>("GET", "/mail/work", { timeout: 9_000 }); }
  mailOp(op: MailOp, extra: Record<string, unknown> = {}) { return this.request<MailState>("POST", "/mail", { body: { ...extra, op }, timeout: 100_000 }); }
  cloud(op: "begin" | "update" | "leave", extra: { line?: string; anyway?: boolean } = {}) { return this.request<MailState>("POST", "/cloud", { body: { ...extra, op }, timeout: 60_000 }); }
  cloudScript() { return this.request<{ script: string }>("POST", "/cloud", { body: { op: "script" } }); }
  remote(op: import("./types").RemoteOp, extra: { id?: string; on?: boolean } = {}) {
    return op === "status" ? this.request<import("./types").RemoteStatus>("GET", "/remote")
      : this.request<import("./types").RemoteStatus>("POST", "/remote", { body: { op, ...extra }, timeout: 40_000 });
  }
  backup(op: BackupOp, extra: { passphrase?: string; on?: boolean } = {}) {
    return op === "status" ? this.request<BackupStatus>("GET", "/backup") : this.request<BackupStatus>("POST", "/backup", { body: { op, ...extra } });
  }

  subscribe(since: number, onEvent: (event: XenioEvent) => void, onStatus: (status: StreamStatus) => void): () => void {
    const stream = new EventStream(this.base + "/events", this.token, onEvent, onStatus);
    stream.start(since);
    return () => stream.stop();
  }
}

/** Server-Sent Events over fetch (so the token stays in a header, never in a URL), with replay and backoff. */
const STREAM_SILENT_MS = 40_000, STREAM_LATE_MS = 17_000; // it says something every 15 s

export class EventStream {
  private controller: AbortController | null = null;
  private stopped = false;
  private lastSeq = 0;
  private readonly seen = new Set<string>();
  private attempt = 0;
  private heard = Date.now();
  private now = false; // the next try comes without a pause
  private timer: ReturnType<typeof setTimeout> | null = null;

  constructor(private readonly url: string, private readonly token: string | null,
    private readonly onEvent: (event: XenioEvent) => void, private readonly onStatus: (status: StreamStatus) => void) {}

  start(since: number): void {
    this.lastSeq = since;
    if (typeof window !== "undefined") { document.addEventListener("visibilitychange", this.awake); window.addEventListener("online", this.awake); }
    void this.connect();
  }

  /** The page is in front of you again, or the internet is back: a line that broke or fell silent meanwhile is picked up now, not at its next turn. */
  readonly awake = (): void => {
    if (this.stopped || (typeof document !== "undefined" && document.visibilityState === "hidden")) return;
    if (this.timer) { clearTimeout(this.timer); this.timer = null; this.attempt = Math.min(this.attempt, 1); void this.connect(); }
    else if (Date.now() - this.heard > STREAM_LATE_MS) { this.now = true; this.controller?.abort(); }
  };

  stop(): void {
    this.stopped = true;
    if (typeof window !== "undefined") { document.removeEventListener("visibilitychange", this.awake); window.removeEventListener("online", this.awake); }
    this.controller?.abort();
    if (this.timer) clearTimeout(this.timer);
    this.onStatus("closed");
  }

  /** Accept each event once and in order; a reset (events lost) is always passed on. */
  accept(event: XenioEvent): boolean {
    if (event.type === "stream.reset") {
      this.lastSeq = event.seq;
      return true;
    }
    if (this.seen.has(event.id) || event.seq <= this.lastSeq) return false;
    this.seen.add(event.id);
    if (this.seen.size > 1000) this.seen.delete(this.seen.values().next().value as string);
    this.lastSeq = event.seq;
    return true;
  }

  private async connect(): Promise<void> {
    if (this.stopped) return;
    this.onStatus(this.attempt === 0 ? "connecting" : "retrying");
    this.controller = new AbortController();
    this.heard = Date.now();
    let stall: ReturnType<typeof setInterval> | undefined;
    try {
      const response = await fetch(`${this.url}?since=${this.lastSeq}`, {
        headers: { ...(this.token === null ? {} : { Authorization: `Bearer ${this.token}` }), Accept: "text/event-stream" },
        credentials: this.token === null ? "same-origin" : "omit", cache: "no-store", signal: this.controller.signal,
      });
      if (response.status === 401) {
        this.onStatus("unauthorized");
        return;
      }
      if (!response.ok || !response.body) throw new Error(`stream answered ${response.status}`);
      this.attempt = 0;
      this.onStatus("open");
      const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
      let buffer = "";
      // the server says something at least every 15 s. A connection that went silent (after the Mac slept, say) would leave the orb on its last
      // state for good and never reports an error by itself: it is dropped and picked up again, replaying what was missed
      this.heard = Date.now();
      stall = setInterval(() => { if (Date.now() - this.heard > STREAM_SILENT_MS) this.controller?.abort(); }, 5_000);
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        this.heard = Date.now();
        buffer += value;
        let cut: number;
        while ((cut = buffer.indexOf("\n\n")) >= 0) {
          const block = buffer.slice(0, cut);
          buffer = buffer.slice(cut + 2);
          const data = block.split("\n").filter((l) => l.startsWith("data: ")).map((l) => l.slice(6)).join("\n");
          if (!data) continue;
          try {
            const event = JSON.parse(data) as XenioEvent;
            if (this.accept(event)) this.onEvent(event);
          } catch {
            /* a malformed block is skipped, never rendered */
          }
        }
      }
      throw new Error("stream ended");
    } catch {
      if (this.stopped) return;
      this.attempt += 1;
      this.onStatus("retrying");
      const wait = this.now ? 0 : Math.min(10_000, 500 * 2 ** Math.min(this.attempt, 5));
      this.now = false;
      this.timer = setTimeout(() => { this.timer = null; void this.connect(); }, wait);
    } finally {
      clearInterval(stall);
    }
  }
}
