// XENIO Cloud's page inside XENIO's own Android app (native/phone): the phone's voice, the app's settings, and what was touched outside.
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AppSettings } from "../cloud/AppSettings";
import { appRecorder, lendVoice, meetApp, type AppInfo } from "../cloud/app";
import { CloudPage } from "../cloud/CloudPage";
import { Mouth } from "../cloud/mouth";
import { Talker } from "../cloud/talker";
import { mailState } from "./fakes";

const all: AppInfo = { version: "1.0.7", id: "abcdefgh1234", loud: true, earphones: false, night: true, calls: true, notes: true, full: true, battery: true, joined: true, why: "" };
let info: AppInfo, native: Record<string, ReturnType<typeof vi.fn>>, posted: [string, unknown][], app: boolean;
let needs: { id: string }[] = [];
const phones = { apps: [{ id: all.id, name: "Pixel" }], others: 1, alone: false };

beforeEach(() => {
  info = { ...all }; posted = []; app = false;
  native = { ready: vi.fn(), voices: vi.fn(() => "en-IN,hi-IN"), say: vi.fn(), hush: vi.fn(), info: vi.fn(() => JSON.stringify(info)), set: vi.fn((k: "loud", yes: boolean) => { info = { ...info, [k]: yes }; }), ask: vi.fn(), test: vi.fn(), join: vi.fn(), tune: vi.fn(), pin: vi.fn(), call: vi.fn() };
  window.XenioApp = native as unknown as NonNullable<typeof window.XenioApp>;
  window.scrollTo = vi.fn() as unknown as typeof window.scrollTo;
  vi.stubGlobal("fetch", vi.fn(async (path: string, init: RequestInit = {}) => {
    const body: unknown = init.body ? JSON.parse(String(init.body)) : null;
    posted.push([path, body]);
    const said = path === "/api/state" ? { mail: { ...mailState({ on: true }), ...(needs.length ? { digest: { needs, n: needs.length, said: "", did: "", next: "", matters: [], coming: [] } } : {}) }, mac: false, app, phones: 1, calendar_problem: "", phone: "", today: { lines: ["A quiet day."], events: [] }, reminders: [] }
      : path === "/api/phone" ? { ...phones, ...(body as object | null) } : { messages: [], live: null };
    return new Response(JSON.stringify(said), { status: 200 });
  }));
  history.replaceState(null, "", "/");
});
afterEach(() => { delete window.XenioApp; act(() => { window.xenioApp?.({ t: "info" }); }); delete window.xenioApp; vi.unstubAllGlobals(); });
const outside = (said: Parameters<NonNullable<typeof window.xenioApp>>[0]) => act(() => { window.xenioApp!(said); });

