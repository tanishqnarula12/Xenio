// Domain models: exactly what XENIO's /api/v1 returns (app/ui/controller.py). Nothing here is invented by the page.
import type { Agreed, DayCount, Matter, Need, NeedKind } from "../mail/types";

export const ORB_STATES = [
  "DISCONNECTED", "CONNECTING", "INITIALIZING", "IDLE", "LISTENING", "PROCESSING", "THINKING", "SEARCHING",
  "PLANNING", "ORCHESTRATING", "EXECUTING", "SPEAKING", "WAITING_APPROVAL", "PAUSED", "COMPLETED", "ERROR",
] as const;
export type OrbState = (typeof ORB_STATES)[number];

/** A picture from Wikimedia Commons, found for an answer's ```images block (app/ui/webimages.py). */
export interface WebImage { id: string; title: string; source: string; license: string; author: string; width: number; height: number; site?: string }

export interface BackgroundWork {
  state: OrbState | null;
  runs: number;
  agents: number;
}

export interface AssistantSnapshot {
  state: OrbState;
  connection: "connecting" | "initializing" | "connected" | "disconnected";
  paused: boolean;
  approvals: number;
  turn: string | null;
  tool: string | null;
  error: string | null;
  background: BackgroundWork;
  /** XENIO's talk engine (the Mac's microphone and speaker): what it is doing right now */
  voice?: "listening" | "transcribing" | "speaking" | null;
  /** when that began (epoch ms): the floating orb measures how fast it appeared */
  voice_since?: number | null;
  /** what XENIO's hands are really doing inside the running desktop tool */
  action?: HandsAction | null;
  /** Phantom Mode: its 30-second offer, or the session running */
  phantom?: PhantomState | null;
  /** a meeting being captured on this Mac (app/meetings/capture.py) */
  meeting?: MeetingCapture | null;
  /** hands mode (the chat's hands button): always listening, XENIO acts on the screen, short text replies */
  hands?: boolean;
  /** the song playing on this Mac now, in Spotify or Music */
  playing?: { app: string; title: string; artist: string } | null;
  /** in hands mode: the words heard so far of what the user is saying */
  heard?: string | null;
  /** why this answer takes long, when it is the internet connection */
  net?: string;
}

export interface MeetingLine {
  id: string; seq: number; source: "meeting" | "mic" | string; speaker: string; start_ms: number; end_ms: number;
  text: string; final: boolean | number; language?: string;
}

export interface MeetingItem {
  id: string; kind: "topic" | "note" | "decision" | "action" | "question" | "job" | "approval" | "console" | "nudge"; status: string; evidence: string[]; version: number;
  /** "user" when you wrote or changed it: XENIO never writes over it */
  edited_by?: string; created?: number; updated?: number;
  /** a console exchange: what you typed, and XENIO's private answer */
  command?: string; reply?: string; did?: string; via?: string;
  /** something XENIO raised in Proactive mode */
  type?: string; about?: string;
  title?: string; text?: string; task?: string; section?: string; owner?: string | null; deadline?: string | null;
  priority?: string | null; confidence?: number;
  /** a team job (app/meetings/team.py): what you asked, who did it, how far it is, what it made */
  ask?: string; specialist?: string; step?: string; error?: string; seconds?: number; after?: string; result?: TeamResult;
  /** a proposal that waits for your yes */
  action?: string; start?: string; end?: string; what?: string; outcome?: { link?: string; start?: string; end?: string };
}

export interface TeamRow { text?: string; task?: string; heading?: string; body?: string; status?: string; owner?: string | null;
  deadline?: string | null; evidence?: string[]; sources?: number[] }

export interface TeamResult {
  kind: "research" | "document" | "tasks" | "follow_up" | "minutes"; title: string; dropped: number; summary?: string;
  points?: TeamRow[]; sources?: { n: number; url: string; title: string }[]; unanswered?: string[];
  sections?: TeamRow[]; tasks?: TeamRow[]; decisions?: TeamRow[]; actions?: TeamRow[]; open_questions?: TeamRow[]; next_steps?: TeamRow[];
  to?: string | null; subject?: string; body?: string; draft?: boolean;
}

export interface MeetingSummary {
  id: string; title: string; source: string; app: string; state: string; started: number; ended: number | null;
  lines: number; decisions: number; actions: number; notes: number; open_questions: number; first_line: string | null;
}

export interface Participation {
  mode: "silent" | "proactive"; level: "low" | "medium" | "high"; notify: "off" | "important" | "all"; private_voice: boolean;
  public_voice: boolean; wake: "voice" | "typed"; quiet_until: number; kinds: Record<string, boolean>; watch: string[]; agenda: string[];
}
export interface ParticipationState { meeting: string; settings: Participation; supported: { public_voice: boolean; public_voice_why: string; private_voice: boolean } }

export interface UpcomingEvent { id: string; title: string; start: string; end: string; meet: string; organizer: string; people: number; briefed: boolean }
export interface Upcoming { connected: boolean; why: string; events: UpcomingEvent[] }
export interface BriefRow { id?: string; text?: string; task?: string; owner?: string | null; deadline?: string | null; meeting_title?: string;
  minutes?: number | null; sources?: string[]; title?: string; url?: string; kind?: string }
export interface Briefing {
  event: { id: string; title: string; start: string; end: string; meet: string; link: string; organizer: string };
  participants: { name: string; email: string; response: string; organizer: boolean; you: boolean }[]; participants_note: string;
  description: string; earlier: { id: string; title: string; when: number; why: string }[]; previous_summary: string[];
  decided: BriefRow[]; pending: BriefRow[]; open_questions: BriefRow[]; documents: BriefRow[];
  projects: { name: string; status: string; focus: string | null; shared: string[] }[];
  purpose: string | null; agenda: BriefRow[]; questions: BriefRow[]; model: string | null; dropped: number; made_at: number;
}

export interface ModelOption { id: string; label: string; provider: string; seconds: number | null; free: boolean; expires: boolean; note: string;
  /** how hard it thinks now, and how it takes an effort: longer with each level, on or off, as long as it likes, never */
  effort: Effort; thinks: "graded" | "switch" | "own" | "none" }
export type Effort = "low" | "medium" | "high" | "extra" | "ultra";
export interface ModelCatalog { current: string; in_use: string; measured: ModelOption[]; more: ModelOption[]; listed_at: number | null }

export interface MeetingEvent { seq: number; id: string; type: string; at: number; body: Record<string, unknown> }

export interface MeetingSource { chunks: number; seconds: number; level: number; gaps: number; dropped: number; fresh: boolean }

export interface MeetingCapture {
  session: string; state: "idle" | "starting" | "capturing" | "paused" | "reconnecting" | "stopped" | "error";
  app: string; error: string; seconds: number; started: number | null;
  sources: { meeting: MeetingSource; mic: MeetingSource } & Record<string, MeetingSource>;
}

export interface PhantomOffer {
  id: string; kind: "chat" | "task"; who: string; where: string; goal: string; style: string;
  minutes: number; max_messages: number; expires_at: number; seconds: number;
}

