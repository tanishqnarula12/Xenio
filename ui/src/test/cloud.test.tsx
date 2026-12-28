import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { CloudPage } from "../cloud/CloudPage";
import { Broken, say, type Said, type Step } from "../cloud/link";
import { Mouth, pieces, timing, voiceFor } from "../cloud/mouth";
import { forget, when } from "../cloud/Chats";
import { phaseOf } from "../cloud/Talk";
import { Talker, WAITS } from "../cloud/talker";
import { opusHead, toWebm, webm } from "../voice/opus";
import type { Recording } from "../voice/audio";
import { digest, letter, mailState, need } from "./fakes";

const you = (n: number, text: string): Said => ({ n, at: Date.now() / 1000, who: "you", text });
const xenio = (n: number, text: string, more: Partial<Said> = {}): Said => ({ n, at: Date.now() / 1000, who: "xenio", text, did: [], links: [], ask: null, letter: "", ...more });

/** XENIO Cloud, as far as the page can tell. ``plan``: what each question gets, one line per step; "cut" breaks the line there. */
class Server {
  messages: Said[] = [];
  live: { heard: string; doing: string; tool: string; words: string } | null = null;
  state = { mail: mailState({ on: true }), mac: false, phones: 1, calendar_problem: "", talk_n: undefined as number | undefined, phone: "", today: { lines: ["Nothing is waiting for you."], events: [] }, reminders: [] as unknown[] };
  asked: [string, unknown][] = [];
  plan: ((Step | "cut")[] | number | "down")[] = [];
  over = (more: Partial<Step> = {}): Step => ({ over: true, heard: "", messages: this.messages, live: null, ...more });
  answer(path: string, _body: unknown): unknown {
    if (path === "/api/state") return this.state;
    if (path === "/api/mail") return this.state.mail;
    if (path === "/api/talk/clear") this.messages = [];
    return { messages: this.messages, live: this.live };
  }
  fetch = async (path: string, init: RequestInit = {}): Promise<Response> => {
    const sound = init.body instanceof Blob, body = init.body ? (sound ? init.body : JSON.parse(String(init.body))) : null;
    this.asked.push([path, body]);
    if (!path.startsWith("/api/talk?") && !(path === "/api/talk" && init.method === "POST")) return new Response(JSON.stringify(this.answer(path, body)), { status: 200 });
    const next = this.plan.shift() ?? [this.over()];
    if (next === "down") throw new TypeError("Failed to fetch");
    if (typeof next === "number") return new Response(JSON.stringify({ error: "say or type something first" }), { status: next });
    const text = new TextEncoder();
    return new Response(new ReadableStream({ async start(line) {
      for (const step of next) {
        await new Promise((r) => setTimeout(r, 1));
        if (init.signal?.aborted) { line.error(new DOMException("x", "AbortError")); return; }
        if (step === "cut") { line.error(new TypeError("network error")); return; }
        const s = JSON.stringify(step) + "\n"; // in two pieces, as a network does
        line.enqueue(text.encode(s.slice(0, 7))); line.enqueue(text.encode(s.slice(7)));
      }
      line.close();
    } }), { status: 200 });
  };
  posts = (path: string) => this.asked.filter(([p]) => p.startsWith(path)).map(([, b]) => b);
}

/** The phone's own voice, without a sound: says when it starts and ends. */
class Voice {
  said: string[] = []; waiting: { text: string; onstart?: () => void; onend?: () => void; onerror?: () => void; lang?: string }[] = []; auto = true; none = false; speaking = false;
  getVoices = () => [{ lang: "en-US", default: false, localService: true, name: "a" }, { lang: "en-IN", default: true, localService: true, name: "b" }, { lang: "hi-IN", default: false, localService: false, name: "c" }];
  speak = (u: (typeof this.waiting)[number]) => { if (!u.text.trim()) return; this.said.push(u.text); if (this.none) return; u.onstart?.(); this.waiting.push(u); if (this.auto) setTimeout(() => this.end(), 1); };
  end() { this.waiting.shift()?.onend?.(); }
  cancel = () => { const all = this.waiting.splice(0); all.forEach((u) => u.onerror?.()); };
}

