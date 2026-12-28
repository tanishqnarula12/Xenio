// DEMO DATA ONLY. Used when the interface is built or served with VITE_XENIO_DEMO=1, for working on the UI without a
// running XENIO. Every snapshot says demo: true and the interface shows a permanent "Demo data" banner; nothing here
// is ever mixed with a real XENIO's data (the real client is chosen at start-up, never both).

import type { StreamStatus, XenioApi } from "./client";
import type { Agent, Approval, AssistantSnapshot, Message, RunDetail, RunSummary, Snapshot, BackupOp, BackupStatus, XenioEvent } from "./types";

const now = () => new Date().toISOString().slice(0, 19);
const ago = (minutes: number) => new Date(Date.now() - minutes * 60_000).toISOString().slice(0, 19);

const DEMO_RUN: RunDetail = {
  id: "demo-run-1", request: "Add a due date to tasks in the task tracker", mode: "change", status: "running",
  project: "task-tracker", created: ago(6), updated: ago(1), plan_summary: "Backend stores the date; the web page shows it; tests cover both.",
  risks: ["The API changes shape: the web page must be updated in the same run."],
  tasks: [
    { id: "backend", title: "Store and return a due date", role: "backend", description: "", depends_on: [], allowed_paths: ["src/store.py", "src/api.py"], status: "succeeded", attempts: 1, failure: "" },
    { id: "frontend", title: "Show the due date in the list", role: "frontend", description: "", depends_on: ["backend"], allowed_paths: ["web/app.js"], status: "running", attempts: 1, failure: "" },
    { id: "tests", title: "Tests for due dates", role: "tester", description: "", depends_on: ["backend"], allowed_paths: ["tests/test_due.py"], status: "running", attempts: 1, failure: "" },
    { id: "review", title: "Review the change", role: "reviewer", description: "", depends_on: ["frontend", "tests"], allowed_paths: [], status: "pending", attempts: 0, failure: "" },
  ],
  events: [
    { time: ago(6), kind: "planned", text: "Planned 4 tasks for 4 roles." },
    { time: ago(4), kind: "task_done", text: "backend: Store and return a due date - done, 2 files changed." },
    { time: ago(2), kind: "task_started", text: "frontend and tests started in parallel." },
  ],
  baseline_tests: [], final_tests: [], scope_violations: [], test_tampering: [], security_findings: [], reviews: {},
  turns: [{ role: "planner", model: "demo-model", seconds: 12 }, { role: "backend", model: "demo-model", seconds: 41 }],
  answer: "", outcome: "", verified: false, diff_stat: "", approvals_needed: [], report_path: "",
  running: [{ task: "frontend", role: "frontend", model: "demo-model" }, { task: "tests", role: "tester", model: "demo-model" }],
  live: true,
};

const summary = (run: RunDetail): RunSummary => ({
  id: run.id, request: run.request, mode: run.mode, status: run.status, project: run.project, created: run.created,
  updated: run.updated, verified: run.verified, outcome: run.outcome, live: run.live, running: run.running,
  tasks: run.tasks.reduce<Record<string, number>>((acc, t) => ({ ...acc, [t.status]: (acc[t.status] ?? 0) + 1 }), {}),
});

const ROLES: [string, string][] = [["planner", "Planner"], ["frontend", "Frontend engineer"], ["backend", "Backend engineer"],
  ["database", "Database engineer"], ["tester", "Tester"], ["security", "Security reviewer"], ["reviewer", "Code reviewer"],
  ["docs", "Documentation writer"]];

const DEMO_MODELS: import("./types").ModelCatalog = {
  current: "openrouter:nvidia/nemotron-3.5-super-vl:free", in_use: "openrouter:nvidia/nemotron-3.5-super-vl:free", listed_at: null,
  measured: [
    { id: "openrouter:nvidia/nemotron-3.5-super-vl:free", label: "Nemotron 3.5 Super (free)", provider: "OpenRouter", seconds: 2.5, free: true, expires: true, note: "", effort: "medium", thinks: "graded" },
    { id: "custom:nabh:deepseek-v4-1-flash", label: "DeepSeek V4.1 Flash", provider: "Nabh", seconds: 4.7, free: false, expires: false, note: "", effort: "medium", thinks: "switch" },
    { id: "custom:nabh:glm-5-2", label: "GLM 5.2", provider: "Nabh", seconds: 5.5, free: false, expires: false, note: "", effort: "medium", thinks: "own" },
    { id: "custom:nabh:gpt-oss-20b", label: "GPT-OSS 20B", provider: "Nabh", seconds: 5.6, free: false, expires: false, note: "", effort: "medium", thinks: "graded" },
  ],
  more: [{ id: "openrouter:google/gemma-4-26b-a4b-it:free", label: "Gemma 4 26B", provider: "OpenRouter", seconds: null, free: true, expires: true, note: "", effort: "medium", thinks: "graded" }],
};