export interface PhantomSession {
  id: string; kind: "chat" | "task"; who: string; where: string; goal: string;
  status: "starting" | "watching" | "reading" | "replying" | "waiting_for_you" | "flagged" | "ended";
  say: string; sent: number; max_messages: number; log: { dir: "in" | "out"; text: string }[];
  question: string; flag: { kind: string; why: string; message: string } | null; summary: string; ended: string; left_s: number;
  caught?: boolean; together?: boolean;
}

export interface PhantomState { name: string; offer: PhantomOffer | null; session: PhantomSession | null }

export interface HandsAction {
  state: "looking" | "acting" | "recovering" | "verifying" | "done" | "failed" | string;
  action?: string | null;
  step?: number | null;
  total?: number | null;
  verified?: boolean | null;
  /** the step in a few plain words, from XENIO itself ("Pressing “Send”", "Typing in “Email”") */
  say?: string | null;
}

/** What seeing and acting on the desktop really cost (app/desktop/metrics.py): empty until something was measured */
export interface DesktopStats {
  stages: Record<string, { n: number; median_ms: number; p90_ms: number; max_ms: number }>;
  perception_levels: Record<string, number>;
  looks: number;
  answered_without_a_model: number;
  vision_answers_reused: number;
  actions: { total: number; failed: number; verified: number; unverified: number; not_as_expected: number; recovered: number; cancelled: number };
}

export interface VoiceInfo {
  stt: boolean;
  tts: boolean;
  /** XENIO's own talk engine runs ("Hey XENIO", the Mac's microphone and speaker); otherwise the page records itself */
  engine?: boolean;
  wake?: boolean;
  wake_phrase?: string;
  problem?: string | null;
  /** those that you can choose from, by the model's own names; empty when the speech service has one only */
  voices?: string[];
  /** the one in .env, until you choose */
  default_voice?: string;
}

export interface ChatSummary { id: string; title: string; created: string; updated: string; messages: number; imported: boolean; pinned?: boolean; kind?: "chat" | "phantom" | "reflex" | "evening"; }

export interface Message {
  id: string;
  turn: string;
  role: "user" | "assistant";
  text: string;
  via?: "text" | "voice";
  /** asked to be answered on screen only (the API's ``quiet``): never spoken */
  quiet?: boolean;
  ok?: boolean;
  cancelled?: boolean;
  error?: string | null;
  actions?: string[];
  sources?: { title: string; url: string }[];
  /** what the reply offers to do next: buttons under the newest one */
  next?: string[];
  /** cards made in this turn: a lesson, a picture */
  attachments?: { kind: "lesson" | "image" | "dsa" | "brief" | "dsa_report" | "dsa_pace"; id: number | string }[];
  /** files the user added to this message */
  files?: { id: string; name: string; size: number; kind: string }[];
  at: string;
}

export interface ToolActivity {
  turn: string;
  id: string;
  title: string;
  status: "pending" | "in_progress" | "completed" | "failed" | string;
  /** it ended without an error, but its result was not confirmed: never shown as done */
  unconfirmed?: boolean;
  detail: string;
}

export interface Approval {
  id: string;
  action: string;
  description: string;
  risk: "READ" | "SAFE_WRITE" | "CONFIRM_REQUIRED" | "HIGH_RISK" | string;
  strict: boolean;
  source: string;
  requested_at: string;
  expires_at: string;
  status: "pending" | "approved" | "approved for the task" | "denied" | "expired";
  decided_at?: string;
  /** everything it writes stays in XENIO's workspace: "allow for this task" is offered (checked again by XENIO) */
  confined?: boolean;
  /** V3: why XENIO asks, what it reaches, who asked, what a yes allows and for how long (written by XENIO) */
  why?: string;
  targets?: string[];
  requested_by?: string;
  scope?: string;
}

/** The user's "allow for this task": confirmable actions inside XENIO's workspace go ahead until it ends. */
/** XENIO Orb, the native floating orb and summon shortcut (macOS) */
export interface OverlayInfo {
  supported: boolean;
  running: boolean;
  pid?: number | null;
  problem?: string | null;
  status?: { shortcut?: string; shortcut_status?: string; accessibility?: boolean; screens?: number; location?: string };
  timings?: Record<string, { last: number; median: number; n: number }>;
}

export interface TaskGrant {
  active: boolean;
  until: string;
  seconds_left: number;
  covered: number;
  reason: string;
}

export interface Reminder {
  id: string;
  kind: "reminder";
  text: string;
  schedule: string | null;
  enabled: boolean;
  next_run: string | null;
  last_run: string | null;
  last_status: string | null;
  done: boolean;
}

export interface WorkspaceProject {
  name: string;
  path: string;
  kind: string;
  git: boolean;
  files: number;
  updated: string;
  runs: number;
  last_run: { id: string; status: string; request: string; verified?: boolean; next?: string; left_to_fix?: number } | null;
}

export interface UserLocation {
  label: string | null;
  lat: number | null;
  lon: number | null;
  source: "settings" | "device";
  accuracy_m?: number | null;
  updated: string;
}

export interface Snapshot {
  api: number;
  name: string;
  assistant: AssistantSnapshot;
  conversation: Message[];
  approvals: Approval[];
  seq: number;
  hermes: { name: string | null; version: string | null };
  voice: VoiceInfo;
  grant?: TaskGrant | null;
  overlay?: OverlayInfo;
  platform: string;
  can_quit?: boolean;  // Windows and Linux: there is no Dock or menu bar to quit XENIO from
  demo: boolean;
}

export interface XenioEvent<T = Record<string, unknown>> {
  v: number;
  seq: number;
  id: string;
  type: string;
  at: string;
  data: T;
}

// ---- engineering (V6) ---------------------------------------------------------------------------------------------

export type TaskStatus = "pending" | "ready" | "running" | "blocked" | "succeeded" | "failed" | "cancelled";
export type RunStatus = "planning" | "planned" | "running" | "verifying" | "reviewing" | "done" | "failed" | "cancelled" | string;

export interface RunSummary {
  id: string;
  request: string;
  mode: string;
  status: RunStatus;
  project: string | null;
  created: string;
  updated: string;
  verified: boolean;
  outcome: string;
  tasks: Partial<Record<TaskStatus, number>>;
  running: RunningAgent[];
  live: boolean;
}

export interface RunningAgent {
  task: string;
  role: string;
  model: string;
  title?: string;
  /** when this agent's session started on the task (XENIO's clock) */
  since?: string | null;
}

export interface RunTask {
  id: string;
  title: string;
  role: string;
  description: string;
  depends_on: string[];
  allowed_paths: string[];
  status: TaskStatus;
  attempts: number;
  failure: string;
  result?: { summary?: string; changed_files?: string[]; model?: string; timings?: Record<string, number> };
}

export interface RunEvent {
  time: string;
  kind: string;
  text: string;
}

export interface AgentTurn {
  role?: string;
  task?: string;
  model?: string;
  seconds?: number;
  stop?: string;
  usage?: { totalTokens?: number; inputTokens?: number; outputTokens?: number; cachedReadTokens?: number };
  cost?: string; // "unknown" unless a provider reported one: XENIO never estimates money
  tools?: number;
  failed_tools?: string[];
}

