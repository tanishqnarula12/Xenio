import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { DayPlan } from "../plan/DayPlan";
import type { Habit, PlanAct, PlanDay, PlanItem, PlanState } from "../plan/types";
import { TodayPage } from "../pages/Today";
import { AppController } from "../state/controller";
import { AppProvider } from "../state/context";
import { Store } from "../state/store";
import { FakeApi } from "./fakes";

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
    expect(card.getByText(/Then .*Call mom/)).toBeInTheDocument();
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
    await userEvent.type(screen.getByLabelText(/What do you want to get done today/), "gym at 6");
    await userEvent.click(screen.getByRole("button", { name: "Plan it" }));
    expect(act).toHaveBeenCalledWith("tell", { day: "2026-12-28", text: "gym at 6" });
    await userEvent.click(screen.getByRole("tab", { name: "Tomorrow" }));
    await userEvent.click(screen.getByRole("button", { name: "Chill day" }));
    expect(act).toHaveBeenLastCalledWith("chill", { day: "2026-12-29" });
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
    await userEvent.click(screen.getByRole("button", { name: "Take it out" }));
    expect(act).toHaveBeenLastCalledWith("habit_drop", { id: "h1" });
    await userEvent.type(screen.getByLabelText("Something you do every day"), "walk at 7{Enter}");
    expect(act).toHaveBeenLastCalledWith("habit_add", { text: "walk at 7" });
  });

  it("does not move a daily thing to tomorrow", async () => {
    const act = mount(state({ today: day({ items: [item("a", "Gym", 90, { habit: "h1", kind: "move" })] }) }));
    await userEvent.click(screen.getByRole("button", { name: /^Gym/ }));
    expect(screen.getByRole("button", { name: "Later today" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Not today" }));
    expect(act).toHaveBeenCalledWith("skip", { id: "a" });
  });
});

describe("My day on the Mac", () => {
  const open = (api: FakeApi) => { const store = new Store(); render(<AppProvider store={store} app={new AppController(api, store)}><TodayPage /></AppProvider>); };

  it("is not there without a server", async () => {
    const api = new FakeApi();
    open(api);
    await screen.findByRole("heading", { level: 1, name: /Good/ });
    await waitFor(() => expect(api.plan).toHaveBeenCalled());
    expect(screen.queryByRole("region", { name: /My day/ })).toBeNull();
  });

  it("is the server's, and says when that does not answer", async () => {
    const api = new FakeApi();
    api.plan.mockResolvedValue({ ...state({ today: day({ items: [item("a", "Essay", -20)] }) }), on: true, away: true });
    open(api);
    const mine = within(await screen.findByRole("region", { name: /My day/ }));
    expect(mine.getByText(/does not answer right now/)).toBeInTheDocument();
    expect(mine.queryByRole("form", { name: "New to-do" })).toBeNull(); // the tasks stand beside it
    await userEvent.click(within(mine.getByRole("region", { name: "Now" })).getByRole("button", { name: "Done" }));
    expect(api.plan).toHaveBeenCalledWith("done", { id: "a" });
  });
});