let server: Server, voice: Voice;
const recorded = (sound: Blob | null | Error): { recorder: Talker["recorder"]; asked: unknown[]; made: Recording[] } => {
  const asked: unknown[] = [], made: Recording[] = [];
  return { asked, made, recorder: async (options) => { asked.push(options); if (sound instanceof Error) throw sound; const one: Recording = { level: () => 0.5, stop: vi.fn(), cancel: vi.fn(), done: Promise.resolve(sound) }; made.push(one); return one; } };
};
beforeEach(() => {
  server = new Server(); voice = new Voice();
  vi.stubGlobal("fetch", vi.fn(server.fetch)); vi.stubGlobal("speechSynthesis", voice);
  vi.stubGlobal("SpeechSynthesisUtterance", class { onstart?: () => void; constructor(public text: string) {} });
  window.scrollTo = vi.fn() as unknown as typeof window.scrollTo;
  WAITS.splice(0, WAITS.length, 1, 1, 1);
});
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); history.replaceState(null, "", "/"); });

describe("asking XENIO Cloud", () => {
  it("hands over every step, however the network cuts the lines", async () => {
    const steps: Step[] = [];
    server.plan = [[{ doing: "", tool: "" }, { doing: "Looking at your calendar", tool: "look_calendar" }, {}, { doing: "", tool: "", words: "Two " }, { more: "things ✓" }, server.over({ heard: "my day" })]];
    const last = await say("my day", false, "k1", (s) => steps.push(s));
    expect(last.heard).toBe("my day");
    expect(steps.map((s) => s.doing ?? s.words ?? s.more ?? "")).toEqual(["", "Looking at your calendar", "", "", "things ✓", ""]);
    expect(server.asked).toEqual([["/api/talk", { text: "my day", spoken: false, key: "k1" }]]);
  });

  it("knows a broken line from a question that cannot be answered", async () => {
    server.plan = ["down", [{ doing: "" }, "cut"], [{ doing: "" }], 503, 422];
    for (let i = 0; i < 4; i++) await expect(say("x", false, "k", () => undefined)).rejects.toBeInstanceOf(Broken);
    await expect(say("x", false, "k", () => undefined)).rejects.toThrow("say or type something first");
  });
});

