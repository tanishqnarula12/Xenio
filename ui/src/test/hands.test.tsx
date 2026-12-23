import { act, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { assistant, FakeApi, renderApp, snapshot } from "./fakes";

const engineSnap = () => snapshot({ voice: { stt: true, tts: true, engine: true, wake: true, wake_phrase: "hey xenio" } } as never);

describe("Reflex (hands mode: the aura button in the top-right corner)", () => {
  it("turns on from the top right, shows what it hears and does, and turns off", async () => {
    const api = new FakeApi();
    api.snap = engineSnap();
    await renderApp(api);
    const aura = await screen.findByRole("button", { name: "Turn on Reflex" });
    expect(aura).toHaveTextContent("Reflex");
    expect(aura).toHaveAttribute("aria-pressed", "false");
    await userEvent.click(aura);
    expect(api.voiceHands).toHaveBeenCalledWith(true);
    act(() => api.emit("assistant.state", assistant({ voice: "listening", hands: true, heard: "open messages" }) as unknown as Record<string, unknown>));
    const on = await screen.findByRole("button", { name: "Reflex is on, turn it off" });
    expect(on).toHaveAttribute("aria-pressed", "true");
    expect(on).toHaveTextContent("Listening");
    expect(screen.getByText(/Reflex is on: just say it and XENIO does it on your Mac/)).toBeInTheDocument();
    await userEvent.click(on);
    expect(api.voiceHands).toHaveBeenLastCalledWith(false);
  });

  it("is no longer in the chat bar", async () => {
    const api = new FakeApi();
    api.snap = engineSnap();
    await renderApp(api, "chat");
    const input = await screen.findByLabelText("Message XENIO");
    const form = input.closest("form")!;
    expect(form.querySelector(".hands-btn")).toBeNull();
    expect(form.querySelectorAll("button[aria-label*='Reflex']").length).toBe(0);
  });

  it("is not offered without XENIO's own microphone", async () => {
    const api = new FakeApi();
    api.snap = snapshot({ voice: { stt: true, tts: true } } as never);
    await renderApp(api);
    await screen.findByRole("button", { name: "Speak to XENIO" });
    expect(screen.queryByRole("button", { name: /Reflex/ })).toBeNull();
  });
});
