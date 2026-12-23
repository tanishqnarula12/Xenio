import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { BriefCard } from "../components/BriefCard";
import { TodayPage } from "../pages/Today";
import { AppController } from "../state/controller";
import { AppProvider } from "../state/context";
import { Store } from "../state/store";
import { Speaker } from "../voice/audio";
import { agreed, assistant, counts, FakeApi, fakeBrief, mailState, need, renderApp } from "./fakes";

/** Today: the daily brief, from the real sources, with the one thing first. */

function mount(api: FakeApi) {
  const store = new Store();
  return render(<AppProvider store={store} app={new AppController(api, store)}><TodayPage /></AppProvider>);
}

describe("Today: the daily brief", () => {
  it("shows the greeting, the facts, the one thing and every section", async () => {
    const api = new FakeApi();
    mount(api);
    expect(await screen.findByRole("heading", { level: 1, name: /Good morning/ })).toBeInTheDocument();
    expect(screen.getByText("1 important email from Priya.")).toBeInTheDocument();
    const one = screen.getByRole("link", { name: /Your one thing.*Keep your 4-day streak/ });
    expect(one).toHaveAttribute("href", "#/practice/1");
    expect(within(screen.getByRole("region", { name: "Schedule" })).getByText("Standup")).toBeInTheDocument();
    expect(within(screen.getByRole("region", { name: "Email" })).getByText("Offer letter").closest("a"))
      .toHaveAttribute("href", "https://mail.google.com/mail/?authuser=owner%40gmail.com#all/m1");
    const dsa = within(screen.getByRole("region", { name: "DSA" }));
    expect(dsa.getByText("Two Sum")).toBeInTheDocument();
    expect(dsa.getByText(/2 re-solves due/)).toBeInTheDocument();
    const tasks = within(screen.getByRole("region", { name: "Tasks & reminders" }));
    expect(tasks.getByText("Pay rent")).toBeInTheDocument();
    expect(tasks.getByText("overdue")).toBeInTheDocument();
    expect(tasks.getByText("call mom")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Last backup was 3 days ago/ })).toBeInTheDocument();
    expect(api.briefOp).toHaveBeenCalledWith("seen");  // opened: today's brief counts as read
  });

  const post = { available: true, on: true, account: "sam@example.com", outreach: true, did: "", next: "", matters: [], coming: [], today: counts({ sent: 3, alone: 1, first: 2 }), yesterday: counts({ sent: 14, first: 10, follow: 4, answered: 2, interested: 1 }) };
  const wants = [need({ kind: "letter", do: "", title: "Acme is interested", href: "#/mail/L1", action: "Read it" }), need({ rank: 3, kind: "todo", do: "seen", id: "m1", title: "Send your transcript", text: "For Bolt, due tomorrow.", thread: "t2", href: "#/mail", action: "Done" }),
    need({ rank: 4, kind: "task", do: "", thread: "", title: "Finish: Pay rent", text: "It was due 2026-12-10.", href: "#/tasks", action: "Open tasks" })];
  const first = { kind: "letter" as const, title: "Acme is interested", why: wants[0]!.text, href: "#/mail/L1", action: "Read it" };

  it("puts what needs you first: the first of it as the one thing, the rest below, each done or opened with one press", async () => {
    const api = new FakeApi();
    api.brief.mockResolvedValue(fakeBrief({ one_thing: first, needs: wants, sections: { ...fakeBrief().sections, mail: post } }));
    mount(api);
    expect(await screen.findByRole("link", { name: /Your one thing Acme is interested .* Read it/ })).toHaveAttribute("href", "#/mail/L1");
    const list = within(screen.getByRole("region", { name: "Also needs you" }));
    expect(list.getAllByRole("listitem")).toHaveLength(2);
    expect(list.getByRole("link", { name: "Finish: Pay rent" })).toHaveAttribute("href", "#/tasks");
    expect(list.getByRole("link", { name: "Send your transcript" })).toHaveAttribute("href", "https://mail.google.com/mail/?authuser=sam%40example.com#all/t2");
    api.brief.mockResolvedValue(fakeBrief({ one_thing: first, needs: [wants[0]!, wants[2]!], sections: { ...fakeBrief().sections, mail: post } }));
    await userEvent.click(list.getByRole("button", { name: "Done: Send your transcript" }));
    expect(api.mailOp).toHaveBeenCalledWith("seen", { id: "m1" });
    expect(await list.findByRole("listitem")).toHaveTextContent("Pay rent");
  });

  it("the one thing itself can be done right there", async () => {
    const api = new FakeApi();
    api.brief.mockResolvedValue(fakeBrief({ needs: [wants[1]!], one_thing: { kind: "todo", title: "Send your transcript", why: "For Bolt, due tomorrow.", href: "#/mail", action: "Open it" }, sections: { ...fakeBrief().sections, mail: post } }));
    mount(api);
    await userEvent.click(await screen.findByRole("button", { name: "Done: Send your transcript" }));
    expect(api.mailOp).toHaveBeenCalledWith("seen", { id: "m1" });
    expect(screen.queryByRole("region", { name: /needs you/i })).toBeNull();
  });

  it("tells in numbers what was sent, what is coming up, and what the important mail says", async () => {
    const api = new FakeApi();
    api.post = mailState({ on: true });
    api.brief.mockResolvedValue(fakeBrief({ sections: { ...fakeBrief().sections, mail: { ...post, coming: [agreed()], matters: [{ id: "m1", thread: "t1", sender: "Priya Shah", summary: "Your offer letter has to be signed by Monday.", importance: "important", deadline: "Monday", at: 1 }] } } }));
    mount(api);
    const sent = within(await screen.findByRole("region", { name: "Sent for you" }));
    expect(sent.getByRole("row", { name: "Emails sent 14 3" })).toBeInTheDocument();
    expect(sent.getByRole("row", { name: "Answered by XENIO 0 1" })).toBeInTheDocument();
    expect(sent.queryByText("Sent with your yes")).toBeNull();
    expect(within(screen.getByRole("region", { name: "Schedule" })).getByText("Interview with Acme")).toBeInTheDocument();
    const mail = within(screen.getByRole("region", { name: "Email" }));
    expect(mail.getAllByRole("listitem")).toHaveLength(1); // the same email from Gmail is not listed twice
    expect(mail.getByText("Your offer letter has to be signed by Monday.").closest("a")).toHaveAttribute("href", "https://mail.google.com/mail/?authuser=sam%40example.com#all/t1");
  });

  it("a source that could not be read says why, and nothing is made up", async () => {
    const api = new FakeApi();
    api.brief.mockResolvedValue(fakeBrief({ sections: { ...fakeBrief().sections, inbox: { available: false, reason: "Gmail is not connected" } } }));
    mount(api);
    const mail = within(await screen.findByRole("region", { name: "Email" }));
    expect(mail.getByText(/Couldn't read your email: Gmail is not connected/)).toBeInTheDocument();
    expect(mail.queryByRole("link")).toBeNull();
  });

  it("refresh makes a new one; the settings change the time and the name", async () => {
    const api = new FakeApi();
    api.brief.mockImplementation(async (fresh?: boolean) => fresh ? fakeBrief({ made: "2026-12-11T09:00:00+05:30", lines: ["Your calendar is clear."] }) : fakeBrief());
    api.briefOp.mockImplementation(async (op: string, extra?: object) => op === "settings"
      ? fakeBrief({ made: "2026-12-11T09:30:00+05:30", ...(extra && "name" in extra ? { name: String((extra as { name: string }).name) } : {}),
        settings: { on: true, time: "07:30", speak: true, name: "" } }) : { ok: true });
    mount(api);
    await userEvent.click(await screen.findByRole("button", { name: "Make the brief again" }));
    expect(api.brief).toHaveBeenLastCalledWith(true);
    expect(await screen.findByText("Your calendar is clear.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Brief settings" }));
    const dialog = within(screen.getByRole("dialog", { name: "Daily brief" }));
    await userEvent.type(dialog.getByRole("textbox", { name: "Your name for the greeting" }), "Tanishq");
    await userEvent.tab();
    expect(api.briefOp).toHaveBeenCalledWith("settings", { name: "Tanishq" });
    expect(await screen.findByRole("heading", { level: 1, name: /Good morning, Tanishq/ })).toBeInTheDocument();
    await userEvent.click(dialog.getByRole("switch", { name: /Read it out loud: on/ }));
    expect(api.briefOp).toHaveBeenCalledWith("settings", { speak: false });
  });

  it("an empty day is shown as an open day, not as missing data", async () => {
    const api = new FakeApi();
    const b = fakeBrief();
    api.brief.mockResolvedValue(fakeBrief({ one_thing: { kind: "open", title: "Your day is open", why: "Nothing urgent.", href: "#/learn", action: "Learn something" },
      sections: { ...b.sections, schedule: { available: true, events: [] }, inbox: { available: true, account: "", messages: [] }, tasks: { available: true, counts: { open: 0 }, top: [] },
        reminders: { available: true, items: [] } } }));
    mount(api);
    expect(await screen.findByText(/A clear calendar/)).toBeInTheDocument();
    expect(screen.getByText(/No email in the last two days/)).toBeInTheDocument();
    expect(screen.getByText(/Nothing pending/)).toBeInTheDocument();
  });

  it("Home has the brief with Play brief, which reads it on XENIO's voice", async () => {
    const api = new FakeApi();
    await renderApp(api, "home");
    const card = within(await screen.findByRole("region", { name: "Daily brief" }));
    expect(card.getByText("Keep your 4-day streak")).toBeInTheDocument();
    expect(card.getByRole("link", { name: /Full brief/ })).toHaveAttribute("href", "#/today");
    await userEvent.click(card.getByRole("button", { name: "Read the brief out loud" }));
    expect(api.speak).toHaveBeenCalledWith(fakeBrief().spoken);
  });

  it("never two voices: when XENIO starts talking, the brief playing on the page stops", async () => {
    const play = vi.spyOn(Speaker.prototype, "play").mockImplementation(async (_wav, events) => { events.onStart(); });
    const stop = vi.spyOn(Speaker.prototype, "stop");
    const api = new FakeApi();
    const store = new Store();
    render(<AppProvider store={store} app={new AppController(api, store)}><BriefCard /></AppProvider>);
    const card = within(await screen.findByRole("region", { name: "Today's brief" }));
    await userEvent.click(card.getByRole("button", { name: "Read the brief out loud" }));
    expect(await card.findByRole("button", { name: "Stop reading" })).toBeInTheDocument();
    const before = stop.mock.calls.length;
    act(() => store.set({ assistant: assistant({ state: "SPEAKING" }) }));
    expect(await card.findByRole("button", { name: "Read the brief out loud" })).toBeInTheDocument();
    expect(stop.mock.calls.length).toBeGreaterThan(before);
    play.mockRestore(); stop.mockRestore();
  });

  it("\"play today's brief\" in the chat: a card with Play brief and Open Today", async () => {
    const api = new FakeApi();
    const store = new Store();
    render(<AppProvider store={store} app={new AppController(api, store)}><BriefCard /></AppProvider>);
    const card = within(await screen.findByRole("region", { name: "Today's brief" }));
    expect(card.getByText("Keep your 4-day streak")).toBeInTheDocument();
    expect(card.getByRole("link", { name: /Open Today/ })).toHaveAttribute("href", "#/today");
    await userEvent.click(card.getByRole("button", { name: "Read the brief out loud" }));
    expect(api.speak).toHaveBeenCalledWith(fakeBrief().spoken);
  });
});
