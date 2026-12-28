import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { Message } from "../api/types";
import { approval, assistant, FakeApi, renderApp, snapshot } from "./fakes";

const said = (n: number, role: "user" | "assistant", text: string): Message => ({ id: `m${n}`, turn: `t${Math.ceil(n / 2)}`, role, text, at: "2026-11-03T10:00:00" } as unknown as Message);
const talk = [said(1, "user", "first question"), said(2, "assistant", "first answer"), said(3, "user", "second question"), said(4, "assistant", "second answer")];

describe("the Chat page", () => {
  it("is in the menu, right after Home, and has no orb", async () => {
    const { container } = await renderApp(new FakeApi(), "chat");
    const links = within(screen.getByRole("navigation", { name: "Mission Control" })).getAllByRole("link").map((a) => a.textContent);
    expect(links.indexOf("Chat")).toBe(links.indexOf("Home") + 1);
    expect(await screen.findByRole("heading", { name: "Chat" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Chat" })).toHaveAttribute("aria-current", "page");
    expect(await screen.findByText("What does my day look like?")).toBeInTheDocument();
    expect(container.querySelector("[data-state]")).toBeNull();
    expect(screen.queryByRole("img", { name: /^XENIO:/ })).toBeNull();
  });

  it("shows the whole conversation", async () => {
    const api = new FakeApi();
    api.snap = snapshot({ conversation: talk });
    await renderApp(api, "chat");
    for (const words of ["first question", "first answer", "second question", "second answer"]) expect(await screen.findByText(words)).toBeInTheDocument();
    expect(screen.queryByText("What does my day look like?")).toBeNull();
  });

  it("a typed message is answered on screen, not out loud", async () => {
    const api = new FakeApi();
    await renderApp(api, "chat");
    await screen.findByText("What does my day look like?");
    await userEvent.type(document.getElementById("composer-input") as HTMLTextAreaElement, "hello{Enter}");
    await waitFor(() => expect(api.chat).toHaveBeenCalled());
    expect(api.chat.mock.calls[0]!.slice(0, 3)).toEqual(["hello", "text", true]);
    expect(screen.getByText(/Replies stay on screen here/)).toBeInTheDocument();
    expect(screen.getByText("XENIO can make mistakes. Check important info.")).toBeInTheDocument();
  });

  it("sends a long pasted prompt whole, and shows it with its own line breaks", async () => {
    // 2026-12-06: a 5,000+ character prompt was cut at 4,000 mid-sentence and shown as one paragraph
    const api = new FakeApi();
    const prompt = "# ROLE: EXAM ANALYST\n\n1. Syllabus\n2. PYQs\n\n" + "Map every question to its unit. ".repeat(200) + "THE END";
    api.snap = snapshot({ conversation: [said(1, "user", prompt)] });
    await renderApp(api, "chat");
    const shown = await screen.findByText((_, el) => el?.classList.contains("msg__text") === true && el.textContent === prompt);
    expect(shown.textContent).toContain("\n1. Syllabus\n");
    const box = document.getElementById("composer-input") as HTMLTextAreaElement;
    expect(box.hasAttribute("maxlength")).toBe(false);
    await userEvent.click(box);
    await userEvent.paste(prompt);
    await userEvent.keyboard("{Enter}");
    await waitFor(() => expect(api.chat).toHaveBeenCalled());
    expect(api.chat.mock.calls[0]![0]).toBe(prompt);  // all of it, ending with "THE END"
  });

  it("says when a message is too long instead of cutting it", async () => {
    const api = new FakeApi();
    await renderApp(api, "chat");
    await screen.findByText("What does my day look like?");
    await userEvent.click(document.getElementById("composer-input") as HTMLTextAreaElement);
    await userEvent.paste("x".repeat(32_001));
    expect(await screen.findByText(/32,001 characters; XENIO takes up to 32,000/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
    await userEvent.keyboard("{Enter}");
    expect(api.chat).not.toHaveBeenCalled();
  });

  it("says what XENIO is doing only while it is doing it", async () => {
    const api = new FakeApi();
    await renderApp(api, "chat");
    await screen.findByText("What does my day look like?");
    expect(screen.queryByRole("status")).toBeNull();
    act(() => api.emit("assistant.state", assistant({ state: "SEARCHING", turn: "t1", tool: "web_search" }) as unknown as Record<string, unknown>));
    expect(await screen.findByText("Looking it up: searching the web.")).toBeInTheDocument();
    act(() => api.emit("assistant.state", assistant({ state: "COMPLETED" }) as unknown as Record<string, unknown>));
    await waitFor(() => expect(screen.queryByText(/Looking it up/)).toBeNull());
  });

  it("asks for approval right there", async () => {
    const api = new FakeApi();
    api.snap = snapshot({ approvals: [approval()], assistant: assistant({ state: "WAITING_APPROVAL", approvals: 1, turn: "t1" }) });
    await renderApp(api, "chat");
    expect(await screen.findByRole("article", { name: /Approval needed: run: pip install requests/ })).toBeInTheDocument();
  });

  it("starts a new conversation, and leads back to talking", async () => {
    const api = new FakeApi();
    await renderApp(api, "chat");
    await userEvent.click(await screen.findByRole("button", { name: "New conversation" }));
    expect(api.newConversation).toHaveBeenCalled();
    expect(screen.getByRole("link", { name: "Talk to XENIO" })).toHaveAttribute("href", "#/home");
  });
});

describe("Home", () => {
  it("shows XENIO's agent and none of the chat, with a way to it", async () => {
    const api = new FakeApi();
    api.snap = snapshot({ conversation: talk });
    const { container } = await renderApp(api, "home");
    expect(await screen.findByRole("link", { name: "Open the chat" })).toHaveAttribute("href", "#/chat");
    for (const m of talk) expect(screen.queryByText(m.text)).toBeNull(); // said before this page opened: not said again
    expect(container.querySelector(".agent-figure[data-state]")).not.toBeNull();
  });
});

describe("your chats", () => {
  const daysAgo = (n: number) => new Date(Date.now() - n * 86_400_000 - new Date().getTimezoneOffset() * 60_000).toISOString().slice(0, 19); // local time, as XENIO writes it: in UTC this failed every night until 05:30 in India
  const today = daysAgo(0);
  const chat = (id: string, title: string, updated = today) => ({ id, title, created: updated, updated, messages: 2, imported: false });
  const list = () => within(screen.getByRole("complementary", { name: "Your chats" }));

  it("lists them newest first, by when, and marks the one on screen", async () => {
    const api = new FakeApi();
    api.chats.mockResolvedValue({ chats: [chat("chat_a", "Fix my notes"), chat("chat_b", "Teach me gravity", daysAgo(1)), chat("chat_c", "An old one", daysAgo(90))], current: "chat_a" });
    await renderApp(api, "chat");
    expect(await list().findByRole("button", { name: "Fix my notes" })).toHaveAttribute("aria-current", "true");
    expect(list().getByRole("button", { name: "Teach me gravity" })).not.toHaveAttribute("aria-current");
    for (const heading of ["Today", "Yesterday", "Earlier"]) expect(list().getByText(heading)).toBeInTheDocument();
    expect(list().getByText("Kept on this Mac only.")).toBeInTheDocument();
  });

  it("says so when there are none yet", async () => {
    await renderApp(new FakeApi(), "chat");
    expect(await list().findByText("Your chats will be kept here.")).toBeInTheDocument();
  });

  it("opens one, and its words arrive by the live event", async () => {
    const api = new FakeApi();
    api.chats.mockResolvedValue({ chats: [chat("chat_b", "Teach me gravity")], current: null });
    await renderApp(api, "chat");
    await userEvent.click(await list().findByRole("button", { name: "Teach me gravity" }));
    expect(api.changeChat).toHaveBeenCalledWith("chat_b", "open");
    act(() => api.emit("chat.opened", { id: "chat_b", conversation: [said(1, "user", "what is gravity"), said(2, "assistant", "a pull between masses")] }));
    expect(await screen.findByText("a pull between masses")).toBeInTheDocument();
    expect(screen.queryByText("What does my day look like?")).toBeNull();
  });

  it("does not switch chats while XENIO is answering", async () => {
    const api = new FakeApi();
    api.chats.mockResolvedValue({ chats: [chat("chat_b", "Teach me gravity")], current: null });
    api.snap = snapshot({ assistant: assistant({ state: "THINKING", turn: "t1" }) });
    await renderApp(api, "chat");
    await userEvent.click(await list().findByRole("button", { name: "Teach me gravity" }));
    expect(api.changeChat).not.toHaveBeenCalled();
  });

  it("a failure to open is said", async () => {
    const api = new FakeApi();
    api.chats.mockResolvedValue({ chats: [chat("chat_b", "Teach me gravity")], current: null });
    api.changeChat.mockRejectedValue(new Error("that chat is not there any more"));
    await renderApp(api, "chat");
    await userEvent.click(await list().findByRole("button", { name: "Teach me gravity" }));
    expect(await screen.findByText(/not there any more/)).toBeInTheDocument();
  });

  it("deletes only after asking", async () => {
    const api = new FakeApi();
    api.chats.mockResolvedValue({ chats: [chat("chat_b", "Teach me gravity")], current: null });
    await renderApp(api, "chat");
    await userEvent.click(await list().findByRole("button", { name: "More for Teach me gravity" }));
    await userEvent.click(list().getByRole("menuitem", { name: "Delete" }));
    expect(api.changeChat).not.toHaveBeenCalled();
    await userEvent.click(list().getByRole("button", { name: "Keep" }));
    expect(api.changeChat).not.toHaveBeenCalled();
    await userEvent.click(list().getByRole("button", { name: "More for Teach me gravity" }));
    await userEvent.click(list().getByRole("menuitem", { name: "Delete" }));
    await userEvent.click(list().getByRole("button", { name: "Delete" }));
    expect(api.changeChat).toHaveBeenCalledWith("chat_b", "delete");
  });

  // 2026-12-15: "pin chats, and Phantom Mode chats told apart from normal ones, like Claude and ChatGPT"
  it("pins, renames, and keeps Phantom Mode chats apart", async () => {
    const api = new FakeApi();
    api.chats.mockResolvedValue({ chats: [{ ...chat("chat_a", "Weekly DSA Progress Report"), pinned: true },
                                          { ...chat("chat_p", "Reply to Riya on WhatsApp"), kind: "phantom" as const },
                                          chat("chat_b", "Paneer Fried Rice Recipe")], current: null });
    await renderApp(api, "chat");
    expect(await list().findByText("Pinned")).toBeInTheDocument();
    expect(list().queryByText("Reply to Riya on WhatsApp")).toBeNull(); // it stands in its own part
    await userEvent.click(list().getByRole("button", { name: "More for Weekly DSA Progress Report" }));
    await userEvent.click(list().getByRole("menuitem", { name: "Unpin" }));
    expect(api.changeChat).toHaveBeenCalledWith("chat_a", "unpin");
    await userEvent.click(list().getByRole("button", { name: "More for Paneer Fried Rice Recipe" }));
    await userEvent.click(list().getByRole("menuitem", { name: "Pin" }));
    expect(api.changeChat).toHaveBeenCalledWith("chat_b", "pin");
    await userEvent.click(list().getByRole("button", { name: "More for Paneer Fried Rice Recipe" }));
    await userEvent.click(list().getByRole("menuitem", { name: "Rename" }));
    const box = list().getByRole("textbox", { name: "Chat name" });
    await userEvent.clear(box);
    await userEvent.type(box, "Dinner ideas{Enter}");
    expect(api.renameChat).toHaveBeenCalledWith("chat_b", "Dinner ideas");
    expect(api.renameChat).toHaveBeenCalledTimes(1);
    await userEvent.click(list().getByRole("tab", { name: "Reflex" }));
    expect(list().getByLabelText("Phantom Mode")).toBeInTheDocument();
    expect(list().getByText("Reply to Riya on WhatsApp")).toBeInTheDocument();
    expect(list().queryByText("Paneer Fried Rice Recipe")).toBeNull();
  });

  // 2026-12-27: "divide these into 3": normal chats, Reflex and Phantom Mode, and the evening calls
  it("has three parts, opens the one you are in, and searches in all of them", async () => {
    const api = new FakeApi();
    const all = [chat("chat_b", "Paneer Fried Rice Recipe"), { ...chat("chat_r", "Open the second reel"), kind: "reflex" as const }, { ...chat("chat_e", "Evening call, Sun 27 Dec"), kind: "evening" as const }];
    api.chats.mockResolvedValue({ chats: all, current: "chat_e" });
    await renderApp(api, "chat");
    expect(await list().findByText("Evening call, Sun 27 Dec")).toBeInTheDocument();
    expect(list().getAllByRole("tab").map((t) => [t.textContent, t.getAttribute("aria-selected")])).toEqual([["Chats", "false"], ["Reflex", "false"], ["Evening", "true"]]);
    expect(list().queryByText("Open the second reel")).toBeNull();
    await userEvent.click(list().getByRole("tab", { name: "Chats" }));
    expect(list().getByText("Paneer Fried Rice Recipe")).toBeInTheDocument();
    expect(list().queryByText("Evening call, Sun 27 Dec")).toBeNull();
    await userEvent.type(list().getByRole("searchbox"), "e");
    expect(await list().findByLabelText("Evening call")).toBeInTheDocument();
    expect(list().getByLabelText("Reflex")).toBeInTheDocument();
    expect(list().queryByRole("tab")).toBeNull();
  });

  it("deletes them all only after asking", async () => {
    const api = new FakeApi();
    await renderApp(api, "chat");
    await userEvent.click(await list().findByRole("button", { name: "Delete all chats" }));
    expect(api.deleteAllChats).not.toHaveBeenCalled();
    await userEvent.click(list().getByRole("button", { name: "Yes, delete all" }));
    expect(api.deleteAllChats).toHaveBeenCalled();
  });

  it("searches as you type", async () => {
    const api = new FakeApi();
    await renderApp(api, "chat");
    await userEvent.type(await screen.findByRole("searchbox", { name: "Search your chats" }), "zebra");
    await waitFor(() => expect(api.chats).toHaveBeenCalledWith("zebra", expect.anything()));
    expect(await list().findByText("No chat has those words.")).toBeInTheDocument();
  });

  it("starts a new chat from the list, and can be tucked away", async () => {
    const api = new FakeApi();
    await renderApp(api, "chat");
    await userEvent.click(await list().findByRole("button", { name: "New chat" }));
    expect(api.newConversation).toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Hide your chats" }));
    expect(screen.queryByRole("complementary", { name: "Your chats" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Show your chats" }));
    expect(screen.getByRole("complementary", { name: "Your chats" })).toBeInTheDocument();
  });

  it("refreshes when a reply ends or a chat is deleted", async () => {
    const api = new FakeApi();
    await renderApp(api, "chat");
    await list().findByText("Your chats will be kept here.");
    const before = api.chats.mock.calls.length;
    act(() => api.emit("chats.changed", {}));
    await waitFor(() => expect(api.chats.mock.calls.length).toBeGreaterThan(before));
  });
});

describe("what a reply offers next", () => {
  const offered = { ...said(2, "assistant", "Recursion is a function calling itself."), next: ["Walk through factorial(3)", "Show it as a diagram"] } as Message;

  it("shows as buttons under the newest reply, and a tap sends it, on screen only", async () => {
    const api = new FakeApi();
    api.snap = snapshot({ conversation: [said(1, "user", "what is recursion"), offered] });
    await renderApp(api, "chat");
    await userEvent.click(await screen.findByRole("button", { name: "Show it as a diagram" }));
    await waitFor(() => expect(api.chat).toHaveBeenCalled());
    expect(api.chat.mock.calls[0]!.slice(0, 3)).toEqual(["Show it as a diagram", "text", true]);
  });

  it("only under the newest one", async () => {
    const api = new FakeApi();
    api.snap = snapshot({ conversation: [said(1, "user", "q"), offered, said(3, "user", "another"), said(4, "assistant", "more")] });
    await renderApp(api, "chat");
    await screen.findByText("more");
    expect(screen.queryByRole("group", { name: "What next?" })).toBeNull();
  });

  it("goes away while XENIO is working", async () => {
    const api = new FakeApi();
    api.snap = snapshot({ conversation: [said(1, "user", "q"), offered] });
    await renderApp(api, "chat");
    await screen.findByRole("group", { name: "What next?" });
    act(() => api.emit("assistant.state", assistant({ state: "THINKING", turn: "t9" }) as unknown as Record<string, unknown>));
    await waitFor(() => expect(screen.queryByRole("group", { name: "What next?" })).toBeNull());
  });

  it("are not on Home, which is for talking", async () => {
    const api = new FakeApi();
    api.snap = snapshot({ conversation: [said(1, "user", "q"), offered] });
    await renderApp(api, "home");
    await screen.findByRole("button", { name: "Speak to XENIO" });
    expect(screen.queryByRole("button", { name: "Walk through factorial(3)" })).toBeNull();
  });
});

describe("the Learn page, made simple", () => {
  it("is one box that takes you to the chat", async () => {
    const api = new FakeApi();
    await renderApp(api, "learn");
    const box = await screen.findByPlaceholderText(/What do you want to learn/);
    await userEvent.type(box, "gravity");
    await userEvent.click(screen.getByRole("button", { name: /Learn it in chat/ }));
    await waitFor(() => expect(api.chat).toHaveBeenCalled());
    expect(api.chat.mock.calls[0]!.slice(0, 3)).toEqual(["Teach me gravity", "text", true]);
    expect(window.location.hash).toBe("#/chat");
    expect(api.changeLearning).not.toHaveBeenCalled();
  });

  it("a whole lesson is still there, under more options, for when it is wanted", async () => {
    const api = new FakeApi();
    api.changeLearning.mockResolvedValue({ ok: true, lesson: 1 } as never);
    await renderApp(api, "learn");
    await userEvent.type(await screen.findByPlaceholderText(/What do you want to learn/), "gravity");
    await userEvent.click(screen.getByText("More options"));
    await userEvent.click(screen.getByRole("button", { name: /Write me a whole lesson instead/ }));
    await waitFor(() => expect(api.changeLearning).toHaveBeenCalledWith(expect.objectContaining({ action: "compose", topic: "gravity" })));
    expect(api.chat).not.toHaveBeenCalled();
  });
});
