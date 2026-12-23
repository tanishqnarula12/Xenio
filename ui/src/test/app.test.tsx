// XENIO Cloud's page inside XENIO's own Android app (native/phone): the phone's voice, the app's settings, and what was touched outside.
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { appRecorder, lendVoice, meetApp, type AppInfo } from "../cloud/app";
import { CloudPage } from "../cloud/CloudPage";
import { Mouth } from "../cloud/mouth";
import { Talker } from "../cloud/talker";
import { mailState } from "./fakes";

const all: AppInfo = { version: "1.0.7", id: "abcdefgh1234", loud: true, earphones: false, night: true, calls: true, notes: true, full: true, battery: true, joined: true, why: "" };
let info: AppInfo, native: Record<string, ReturnType<typeof vi.fn>>, posted: [string, unknown][], app: boolean;
const phones = { apps: [{ id: all.id, name: "Pixel" }], others: 1, alone: false };

beforeEach(() => {
  info = { ...all }; posted = []; app = false;
  native = { ready: vi.fn(), voices: vi.fn(() => "en-IN,hi-IN"), say: vi.fn(), hush: vi.fn(), info: vi.fn(() => JSON.stringify(info)), set: vi.fn((k: "loud", yes: boolean) => { info = { ...info, [k]: yes }; }), ask: vi.fn(), test: vi.fn(), join: vi.fn(), tune: vi.fn(), pin: vi.fn() };
  window.XenioApp = native as unknown as NonNullable<typeof window.XenioApp>;
  window.scrollTo = vi.fn() as unknown as typeof window.scrollTo;
  vi.stubGlobal("fetch", vi.fn(async (path: string, init: RequestInit = {}) => {
    const body: unknown = init.body ? JSON.parse(String(init.body)) : null;
    posted.push([path, body]);
    const said = path === "/api/state" ? { mail: mailState({ on: true }), mac: false, app, phones: 1, calendar_problem: "", phone: "", today: { lines: ["A quiet day."], events: [] }, reminders: [] }
      : path === "/api/phone" ? { ...phones, ...(body as object | null) } : { messages: [], live: null };
    return new Response(JSON.stringify(said), { status: 200 });
  }));
  history.replaceState(null, "", "/");
});
afterEach(() => { delete window.XenioApp; delete window.xenioApp; vi.unstubAllGlobals(); });
const outside = (said: Parameters<NonNullable<typeof window.xenioApp>>[0]) => act(() => { window.xenioApp!(said); });

describe("the phone's ears", () => {
  const listening = async () => {
    native.listen = vi.fn(); native.enough = vi.fn(); native.deaf = vi.fn();
    meetApp(vi.fn(), vi.fn());
    const started = appRecorder()!({ small: true, noSpeechSeconds: 6 }), id = String(native.listen.mock.calls[0]![0]);
    expect(native.listen).toHaveBeenCalledWith(id, 6000);
    window.xenioApp!({ t: "ear", id, is: "on" });
    return { id, recording: await started };
  };

  it("records with the phone's own recorder and never opens the page's sound", async () => {
    const context = vi.fn();
    vi.stubGlobal("AudioContext", context);
    const { id, recording } = await listening();
    window.xenioApp!({ t: "ear", id, is: "level", at: 0.4 });
    expect(recording.level()).toBe(0.4);
    recording.stop();
    expect(native.enough).toHaveBeenCalledWith(id);
    window.xenioApp!({ t: "ear", id, is: "done", sound: btoa("words") });
    const sound = await recording.done;
    expect([sound!.type, sound!.size, recording.level()]).toEqual(["audio/mp4", 5, 0]);
    const talker = new Talker(new Mouth());
    void talker.listen();
    expect(native.listen).toHaveBeenCalledTimes(2);
    expect(context).not.toHaveBeenCalled();
  });

  it("throws away what you cancelled, and says why it could not hear", async () => {
    const one = await listening();
    one.recording.cancel();
    expect(native.deaf).toHaveBeenCalledWith(one.id);
    expect(await one.recording.done).toBeNull();
    const two = await listening();
    window.xenioApp!({ t: "ear", id: two.id, is: "silent" });
    await expect(two.recording.done).rejects.toThrow("I heard nothing");
    const three = appRecorder()!();
    window.xenioApp!({ t: "ear", id: String(native.listen!.mock.calls.at(-1)![0]), is: "denied" });
    await expect(three).rejects.toThrow("may not use the microphone");
  });

  it("leaves it to the page in an older app and in a browser", () => {
    expect(appRecorder()).toBeNull();
    delete window.XenioApp;
    expect(appRecorder()).toBeNull();
  });
});