describe("XENIO's own voice on the phone", () => {
  type Is = NonNullable<AppInfo["mouth"]>;
  let mouth: Is;
  const now = (to: Partial<Is>) => { mouth = { ...mouth, ...to }; info = { ...info, mouth }; };
  const open = () => {
    now({ is: "", can: true, why: "", size: 132353410, speed: 0, talks: false });
    native.mouth = vi.fn((yes?: boolean) => { if (yes === undefined) return JSON.stringify(mouth); now(yes ? { is: "get", got: 0 } : { is: "" }); return undefined; });
    meetApp(vi.fn(), vi.fn());
    render(<AppSettings />);
  };

  it("says how big it is, shows how far it is, and that it works", () => {
    vi.useFakeTimers();
    try {
      open();
      expect(screen.getByText(/132 MB, once/)).toBeInTheDocument();
      fireEvent.click(screen.getByRole("button", { name: "Get the voice" }));
      expect(native.mouth).toHaveBeenCalledWith(true);
      now({ got: 66_000_000 });
      act(() => { vi.advanceTimersByTime(1000); });
      expect(screen.getByText(/66 of 132 MB/)).toBeInTheDocument();
      expect(screen.getByRole("progressbar")).toHaveAttribute("value", "66000000");
      now({ is: "on", talks: true });
      act(() => { vi.advanceTimersByTime(1000); });
      expect(screen.getByText(/whenever your server cannot be reached/)).toBeInTheDocument();
      const asked = native.mouth!.mock.calls.length;
      act(() => { vi.advanceTimersByTime(5000); });
      expect(native.mouth!.mock.calls.length).toBe(asked); // nothing goes on any more: it does not ask
      fireEvent.click(screen.getByRole("button", { name: "Remove the voice" }));
      expect(native.mouth).toHaveBeenLastCalledWith(false);
    } finally { vi.useRealTimers(); }
  });

  it("says why it did not work, and is not there in an older app or on a phone that cannot", () => {
    open();
    now({ is: "no", why: "There is no room for it on this phone." });
    outside({ t: "info" });
    expect(screen.getByText("There is no room for it on this phone.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Try the voice again" })).toBeInTheDocument();
    now({ is: "slow", why: "" });
    outside({ t: "info" });
    expect(screen.getByText(/too slow for it/)).toBeInTheDocument();
    now({ can: false });
    outside({ t: "info" });
    expect(screen.queryByText("My voice on this phone")).toBeNull();
  });
});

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

