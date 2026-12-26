import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { DayPlan } from "../plan/DayPlan";
import type { Habit, PlanAct, PlanDay, PlanItem, PlanState } from "../plan/types";
import { MyDayPage } from "../plan/MyDayPage";
import { TodayPage } from "../pages/Today";
import { AppController } from "../state/controller";
import { AppProvider } from "../state/context";
import { Store } from "../state/store";
import { FakeApi, renderApp } from "./fakes";

const now = () => Date.now() / 1000;
const item = (id: string, title: string, inMinutes: number, more: Partial<PlanItem> = {}): PlanItem => ({ id, title, minutes: 60, at: now() + inMinutes * 60, kind: "focus", state: "open", fixed: false, must: false, ...more });
const day = (more: Partial<PlanDay> = {}): PlanDay => ({ day: "2026-12-28", planned: true, chill: false, items: [], events: [], ...more });
const gym: Habit = { id: "h1", title: "Gym", minutes: 60, at: 1080, days: [0, 1, 2, 3, 4, 5, 6], when: "every day at 6 PM", streak: 4, week: Array.from({ length: 7 }, (_, i) => ({ day: `2026-12-${22 + i}`, on: true, done: i > 2 })) };
const state = (more: Partial<PlanState> = {}): PlanState => ({ today: day(), tomorrow: day({ day: "2026-12-29", planned: false }), now: now(), open: [], todo: [], week: [], goal: null, habits: [], ...more });

function mount(s: PlanState, said = "") {
  const act = vi.fn<PlanAct>(async () => ({ ...s, said }));
  render(<DayPlan state={s} act={act} />);
  return act;
}

