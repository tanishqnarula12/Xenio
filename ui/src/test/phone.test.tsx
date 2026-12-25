import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { HttpApi } from "../api/client";
import type { RemoteStatus } from "../api/types";
import { appRecorder, keepFiles } from "../cloud/app";
import { onPhone, phoneName, type AskState, type PhoneMe } from "../phone/door";
import { lateness, records, type LiveEvents } from "../phone/live";
import { MacScreen } from "../phone/MacScreen";
import css from "../styles/phone.css?raw";
import { Pairing } from "../phone/Pairing";
import { PhoneApp } from "../phone/PhoneApp";
import { PhoneStart } from "../phone/start";
import { AppProvider } from "../state/context";
import { AppController } from "../state/controller";
import { Store } from "../state/store";
import { approval, assistant, FakeApi, renderApp, snapshot } from "./fakes";

const me: PhoneMe = { name: "Pixel 9", notes: false, push_key: "AAAA", screen: true };
const answer = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
let fetched: ReturnType<typeof vi.fn>;

beforeEach(() => {
  sessionStorage.clear();
  fetched = vi.fn(async () => answer(me));
  vi.stubGlobal("fetch", fetched);
  URL.createObjectURL = vi.fn(() => "blob:screen");
  URL.revokeObjectURL = vi.fn();
});
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

async function renderPhone(api = new FakeApi(), page = "home") {
  window.location.hash = `#/${page}`;
  const store = new Store();
  const app = new AppController(api, store);
  app.phone = true;
  await app.init();
  render(<AppProvider store={store} app={app}><PhoneApp first={me} /></AppProvider>);
  return { api, app, store };
}

