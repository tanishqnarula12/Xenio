// The Messages page: what XENIO found in the phone's other notifications, the answer that waits for a yes, and the switch in the app's settings.
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { type AppInfo } from "../cloud/app";
import { CloudPage } from "../cloud/CloudPage";
import type { Heard, HeardState } from "../cloud/Messages";
import { mailState } from "./fakes";

const NOW = Math.floor(Date.now() / 1000);
const chat = (id: string, who: string, more: Partial<Heard> = {}): Heard => ({ id, app: "WhatsApp", who, group: false, at: NOW, state: "today", say: `${who} asks when you come.`, asks: true, reply: "At seven.", can: true, last: [{ at: NOW, who, text: "When do you come?" }], ...more });
let call = { on: true, at: "21:30" };
const evening = (body: Record<string, unknown> | null) => { if (body && Object.keys(body).length) { changed.push(body); call = { ...call, ...body }; } return call; };
let changed: Record<string, unknown>[] = [];
let state: HeardState, posted: Record<string, string>[], refuse = "", native: Record<string, ReturnType<typeof vi.fn>>, info: Partial<AppInfo> | null;

beforeEach(() => {
  state = { on: NOW, open: [chat("c1", "Priya"), chat("c2", "Lab group", { group: true, asks: false, reply: "", can: false })], rest: [chat("c3", "Sam", { state: "no", last: [{ at: NOW, who: "Sam", text: "haha" }] })], money: "You spent ₹450 today, in 2 payments." };
  changed = []; call = { on: true, at: "21:30" }; posted = []; refuse = ""; info = null;
  window.scrollTo = vi.fn() as unknown as typeof window.scrollTo;
  vi.stubGlobal("fetch", vi.fn(async (path: string, init: RequestInit = {}) => {
    const body = init.body ? JSON.parse(String(init.body)) as Record<string, string> : null;
    if (path === "/api/heard" && body) {
      posted.push(body);
      if (refuse) return new Response(JSON.stringify({ error: refuse }), { status: 400 });
      state = { ...state, open: state.open.filter((c) => c.id !== body.chat) };
      return new Response(JSON.stringify({ ...state, ...(body.op === "send" ? { sent: "sent" } : {}) }), { status: 200 });
    }
    const said = path === "/api/state" ? { mail: mailState({ on: true }), mac: false, app: true, phones: 1, calendar_problem: "", phone: "", notes: [], reminders: [], today: { lines: [] }, messages: [], live: null, heard: { on: Boolean(state.on), n: state.open.length } }
      : path === "/api/evening" ? evening(body) : path === "/api/heard" ? state : path === "/api/phone" ? { apps: [], others: 0, alone: false } : { messages: [], live: null };
    return new Response(JSON.stringify(said), { status: 200 });
  }));
  history.replaceState(null, "", "/#messages");
});
afterEach(() => { delete window.XenioApp; act(() => { window.xenioApp?.({ t: "info" }); }); delete window.xenioApp; vi.unstubAllGlobals(); });

const inTheApp = (more: Partial<AppInfo>) => {
  info = { version: "1.0.9", id: "abcdefgh1234", loud: true, earphones: false, night: true, calls: true, notes: true, full: true, battery: true, joined: true, why: "", sees: false, others: true, apps: [], ...more };
  native = Object.fromEntries(["ready", "say", "hush", "set", "ask", "test", "join", "tune", "pin", "feel", "see", "listen", "enough", "deaf", "wake"].map((k) => [k, vi.fn()]));
  native.voices = vi.fn(() => ""); native.info = vi.fn(() => JSON.stringify(info));
  window.XenioApp = native as unknown as NonNullable<typeof window.XenioApp>;
};

