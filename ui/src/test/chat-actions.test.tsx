import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { Message } from "../api/types";
import { chatMarkdown, shareHeading } from "../components/Share";
import { FakeApi, renderApp, snapshot } from "./fakes";

const chat: Message[] = [
  { id: "t1-u", turn: "t1", role: "user", text: "what is aes", at: "" },
  { id: "t1-a", turn: "t1", role: "assistant", text: "## AES\n\nA **block cipher**.\n\n```python\nprint(1)\n```", ok: true, actions: [], sources: [], at: "" },
  { id: "t2-u", turn: "t2", role: "user", text: "and des?", at: "" },
  { id: "t2-a", turn: "t2", role: "assistant", text: "DES is older. <<next: Compare them | Quiz me>>", ok: true, actions: [], sources: [], at: "" },
];

async function open(api = new FakeApi()) {
  api.snap = snapshot({ conversation: chat });
  const out = await renderApp(api, "chat");
  await screen.findByText("what is aes");
  return { api, ...out };
}

describe("edit, retry and branch, as in ChatGPT and Claude", () => {
  it("your message can be edited in place and sent again, saying what it replaces", async () => {
    const { api } = await open();
    const edits = screen.getAllByRole("button", { name: "Edit your message" });
    expect(edits).toHaveLength(2);
    await userEvent.click(edits[0]!);
    const box = screen.getByRole("textbox", { name: "Edit your message" });
    expect(box).toHaveValue("what is aes");
    expect(screen.getByText("Sending replaces the 3 messages after this.")).toBeInTheDocument();
    await userEvent.clear(box);
    await userEvent.type(box, "what is aes-256{Enter}");
    expect(api.editMessage).toHaveBeenCalledWith("t1-u", "what is aes-256");
    await waitFor(() => expect(screen.queryByRole("textbox", { name: "Edit your message" })).toBeNull());
  });

  it("Escape and Cancel leave it as it was, and an unchanged message is not sent", async () => {
    const { api } = await open();
    await userEvent.click(screen.getAllByRole("button", { name: "Edit your message" })[1]!);
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("textbox", { name: "Edit your message" })).toBeNull();
    await userEvent.click(screen.getAllByRole("button", { name: "Edit your message" })[1]!);
    await userEvent.click(within(screen.getByRole("textbox", { name: "Edit your message" }).closest(".msg-edit") as HTMLElement).getByRole("button", { name: "Send" }));
    expect(api.editMessage).not.toHaveBeenCalled();
  });

  it("a refused edit says why and stays open", async () => {
    const api = new FakeApi();
    api.editMessage.mockRejectedValue(new Error("XENIO is paused: resume it to send a request"));
    await open(api);
    await userEvent.click(screen.getAllByRole("button", { name: "Edit your message" })[1]!);
    await userEvent.type(screen.getByRole("textbox", { name: "Edit your message" }), " again{Enter}");
    expect(await screen.findByRole("alert")).toHaveTextContent("XENIO is paused");
    expect(screen.getByRole("textbox", { name: "Edit your message" })).toBeInTheDocument();
  });

  it("only the newest answer can be asked again; any answer can start a branch", async () => {
    const { api } = await open();
    const retry = screen.getAllByRole("button", { name: "Get a new answer" });
    expect(retry).toHaveLength(1);
    await userEvent.click(retry[0]!);
    expect(api.regenerate).toHaveBeenCalledWith("t2-a");
    const branches = screen.getAllByRole("button", { name: "Branch in a new chat" });
    expect(branches).toHaveLength(2);
    await userEvent.click(branches[0]!);
    expect(api.branch).toHaveBeenCalledWith("t1-a");
  });

  it("while XENIO answers, nothing can change under it", async () => {
    const { api } = await open();
    act(() => {
      api.emit("chat.user", { id: "t3-u", turn: "t3", role: "user", text: "more", at: "" });
      api.emit("chat.chunk", { turn: "t3", text: "Sure" });
    });
    await waitFor(() => expect(screen.queryAllByRole("button", { name: "Edit your message" })).toHaveLength(0));
    expect(screen.queryByRole("button", { name: "Get a new answer" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Branch in a new chat" })).toBeNull();
  });
});

describe("share the whole chat", () => {
  it("makes one page of every message, drawn as the chat draws it, with no controls in it", async () => {
    const api = new FakeApi();
    api.chats.mockResolvedValue({ chats: [], current: "chat_00000000000000a1" });
    api.chatAll.mockResolvedValue({ id: "chat_00000000000000a1", title: "what is aes", messages: chat });
    await open(api);
    await userEvent.click(screen.getByRole("button", { name: "Share this chat" }));
    const dialog = screen.getByRole("dialog", { name: "Share this chat" });
    await userEvent.click(within(dialog).getByRole("button", { name: /Save as PDF/ }));
    await waitFor(() => expect(api.saveShare).toHaveBeenCalled(), { timeout: 5000 });
    const [title, html, format] = api.saveShare.mock.calls[0]!;
    expect(title).toBe("what is aes");
    expect(format).toBe("pdf");
    expect(html.startsWith("<!doctype html>")).toBe(true);
    const page = new DOMParser().parseFromString(html, "text/html");
    expect(page.title).toBe("what is aes · XENIO");
    expect(page.querySelectorAll(".msg--user")).toHaveLength(2);
    expect(page.querySelectorAll(".msg--assistant")).toHaveLength(2);
    expect(page.querySelector(".rich__heading")?.textContent).toBe("AES");
    expect(page.querySelector(".term__code .tok-keyword, .term__code .tok-fn")).not.toBeNull();  // coloured, as on screen
    expect(page.querySelector("button, script, .msg__tools, .msg-edit")).toBeNull();
    expect(page.querySelector(".share-doc__brand")?.textContent).toContain("XENIO");
    expect(page.querySelector(".share-doc__meta")?.textContent).not.toMatch(/my Mac|personal AI/);
    expect(await within(dialog).findByText("~/Downloads/XENIO - A chat.pdf")).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole("button", { name: /Show in Finder/ }));
    expect(api.openShare).toHaveBeenCalledWith("XENIO - A chat.pdf", true);
    expect(within(dialog).getByRole("button", { name: /Open the PDF/ })).toBeInTheDocument();
    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.queryByRole("dialog", { name: "Share this chat" })).toBeNull();
  });

  it("nothing to share says so", async () => {
    const api = new FakeApi();
    api.chats.mockResolvedValue({ chats: [], current: null });
    await renderApp(api, "chat");
    await userEvent.click(await screen.findByRole("button", { name: "Share this chat" }));
    await userEvent.click(screen.getByRole("button", { name: /Save as PDF/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("write something first");
    expect(api.saveShare).not.toHaveBeenCalled();
  });

  it("the heading is how the chat began, in full; a very long one ends at a word", () => {
    expect(shareHeading("explain me the concept of transformers and neural networks and…", [{ ...chat[0]!, text: "explain me the concept of transformers and neural networks and whatever i need to understand llm" }]))
      .toBe("explain me the concept of transformers and neural networks and whatever i need to understand llm");
    const long = shareHeading("t", [{ ...chat[0]!, text: "word ".repeat(80) }]);
    expect(long.endsWith("word…")).toBe(true);
    expect(long.length).toBeLessThanOrEqual(201);
  });

  it("as Markdown: both sides, without the next-step line", () => {
    const md = chatMarkdown({ title: "what is aes", messages: chat });
    expect(md).toContain("# what is aes");
    expect(md).toContain("**You:**\n\nwhat is aes");
    expect(md).toContain("**XENIO:**\n\nDES is older.");
    expect(md).not.toContain("<<next");
  });
});

describe("diagrams for a phone", () => {
  it("a left-to-right flowchart is drawn top-to-bottom, and nothing else changes", async () => {
    const { verticalFlows } = await import("../components/RichText");
    expect(verticalFlows("```mermaid\nflowchart LR\n  A --> B\n  subgraph S\n    direction LR\n  end\n```")).toBe("```mermaid\nflowchart TB\n  A --> B\n  subgraph S\n    direction TB\n  end\n```");
    expect(verticalFlows("```mermaid\ngraph RL\nA-->B\n```")).toBe("```mermaid\ngraph TB\nA-->B\n```");
    expect(verticalFlows("```mermaid\nsequenceDiagram\nA->>B: hi\n```")).toBe("```mermaid\nsequenceDiagram\nA->>B: hi\n```");
    expect(verticalFlows("flowchart LR is a phrase in prose")).toBe("flowchart LR is a phrase in prose");
  });
});

describe("what XENIO did", () => {
  const answer = (actions: string[]): Message[] => [
    { id: "w1-u", turn: "w1", role: "user", text: "look at this site", at: "" },
    { id: "w1-a", turn: "w1", role: "assistant", text: "It is a messaging service.", ok: true, actions, sources: [], at: "" }];

  it("many steps are one line that opens, and what did not work is said on it", async () => {
    const api = new FakeApi();
    const fail = "[FAILED] browser_exec: Loading the homepage - browser_exec failed: unknown error";
    api.snap = snapshot({ conversation: answer(["[FAILED] web_extract: https://example.org - not allowed", fail, fail, fail,
      ...Array.from({ length: 20 }, (_, i) => `[done] browser_exec: Reading page ${i + 1}`)]) });
    await renderApp(api, "chat");
    const line = (await screen.findByText("24 steps")).closest("details")!;
    expect(line).not.toHaveAttribute("open");
    expect(line.querySelector("summary")).toHaveTextContent("4 didn't work");
    await userEvent.click(line.querySelector("summary")!);
    expect(line).toHaveAttribute("open");
    expect(line.querySelectorAll("li")).toHaveLength(22);  // the same step three times is one row
    expect(line).toHaveTextContent("Loading the homepage - unknown error ×3");
    expect(line).toHaveTextContent("Reading a web page: https://example.org");
    expect(line).not.toHaveTextContent("browser_exec");
  });

  it("a few steps stay as they are", async () => {
    const api = new FakeApi();
    api.snap = snapshot({ conversation: answer(["[done] opened a page in Safari", "[NOT CONFIRMED] xenio_open_app: Notes"]) });
    await renderApp(api, "chat");
    expect(await screen.findByText("opened a page in Safari")).toBeVisible();
    expect(screen.getByText("Not confirmed")).toBeVisible();
    expect(screen.queryByText(/\d+ steps/)).toBeNull();
  });
});

describe("sources, the way ChatGPT shows them", () => {
  const searched: Message[] = [
    { id: "s1-u", turn: "s1", role: "user", text: "is narendra modi still pm of india!?", at: "" },
    { id: "s1-a", turn: "s1", role: "assistant", text: "Yes, he is still the Prime Minister.\n\nSources: pmindia.gov.in/en/pms-profile/, en.wikipedia.org/wiki/Narendra_Modi", ok: true,
      actions: ["[done] web_search: is Narendra Modi still Prime Minister of India 2026", "[done] opened a page in Safari"],
      sources: [{ title: "Narendra Modi", url: "https://en.wikipedia.org/wiki/Narendra_Modi" }, { title: "PM's profile", url: "https://www.pmindia.gov.in/en/pms-profile/" }, { title: "A story", url: "https://example.org/a" }], at: "" },
  ];

  it("one quiet line under the answer, no sources written into it and no search line", async () => {
    const api = new FakeApi();
    api.snap = snapshot({ conversation: searched });
    await renderApp(api, "chat");
    await screen.findByText("Yes, he is still the Prime Minister.");
    expect(screen.queryByText(/pmindia.gov.in\/en\/pms-profile/)).toBeNull();
    expect(screen.queryByText(/web_search/)).toBeNull();
    expect(screen.getByText("opened a page in Safari")).toBeInTheDocument();  // what XENIO did still shows
    const summary = screen.getByText(/Searched the web · 3 sources/);
    expect(summary.closest("details")).not.toHaveAttribute("open");
    expect(screen.getByText("en.wikipedia.org, pmindia.gov.in +1")).toBeInTheDocument();
    await userEvent.click(summary);
    expect(summary.closest("details")).toHaveAttribute("open");
    expect(screen.getByRole("link", { name: /PM's profile/ })).toHaveAttribute("href", "https://www.pmindia.gov.in/en/pms-profile/");
  });

  it("an answer that is only a sources line is left as it is", async () => {
    const { withoutSourcesLine } = await import("../components/Conversation");
    expect(withoutSourcesLine("Sources: a, b")).toBe("Sources: a, b");
    expect(withoutSourcesLine("Answer.\n\n**Sources:**\n- a\n- b")).toBe("Answer.");
    expect(withoutSourcesLine("Open sources: are they safe?\nyes")).toBe("Open sources: are they safe?\nyes");
  });
});

describe("sending while XENIO restarts", () => {
  it("unreachable or still starting: sent again quietly; a timeout is never sent twice", async () => {
    const { ApiError } = await import("../api/client");
    const api = new FakeApi();
    api.chat.mockRejectedValueOnce(new ApiError("XENIO is not reachable.", 0)).mockRejectedValueOnce(new ApiError("XENIO is still starting", 503));
    await open(api);
    const box = screen.getByRole("textbox", { name: /Message XENIO|Ask or tell XENIO/i });
    await userEvent.type(box, "hello{Enter}");
    await waitFor(() => expect(api.chat).toHaveBeenCalledTimes(3), { timeout: 4000 });
    await waitFor(() => expect(box).toHaveValue(""));
    expect(screen.queryByText("Not sent")).toBeNull();

    api.chat.mockClear();
    api.chat.mockRejectedValueOnce(new ApiError("XENIO did not answer in time", 504));
    await userEvent.type(box, "again{Enter}");
    expect(await screen.findByText("Not sent")).toBeInTheDocument();
    expect(api.chat).toHaveBeenCalledTimes(1);
    expect(box).toHaveValue("again");  // kept, to send again
  });
});
