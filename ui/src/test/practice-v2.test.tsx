import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { DsaProblem, DsaStatus, DsaTrace } from "../api/types";
import { AppController } from "../state/controller";
import { AppProvider } from "../state/context";
import { Store } from "../state/store";
import { PracticePage } from "../teach/Practice";
import { FakeApi, fakeFullscreen } from "./fakes";

/** 2026-12-11: interview mode that works, re-solves, the mistake journal and the step-through visualizer */

function within_app(api: FakeApi, node: React.ReactNode) {
  const store = new Store();
  const app = new AppController(api, store);
  return { app, ...render(<AppProvider store={store} app={app}>{node}</AppProvider>) };
}

const problem = (over: Partial<DsaProblem> = {}): DsaProblem => ({
  id: 7, day: "2026-12-08", kind: "daily", stage: "Arrays & hashing", concept: "Hash map lookups", level: "Medium", title: "Two Sum", status: "open", runs: 0,
  style: "function", statement: "Find the pair.", input_format: "", output_format: "", constraints: [], time_limit: 10,
  signature: { function: "twoSum", params: [{ name: "nums", type: "int[]" }, { name: "target", type: "int" }], returns: "int[]", compare: "exact" },
  examples: [{ input: "nums = [2,7,11,15], target = 9", output: "[0,1]", explain: "", args: ["[2,7,11,15]", "9"] }], hints: [], hints_left: 3, tests: ["Example 1"],
  approach: "", solution: "", starter: { python: "class Solution:\n    def twoSum(self, nums, target):\n        \n" }, language: "python", languages: { python: "Python", cpp: "C++" },
  code: "", solved_at: null, secret_tests: 0, points: 0, explained: 0, explain_left: 3, feedback: "", flags: [], source: "", link: "", classic: 0, chat: [],
  interview_minutes: 35, interview: null, resolve: null, ...over,
} as DsaProblem);

const xp = { points: 60, level: 2, title: "Apprentice", floor: 50, next: 150, solved: { Easy: 3, Medium: 1, Hard: 0 } };
const streak = { current: 4, best: 9, today: 0, goal: 1, done_today: false, at_risk: true };
const round = (over = {}) => ({ started: "2026-12-11T10:00:00", elapsed: 0, limit: 35 * 60, away: 0, away_limit: 2, ...over });
const resolveInfo = (over = {}) => ({ stage: 1, total: 4, due: "2026-12-11", is_due: true, active: true, failed: 0, done: false, last: null, passes: 1, misses: 0, gap: 3, ...over });