export interface RunDetail {
  id: string;
  request: string;
  mode: string;
  status: RunStatus;
  project: string;
  created: string;
  updated: string;
  plan_summary: string;
  risks: string[];
  tasks: RunTask[];
  events: RunEvent[];
  baseline_tests: TestRun[];
  final_tests: TestRun[];
  scope_violations: string[];
  test_tampering: string[];
  security_findings: { file?: string; line?: number; rule?: string; message?: string; severity?: string }[];
  reviews: Record<string, unknown>;
  turns: AgentTurn[];
  answer: string;
  outcome: string;
  verified: boolean;
  diff_stat: string;
  approvals_needed: string[];
  report_path: string;
  running: RunningAgent[];
  live: boolean;
}

export interface TestRun {
  command: string;
  status: "passed" | "failed" | "no_tests" | "blocked" | "timeout" | "error" | "not_run" | string;
  passed: number;
  failed: number;
  errors: number;
  skipped: number;
  seconds: number;
  sandboxed: boolean;
  detail: string;
  failures?: string[];
}

export interface Agent {
  id: string;
  name: string;
  description: string;
  capabilities: string[];
  tools: string[];
  model: string;
  state: "idle" | "working" | "blocked" | "disabled";
  current: AgentWork[];
  blocked: AgentWork[];
}

export interface AgentWork {
  run: string;
  task: string;
  title: string;
  status: TaskStatus;
  failure: string | null;
  since?: string | null;
  model?: string;
  run_request?: string;
  /** the run's most recent milestone (real event text) */
  latest?: { text: string; at: string } | null;
}

export interface RunReview {
  summary?: string;
  findings?: { severity?: string; file?: string; line?: number; issue?: string; evidence?: string; fix?: string }[];
  acceptance?: { criterion?: string; met?: boolean; why?: string }[];
}

export interface RunDiff {
  run: string;
  files: { status: string; path: string }[];
  diff: string;
}

// ---- personal ---------------------------------------------------------------------------------------------------------

// empty fields are left out by XENIO (Task.to_dict)
export interface PersonalTask {
  id: number;
  title: string;
  description?: string;
  status: "pending" | "in_progress" | "done" | "cancelled";
  priority: "low" | "normal" | "high";
  due?: string;
  project?: string;
  source: string;
  created: string;
  updated: string;
  overdue?: boolean;
}

export interface Project {
  name: string;
  description?: string | null;
  repository?: string | null;
  path?: string | null;
  status?: string | null;
  focus?: string | null;
  updated?: string | null;
}

export interface ScheduledJob {
  id: string;
  name: string;
  schedule: string | null;
  enabled: boolean;
  next_run: string | null;
  last_run: string | null;
  last_status: string | null;
  last_error: string | null;
  task: string;
  runs: { at: string; result: "message" | "silent" | "failed" | string; message: string }[];
}

export interface ImageJob { cropped_from?: string | null; note?: string | null;
  id: string; state: "preparing" | "sending" | "generating" | "receiving" | "complete" | "failed" | "cancelled"; prompt: string; size: string; kind?: string; parent?: string; seed?: number; model?: string;
  error?: { kind: string; message: string; retry_after?: number | null } | null; created?: number; updated?: number; ms?: number; refined?: boolean; has_image?: boolean; saved?: string;
}
export interface UploadedFile { id: string; name: string; size: number; kind: string; mime: string }

export interface LessonDiagram {
  kind: string; title?: string; caption?: string; alt?: string; mermaid?: string; notes?: Record<string, string>;
  events?: { when: string; what: string }[]; columns?: string[]; rows?: string[][];
}
export type Activity =
  | { type: "graph"; title?: string; prompt?: string; functions: { expr: string; label: string }[]; params: { name: string; label: string; min: number; max: number; step: number; value: number }[];
      x: { min: number; max: number; label?: string }; y: { min?: number | null; max?: number | null; label?: string }; points?: { x: number; y: number; label?: string }[] }
  | { type: "calculator"; title?: string; prompt?: string; inputs: { name: string; label: string; value: number; unit?: string }[]; outputs: { label: string; expr: string; unit?: string; digits: number }[] }
  | { type: "code"; title?: string; prompt?: string; language: string; code: string; stdin?: string; task?: string; checks?: { name?: string; stdin: string; expected: string }[]; solution?: string }
  | { type: "chart"; title?: string; prompt?: string; chart: "bar" | "line"; labels: string[]; series: { name: string; values: number[] }[]; x_label?: string; y_label?: string }
  | { type: "steps"; title?: string; prompt?: string; steps: { title?: string; body: string; code?: string; predict?: string }[] }
  | { type: "frames"; title?: string; prompt?: string; frames: { cells: string[]; highlight?: number[]; dim?: number[]; pointers?: Record<string, number>; note?: string }[] }
  | { type: "match"; title?: string; prompt?: string; pairs: string[][] }
  | { type: "order"; title?: string; prompt?: string; items: string[] };
export interface Flashcard { q: string; a: string }
export interface LessonQuestion { id: number; kind: string; question: string; options: string[]; hints_used: number; hints_left: number; hints?: string[]; state: string; answer?: string; explanation?: string }
export interface LessonPack {
  title?: string; overview?: string; why_it_matters?: string; prerequisites?: string[]; sections?: { heading: string; body: string }[]; key_ideas?: { idea: string; detail: string }[]; analogy?: string;
  worked_example?: { problem: string; steps: string[]; result: string } | null; diagrams: LessonDiagram[]; activities?: Activity[]; common_mistakes?: { mistake: string; why: string; fix: string }[];
  flashcards: Flashcard[]; next_steps?: string[]; uncertain?: string[]; sources?: { tag: string; title: string; page: number; text: string }[]; single?: boolean; missing?: string[];
  review?: { state: "checking" | "done" | "skipped"; found?: string[]; why?: string };
}
export interface Lesson { id: number; topic: string; topic_id: number; mode: string; created: string; model: string; pack: LessonPack; questions: LessonQuestion[] }
export interface LearningConcept { id: number; name: string; prerequisites: string[]; state: string; score: number | null; attempts: number; right_alone: number; box: number; due: string | null; is_due: boolean }
export interface LearningTopic {
  id: number; name: string; goal: string; level: string; mode: string; concepts: LearningConcept[]; lessons: { id: number; mode: string; title: string; created: string }[];
  attempts: { id: number; answer: string; credit: number; graded_by: string; feedback: string; misconception: string; hints_used: number; revealed: number; corrected: number; at: string; question: string; concept: string | null }[];
  mistakes: { misconception: string; times: number; last: string; question: string }[]; materials: { id: number; title: string; kind: string; pages: number; unread_pages: number; ocr_pages: number; embedded: number }[];
}
export interface LearningOverview {
  topics: { id: number; name: string; goal: string; level: string; mode: string; last_active: string; demonstrated: number; concepts: number; due: number; active: boolean }[];
  modes: Record<string, string>; default_mode: string; writer: boolean; style: string; due: { topic: string; concept: string; state: string; due: string }[]; can_run?: Record<string, string>;
}
export interface CodeRun { ok: boolean; stdout: string; stderr: string; exit: number; timed_out: boolean; ms: number; phase: string; note?: string }
export interface ExerciseResult { passed: number; total: number; all_passed: boolean; results: { name: string; stdin: string; expected: string; got: string; error: string; timed_out: boolean; passed: boolean }[] }

