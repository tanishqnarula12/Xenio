import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { DsaContest, DsaContests, DsaPlan, DsaProblem } from "../api/types";
import { AppController } from "../state/controller";
import { AppProvider } from "../state/context";
import { Store } from "../state/store";
import { WeekPlan } from "../teach/DsaJournal";
import { ContestPage } from "../teach/Contest";
import { PracticePage } from "../teach/Practice";
import { Interviewer } from "../teach/Interviewer";
import { FakeApi, fakeFullscreen } from "./fakes";

/** 2026-12-11, part 3: contest mode, the weekly weak-spot plan */

function mount(api: FakeApi, node: React.ReactNode) {
  const store = new Store();
  return render(<AppProvider store={store} app={new AppController(api, store)}>{node}</AppProvider>);
}
const problem = (id: number, title: string): DsaProblem => ({
  id, day: "2026-12-11", kind: "extra", stage: "Arrays & hashing", concept: "Hash map lookups", level: "Easy", title, status: "open", runs: 0,
  style: "function", statement: "Find it.", input_format: "", output_format: "", constraints: [], time_limit: 10,
  signature: { function: "twoSum", params: [{ name: "nums", type: "int[]" }], returns: "int[]", compare: "exact" },
  examples: [{ input: "nums = [1]", output: "[0]", explain: "", args: ["[1]"] }], hints: [], hints_left: 0, tests: ["Example 1"],
  approach: "", solution: "", starter: { python: "class Solution:\n    def twoSum(self, nums):\n        \n" }, language: "python", languages: { python: "Python" },
  code: "", solved_at: null, secret_tests: 0, points: 0, explained: 0, explain_left: 3, feedback: "", flags: [], source: "", link: "", classic: 0, chat: [],
  interview_minutes: 20, interview: null, resolve: null, contest: { id: 1, seconds_left: 5400 },
} as DsaProblem);
const cp = (id: number, title: string, level: string, over = {}) => ({ id, title, level, points: level === "Easy" ? 500 : 1000, solved_s: null, wrong: 0, score: 0, concept: "", ...over });
const live: DsaContest = { id: 1, started: "2026-12-11T10:00:00", status: "live", reason: "", why: "", seconds_left: 5400, minutes: 90, score: 0, solved: 0,
  rating_before: 1200, rating_after: 0, change: 0, problems: [cp(11, "Alpha", "Easy"), cp(12, "Beta", "Medium"), cp(13, "Gamma", "Medium")] };
const done = (over: Partial<DsaContest> = {}): DsaContest => ({ ...live, status: "done", reason: "ended", why: "you ended the contest", rating_after: 1176, change: -24,
  problems: [cp(11, "Alpha", "Easy", { solved_s: 600, score: 480 }), cp(12, "Beta", "Medium"), cp(13, "Gamma", "Medium")], score: 480, solved: 1, ...over });
const home = (over: Partial<DsaContests> = {}): DsaContests => ({ rating: 1200, live: null, history: [], minutes: 90, points: { Easy: 500, Medium: 1000, Hard: 1500 }, ...over });

