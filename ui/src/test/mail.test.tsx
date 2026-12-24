import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CloudPage } from "../cloud/CloudPage";
import { MailDesk } from "../mail/MailDesk";
import type { MailAct } from "../mail/types";
import { go, home } from "../cloud/places";
import { rememberCloud } from "../phone/away";
import { agreed, digest, FakeApi, letter, mailState, need, renderApp } from "./fakes";

const desk = (patch: Parameters<typeof mailState>[0], reply: MailAct = async () => mailState(patch)) => {
  const spy = vi.fn(reply);
  render(<MailDesk mail={mailState({ on: true, ...patch })} act={spy} />);
  return spy;
};

afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); localStorage.clear(); });

describe("the mail desk", () => {
  it("is off until you start it", async () => {
    const act_ = vi.fn<MailAct>(async () => mailState());
    render(<MailDesk mail={mailState()} act={act_} />);
    fireEvent.click(screen.getByRole("button", { name: "Start" }));
    expect(act_).toHaveBeenCalledWith("settings", { on: true });
  });

  it("sends only what you tapped, with your changes", async () => {
    const spy = desk({ waiting: [letter()] });
    expect(screen.getByText(/Asks you because it needs a real answer/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("The letter"), { target: { value: "No, sorry." } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => expect(spy).toHaveBeenCalledWith("send", { id: "L1", body: "No, sorry." }));
    expect(spy).toHaveBeenCalledTimes(1);
  });

  it("does not send a letter with a blank in it, or without permission", () => {
    desk({ waiting: [letter({ body: "See you [the time]" })] });
    expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
    expect(screen.getByText("[the time]")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("The letter"), { target: { value: "See you at 5" } });
    expect(screen.getByRole("button", { name: "Send" })).toBeEnabled();
  });

  it("keeps Send off while XENIO may not send", () => {
    desk({ waiting: [letter()], can_send: false });
    expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
  });

  it("counts down what goes by itself, and Stop holds it", async () => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval", "performance"] });
    const spy = desk({ now: 1000, waiting: [letter({ state: "holding", send_at: 1125, why: "a short answer to someone you know" })] });
    expect(screen.getByText("2:05")).toBeInTheDocument();
    act(() => { vi.advanceTimersByTime(10_000); });
    expect(screen.getByText("1:55")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Stop" }));
    expect(spy).toHaveBeenCalledWith("stop", { id: "L1" });
  });

  it("says the time of day when an answer goes much later", () => {
    const morning = new Date(); morning.setDate(morning.getDate() + 1); morning.setHours(8, 30, 0, 0);
    const at = morning.getTime() / 1000;
    desk({ now: at - 9 * 3600, waiting: [letter({ state: "holding", origin: "auto", send_at: at, why: "" })] });
    expect(screen.getByText(/^tomorrow at 0?8:30/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Stop" })).toBeInTheDocument();
  });

  it("lists what needs you, the letters only once, and does it with one press", async () => {
    const spy = desk({ waiting: [letter()], digest: digest({ needs: [need({ id: "L1" }), need({ kind: "todo", do: "seen", id: "m1", title: "Send your transcript", text: "For Acme, due tomorrow." }),
      need({ kind: "ask", do: "date_in", id: "d1", title: "Call with Zeta, Friday at 3 PM", text: "Shall I put it in your calendar?" })] }) });
    const list = within(screen.getByRole("region", { name: "Needs you" }));
    expect(list.getAllByRole("listitem")).toHaveLength(2);
    expect(list.getByRole("link", { name: "Send your transcript" })).toHaveAttribute("href", "https://mail.google.com/mail/?authuser=sam%40example.com#all/t1");
    fireEvent.click(list.getByRole("button", { name: "Done: Send your transcript" }));
    await waitFor(() => expect(spy).toHaveBeenCalledWith("seen", { id: "m1" }));
    fireEvent.click(list.getByRole("button", { name: "No: Call with Zeta, Friday at 3 PM" }));
    await waitFor(() => expect(spy).toHaveBeenCalledWith("date_out", { id: "d1" }));
  });

  it("says why it did not work, right there", async () => {
    desk({ digest: digest({ needs: [need({ kind: "ask", do: "date_in", id: "d1", title: "Call with Zeta" })] }) }, async () => { throw new Error("it could not be put in your calendar: Google is away"); });
    fireEvent.click(screen.getByRole("button", { name: "Put it in: Call with Zeta" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Google is away");
  });

  it("shows five at once, and the rest when you ask", () => {
    desk({ digest: digest({ needs: Array.from({ length: 7 }, (_, i) => need({ kind: "todo", do: "seen", id: `m${i}`, title: `Thing ${i}` })) }) });
    const list = within(screen.getByRole("region", { name: "Needs you" }));
    expect(list.getAllByRole("listitem")).toHaveLength(5);
    fireEvent.click(list.getByRole("button", { name: "Show 2 more" }));
    expect(list.getAllByRole("listitem")).toHaveLength(7);
  });

  it("shows what is coming up, and what is wrong with it", () => {
    desk({ digest: digest({ coming: [agreed(), agreed({ id: "d2", title: "Call with Bolt", what: "Call", person: "", role: "", place: "", why: "you have something else at that time" }), agreed({ id: "d3", title: "Due for Zeta: the task", what: "Due", place: "", role: "", when: "Friday", kept: false })] }) });
    const list = within(screen.getByRole("region", { name: "Coming up" }));
    expect(list.getByText("Monday at 11 AM · 45 min · Backend intern · Priya")).toBeInTheDocument();
    expect(list.getByText("You have something else at that time.")).toBeInTheDocument();
    expect(list.getByText("Not in your calendar yet.")).toBeInTheDocument();
    expect(list.getByRole("button", { name: "Put it in: Due for Zeta: the task" })).toBeInTheDocument();
  });

  it("asks you first about calls and interviews when you want that", async () => {
    const spy = desk({});
    fireEvent.click(screen.getByRole("button", { name: "Mail settings" }));
    fireEvent.click(screen.getByLabelText("Put calls and interviews in my calendar"));
    await waitFor(() => expect(spy).toHaveBeenCalledWith("settings", { calendar: false }));
  });

  it("shows why something did not work, and keeps your words", async () => {
    desk({ waiting: [letter()] }, async () => { throw new Error("no model answered just now"); });
    fireEvent.click(screen.getByRole("button", { name: "Shorter" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("no model answered just now");
    expect(screen.getByLabelText("The letter")).toHaveValue("Yes, that works.\nSam");
  });

  it("keeps a record of what went and how", () => {
    desk({ done: [letter({ state: "sent", sent: 1100, origin: "auto", steps: [{ at: 1100, what: "sent by itself" }] })] });
    const list = within(screen.getByRole("region", { name: "Sent and dropped" }));
    fireEvent.click(list.getByRole("button"));
    expect(list.getByText("sent by itself")).toBeInTheDocument();
    expect(list.getByText(/By itself/)).toBeInTheDocument();
  });

  it("adds a rule in your own words", async () => {
    const spy = desk({});
    fireEvent.click(screen.getByRole("button", { name: "Mail settings" }));
    fireEvent.click(screen.getByRole("button", { name: "Add a rule" }));
    fireEvent.change(screen.getByLabelText("When an email"), { target: { value: "asks for my notes" } });
    expect(screen.getByRole("button", { name: "Add rule" })).toBeDisabled();
    fireEvent.change(screen.getByLabelText("My words"), { target: { value: "In the folder." } });
    fireEvent.click(screen.getByRole("button", { name: "Add rule" }));
    await waitFor(() => expect(spy).toHaveBeenCalledWith("settings", { rules: [{ when: "asks for my notes", do: "reply", text: "In the folder." }] }));
  });

  it("shows what the model cost this month, and lets you set the limit", async () => {
    const spy = desk({ spent: 12.4 });
    fireEvent.click(screen.getByRole("button", { name: "Mail settings" }));
    expect(screen.getByText(/So far this month: ₹12\./)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText(/Spend at most/), { target: { value: "300" } });
    await waitFor(() => expect(spy).toHaveBeenCalledWith("settings", { budget: 300 }));
  });
});

describe("the page on the Mac", () => {
  it("asks for the permission to send, and counts what waits in the sidebar", async () => {
    const api = new FakeApi();
    api.post = mailState({ on: true, can_send: false, waiting: [letter(), letter({ id: "L2", state: "holding", send_at: 2000 })] });
    await renderApp(api, "mail");
    fireEvent.click(await screen.findByRole("button", { name: /Allow sending/ }));
    expect(api.mailOp).toHaveBeenCalledWith("allow", undefined);
    expect(screen.getByLabelText("1 waiting for your yes")).toBeInTheDocument();
  });

  it("opens the very letter that a link asks for, or says that it does not wait any more", async () => {
    const seen = vi.fn();
    Element.prototype.scrollIntoView = function () { seen(this.id); };
    const api = new FakeApi();
    api.post = mailState({ on: true, waiting: [letter(), letter({ id: "L2", from: null, to_address: "two@example.org" })] });
    await renderApp(api, "mail/L2");
    await waitFor(() => expect(seen).toHaveBeenCalledWith("L2"));
    expect(document.activeElement).toHaveAttribute("id", "L2");
    act(() => { window.location.hash = "#/mail/L9"; window.dispatchEvent(new HashChangeEvent("hashchange")); });
    expect(await screen.findByText("That letter does not wait any more.")).toBeInTheDocument();
  });

  it("sets the server up in three steps", async () => {
    const api = new FakeApi();
    await renderApp(api, "settings");
    fireEvent.click(await screen.findByRole("button", { name: "Set it up" }));
    fireEvent.change(screen.getByLabelText("The line from Azure"), { target: { value: "XENIO 20.1.2.3 ssh-ed25519 AAAA" } });
    fireEvent.click(screen.getByRole("button", { name: "Set up" }));
    await waitFor(() => expect(api.cloud).toHaveBeenCalledWith("begin", { line: "XENIO 20.1.2.3 ssh-ed25519 AAAA" }));
  });
});

describe("XENIO Cloud's page", () => {
  const state = { mail: mailState({ on: true, waiting: [letter()] }), mac: false, phones: 1, calendar_problem: "", today: { lines: ["Nothing is waiting for you."], events: [] },
    reminders: [{ id: "C1", text: "Call home", at: Date.now() / 1000 + 600, home: "cloud", once: true }, { id: "m", text: "Stretch", at: Date.now() / 1000 + 900, home: "mac", once: true }] };

  it("works without the Mac: mail, reminders, today", async () => {
    const asked: [string, unknown][] = [];
    vi.stubGlobal("fetch", vi.fn(async (path: string, init: RequestInit) => {
      asked.push([path, init.body ? JSON.parse(String(init.body)) : null]);
      return new Response(JSON.stringify(path === "/api/mail" ? state.mail : state), { status: 200 });
    }));
    render(<CloudPage />);
    expect(await screen.findByText("Your Mac is away, I am here.")).toBeInTheDocument();
    act(() => go("reminders"));
    fireEvent.click(await screen.findByRole("button", { name: "Remove Call home" }));
    await waitFor(() => expect(asked).toContainEqual(["/api/remind", { drop: "C1" }]));
    await waitFor(() => expect(screen.getByRole("button", { name: "Remove Stretch" })).toBeEnabled());
    fireEvent.click(screen.getByRole("button", { name: "Remove Stretch" })); // that one lives on the Mac, which hears it when it is back
    await waitFor(() => expect(asked).toContainEqual(["/api/remind", { drop: "m" }]));
    act(() => go("mail"));
    fireEvent.click(await screen.findByRole("button", { name: "Send" }));
    await waitFor(() => expect(asked).toContainEqual(["/api/mail", { op: "send", id: "L1" }]));
    act(home);
  });

  it("has what needs you on Today, once, and brings you to the letter", async () => {
    const seen = vi.fn();
    Element.prototype.scrollIntoView = function () { seen(this.id); };
    const mail = mailState({ on: true, waiting: [letter()], digest: digest({ needs: [need({ id: "L1" }), need({ kind: "todo", do: "seen", id: "m1", title: "Send your transcript" })] }) });
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ ...state, mail }), { status: 200 })));
    render(<CloudPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Today, 2 for you" }));
    expect(await screen.findAllByText("Send your transcript")).toHaveLength(1);
    fireEvent.click(await screen.findByRole("button", { name: "Acme is interested" }));
    await waitFor(() => expect(seen).toHaveBeenCalledWith("L1"));
    act(home);
  });

  it("says so when it does not answer", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("x"); }));
    render(<CloudPage />);
    expect(await screen.findByText(/Is Tailscale on/)).toBeInTheDocument();
  });
});

describe("when the Mac is away", () => {
  it("remembers only a real address of XENIO Cloud", () => {
    rememberCloud("https://xenio-cloud.tail1.ts.net/");
    expect(localStorage.getItem("xenio.cloud")).toBe("https://xenio-cloud.tail1.ts.net/");
    rememberCloud("https://evil.example/");
    expect(localStorage.getItem("xenio.cloud")).toBe("https://xenio-cloud.tail1.ts.net/");
    rememberCloud("");
    expect(localStorage.getItem("xenio.cloud")).toBeNull();
  });
});

describe("writing a letter yourself", () => {
  const open = () => { fireEvent.click(screen.getByRole("button", { name: "Write" })); return within(screen.getByRole("form", { name: "New email" })); };

  it("sends your own words with one press", async () => {
    const spy = desk({ can_send: true }), form = open();
    expect(form.getByRole("button", { name: "Send" })).toBeDisabled();
    fireEvent.change(form.getByLabelText("To"), { target: { value: " priya@example.com " } });
    fireEvent.change(form.getByLabelText("Subject"), { target: { value: "Friday" } });
    fireEvent.change(form.getByLabelText("Message"), { target: { value: "Hi Priya,\n\nsee you there.\n\nSam" } });
    fireEvent.click(form.getByRole("button", { name: "Send" }));
    await waitFor(() => expect(spy).toHaveBeenCalledWith("write", { to: "priya@example.com", subject: "Friday", body: "Hi Priya,\n\nsee you there.\n\nSam", key: expect.stringMatching(/^[0-9a-f]{24}$/), send: true }));
    expect(await screen.findByText("Sent to priya@example.com.")).toBeInTheDocument();
    expect(screen.queryByRole("form", { name: "New email" })).not.toBeInTheDocument();
    expect(open().getByLabelText("Message")).toHaveValue(""); // the next one begins empty
  });

  it("keeps your words when it does not go, and sends the same letter again", async () => {
    let fail = true;
    const spy = desk({ can_send: true }, async () => { if (fail) throw new Error("Could not reach Google"); return mailState({ on: true }); }), form = open();
    fireEvent.change(form.getByLabelText("To"), { target: { value: "a@b.in" } });
    fireEvent.change(form.getByLabelText("Message"), { target: { value: "Hello" } });
    fireEvent.click(form.getByRole("button", { name: "Send" }));
    expect(await form.findByRole("alert")).toHaveTextContent("Could not reach Google");
    fireEvent.click(form.getByRole("button", { name: "Close" }));
    const again = open();
    expect(again.getByLabelText("Message")).toHaveValue("Hello");
    fail = false;
    fireEvent.click(again.getByRole("button", { name: "Send" }));
    expect(await screen.findByText("Sent to a@b.in.")).toBeInTheDocument();
    const [first, second] = spy.mock.calls.map((c) => (c[1] as { key: string }).key);
    expect(second).toBe(first); // one letter, however often you press
  });

  it("answers an email that came in, in its conversation; nobody can answer a robot", async () => {
    const came = (id: string, sender: string, address: string, good = 0) => ({ id, thread: "t9", sender, address, subject: "Well done", at: 1000, importance: "normal" as const, summary: "Congratulates you.", deadline: "", did: "kept", remind: null, good });
    const spy = desk({ can_send: true, mail: [came("m9", "Prof. Rao", "rao@college.example", 1), came("m8", "Shop", "no-reply@shop.example")] });
    expect(screen.getByLabelText("Good to hear")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Answer Shop" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Answer Prof. Rao" }));
    const form = within(screen.getByRole("form", { name: "Answer to Prof. Rao" }));
    fireEvent.change(form.getByLabelText("Message"), { target: { value: "Thank you, sir!" } });
    fireEvent.click(form.getByRole("button", { name: "Send" }));
    await waitFor(() => expect(spy).toHaveBeenCalledWith("write", expect.objectContaining({ mail: "m9", body: "Thank you, sir!", send: true })));
  });

  it("lets XENIO write it, for your yes", async () => {
    const spy = desk({ can_send: true }), form = open();
    fireEvent.click(form.getByRole("button", { name: "XENIO writes it" }));
    fireEvent.change(form.getByLabelText("To"), { target: { value: "lab@example.com" } });
    fireEvent.change(form.getByLabelText("What should it say?"), { target: { value: "Ask if it is open" } });
    fireEvent.click(form.getByRole("button", { name: "Write it" }));
    await waitFor(() => expect(spy).toHaveBeenCalledWith("write", { to: "lab@example.com", request: "Ask if it is open" }));
  });
});