describe("adding a phone", () => {
  const asked = { id: "a", secret: "s", code: "402918", seconds: 300 };
  it("shows the six digits, waits for the yes on the Mac, and goes in", async () => {
    let state: AskState = "waiting";
    const door = { ask: vi.fn(async () => asked), check: vi.fn(async () => ({ state })) };
    const onIn = vi.fn();
    render(<Pairing onIn={onIn} door={door} />);
    const name = screen.getByLabelText("What to call this phone");
    await waitFor(() => expect(name).toHaveValue("My device"));
    await userEvent.clear(name);
    await userEvent.type(name, "My Pixel");
    await userEvent.click(screen.getByRole("button", { name: "Connect" }));
    expect(door.ask).toHaveBeenCalledWith("My Pixel");
    expect(await screen.findByLabelText("Code 4 0 2 9 1 8")).toBeInTheDocument();
    expect(onIn).not.toHaveBeenCalled();
    state = "allowed";
    expect(await screen.findByText(/You're in/, undefined, { timeout: 4000 })).toBeInTheDocument();
    await waitFor(() => expect(onIn).toHaveBeenCalled(), { timeout: 4000 });
    expect(sessionStorage.length).toBe(0);
  }, 12_000);

  it("keeps waiting when the page was put away, and says so when the Mac said no", async () => {
    sessionStorage.setItem("xenio.asking", JSON.stringify(asked));
    render(<Pairing onIn={vi.fn()} door={{ ask: vi.fn(), check: vi.fn(async () => ({ state: "refused" as const })) }} />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Your Mac said no to this phone.");
    expect(screen.getByRole("button", { name: "Connect" })).toBeEnabled();
  });

  it("says why when nobody is adding a phone", async () => {
    render(<Pairing onIn={vi.fn()} door={{ ask: vi.fn(async () => { throw new Error("On your Mac, press Add a phone first."); }), check: vi.fn() }} />);
    await userEvent.click(screen.getByRole("button", { name: "Connect" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("press Add a phone first");
  });

  it("an unknown phone sees the first screen, not the app", async () => {
    fetched.mockImplementation(async () => answer({ error: "This phone is not allowed" }, 401));
    render(<PhoneStart />);
    expect(await screen.findByText("Your Mac, in your pocket.")).toBeInTheDocument();
    expect(screen.queryByRole("navigation")).toBeNull();
  });
});

describe("XENIO on the phone", () => {
  it("is XENIO and three buttons; everything else is behind the menu, and there is no bar of tabs", async () => {
    await renderPhone();
    const keys = await screen.findByRole("navigation", { name: "XENIO" });
    expect(within(keys).getAllByRole("button").map((b) => b.getAttribute("aria-label") ?? b.textContent)).toEqual(["Type", expect.stringMatching(/Talk to XENIO|Voice input/), "Screen"]);
    await userEvent.click(screen.getByRole("link", { name: /^Menu/ }));
    expect(await screen.findByRole("heading", { name: "Menu" })).toBeInTheDocument();
    for (const name of ["Inbox", "Tasks", "Reminders", "DSA", "Memory"]) expect(screen.getByRole("link", { name: new RegExp(`^${name}`) })).toBeInTheDocument();
    expect(screen.queryByText("Real-time model")).toBeNull(); // XENIO's settings stay on the Mac
    await userEvent.click(screen.getByRole("link", { name: "Back to XENIO" }));
    expect(await screen.findByRole("navigation", { name: "XENIO" })).toBeInTheDocument();
  });

  it("nothing invisible lies over the page: notices take only the touches meant for them", () => {
    const rule = /\.ph \.notices \{([^}]*)\}/.exec(css)![1]!;
    expect(rule).toContain("top: auto"); // stretched from top to bottom, it swallowed every scroll and tap (2026-12-22)
    expect(rule).toContain("pointer-events: none");
  });

  it("sends what you type to the Mac, straight to its hands with Reflex on", async () => {
    const { api, app } = await renderPhone();
    const hands = vi.spyOn(app, "act", "set");
    await userEvent.click(await screen.findByRole("button", { name: "Type" }));
    const box = await screen.findByLabelText("Tell XENIO");
    expect(box).toHaveFocus();
    await userEvent.type(box, "open my notes{Enter}");
    await waitFor(() => expect(api.chat).toHaveBeenCalledWith("open my notes", "text", expect.anything()));
    expect(await screen.findByRole("button", { name: "Screen" })).toBeInTheDocument(); // sent: the keyboard goes
    await userEvent.click(screen.getByRole("button", { name: /Turn on Reflex/ }));
    await waitFor(() => expect(hands).toHaveBeenLastCalledWith(true));
    expect(screen.getByRole("button", { name: /Reflex is on/ })).toHaveAttribute("aria-pressed", "true");
  });

  it("a quick command is one tap", async () => {
    const { api } = await renderPhone();
    await userEvent.click(await screen.findByRole("button", { name: "Type" }));
    await userEvent.click(await screen.findByRole("button", { name: "Next song" }));
    await waitFor(() => expect(api.chat).toHaveBeenCalledWith("Next song", "text", expect.anything()));
  });

  it("stops XENIO with the big button while it works", async () => {
    const api = new FakeApi();
    api.snap = snapshot({ assistant: assistant({ state: "EXECUTING", turn: "t1" }) });
    await renderPhone(api);
    const keys = await screen.findByRole("navigation", { name: "XENIO" });
    await userEvent.click(within(keys).getByRole("button", { name: "Stop XENIO" }));
    expect(api.cancel).toHaveBeenCalled();
  });

  it("answers a question from the phone, but never says yes to a high-risk one", async () => {
    const { api, store } = await renderPhone();
    act(() => store.set({ approvals: [approval({ id: "a1", strict: false, risk: "CONFIRM_REQUIRED" })] }));
    await userEvent.click(await screen.findByRole("button", { name: "Allow once" }));
    expect(api.decide).toHaveBeenCalledWith("a1", "approve", "");
    act(() => store.set({ approvals: [approval({ id: "a2", strict: true, risk: "HIGH_RISK" })] }));
    expect(await screen.findByText(/the yes is given on your Mac/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Allow once" })).toBeNull();
    expect(screen.queryByText(/type confirm/i)).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Decline" }));
    expect(api.decide).toHaveBeenLastCalledWith("a2", "deny", "");
  });

  it("says aloud only what was asked aloud on this phone", async () => {
    const api = new FakeApi();
    api.snap = snapshot({ voice: { stt: true, tts: true } } as never);
    await renderPhone(api);
    const speak = vi.spyOn(api, "speak");
    act(() => api.emit("chat.done", { id: "x-a", turn: "x", role: "assistant", text: "Said to the Mac.", ok: true, actions: [], sources: [], at: "" }));
    await act(async () => { await new Promise((r) => setTimeout(r, 30)); });
    expect(speak).not.toHaveBeenCalled();
  });

  const lookAt = async (watch: (c: HTMLCanvasElement, e: LiveEvents) => () => void) => {
    const api = new FakeApi(), store = new Store(), app = new AppController(api, store), onClose = vi.fn();
    await app.init();
    render(<AppProvider store={store} app={app}><MacScreen onClose={onClose} act={false} onAct={vi.fn()} watch={watch} /></AppProvider>);
    return { api, onClose, view: await screen.findByRole("dialog", { name: "Your Mac" }) };
  };

  it("shows the Mac's screen live with the command line under it, and the phone's Back closes it", async () => {
    let events!: LiveEvents;
    const { api, onClose, view } = await lookAt((_c, e) => { events = e; return () => undefined; });
    expect(within(view).queryByText("Live")).toBeNull(); // not before there is a picture
    act(() => events.onPicture("video"));
    expect(within(view).getByText("Live")).toBeInTheDocument();
    await userEvent.type(within(view).getByLabelText("Tell XENIO"), "close this tab{Enter}");
    await waitFor(() => expect(api.chat).toHaveBeenCalledWith("close this tab", "text", expect.anything()));
    await userEvent.click(within(view).getByRole("button", { name: "Close" }));
    await waitFor(() => expect(onClose).toHaveBeenCalled());
  });

  it("says when the Mac will not show its screen, and is not called live then", async () => {
    let events!: LiveEvents;
    const { view } = await lookAt((_c, e) => { events = e; return () => undefined; });
    act(() => { events.onPicture("video"); events.onProblem("Your Mac did not answer."); });
    expect(within(view).getByRole("alert")).toHaveTextContent("Your Mac did not answer.");
    expect(within(view).queryByText("Live")).toBeNull();
  });

  it("cuts the video into pictures however the network slices it", () => {
    const one = (kind: number, text: string) => { const d = new TextEncoder().encode(text); return [kind, 0, 0, 0, d.length, ...d]; };
    const all = new Uint8Array([...one(0, "{}"), ...one(1, "whole"), ...one(3, ""), ...one(2, "change")]);
    for (const step of [1, 3, 7, all.length]) {
      const got: string[] = [];
      const read = records((r) => got.push(`${r.kind}:${new TextDecoder().decode(r.data)}`));
      for (let i = 0; i < all.length; i += step) read(all.slice(i, i + step));
      expect(got).toEqual(["0:{}", "1:whole", "3:", "2:change"]);
    }
  });

  it("asks for less video only when pictures keep coming late", () => {
    const late = lateness();
    expect([0, 33, 66].map((t) => late(t, t + 5000))).toEqual([false, false, false]);
    expect(late(100, 100 + 5900)).toBe(false); // one hiccup
    expect(late(133, 133 + 5010)).toBe(false);
    expect([200, 233, 266, 300].map((t) => late(t, t + 5900))).toEqual([false, false, false, true]);
  });

  it("knows a phone from the Mac itself, and never carries the Mac's key", async () => {
    expect([onPhone("127.0.0.1"), onPhone("localhost"), onPhone("xenio.example-net.ts.net")]).toEqual([false, false, true]);
    expect(await phoneName({ userAgent: "Android", userAgentData: { getHighEntropyValues: async () => ({ model: "Pixel 9" }) } } as never)).toBe("Pixel 9");
    fetched.mockImplementation(async () => answer({}));
    const api = new HttpApi(null);
    api.act = true;
    await api.chat("open notes", "text", true);
    const [, init] = fetched.mock.calls.at(-1) as [string, RequestInit];
    expect(init.credentials).toBe("same-origin");
    expect(JSON.stringify(init.headers)).not.toContain("Authorization");
    expect(JSON.parse(String(init.body))).toMatchObject({ text: "open notes", act: true });
  });
});

describe("when the Mac says nothing", () => {
  const files = import.meta.glob<string>("../../public/*.js", { query: "?raw", import: "default", eager: true }), CLOUD = "https://xenio-cloud.tail1.ts.net/";
  const script = (name: string) => files[`../../public/${name}`]!;
  afterEach(() => localStorage.clear());

  it("shows the way to XENIO Cloud in the open app after a moment, and takes it back when the Mac answers", async () => {
    const { store } = await renderPhone();
    vi.useFakeTimers();
    act(() => { store.set({ stream: "retrying" }); });
    expect(screen.getByText("Looking for your Mac")).toBeInTheDocument();
    act(() => { vi.advanceTimersByTime(5100); });
    expect(screen.queryByRole("link", { name: /XENIO Mobile/ })).toBeNull(); // there is none yet
    act(() => { store.set({ stream: "open" }); });
    localStorage.setItem("xenio.cloud", CLOUD);
    act(() => { store.set({ stream: "retrying" }); });
    act(() => { vi.advanceTimersByTime(4000); });
    expect(screen.queryByRole("link", { name: /XENIO Mobile/ })).toBeNull();
    act(() => { vi.advanceTimersByTime(1100); });
    expect(screen.getByRole("link", { name: "Your Mac is away. Open XENIO Mobile" })).toHaveAttribute("href", CLOUD);
    act(() => { store.set({ stream: "open" }); });
    expect(screen.queryByRole("link", { name: /XENIO Mobile/ })).toBeNull();
  });

  it("shows its own X, not Android's bell, also while the Mac is off", async () => {
    const shown = async (kept: boolean) => {
      const on: Record<string, (e: unknown) => void> = {}, showNotification = vi.fn();
      new Function("self", "caches", script("sw.js"))({ addEventListener: (what: string, f: (e: unknown) => void) => { on[what] = f; }, clients: { matchAll: async () => [] }, registration: { showNotification } },
        { match: async (what: string) => (kept ? new Response(what === "/badge.png" ? "X" : "icon") : undefined) });
      let over: Promise<unknown> = Promise.resolve();
      on.push!({ data: { json: () => ({ title: "Acme" }) }, waitUntil: (p: Promise<unknown>) => { over = p; } });
      await over;
      return showNotification.mock.calls[0]![1] as { icon: string; badge: string };
    };
    expect(await shown(true)).toMatchObject({ badge: `data:image/png;base64,${btoa("X")}`, icon: `data:image/png;base64,${btoa("icon")}` });
    expect(await shown(false)).toMatchObject({ badge: "/badge.png", icon: "/icon-192.png" });
  });
});

describe("your Mac, inside XENIO Mobile", () => {
  /** The phone around the page (MacBridge.java). */
  const phone = (info: object = {}) => {
    const native = { ready: vi.fn(), home: vi.fn(), root: vi.fn(), wake: vi.fn(), set: vi.fn(), listen: vi.fn(), enough: vi.fn(), deaf: vi.fn(), save: vi.fn(), info: () => JSON.stringify({ mac: true, name: "OnePlus 12", wake: true, wakes: true, hears: true, ...info }) };
    vi.stubGlobal("XenioApp", native);
    return native;
  };
  const says = (said: object) => act(() => { (window as unknown as { xenioApp: (s: object) => void }).xenioApp(said); });
  afterEach(() => { delete (window as { xenioApp?: unknown }).xenioApp; });

  it("goes back to XENIO with its own button and with the phone's way back, and asks for no second app", async () => {
    const native = phone();
    await renderPhone();
    expect(native.root).toHaveBeenLastCalledWith(true);
    await userEvent.click(screen.getByRole("link", { name: /^Menu/ }));
    expect(await screen.findByRole("heading", { name: "Menu" })).toBeInTheDocument();
    expect(native.root).toHaveBeenLastCalledWith(false); // going back leads to its home first
    expect(screen.queryByText(/Install|Notifications/)).toBeNull();
    says({ t: "go", place: "home" });
    await userEvent.click(await screen.findByRole("button", { name: "Back to XENIO" }));
    expect(native.home).toHaveBeenCalledOnce();
    says({ t: "go", place: "approvals" });
    expect(await screen.findByRole("heading", { name: "Inbox" })).toBeInTheDocument();
  });

  it("the phone knows the name by itself, and its own recorder takes what you say", async () => {
    const native = phone();
    window.location.hash = "#/home";
    const store = new Store(), api = new FakeApi(), app = new AppController(api, store);
    app.phone = true;
    app.recorder = appRecorder()!;
    await app.init();
    store.set((s) => ({ snapshot: { ...s.snapshot!, voice: { ...s.snapshot!.voice, stt: true } } }));
    api.transcribe = vi.fn(async () => ({ text: "open my notes" })) as never;
    render(<AppProvider store={store} app={app}><PhoneApp first={me} /></AppProvider>);
    await waitFor(() => expect(native.wake).toHaveBeenLastCalledWith(true));
    says({ t: "wake" });
    await waitFor(() => expect(native.listen).toHaveBeenCalled());
    const id = native.listen.mock.calls[0]![0] as string;
    says({ t: "ear", id, is: "on" });
    await waitFor(() => expect(native.wake).toHaveBeenLastCalledWith(false)); // it hears you now, not its name
    says({ t: "ear", id, is: "done", sound: btoa("....ftyp") });
    await waitFor(() => expect(api.chat).toHaveBeenCalledWith("open my notes", "voice", expect.anything()));
    expect((api.transcribe as ReturnType<typeof vi.fn>).mock.calls[0]![0]).toMatchObject({ type: "audio/mp4" });
    expect(fetched.mock.calls.some(([path]) => String(path).includes("/phone/hear"))).toBe(false); // no sound went to the Mac for it
  });

  it("stops talking when you go back to XENIO, and offers the way back when the Mac falls asleep", async () => {
    const native = phone();
    const { app, store } = await renderPhone();
    const quiet = vi.spyOn(app, "stopSpeaking");
    says({ t: "away" });
    expect(quiet).toHaveBeenCalled();
    vi.useFakeTimers();
    act(() => { store.set({ stream: "retrying" }); });
    act(() => { vi.advanceTimersByTime(5100); });
    act(() => { screen.getByRole("button", { name: /Your Mac is away. Back to XENIO/ }).click(); });
    expect(native.home).toHaveBeenCalledOnce();
  });

  it("puts a file into the phone's downloads", async () => {
    const native = phone();
    fetched.mockImplementation(async () => new Response("hello", { headers: { "Content-Type": "text/plain; charset=utf-8" } }));
    keepFiles();
    document.body.insertAdjacentHTML("beforeend", '<a id="file" download="notes.txt" href="/api/v1/x">x</a>');
    act(() => { document.getElementById("file")!.click(); });
    await waitFor(() => expect(native.save).toHaveBeenCalledWith("notes.txt", "text/plain", btoa("hello")));
    document.getElementById("file")!.remove();
  });
});

describe("Phone, in the Mac's settings", () => {
  const status = (patch: Partial<RemoteStatus> = {}): RemoteStatus => ({ on: true, awake: false, screen: false, state: "ready", link: null,
    address: "https://xenio.example-net.ts.net/", why: null, adding: 0, asking: [], devices: [], ...patch });
  const open = async (first: RemoteStatus) => {
    const api = new FakeApi();
    const remote = vi.fn(async (_op: string, _extra?: object) => first);
    api.remote = remote as never;
    await renderApp(api, "settings");
    return remote;
  };

  it("is off until you switch it on", async () => {
    const remote = await open(status({ on: false, state: "off", address: null }));
    const box = await screen.findByLabelText("Use XENIO from my phone");
    expect(box).not.toBeChecked();
    expect(screen.queryByRole("button", { name: "Add a phone" })).toBeNull();
    await userEvent.click(box);
    expect(remote).toHaveBeenCalledWith("on", undefined);
  });

  it("leads to Tailscale's own page to sign in", async () => {
    const remote = await open(status({ state: "sign_in", address: null }));
    await userEvent.click(await screen.findByRole("button", { name: /^Sign in/ }));
    expect(remote).toHaveBeenCalledWith("link", undefined);
  });

  it("lets a phone in only by your yes, with the same digits", async () => {
    const remote = await open(status({ adding: 500, asking: [{ id: "q", name: "Pixel 9", code: "402918", at: "" }] }));
    const ask = await screen.findByRole("alertdialog", { name: "Pixel 9 wants to use XENIO" });
    expect(within(ask).getByText("402 918")).toBeInTheDocument();
    await userEvent.click(within(ask).getByRole("button", { name: "Allow" }));
    expect(remote).toHaveBeenCalledWith("allow", { id: "q" });
  });

  it("draws the code for the camera, and removing a phone asks first", async () => {
    const remote = await open(status({ adding: 500, devices: [{ id: "d", name: "Galaxy", added: "", seen: "", notes: true }] }));
    expect(await screen.findByRole("img", { name: "QR code for https://xenio.example-net.ts.net/" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Remove Galaxy" }));
    expect(remote).not.toHaveBeenCalledWith("remove", expect.anything());
    await userEvent.click(screen.getByRole("button", { name: "Remove" }));
    expect(remote).toHaveBeenCalledWith("remove", { id: "d" });
  });
});