describe("the phone's voice", () => {
  it("speaks through the app, piece after piece, and moves with its words", async () => {
    lendVoice();
    meetApp(vi.fn(), vi.fn());
    const mouth = new Mouth();
    expect(mouth.possible).toBe(true);
    mouth.unlock();
    expect(native.say).not.toHaveBeenCalled();
    const done = mouth.say("नमस्ते, कैसे हो?");
    await waitFor(() => expect(native.say).toHaveBeenCalledWith(expect.any(String), "नमस्ते, कैसे हो?", "hi-IN", 1.05, 1));
    const id = String(native.say!.mock.calls[0]![0]);
    window.xenioApp!({ t: "say", id, is: "start" });
    window.xenioApp!({ t: "say", id, is: "word", at: 8 });
    window.xenioApp!({ t: "say", id, is: "end" });
    expect(await done).toBe(true);
    const next = mouth.say("One more thing.");
    await waitFor(() => expect(native.say).toHaveBeenCalledTimes(2));
    mouth.stop();
    expect(native.hush).toHaveBeenCalled();
    expect(await next).toBe(true);
  });

  it("leaves a browser's own voice alone", () => {
    delete window.XenioApp;
    const own = {};
    vi.stubGlobal("speechSynthesis", own);
    lendVoice();
    expect(window.speechSynthesis).toBe(own);
  });
});

describe("the page in the app", () => {
  it("says that it stands, goes where you touched, and listens when you took a call", async () => {
    render(<CloudPage />);
    await waitFor(() => expect(native.ready).toHaveBeenCalled());
    outside({ t: "go", place: "reminders" });
    expect(await screen.findByRole("heading", { name: "Reminders" })).toBeInTheDocument();
    outside({ t: "go", place: "nowhere" });
    expect(screen.getByRole("heading", { name: "Reminders" })).toBeInTheDocument();
    outside({ t: "go", place: "talk" });
    await waitFor(() => expect(location.hash).toBe(""));
    expect(await screen.findByText(/microphone/i)).toBeInTheDocument(); // there is none in here: but it was asked for
  });

  it("vibes with the music that the phone plays, while you look at it", async () => {
    render(<CloudPage />);
    expect(await screen.findByRole("heading", { name: "Ready" })).toBeInTheDocument();
    outside({ t: "music", on: true });
    expect(await screen.findByRole("heading", { name: "Vibing" })).toBeInTheDocument();
    expect(document.querySelector(".agent-figure")).toHaveAttribute("data-figure", "music");
    expect(native.tune).toHaveBeenLastCalledWith(true);
    outside({ t: "go", place: "today" });
    await waitFor(() => expect(native.tune).toHaveBeenLastCalledWith(false));
    outside({ t: "go", place: "talk" });
    outside({ t: "music", on: false });
    expect(native.tune).toHaveBeenLastCalledWith(false);
  });

  it("has its settings behind the menu", async () => {
    render(<CloudPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Menu" }));
    fireEvent.click(await screen.findByRole("link", { name: "This app" }));
    expect(screen.queryByText("Still to allow")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("switch", { name: /Read notifications to me/ }));
    expect(native.set).toHaveBeenCalledWith("loud", false);
    outside({ t: "info" });
    expect(screen.getByRole("switch", { name: /Only with earphones in/ })).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "A call" }));
    expect(native.test).toHaveBeenCalledWith("call");
    expect(screen.getByRole("status")).toHaveTextContent("Lock your phone now");
    fireEvent.click(screen.getByRole("button", { name: "Add: Outreach" }));
    expect(native.pin).toHaveBeenCalledWith("letters");
    fireEvent.click(await screen.findByRole("switch", { name: /Only this app tells me things/ }));
    await waitFor(() => expect(posted).toContainEqual(["/api/phone", { id: all.id, alone: true }]));
  });

  it("asks for what Android still has to allow", async () => {
    info = { ...all, notes: false, full: false, battery: false, joined: false, why: "Your server did not answer. Is Tailscale on?" };
    render(<CloudPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Menu" }));
    fireEvent.click(await screen.findByRole("link", { name: /This app/ }));
    const need = screen.getByRole("region", { name: "Still to allow" });
    for (const [label, what] of [["Notifications", "notes"], ["Calls over the whole screen", "full"], ["Run without battery limits", "battery"]]) {
      fireEvent.click(within(need).getByRole("button", { name: `Allow: ${label}` }));
      expect(native.ask).toHaveBeenLastCalledWith(what);
    }
    fireEvent.click(within(need).getByRole("button", { name: "Try again" }));
    expect(native.join).toHaveBeenCalled();
    expect(within(need).getByText(/Is Tailscale on/)).toBeInTheDocument();
  });
});

it("a browser on the phone is offered the app when the server has it", async () => {
  delete window.XenioApp;
  app = true;
  render(<CloudPage />);
  fireEvent.click(await screen.findByRole("button", { name: "Menu" }));
  expect(await screen.findByRole("link", { name: "Get it" })).toHaveAttribute("href", "/xenio.apk");
  expect(screen.queryByRole("link", { name: "This app" })).not.toBeInTheDocument();
});