describe("Hey XENIO", () => {
  const wake = () => native.wake!.mock.calls.map((c) => c[0] as boolean);
  beforeEach(() => { native.wake = vi.fn(); native.listen = vi.fn(); native.enough = vi.fn(); native.deaf = vi.fn(); info = { ...all, wake: true, wakes: true, hears: true, unlocked: false, ring: "", over: false }; });

  it("listens for its name while it has nothing to do, then for you, and does not complain about a false alarm", async () => {
    render(<CloudPage />);
    expect(await screen.findByText("Say “Hey XENIO”")).toBeInTheDocument();
    await waitFor(() => expect(wake().at(-1)).toBe(true));
    outside({ t: "go", place: "reminders" });
    outside({ t: "wake" });
    await waitFor(() => expect(native.listen).toHaveBeenCalledTimes(1));
    expect(location.hash).toBe("");
    const [id, nobody] = native.listen!.mock.calls[0] as [string, number];
    expect(nobody).toBe(6000);
    expect(wake().at(-1)).toBe(false); // the microphone is yours now
    outside({ t: "ear", id, is: "on" });
    expect(await screen.findByRole("heading", { name: "Listening" })).toBeInTheDocument();
    outside({ t: "wake" });
    expect(native.listen).toHaveBeenCalledTimes(1);
    outside({ t: "ear", id, is: "silent" });
    expect(await screen.findByRole("heading", { name: "Ready" })).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(wake().at(-1)).toBe(true);
  });

  it("is off when you switched it off, and asks for the microphone when that is missing", async () => {
    info = { ...info, hears: false };
    render(<CloudPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Menu" }));
    fireEvent.click(await screen.findByRole("link", { name: /This app/ }));
    fireEvent.click(screen.getByRole("button", { name: "Allow: Microphone" }));
    expect(native.ask).toHaveBeenLastCalledWith("ears");
    fireEvent.click(screen.getByRole("switch", { name: /Hey XENIO/ }));
    expect(native.set).toHaveBeenCalledWith("wake", false);
    outside({ t: "info" });
    expect(screen.queryByRole("button", { name: "Allow: Microphone" })).not.toBeInTheDocument();
    expect(wake()).not.toContain(true);
  });

  it("listens everywhere only when you choose it, and asks for the right to open over other apps", async () => {
    native.every = vi.fn((how: "always") => { info = { ...info, every: how }; });
    info = { ...info, every: "off" };
    render(<CloudPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Menu" }));
    fireEvent.click(await screen.findByRole("link", { name: /This app/ }));
    const all3 = within(screen.getByRole("group", { name: "Hey XENIO everywhere" }));
    expect(all3.getByRole("radio", { name: "Off" })).toBeChecked();
    expect(screen.queryByRole("button", { name: "Allow: Open over other apps" })).not.toBeInTheDocument();
    fireEvent.click(all3.getByRole("radio", { name: "Always" }));
    expect(native.every).toHaveBeenCalledWith("always");
    outside({ t: "info" });
    expect(all3.getByRole("radio", { name: "Always" })).toBeChecked();
    fireEvent.click(screen.getByRole("button", { name: "Allow: Open over other apps" }));
    expect(native.ask).toHaveBeenLastCalledWith("over");
    info = { ...info, wake: false };
    outside({ t: "info" });
    expect(all3.getByRole("radio", { name: "Always" })).toBeDisabled();
  });

  it("sends a recording that the phone could not press as what it is", async () => {
    meetApp(vi.fn(), vi.fn());
    const started = appRecorder()!(), id = String(native.listen!.mock.calls[0]![0]);
    window.xenioApp!({ t: "ear", id, is: "on" });
    window.xenioApp!({ t: "ear", id, is: "done", sound: btoa("RIFF....WAVE") });
    expect((await (await started).done)!.type).toBe("audio/wav");
  });
});

describe("a call on the locked phone", () => {
  it.each([[{ full: false }, "full"], [{ notes: false }, "notes"], [{ ring: "hidden", over: false }, "over"]] as const)("says on its first screen when it cannot be seen: %o", async (what, asks) => {
    info = { ...all, ...what };
    render(<CloudPage />);
    fireEvent.click(await screen.findByRole("button", { name: /My calls do not reach your lock screen/ }));
    expect(native.ask).toHaveBeenLastCalledWith(asks);
  });

  it("says nothing when all is well, or when you want no calls", async () => {
    info = { ...all, full: false, calls: false };
    render(<CloudPage />);
    expect(await screen.findByRole("heading", { name: "Ready" })).toBeInTheDocument();
    expect(screen.queryByText(/lock screen/)).not.toBeInTheDocument();
  });

  it("tells you why the last one was not there", async () => {
    info = { ...all, unlocked: false, ring: "quiet", over: false };
    render(<CloudPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Menu" }));
    fireEvent.click(await screen.findByRole("link", { name: /This app/ }));
    fireEvent.click(screen.getByRole("button", { name: "Open its settings" }));
    expect(native.ask).toHaveBeenLastCalledWith("quiet");
    fireEvent.click(screen.getByRole("switch", { name: /Talk without unlocking/ }));
    expect(native.set).toHaveBeenCalledWith("unlocked", true);
  });
});

describe("one call about everything", () => {
  const need = (id: string) => ({ rank: 1, kind: "todo", title: `Thing ${id}`, text: "", said: "", id, do: "seen", letter: "", mail: "", thread: "", link: "", at: 0 });
  afterEach(() => { needs = []; });

  it("is offered when several things need you, on Home and on Today", async () => {
    needs = [need("a"), need("b"), need("c")];
    render(<CloudPage />);
    fireEvent.click(await screen.findByRole("button", { name: /3 things need you/ }));
    expect(native.call).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole("button", { name: /Today/ }));
    fireEvent.click(await screen.findByRole("button", { name: /Go through it on a call/ }));
    expect(native.call).toHaveBeenCalledTimes(2);
  });

  it("not for one thing, and not in a browser", async () => {
    needs = [need("a")];
    const one = render(<CloudPage />);
    await screen.findByRole("heading", { name: "Ready" });
    expect(screen.queryByText(/on a call/)).not.toBeInTheDocument();
    one.unmount();
    needs = [need("a"), need("b")];
    delete window.XenioApp;
    render(<CloudPage />);
    await screen.findByRole("heading", { name: "Ready" });
    expect(screen.queryByText(/on a call/)).not.toBeInTheDocument();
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