describe("contest mode", () => {
  let undoFull: () => void = () => undefined;
  beforeEach(() => { undoFull = fakeFullscreen(); });
  afterEach(() => undoFull());

  const wired = (api: FakeApi) => {
    let state = home();
    api.dsaProblem.mockImplementation(async (id: number) => problem(id, { 11: "Alpha", 12: "Beta", 13: "Gamma" }[id] ?? "?"));
    api.changeLearning.mockImplementation(async (c: Record<string, unknown>) => {
      if (c.action === "dsa_contest_start") state = home({ live });
      if (c.action === "dsa_contest_end") state = home({ rating: 1176, history: [done({ reason: c.reason as string, why: c.reason === "ended" ? "you ended the contest" : "you left the contest page" })] });
      return state as never;
    });
  };

  it("starts in real full screen; only the questions and the editor; Esc and Back do nothing; End contest is the way out", async () => {
    const api = new FakeApi();
    wired(api);
    mount(api, <ContestPage />);
    expect(await screen.findByText("Rating")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Start a contest/ }));
    await userEvent.click(within(screen.getByRole("dialog", { name: /Contest rules/ })).getByRole("button", { name: "Start the contest" }));
    expect(await screen.findByRole("timer", { name: "Contest time left" })).toHaveTextContent("1:30:00");
    expect(document.fullscreenElement).not.toBeNull();
    const tabs = screen.getByRole("tablist", { name: "Contest problems" });
    expect(within(tabs).getAllByRole("tab")).toHaveLength(3);
    expect(await screen.findByRole("tab", { name: /Description/ })).toBeInTheDocument();
    expect(screen.queryByRole("tab", { name: /Hints/ })).toBeNull();
    expect(screen.queryByRole("tab", { name: /Ask XENIO/ })).toBeNull();
    expect(screen.queryByRole("link", { name: /Problems/ })).toBeNull();
    const esc = new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true });
    act(() => { window.dispatchEvent(esc); });
    expect(esc.defaultPrevented).toBe(true);
    await userEvent.click(within(tabs).getByRole("tab", { name: /Beta/ }));
    expect(await screen.findByText("Beta", { selector: ".px-ws__name" })).toBeInTheDocument();
    expect(api.changeLearning).not.toHaveBeenCalledWith(expect.objectContaining({ action: "dsa_contest_end" }));  // switching problems is not leaving
    await userEvent.click(screen.getByRole("button", { name: /End contest/ }));
    await userEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "End it" }));
    const res = await screen.findByRole("dialog", { name: /Contest over/ });
    expect(res).toHaveTextContent("Rating 1200 → 1176 (-24)");
    expect(res).toHaveTextContent("Alpha: solved at 10:00, 480 points");
    expect(api.changeLearning).toHaveBeenCalledWith({ action: "dsa_contest_end", reason: "ended" });
  });

  it("no full screen, no contest", async () => {
    undoFull(); undoFull = fakeFullscreen(true);
    const api = new FakeApi();
    wired(api);
    mount(api, <ContestPage />);
    await userEvent.click(await screen.findByRole("button", { name: /Start a contest/ }));
    await userEvent.click(within(screen.getByRole("dialog", { name: /Contest rules/ })).getByRole("button", { name: "Start the contest" }));
    expect(await screen.findByText(/runs in full screen only/)).toBeInTheDocument();
    expect(api.changeLearning).not.toHaveBeenCalledWith(expect.objectContaining({ action: "dsa_contest_start" }));
  });

  it("a contest still on when the page opens was left: it ends at once", async () => {
    const api = new FakeApi();
    wired(api);
    api.changeLearning.mockImplementationOnce(async () => home({ live }) as never);
    mount(api, <ContestPage />);
    expect(await screen.findByRole("dialog", { name: /Contest over/ })).toHaveTextContent("You left the contest page");
    expect(api.changeLearning).toHaveBeenCalledWith({ action: "dsa_contest_end", reason: "page" });
  });

  it("hiding the page during a contest ends it", async () => {
    const api = new FakeApi();
    wired(api);
    mount(api, <ContestPage />);
    await userEvent.click(await screen.findByRole("button", { name: /Start a contest/ }));
    await userEvent.click(within(screen.getByRole("dialog", { name: /Contest rules/ })).getByRole("button", { name: "Start the contest" }));
    await screen.findByRole("timer", { name: "Contest time left" });
    const later = Date.now() + 5000;
    const real = Date.now;
    Date.now = () => later;
    act(() => { Object.defineProperty(document, "visibilityState", { value: "hidden", configurable: true }); document.dispatchEvent(new Event("visibilitychange")); });
    Object.defineProperty(document, "visibilityState", { value: "visible", configurable: true });
    Date.now = real;
    await waitFor(() => expect(api.changeLearning).toHaveBeenCalledWith({ action: "dsa_contest_end", reason: "window" }));
  });
});

describe("the weekly plan", () => {
  it("shows the weak spots, each day's items, and what is done", async () => {
    const api = new FakeApi();
    const plan: DsaPlan = { week: "2026-12-07", made: "2026-12-11T09:00:00", summary: "Your most common bugs in the last two weeks: off-by-one (3).", total: 3, done: 1,
      weak: [{ kind: "off_by_one", label: "Off-by-one", count: 3, problems: 2, tip: "Check the first and last index." }],
      days: [{ date: "2026-12-11", today: true, past: false, items: [
        { type: "drill", id: 4, title: "Binary Search", why: "Off-by-one: you made this mistake here", kind: "off_by_one", done: true },
        { type: "optimise", id: 5, title: "Two Sum", why: "accepted, but slower: write it in O(n)", done: false }] },
      { date: "2026-12-12", today: false, past: false, items: [{ type: "resolve", id: 6, title: "Valid Anagram", why: "re-solve from memory", done: false }] }],
      today_items: [] };
    api.changeLearning.mockResolvedValue(plan as never);
    mount(api, <WeekPlan go={() => undefined} />);
    expect(await screen.findByText(/off-by-one \(3\)/)).toBeInTheDocument();
    expect(screen.getByLabelText("1 of 3 done")).toBeInTheDocument();
    expect(screen.getByText("Today")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Binary Search" }).closest("li")).toHaveClass("is-done");
    expect(screen.getByText("Optimise")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Make it again/ }));
    expect(api.changeLearning).toHaveBeenLastCalledWith({ action: "dsa_plan", renew: true });
  });
});