describe("a talk", () => {
  it("shows what it does, then the answer, and tells the page that something changed", async () => {
    const changed = vi.fn(), t = new Talker(new Mouth(), changed), seen: string[] = [];
    t.subscribe(() => { const n = t.get(); seen.push([n.phase, n.doing || n.words, n.steps.join("+")].filter(Boolean).join(": ")); });
    server.messages = [you(1, "gym on saturday"), xenio(2, "Gym is in.", { did: ["In your calendar: Gym"] })];
    server.plan = [[{ doing: "", tool: "" }, { doing: "Looking at your calendar", tool: "look_calendar" }, { doing: "", tool: "" }, { doing: "Putting it in your calendar", tool: "add_to_calendar" }, { doing: "", tool: "", words: "Gym " }, { more: "is in." }, server.over()]];
    await t.type("  gym on saturday ");
    expect(seen).toContain("working: Putting it in your calendar: Looking at your calendar");
    expect(seen).toContain("working: Gym is in.: Looking at your calendar+Putting it in your calendar");
    expect(t.get()).toMatchObject({ phase: "idle", fresh: 2, words: "", steps: [], error: null });
    expect(changed).toHaveBeenCalledTimes(1);
    expect(voice.said).toEqual([]); // typed: nobody asked for a voice
    expect(t.level()).toBeGreaterThan(0); // the words that have just come move the figure
  });

  it("asks again with the same name when the line breaks, so it is never two questions", async () => {
    const t = new Talker(new Mouth()), weak: boolean[] = [];
    t.subscribe(() => weak.push(t.get().weak));
    server.messages = [you(1, "x"), xenio(2, "Yes.")];
    server.plan = ["down", [{ doing: "Searching the web", tool: "search_web" }, "cut"], [{ doing: "Searching the web", tool: "search_web" }, server.over()]];
    await t.type("x");
    const names = server.posts("/api/talk").map((b) => (b as { key: string }).key);
    expect(names).toHaveLength(3);
    expect(new Set(names).size).toBe(1);
    expect(weak).toContain(true);
    expect(t.get()).toMatchObject({ phase: "idle", weak: false, fresh: 2 });
    server.plan = ["down", "down", "down", "down"];
    await t.type("y");
    expect(t.get()).toMatchObject({ phase: "idle", error: expect.stringContaining("Tailscale") });
  });

  it("listens, sends the small recording, and reads the answer aloud", async () => {
    const mouth = new Mouth(), t = new Talker(mouth), phases: string[] = [], { recorder, asked } = recorded(new Blob(["sound"], { type: "audio/webm" }));
    t.recorder = recorder;
    t.subscribe(() => { if (phases.at(-1) !== t.get().phase) phases.push(t.get().phase); });
    server.messages = [you(1, "How is my day?"), xenio(2, "One lecture at 4. Nothing else.")];
    server.plan = [[{ doing: "Listening to it", tool: "hear" }, { heard: "How is my day?", doing: "", tool: "" }, server.over({ heard: "How is my day?" })]];
    await t.listen();
    expect(asked).toEqual([{ small: true }]);
    expect(server.asked[0]![0]).toMatch(/^\/api\/talk\?key=\w+$/);
    expect((server.asked[0]![1] as Blob).type).toBe("audio/webm");
    expect(phases).toEqual(["listening", "sending", "working", "speaking", "idle"]);
    expect(voice.said.join(" ")).toBe("One lecture at 4. Nothing else.");
  });

  it("listens for your answer when it asked you something, and is quiet when you say nothing", async () => {
    const t = new Talker(new Mouth()), { recorder, asked } = recorded(new Blob(["s"], { type: "audio/webm" }));
    t.recorder = (o) => (o?.noSpeechSeconds ? recorded(new Error("Nothing was heard.")).recorder(o).finally(() => asked.push(o)) : recorder(o));
    server.messages = [you(1, "take it out"), xenio(2, "Shall I take the dentist out?")];
    server.plan = [[{ heard: "take it out" }, server.over()]];
    await t.listen();
    await waitFor(() => expect(asked).toHaveLength(2));
    expect(asked[1]).toMatchObject({ noSpeechSeconds: 6 });
    await waitFor(() => expect(t.get()).toMatchObject({ phase: "idle", error: null }));
  });

  it("does not go on listening when you stopped its voice", async () => {
    voice.auto = false;
    const t = new Talker(new Mouth()), { recorder, asked } = recorded(new Blob(["s"], { type: "audio/webm" }));
    t.recorder = recorder;
    server.messages = [you(1, "x"), xenio(2, "Really?")];
    server.plan = [[server.over()]];
    const over = t.listen();
    await waitFor(() => expect(t.get().phase).toBe("speaking"));
    t.press();
    await over;
    await new Promise((r) => setTimeout(r, 300));
    expect(t.get().phase).toBe("idle");
    expect(asked).toHaveLength(1);
  });

  it("says when nothing could be heard, and when the microphone is closed to it", async () => {
    const t = new Talker(new Mouth());
    t.recorder = recorded(new Blob(["s"], { type: "audio/webm" })).recorder;
    server.plan = [[{ doing: "Listening to it", tool: "hear" }, server.over({ unheard: "I heard nothing" })]];
    await t.listen();
    expect(t.get()).toMatchObject({ phase: "idle", error: "I heard nothing." });
    t.recorder = recorded(new Error("Microphone access is blocked.")).recorder;
    await t.listen();
    expect(t.get().error).toBe("Microphone access is blocked.");
    t.recorder = recorded(null).recorder; // stopped before a word was said
    await t.listen();
    expect(t.get()).toMatchObject({ phase: "idle", error: null });
  });

  it("stops here and there, and shows what was done already", async () => {
    const t = new Talker(new Mouth());
    let go = () => undefined as void;
    const wait = new Promise<void>((r) => { go = r; });
    vi.stubGlobal("fetch", vi.fn(async (path: string, init: RequestInit = {}) => {
      if (path !== "/api/talk") return server.fetch(path, init);
      server.asked.push([path, null]);
      return new Response(new ReadableStream({ async start(line) { line.enqueue(new TextEncoder().encode('{"doing":"Putting it in your calendar","tool":"add_to_calendar"}\n')); await wait; line.close(); } }));
    }));
    const over = t.type("gym on saturday");
    await waitFor(() => expect(t.get().doing).toBe("Putting it in your calendar"));
    server.messages = [you(1, "gym on saturday"), xenio(2, "I stopped. This was done already.", { did: ["In your calendar: Gym"] })];
    t.press();
    expect(t.get().phase).toBe("idle");
    await waitFor(() => expect(t.get()).toMatchObject({ phase: "idle", fresh: 2 }));
    expect(server.asked.at(-1)![0]).toBe("/api/talk/stop");
    go(); await over;
    expect(server.posts("/api/talk").length).toBe(2); // not asked again
  });

  it("finds its way back into an answer when the page was closed in the middle of it", async () => {
    vi.useFakeTimers();
    const t = new Talker(new Mouth());
    server.messages = [you(1, "trains?")];
    server.live = { heard: "trains?", doing: "Searching the web", tool: "search_web", words: "" };
    const over = t.load();
    await vi.advanceTimersByTimeAsync(10);
    expect(t.get()).toMatchObject({ phase: "working", doing: "Searching the web" });
    server.messages = [...server.messages, xenio(2, "At 17:50.")]; server.live = null;
    await vi.advanceTimersByTimeAsync(1300);
    await over;
    expect(t.get()).toMatchObject({ phase: "idle", fresh: 2, doing: "" });
  });

  it("puts an answer that you missed on the screen, but not one from this morning", async () => {
    server.messages = [you(1, "x"), xenio(2, "Yes.")];
    const t = new Talker(new Mouth());
    await t.load();
    expect(t.get().fresh).toBe(2);
    server.messages = [you(1, "x"), { ...xenio(2, "Yes."), at: Date.now() / 1000 - 7200 }];
    const later = new Talker(new Mouth());
    await later.load();
    expect(later.get()).toMatchObject({ fresh: 0, messages: server.messages });
  });
});