describe("strict interview mode", () => {
  let undoFull: () => void = () => undefined;
  beforeEach(() => { undoFull = fakeFullscreen(); });
  afterEach(() => undoFull());
  const started = (api: FakeApi, over: Partial<DsaProblem> = {}) => {
    api.dsaProblem.mockResolvedValue(problem(over));
    api.changeLearning.mockImplementation(async (c: Record<string, unknown>) => (c.action === "dsa_interview"
      ? { problem: problem({ ...over, interview: c.op === "start" ? round() : null,
        interview_ended: c.op === "terminate" ? { result: "terminated", reason: c.reason as "page", why: { page: "you left the interview page", ended: "you ended the interview", window: "you left the interview window", fullscreen: "you left full screen" }[c.reason as string]!, seconds: 30, at: "" } : null }) }
      : c.action === "dsa_submit"
        ? { ok: true, passed: 3, total: 3, all_passed: true, solved_now: true, counted: true, flags: [], why: "", points: 25, awards: [], xp, streak, results: [], verdict: "accepted",
          problem: problem({ status: "solved", interview: null }), interview_bonus: true, interview: { passed: true, in_time: true, seconds: 300, limit: 2100, away: 0, hinted: false, away_limit: 2 } }
        : {}) as never);
  };
  const start = async () => {
    await userEvent.click(await screen.findByRole("button", { name: /Interview/ }));
    await userEvent.click(within(screen.getByRole("dialog", { name: /Interview mode/ })).getByRole("button", { name: "Start the interview" }));
    await screen.findByRole("timer", { name: "Interview time left" });
  };
  const terminations = (api: FakeApi) => api.changeLearning.mock.calls.filter(([c]) => (c as Record<string, unknown>).op === "terminate");

  it("a round still on when the page opens was left (a reload, Back): it is terminated, not resumed", async () => {
    const api = new FakeApi();
    started(api, { interview: round({ elapsed: 600 }) });
    within_app(api, <PracticePage param="7" />);
    const ended = await screen.findByRole("dialog", { name: /Interview terminated/ });
    expect(within(ended).getByText(/you left the interview page/)).toBeInTheDocument();
    expect(api.changeLearning).toHaveBeenCalledWith({ action: "dsa_interview", id: 7, op: "terminate", reason: "page" });
    expect(screen.queryByRole("timer", { name: "Interview time left" })).toBeNull();
  });

  it("no real full screen, no round: the window merely filled does not count", async () => {
    undoFull(); undoFull = fakeFullscreen(true);
    const api = new FakeApi();
    started(api);
    within_app(api, <PracticePage param="7" />);
    await userEvent.click(await screen.findByRole("button", { name: /Interview/ }));
    await userEvent.click(within(screen.getByRole("dialog", { name: /Interview mode/ })).getByRole("button", { name: "Start the interview" }));
    expect(await screen.findByText(/runs in full screen only/)).toBeInTheDocument();
    expect(api.changeLearning).not.toHaveBeenCalledWith(expect.objectContaining({ action: "dsa_interview", op: "start" }));
    expect(screen.queryByRole("timer", { name: "Interview time left" })).toBeNull();
  });

  it("Start puts the screen in real full screen; leaving it ends the round", async () => {
    const api = new FakeApi();
    started(api);
    within_app(api, <PracticePage param="7" />);
    await start();
    expect(document.fullscreenElement).not.toBeNull();
    expect(api.changeLearning).toHaveBeenCalledWith({ action: "dsa_interview", id: 7, op: "start" });
    // past full screen's own animation, the learner takes it off (Esc in Safari, the green button)
    const later = Date.now() + 3000;
    const spy = vi.spyOn(Date, "now").mockReturnValue(later);
    await act(async () => { await document.exitFullscreen(); });
    spy.mockRestore();
    expect(api.changeLearning).toHaveBeenCalledWith({ action: "dsa_interview", id: 7, op: "terminate", reason: "fullscreen" });
    expect(await screen.findByRole("dialog", { name: /Interview terminated/ })).toBeInTheDocument();
  });

  it("Escape and Back do nothing; End interview is the only way out, and it asks first", async () => {
    const api = new FakeApi();
    started(api);
    within_app(api, <PracticePage param="7" />);
    await start();
    const esc = new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true });
    act(() => { window.dispatchEvent(esc); });
    expect(esc.defaultPrevented).toBe(true);
    const back = new KeyboardEvent("keydown", { key: "[", metaKey: true, bubbles: true, cancelable: true });
    act(() => { window.dispatchEvent(back); });
    expect(back.defaultPrevented).toBe(true);
    const depth = history.length;
    act(() => { window.dispatchEvent(new PopStateEvent("popstate")); });  // the Back button: a guard entry is put back
    expect(history.length).toBe(depth + 1);
    expect(screen.getByRole("timer", { name: "Interview time left" })).toBeInTheDocument();
    expect(terminations(api)).toHaveLength(0);
    act(() => { window.dispatchEvent(new Event("blur")); window.dispatchEvent(new Event("focus")); });  // a blink (a notification): not leaving
    expect(terminations(api)).toHaveLength(0);
    await userEvent.click(screen.getByRole("button", { name: "End interview" }));
    await userEvent.click(within(screen.getByRole("alertdialog", { name: /End the interview/ })).getByRole("button", { name: "End it" }));
    expect(api.changeLearning).toHaveBeenCalledWith({ action: "dsa_interview", id: 7, op: "terminate", reason: "ended" });
    expect(await screen.findByRole("dialog", { name: /Interview terminated/ })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: /Hints/ })).toBeInTheDocument();  // back to normal practice
    const after = new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true });
    act(() => { window.dispatchEvent(after); });
    expect(after.defaultPrevented).toBe(false);
  });

  it("leaving the page during a round (a link, Back through the app) terminates it", async () => {
    const api = new FakeApi();
    started(api);
    const { unmount } = within_app(api, <PracticePage param="7" />);
    await start();
    unmount();
    expect(api.changeLearning).toHaveBeenCalledWith({ action: "dsa_interview", id: 7, op: "terminate", reason: "page" });
  });

  it("a reload during a round ends it as leaving the page, and the reloaded page says so once", async () => {
    sessionStorage.clear();
    const api = new FakeApi();
    started(api);
    const { unmount } = within_app(api, <PracticePage param="7" />);
    await start();
    act(() => { window.dispatchEvent(new Event("pagehide")); });  // the page going: before it is hidden, so not "the window"
    expect(terminations(api)).toEqual([[{ action: "dsa_interview", id: 7, op: "terminate", reason: "page" }]]);
    unmount();
    expect(terminations(api)).toHaveLength(1);  // once only
    api.dsaProblem.mockResolvedValue(problem({ interview: null, interview_ended: { result: "terminated", reason: "page", why: "you left the interview page", seconds: 42, at: "" } }));
    const again = within_app(api, <PracticePage param="7" />);
    const ended = await screen.findByRole("dialog", { name: /Interview terminated/ });
    expect(within(ended).getByText(/you left the interview page/)).toBeInTheDocument();
    again.unmount();
    within_app(api, <PracticePage param="7" />);  // opened later: an old ending is not said again
    await screen.findByRole("button", { name: /Interview/ });
    expect(screen.queryByRole("dialog", { name: /Interview terminated/ })).toBeNull();
  });

  it("when every test passes the round ends and says how it went", async () => {
    const api = new FakeApi();
    started(api);
    within_app(api, <PracticePage param="7" />);
    await start();
    await userEvent.type(screen.getByRole("textbox", { name: "Your code" }), "x");
    await userEvent.click(screen.getByRole("button", { name: /^Submit/ }));
    const done = await screen.findByRole("dialog", { name: /Interview passed/ });
    expect(within(done).getByText(/5:00 of 35:00 · in time/)).toBeInTheDocument();
    expect(within(done).getByText(/25 XP, with the ×1.25 interview bonus/)).toBeInTheDocument();
    expect(screen.queryByRole("timer", { name: "Interview time left" })).toBeNull();
    expect(terminations(api)).toHaveLength(0);
  });
});