export class DemoApi implements XenioApi {
  readonly demo = true;
  private seq = 1;
  private listeners = new Set<(e: XenioEvent) => void>();
  private conversation: Message[] = [];
  private state: AssistantSnapshot = { state: "IDLE", connection: "connected", paused: false, approvals: 0, turn: null,
    tool: null, error: null, background: { state: "ORCHESTRATING", runs: 1, agents: 2 } };
  private pending: Approval[] = [];
  private history: Approval[] = [];

  private emit(type: string, data: Record<string, unknown>) {
    const event: XenioEvent = { v: 1, seq: ++this.seq, id: `demo-${this.seq}`, type, at: now(), data };
    this.listeners.forEach((l) => l(event));
  }

  private setState(patch: Partial<AssistantSnapshot>) {
    this.state = { ...this.state, ...patch };
    this.emit("assistant.state", { ...this.state });
  }

  async snapshot(): Promise<Snapshot> {
    return { api: 1, name: "Xenio", assistant: { ...this.state }, conversation: [...this.conversation], approvals: [...this.pending],
      seq: this.seq, hermes: { name: "hermes-agent (demo)", version: "demo" }, voice: { stt: false, tts: false },
      platform: "demo", demo: true };
  }

  async chat(text: string, via: "text" | "voice", _quiet = false) {
    const turn = `t${this.seq}`;
    const user: Message = { id: `${turn}-u`, turn, role: "user", text, via, at: now() };
    this.conversation.push(user);
    this.emit("chat.user", { ...user });
    this.setState({ state: "PROCESSING", turn });
    setTimeout(() => this.setState({ state: "SEARCHING", tool: "web_search" }), 500);
    setTimeout(() => this.setState({ state: "THINKING", tool: null }), 1400);
    const reply = "This is demo data. Start XENIO with python -m app.main --ui to talk to the real assistant.";
    setTimeout(() => this.emit("chat.chunk", { turn, text: reply }), 1800);
    setTimeout(() => {
      const message: Message = { id: `${turn}-a`, turn, role: "assistant", text: reply, ok: true, actions: [], sources: [], at: now() };
      this.conversation.push(message);
      this.emit("chat.done", { ...message });
      this.setState({ state: "COMPLETED", turn: null });
      setTimeout(() => this.setState({ state: "IDLE" }), 2500);
    }, 2200);
    return { turn };
  }

  async cancel() { return { cancelled: false }; }
  async newConversation() { this.conversation = []; this.emit("chat.reset", {}); return { ok: true }; }
  async setPaused(paused: boolean) { this.setState({ paused, state: paused ? "PAUSED" : "IDLE" }); return this.state; }
  async dismissError() { this.setState({ error: null, state: "IDLE" }); return this.state; }
  async approvals() { return { pending: [...this.pending], history: [...this.history] }; }

  async decide(id: string, decision: "approve" | "approve_task" | "deny") {
    const found = this.pending.find((a) => a.id === id);
    if (!found) throw new Error("this approval is no longer open");
    this.pending = this.pending.filter((a) => a.id !== id);
    const settled: Approval = { ...found, status: decision === "approve" ? "approved" : "denied", decided_at: now() };
    this.history.unshift(settled);
    this.emit("approval.settled", { ...settled });
    this.setState({ approvals: this.pending.length, state: "IDLE" });
    return { id, decision };
  }

  /** Demo only: put a sample question in Approvals so the flow can be tried without a real action. */
  requestSampleApproval() {
    const approval: Approval = { id: `demo${Date.now().toString(16)}`, action: "terminal.install",
      description: "run: pip install requests (demo)", risk: "CONFIRM_REQUIRED", strict: false, source: "demo",
      requested_at: now(), expires_at: new Date(Date.now() + 120_000).toISOString().slice(0, 19), status: "pending" };
    this.pending.push(approval);
    this.emit("approval.requested", { ...approval });
    this.setState({ approvals: this.pending.length, state: "WAITING_APPROVAL" });
  }

