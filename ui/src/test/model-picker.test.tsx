import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { resist, restingStop, spring } from "../effort/feel";
import { FakeApi, renderApp } from "./fakes";

const open = async (api = new FakeApi()) => {
  await renderApp(api, "chat");
  await userEvent.click(await screen.findByRole("button", { name: /^Model and effort/ }));
  return { api, panel: within(await screen.findByRole("dialog", { name: "Model and effort" })) };
};

describe("Model and effort", () => {
  it("shows measured models with their times and switches on your pick", async () => {
    const { api, panel } = await open();
    expect(screen.getByRole("button", { name: "Model and effort: Nemotron 3.5 Super, Medium" })).toBeInTheDocument();
    expect(panel.getByRole("radio", { name: /Nemotron 3.5 Super.*Free.*~2.5 s/ })).toBeChecked();
    await userEvent.click(panel.getByRole("radio", { name: /DeepSeek V4 Pro.*Nabh.*~5 s/ }));
    expect(api.chooseModel).toHaveBeenCalledWith("custom:nabh:deepseek-v4-pro");
    expect(panel.getByText(/On Low, DeepSeek V4 Pro answers without thinking first/)).toBeInTheDocument(); // honest about what this model does with it
    expect(screen.getByRole("button", { name: "Model and effort: DeepSeek V4 Pro, High" })).toBeInTheDocument(); // each model keeps its own
  });

  it("moves the effort with the keys, up to Ultra, and tells XENIO", async () => {
    const { api, panel } = await open();
    const slider = panel.getByRole("slider", { name: "Effort" });
    await waitFor(() => expect(slider).toHaveFocus());
    expect(slider).toHaveAttribute("aria-valuetext", "Medium");
    fireEvent.keyDown(slider, { key: "ArrowRight" });
    expect(api.chooseEffort).toHaveBeenLastCalledWith("high");
    fireEvent.keyDown(slider, { key: "End" });
    expect(api.chooseEffort).toHaveBeenLastCalledWith("ultra");
    await waitFor(() => expect(slider).toHaveAttribute("aria-valuetext", "Ultra"));
    expect(document.querySelector(".composer")).toHaveAttribute("data-effort", "ultra"); // the message box keeps the light
    fireEvent.keyDown(slider, { key: "ArrowRight" });
    expect(api.chooseEffort).toHaveBeenCalledTimes(2); // nothing above it
  });

  it("goes back, and says why, when XENIO cannot take it", async () => {
    const api = new FakeApi();
    api.chooseEffort.mockRejectedValueOnce(new Error("no model is chosen yet"));
    const { panel } = await open(api);
    fireEvent.keyDown(panel.getByRole("slider"), { key: "ArrowRight" });
    expect(await screen.findByText("no model is chosen yet")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Model and effort: Nemotron 3.5 Super, Medium" })).toBeInTheDocument();
  });

  it("closes with Esc, and the focus goes back to its button", async () => {
    await open();
    fireEvent.keyDown(document.activeElement!, { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "Model and effort" })).not.toBeInTheDocument());
    expect(screen.getByRole("button", { name: /^Model and effort/ })).toHaveFocus();
  });

  it("says so when XENIO switched by itself because a model stopped working", async () => {
    const api = new FakeApi();
    await renderApp(api, "chat");
    act(() => api.emit("model.changed", { model: "custom:nabh:deepseek-v4-pro", was: "openrouter:particle-ai/particle-1:free", why: "OpenRouter says it is no longer free" }));
    expect(await screen.findByText(/particle-1:free stopped working \(OpenRouter says it is no longer free\)\. Now using deepseek-v4-pro/)).toBeInTheDocument();
  });
});

describe("How the thumb moves", () => {
  it("rests at the nearest stop, and a flick carries it further", () => {
    expect([restingStop(0.3, 0), restingStop(0.3, 3), restingStop(0.7, -4), restingStop(1.2, 5), restingStop(-0.4, -5)]).toEqual([1, 2, 1, 4, 0]);
  });
  it("gives way less and less past the ends", () => {
    expect(resist(0.4)).toBe(0.4);
    expect(resist(1.1) - 1).toBeLessThan(0.05);
    expect(resist(2)).toBeLessThan(1.06);
    expect(resist(-1)).toBeGreaterThan(-0.06);
  });
  it("arrives, without going past the stop after a key", () => {
    let [x, v] = [0, 0], most = 0;
    for (let i = 0; i < 60; i++) { [x, v] = spring(x, v, 1, 1 / 60, false); most = Math.max(most, x); }
    expect([x, v]).toEqual([1, 0]);
    expect(most).toBeLessThanOrEqual(1.0001);
  });
  it("never selects the page's words while you drag, and still takes the keyboard", async () => {
    const { panel } = await open();
    const slider = panel.getByRole("slider", { name: "Effort" });
    slider.blur();
    expect(fireEvent.mouseDown(slider)).toBe(false); // false: the browser's own drag, which selects text, was called off
    expect(slider).toHaveFocus();
  });
});