describe("the phone's own voice", () => {
  it("fits the words", () => {
    const voices = voice.getVoices();
    expect(voiceFor("Your day is free.", voices, "en-US").voice?.lang).toBe("en-US");
    expect(voiceFor("Your day is free.", voices, "de-DE").voice?.lang).toBe("en-IN");
    expect(voiceFor("आपका दिन खाली है।", voices).voice?.lang).toBe("hi-IN");
    expect(voiceFor("Der Zug ist nicht voll und fährt um vier.", voices)).toEqual({ lang: "de-DE", voice: null });
    expect(voiceFor("Hello", [{ lang: "en_GB", default: false, localService: false }], "fr").lang).toBe("en-GB");
  });

  it("reads in short pieces and loses no word", () => {
    const text = `${"This is a sentence of some length, as they come. ".repeat(12)}Really?`;
    const parts = pieces(text);
    expect(parts.length).toBeGreaterThan(3);
    expect(Math.max(...parts.map((p) => p.length))).toBeLessThan(160);
    expect(parts.join(" ")).toBe(text);
    expect(pieces("  \n ")).toEqual([]);
    expect(timing("a. b")).toEqual([0, 66, 326, 392]);
  });

  it("moves with the words, stops at once, and gives up where there is no voice", async () => {
    voice.auto = false;
    const mouth = new Mouth(), first = mouth.say("Aaaa. Bbbb.");
    expect(mouth.level()).toBe(0.8);
    mouth.stop();
    expect(await first).toBe(true);
    expect(mouth.level()).toBe(0);
    vi.useFakeTimers();
    voice.none = true;
    const none = mouth.say("Hello");
    await vi.advanceTimersByTimeAsync(3600);
    expect(await none).toBe(false);
    vi.stubGlobal("speechSynthesis", undefined);
    expect(mouth.possible).toBe(false);
    expect(await mouth.say("Hello")).toBe(false);
  });
});