describe("Messages", () => {
  it("shows what matters with its answer, the rest in one quiet list, and today's money", async () => {
    render(<CloudPage />);
    const matters = await screen.findByRole("region", { name: "Matters" });
    expect(within(matters).getByText("Priya asks when you come.")).toBeInTheDocument();
    expect(within(matters).getByRole("textbox", { name: "Answer Priya" })).toHaveValue("At seven.");
    expect(within(matters).queryByRole("textbox", { name: "Answer Lab group" })).not.toBeInTheDocument();
    expect(within(screen.getByRole("region", { name: "The rest" })).getByText("Sam")).toBeInTheDocument();
    expect(screen.getByText("You spent ₹450 today, in 2 payments.")).toBeInTheDocument();
    expect(posted).toEqual([]);
  });

  it("sends your words, only when you press Send", async () => {
    render(<CloudPage />);
    fireEvent.change(await screen.findByRole("textbox", { name: "Answer Priya" }), { target: { value: "At eight, sorry." } });
    expect(posted).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => expect(posted).toEqual([{ op: "send", text: "At eight, sorry.", chat: "c1" }]));
    expect(await screen.findByText("Sent.")).toBeInTheDocument();
    expect(screen.queryByRole("textbox", { name: "Answer Priya" })).not.toBeInTheDocument();
  });

  it("says why it could not send, and keeps your words", async () => {
    refuse = "that chat is not there any more";
    render(<CloudPage />);
    fireEvent.change(await screen.findByRole("textbox", { name: "Answer Priya" }), { target: { value: "Yes" } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/that chat is not there any more/i);
    expect(screen.getByRole("textbox", { name: "Answer Priya" })).toHaveValue("Yes");
  });

  it("never replaces what you are typing with a newer answer of its own", async () => {
    render(<CloudPage />);
    fireEvent.change(await screen.findByRole("textbox", { name: "Answer Priya" }), { target: { value: "Give me ten min" } });
    state = { ...state, open: [chat("c1", "Priya", { reply: "At eight." }), chat("c4", "Dev", { reply: "Sure." }), state.open[1]!] };
    fireEvent.click(within(screen.getByText("Lab group asks when you come.").closest("li")!).getByRole("button", { name: "Settled" }));
    expect(await screen.findByRole("textbox", { name: "Answer Dev" })).toHaveValue("Sure."); // the newer state is on the page
    expect(screen.getByRole("textbox", { name: "Answer Priya" })).toHaveValue("Give me ten min");
  });

  it("puts a chat away when it is settled", async () => {
    render(<CloudPage />);
    fireEvent.click(within((await screen.findByText("Lab group asks when you come.")).closest("li")!).getByRole("button", { name: "Settled" }));
    await waitFor(() => expect(posted).toEqual([{ op: "done", chat: "c2" }]));
    await waitFor(() => expect(screen.queryByText("Lab group asks when you come.")).not.toBeInTheDocument());
  });

  it("tells in a browser where to switch it on, and leads there in the app", async () => {
    state = { on: null, open: [], rest: [], money: "" };
    const page = render(<CloudPage />);
    expect(await screen.findByText(/Switch it on in XENIO Mobile/)).toBeInTheDocument();
    page.unmount();
    inTheApp({});
    render(<CloudPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Set it up" }));
    expect(await screen.findByRole("heading", { name: "Your other notifications" })).toBeInTheDocument();
  });

  it("asks Android for the right to look, and helps when Android restricts it", async () => {
    inTheApp({});
    history.replaceState(null, "", "/#app");
    render(<CloudPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Allow: Go through my notifications" }));
    expect(native.ask).toHaveBeenLastCalledWith("others");
    fireEvent.click(screen.getByRole("button", { name: /app info/ }));
    expect(native.ask).toHaveBeenLastCalledWith("about");
  });

  it("lets you choose the apps, and switch all of it off", async () => {
    inTheApp({ sees: true, apps: [{ id: "com.whatsapp", name: "WhatsApp", on: true }, { id: "com.insta", name: "Instagram", on: false }] });
    history.replaceState(null, "", "/#app");
    render(<CloudPage />);
    fireEvent.click(await screen.findByRole("switch", { name: "Instagram" }));
    expect(native.see).toHaveBeenCalledWith("com.insta", true);
    fireEvent.click(screen.getByRole("switch", { name: /Go through them for me/ }));
    expect(native.set).toHaveBeenCalledWith("others", false);
  });

  it("has the evening call, at your time or never", async () => {
    inTheApp({});
    history.replaceState(null, "", "/#app");
    render(<CloudPage />);
    fireEvent.change(await screen.findByLabelText("Comes at"), { target: { value: "22:15" } });
    await waitFor(() => expect(changed).toEqual([{ at: "22:15" }]));
    fireEvent.click(screen.getByRole("switch", { name: /Evening call/ }));
    await waitFor(() => expect(screen.queryByLabelText("Comes at")).not.toBeInTheDocument());
    expect(changed.at(-1)).toEqual({ on: false });
  });

  it("has a switch for each part of the plan, only when your server knows them", async () => {
    inTheApp({});
    history.replaceState(null, "", "/#app");
    call = { ...call, ticks: true, plan: true, week: true, nudge: true } as typeof call;
    render(<CloudPage />);
    for (const [name, key] of [[/Ask what I got done/, "ticks"], [/Plan tomorrow with me/, "plan"], [/Your week on Sundays/, "week"], [/A silent note/, "nudge"]] as const) {
      fireEvent.click(await screen.findByRole("switch", { name }));
      await waitFor(() => expect(changed.at(-1)).toEqual({ [key]: false }));
    }
    fireEvent.click(screen.getByRole("switch", { name: /Evening call/ }));
    await waitFor(() => expect(screen.queryByRole("switch", { name: /Plan tomorrow/ })).not.toBeInTheDocument()); // it is asked in that call
    expect(screen.getByRole("switch", { name: /A silent note/ })).toBeInTheDocument();
  });

  it("stands in the menu with how many matter", async () => {
    history.replaceState(null, "", "/#menu");
    render(<CloudPage />);
    expect(await screen.findByRole("link", { name: /Messages/ })).toHaveTextContent("2");
  });
});
