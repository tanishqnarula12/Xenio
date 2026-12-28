import { act, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AgentEngine } from "../agent/engine";
import { agentLook } from "../agent/look";
import { HOLD_MS, Pace, phaseCopy, type Phase } from "../agent/phase";
import { BANDS, Song } from "../agent/song";
import { latestWords, plainWords } from "../agent/subtitle";
import { Voice } from "../agent/voice";
import type { OrbState } from "../api/types";
import { lookFor } from "../orb/renderer";
import { assistant, FakeApi, renderApp } from "./fakes";

const STATES: OrbState[] = ["DISCONNECTED", "CONNECTING", "INITIALIZING", "IDLE", "LISTENING", "PROCESSING", "THINKING", "SEARCHING",
  "PLANNING", "ORCHESTRATING", "EXECUTING", "SPEAKING", "WAITING_APPROVAL", "COMPLETED", "ERROR", "PAUSED"];

/** Feeds a level for some seconds at 60 frames a second; gives the loudest and the count of syllables felt. */
function hear(voice: Voice, seconds: number, level: (t: number) => number) {
  let top = 0, beats = 0, was = voice.beat;
  for (let t = 0; t < seconds; t += 1 / 60) {
    voice.feed(level(t), 1 / 60);
    top = Math.max(top, voice.loud);
    if (voice.beat > was + 0.3) beats++;
    was = voice.beat;
  }
  return { top, beats };
}
const syllables = (gain: number) => (t: number) => (t % 0.5 < 0.2 ? gain : 0.03);

describe("the agent's look", () => {
  it("wears the orb's colour in every phase, with two others beside it", () => {
    for (const s of STATES) {
      const look = agentLook(s);
      expect([...look.key], s).toEqual([...lookFor(s).color]);
      expect(new Set([look.key, look.rim, look.spark].map(String)).size, s).toBe(3);
    }
  });

  it("listens, thinks and speaks as different figures", () => {
    expect(agentLook("LISTENING").figure).toBe("hearing");
    expect(agentLook("THINKING").figure).toBe("thinking");
    expect(agentLook("THINKING", { writing: true }).figure).toBe("speaking");
    expect(agentLook("SPEAKING").figure).toBe("speaking");
  });

  it("has a figure of its own for each kind of work", () => {
    const works: [OrbState, string, string][] = [["SEARCHING", "web_search", "research"], ["SEARCHING", "xenio_email_read", "reading"],
      ["SEARCHING", "xenio_look_at_screen", "scanning"], ["EXECUTING", "Click Riya", "acting"], ["EXECUTING", "xenio_gui", "acting"],
      ["EXECUTING", "terminal", "coding"], ["EXECUTING", "xenio_image", "making"], ["EXECUTING", "xenio_media", "music"],
      ["EXECUTING", "Looking at the screen", "scanning"], ["PLANNING", "xenio_engineering", "plan"]];
    for (const [state, tool, figure] of works) expect(agentLook(state, { tool }).figure, tool).toBe(figure);
    expect(agentLook("EXECUTING", { tool: "xenio_gui", hands: "looking" }).figure).toBe("scanning");
    expect(agentLook("ORCHESTRATING", { agents: 4 })).toMatchObject({ figure: "sending", crew: 4 });
  });
});