describe("re-solves", () => {
  it("a re-solve hides the old solve, and giving up puts the old code back", async () => {
    const api = new FakeApi();
    api.dsaProblem.mockResolvedValue(problem({ status: "solved", code: "class Solution:\n    def twoSum(self, nums, target):\n        \n", resolve: resolveInfo() }));
    api.changeLearning.mockImplementation(async (c: Record<string, unknown>) => (c.action === "dsa_resolve_end"
      ? { problem: problem({ status: "solved", code: "my old solution", resolve: resolveInfo({ active: false, stage: 0 }) }), resolved: { result: "gave_up" } } : { ok: true }) as never);
    within_app(api, <PracticePage param="7" />);
    expect(await screen.findByText(/Re-solve 2 of 4, from memory/)).toBeInTheDocument();
    for (const name of [/Hints/, /Solution/, /Ask XENIO/]) expect(screen.queryByRole("tab", { name })).toBeNull();
    expect(screen.getByRole("tab", { name: /Visualize/ })).toBeInTheDocument();  // your own code, traced: allowed
    expect(screen.queryByRole("button", { name: /Fix small mistakes/ })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Give up" }));
    await userEvent.click(within(screen.getByRole("alertdialog", { name: /Give up this re-solve/ })).getByRole("button", { name: "Give up" }));
    expect(api.changeLearning).toHaveBeenCalledWith({ action: "dsa_resolve_end", id: 7 });
    await waitFor(() => expect(screen.getByRole("textbox", { name: "Your code" })).toHaveValue("my old solution"));
    expect(screen.getByText(/comes back tomorrow/)).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: /Solution/ })).toBeInTheDocument();
  });

  it("a solved problem can be re-solved from the workspace: a blank editor", async () => {
    const api = new FakeApi();
    api.dsaProblem.mockResolvedValue(problem({ status: "solved", code: "my old solution", resolve: resolveInfo({ active: false }) }));
    api.changeLearning.mockResolvedValue({ problem: problem({ status: "solved", code: "", resolve: resolveInfo() }) } as never);
    within_app(api, <PracticePage param="7" />);
    await userEvent.click(await screen.findByRole("button", { name: /Re-solve \(due\)/ }));
    expect(api.changeLearning).toHaveBeenCalledWith({ action: "dsa_resolve_start", id: 7 });
    await waitFor(() => expect(screen.getByRole("textbox", { name: "Your code" })).toHaveValue("class Solution:\n    def twoSum(self, nums, target):\n        \n"));
  });

  it("the Re-solve list: what is due, and Re-solve opens a blank editor", async () => {
    const api = new FakeApi();
    api.dsa.mockResolvedValue({ settings: { started: true, language: "python", languages: { python: "Python" }, remind: "", goal: 1, stage: "", mix: "both", handle: "" },
      xp, awards: [], streak, heat: [], today: null, recent: [], solved: 4, due_reviews: 0, due_resolves: 1, sheets: [], stages: [] } as unknown as DsaStatus);
    api.dsaProblems.mockResolvedValue({ problems: [] });
    api.changeLearning.mockImplementation(async (c: Record<string, unknown>) => (c.action === "dsa_resolves"
      ? { due: [{ id: 9, title: "Valid Anagram", level: "Easy", concept: "Counting", stage: 2, total: 4, due: "2026-12-09", late: 2, active: false, failed: 0, last: null, passes: 2, misses: 0 }],
        upcoming: [{ id: 3, title: "Two Sum", level: "Easy", concept: "Lookups", stage: 0, total: 4, due: "2026-12-14", late: 0, active: false, failed: 0, last: null, passes: 0, misses: 0 }],
        mastered: 1, days: [1, 3, 7, 21] }
      : c.action === "dsa_resolve_start" ? { problem: problem({ id: 9 }) } : { path: { steps: [], current: 0, done: 0, total: 0 } }) as never);
    within_app(api, <PracticePage param={null} />);
    await userEvent.click(await screen.findByRole("tab", { name: /Re-solve/ }));
    expect(screen.getByRole("tab", { name: /Re-solve/ })).toHaveTextContent("1");
    expect(await screen.findByText("Valid Anagram")).toBeInTheDocument();
    expect(screen.getByText("2 days late")).toBeInTheDocument();
    expect(screen.getByText(/1, 3, 7 and 21 days/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /^Re-solve$/ }));
    expect(api.changeLearning).toHaveBeenCalledWith({ action: "dsa_resolve_start", id: 9 });
    await waitFor(() => expect(window.location.hash).toBe("#/practice/9"));
  });
});

