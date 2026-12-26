import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { Speaker } from "../voice/audio";
import { FakeApi, renderApp } from "./fakes";

const open = async (voices: string[]) => {
  const api = new FakeApi();
  await renderApp(api, "settings").then(({ store }) => { const s = store.get().snapshot!; store.set({ snapshot: { ...s, voice: { ...s.voice, tts: true, voices, default_voice: "af_heart" } } }); });
  return api;
};

describe("XENIO's voice in Settings", () => {
  let ends: (() => void)[] = [];
  beforeEach(() => {
    ends = [];
    vi.spyOn(Speaker.prototype, "play").mockImplementation(async (_w, on) => { on.onStart(); ends.push(on.onEnd); });
    vi.spyOn(Speaker.prototype, "stop").mockImplementation(() => undefined);
  });

  it("lets you hear one, and keeps the one that you choose", async () => {
    const api = await open(["af_bella", "af_heart", "bm_george"]);
    const mine = within(await screen.findByRole("group", { name: "XENIO's voice: Heart" }));
    expect(mine.queryByRole("radio")).toBeNull(); // one line until you want to change it
    await userEvent.click(mine.getByRole("button", { name: "Change voice" }));
    expect(mine.getByRole("radio", { name: "Heart" })).toBeChecked();
    await userEvent.click(mine.getByRole("button", { name: "Hear George" }));
    expect(api.speak).toHaveBeenLastCalledWith(expect.stringContaining("XENIO"), undefined, "bm_george");
    expect(api.saveSettings).not.toHaveBeenCalled();
    expect(await mine.findByRole("button", { name: "Stop George" })).toBeInTheDocument();
    ends[0]!();
    expect(await mine.findByRole("button", { name: "Hear George" })).toBeInTheDocument();
    await userEvent.click(mine.getByRole("radio", { name: "George" }));
    expect(api.saveSettings).toHaveBeenCalledWith({ voice: "bm_george" });
    expect(await screen.findByRole("group", { name: "XENIO's voice: George" })).toBeInTheDocument();
  });

  it("says when a sample did not come, and only the last one that you pressed plays", async () => {
    const api = await open(["af_bella", "af_heart"]);
    await userEvent.click(await screen.findByRole("button", { name: "Change voice" }));
    let first: (b: ArrayBuffer) => void = () => undefined;
    api.speak.mockImplementationOnce(() => new Promise((ok) => { first = ok; }));
    await userEvent.click(screen.getByRole("button", { name: "Hear Bella" }));
    api.speak.mockRejectedValueOnce(new Error("speech output failed: no voice"));
    await userEvent.click(screen.getAllByRole("button", { name: "Hear Heart" })[0]!);
    expect(await screen.findByText(/speech output failed/)).toBeInTheDocument();
    first(new ArrayBuffer(8));
    await waitFor(() => expect(screen.getByRole("button", { name: "Hear Bella" })).toBeInTheDocument());
    expect(ends).toHaveLength(0);
  });

  it("is not there when there is nothing to choose", async () => {
    await open([]);
    await screen.findByRole("heading", { name: "Voice" });
    expect(screen.queryByText(/XENIO's voice:/)).toBeNull();
  });
});
