import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { dictate, FORGOTTEN, joined } from "../dictate/dictation";
import { follow } from "../dictate/mound";
import * as audio from "../voice/audio";
import { FakeApi, renderApp, snapshot } from "./fakes";

/** A microphone that hears what the test says, 0.1 s at a time. */
class Mike {
  rate = 16_000; at = 0; loud = 0; open = true;
  private listener: ((s: Float32Array) => void) | null = null;
  level = () => this.loud;
  hear = (l: ((s: Float32Array) => void) | null) => { this.listener = l; };
  live = () => this.open;
  close = () => { this.open = false; };
  say(seconds: number, level: number) { this.loud = level; for (let i = 0; i < Math.round(seconds * 10); i++) { this.at += 100; this.listener?.(new Float32Array(1600).fill(level / 9)); } }
}
const settled = () => act(async () => { for (let i = 0; i < 8; i++) await Promise.resolve(); });

describe("speaking a message", () => {
  const run = async (write: (n: number, seconds: number) => Promise<string>) => {
    const mic = new Mike(), got: string[] = [], problems: string[] = [];
    let n = 0;
    const d = await dictate({ mic, now: () => mic.at, onWords: (t) => got.push(t), onProblem: (m) => problems.push(m), write: (wav) => write(n++, (wav.size - 44) / 32_000) });
    return { mic, got, problems, d };
  };

  it("is written down at each pause, in the order it was said", async () => {
    let first!: (t: string) => void;
    const { mic, got, d } = await run((n) => (n === 0 ? new Promise((r) => { first = r; }) : Promise.resolve(" and call Sam ")));
    mic.say(0.5, 0.01); mic.say(2, 0.5); mic.say(1.6, 0.01); mic.say(1, 0.5);
    d.stop();
    await settled();
    expect(got).toEqual([]); // the second one is there already, and waits
    first("Book a room.");
    await d.done;
    expect(got).toEqual(["Book a room.", "and call Sam"]);
  });

  it("sends no silence, no cough, and hardly anything from before the first word", async () => {
    const sent: number[] = [];
    const { mic, d } = await run(async (_n, seconds) => { sent.push(seconds); return "Hello."; });
    mic.say(5, 0.01); mic.say(0.1, 0.6); mic.say(2, 0.01);
    expect(sent).toEqual([]);
    mic.say(4, 0.01); mic.say(1, 0.5);
    d.stop();
    await d.done;
    expect(sent).toHaveLength(1);
    expect(sent[0]).toBeLessThan(1.7);
  });

  it("tries a part twice, says so when it is lost, and goes on", async () => {
    let tries = 0;
    const { mic, got, problems, d } = await run(async (_n, seconds) => { if (seconds > 3) { tries++; throw new Error("no answer"); } return "Still here."; });
    mic.say(3, 0.5); mic.say(1.6, 0.01); mic.say(1, 0.5);
    d.stop();
    await d.done;
    expect(problems).toEqual(["One part could not be written down: no answer"]);
    expect(got).toEqual(["Still here."]);
    expect(tries).toBe(2);
  });

  it("closes a microphone that was forgotten, and gives nothing after a cancel", async () => {
    const a = await run(async () => "x");
    a.mic.say(FORGOTTEN + 1, 0.01);
    await a.d.done;
    expect(a.d.level()).toBe(0);
    const b = await run(async () => "x");
    b.mic.say(1, 0.5);
    b.d.cancel();
    await b.d.done;
    expect(b.got).toEqual([]);
  });

  it("puts the words behind what stands there", () => {
    expect([joined("", "Hi."), joined("Dear Sam,", "hi."), joined("Dear Sam,\n", "hi.")]).toEqual(["Hi.", "Dear Sam, hi.", "Dear Sam,\nhi."]);
    expect(follow(0, 0.5, 1 / 60)).toBeGreaterThan(0.2);
    expect(follow(0.8, 0, 1 / 60)).toBeGreaterThan(0.7);
  });
});

describe("dictation in the chat", () => {
  afterEach(() => { vi.restoreAllMocks(); });
  const open = async () => {
    const mic = new Mike(), api = new FakeApi();
    vi.spyOn(performance, "now").mockImplementation(() => mic.at);
    vi.spyOn(audio, "openMic").mockResolvedValue(mic);
    api.snap = snapshot();
    await renderApp(api, "chat");
    await screen.findByRole("button", { name: "Dictate" });
    return { mic, api, box: () => document.getElementById("composer-input") as HTMLTextAreaElement };
  };

  it("writes into the box, sends nothing by itself, and keeps the wake word quiet meanwhile", async () => {
    const { mic, api, box } = await open();
    api.transcribe = vi.fn(async () => ({ text: "Plan my week." })) as never;
    fireEvent.change(box(), { target: { value: "Please" } });
    fireEvent.click(await screen.findByRole("button", { name: "Dictate" }));
    await screen.findByRole("button", { name: "Stop dictation" });
    expect(api.voiceDictating).toHaveBeenLastCalledWith(true);
    await waitFor(() => expect(screen.getByRole("button", { name: "Stop dictation" })).toBeEnabled());
    act(() => { mic.say(1, 0.5); });
    fireEvent.click(screen.getByRole("button", { name: "Stop dictation" }));
    await waitFor(() => expect(box().value).toBe("Please Plan my week."));
    expect(api.voiceDictating).toHaveBeenLastCalledWith(false);
    expect(mic.open).toBe(false);
    expect(api.chat).not.toHaveBeenCalled();
    expect(await screen.findByRole("button", { name: "Dictate" })).toBeEnabled();
  });

  it("Escape leaves the message as it was; Send takes the last words along", async () => {
    const { mic, api, box } = await open();
    api.transcribe = vi.fn(async () => ({ text: "Never mind." })) as never;
    fireEvent.change(box(), { target: { value: "Hello" } });
    fireEvent.click(await screen.findByRole("button", { name: "Dictate" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Stop dictation" })).toBeEnabled());
    act(() => { mic.say(1, 0.5); mic.say(1.6, 0.01); });
    await waitFor(() => expect(box().value).toBe("Hello Never mind."));
    fireEvent.keyDown(box(), { key: "Escape" });
    expect(box().value).toBe("Hello");
    fireEvent.click(await screen.findByRole("button", { name: "Dictate" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Stop dictation" })).toBeEnabled());
    act(() => { mic.open = true; mic.say(1, 0.5); });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => expect(api.chat).toHaveBeenCalled());
    expect(api.chat.mock.calls[0]![0]).toBe("Hello Never mind.");
  });

  it("says why when the microphone is not allowed", async () => {
    await open();
    vi.spyOn(audio, "openMic").mockRejectedValue(new audio.VoiceError("denied", "Microphone access is blocked."));
    fireEvent.click(await screen.findByRole("button", { name: "Dictate" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Microphone access is blocked.");
    expect(screen.getByRole("button", { name: "Dictate" })).toBeEnabled();
  });
});