describe("the small recording", () => {
  /** The elements of a WebM file: [name, content] each. */
  const read = (b: Uint8Array): [string, Uint8Array][] => {
    const out: [string, Uint8Array][] = [];
    for (let at = 0; at < b.length;) {
      const long = Math.clz32(b[at]!) - 23, name = [...b.slice(at, at + long)].map((x) => x.toString(16).padStart(2, "0")).join("");
      const n = ((b[at + long]! & 0x0f) << 24) | (b[at + long + 1]! << 16) | (b[at + long + 2]! << 8) | b[at + long + 3]!;
      out.push([name, b.slice(at + long + 4, at + long + 4 + n)]);
      at += long + 4 + n;
    }
    return out;
  };

  it("is a WebM file: one Opus track, a new cluster every half minute", async () => {
    const packets = Array.from({ length: 2000 }, (_, i) => ({ at: i * 20, data: Uint8Array.from([i % 256, 7]) }));
    const file = webm(packets);
    expect(file.type).toBe("audio/webm");
    const top = read(new Uint8Array(await file.arrayBuffer()));
    expect(top.map(([name]) => name)).toEqual(["1a45dfa3", "18538067"]);
    const inside = read(top[1]![1]), clusters = inside.filter(([name]) => name === "1f43b675");
    expect(inside.map(([name]) => name)).toEqual(["1549a966", "1654ae6b", "1f43b675", "1f43b675"]);
    expect(new TextDecoder("latin1").decode(inside[1]![1])).toContain("A_OPUS");
    expect(new TextDecoder("latin1").decode(inside[1]![1])).toContain("OpusHead");
    const blocks = clusters.map(([, c]) => read(c));
    expect(blocks.map((b) => [...b[0]![1]])).toEqual([[0], [0x75, 0x30]]); // the second begins at 30,000 ms
    expect(blocks[0]!.length + blocks[1]!.length - 2).toBe(2000);
    expect([...blocks[0]![2]![1]]).toEqual([0x81, 0, 20, 0x80, 1, 7]);
    expect([...blocks[1]![1]![1]]).toEqual([0x81, 0, 0, 0x80, 1500 % 256, 7]);
  });

  it("is left alone where the browser cannot make one, or fails at it", async () => {
    const pcm = new Int16Array(40_000).fill(100);
    expect(await toWebm(pcm)).toBeNull();
    const made: { n: number; at: number }[] = [];
    class Data { constructor(readonly init: { numberOfFrames: number; timestamp: number }) {} close() {} }
    class Encoder {
      static isConfigSupported = async () => ({ supported: true });
      static broken = false;
      state = "configured";
      constructor(readonly on: { output: (chunk: unknown, more: unknown) => void; error: (e: Error) => void }) {}
      configure() {}
      encode(d: Data) { made.push({ n: d.init.numberOfFrames, at: d.init.timestamp }); if (Encoder.broken) this.on.error(new Error("no")); else this.on.output({ byteLength: 3, timestamp: d.init.timestamp, copyTo: (b: Uint8Array) => b.set([1, 2, 3]) }, { decoderConfig: { description: opusHead(120).buffer } }); }
      flush = async () => { if (Encoder.broken) await new Promise(() => undefined); };
      close() { this.state = "closed"; }
    }
    vi.stubGlobal("AudioData", Data); vi.stubGlobal("AudioEncoder", Encoder);
    const file = await toWebm(pcm);
    expect(made).toEqual([{ n: 16000, at: 0 }, { n: 16000, at: 1e6 }, { n: 8000, at: 2e6 }]);
    expect(file!.size).toBeLessThan(400);
    Encoder.broken = true;
    expect(await toWebm(pcm)).toBeNull();
  });
});