export interface ProfileEntry {
  id: string;
  category: string;
  field: string;
  label: string;
  sensitive: boolean;
  value?: string;
  masked?: boolean;
  source: string;
  source_words: string;
  created: string;
  updated: string;
  corrected: boolean;
}

export interface LastForm {
  at: number;
  window: string;
  heading: string;
  submitted: boolean | null;
  stopped?: string;
  timing_ms?: number;
  pages?: number;
  fields: { label: string; status: string; from?: string; why?: string; required?: boolean }[];
}

export interface ProfileData {
  available: boolean;
  reason?: string;
  protected_by?: string;
  categories: Record<string, string>;
  suggestions: { field: string; label: string; category: string }[];
  entries: ProfileEntry[];
  last_form: LastForm | null;
}

export type ProfileChange =
  | { action: "add"; category: string; label: string; value: string; field?: string; sensitive?: boolean }
  | { action: "update"; id: string; label?: string; value?: string; sensitive?: boolean }
  | { action: "delete"; id: string }
  | { action: "reveal"; id: string };

export interface MemoryEntry {
  /** stable while the entry is unchanged: what a correction or deletion names */
  id: string;
  store: "memory" | "user";
  text: string;
}

export interface MemoryList {
  available: boolean;
  reason?: string;
  editable?: boolean;
  entries: MemoryEntry[];
  usage?: Record<"memory" | "user", { used: number | null; limit: number }>;
  folder?: string;
  /** what XENIO learned from the user's chats (app/memory/learned.py); null when it is not running */
  learned?: LearnedMemory | null;
}

export interface LearnedFact {
  id: number;
  text: string;
  kind: string;
  /** 0 to 1: grows each time it comes up again, fades when it does not; kept facts are 1 */
  strength: number;
  seen: number;
  kept: boolean;
  status: "active" | "outdated";
  why: string;
  first: string;
  last: string;
  used: "always" | "when relevant" | "fading";
}

export interface LearnedMemory {
  enabled: boolean;
  facts: LearnedFact[];
  /** chat messages searchable for recall */
  indexed: number;
  learned_at: string | null;
}

/** what a memory change answers: the store and action, or for "learn now" what was learned */
export interface MemoryChanged { ok: boolean; store?: string; action?: string; learned?: boolean; reason?: string; read?: number; new?: number; again?: number; outdated?: number }

export type MemoryChange =
  | { action: "add"; store: "memory" | "user"; text: string }
  | { action: "correct"; id: string; text: string }
  | { action: "delete"; id: string }
  | { action: "learned_add"; text: string }
  | { action: "learned_keep"; id: number; kept: boolean }
  | { action: "learned_correct"; id: number; text: string }
  | { action: "learned_forget"; id: number }
  | { action: "learned_forget_all" }
  | { action: "learned_switch"; on: boolean }
  | { action: "learned_now" };

/** V3 context engine: XENIO's own records of where the work stands (app/context.py) */
export interface ContextBrief {
  focus: { kind: "run" | "project"; name: string; why: string } | null;
  ambiguous: boolean;
  candidates: string[];
  project: { name: string; focus: string | null; path: string | null; status: string; notes: string[] } | null;
  work: { run: string; request: string; project: string | null; folder: string; status: RunStatus; updated: string;
    verified: boolean; progress: string; tests: string | null; outcome: string | null; applied: boolean; pushed: boolean;
    next: string }[];
  tasks: { id: number; title: string; priority: string; due: string | null; overdue: boolean; project: string | null }[];
  fix_next: { what: string; source: string; run: string }[];
  problems: { what: string; at: string }[];
  not_included: string[];
  ms: number;
}

/** One tool call as XENIO's guard saw it (app/ui/audit.py) */
export interface ToolCall {
  tool: string;
  at: string;
  status: "requested" | "allowed" | "blocked" | "asked" | "approved" | "denied" | "expired" | "running" | "completed" | "failed";
  level: string | null;
  summary: string;
  detail: string;
  ms?: number;
}

export interface HealthCheck {
  name: string;
  status: "OK" | "WARN" | "FAIL";
  detail: string;
}

export interface ToolInfo {
  group: string;
  name: string;
  description: string;
  level: string;
  provider: "XENIO" | "Hermes";
  /** from the guard's audit log: what happened to this tool's recent calls */
  recent?: { calls: number; failed: number; blocked: number; last_problem: { at: string; status: string; detail: string } | null };
}

export interface SkillInfo {
  name: string;
  category: string;
  description: string;
  version?: string | null;
  author?: string | null;
  enabled?: boolean;
  essential?: boolean;
  available?: boolean;
  availability?: string;
  requires?: string[];
  scripts?: string[];
  changed?: string;
}

export interface UiSettings {
  motion: "system" | "full" | "reduced";
  speak_replies: boolean;
  orb_detail: "auto" | "low" | "high";
  notifications: boolean;
  transcript_lines: number;
  wake_word?: boolean;
  desktop_notifications?: boolean;
  voice_approvals?: boolean;
  speak_notifications?: boolean;
  talk_back?: boolean;
  read_notices?: "off" | "names" | "all";
  notice_apps?: Record<string, boolean>;
  realtime_model?: string;
  orb_overlay?: boolean;
  orb_overlay_mode?: "active" | "always";
  summon_shortcut?: "triple_space" | "ctrl_option_space" | "off";
  summon_interval_ms?: number;
  device_location?: boolean;
  orb_summon_mode?: "choose" | "chat" | "talk";
  activity_retention_days?: 7 | 30 | 90 | 365;
  text_size?: "default" | "large";
  /** "": the one in .env */
  voice?: string;
}

// ---- The Foundry -----------------------------------------------------------------------------------------------------

