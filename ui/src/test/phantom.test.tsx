import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import type { PhantomOffer, PhantomSession } from "../api/types";
import { PhantomBanner } from "../components/Phantom";
import { OrbOverlay } from "../overlay/OrbOverlay";
import { AppController } from "../state/controller";
import { AppProvider } from "../state/context";
import { Store } from "../state/store";
import { assistant, FakeApi, snapshot } from "./fakes";

const offer = (patch: Partial<PhantomOffer> = {}): PhantomOffer => ({
  id: "o1", kind: "chat", who: "Riya", where: "WhatsApp", goal: "find out if she's free saturday", style: "casual",
  minutes: 20, max_messages: 30, expires_at: Date.now() / 1000 + 30, seconds: 30, ...patch,
});
const session = (patch: Partial<PhantomSession> = {}): PhantomSession => ({
  id: "s1", kind: "chat", who: "Riya Sharma", where: "WhatsApp", goal: "saturday", status: "watching", say: "Watching Riya Sharma's chat",
  sent: 2, max_messages: 30, log: [{ dir: "in", text: "u free sat?" }, { dir: "out", text: "ya after 6" }], question: "", flag: null,
  summary: "", ended: "", left_s: 900, ...patch,
});

async function mount(api: FakeApi, ui = <PhantomBanner />) {
  const store = new Store();
  const app = new AppController(api, store);
  app.silent = true;
  await app.init();
  render(<AppProvider store={store} app={app}>{ui}</AppProvider>);
  return { store, app };
}

let posted: Record<string, unknown>[] = [];
beforeEach(() => {
  posted = [];
  window.webkit = { messageHandlers: { xenio: { postMessage: (m) => posted.push(m as unknown as Record<string, unknown>) } } };
});
afterEach(() => {
  delete window.webkit;
  delete window.xenioNative;
});

describe("Phantom Mode", () => {
  it("offers itself with a 30-second countdown, and only Go starts it", async () => {
    const api = new FakeApi();
    api.snap = snapshot({ assistant: assistant({ phantom: { name: "Phantom Mode", offer: offer(), session: null } }) });
    await mount(api);
    expect(screen.getByRole("alertdialog", { name: /Phantom Mode/ })).toBeInTheDocument();
    expect(screen.getByRole("timer")).toHaveAccessibleName(/30 seconds left|29 seconds left/);
    expect(screen.getByText(/Chat with/)).toHaveTextContent("Chat with Riya on WhatsApp as you, on its own, for up to 20 min.");
    expect(screen.getByText(/never sends money, codes or links/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Go Phantom" }));
    expect(api.phantomAnswer).toHaveBeenCalledWith("o1", true);
    expect(screen.getByRole("button", { name: "Starting…" })).toBeDisabled();  // one answer only
  });

  it("Not now says no, and a countdown that has run out cannot be answered", async () => {
    const api = new FakeApi();
    api.snap = snapshot({ assistant: assistant({ phantom: { name: "Phantom Mode", offer: offer(), session: null } }) });
    await mount(api);
    await userEvent.click(screen.getByRole("button", { name: "Not now" }));
    expect(api.phantomAnswer).toHaveBeenCalledWith("o1", false);

    const late = new FakeApi();
    late.snap = snapshot({ assistant: assistant({ phantom: { name: "Phantom Mode", offer: offer({ id: "o2", expires_at: Date.now() / 1000 - 1 }), session: null } }) });
    document.body.innerHTML = "";
    await mount(late);
    expect(screen.getByRole("button", { name: "Time ran out" })).toBeDisabled();
  });

  it("shows it at work: what it is doing, the last lines, and Stop", async () => {
    const api = new FakeApi();
    api.snap = snapshot({ assistant: assistant({ phantom: { name: "Phantom Mode", offer: null, session: session() } }) });
    await mount(api);
    expect(screen.getByText("Riya Sharma · WhatsApp")).toBeInTheDocument();
    expect(screen.getByText("u free sat?")).toBeInTheDocument();
    expect(screen.getByText("ya after 6")).toBeInTheDocument();
    expect(screen.getByText(/2 of 30 messages/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Stop Phantom Mode" }));
    expect(api.phantomStop).toHaveBeenCalled();
  });

  it("says plainly when it needs you", async () => {
    const api = new FakeApi();
    api.snap = snapshot({ assistant: assistant({ phantom: { name: "Phantom Mode", offer: null, session: session({ status: "flagged",
      flag: { kind: "money", why: "it is about money or a payment", message: "send 2000 on gpay" } }) } }) });
    await mount(api);
    expect(screen.getByText(/it is about money or a payment: “send 2000 on gpay”/)).toBeInTheDocument();
    expect(screen.getByText("Paused")).toBeInTheDocument();
  });

  it("keeps the floating orb up while it runs, with the panel under it", async () => {
    const api = new FakeApi();
    api.snap = snapshot({ voice: { stt: true, tts: true, engine: true, wake: true, wake_phrase: "hey xenio" } });
    await mount(api, <OrbOverlay />);
    act(() => api.emit("assistant.state", { ...assistant(), phantom: { name: "Phantom Mode", offer: null, session: session() } }));
    expect(await screen.findByText("Riya Sharma · WhatsApp")).toBeInTheDocument();
    await waitFor(() => expect([...posted].reverse().find((m) => m.type === "show" || m.type === "size")).toMatchObject({ width: 340 }));
    act(() => api.emit("assistant.state", { ...assistant(), phantom: null }));
    await waitFor(() => expect(screen.queryByText("Riya Sharma · WhatsApp")).toBeNull());
  });

  it("puts the offer on the island at the notch too, and Go there answers it", async () => {
    const api = new FakeApi();
    api.snap = snapshot({ voice: { stt: true, tts: true, engine: true, wake: true, wake_phrase: "hey xenio" } });
    await mount(api, <OrbOverlay />);
    act(() => api.emit("assistant.state", { ...assistant(), phantom: { name: "Phantom Mode", offer: offer({ who: "Kabir", where: "Instagram" }), session: null } }));
    await waitFor(() => expect([...posted].reverse().find((m) => m.type === "phantomOffer")).toMatchObject({ id: "o1", text: "Phantom Mode? chat with Kabir on Instagram" }));
    act(() => window.xenioNative!.receive({ type: "phantomAnswer", id: "o1", go: true }));
    expect(api.phantomAnswer).toHaveBeenCalledWith("o1", true);
    act(() => api.emit("assistant.state", { ...assistant(), phantom: null }));
    await waitFor(() => expect([...posted].reverse().find((m) => m.type === "phantomOffer")).toEqual({ type: "phantomOffer", hide: true }));
  });

  it("when they ask whether it is a bot, you choose: take over, or XENIO joins openly", async () => {
    const api = new FakeApi();
    api.snap = snapshot({ assistant: assistant({ phantom: { name: "Phantom Mode", offer: null, session: session({ status: "waiting_for_you",
      caught: true, question: "Riya Sharma asked: \"are you a bot?\". Take over yourself, or let XENIO join openly as your assistant?" }) } }) });
    await mount(api);
    expect(screen.getByText(/are you a bot/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "XENIO joins openly" }));
    expect(api.phantomChoose).toHaveBeenCalledWith("together");
    await userEvent.click(screen.getByRole("button", { name: "Take over" }));
    expect(api.phantomChoose).toHaveBeenCalledWith("take_over");
  });
});
