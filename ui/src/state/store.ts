// The page's state: what XENIO last reported (snapshot + events), what the page observes itself (its microphone and
// speaker), and per-topic revision counters that tell pages when to re-read their data. One reducer per event type.

import { useSyncExternalStore } from "react";
import type { StreamStatus } from "../api/client";
import type { Approval, AssistantSnapshot, Message, Snapshot, ToolActivity, UiSettings, VoiceInfo, XenioEvent } from "../api/types";
import { IDLE_VOICE, type LocalVoice } from "../orb/machine";

export type Topic = "runs" | "tasks" | "approvals" | "activity" | "schedules" | "health" | "agents" | "memory" | "profile" | "learning" | "skills" | "chats" | "foundry" | "brief" | "notifications" | "remote" | "mail";

export interface Notice {
  id: string;
  tone: "info" | "attention" | "danger" | "ok";
  title: string;
  message: string;
}

export interface AppState {
  stream: StreamStatus;
  snapshot: Snapshot | null;
  assistant: AssistantSnapshot | null;
  conversation: Message[];
  /** the state of each picture, as XENIO reports it */
  images: Record<string, import("../api/types").ImageJob>;
  /** the live meeting's transcript lines, by id (a partial is replaced by its final), and its gaps */
  /** the last event about a meeting other than the live one (a past meeting's team work): its page refetches on it */
  meetingTouched: string;
  /** the model changed (you, or XENIO after one stopped working): the picker reads it again */
  modelChanged: string;
  meeting: { id: string; lines: Record<string, import("../api/types").MeetingLine>; gaps: number; unavailable: string;
    items: Record<string, import("../api/types").MeetingItem>; intelError: string };
  streaming: { turn: string; text: string } | null;
  /** the one answer that has just come in live: only it is written out word by word, never a chat opened from history */
  arrived: string | null;
  tools: ToolActivity[];
  approvals: Approval[];
  voice: LocalVoice;
  voiceError: string | null;
  notices: Notice[];
  settings: UiSettings | null;
  revision: Record<Topic, number>;
  loadError: string | null;
  lastEventAt: string | null;
}

export const initialState: AppState = {
  stream: "connecting", snapshot: null, assistant: null, conversation: [], images: {}, meeting: { id: "", lines: {}, gaps: 0, unavailable: "", items: {}, intelError: "" }, meetingTouched: "", modelChanged: "", streaming: null, arrived: null, tools: [], approvals: [],
  voice: IDLE_VOICE, voiceError: null, notices: [], settings: null,
  revision: { runs: 0, tasks: 0, approvals: 0, activity: 0, schedules: 0, health: 0, agents: 0, memory: 0, profile: 0, learning: 0, skills: 0, chats: 0, foundry: 0, brief: 0, notifications: 0, remote: 0, mail: 0 },
  loadError: null,
  lastEventAt: null,
};

type Listener = () => void;

export class Store {
  private state: AppState;
  private readonly listeners = new Set<Listener>();

  constructor(initial: AppState = initialState) {
    this.state = initial;
  }

  get = (): AppState => this.state;

  subscribe = (listener: Listener): (() => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };

  set(patch: Partial<AppState> | ((s: AppState) => Partial<AppState>)): void {
    const next = typeof patch === "function" ? patch(this.state) : patch;
    this.state = { ...this.state, ...next };
    this.listeners.forEach((l) => l());
  }

  bump(...topics: Topic[]): Partial<AppState> {
    const revision = { ...this.state.revision };
    topics.forEach((t) => { revision[t] += 1; });
    return { revision };
  }

  /** the lines said so far (after a reload or opening the page mid-meeting); live events take it from there */
  meetingLoaded(id: string, lines: import("../api/types").MeetingLine[], items: import("../api/types").MeetingItem[] = []): void {
    const s = this.state;
    const base = s.meeting.id === id ? s.meeting : { id, lines: {}, gaps: 0, unavailable: "", items: {}, intelError: "" };
    const merged = { ...Object.fromEntries(lines.map((l) => [l.id, l])), ...base.lines };
    const known = { ...Object.fromEntries(items.map((i) => [i.id, i])), ...base.items };
    this.set({ ...s, meeting: { ...base, lines: merged, items: known } });
  }

  notify(notice: Omit<Notice, "id">): void {
    const id = `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 7)}`;
    this.set((s) => ({ notices: [...s.notices.slice(-3), { ...notice, id }] }));
  }

  dismiss(id: string): void {
    this.set((s) => ({ notices: s.notices.filter((n) => n.id !== id) }));
  }