export interface FoundryPerformance { runs: number; succeeded: number; failed: number; workflows: number; average_score: number | null; seconds: number; last: string }
export interface FoundryPermissions { tools: string[]; terminal: string; writes: boolean; writes_code: boolean }
export interface FoundryAgent {
  id: string; name: string; role: string; description: string; instructions: string; expertise: string[]; responsibilities: string[];
  provider: string; model: string; capabilities: string[]; skills: string[]; kind: string; state: string; source: string; version: number;
  permissions: FoundryPermissions; performance: FoundryPerformance;
}
export interface FoundryFinding { severity: string; kind: string; why: string; file: string; line: number; excerpt: string }
export interface FoundrySkill {
  id: string; name: string; description: string; kind: string; state: string; risk: string; version?: string; source_text: string;
  permissions: string[]; agents: string[]; wanted_by?: string[]; assessment?: { findings: FoundryFinding[]; files: number; dependencies: Record<string, string>; bins: Record<string, string>; install_scripts: Record<string, string> };
  incoming?: { version: string; license: string; homepage: string }; why_blocked?: string; update_refused?: string; failure?: string; pinned?: boolean; tested?: string;
  versions?: { version: string; installed: string }[]; disabled_because?: string; updated?: string; universal?: boolean; already_here?: boolean; use?: { used: number; added: number; by: string[] }; for_work?: string[];
  contains?: { folder: string; name: string; description: string; risk: string; permissions: string[]; files: number; findings: FoundryFinding[]; already: boolean }[];
  installed?: { id?: string; name: string; state: string; why?: string }[];
}
export interface FoundryBudget { calls: number; max_calls: number; tokens_estimated: number; max_tokens: number; seconds: number; max_seconds: number }
export interface FoundryLine { budget?: FoundryBudget; budget_tokens?: number; task_tokens?: number; size?: string; id: string; goal: string; status: string; created: string; updated: string; outcome: string; attention: string; milestone: number; autonomy: string; project: string; delivered: string; summary: string; paused: boolean; pause_reason: string }
export interface FoundryLimits { job_tokens: number; task_tokens: number }
export interface FoundryMcpServer { name: string; transport: "stdio" | "http"; command: string[]; url: string; env: string[]; token_env: string; has_token: boolean; for_agents: boolean; added: number; tools: { name: string; about: string }[] }
export interface FoundryOverview { available: boolean; reason?: string; can_think?: boolean; workflows: FoundryLine[]; agents: FoundryAgent[]; skills: FoundrySkill[]; seats?: string[]; judge?: string; limits?: FoundryLimits; mcp?: FoundryMcpServer[] }
export interface FoundryMember { writing?: number; agent: string; name: string; role: string; reused: boolean; why: string; work: string; kind: string; source: string; model: string; state: string; task: string; since: string; tools_used: number; permissions: FoundryPermissions; skills: string[]; performance: FoundryPerformance }
export interface FoundryNode { id: string; type: string; title: string; status: string; agent: string; deps: string[]; inputs: string[]; outputs: Record<string, unknown>; error: string; started: string; finished: string; priority: number; writes: boolean; detail: string; payload: Record<string, unknown>; budget: Record<string, unknown>; retries: number; max_retries: number; history: { status: string; at: string; note?: string }[] }
export interface FoundryMessage { id: string; seq: number; workflow: string; sender: string; recipient: string; type: string; content: string; task: string; correlation: string; reply_to: string; evidence: string[]; artifacts: string[]; model: string; at: string }
export interface FoundryOption { agent: string; name: string; model: string; position: string; reasoning: string; evidence: { text: string; checked: boolean }[]; tradeoffs: string[]; risks: string[]; validation: string[]; confidence: number; history: string[]; why_changed?: string; label: string }
export interface FoundryResponse { from: string; name: string; to: string; stance: string; point: string; severity: string; evidence: string[] }
export interface FoundryDecision {
  id: string; workflow: string; question: string; status: string; participants: { agent: string; name: string; role: string; model: string }[]; options: FoundryOption[]; rounds: { number: number; responses: FoundryResponse[] }[];
  human: { text: string; at: string }[]; constraints: string[]; selected?: string; decision?: string; reasons?: string[]; rejected?: Record<string, string>; risks?: string[]; required_validation?: string[]; confidence?: number; uncertainties?: string[];
  dissent?: { agent: string; name: string; position: string; why: string; why_not_chosen?: string }[]; decided_by?: string; provisional?: boolean; why_provisional?: string[]; question_for_human?: string; why_human?: string[]; open_challenges?: string[]; judge_model?: string;
}
export interface FoundryEventRow { id: string; seq: number; type: string; workflow: string; agent: string; task: string; at: string; data: Record<string, unknown> }
export interface FoundryIntervention { id: string; kind: string; text: string; to: string; effect: string[]; at: string }
export interface FoundryWorkflow extends FoundryLine { name?: string; team?: { brief?: { kind?: string } }; orders?: FoundryOrder[]; design?: Record<string, unknown>; missing?: { id: string; name: string; missing: string }[]; greenfield?: boolean; constraints: string[]; require_evidence: boolean; run_id: string; report?: string; verified?: boolean; model_use?: Record<string, number> }
export interface FoundryPreview { state: string; url?: string; command?: string; kind?: string; detail?: string; log?: string; since?: number }
export interface FoundryState { workflow: FoundryWorkflow; team: FoundryMember[]; graph: FoundryNode[]; counts: Record<string, number>; messages: FoundryMessage[]; decisions: FoundryDecision[]; interventions: FoundryIntervention[]; loop: { iteration: number; stage: string; outcome: string; issues?: { summary: string; severity: string }[] }[]; events: FoundryEventRow[]; live: boolean; seq: number; preview?: FoundryPreview }

export interface FoundryOrder { id: string; text: string; state: string; binding: boolean; at: string; evidence: string }
export interface FoundryArrow { name: string; colour: string; x: number | null; y: number | null; action: string; label: string; app: string; window: string; how: string; at: number }
export interface FoundryBrowser { agent: string; name: string; colour: string; url: string; title: string; signed_in: boolean; kind: string; picture: boolean; last: { action?: string; label?: string; x?: number; y?: number; ok?: boolean } }
export interface FoundryLive {
  browsers: FoundryBrowser[]; allowed: boolean;
  computer: { taken_over: boolean; holder: { name: string; colour: string; for_seconds: number; last: Record<string, unknown> } | null; waiting: { name: string }[]; arrows: FoundryArrow[]; windows_in_use: { window: string }[] };
  actions: { agent: string; at: string; action: string; label: string; x?: number; y?: number; ok: boolean; where: string; url?: string; window?: string; app?: string }[];
}
export interface FoundryArtifact { path: string; kind: string; bytes: number; modified: string; versions: number; history: { commit: string; by: string; at: string; what: string }[] }
export interface FoundryCapability { id: string; name: string; kind: string; how: string; available: boolean; missing: string }
export interface VaultState { exists: boolean; touch_available: boolean; touch_ready: boolean; items: { id: string; host: string; label: string; added: string }[] }