describe("the agent's pace", () => {
  const at = (state: OrbState, tool: string | null = null): Phase => ({ state, assistant: { ...assistant({ state }), tool } });

  it("keeps quick work long enough to be seen, then shows what is true", () => {
    const pace = new Pace(at("THINKING"));
    expect(pace.offer(at("SEARCHING", "read_file"), 1000)).toBe(0);
    expect(pace.offer(at("THINKING"), 1050)).toBe(HOLD_MS - 50);
    expect(pace.shown.state).toBe("SEARCHING");
    pace.due(1000 + HOLD_MS);
    expect(pace.shown.state).toBe("THINKING");
  });

  it("does not lose work that came and went while the one before it showed", () => {
    const pace = new Pace(at("THINKING"));
    pace.offer(at("SEARCHING", "web_search"), 0);
    pace.offer(at("EXECUTING", "terminal"), 100);
    pace.offer(at("THINKING"), 200);
    expect(pace.due(HOLD_MS)).toBe(HOLD_MS);
    expect(pace.shown.state).toBe("EXECUTING");
    expect(pace.due(HOLD_MS * 2)).toBe(0);
    expect(pace.shown.state).toBe("THINKING");
  });

  it("never makes a voice, a question or a failure wait", () => {
    for (const state of ["SPEAKING", "LISTENING", "WAITING_APPROVAL", "ERROR", "PAUSED", "IDLE"] as OrbState[]) {
      const pace = new Pace(at("THINKING"));
      pace.offer(at("SEARCHING", "web_search"), 0);
      pace.offer(at(state), 10);
      expect(pace.shown.state).toBe(state);
    }
  });

  it("moves to the song that is playing while it has nothing else to do", async () => {
    const api = new FakeApi();
    await renderApp(api, "home");
    await screen.findByRole("button", { name: "Speak to XENIO" });
    const say = (over: object) => act(() => api.emit("assistant.state", assistant(over) as unknown as Record<string, unknown>));
    const playing = { app: "Spotify", title: "Blinding Lights", artist: "The Weeknd" };
    const figure = () => document.querySelector(".agent-figure")!.getAttribute("data-figure");
    say({ playing });
    expect(await screen.findByRole("heading", { name: "Blinding Lights" })).toBeInTheDocument();
    expect(screen.getByText("The Weeknd, playing in Spotify")).toBeInTheDocument();
    expect(figure()).toBe("music");
    say({ playing, state: "LISTENING", voice: "listening" });
    expect(figure()).toBe("hearing");
    say({});
    expect(await screen.findByRole("heading", { name: "Ready" })).toBeInTheDocument();
    expect(figure()).toBe("idle");
  });

  it("names the activity itself", () => {
    expect(phaseCopy(at("SEARCHING", "web_search"), false).label).toBe("Searching the web");
    expect(phaseCopy(at("EXECUTING", "Click Riya"), false).label).toBe("Click Riya");
    expect(phaseCopy(at("THINKING"), true).label).toBe("Writing");
  });

  it("shows on Home two events that arrive in one moment", async () => {
    const api = new FakeApi();
    await renderApp(api, "home");
    await screen.findByRole("button", { name: "Speak to XENIO" });
    act(() => {
      for (const [state, tool] of [["THINKING", null], ["SEARCHING", "web_search"], ["THINKING", null]] as const)
        api.emit("assistant.state", { ...assistant({ state, turn: "t1" }), tool } as unknown as Record<string, unknown>);
    });
    expect(await screen.findByRole("heading", { name: "Searching the web" })).toBeInTheDocument();
    expect(document.querySelector(".agent-figure")).toHaveAttribute("data-figure", "research");
    expect(await screen.findByRole("heading", { name: "Thinking" }, { timeout: 2000 })).toBeInTheDocument();
  });
});

describe("the agent's voice", () => {
  it("moves with a quiet voice nearly as much as with a loud one", () => {
    const loud = new Voice(), quiet = new Voice();
    hear(loud, 3, syllables(0.9));
    hear(quiet, 3, syllables(0.22));
    expect(hear(loud, 1, syllables(0.9)).top).toBeGreaterThan(0.8);
    expect(hear(quiet, 1, syllables(0.22)).top).toBeGreaterThan(0.7);
  });

  it("feels each syllable, and is still in silence and in a room's steady hum", () => {
    expect(hear(new Voice(), 3, syllables(0.6)).beats).toBe(6);
    expect(hear(new Voice(), 3, () => 0)).toEqual({ top: 0, beats: 0 });
    const humming = new Voice();
    hear(humming, 8, () => 0.08);
    expect(hear(humming, 1, () => 0.08).top).toBeLessThan(0.1);
  });

  it("answers at once and settles once the voice stops", () => {
    const voice = new Voice();
    expect(hear(voice, 0.1, () => 0.6).top).toBeGreaterThan(0.6);
    hear(voice, 0.6, () => 0);
    expect(voice.loud).toBeLessThan(0.02);
  });
});

describe("the agent's dancing", () => {
  const bands = Array.from({ length: BANDS }, (_, i) => (i < 4 ? 1 : 0.2));
  const run = (song: Song, seconds: number, from: number, sound: boolean) => {
    for (let t = 0; t < seconds; t += 1 / 60) {
      if (sound) song.take(0.8, false, bands, (from + t) * 1000);
      song.feed(1 / 60, (from + t) * 1000);
    }
  };

  it("jumps on a beat and follows the notes of the real song", () => {
    const song = new Song();
    run(song, 1, 0, true);
    expect(song.heard).toBeGreaterThan(0.9);
    expect(song.bands[0]).toBeGreaterThan(0.9);
    expect(song.bands[10]).toBeCloseTo(0.2, 1);
    expect(song.kick).toBeLessThan(0.01);
    song.take(1, true, bands, 1000);
    song.feed(1 / 60, 1000);
    expect(song.kick).toBe(1);
    run(song, 0.5, 1, true);
    expect(song.kick).toBeLessThan(0.1);
  });

  it("goes quiet when the song can no longer be heard", () => {
    const song = new Song();
    run(song, 1, 0, true);
    run(song, 4, 1, false);
    expect(song.heard).toBeLessThan(0.01);
    expect(song.pump).toBeLessThan(0.01);
  });

  it("listens only while a song plays and Home is open", async () => {
    const asked: boolean[] = [];
    (window as unknown as { webkit?: object }).webkit = { messageHandlers: { xenioMusic: { postMessage: (on: boolean) => asked.push(on) } } };
    try {
      const api = new FakeApi();
      await renderApp(api, "home");
      await screen.findByRole("button", { name: "Speak to XENIO" });
      expect(asked).toEqual([]);
      const say = (over: object) => act(() => api.emit("assistant.state", assistant(over) as unknown as Record<string, unknown>));
      say({ playing: { app: "Spotify", title: "A", artist: "B" } });
      await waitFor(() => expect(asked).toEqual([true]));
      expect(window.xenioMusic).toBeTypeOf("function");
      say({});
      await waitFor(() => expect(asked).toEqual([true, false]));
      expect(window.xenioMusic).toBeUndefined();
    } finally {
      delete (window as unknown as { webkit?: object }).webkit;
    }
  });
});