describe("the mistake journal", () => {
  it("bug types with a trend, the failing test of each mistake, and a drill from problems already here", async () => {
    const api = new FakeApi();
    api.dsa.mockResolvedValue({ settings: { started: true, language: "python", languages: { python: "Python" }, remind: "", goal: 1, stage: "", mix: "both", handle: "" },
      xp, awards: [], streak, heat: [], today: null, recent: [], solved: 4, due_reviews: 0, sheets: [], stages: [] } as unknown as DsaStatus);
    api.dsaProblems.mockResolvedValue({ problems: [] });
    api.changeLearning.mockImplementation(async (c: Record<string, unknown>) => (c.action === "dsa_journal"
      ? { total: 3, kinds: [{ kind: "off_by_one", label: "Off-by-one", tip: "Check < vs <=.", count: 2, month: 2, before: 0, problems: 2 },
        { kind: "secret", label: "Edge case: empty input", tip: "Return early.", count: 1, month: 0, before: 1, problems: 1 }],
        entries: [{ id: 5, problem_id: 7, title: "Two Sum", level: "Easy", concept: "Lookups", at: "2026-12-11T10:00:00", verdict: "wrong", kind: "off_by_one", label: "Off-by-one",
          language: "python", test: "Example 1", input: "nums = [2,7,11,15]\ntarget = 9", expected: "[0,1]", got: "[0,2]", error: "", secret: false, passed: 0, total: 150, resolve: false },
        { id: 4, problem_id: 8, title: "Hidden one", level: "Easy", concept: "Lookups", at: "2026-12-10T10:00:00", verdict: "wrong", kind: "secret", label: "Edge case: empty input",
          language: "python", test: "", input: "", expected: "", got: "", error: "", secret: true, passed: 3, total: 9, resolve: false }] }
      : c.action === "dsa_drill" ? { kind: "off_by_one", label: "Off-by-one", tip: "Check < vs <=.", patterns: ["Binary search"],
        problems: [{ id: 7, title: "Two Sum", level: "Easy", status: "solved", concept: "Lookups", why: "you made this mistake here" }] }
      : c.action === "dsa_resolve_start" ? { problem: problem() } : { path: { steps: [], current: 0, done: 0, total: 0 } }) as never);
    within_app(api, <PracticePage param={null} />);
    await userEvent.click(await screen.findByRole("tab", { name: /Mistakes/ }));
    expect(await screen.findByRole("button", { name: "Off-by-one" })).toBeInTheDocument();
    expect(screen.getByText("[0,2]")).toBeInTheDocument();
    expect(screen.getByText(/Failed on a secret test: its values stay hidden/)).toBeInTheDocument();
    await userEvent.click(screen.getAllByRole("button", { name: /Drill/ })[0]!);
    expect(api.changeLearning).toHaveBeenCalledWith({ action: "dsa_drill", kind: "off_by_one" });
    const box = await screen.findByRole("region", { name: "Drill: Off-by-one" });
    await userEvent.click(within(box).getByRole("button", { name: /Re-solve/ }));
    expect(api.changeLearning).toHaveBeenCalledWith({ action: "dsa_resolve_start", id: 7 });
  });
});

