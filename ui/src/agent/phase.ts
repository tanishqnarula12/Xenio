// The phase the agent on Home shows. It is the same truth as the orb's, paced for the eye: XENIO looks a file up in a tenth
// of a second, which nobody could see, so a piece of work stays for a moment once it has shown. A voice, a question or a
// failure never waits, and nothing is shown that did not happen.

import { useEffect, useMemo, useRef, useState } from "react";
import type { AssistantSnapshot, OrbState } from "../api/types";
import { useOrbState } from "../components/useOrbState";
import { deriveOrbState, describe, friendlyTool, type StateCopy } from "../orb/machine";
import { useApp, useAppState } from "../state/context";

export const HOLD_MS = 900;
const WRITING_MS = 1200;
const WORK: OrbState[] = ["SEARCHING", "EXECUTING", "PLANNING"];
const PATIENT: OrbState[] = ["PROCESSING", "THINKING", "COMPLETED", ...WORK]; // what may wait until the work before it was seen

export interface Phase {
  state: OrbState;
  assistant: AssistantSnapshot | null;
}

const isWork = (p: Phase) => WORK.includes(p.state);
const same = (a: Phase, b: Phase) => a.state === b.state && a.assistant?.tool === b.assistant?.tool;

/** Takes every phase as it happens and says which one to show. */
export class Pace {
  private since = 0;
  private next: Phase | null = null; // work that came and may have gone while the one before it was showing
  private latest: Phase;

  constructor(public shown: Phase) { this.latest = shown; }

  /** Gives how long to wait before calling `due`, or 0 when nothing is waiting. */
  offer(p: Phase, now: number): number {
    this.latest = p;
    if (!isWork(this.shown) || same(this.shown, p) || !PATIENT.includes(p.state)) {
      this.next = null;
      this.show(p, now);
      return 0;
    }
    if (isWork(p)) this.next = p;
    return this.due(now);
  }

  due(now: number): number {
    const left = this.since + HOLD_MS - now;
    if (left > 0) return left;
    const next = this.next ?? this.latest;
    this.next = null;
    this.show(next, now);
    return same(next, this.latest) ? 0 : HOLD_MS;
  }

  private show(p: Phase, now: number): void {
    if (!same(this.shown, p)) this.since = now;
    this.shown = p;
  }
}

const capital = (words: string) => words.charAt(0).toUpperCase() + words.slice(1);
const short = (words: string) => (words.length > 46 ? `${words.slice(0, 45).trimEnd()}…` : words);
const WORK_SENTENCE: Partial<Record<OrbState, string>> = { SEARCHING: "One moment, finding what it needs.", EXECUTING: "Doing it now." };

/** The words for a phase, naming the activity itself: "Searching the web", not "Looking it up". */
export function phaseCopy({ state, assistant }: Phase, writing: boolean): StateCopy {
  if (state === "THINKING" && writing) return { label: "Writing", sentence: "Writing the answer." };
  const song = assistant?.playing;
  if (state === "IDLE" && song?.title) return { label: short(song.title), sentence: song.artist ? `${song.artist}, playing in ${song.app}` : `Playing in ${song.app}` };
  const copy = describe(state, assistant);
  const sentence = WORK_SENTENCE[state];
  if (!sentence || !assistant?.tool || assistant.action) return copy;
  return { label: short(capital(friendlyTool(assistant.tool))), sentence };
}

/** The answer's words are arriving now, not some seconds ago (a tool may have run since). */
function useWriting(): boolean {
  const words = useAppState((s) => s.streaming?.text.length ?? 0);
  const [writing, setWriting] = useState(false);
  useEffect(() => {
    setWriting(words > 0);
    if (!words) return;
    const id = window.setTimeout(() => setWriting(false), WRITING_MS);
    return () => window.clearTimeout(id);
  }, [words]);
  return writing;
}

export function useAgentPhase() {
  const { app } = useApp();
  const orb = useOrbState();
  const writing = useWriting();
  const pace = useRef<Pace | null>(null);
  const read = (): Phase => {
    const s = app.store.get();
    return { state: deriveOrbState(s.stream, s.assistant, s.voice), assistant: s.assistant };
  };
  const [shown, setShown] = useState<Phase>(read);
  useEffect(() => {
    const p = (pace.current = new Pace(read()));
    let id = 0;
    const settle = (wait: number) => {
      window.clearTimeout(id);
      if (wait > 0) id = window.setTimeout(() => settle(p.due(performance.now())), wait);
      setShown((was) => (was.state === p.shown.state && was.assistant === p.shown.assistant ? was : p.shown));
    };
    // from the store itself: two events in one moment make one render, and the first of them would never be seen
    const off = app.store.subscribe(() => settle(p.offer(read(), performance.now())));
    settle(p.offer(read(), performance.now()));
    return () => { off(); window.clearTimeout(id); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [app]);
  // whatever may not wait shows as the orb has it (it also refuses a "Done" that was never seen to start)
  const state = shown.state === "COMPLETED" ? orb.state : shown.state;
  const copy = useMemo(() => phaseCopy({ state, assistant: shown.assistant }, writing), [state, shown.assistant, writing]);
  return { ...copy, state, level: orb.level, writing, tool: shown.assistant?.tool ?? null, hands: shown.assistant?.action?.state ?? null,
    music: state === "IDLE" && Boolean(shown.assistant?.playing),
    agents: state === "ORCHESTRATING" ? shown.assistant?.background.agents ?? 0 : 0 };
}