/** The DSA coach (app/teacher/dsa.py, 2026-12-08) */
export interface DsaProblem {
  id: number;
  seen?: boolean; fixes?: number; worth?: number;  // 2026-12-14: the solution was shown; fixes used (2 XP each); what solving it now earns
  day: string;
  kind: "daily" | "review" | "extra" | "test";
  stage: string;
  concept: string;
  level: string;
  title: string;
  status: "open" | "solved" | "revealed";
  runs: number;
  statement: string;
  input_format: string;
  output_format: string;
  constraints: string[];
  /** args: one JSON value per parameter (LeetCode-style problems) */
  examples: { input: string; output: string; explain: string; args?: string[] }[];
  /** "function": LeetCode style, the learner writes one method of class Solution; "stdin": the older kind that reads input and prints */
  style?: "function" | "stdin";
  signature?: DsaSignature | null;
  /** seconds of CPU for all the tests of one run together */
  time_limit?: number;
  /** the Ask XENIO conversation about this problem */
  chat?: DsaChatMessage[];
  /** the intended solution's time and space complexity (GfG's "Expected complexity"); null when the problem does not say it plainly */
  complexity?: { time: string; space: string } | null;
  /** Ask XENIO questions left: on this problem (fewer while it is open) and today across every problem */
  asks?: { problem: number; problem_limit: number; today: number };
  hints: string[];
  hints_left: number;
  /** names only: what the hidden tests check */
  tests: string[];
  approach: string;
  solution: string;
  /** the solution in other languages, once the problem is over: each passed every test before it was kept */
  solutions?: Record<string, string>;
  starter: Record<string, string>;
  language: string;
  languages: Record<string, string>;
  code: string;
  solved_at: string | null;
  secret_tests: number;
  points: number;
  /** 1 understood, -1 tried and not yet, 0 not tried */
  explained: number;
  explain_left: number;
  feedback: string;
  flags: string[];
  /** "LeetCode #15" for a classic interview problem (in XENIO's own words), "" for XENIO's own */
  source: string;
  /** the original's address, only once the problem is over (its page shows solutions) */
  link: string;
  classic: number;
  /** seconds spent on it while on screen; solve_seconds: when it was solved */
  seconds?: number;
  solve_seconds?: number;
  mode?: string;
  interview_minutes?: number;
  submissions?: DsaSubmission[];
  /** an interview round under way, kept by XENIO (a reload keeps the clock and the times the window was left) */
  interview?: DsaInterview | null;
  /** the last round, when it was ended early (strict: leaving the window, full screen or the page ends it) */
  interview_ended?: { result: "terminated"; reason: "window" | "fullscreen" | "page" | "ended"; why: string; seconds: number; at: string } | null;
  /** the accepted code's complexity against the expected one; "slower" brings it back as a re-solve */
  cx?: { time: string; space: string; expected: { time: string; space: string } | null; verdict: DsaCxVerdict; space_verdict: DsaCxVerdict; at: string } | null;
  /** a solved problem's re-solve schedule (1, 3, 7, 21 days); active: being written again from a blank editor */
  resolve?: DsaResolveInfo | null;
}

export interface DsaInterview { started: string; elapsed: number; limit: number; away: number; away_limit: number }
export interface DsaInterviewResult { passed: boolean; in_time: boolean; seconds: number; limit: number; away: number; hinted: boolean; away_limit: number }
export interface DsaResolveInfo { stage: number; total: number; due: string; is_due: boolean; active: boolean; failed: number; done: boolean; last: string | null; passes: number; misses: number; gap: number }
export interface DsaResolved { result: "passed" | "passed_after_fail" | "failed" | "gave_up"; stage?: number; total?: number; due?: string | null; mastered?: boolean; days?: number | null }
export interface DsaResolveItem { id: number; title: string; level: string; concept: string; stage: number; total: number; due: string; late: number; active: boolean; failed: number; last: string | null; passes: number; misses: number;
  optimise?: boolean; expected?: string }  // optimise: accepted, but slower than expected: back to be solved at `expected`
export interface DsaResolves { due: DsaResolveItem[]; upcoming: DsaResolveItem[]; mastered: number; days: number[] }
/** the mistake journal: every failed submission, its failing test and its bug type (sorted by plain rules, no model) */
export interface DsaMistakeKind { kind: string; label: string; tip: string; count: number; month: number; before: number; problems: number }
export interface DsaMistake {
  id: number; problem_id: number; title: string; level: string; concept: string; at: string; verdict: DsaSubmission["verdict"]; kind: string; label: string; language: string;
  test: string; input: string; expected: string; got: string; error: string; secret: boolean; passed: number; total: number; resolve: boolean;
}
export interface DsaJournal { total: number; kinds: DsaMistakeKind[]; entries: DsaMistake[] }
export interface DsaDrill { kind: string; label: string; tip: string; patterns: string[]; problems: { id: number; title: string; level: string; status: string; concept: string; why: string }[] }
/** the step-through visualizer: the learner's own Python, traced line by line in the sandbox */
export type DsaTraceValue =
  | { kind: "num"; value: number | string } | { kind: "bool"; value: boolean } | { kind: "none"; value: null } | { kind: "str"; value: string; length: number }
  | { kind: "list"; value: unknown[]; length: number; type: string } | { kind: "set"; value: unknown[]; length: number }
  | { kind: "dict"; value: [unknown, unknown][]; length: number; type: string } | { kind: "linked"; value: unknown[]; cycle: boolean }
  | { kind: "tree"; value: unknown[] } | { kind: "other"; value: string };
export interface DsaTraceFrame { call: number; fn: string; line: number; vars: Record<string, DsaTraceValue> | null }
export interface DsaTraceStep { line: number; event: "call" | "line" | "return" | "exception" | "error"; call: number | null; stack: DsaTraceFrame[]; out: number; ret?: DsaTraceValue; error?: string }
export interface DsaTraceCall { id: number; parent: number | null; fn: string; args: Record<string, DsaTraceValue>; start: number; ret?: DsaTraceValue; done?: number }
export interface DsaTrace {
  steps: DsaTraceStep[]; calls: DsaTraceCall[]; cut: boolean; stdout: string; result: DsaTraceValue | null; error: string;
  input: string[]; expected: unknown; params: string[]; function: string;
}

export interface DsaSubmission { at: string; language: string; passed: number; total: number; verdict: "accepted" | "wrong" | "time" | "error" | "compile"; counted: number; mode: string }
export interface DsaSignature { function: string; params: { name: string; type: string }[]; returns: string; compare: "exact" | "any_order"; inplace?: string }
export interface DsaChatMessage { role: "you" | "xenio"; text: string; at: string }
/** LeetCode's Run: each case's answer beside the reference solution's */
export interface DsaRunCase { input: string[]; output: string; expected: string; stdout: string; passed: boolean; error: string; timed_out: boolean; ran: boolean }
export interface DsaRunResult { phase: "run" | "compile"; error: string; ms: number; cases: DsaRunCase[]; all_passed: boolean }
/** Teach & Solve: the roadmap pattern by pattern, each with its lesson and its problems */
export interface DsaLessonState { state: "none" | "started" | "done" | "skipped"; reached: number; steps: number }
export interface DsaLessonCheck {
  kind: "choice" | "short" | "code"; tf?: boolean; question: string; options?: string[];
  /** only once it was answered right */ answer?: number | string; why?: string; wrong?: Record<string, string>; accept?: string[];
  signature?: DsaSignature; starters?: Record<string, string>; examples?: { input: string; output: string }[];
}
export interface DsaLessonStep { title: string; teach: string; check: DsaLessonCheck; answered: { right: boolean; tries: number; given?: string; revealed?: boolean } | null; again: string }
/** a question about a step (with the words marked in it) or XENIO's answer */
export interface DsaLessonTalk { step: number; role: "you" | "xenio"; quote: string; text: string; at: string }
/** the step-by-step lesson on one pattern: only the steps reached so far are sent */
export interface DsaLesson { state: DsaLessonState["state"]; reached: number; stage_key: string; idea: string; title: string; hook: string; steps: DsaLessonStep[]; total: number; recap: string[]; /** what was asked about its steps */ talk?: DsaLessonTalk[] }
export interface DsaLessonAnswer {
  right: boolean; tries: number; why?: string; hint?: string; lesson: DsaLesson; lesson_xp?: number; xp?: unknown;
  result: { verdict: string; passed: number; total: number; compile_error: string; failing: { stdin: string; expected: string; got: string; error: string } | null } | null;
}
export interface DsaPathStep {
  stage_key: string; stage: string; idea: string; lesson: DsaLessonState; learned: boolean; solved: number; goal: number; done: boolean;
  /** after today's pattern: opens once today's is done (one step at a time) */
  locked?: boolean;
  problems: { number: number; title: string; level: string; problem: number | null; status: string }[];
}
export interface DsaPath { steps: DsaPathStep[]; current: number; done: number; total: number; /** the coach's language (the learner's choice) */ language?: string }