  /** Apply one event from XENIO. Unknown types are ignored (a newer XENIO may send more). */
  apply(event: XenioEvent): void {
    const d = event.data as Record<string, unknown>;
    const s = this.state;
    const at = { lastEventAt: event.at };
    if (event.type.startsWith("meeting.") && d.item && typeof d.item === "object") {
      // the meeting bus: any event that carries one of XENIO's items (a topic, note, decision, action or question)
      const item = d.item as import("../api/types").MeetingItem;
      const mid = String(d.meeting ?? "");
      if (String((item as { kind?: string }).kind ?? "").startsWith("board")) {  // the whiteboard fetches its own
        this.set({ ...at, meetingTouched: mid + ":" + String(d.seq ?? "") });
        return;
      }
      if (s.meeting.id && s.meeting.id !== mid && Object.keys(s.meeting.lines).length) {  // another meeting (one from before): its page fetches it
        this.set({ ...at, meetingTouched: mid + ":" + String(d.seq ?? "") });
        return;
      }
      if (event.type === "meeting.nudge.raised" && d.notify === true) {  // Proactive: something XENIO raises, privately
        this.notify({ tone: "attention", title: "XENIO, in your meeting", message: String((item as { text?: string }).text ?? "") });
      }
      const base = s.meeting.id === mid ? s.meeting : { id: mid, lines: {}, gaps: 0, unavailable: "", items: {}, intelError: "" };
      if ((base.items[item.id]?.version ?? 0) > item.version) return;
      this.set({ ...at, meeting: { ...base, items: { ...base.items, [item.id]: item }, intelError: "" }, meetingTouched: mid + ":" + String(d.seq ?? "") });
      return;
    }
    switch (event.type) {
      case "assistant.state":
        this.set({ ...at, assistant: d as unknown as AssistantSnapshot, ...this.bump("agents") });
        return;
      case "chat.user": {
        const m = d as unknown as Message;
        if (s.conversation.some((x) => x.id === m.id)) return;
        this.set({ ...at, conversation: [...s.conversation, m], streaming: { turn: m.turn, text: "" }, tools: [] });
        return;
      }
      case "chat.chunk":
        if (s.streaming && s.streaming.turn === d.turn) {
          this.set({ ...at, streaming: { turn: s.streaming.turn, text: s.streaming.text + String(d.text ?? "") } });
        }
        return;
      case "chat.tool": {
        const t = d as unknown as ToolActivity;
        const others = s.tools.filter((x) => x.id !== t.id);
        this.set({ ...at, tools: [...others, t] });
        return;
      }
      case "chat.done": {
        const m = d as unknown as Message;
        const conversation = s.conversation.some((x) => x.id === m.id) ? s.conversation : [...s.conversation, m];
        // a turn may have changed tasks, reminders or memory through tools that run inside Hermes, where no event is
        // published: the views that show them re-read XENIO's records (only those on screen fetch)
        this.set({ ...at, conversation, streaming: null, arrived: m.id, ...this.bump("activity", "tasks", "schedules", "memory", "profile", "learning", "chats") });
        return;
      }
      case "chat.reset":
        this.set({ ...at, conversation: [], streaming: null, arrived: null, tools: [], ...this.bump("chats") });
        return;
      case "chat.opened":
        this.set({ ...at, conversation: (d.conversation as Message[]) ?? [], streaming: null, arrived: null, tools: [], ...this.bump("chats") });
        return;
      case "chats.changed":
        this.set({ ...at, ...this.bump("chats") });
        return;
      case "approval.requested": {
        const a = d as unknown as Approval;
        if (s.approvals.some((x) => x.id === a.id)) return;
        this.set({ ...at, approvals: [...s.approvals, a], ...this.bump("approvals", "activity") });
        return;
      }
      case "approval.settled":
        this.set({ ...at, approvals: s.approvals.filter((x) => x.id !== d.id), ...this.bump("approvals", "activity") });
        return;
      case "foundry.event":
        this.set({ ...at, ...this.bump("foundry") });
        return;
      case "engineering.run":
        this.set({ ...at, ...this.bump("runs", "agents") });
        return;
      case "engineering.milestone":
        this.set({ ...at, ...this.bump("runs", "agents", "activity", "notifications") });
        if (s.settings?.notifications === false && !d.action_required) return;
        this.notify({ tone: d.action_required ? "attention" : "info", title: String(d.title ?? "Engineering"),
          message: String(d.message ?? "") });
        return;
      case "remote.changed":
        this.set({ ...at, ...this.bump("remote") });
        return;
      case "mail.changed":
        this.set({ ...at, ...this.bump("mail") });
        return;
      case "notifications.changed":
        this.set({ ...at, ...this.bump("notifications") });
        return;
      case "notification":
        this.set({ ...at, ...this.bump("activity", "schedules", "notifications") });
        if (s.settings?.notifications === false && d.priority !== "high") return;
        this.notify({ tone: d.priority === "high" ? "attention" : "info", title: String(d.title ?? "XENIO"),
          message: String(d.message ?? "") });
        return;
      case "task.changed":
        this.set({ ...at, ...this.bump("tasks", "activity") });
        return;
      case "meeting.transcript.segment.partial":
      case "meeting.transcript.segment.final": {
        const line = d as unknown as import("../api/types").MeetingLine & { meeting: string };
        const base = s.meeting.id === line.meeting ? s.meeting : { id: line.meeting, lines: {}, gaps: 0, unavailable: "", items: {}, intelError: "" };
        const had = base.lines[line.id];
        if (had?.final && !line.final) return;  // a late partial never undoes a final line
        this.set({ ...at, meeting: { ...base, lines: { ...base.lines, [line.id]: line } } });
        return;
      }
      case "meeting.transcript.segment.retracted": {
        const { [String(d.id)]: _gone, ...rest } = s.meeting.lines;
        this.set({ ...at, meeting: { ...s.meeting, lines: rest } });
        return;
      }
      case "meeting.intel.item": {  // a topic, note, decision, action or question, as XENIO kept it (a newer version replaces it)
        const item = d as unknown as import("../api/types").MeetingItem & { meeting: string };
        const base = s.meeting.id === item.meeting ? s.meeting : { id: item.meeting, lines: {}, gaps: 0, unavailable: "", items: {}, intelError: "" };
        if ((base.items[item.id]?.version ?? 0) > item.version) return;
        this.set({ ...at, meeting: { ...base, items: { ...base.items, [item.id]: item }, intelError: "" } });
        return;
      }
      case "meeting.intel.unavailable":
        this.set({ ...at, meeting: { ...s.meeting, intelError: String(d.error ?? "") } });
        return;
      case "meeting.transcript.gap":
        this.set({ ...at, meeting: { ...s.meeting, gaps: s.meeting.gaps + 1 } });
        return;
      case "effort.changed":  // the slider was moved, here or in the other window
      case "models.listed":  // today's free models have arrived
        this.set({ ...at, modelChanged: `${event.type}@${event.at}#${event.seq}` });
        return;
      case "model.changed":
        this.set({ ...at, modelChanged: `${String(d.model)}@${event.at}` });
        if (d.was) {  // "openrouter:particle-ai/particle-1:free" -> "particle-1:free"; "custom:nabh:glm-5-2" -> "glm-5-2"
          const name = (id: unknown) => String(id).replace(/^(custom:nabh:|openrouter:)/, "").split("/").pop();
          this.notify({ tone: "attention", title: "Model switched", message: `${name(d.was)} stopped working (${String(d.why)}). Now using ${name(d.model)}.` });
        }
        return;
      case "meeting.briefing.ready":  // Phase 9: made by itself half an hour before
        this.notify({ tone: "info", title: "Briefing ready", message: `${String(d.title ?? "Your meeting")}: open Meetings to read it` });
        return;
      case "meeting.transcript.unavailable":
        this.set({ ...at, meeting: { ...s.meeting, unavailable: String(d.why ?? "") } });
        return;
      case "image.job": {
        const job = d as unknown as import("../api/types").ImageJob;
        this.set({ ...at, images: { ...s.images, [job.id]: job } });
        return;
      }
      case "brief.ready":  // made by itself at the chosen morning time
        this.notify({ tone: "info", title: "Your daily brief is ready", message: String(d.one_thing ?? "Open Today to read it") });
        this.set({ ...at, ...this.bump("brief") });
        return;
      case "learning.changed":
        this.set({ ...at, ...this.bump("learning") });
        return;
      case "profile.changed":
        this.set({ ...at, ...this.bump("profile", "activity") });
        return;
      case "memory.changed":
        this.set({ ...at, ...this.bump("memory", "activity", "health") });
        return;
      case "skill.changed":
        this.set({ ...at, ...this.bump("skills", "activity") });
        return;
      case "settings.changed": {
        const { changed: _changed, ...settings } = d;  // which keys changed: for Activity, not a setting
        this.set({ ...at, settings: settings as unknown as UiSettings, ...this.bump("activity") });
        return;
      }
      case "grant.changed":
        if (s.snapshot) this.set({ ...at, snapshot: { ...s.snapshot, grant: (d.grant ?? null) as Snapshot["grant"] } });
        return;
      case "overlay.changed":
        if (s.snapshot) this.set({ ...at, snapshot: { ...s.snapshot, overlay: d as unknown as Snapshot["overlay"] } });
        return;
      case "schedule.changed":
        this.set({ ...at, ...this.bump("schedules") });
        return;
      case "voice.changed":
        if (s.snapshot) this.set({ ...at, snapshot: { ...s.snapshot, voice: d as unknown as VoiceInfo }, ...this.bump("health") });
        return;
      case "health.changed":
        this.set({ ...at, ...this.bump("health", "activity") });
        return;
      case "request.received":
      case "assistant.error":
      case "system.event":
        this.set({ ...at, ...this.bump("activity") });
        return;
      default:
        return;
    }
  }

  loadSnapshot(snapshot: Snapshot): void {
    this.set({ snapshot, assistant: snapshot.assistant, arrived: null, conversation: snapshot.conversation, approvals: snapshot.approvals,
      streaming: snapshot.assistant.turn ? { turn: snapshot.assistant.turn, text: "" } : null, loadError: null,
      ...this.bump("runs", "tasks", "approvals", "activity", "schedules", "health", "agents", "memory", "profile", "learning", "skills", "chats") });
  }
}

export function useStore<T>(store: Store, select: (s: AppState) => T): T {
  return useSyncExternalStore(store.subscribe, () => select(store.get()), () => select(store.get()));
}
