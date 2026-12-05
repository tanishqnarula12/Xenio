import { act, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { FakeApi, renderApp } from "./fakes";

describe("Model picker", () => {
  it("shows measured models with their times and switches on your pick", async () => {
    const api = new FakeApi();
    await renderApp(api, "chat");
    const select = await screen.findByLabelText("Model");
    expect(screen.getByRole("option", { name: /Nemotron 3.5 Super \(free\) · OpenRouter · ~2.5s · free, may expire/ })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: /DeepSeek V4 Pro · Nabh · ~5s$/ })).toBeInTheDocument();
    await userEvent.selectOptions(select, "custom:nabh:deepseek-v4-pro");
    expect(api.chooseModel).toHaveBeenCalledWith("custom:nabh:deepseek-v4-pro");
  });

  it("says so when XENIO switched by itself because a model stopped working", async () => {
    const api = new FakeApi();
    await renderApp(api, "chat");
    act(() => api.emit("model.changed", { model: "custom:nabh:deepseek-v4-pro", was: "openrouter:particle-ai/particle-1:free", why: "OpenRouter says it is no longer free" }));
    expect(await screen.findByText(/particle-1:free stopped working \(OpenRouter says it is no longer free\)\. Now using deepseek-v4-pro/)).toBeInTheDocument();
  });
});
