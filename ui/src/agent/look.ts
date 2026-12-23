// What each of XENIO's phases looks like on the agent: which light pattern runs over the figure, and its three colours.
// `key` is always the orb's own colour for that phase (orb/renderer.ts), so the two never disagree; `rim` lights the
// figure from the other side and `spark` is the light of the pattern itself.

import type { OrbState } from "../api/types";
import { lookFor } from "../orb/renderer";

export type RGB = readonly [number, number, number];

/** idle: at rest, looks at the pointer. attentive: leans in as you reach for the talk button. hearing: sound runs in from both ears.
 *  thinking: orbits round the head. research: rings and a sweeping beam. reading: a page's lines go by, its eyes on them.
 *  scanning: a frame and a line of light (it looks at your screen). acting: places are aimed at and pressed. coding: columns
 *  of signs fall. making: ribbons of colour wind up. music: bars stand round it. plan: the work branches into parts.
 *  sending: one small figure for each agent at work. asking: a halo, eyes on you. speaking: the voice leaves the mouth as a
 *  ribbon. loading: a comet circles overhead. done: a ring of light. error: slices slip. asleep: head down, dimmed. */
export type Figure = "idle" | "attentive" | "hearing" | "thinking" | "research" | "reading" | "scanning" | "asking" | "plan"
  | "acting" | "coding" | "making" | "music" | "sending" | "speaking" | "loading" | "done" | "error" | "asleep";

export interface AgentLook {
  figure: Figure;
  key: RGB;
  rim: RGB;
  spark: RGB;
  /** agents at work in the background, one small figure each */
  crew?: number;
}

const PHASES: Record<OrbState, { figure: Figure; rim: RGB; spark: RGB }> = {
  DISCONNECTED: { figure: "asleep", rim: [70, 76, 92], spark: [130, 138, 155] },
  CONNECTING: { figure: "loading", rim: [84, 98, 190], spark: [150, 190, 255] },
  INITIALIZING: { figure: "loading", rim: [110, 96, 230], spark: [139, 226, 255] },
  IDLE: { figure: "idle", rim: [138, 104, 255], spark: [120, 232, 255] },
  LISTENING: { figure: "hearing", rim: [255, 116, 92], spark: [255, 196, 92] },
  PROCESSING: { figure: "thinking", rim: [72, 124, 255], spark: [150, 232, 255] },
  THINKING: { figure: "thinking", rim: [172, 82, 255], spark: [255, 132, 222] },
  SEARCHING: { figure: "research", rim: [40, 116, 255], spark: [112, 246, 200] },
  PLANNING: { figure: "plan", rim: [112, 98, 255], spark: [214, 172, 255] },
  ORCHESTRATING: { figure: "sending", rim: [160, 110, 255], spark: [110, 246, 190] },
  EXECUTING: { figure: "acting", rim: [48, 84, 255], spark: [92, 240, 255] },
  SPEAKING: { figure: "speaking", rim: [255, 78, 158], spark: [255, 170, 84] },
  WAITING_APPROVAL: { figure: "asking", rim: [255, 104, 52], spark: [255, 226, 130] },
  PAUSED: { figure: "asleep", rim: [84, 90, 116], spark: [150, 158, 176] },
  COMPLETED: { figure: "done", rim: [40, 200, 196], spark: [176, 255, 206] },
  ERROR: { figure: "error", rim: [255, 44, 110], spark: [255, 176, 140] },
};

/** What a tool looks like, where it is not its phase's usual figure; a figure's own two lights beside the phase's colour. */
const BY_TOOL: [RegExp, Figure][] = [
  [/look_at_screen|find_ui|vision|browser_snapshot|^looking at the screen/i, "scanning"],
  [/xenio_media|music|spotify/i, "music"],
  [/terminal|execute_code|process|patch|write_file|xenio_install/i, "coding"],
  [/xenio_image|xenio_teach|xenio_resume|image_generat|write_email/i, "making"],
  [/read|extract|calendar|briefing|skill|session_search|profile|memory/i, "reading"],
];
const LIGHTS: Partial<Record<Figure, { rim: RGB; spark: RGB }>> = {
  reading: { rim: [44, 128, 255], spark: [255, 218, 132] },
  scanning: { rim: [88, 92, 255], spark: [176, 255, 120] },
  coding: { rim: [16, 150, 120], spark: [116, 255, 156] },
  making: { rim: [255, 72, 190], spark: [255, 204, 92] },
  music: { rim: [255, 84, 150], spark: [124, 226, 255] },
};
const WORK: Partial<Record<Figure, OrbState>> = { music: "EXECUTING", coding: "EXECUTING", making: "EXECUTING", reading: "SEARCHING" };

export interface Now {
  /** the tool it is using */
  tool?: string | null;
  /** what its hands are doing inside that tool (looking, acting, verifying) */
  hands?: string | null;
  /** the answer's words are arriving: it says them in its thinking colours */
  writing?: boolean;
  /** the user is about to talk to it */
  near?: boolean;
  /** agents at work */
  agents?: number;
  /** a song is playing on the Mac */
  music?: boolean;
}

/** The agent's look for a phase, by what it is really doing in it. */
export function agentLook(state: OrbState, now: Now = {}): AgentLook {
  const phase = PHASES[state];
  let figure = phase.figure;
  if (state === "SEARCHING" || state === "EXECUTING") {
    const found = now.tool ? BY_TOOL.find(([words]) => words.test(now.tool!))?.[1] : undefined;
    if (now.hands === "looking" || now.hands === "verifying") figure = "scanning";
    else if (found && (WORK[found] ?? state) === state) figure = found;
  } else if ((state === "THINKING" || state === "PROCESSING") && now.writing) figure = "speaking";
  else if (state === "IDLE" && now.near) figure = "attentive";
  else if (state === "IDLE" && now.music) figure = "music";
  return { figure, key: lookFor(state).color, ...(LIGHTS[figure] ?? { rim: phase.rim, spark: phase.spark }), ...(now.agents ? { crew: now.agents } : {}) };
}
