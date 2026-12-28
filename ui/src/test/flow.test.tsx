import { act, fireEvent, render, renderHook, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { flowOf } from "../mail/Flow";
import { MailDesk } from "../mail/MailDesk";
import type { Campaign, Doing, Work } from "../mail/types";
import { useWork } from "../mail/useWork";
import { agreed, counts, digest, FakeApi, letter, mailState, renderApp } from "./fakes";

const doing = (n: number, step: Doing["step"], who = "", way: Doing["way"] = ""): Doing => ({ n, step, who, way, at: 990 });
const campaign = (state: string, numbers: object) => ({ id: "K1", state, numbers: { all: 0, written: 0, ...numbers } }) as unknown as Campaign;
const step = (flow: ReturnType<typeof flowOf>, id: string) => flow.steps.find((s) => s.id === id)!;
const live = (flow: ReturnType<typeof flowOf>) => flow.lines.filter((l) => l.live).map((l) => `${l.from}-${l.to}`);

describe("the map of the mailroom", () => {
  it("shows the mailroom's own numbers, and a light only where something went", () => {
    const flow = flowOf(mailState({ on: true, looked: 880, where: "cloud", waiting: [letter(), letter({ id: "L2", state: "holding" })], digest: digest({ coming: [agreed()], today: counts({ read: 7, important: 2, alone: 1, sent: 1 }) }) }));
    expect(["read", "tell", "dates", "yes", "alone", "sent"].map((id) => step(flow, id).n)).toEqual([7, 2, 1, 1, 2, 1]);
    expect(step(flow, "gmail").text).toBe("Checked 2 min ago, even with your Mac off.");
    expect(live(flow)).toEqual(["gmail-read", "read-tell", "tell-devices", "read-dates", "read-write", "write-alone", "write-yes", "alone-sent"]);
    expect(live(flowOf(mailState({ on: true })))).toEqual([]);
  });

  it("says when XENIO may not answer alone, and counts only campaigns that are not over", () => {
    const state = mailState({ on: true, campaigns: [campaign("running", { all: 5, written: 2 }), campaign("done", { all: 90, written: 90 })] });
    const flow = flowOf({ ...state, settings: { ...state.settings, alone: false } });
    expect(step(flow, "alone")).toMatchObject({ off: true, n: undefined });
    expect([step(flow, "sheet").n, step(flow, "find").n]).toEqual([5, 2]);
    expect(live(flow)).toEqual(["sheet-find", "find-yes"]);
  });

  it("stands first in Mail, and each step leads to its place", async () => {
    const api = new FakeApi();
    api.post = mailState({ on: true, waiting: [letter()] });
    await renderApp(api, "mail");
    expect((await screen.findAllByRole("tab")).map((t) => t.textContent)).toEqual(["Overview", "Inbox1", "Outreach", "Interviews"]);
    fireEvent.click(screen.getByRole("button", { name: /Your yes/ }));
    expect(screen.getByRole("tab", { name: "Inbox" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("heading", { name: "Waiting for your yes (1)" })).toBeInTheDocument();
  });

  it("opens at the letter when a link asks for one", () => {
    render(<MailDesk mail={mailState({ on: true, waiting: [letter()] })} act={vi.fn()} first="flow" open={{ id: "L1" }} />);
    expect(screen.getByRole("tab", { name: "Inbox" })).toHaveAttribute("aria-selected", "true");
  });

  it("shows on the card what XENIO does now, and what it did last", () => {
    const at = (work: Work) => <MailDesk mail={mailState({ on: true, work })} act={vi.fn()} first="flow" />;
    const { rerender } = render(at({ now: [doing(5, "read", "Priya")], ended: [doing(4, "gmail")] }));
    expect(screen.getByRole("button", { name: /Reads and sorts/ })).toHaveTextContent("Reading the mail from Priya…");
    expect(screen.getByText("XENIO is working.")).toBeInTheDocument();
    rerender(at({ now: [], ended: [doing(4, "gmail"), doing(5, "read", "Priya")] }));
    expect(screen.getByText("All done.").parentElement).toHaveTextContent("All done. It last read a mail from Priya, just now.");
    expect(screen.getByRole("button", { name: /Reads and sorts/ })).not.toHaveTextContent("Priya");
  });
});

describe("what the mailroom does now", () => {
  beforeEach(() => { vi.useFakeTimers(); });
  afterEach(() => { vi.useRealTimers(); });
  const tick = (ms: number) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });

  it("plays short steps one after the other, never the ones from before you came, and none twice", async () => {
    let work: Work = { now: [], ended: [doing(1, "read", "Old")] };
    const ask = vi.fn(async () => work);
    const { result, unmount } = renderHook(() => useWork(work, ask));
    expect(result.current.now).toEqual([]);
    expect(result.current.last?.who).toBe("Old");
    work = { now: [], ended: [doing(1, "read", "Old"), doing(2, "read", "Priya"), doing(3, "tell", "Priya")] };
    await tick(2500);
    expect(result.current.now.map((x) => x.step)).toEqual(["read"]);
    await tick(1900);
    expect(result.current.now.map((x) => x.step)).toEqual(["tell"]);
    await tick(6000);
    expect(result.current.now).toEqual([]);
    const asked = ask.mock.calls.length;
    unmount();
    await tick(9000);
    expect(ask.mock.calls.length).toBe(asked); // nobody looks: nobody asks
  });

  it("a weak line is no error, and one question waits for the one before", async () => {
    let fail!: () => void;
    const ask = vi.fn(() => new Promise<Work | null>((_r, no) => { fail = () => no(new Error("away")); }));
    renderHook(() => useWork(null, ask));
    await tick(9000);
    expect(ask).toHaveBeenCalledTimes(1);
    fail();
    await tick(2500);
    expect(ask).toHaveBeenCalledTimes(2);
  });
});
