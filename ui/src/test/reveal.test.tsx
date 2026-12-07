import { act, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeApi, renderApp } from "./fakes";

const LONG = Array.from({ length: 60 }, (_, i) => `word${i}`).join(" ");

const answerText = () => document.querySelector(".msg--assistant:last-of-type .rich")?.textContent ?? "";

describe("an answer is written out word by word", () => {
  it("a burst that arrives at once is revealed in whole words, then all of it, and the finished message goes on from there", async () => {
    const api = new FakeApi();
    await renderApp(api, "chat");
    act(() => {
      api.emit("chat.user", { id: "t1-u", turn: "t1", role: "user", text: "hello", at: "" });
      api.emit("chat.chunk", { turn: "t1", text: LONG });
    });
    await waitFor(() => expect(answerText().length).toBeGreaterThan(0));
    const early = answerText();
    expect(early.length).toBeLessThan(LONG.length);           // not the whole burst at once
    expect(LONG.startsWith(early)).toBe(true);
    expect(LONG[early.length] === " " || early.length === LONG.length).toBe(true);  // never half a word
    act(() => api.emit("chat.done", { id: "t1-a", turn: "t1", role: "assistant", text: LONG, ok: true, actions: [], sources: [], at: "" }));
    const after = answerText();
    expect(after.length).toBeGreaterThanOrEqual(early.length); // the finished message does not start over
    expect(after.length).toBeLessThan(LONG.length);
    expect(screen.queryByRole("button", { name: "Copy the answer" })).toBeNull();  // its tools wait for its words
    await waitFor(() => expect(answerText()).toBe(LONG), { timeout: 3000 });
    expect(await screen.findByRole("button", { name: "Copy the answer" })).toBeInTheDocument();
  });

  it("an answer that was already there is shown whole at once", async () => {
    const api = new FakeApi();
    api.snap = { ...api.snap, conversation: [{ id: "a", turn: "t0", role: "assistant", text: LONG, ok: true, actions: [], sources: [], at: "" }] } as never;
    await renderApp(api, "chat");
    await waitFor(() => expect(answerText().length).toBeGreaterThan(0));
    expect(answerText()).toBe(LONG);  // the first time it is on screen, all of it
  });

  it("a chat opened from history while the chat is on screen is shown whole, every answer in it", async () => {
    const api = new FakeApi();
    await renderApp(api, "chat");
    act(() => api.emit("chat.opened", { conversation: [
      { id: "h1-u", turn: "h1", role: "user", text: "old question", at: "" },
      { id: "h1-a", turn: "h1", role: "assistant", text: LONG, ok: true, actions: [], sources: [], at: "" },
    ] }));
    await waitFor(() => expect(answerText().length).toBeGreaterThan(0));
    expect(answerText()).toBe(LONG);
    expect(document.querySelector(".msg--arrived, .msg--writing")).toBeNull();
    expect(screen.getByRole("button", { name: "Copy the answer" })).toBeInTheDocument();
  });
});