  async foundry() { return { available: false, reason: "The team only runs in the real XENIO, not in this demo.", workflows: [], agents: [], skills: [] }; }
  async phantomAnswer(): Promise<{ ok: boolean; go: boolean }> { throw new Error("Phantom Mode only runs in the real XENIO."); }
  async phantomStop(): Promise<{ stopped: boolean }> { return { stopped: false }; }
  async phantomChoose(): Promise<{ ok: boolean }> { throw new Error("Phantom Mode only runs in the real XENIO."); }
  async auraDemo(): Promise<{ ok: boolean; seconds: number }> { throw new Error("The glow is drawn by the real XENIO's orb."); }
  async meetingCapture(): Promise<import("./types").MeetingCapture> { throw new Error("Meetings are captured only by the real XENIO on your Mac."); }
  async meetingTranscript(): Promise<{ meeting: null; lines: [] }> { return { meeting: null, lines: [] }; }
  async meetingList(): Promise<{ meetings: []; live: string }> { return { meetings: [], live: "" }; }
  async meetingTeam(): Promise<{ job: import("./types").MeetingItem }> { throw new Error("XENIO's meeting team works only in the real XENIO on your Mac."); }
  async meetingApprove(): Promise<{ item: import("./types").MeetingItem }> { throw new Error("Nothing to approve in the demo."); }
  async meetingCommand(): Promise<{ kind: string }> { throw new Error("The meeting console works only in the real XENIO on your Mac."); }
  async meetingEdit(): Promise<{ item: import("./types").MeetingItem }> { throw new Error("Nothing to edit in the demo."); }
  async meetingRename(): Promise<{ meeting: { id: string; title: string } }> { throw new Error("Nothing to rename in the demo."); }
  async meetingJob(): Promise<{ job: import("./types").MeetingItem }> { throw new Error("No team jobs in the demo."); }
  async meetingBoard(meeting: string): Promise<import("../pages/Whiteboard").BoardState> {
    return { meeting, items: [], version: 0, history: [], miro: { connected: false, linked: false, url: "", name: "", error: "", sent: 0, failed: 0 } };
  }
  private catalog = DEMO_MODELS;
  async models() { return this.catalog; }
  async chooseModel(model: string) { return (this.catalog = { ...this.catalog, current: model, in_use: model }); }
  async chooseEffort(effort: import("./types").Effort) {
    return (this.catalog = { ...this.catalog, measured: this.catalog.measured.map((m) => (m.id === this.catalog.in_use ? { ...m, effort } : m)) });
  }
  async meetingUpcoming(): Promise<import("./types").Upcoming> { return { connected: false, why: "Only in the real XENIO on your Mac.", events: [] }; }
  async meetingBriefing(): Promise<import("./types").Briefing> { throw new Error("Only in the real XENIO on your Mac."); }
  async meetingParticipation(): Promise<import("./types").ParticipationState> { throw new Error("Only in the real XENIO on your Mac."); }
  async meetingParticipationSet(): Promise<import("./types").ParticipationState> { throw new Error("Only in the real XENIO on your Mac."); }
  async meetingNudge(): Promise<{ item: import("./types").MeetingItem }> { throw new Error("Only in the real XENIO on your Mac."); }
  async meetingBoardOp(): Promise<{ item: unknown }> { throw new Error("The whiteboard works only in the real XENIO on your Mac."); }
  async meetingBoardRestore(): Promise<{ changed: number }> { throw new Error("The whiteboard works only in the real XENIO on your Mac."); }
  async meetingBoardMiro(): Promise<import("../pages/Whiteboard").BoardState> { throw new Error("Linking Miro works only in the real XENIO on your Mac."); }
  async meetingEvents(meeting: string): Promise<{ meeting: string; events: [] }> { return { meeting, events: [] }; }
  async foundryState(): Promise<import("./types").FoundryState> { throw new Error("The team only runs in the real XENIO."); }
  async foundryDo(): Promise<Record<string, unknown>> { throw new Error("The team only runs in the real XENIO."); }
  async foundryPicture(): Promise<ArrayBuffer> { throw new Error("The team only runs in the real XENIO."); }
  async foundryFile(): Promise<ArrayBuffer> { throw new Error("The team only runs in the real XENIO."); }
  async runs() { return { available: true, runs: [summary(DEMO_RUN)] }; }
  async run(id: string) {
    if (id !== DEMO_RUN.id) throw new Error("no such run");
    return DEMO_RUN;
  }
  async runReport() { return { run: DEMO_RUN.id, status: DEMO_RUN.status, report: "# Demo report\n\nNo real run took place." }; }
  async runAction() { return { note: "demo: nothing was done" }; }