describe("the talking mock interviewer", () => {
  let undoFull: () => void = () => undefined;
  beforeEach(() => {
    undoFull = fakeFullscreen();
    Object.defineProperty(navigator, "mediaDevices", { configurable: true, value: { getUserMedia: async () => ({ getTracks: () => [{ stop: () => undefined }] }) } });
  });
  afterEach(() => undoFull());

  it("is chosen in the rules, speaks first, and gives a scorecard when the round ends", async () => {
    const api = new FakeApi();
    const p = { ...problem(7, "Two Sum"), contest: null, kind: "daily" } as DsaProblem;
    api.dsaProblem.mockResolvedValue(p);
    api.changeLearning.mockImplementation(async (c: Record<string, unknown>) => {
      if (c.action === "dsa_interview") {
        return { problem: { ...p, interview: c.op === "start" ? { started: "", elapsed: 0, limit: 1200, away: 0, away_limit: 2 } : null,
          interview_ended: c.op === "terminate" ? { result: "terminated", reason: "ended", why: "you ended the interview", seconds: 60, at: "" } : null } } as never;
      }
      if (c.action === "dsa_interviewer" && c.op === "open") return { say: "Hi, talk me through your approach.", turns: 1 } as never;
      if (c.action === "dsa_interviewer" && c.op === "score") {
        return { score: { communication: 3, problem_solving: 2, coding: 2, testing: 1, hire: "Lean no hire", best: "Clear first idea.",
          improve: "Test the empty input.", notes: [], accepted: false, turns: 2 } } as never;
      }
      return {} as never;
    });
    mount(api, <PracticePage param="7" />);
    await userEvent.click(await screen.findByRole("button", { name: /Interview/ }));
    const rules = screen.getByRole("dialog", { name: /Interview mode/ });
    await userEvent.click(within(rules).getByRole("checkbox", { name: /talking interviewer/ }));
    await userEvent.click(within(rules).getByRole("button", { name: "Start the interview" }));
    const bar = await screen.findByRole("region", { name: "Mock interviewer" });
    expect(await within(bar).findByText("Hi, talk me through your approach.")).toBeInTheDocument();
    expect(api.speak).toHaveBeenCalledWith("Hi, talk me through your approach.");
    expect(within(bar).getByRole("button", { name: "Answer out loud" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "End interview" }));
    await userEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "End it" }));
    const card = await screen.findByLabelText("Interviewer's scorecard");
    expect(card).toHaveTextContent("Lean no hire");
    expect(card).toHaveTextContent("Work on: Test the empty input.");
    expect(screen.queryByRole("region", { name: "Mock interviewer" })).toBeNull();
  });
});

describe("the interview at the problem's level (2026-12-12)", () => {
  afterEach(() => { vi.useRealTimers(); });

  it("names the round, checks the time like a real one, and speaks up when you go blank", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const api = new FakeApi();
    const events: string[] = [];
    api.changeLearning.mockImplementation(async (c: Record<string, unknown>) => {
      if (c.op === "open") return { say: "Hi. We have 50 minutes for one hard problem.", turns: 1, style: "Bar raiser", level: "Hard", quiet: 20 } as never;
      if (c.op === "event") { events.push(String(c.verdict)); return { say: `said ${String(c.verdict)}`, turns: 2 } as never; }
      return {} as never;
    });
    const store = new Store();
    const app = new AppController(api, store);
    const at = (left: number, code: string) => <AppProvider store={store} app={app}><Interviewer problemId={7} code={code} verdict={null} judgedAt={0} left={left} limit={3000} /></AppProvider>;
    const view = render(at(3000, ""));
    const bar = await screen.findByRole("region", { name: "Mock interviewer" });
    expect(await within(bar).findByText(/Bar raiser, Hard/)).toBeInTheDocument();
    await act(async () => { await vi.advanceTimersByTimeAsync(10_000); });
    expect(events).toEqual([]);  // not quiet long enough yet
    await act(async () => { await vi.advanceTimersByTimeAsync(15_000); });
    expect(events).toEqual(["quiet"]);
    view.rerender(at(1400, "x"));
    await act(async () => { await vi.advanceTimersByTimeAsync(6_000); });
    expect(events).toEqual(["quiet", "half"]);
    view.rerender(at(400, "xy"));
    await act(async () => { await vi.advanceTimersByTimeAsync(6_000); });
    expect(events).toEqual(["quiet", "half", "late"]);
  });
});