describe("the page", () => {
  const type = async (text: string) => {
    fireEvent.click(await screen.findByRole("button", { name: "Type" }));
    fireEvent.change(screen.getByRole("textbox", { name: "Tell XENIO" }), { target: { value: text } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
  };
  const answers = (...messages: Said[]) => { server.messages = messages; server.plan.push([{ doing: "", tool: "" }, server.over()]); };

  it("greets you, says that the Mac is away, and has three things to press", async () => {
    render(<CloudPage />);
    expect(await screen.findByText("Your Mac is away, I am here.")).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Ready");
    for (const name of ["Type", "Talk to XENIO", "Today"]) expect(screen.getByRole("button", { name })).toBeEnabled();
  });

  it("shows the answer, what was done and where it read that; a bad link is left out", async () => {
    render(<CloudPage />);
    answers(you(1, "gym?"), xenio(2, "Gym is in.", { did: ["In your calendar: Gym, Saturday at 7 PM"], links: [{ title: "Trains", url: "https://trains.example/a" }, { title: "Bad", url: "javascript:alert(1)" }] }));
    await type("gym on saturday at 7 pm");
    expect(await screen.findByText("Gym is in.")).toBeInTheDocument();
    expect(within(screen.getByRole("list", { name: "Done" })).getByText("In your calendar: Gym, Saturday at 7 PM")).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Done");
    expect(within(screen.getByRole("list", { name: "Where it read that" })).getAllByRole("link").map((a) => a.getAttribute("href"))).toEqual(["https://trains.example/a"]);
    expect(server.posts("/api/talk")).toContainEqual(expect.objectContaining({ text: "gym on saturday at 7 pm", spoken: false }));
    expect(window.scrollTo).toHaveBeenCalledWith({ top: 0, behavior: "smooth" });
  });

  it("asks before it takes something out, and does what you press", async () => {
    render(<CloudPage />);
    answers(you(1, "take the dentist out"), xenio(2, "Shall I?", { ask: { id: "Q1", text: "Take “Dentist” out of your calendar?", yes: "Take it out" } }));
    await type("take the dentist out");
    const ask = await screen.findByRole("group", { name: "XENIO asks you" });
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Your call");
    server.messages = [...server.messages.map((m) => ({ ...m, ask: null })), xenio(3, "It is out.", { did: ["Out of your calendar: Dentist"] })];
    fireEvent.click(within(ask).getByRole("button", { name: "Take it out" }));
    expect(await screen.findByText("It is out.")).toBeInTheDocument();
    expect(server.posts("/api/talk/answer")).toEqual([{ id: "Q1", yes: true }]);
    expect(screen.queryByRole("group", { name: "XENIO asks you" })).toBeNull();
  });

  it("puts the letter that it wrote under its words, with Send, and says when it is gone", async () => {
    render(<CloudPage />);
    await screen.findByText("Your Mac is away, I am here.");
    server.state = { ...server.state, mail: mailState({ on: true, waiting: [letter({ id: "L7", body: "Hi Asha,\n\nYes.\n\nSam" })] }) };
    answers(you(1, "tell asha yes"), xenio(2, "It is written.", { letter: "L7" }));
    await type("tell asha yes");
    const home = (await screen.findByText("It is written.")).closest("section")!;
    await waitFor(() => expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Ready to send"));
    server.state = { ...server.state, mail: mailState({ on: true, done: [letter({ id: "L7", state: "sent", sent: 1010 })] }) };
    fireEvent.click(within(home).getByRole("button", { name: "Send" }));
    expect(await screen.findByText("Sent to asha@example.org")).toBeInTheDocument();
    expect(server.posts("/api/mail")).toEqual([expect.objectContaining({ op: "send", id: "L7" })]);
  });

  it("keeps the conversation behind one press; going back closes it, and a new chat leaves the old one in the list", async () => {
    server.state.talk_n = 2;
    server.messages = [you(1, "How is my day?"), xenio(2, "One lecture.", { letter: "L1" })];
    server.state.mail = mailState({ on: true, waiting: [letter()] });
    render(<CloudPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Chat" }));
    act(() => { window.dispatchEvent(new HashChangeEvent("hashchange")); });
    const sheet = await screen.findByRole("dialog", { name: "Chat" });
    expect(await within(sheet).findByText("How is my day?")).toBeInTheDocument();
    expect(within(sheet).getByRole("button", { name: "Read the letter" })).toBeInTheDocument();
    fireEvent.click(within(sheet).getByRole("button", { name: "New chat" }));
    expect(await within(sheet).findByText(/Nothing yet/)).toBeInTheDocument();
    expect(within(sheet).getByRole("button", { name: "New chat" })).toBeDisabled();
    fireEvent.click(within(sheet).getByRole("button", { name: "Earlier chats" }));
    expect(await screen.findByRole("heading", { name: "Chats" })).toBeInTheDocument();
    history.replaceState(null, "", "/"); act(() => { window.dispatchEvent(new HashChangeEvent("hashchange")); });
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("has your chats in three parts, and searches in all of them", async () => {
    const at = Date.now() / 1000, row = { at, pinned: false, n: 2, text: "words" };
    const all = [{ ...row, id: "chat_1", title: "Trip to Goa" }, { ...row, id: "chat_2", title: "Open the reel", kind: "reflex" }, { ...row, id: "chat_3", title: "Reply to Sam", kind: "phantom" }, { ...row, id: "chat_4", title: "Evening call, Sun 27 Dec", kind: "evening" }];
    const answer = server.answer.bind(server);
    server.answer = (path, body) => (path === "/api/chats" ? { chats: all } : answer(path, body));
    render(<CloudPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Menu" }));
    fireEvent.click(await screen.findByRole("link", { name: "Chats" }));
    expect(await screen.findByText("Trip to Goa")).toBeInTheDocument();
    expect(screen.queryByText("Open the reel")).toBeNull();
    fireEvent.click(screen.getByRole("tab", { name: "Reflex" }));
    expect(screen.getByText("Open the reel")).toBeInTheDocument();
    expect(screen.getByText("Reply to Sam")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: "Evening" }));
    expect(screen.getByText("Evening call, Sun 27 Dec")).toBeInTheDocument();
    expect(screen.queryByText("Reply to Sam")).toBeNull();
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "words" } });
    await waitFor(() => expect(screen.getByRole("link", { name: /Goa/ })).toBeInTheDocument());
    expect(screen.queryByRole("tab")).toBeNull();
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "" } });
    fireEvent.click(await screen.findByRole("tab", { name: "Chats" })); // as it was, for the next one
  });

  it("has all your chats: finds one, shows it as it was written, and goes on with it", async () => {
    const at = Date.now() / 1000;
    const goa = { id: "chat_1", title: "Trip to Goa", at: at - 60, pinned: false, n: 2, text: "**Take** the night train" }, exam = { id: "chat_2", title: "Exam", at: at - 40 * 86400, pinned: true, n: 2, text: "On Monday" };
    const answer = server.answer.bind(server);
    server.answer = (path, body) => {
      const b = body as { op?: string; q?: string; id?: string } | null;
      if (path !== "/api/chats") return answer(path, body);
      if (b?.op === "list") return { chats: b.q ? [{ ...goa, text: "…the night train to Goa" }] : [exam, goa] };
      if (b?.op === "read") return { ...goa, messages: [{ who: "you", at, text: "Plan a trip" }, { who: "xenio", at, text: "## Plan\n\n- Take the **night train**\n\n```images\nGoa beach\n```" }] };
      return { messages: [], live: null, about: { id: "chat_1", title: "Trip to Goa" } };
    };
    render(<CloudPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Menu" }));
    fireEvent.click(await screen.findByRole("link", { name: "Chats" }));
    expect(await screen.findByRole("region", { name: "Pinned" })).toHaveTextContent("Exam");
    expect(screen.getByRole("region", { name: "Today" })).toHaveTextContent("Take the night train");
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "night train" } });
    await waitFor(() => expect(screen.queryByText("Exam")).toBeNull());
    expect(screen.getByText("night train").tagName).toBe("MARK");
    fireEvent.click(screen.getByRole("link", { name: /Trip to Goa/ }));
    expect(await screen.findByRole("heading", { name: "Trip to Goa", level: 1 })).toBeInTheDocument();
    expect(await screen.findByRole("heading", { name: "Plan" })).toBeInTheDocument();
    expect(screen.getByText("night train").tagName).toBe("STRONG");
    expect(screen.getByText(/open this chat on your Mac/)).toBeInTheDocument();
    server.plan = [[server.over({ messages: [you(3, "What does it cost?"), xenio(4, "900 rupees.")], about: { id: "chat_1", title: "Trip to Goa" } })]];
    fireEvent.change(screen.getByRole("textbox", { name: "Go on with this chat" }), { target: { value: "What does it cost?" } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    const sheet = await screen.findByRole("dialog", { name: "Chat" });
    expect(await within(sheet).findByText("900 rupees.")).toBeInTheDocument();
    expect(within(sheet).getByRole("button", { name: "Going on with Trip to Goa" })).toBeInTheDocument();
    expect(server.posts("/api/chats").filter((b) => (b as { op: string }).op === "carry")).toEqual([{ op: "carry", id: "chat_1" }]);
  });

  it("says when the chats could not be fetched, and tries again", async () => {
    forget();
    const fetch = server.fetch;
    let down = true;
    vi.stubGlobal("fetch", vi.fn(async (path: string, init: RequestInit = {}) => { if (path === "/api/chats" && down) throw new TypeError("x"); return path === "/api/chats" ? new Response(JSON.stringify({ chats: [] })) : fetch(path, init); }));
    history.replaceState(null, "", "/#chats");
    render(<CloudPage />);
    const said = await screen.findByRole("alert");
    down = false;
    fireEvent.click(within(said).getByRole("button", { name: "Try again" }));
    expect(await screen.findByText(/No chats yet/)).toBeInTheDocument();
    history.replaceState(null, "", "/");
  });

  it("brings you to your Mac when that is on", async () => {
    server.state = { ...server.state, mac: true, phone: "https://mac.tail1.ts.net/" };
    render(<CloudPage />);
    fireEvent.click(screen.getByRole("button", { name: "Menu" }));
    expect(await screen.findByRole("link", { name: /^My Mac\s*On\./ })).toHaveAttribute("href", "https://mac.tail1.ts.net/"); // in a browser: its own page
  });

  it("opens your Mac inside the app: on the first screen and in the menu", async () => {
    const native = { ready: vi.fn(), voices: () => "en-IN", say: vi.fn(), hush: vi.fn(), wake: vi.fn(), mac: vi.fn(), info: () => "{}" };
    vi.stubGlobal("XenioApp", native);
    server.state = { ...server.state, mac: false, phone: "https://mac.tail1.ts.net/" };
    render(<CloudPage />);
    fireEvent.click(await screen.findByRole("button", { name: "My Mac, it is away" }));
    fireEvent.click(screen.getByRole("button", { name: "Menu" }));
    fireEvent.click(await screen.findByRole("button", { name: /^My Mac\s*Away/ }));
    expect(native.mac.mock.calls).toEqual([["https://mac.tail1.ts.net/", ""], ["https://mac.tail1.ts.net/", ""]]);
    delete (window as { xenioApp?: unknown }).xenioApp;
  });

  it("has only XENIO on the first screen, and the rest behind its menu", async () => {
    server.state.mail = mailState({ on: true, waiting: [letter()] });
    server.state.reminders = [{ id: "C1", text: "Call home", at: Date.now() / 1000 + 600, home: "cloud", once: true }];
    render(<CloudPage />);
    await screen.findByText("Your Mac is away, I am here.");
    expect(screen.queryByText("Call home")).toBeNull();
    expect(screen.queryByRole("button", { name: "Send" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Menu" }));
    expect(await screen.findByRole("heading", { name: "Menu" })).toBeInTheDocument();
    expect(screen.getByLabelText("1 waiting for your yes")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("link", { name: "Reminders" }));
    expect(await screen.findByText("Call home")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Back" }));
    expect(await screen.findByRole("heading", { name: "Menu" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Back" }));
    await waitFor(() => expect(location.hash).toBe(""));
    expect(await screen.findByRole("button", { name: "Menu" })).toBeInTheDocument();
  });

  it("goes home from a place that was opened by its address", async () => {
    history.replaceState(null, "", "/#reminders");
    render(<CloudPage />);
    expect(await screen.findByText(/No reminders/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Back" }));
    await waitFor(() => expect(location.hash).toBe(""));
  });

  it("counts what needs you on the Today button", async () => {
    server.state.mail = mailState({ on: true, waiting: [letter()], digest: digest({ needs: [need({ id: "L1" }), need({ kind: "todo", do: "seen", id: "m1", title: "Send your transcript" })] }) });
    render(<CloudPage />);
    expect(await screen.findByRole("button", { name: "Today, 2 for you" })).toBeInTheDocument();
  });

  it("does not let you talk into nothing when the server is gone", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("x"); }));
    render(<CloudPage />);
    expect(await screen.findByText(/Is Tailscale on/)).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Not connected");
    expect(screen.getByRole("button", { name: "Talk to XENIO" })).toBeDisabled();
  });
});

it("has a face for everything it does", () => {
  const now = { phase: "idle", messages: [], about: null, heard: "", doing: "", tool: "", steps: [], words: "", error: null, weak: false, fresh: 0 } as Parameters<typeof phaseOf>[0];
  const face = (more: Partial<typeof now>, yours = "", away = false, done = false) => Object.values(phaseOf({ ...now, ...more }, yours, away, done)).join(" ");
  expect(face({})).toBe("IDLE Ready");
  expect(face({ phase: "listening" })).toBe("LISTENING Listening");
  expect(face({ phase: "speaking" })).toBe("SPEAKING Speaking");
  expect(face({ phase: "sending" })).toBe("PROCESSING One moment");
  expect(face({ phase: "sending", weak: true })).toBe("CONNECTING Trying again");
  expect(face({ phase: "working" })).toBe("THINKING Thinking");
  expect(face({ phase: "working", words: "Gym" })).toBe("THINKING Writing");
  expect(face({ phase: "working", doing: "Searching the web", tool: "search_web" })).toBe("SEARCHING Searching the web");
  expect(face({ phase: "working", doing: "Putting it in your calendar", tool: "add_to_calendar" })).toBe("EXECUTING Putting it in your calendar");
  expect(face({ error: "x" })).toBe("ERROR That did not work");
  expect(face({}, "Your call")).toBe("WAITING_APPROVAL Your call");
  expect(face({}, "", true)).toBe("DISCONNECTED Not connected");
  expect(face({}, "", false, true)).toBe("COMPLETED Done");
});

it("puts chats under the day they belong to", () => {
  const now = new Date(2026, 11, 23, 12), at = (y: number, m: number, d: number) => new Date(y, m, d, 23).getTime() / 1000;
  expect([at(2026, 11, 23), at(2026, 11, 22), at(2026, 11, 18), at(2026, 11, 3), at(2025, 4, 3)].map((x) => when(x, now))).toEqual(["Today", "Yesterday", "This week", expect.stringMatching(/^\D+$/), expect.stringContaining("2025")]);
});