  async agents() {
    const agents: Agent[] = ROLES.map(([id, name]) => {
      const running = DEMO_RUN.running.find((r) => r.role === id);
      const task = DEMO_RUN.tasks.find((t) => t.role === id && running);
      return { id, name, description: `${name} (demo)`, capabilities: [], tools: [], model: "demo-model",
        state: running ? "working" : "idle", blocked: [],
        current: task ? [{ run: DEMO_RUN.id, task: task.id, title: task.title, status: task.status, failure: null }] : [] };
    });
    return { available: true, agents };
  }

  async tasks() {
    return { tasks: [
      { id: 1, title: "Renew passport", status: "pending" as const, priority: "high" as const, due: "2026-11-02", source: "user", created: ago(900), updated: ago(900) },
      { id: 2, title: "Send the deck to Riya", status: "done" as const, priority: "normal" as const, source: "user", created: ago(2000), updated: ago(60) },
    ], counts: { open: 1, done: 1 } };
  }
  async createTask(task: { title: string }) {
    return { id: Date.now(), title: task.title, status: "pending" as const, priority: "normal" as const, source: "user", created: now(), updated: now() };
  }
  async updateTask(id: number, action: "complete" | "reopen") {
    return { id, title: "Demo task", status: action === "complete" ? "done" as const : "pending" as const, priority: "normal" as const, source: "user", created: now(), updated: now() };
  }
  async deleteTask(id: number) { return { id, title: "Demo task", status: "pending" as const, priority: "normal" as const, source: "user", created: now(), updated: now() }; }
  async projects() { return { projects: [{ name: "task-tracker", description: "Demo project", status: "active" }], current: "task-tracker" }; }
  async schedules() {
    return { available: true, ticking: true, timezone: "IST", jobs: [{ id: "demo-job", name: "Morning inbox check", schedule: "every day at 08:00",
      enabled: true, next_run: ago(-600), last_run: ago(840), last_status: "ok", last_error: null, task: "Tell me if anything urgent arrived overnight",
      runs: [{ at: ago(840), result: "silent", message: "" }] }] };
  }
  async memory() { return { available: true, editable: false, entries: [{ id: "demo-m1", store: "user" as const, text: "Prefers short answers. (demo)" }] }; }
  async changeMemory(): Promise<{ ok: boolean; store: string; action: string }> { throw new Error("memory cannot be changed in demo mode"); }
  async chats() {
    const days = (n: number) => new Date(Date.now() - n * 86_400_000).toISOString();
    const made: [string, number][] = [["Plan for the week", 0], ["How rockets steer", 0], ["Binary search, step by step", 1], ["Packing list for the mountains", 1], ["A better project readme", 1], ["Three dinners under 30 minutes", 3],
      ["What is a hash map?", 4], ["Notes from the design talk", 5], ["Running plan, eight weeks", 6], ["Questions for the first interview round", 12], ["Birthday ideas", 15], ["Why the sky is blue", 18]];
    const did: [string, number, "reflex" | "phantom" | "evening"][] = [["Open the trailer in full screen", 0, "reflex"], ["Fill in the library form", 0, "phantom"], ["Two windows side by side", 1, "reflex"], ["Reply to Sam about Friday", 3, "phantom"], ["Next video, and like it", 4, "reflex"],
      ...[0, 1, 2, 3, 4].map((n): [string, number, "evening"] => [`Evening call, ${new Date(Date.now() - n * 86_400_000).toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" })}`, n, "evening"])];
    const all = [...made.map(([title, ago]) => [title, ago, "chat"] as const), ...did].sort((a, b) => a[1] - b[1]);
    return { chats: all.map(([title, ago, kind], i) => ({ id: `demo-${i}`, title, kind, created: days(ago), updated: days(ago), messages: 4, imported: false })), current: null };
  }
  async changeChat(): Promise<never> { throw new Error("chats are not kept in demo mode"); }
  async renameChat(): Promise<never> { throw new Error("chats are not kept in demo mode"); }
  async deleteAllChats() { return { ok: true, removed: 0 }; }
  async editMessage(): Promise<never> { throw new Error("editing is not available in demo mode"); }
  async regenerate(): Promise<never> { throw new Error("a new answer is not available in demo mode"); }
  async branch(): Promise<never> { throw new Error("branching is not available in demo mode"); }
  async chatAll(id: string) { return { id, title: "Demo chat", messages: this.conversation }; }
  async saveShare(): Promise<never> { throw new Error("saving is not available in demo mode"); }
  async openShare(): Promise<never> { throw new Error("not available in demo mode"); }
  async image(): Promise<never> { throw new Error("pictures are not available in demo mode"); }
  async imageFile(): Promise<never> { throw new Error("pictures are not available in demo mode"); }
  async webImages(query: string) { return { query, images: [] }; }  // no web in demo mode: no picture rather than a fake one
  async webImageFile(): Promise<never> { throw new Error("pictures are not available in demo mode"); }
  async changeImage(): Promise<never> { throw new Error("pictures are not available in demo mode"); }
  async upload(): Promise<never> { throw new Error("files cannot be added in demo mode"); }
  async learning() { return { topics: [], modes: { teach: "Teach me" }, default_mode: "teach", writer: false, style: "", due: [] }; }
  async learningTopic(): Promise<never> { throw new Error("lessons are not available in demo mode"); }
  async lesson(): Promise<never> { throw new Error("lessons are not available in demo mode"); }
  async dsa(): Promise<never> { throw new Error("the DSA coach is not available in demo mode"); }
  async dsaReport(): Promise<never> { throw new Error("the DSA coach is not available in demo mode"); }
  async dsaPace(): Promise<never> { throw new Error("the DSA coach is not available in demo mode"); }
  async dsaDay(): Promise<never> { throw new Error("the DSA coach is not available in demo mode"); }
  async dsaProblems(): Promise<never> { throw new Error("the DSA coach is not available in demo mode"); }
  async dsaProfile(): Promise<never> { throw new Error("the DSA coach is not available in demo mode"); }
  async dsaProblem(): Promise<never> { throw new Error("the DSA coach is not available in demo mode"); }
  async changeLearning(): Promise<never> { throw new Error("lessons are not available in demo mode"); }
  async profile() { return { available: false, reason: "The profile is not available in demo mode.", categories: {}, suggestions: [], entries: [], last_form: null }; }
  async changeProfile(): Promise<{ ok: boolean }> { throw new Error("the profile cannot be changed in demo mode"); }
  async context() {
    return { focus: { kind: "run" as const, name: DEMO_RUN.id, why: "demo" }, ambiguous: false, candidates: [], project: null,
      work: [], tasks: [], fix_next: [], problems: [], not_included: [], ms: 0 };
  }
  async audit() { return { calls: [] }; }
  async desktopStats() {
    return { stages: {}, perception_levels: {}, looks: 0, answered_without_a_model: 0, vision_answers_reused: 0,
      actions: { total: 0, failed: 0, verified: 0, unverified: 0, not_as_expected: 0, recovered: 0, cancelled: 0 } };
  }
  async setSkill(): Promise<{ name: string; enabled: boolean }> { throw new Error("skills cannot be changed in demo mode"); }
  async runDiff(): Promise<{ run: string; files: { status: string; path: string }[]; diff: string }> { throw new Error("no diff in demo mode"); }
  async startRun(): Promise<{ status: string }> { throw new Error("the engineering team is not available in demo mode"); }
  async summonOrb(): Promise<{ ok: boolean }> { throw new Error("the floating orb is not available in demo mode"); }
  async activity() {
    return { events: [{ v: 1, seq: 1, id: "demo-a1", type: "engineering.milestone", at: ago(4), data: { title: "Engineering", message: "backend finished (demo)" } }] };
  }
  async health() {
    return { checked_at: now(), platform: "demo", checks: [{ name: "Hermes", status: "OK" as const, detail: "demo" }, { name: "TTS", status: "WARN" as const, detail: "not configured (demo)" }] };
  }
  async tools() { return { tools: [{ group: "Files", name: "xenio_list_directory", description: "List a folder (demo)", level: "READ", provider: "XENIO" as const }], skills: [], health: {} }; }
  async settings() { return { motion: "system" as const, speak_replies: false, orb_detail: "auto" as const, notifications: true, transcript_lines: 50 }; }
  async saveSettings(changes: Record<string, unknown>) { return { ...(await this.settings()), ...changes }; }
  async transcribe(): Promise<{ text: string }> { throw new Error("speech recognition is not available in demo mode"); }
  async speak(): Promise<ArrayBuffer> { throw new Error("speech output is not available in demo mode"); }
  async endGrant() { return { grant: null }; }
  async createReminder(): Promise<{ id: string; text: string; when: string }> { throw new Error("reminders are not available in demo mode"); }
  async deleteReminder(): Promise<{ id: string; text: string }> { throw new Error("reminders are not available in demo mode"); }
  async location() { return { location: null }; }
  async saveLocation(): Promise<{ location: null }> { throw new Error("location is not available in demo mode"); }
  async overlayStatus() { return { ok: true }; }
  async overlayMetric() { return { ok: true }; }
  async voiceListen(): Promise<{ listening: boolean }> { throw new Error("the microphone is not available in demo mode"); }
  async voiceDictating() { return { dictating: false }; }
  async voiceFinish() { return { finished: false }; }
  async voiceHands(_on: boolean): Promise<{ hands: boolean }> { throw new Error("hands mode needs XENIO running on your Mac"); }
  async voiceLevel() { return { level: 0, phase: null }; }
  async brief(): Promise<import("./types").DailyBriefData> {
    throw new Error("the daily brief reads your real calendar, mail and coach: not available in demo mode");
  }
  async plan(): Promise<import("../plan/types").PlanHere> { return { on: false }; }
  async notifications(): Promise<import("./types").NotificationCentre> {
    return { items: this.demoNotes, unread: this.demoNotes.filter((n) => !n.read).length, available: true };
  }
  async notificationsOp(op: "read" | "clear", ids?: number[]): Promise<import("./types").NotificationCentre> {
    if (op === "clear") this.demoNotes = [];
    else this.demoNotes = this.demoNotes.map((n) => (!ids || ids.includes(n.id) ? { ...n, read: true } : n));
    return this.notifications();
  }
  private demoNotes: import("./types").NotificationItem[] = [
    { id: 3, title: "Reminder", message: "Stand-up with the team in 10 minutes.", priority: "normal", source: "reminder", created: new Date(Date.now() - 10 * 60_000).toISOString(), action_required: false, read: false },
    { id: 2, title: "Engineering", message: "The login fix is done and verified: 14 tests passed.", priority: "high", source: "engineering", created: new Date(Date.now() - 48 * 60_000).toISOString(), action_required: false, read: false },
    { id: 1, title: "DSA", message: "Today's problem is ready: Two Sum.", priority: "normal", source: "reminder", created: new Date(Date.now() - 180 * 60_000).toISOString(), action_required: false, read: true },
  ];
  async briefOp(): Promise<{ ok: boolean }> {
    throw new Error("the daily brief is not available in demo mode");
  }
  async mail(): Promise<import("../mail/types").MailState> { throw new Error("mail needs XENIO running on your Mac: not available in demo mode"); }
  async mailWork() { return { work: null }; }
  async mailOp() { return this.mail(); }
  async cloud() { return this.mail(); }
  async cloudScript(): Promise<{ script: string }> { throw new Error("not available in demo mode"); }
  async remote(op: import("./types").RemoteOp): Promise<import("./types").RemoteStatus> {
    if (op !== "status") throw new Error("phone access is not available in demo mode");
    return { on: false, awake: false, screen: false, state: "off", link: null, address: null, why: null, adding: 0, asking: [], devices: [] };
  }
  async backup(op: BackupOp): Promise<BackupStatus> {
    if (op !== "status") throw new Error("backups are not available in demo mode");
    return { drive: false, account: "", drive_problem: "Google is not connected", passphrase: false, daily: true, running: false, connecting: false,
      last_ok: "", last_name: "", last_size: 0, last_error: "", last_try: "", keep: 14, backups: [] };
  }

  subscribe(_since: number, onEvent: (event: XenioEvent) => void, onStatus: (status: StreamStatus) => void) {
    this.listeners.add(onEvent);
    onStatus("open");
    return () => { this.listeners.delete(onEvent); onStatus("closed"); };
  }
}