describe("the step-through visualizer", () => {
  const list = (value: unknown[]) => ({ kind: "list" as const, value, length: value.length, type: "list" });
  const vars = (extra: Record<string, unknown> = {}) => ({ nums: list([2, 7, 11, 15]), target: { kind: "num", value: 9 }, ...extra });
  const frame = (line: number, extra: Record<string, unknown> = {}) => [{ call: 0, fn: "twoSum", line, vars: vars(extra) }];
  const map = (pairs: [unknown, unknown][]) => ({ kind: "dict", value: pairs, length: pairs.length, type: "dict" });
  const trace = {
    steps: [
      { line: 2, event: "call", call: 0, stack: frame(2), out: 0 },
      { line: 3, event: "line", call: 0, stack: frame(3), out: 0 },
      { line: 4, event: "line", call: 0, stack: frame(4, { seen: map([]) }), out: 0 },
      { line: 5, event: "line", call: 0, stack: frame(5, { seen: map([]), i: { kind: "num", value: 0 }, x: { kind: "num", value: 2 } }), out: 0 },
      { line: 4, event: "line", call: 0, stack: frame(4, { seen: map([[2, 0]]), i: { kind: "num", value: 0 }, x: { kind: "num", value: 2 } }), out: 0 },
      { line: 6, event: "return", call: 0, stack: frame(6, { seen: map([[2, 0]]), i: { kind: "num", value: 1 }, x: { kind: "num", value: 7 } }), out: 0, ret: list([0, 1]) },
    ],
    calls: [{ id: 0, parent: null, fn: "twoSum", args: {}, start: 0, ret: list([0, 1]), done: 5 }], cut: false, stdout: "", result: list([0, 1]), error: "",
    input: ["nums = [2,7,11,15]", "target = 9"], expected: [0, 1], params: ["nums", "target"], function: "twoSum",
  } as unknown as DsaTrace;

  it("traces the code on a testcase and plays back the real values: cells, a pointer, the map filling, the answer beside the expected one", async () => {
    const api = new FakeApi();
    api.dsaProblem.mockResolvedValue(problem({ code: "class Solution:\n    def twoSum(self, nums, target):\n        seen = {}\n        for i, x in enumerate(nums):\n            pass\n        return [0, 1]\n" }));
    api.changeLearning.mockImplementation(async (c: Record<string, unknown>) => (c.action === "dsa_trace" ? { trace } : { ok: true }) as never);
    const { container } = within_app(api, <PracticePage param="7" />);
    await userEvent.click(await screen.findByRole("tab", { name: /Visualize/ }));
    await userEvent.click(screen.getByRole("button", { name: /Step through my code/ }));
    expect(api.changeLearning).toHaveBeenCalledWith(expect.objectContaining({ action: "dsa_trace", id: 7, language: "python", case: ["[2,7,11,15]", "9"] }));
    expect(await screen.findByText("Calls twoSum")).toBeInTheDocument();
    expect(screen.getByText("1 / 6")).toBeInTheDocument();
    for (let i = 0; i < 3; i++) await userEvent.click(screen.getByRole("button", { name: "Step forward" }));
    expect(screen.getByText("About to run line 5")).toBeInTheDocument();
    expect(container.querySelector(".st-code__line.is-now")?.textContent).toContain("5");
    expect(container.querySelector(".st-ptr")?.textContent).toBe("i");  // i = 0, under nums[0]
    await userEvent.click(screen.getByRole("button", { name: "Step forward" }));
    expect(container.querySelector(".st-map tr.is-new")?.textContent).toContain("2→0");  // the map's new key, lit
    await userEvent.click(screen.getByRole("button", { name: "Last step" }));
    expect(screen.getByText(/twoSum returns \[0, 1\]/)).toBeInTheDocument();
    expect(container.querySelector(".st-end.is-ok")?.textContent).toMatch(/Returned \[0, 1\] · expected \[0, 1\]/);
  });

  it("C++ steps through too (2026-12-11), its values written the C++ way", async () => {
    const api = new FakeApi();
    const code = "class Solution {\npublic:\n    vector<int> twoSum(vector<int>& nums, int target) {\n        return {0, 1};\n    }\n};";
    api.dsaProblem.mockResolvedValue(problem({ language: "cpp", code, starter: { python: "", cpp: code } }));
    const cppTrace = { ...trace, steps: [
      { line: 3, event: "call", call: 0, stack: frame(3, { head: { kind: "none", value: null }, ok: { kind: "bool", value: true } }), out: 0 },
      { line: 4, event: "return", call: 0, stack: frame(4, { head: { kind: "none", value: null }, ok: { kind: "bool", value: false } }), out: 0, ret: list([0, 1]) },
    ] } as unknown as DsaTrace;
    api.changeLearning.mockImplementation(async (c: Record<string, unknown>) => (c.action === "dsa_trace" ? { trace: cppTrace } : { ok: true }) as never);
    const { container } = within_app(api, <PracticePage param="7" />);
    await userEvent.click(await screen.findByRole("tab", { name: /Visualize/ }));
    expect(screen.queryByText(/Step-through runs/)).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Step through my code/ }));
    expect(api.changeLearning).toHaveBeenCalledWith(expect.objectContaining({ action: "dsa_trace", language: "cpp" }));
    expect(await screen.findByText("Calls twoSum")).toBeInTheDocument();
    const vars = container.querySelector(".st-vars")?.textContent ?? "";
    expect(vars).toContain("nullptr");
    expect(vars).toContain("true");
    expect(vars).not.toContain("None");
    expect(container.querySelector(".st-code__line.is-now")?.textContent).toContain("vector");
  });

  it("JavaScript is not traced, said plainly", async () => {
    const api = new FakeApi();
    api.dsaProblem.mockResolvedValue(problem({ language: "javascript", languages: { python: "Python", cpp: "C++", javascript: "JavaScript" }, starter: { python: "", javascript: "var twoSum = function() {};" } }));
    within_app(api, <PracticePage param="7" />);
    await userEvent.click(await screen.findByRole("tab", { name: /Visualize/ }));
    expect(screen.getByText(/Step-through runs Python and C\+\+/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Step through my code/ })).toBeDisabled();
  });
});