/** the time and space complexity of your code, beside what the problem expects */
export type DsaCxVerdict = "same" | "slower" | "faster" | "unknown";
export interface DsaComplexity { time: string; space: string; why: string; expected: { time: string; space: string } | null; problem: DsaProblem;
  verdict?: DsaCxVerdict; space_verdict?: DsaCxVerdict; optimise_due?: string }

/** XENIO's small fix, written into the editor (with what changed and how it does on the examples) */
export interface DsaFixResult {
  code: string; changed: number; changes: { line: number; what: string }[]; counted_as_hint: boolean; cost?: number; problem: DsaProblem;
  check: { compiles: boolean; passed: number; total: number; error: string } | null;
}

export interface DsaAskResult { ok: boolean; reply: string; counted_as_hint: boolean; problem: DsaProblem }

export interface DsaXp { points: number; level: number; title: string; floor: number; next: number | null; solved?: Record<"Easy" | "Medium" | "Hard", number> }
export interface DsaAward { key: string; name: string; what: string; earned?: string | null }

export interface DsaLifelines { left: number; per_month: number; used: string[]; covered: string[] }
/** A streak broken on 1-2 recent missed days: lifelines can cover them (`possible` when enough are left this month). */
export interface DsaRecover { days: string[]; cost: number; streak: number; possible: boolean }
export interface DsaStreak {
  current: number; best: number; today: number; goal: number; done_today: boolean; at_risk: boolean;
  lifelines?: DsaLifelines; recover?: DsaRecover | null;
}

export interface DsaStage {
  key: string;
  name: string;
  ideas: { name: string; state: string; score: number | null; due: string | null; is_due: boolean }[];
  mastered: number;
  total: number;
  done: boolean;
  current: boolean;
  classics: { number: number; title: string; level: string; idea: string; status: string; ready?: boolean }[];
}

export interface DsaStatus {
  /** your next interview, when you write code there: the coach takes what they ask for */
  focus?: { who: string; role: string; when: string; stages: string[]; names: string[] } | null;
  settings: { started: boolean; language: string; languages: Record<string, string>; remind: string; goal: number; stage: string; mix: "both" | "interview" | "original"; handle: string };
  xp: DsaXp;
  awards: DsaAward[];
  /** problem lists the learner imported from sheets they follow (kept only in their own store) */
  sheets: { name: string; solved: number; total: number; items: { id: number; section: string; title: string; link: string; number: number; problem: number | null; status: string; level?: string; ready?: boolean }[] }[];
  /** problems an earlier version wrote ahead, not opened yet (they open with no model call); nothing is written ahead any more */
  bank?: { ready: number };
  streak: DsaStreak;
  heat: { day: string; solved: number }[];
  stages: DsaStage[];
  today: DsaProblem | null;
  recent: { id: number; day: string; title: string; level: string; status: string; concept: string }[];
  solved: number;
  due_reviews: number;
  /** solved problems due to be written again from memory */
  due_resolves?: number;
}

export interface DsaListItem { id: number; day: string; kind: DsaProblem["kind"]; title: string; level: string; status: DsaProblem["status"]; stage: string; concept: string; source: string; classic: number; points: number }

/** The coding profile: everything comes from the learner's own record in the coach. */
export interface DsaProfile {
  /** a small picture (data URL) the learner chose, or null */
  avatar?: string | null;
  interviews?: number;
  handle: string;
  since: string | null;
  xp: DsaXp;
  streak: DsaStreak;
  /** the last 365 days, oldest first */
  year: { day: string; solved: number; /** missed, and covered by a lifeline */ saved?: boolean }[];
  active_days: number;
  solved: number;
  tried: number;
  hint_free: number;
  explained: number;
  languages: { name: string; solved: number }[];
  skills: { name: string; solved: number }[];
  stages: { done: number; total: number };
  classics: { solved: number; total: number };
  sheets: { name: string; solved: number; total: number }[];
  awards: DsaAward[];
  recent: { id: number; title: string; level: string; solved_at: string; source: string }[];
}

export interface DsaPeriod {
  solved: number; by_level: Record<"Easy" | "Medium" | "Hard", number>; xp: number; minutes: number; submissions: number;
  verdicts: { accepted: number; wrong: number; time: number; error: number }; acceptance: number | null; first_try: number; hinted: number;
  explained: number; interviews: number; revealed: number; active_days: number; avg_minutes: Partial<Record<"Easy" | "Medium" | "Hard", number>>;
}
export interface DsaTopic { name: string; solved: number; fails: number; revealed: number; hinted: number; score: number }
export interface DsaTest {
  id: number; week: string; minutes: number; started: string | null; finished: string | null; seconds_left: number | null; focus: string[];
  problems: { id: number; title: string; level: string; status: string; concept: string; points: number }[]; solved: number; total: number; score: number;
}
/** app/teacher/pace.py: how steady, when, and where it leads. `score` is null in the first five days */
export interface DsaPace {
  started: boolean; early: boolean; days_needed: number; goal: number; since: string; window: number; score: number | null; level: string;
  /** against a week ago; null when there was no score then */
  change: number | null;
  parts: { key: string; score: number; text: string }[];
  weeks: { from: string; solved: number; days: number }[];
  weekday: { name: string; met: number; of: number }[];
  hours: { name: string; sent: number; passed: number }[];
  patterns: { kind: string; title: string; text: string; good: boolean | null }[];
  per_week: number; xp_per_week: number; xp_left: number | null; next_level: number | null;
  left: { name: string; left: number }[]; next: string;
}
export interface DsaDay {
  /** the day a lifeline was spent on this missed one, or "" */
  lifeline?: string;
  day: string; empty: boolean; xp: number; minutes: number; submissions: number; accepted: number;
  solved: { id: number; title: string; level: string; concept: string; points: number; seen: boolean; fixes: number; mode: string; at: string }[];
  /** solved on an earlier day and accepted again on this one: it keeps the streak */
  again?: { id: number; title: string; level: string; concept: string }[];
  worked: { id: number; title: string; level: string; concept: string; status: string; submissions: number; before?: boolean }[];
  lessons: { stage: string; idea: string; steps_done: number; steps: number; reached: number; state: string; finished: boolean; opened: boolean; xp: number }[];
  drills: { id: number; score: number; correct: number; total: number }[];
  interviews: { id: number; problem_id: number; title: string; outcome: string }[];
  contests: { id: number; score: number; solved: number; rating_before: number; rating_after: number }[];
  tests: { id: number; week: string }[];
  awards: string[];
}
export interface DsaReport {
  period: "week" | "month"; from: string; to: string; now: DsaPeriod; before: DsaPeriod; daily: { day: string; solved: number; minutes: number }[];
  strong: DsaTopic[]; weak: DsaTopic[]; mistakes: { id: number; title: string; level: string; concept: string; status: string; what: string[]; feedback: string }[];
  advice: string[]; streak: DsaStreak; test: DsaTest | null;
}