describe("My day", () => {
  beforeEach(() => vi.spyOn(Date.prototype, "getHours").mockReturnValue(10));

  it("shows what you are at, what comes next, and takes your word", async () => {
    const act = mount(state({ today: day({ items: [item("a", "Essay", -20), item("b", "Call mom", 60, { kind: "people" })] }) }), "Done: essay.");
    const card = within(screen.getByRole("region", { name: "Now" }));
    expect(card.getByRole("heading", { name: "Essay" })).toBeInTheDocument();
    expect(card.getByText(/40 min left/)).toBeInTheDocument();
    await userEvent.click(card.getByRole("button", { name: "Done" }));
    expect(act).toHaveBeenCalledWith("done", { id: "a" });
    expect(await card.findByRole("status")).toHaveTextContent("Done: essay.");
    await userEvent.click(card.getByRole("button", { name: "15 min more" }));
    expect(act).toHaveBeenLastCalledWith("more", { id: "a" });
  });

  it("plans a day in your words, or leaves it free", async () => {
    const act = mount(state({ today: day({ planned: false }), open: ["Gym"] }));
    expect(screen.getByRole("button", { name: "Plan it" })).toBeDisabled();
    expect(screen.getByText(/Still open.*Gym/)).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText(/What do you want to do today/), "gym at 6");
    await userEvent.click(screen.getByRole("button", { name: "Plan it" }));
    expect(act).toHaveBeenCalledWith("tell", { day: "2026-12-28", text: "gym at 6" });
    await userEvent.click(screen.getByRole("tab", { name: "Tomorrow" }));
    await userEvent.click(screen.getByRole("button", { name: "Chill day" }));
    expect(act).toHaveBeenLastCalledWith("chill", { day: "2026-12-29" });
  });

  it("shows the day that your words were for, and says why", async () => {
    const before = state({ today: day({ planned: false }) }), after = state({ ...before, tomorrow: day({ day: "2026-12-29", items: [item("j", "Morning jog", 600)] }) });
    function Page() { const [s, set] = useState(before); return <DayPlan state={s} act={async () => { set(after); return { ...after, said: "8 AM is over for today, so I planned this for tomorrow.", day: "2026-12-29" }; }} />; }
    render(<Page />);
    await userEvent.type(screen.getByLabelText(/What do you want to do today/), "jog at 8{Enter}");
    expect(await screen.findByRole("tab", { name: "Tomorrow", selected: true })).toBeInTheDocument();
    expect(screen.getByText("Morning jog")).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("planned this for tomorrow");
  });

  it("changes, deletes and brings back what stands there, tomorrow too", async () => {
    const s = state({ tomorrow: day({ day: "2026-12-29", items: [item("t", "Essay", 1500)] }) });
    const act = vi.fn<PlanAct>(async (op) => ({ ...s, said: op === "remove" ? "Essay is out." : "", undo: op === "remove" ? "2026-12-29" : undefined }));
    render(<DayPlan state={s} act={act} />);
    await userEvent.click(screen.getByRole("tab", { name: "Tomorrow" }));
    await userEvent.click(screen.getByRole("button", { name: "Change or delete: Essay" }));
    const form = within(screen.getByRole("form", { name: "Change Essay" }));
    await userEvent.clear(form.getByLabelText("What"));
    await userEvent.type(form.getByLabelText("What"), "OS essay");
    await userEvent.click(form.getByRole("button", { name: "15 minutes more" }));
    await userEvent.click(form.getByRole("button", { name: "Save" }));
    expect(act).toHaveBeenLastCalledWith("edit", { day: "2026-12-29", id: "t", title: "OS essay", minutes: 75 });
    await userEvent.click(screen.getByRole("button", { name: "Change or delete: Essay" }));
    await userEvent.click(screen.getByRole("button", { name: "Delete" }));
    expect(act).toHaveBeenLastCalledWith("remove", { day: "2026-12-29", id: "t" });
    await userEvent.click(await screen.findByRole("button", { name: "Undo" }));
    expect(act).toHaveBeenLastCalledWith("restore", { day: "2026-12-29" });
  });

  it("keeps the row open and says why when a change is refused", async () => {
    const act = vi.fn<PlanAct>(async () => { throw new Error("6 AM is over for today"); });
    render(<DayPlan state={state({ today: day({ items: [item("a", "Essay", 90)] }) })} act={act} />);
    await userEvent.click(screen.getByRole("button", { name: "Change or delete: Essay" }));
    await userEvent.click(screen.getByRole("button", { name: "15 minutes less" }));
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await within(screen.getByRole("form", { name: "Change Essay" })).findByRole("alert")).toHaveTextContent("6 AM is over for today");
  });

  it("asks which of them are for every day", async () => {
    const act = mount(state({ ask: ["your morning jog", "basics of NLP"] }));
    await userEvent.click(screen.getByRole("button", { name: "basics of NLP" }));
    await userEvent.click(screen.getByRole("button", { name: "Every day" }));
    expect(act).toHaveBeenCalledWith("habit_yes", { which: [0] });
  });

  it("clears a day only after a second press", async () => {
    const act = mount(state({ today: day({ items: [item("a", "Essay", 90)] }) }));
    await userEvent.click(screen.getByRole("button", { name: "Clear the day" }));
    expect(act).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Really clear all of it?" }));
    expect(act).toHaveBeenCalledWith("drop", { day: "2026-12-28" });
  });

  it("gives something without a day a place", async () => {
    const act = mount(state({ todo: [{ id: "7", title: "Fix the bike", due: "", planned: false }] }));
    await userEvent.click(screen.getByRole("button", { name: "Do it today: Fix the bike" }));
    expect(act).toHaveBeenCalledWith("todo_plan", { id: "7", day: "2026-12-28" });
    await userEvent.click(screen.getByRole("button", { name: "Delete: Fix the bike" }));
    expect(act).toHaveBeenLastCalledWith("todo_drop", { id: "7" });
  });

  it("is quiet on a chill day", () => {
    mount(state({ today: day({ chill: true }) }));
    expect(screen.getByRole("heading", { name: "Nothing to do" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "I am running late" })).toBeNull();
  });

  it("keeps your words when it did not work, and says why", async () => {
    const act = vi.fn<PlanAct>(async () => { throw new Error("Your server does not answer"); });
    render(<DayPlan state={state({ today: day({ planned: false }) })} act={act} />);
    await userEvent.type(screen.getByLabelText(/What do you want/), "gym");
    await userEvent.click(screen.getByRole("button", { name: "Plan it" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Your server does not answer");
    expect(screen.getByLabelText(/What do you want/)).toHaveValue("gym");
  });

  it("shows what is there every day, and changes its days", async () => {
    const act = mount(state({ habits: [gym] }));
    const row = screen.getByRole("button", { name: /Gym.*Every day at 6 PM/ });
    expect(within(row).getByLabelText("4 in a row")).toBeInTheDocument();
    await userEvent.click(row);
    await userEvent.click(screen.getByRole("button", { name: "Sunday" }));
    expect(act).toHaveBeenCalledWith("habit_change", { id: "h1", days: [0, 1, 2, 3, 4, 5] });
    await userEvent.click(screen.getByRole("button", { name: "Stop it" }));
    expect(act).toHaveBeenLastCalledWith("habit_drop", { id: "h1" });
  });

  it("does not move a daily thing to tomorrow", async () => {
    const act = mount(state({ today: day({ items: [item("a", "Gym", 90, { habit: "h1", kind: "move" })] }) }));
    await userEvent.click(screen.getByRole("button", { name: /^Gym/ }));
    expect(screen.queryByRole("button", { name: "Tomorrow" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Not this day" }));
    expect(act).toHaveBeenCalledWith("remove", { day: "2026-12-28", id: "a" });
  });
});

describe("My day on the Mac", () => {
  const open = (api: FakeApi, page = <MyDayPage />) => { const store = new Store(); render(<AppProvider store={store} app={new AppController(api, store)}>{page}</AppProvider>); };

  it("is a page of its own, with the server's plan and what has no day yet, and says when that does not answer", async () => {
    const api = new FakeApi();
    api.plan.mockResolvedValue({ ...state({ today: day({ items: [item("a", "Essay", -20)] }), todo: [{ id: "t", title: "Fix the bike", due: "", planned: false }] }), on: true, away: true });
    open(api);
    expect(await screen.findByText(/does not answer right now/)).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1, name: "My day" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: /Without a day/ })).toBeInTheDocument();
    await userEvent.click(within(screen.getByRole("region", { name: "Now" })).getByRole("button", { name: "Done" }));
    expect(api.plan).toHaveBeenCalledWith("done", { id: "a" });
  });

  it.each([["none", /lives on your own server/, "Set up XENIO Cloud"], ["old", /needs an update first/, "Open XENIO Cloud"], ["away", /does not answer right now/, ""]] as const)("never just stays away: %s", async (why, words, go) => {
    const api = new FakeApi();
    api.plan.mockResolvedValue({ on: false, why });
    open(api);
    expect(await screen.findByRole("heading", { level: 2, name: words })).toBeInTheDocument();
    if (go) expect(screen.getByRole("link", { name: go })).toHaveAttribute("href", "#/settings/cloud");
  });

  it("is one line on the Today page, which opens it", async () => {
    const api = new FakeApi();
    api.plan.mockResolvedValue({ ...state({ today: day({ items: [item("z", "Jog", -200, { state: "done" }), item("a", "Essay", -20)] }) }), on: true, away: false });
    open(api, <TodayPage />);
    const line = await screen.findByRole("link", { name: /My day: Essay\. Now, until .*1 of 2 done/ });
    expect(line).toHaveAttribute("href", "#/myday");
  });

  it("is in the menu once there is a server", async () => {
    const api = new FakeApi();
    const { unmount } = await renderApp(api, "tasks");
    await waitFor(() => expect(screen.queryByRole("link", { name: "My day" })).toBeNull());
    unmount();
    api.post = { ...api.post, where: "cloud" };
    await renderApp(api, "tasks");
    expect(await screen.findByRole("link", { name: "My day" })).toHaveAttribute("href", "#/myday");
  });

  it("says nothing on the Today page without a server", async () => {
    const api = new FakeApi();
    api.plan.mockResolvedValue({ on: false, why: "none" });
    open(api, <TodayPage />);
    await screen.findByRole("heading", { level: 1, name: /Good/ });
    await waitFor(() => expect(api.plan).toHaveBeenCalled());
    expect(screen.queryByRole("link", { name: /My day/ })).toBeNull();
  });
});
