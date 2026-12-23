import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { PhoneMe } from "../phone/door";
import { PhoneApp } from "../phone/PhoneApp";
import { AppProvider } from "../state/context";
import { AppController } from "../state/controller";
import { Store } from "../state/store";
import { startRecording, type Mic } from "../voice/audio";
import { Ears } from "../voice/ears";
import { assistant, FakeApi, snapshot } from "./fakes";

const RATE = 16_000, PIECE = 1600; // a tenth of a second at a time
class FakeMic implements Mic {
  rate = RATE; now = 0; closed = false; up = true;
  listener: ((s: Float32Array) => void) | null = null;
  level = () => this.now;
  hear = (l: ((s: Float32Array) => void) | null) => { this.listener = l; };
  live = () => this.up && !this.closed;
  close = () => { this.closed = true; };
  give(level: number, times = 1) { for (let i = 0; i < times; i++) { this.now = level; this.listener?.(new Float32Array(PIECE).fill(level / 9)); } }
}
const settle = () => act(async () => { for (let i = 0; i < 6; i++) await Promise.resolve(); });

describe("\"Hey XENIO\" on the phone", () => {
  let mic: FakeMic, sent: { n: number; fresh: boolean }[], wake: boolean, woke: ReturnType<typeof vi.fn<(before: Float32Array[]) => void>>, ears: Ears;
  beforeEach(async () => {
    mic = new FakeMic(); sent = []; wake = false; woke = vi.fn();
    ears = new Ears(async (pcm, fresh) => { sent.push({ n: pcm.length, fresh }); return { wake: wake && pcm.length > 0 }; }, woke, async () => mic);
    await ears.start();
    sent.length = 0; // the empty one that gets the Mac ready
  });

  it("sends nothing at all while the room is quiet", async () => {
    mic.give(0.004, 60); await settle();
    expect(sent).toEqual([]);
  });

  it("sends a sound from a little before it began to a little after it ended, as one", async () => {
    mic.give(0.004, 20); await settle();
    for (let i = 0; i < 8; i++) { mic.give(0.6); await settle(); }
    for (let i = 0; i < 20; i++) { mic.give(0.004); await settle(); }
    expect(sent.map((s) => s.fresh)).toEqual([true, ...sent.slice(1).map(() => false)]);
    const heard = sent.reduce((n, s) => n + s.n, 0) / RATE;
    expect(heard).toBeGreaterThan(1.6);
    expect(heard).toBeLessThan(2.4);
    const before = sent.length;
    for (let i = 0; i < 6; i++) { mic.give(0.6); await settle(); }
    expect(sent[before]!.fresh).toBe(true); // another sound is a new one
  });

  it("hands over what was said with it, and hears nothing while you are recorded or XENIO speaks", async () => {
    mic.give(0.004, 20); wake = true;
    for (let i = 0; i < 6; i++) { mic.give(0.6); await settle(); }
    expect(woke).toHaveBeenCalled();
    expect(woke.mock.calls[0]![0].length).toBeGreaterThan(2);
    ears.pause(true); sent.length = 0; woke.mockClear();
    for (let i = 0; i < 8; i++) { mic.give(0.6); await settle(); }
    expect(sent).toEqual([]);
    ears.pause(false);
    for (let i = 0; i < 6; i++) { mic.give(0.6); await settle(); }
    expect(woke).toHaveBeenCalled();
  });

  it("an answer that comes after a pause wakes nobody", async () => {
    let say!: (a: { wake: boolean }) => void;
    const own = new FakeMic(), called = vi.fn();
    const slow = new Ears((pcm) => (pcm.length ? new Promise((r) => { say = r; }) : Promise.resolve({ wake: false })), called, async () => own);
    await slow.start();
    own.give(0.004, 5); own.give(0.6, 5);
    slow.pause(true); say({ wake: true }); await settle();
    expect(called).not.toHaveBeenCalled();
  });

  it("lets go of the microphone when it stops, even one that opens too late", async () => {
    ears.stop();
    expect(mic.closed).toBe(true);
    let open!: (m: Mic) => void;
    const late = new FakeMic(), own = new Ears(async () => ({ wake: false }), vi.fn(), () => new Promise((r) => { open = r; }));
    const starting = own.start();
    own.stop(); open(late); await starting;
    expect(late.closed).toBe(true);
    expect(own.mic).toBeNull();
  });

  it("records with the microphone that is open already: a request in the same breath is whole, and it stays open", async () => {
    let clock = 0;
    const time = vi.spyOn(performance, "now").mockImplementation(() => clock);
    const before = [new Float32Array(PIECE * 4)];
    const recording = await startRecording({ mic, before });
    const give = (level: number, times: number) => { for (let i = 0; i < times; i++) { clock += 100; mic.give(level); } };
    give(0.6, 2); give(0.004, 20); // the end of its own name, then you think for two seconds
    give(0.6, 8); give(0.004, 16);
    const wav = await recording.done;
    time.mockRestore();
    expect((wav!.size - 44) / 2).toBeGreaterThanOrEqual(PIECE * (4 + 2 + 20 + 8 + 13));
    expect(mic.closed).toBe(false);
  });
});

describe("its switch", () => {
  const me: PhoneMe = { name: "Pixel 9", notes: false, push_key: "AAAA", screen: true };
  const media = vi.fn();
  beforeEach(() => {
    localStorage.clear();
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(me), { headers: { "Content-Type": "application/json" } })));
    Object.defineProperty(navigator, "mediaDevices", { configurable: true, value: { getUserMedia: media } });
  });
  afterEach(() => { vi.unstubAllGlobals(); delete (navigator as { mediaDevices?: unknown }).mediaDevices; });
  const start = async (page: string) => {
    window.location.hash = `#/${page}`;
    const api = new FakeApi();
    api.snap = snapshot({ voice: { ...snapshot().voice, stt: true, engine: false }, assistant: assistant() });
    const store = new Store(), app = new AppController(api, store);
    app.phone = true;
    await app.init();
    return render(<AppProvider store={store} app={app}><PhoneApp first={me} /></AppProvider>);
  };

  it("is offered once on Home, never opens the microphone by itself, and Not now is kept", async () => {
    const page = await start("home");
    expect(await screen.findByText("Say “Hey XENIO”")).toBeInTheDocument();
    expect(media).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Not now" }));
    expect(screen.queryByRole("button", { name: "Turn on" })).toBeNull();
    page.unmount();
    await start("settings");
    expect(await screen.findByRole("switch", { name: "Hey XENIO" })).toHaveAttribute("aria-checked", "false");
  });

  it("says why when the phone does not allow the microphone", async () => {
    vi.stubGlobal("AudioContext", class { state = "running"; sampleRate = RATE; });
    media.mockRejectedValue(new DOMException("no", "NotAllowedError"));
    await start("settings");
    await userEvent.click(await screen.findByRole("switch", { name: "Hey XENIO" }));
    await waitFor(() => expect(screen.getByText(/Allow the microphone for XENIO/)).toBeInTheDocument());
  });
});