export interface DsaCheck { name: string; stdin: string; expected: string; got: string; error: string; timed_out: boolean; passed: boolean; hidden: boolean; secret?: boolean; stdout?: string; skipped?: boolean }

export interface DsaSubmitResult {
  ok: boolean; passed: number; total: number; all_passed: boolean; results: DsaCheck[]; solved_now: boolean; problem: DsaProblem; streak: DsaStreak;
  /** false when every test passed but the work was not the learner's own (flags, why) */
  counted: boolean; flags: string[]; why: string; points: number; awards: DsaAward[]; xp: DsaXp;
  interview_bonus?: boolean;
  /** an interview submission: how the round went (passed, in time, away) */
  interview?: DsaInterviewResult | null;
  /** a re-solve submission: passed (next gap), passed after failing (back tomorrow), failed (keep going) */
  resolved?: DsaResolved | null;
  verdict?: DsaSubmission["verdict"];
  compile_error?: string;
  /** milliseconds the whole run took (all the tests, one process), and the time limit in seconds */
  ms?: number;
  time_limit?: number;
}

export interface DsaExplainResult { ok: boolean; understood: boolean; complexity_right: boolean; feedback: string; points: number; awards: DsaAward[]; xp: DsaXp; problem: DsaProblem }


// Backups to Google Drive (app/backup.py): sealed on the Mac with the owner's passphrase, which never comes back here
export type BackupOp = "status" | "passphrase" | "daily" | "now" | "connect";
export interface BackupStatus {
  drive: boolean; account: string; drive_problem: string; passphrase: boolean; daily: boolean; running: boolean; connecting: boolean;
  last_ok: string; last_name: string; last_size: number; last_error: string; last_try: string; keep: number;
  backups: { name: string; size: number; created: string }[]; seconds?: number;
}

// XENIO on your phone (app/ui/remote.py): the switch, Tailscale's state, phones asking and phones allowed
export type RemoteOp = "status" | "on" | "off" | "link" | "add" | "done" | "allow" | "refuse" | "remove" | "awake" | "screen" | "test";
export interface RemoteStatus {
  on: boolean; awake: boolean; screen: boolean; state: "off" | "missing" | "starting" | "sign_in" | "https" | "ready" | "problem";
  link: string | null; address: string | null; why: string | null; adding: number;
  asking: { id: string; name: string; code: string; at: string }[];
  devices: { id: string; name: string; added: string; seen: string; notes: boolean }[];
}

// The weekly weak-spot plan (dsa.plan): made from the last 14 days' mistakes, slow solves and due re-solves; no model
export interface DsaPlanItem { type: "resolve" | "optimise" | "drill"; id: number; title: string; why: string; kind?: string; done: boolean }
export interface DsaPlan {
  week: string; made: string; summary: string; total: number; done: number;
  weak: { kind: string; label: string; count: number; problems: number; tip: string }[];
  days: { date: string; today: boolean; past: boolean; items: DsaPlanItem[] }[];
  today_items: DsaPlanItem[];
}

// Contest mode (dsa.contests): 3 problems, 90 minutes, strict rules, Codeforces-style score, an Elo rating
export interface DsaContestProblem { id: number; level: string; points: number; solved_s: number | null; wrong: number; score: number; title: string; concept: string }
export interface DsaContest {
  id: number; started: string; status: "live" | "done"; reason: string; why: string; seconds_left: number; minutes: number; score: number; solved: number;
  rating_before: number; rating_after: number; change: number; problems: DsaContestProblem[];
}
export interface DsaContests { rating: number; live: DsaContest | null; history: DsaContest[]; minutes: number; points: Record<string, number> }

// The talking mock interviewer's scorecard (dsa.interviewer op score)
export interface DsaMockScore {
  communication: number; problem_solving: number; coding: number; testing: number; hire: "Strong hire" | "Hire" | "Lean no hire" | "No hire";
  best: string; improve: string; notes: string[]; accepted: boolean; turns: number;
}

/** The daily brief (app/daily_brief.py): every section from its real source, or why it could not be read. */
export interface BriefSection { available: boolean; reason?: string }
export interface BriefEvent { id?: string; title: string; start: string; end: string; all_day?: boolean; location?: string; link?: string }
export interface BriefMail { id: string; from: string; subject: string; snippet: string; date: string; unread?: boolean; important?: boolean }
export interface BriefTask { id: number; title: string; due?: string; priority?: string; overdue?: boolean; project?: string }
export interface BriefDsa extends BriefSection {
  started?: boolean;
  streak?: { current: number; best: number; today: number; goal: number; done_today: boolean; at_risk: boolean };
  today?: { id: number; title: string; level: string; concept: string; status: string } | null;
  plan?: { title: string; done: boolean; type: string; why: string; id?: number }[];
  resolves_due?: number; resolves?: { id: number; title: string; level: string }[];
  rating?: number; level?: { level: number; title: string };
}
export interface BriefThing { kind: "meeting" | "approval" | "task" | "streak" | "dsa" | "plan" | "resolve" | "open" | NeedKind; title: string; why: string; href: string; action: string }
/** What the mailroom has for the day: what went out, what came back, what is coming. Without the numbers it is switched off. */
export interface BriefPost extends BriefSection {
  on?: boolean; account?: string; outreach?: boolean; did?: string; next?: string; matters?: Matter[]; coming?: Agreed[]; today?: DayCount; yesterday?: DayCount;
}
export interface BriefSettings { on: boolean; time: string; speak: boolean; name: string; on_open?: boolean }
export interface DailyBriefData {
  made: string; day: string; date: string; part: "morning" | "afternoon" | "evening" | "night"; name: string;
  lines: string[]; one_thing: BriefThing; /** all that needs you, the most important first */ needs?: Need[]; spoken: string; took?: number; cached?: boolean; seen: boolean; settings: BriefSettings;
  sections: {
    schedule?: BriefSection & { events?: BriefEvent[] };
    inbox?: BriefSection & { account?: string; unread?: number; important?: number; messages?: BriefMail[] };
    dsa?: BriefDsa;
    tasks?: BriefSection & { counts?: Record<string, number>; top?: BriefTask[] };
    reminders?: BriefSection & { items?: { text: string; at: string }[] };
    heads_up?: BriefSection & { items?: { tone: "warn" | "info"; text: string; href: string }[]; approvals?: number };
    mail?: BriefPost;
  };
}
export type BriefOp = "settings" | "seen" | "speak" | "opened";
export interface NotificationItem {
  id: number; title: string; message: string; priority: "low" | "normal" | "high"; source: string; created: string;
  action_required: boolean; read: boolean;
}
export interface NotificationCentre { items: NotificationItem[]; unread: number; available: boolean }