describe("the subtitle", () => {
  it("is words, without the writing's marks, and only the newest of them", () => {
    expect(plainWords("## Hi\n\n**Bold** and `code`")).not.toMatch(/[#*`]/);
    const long = Array.from({ length: 200 }, (_, i) => `word${i}`).join(" ");
    expect(latestWords(long)).toContain("word199");
    expect(latestWords(long)).not.toContain("word0 ");
  });

  it("shows what you say, then what XENIO says, on Home", async () => {
    const api = new FakeApi();
    await renderApp(api, "home");
    await screen.findByRole("button", { name: "Speak to XENIO" });
    act(() => api.emit("assistant.state", assistant({ state: "LISTENING", voice: "listening", heard: "open my notes" }) as unknown as Record<string, unknown>));
    expect(await screen.findByText("open my notes")).toBeInTheDocument();
    expect(screen.getByRole("img", { name: /XENIO: Listening/ })).toHaveAttribute("data-figure", "hearing");
    act(() => {
      api.emit("assistant.state", assistant({ state: "SPEAKING", voice: "speaking" }) as unknown as Record<string, unknown>);
      api.emit("chat.done", { id: "t1-a", turn: "t1", role: "assistant", text: "Your notes are **open**.", ok: true, actions: [], sources: [], at: "" });
    });
    expect(await screen.findByText("Your notes are open.")).toBeInTheDocument();
    await waitFor(() => expect(document.querySelector(".agent-figure")).toHaveAttribute("data-figure", "speaking"));
  });
});

describe("the glass buttons", () => {
  it("keep their names, and their glass says nothing to a screen reader", async () => {
    await renderApp(new FakeApi(), "home");
    for (const el of [await screen.findByRole("button", { name: "Speak to XENIO" }), screen.getByRole("button", { name: "Pause XENIO" }),
      screen.getByRole("link", { name: "Open the chat" })]) {
      expect(el).toHaveClass("glass");
      for (const part of ["lens", "rim"]) expect(el.querySelector(`.glass__${part}`)).toHaveAttribute("aria-hidden", "true");
    }
  });
});

describe("the talk button", () => {
  it("shows the live voice while one is heard, and an icon the rest of the time", async () => {
    const api = new FakeApi();
    await renderApp(api, "home");
    const talk = await screen.findByRole("button", { name: "Speak to XENIO" });
    expect(talk.querySelector(".voice-bars")).toBeNull();
    act(() => api.emit("assistant.state", assistant({ state: "LISTENING", voice: "listening" }) as unknown as Record<string, unknown>));
    expect((await screen.findByRole("button", { name: "Stop listening and send" })).querySelectorAll(".voice-bars i")).toHaveLength(5);
    act(() => api.emit("assistant.state", assistant({ state: "THINKING", turn: "t1" }) as unknown as Record<string, unknown>));
    expect((await screen.findByRole("button", { name: "Stop XENIO" })).querySelector(".voice-bars")).toBeNull();
  });
});

/** 2026-12-27: at Ultra the grains of the figure fall into line (shader.ts, uOrder). */
describe("the figure at Ultra", () => {
  afterEach(() => { vi.restoreAllMocks(); });

  it("stands in line on Home at Ultra only, and follows the slider", async () => {
    const settled: boolean[] = [];
    const engine = new Proxy({}, { get: (_t, key) => (key === "settle" ? (on: boolean) => settled.push(on) : () => undefined) });
    vi.spyOn(AgentEngine, "create").mockReturnValue(engine as AgentEngine);
    const api = new FakeApi();
    await renderApp(api, "home");
    await waitFor(() => expect(api.models).toHaveBeenCalled());
    expect(settled.at(-1)).toBe(false);
    await api.chooseEffort("ultra");
    act(() => api.emit("effort.changed", { effort: "ultra" }));
    await waitFor(() => expect(settled.at(-1)).toBe(true));
    await api.chooseEffort("low");
    act(() => api.emit("effort.changed", { effort: "low" }));
    await waitFor(() => expect(settled.at(-1)).toBe(false));
  });
});
