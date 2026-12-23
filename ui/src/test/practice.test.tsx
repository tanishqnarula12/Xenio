import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { DsaProblem, DsaProfile, DsaStatus } from "../api/types";
import { CodingProfile } from "../profile/CodingProfile";
import { AppController } from "../state/controller";
import { AppProvider } from "../state/context";
import { Store } from "../state/store";
import { PracticePage } from "../teach/Practice";
import { FakeApi, fakeFullscreen, renderApp } from "./fakes";

function within_app(api: FakeApi, node: React.ReactNode) {
  const store = new Store();
  const app = new AppController(api, store);
  return { app, ...render(<AppProvider store={store} app={app}>{node}</AppProvider>) };
}

const problem = (over: Partial<DsaProblem> = {}): DsaProblem => ({
  id: 7, day: "2026-12-08", kind: "daily", stage: "Arrays & hashing", concept: "Monotonic stack", level: "Medium", title: "Car Fleet", status: "open", runs: 0,
  statement: "Count the **fleets**.", input_format: "n and target", output_format: "one number", constraints: ["1 <= n <= 10^5"],
  examples: [{ input: "1 10\n3\n3", output: "1", explain: "one car" }], hints: [], hints_left: 3, tests: ["Example 1", "same speed", "secret"],
  approach: "", solution: "", starter: { python: "import sys\n", cpp: "// c++" }, language: "python", languages: { python: "Python", cpp: "C++" }, code: "", solved_at: null,
  secret_tests: 1, points: 0, explained: 0, explain_left: 3, feedback: "", flags: [], source: "LeetCode 853 · Car Fleet", link: "", classic: 853, ...over,
} as DsaProblem);

const streak = { current: 4, best: 9, today: 0, goal: 1, done_today: false, at_risk: true };
const xp = { points: 60, level: 2, title: "Apprentice", floor: 50, next: 150, solved: { Easy: 3, Medium: 1, Hard: 0 } };
const awards = [{ key: "first_solve", name: "First solve", what: "Solve one.", earned: "2026-12-01T10:00:00" }, { key: "streak_7", name: "A full week", what: "7 days.", earned: null }];

const status = (): DsaStatus => ({
  settings: { started: true, language: "python", languages: { python: "Python" }, remind: "", goal: 1, stage: "", mix: "both", handle: "" },
  xp, awards, streak, heat: [{ day: "2026-12-08", solved: 0 }], today: null, recent: [], solved: 4, due_reviews: 0,
  sheets: [{ name: "Striver A2Z", solved: 1, total: 2, items: [
    { id: 11, section: "Step 1", title: "Count digits", link: "", number: 0, problem: 7, status: "solved" },
    { id: 12, section: "Step 1", title: "Reverse a number", link: "", number: 0, problem: null, status: "" },
  ] }],
  stages: [{ key: "arrays", name: "Arrays & hashing", ideas: [], mastered: 0, total: 3, done: false, current: true,
    classics: [{ number: 1, title: "Two Sum", level: "Easy", idea: "lookups", status: "" }] }],
} as DsaStatus);

describe("the DSA practice screen", () => {
  it("shows this month's lifelines as hearts and offers to recover a streak broken on recent missed days", async () => {
    const api = new FakeApi();
    const broken = { ...status(), heat: [{ day: "2026-12-04", solved: 0 }, { day: "2026-12-05", solved: 0 }, { day: "2026-12-06", solved: 0 }],
      streak: { ...streak, current: 0, at_risk: false, lifelines: { left: 2, per_month: 2, used: [], covered: [] },
        recover: { days: ["2026-12-04", "2026-12-05"], cost: 2, streak: 3, possible: true } } };
    const saved = { ...broken, streak: { ...broken.streak, current: 3, at_risk: true, recover: null,
      lifelines: { left: 0, per_month: 2, used: ["2026-12-04", "2026-12-05"], covered: ["2026-12-04", "2026-12-05"] } } };
    api.dsa.mockResolvedValueOnce(broken as DsaStatus).mockResolvedValue(saved as DsaStatus);
    api.dsaProblems.mockResolvedValue({ problems: [] });
    api.changeLearning.mockImplementation(async (c: Record<string, unknown>) => (c.action === "dsa_path"
      ? { path: { steps: [], current: 0, done: 0, total: 0 } } : { streak: saved.streak }) as never);
    within_app(api, <PracticePage param={null} />);
    expect(await screen.findByText(/Your 3-day streak broke/)).toBeInTheDocument();
    expect(screen.getByLabelText("2 of 2 streak lifelines left this month")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Recover streak · uses 2 lifelines" }));
    expect(api.changeLearning).toHaveBeenCalledWith({ action: "dsa_recover_streak" });
    expect(await screen.findByLabelText("0 of 2 streak lifelines left this month")).toBeInTheDocument();
    expect(screen.queryByText(/streak broke/)).not.toBeInTheDocument();
    expect(screen.getAllByLabelText(/covered by a lifeline/)).toHaveLength(2);
  });

  it("opens on Teach & Solve; the interview classics come next, then the sheet; a problem not written yet is written and opened in the editor", async () => {
    const api = new FakeApi();
    api.dsa.mockResolvedValue(status());
    api.dsaProblems.mockResolvedValue({ problems: [] });
    api.changeLearning.mockImplementation(async (c: Record<string, unknown>) => (c.action === "dsa_path"
      ? { path: { steps: [], current: 0, done: 0, total: 0 } } : { problem: problem({ id: 42 }) }) as never);
    within_app(api, <PracticePage param={null} />);
    expect(await screen.findByRole("tab", { name: /Teach & Solve/ })).toHaveAttribute("aria-selected", "true");  // 2026-12-09: learning first
    await userEvent.click(screen.getByRole("tab", { name: /Interview classics/ }));
    expect(screen.getByRole("tab", { name: /Interview classics/ })).toHaveAttribute("aria-selected", "true");
    const tabs = screen.getAllByRole("tab").map((t) => t.textContent ?? "");
    expect(tabs.findIndex((t) => t.includes("Interview classics"))).toBeLessThan(tabs.findIndex((t) => t.includes("Striver A2Z")));
    await userEvent.click(screen.getByRole("tab", { name: /Striver A2Z/ }));
    expect(screen.getByRole("button", { name: "Count digits" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Reverse a number" }));
    expect(api.changeLearning).toHaveBeenCalledWith({ action: "dsa_sheet_item", id: 12 });
    await waitFor(() => expect(window.location.hash).toBe("#/practice/42"));
    await userEvent.click(screen.getByRole("tab", { name: /Interview classics/ }));
    await userEvent.click(screen.getByRole("button", { name: /Two Sum/ }));
    expect(api.changeLearning).toHaveBeenCalledWith({ action: "dsa_practice", number: 1 });
  });

  it("the workspace runs a testcase against its expected output, and Submit gives the judge's verdict", async () => {
    const api = new FakeApi();
    api.dsaProblem.mockResolvedValue(problem());
    api.changeLearning.mockImplementation(async (change: Record<string, unknown>) => {
      if (change.action === "run_code") return { result: { stdout: "1\n", stderr: "", exit: 0, ms: 9, timed_out: false, phase: "run" } } as never;
      if (change.action === "dsa_submit") {
        return { ok: true, passed: 2, total: 3, all_passed: false, solved_now: false, counted: true, flags: [], why: "", points: 0, awards: [], xp, streak, problem: problem(),
          results: [{ name: "Example 1", stdin: "1 10\n3\n3", expected: "1", got: "1", error: "", timed_out: false, passed: true, hidden: false },
            { name: "same speed", stdin: "2 9\n0 1\n1 1", expected: "2", got: "1", error: "", timed_out: false, passed: false, hidden: true },
            { name: "secret", stdin: "", expected: "", got: "", error: "", timed_out: false, passed: true, hidden: true, secret: true }] } as never;
      }
      return {} as never;
    });
    within_app(api, <PracticePage param="7" />);
    expect(await screen.findByRole("heading", { name: "Car Fleet" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /^Run/ }));
    expect(api.changeLearning).toHaveBeenCalledWith(expect.objectContaining({ action: "run_code", stdin: "1 10\n3\n3" }));
    expect(await screen.findByText("Matches the expected output")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /^Submit/ }));
    expect(await screen.findByText("Wrong Answer")).toBeInTheDocument();
    expect(screen.getByText("2 / 3 testcases passed")).toBeInTheDocument();
    expect(screen.getAllByText("same speed").length).toBe(2); // the failing case, and its chip in the list of tests
  });

  it("the solution stays locked until the problem is over, and a long paste is refused in the editor", async () => {
    const api = new FakeApi();
    api.dsaProblem.mockResolvedValue(problem());
    within_app(api, <PracticePage param="7" />);
    await screen.findByRole("heading", { name: "Car Fleet" });
    await userEvent.click(screen.getByRole("tab", { name: /Solution/ }));
    expect(screen.getByText("The solution opens when you finish")).toBeInTheDocument();
    const editor = screen.getByLabelText("Your code");
    await userEvent.click(editor);
    await userEvent.paste("x".repeat(200));
    expect((editor as HTMLTextAreaElement).value).not.toContain("x".repeat(200));
    expect(screen.getByText(/Paste is off here/)).toBeInTheDocument();
  });
});

const profile = (over: Partial<DsaProfile> = {}): DsaProfile => ({
  handle: "Tanish", since: "2026-11-20T10:00:00", xp, streak, year: Array.from({ length: 365 }, (_, i) => ({ day: `2026-01-${String((i % 28) + 1).padStart(2, "0")}`, solved: i === 364 ? 2 : 0 })),
  active_days: 1, solved: 4, tried: 5, hint_free: 3, explained: 1, languages: [{ name: "Python", solved: 4 }], skills: [{ name: "Two pointers", solved: 2 }],
  stages: { done: 0, total: 14 }, classics: { solved: 1, total: 97 }, sheets: [{ name: "Striver A2Z", solved: 1, total: 452 }], awards, recent: [], ...over,
});

describe("the coding profile", () => {
  it("shows the level, the solved counts and the achievements, all from the record", async () => {
    const api = new FakeApi();
    api.dsaProfile.mockResolvedValue(profile());
    within_app(api, <CodingProfile />);
    expect(await screen.findByRole("heading", { name: /Tanish/ })).toBeInTheDocument();
    expect(screen.getByText("Apprentice")).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "4 solved: 3 Easy, 1 Medium, 0 Hard" })).toBeInTheDocument();
    expect(screen.getByText("75%")).toBeInTheDocument(); // 3 of 4 without hints
    expect(screen.getAllByText("First solve").length).toBeGreaterThan(0);
    expect(screen.getByText("Striver A2Z")).toBeInTheDocument();
  });

  it("the name can be changed, and the share card says so where it cannot be drawn", async () => {
    const api = new FakeApi();
    api.dsaProfile.mockResolvedValue(profile({ handle: "" }));
    api.changeLearning.mockResolvedValue({} as never);
    within_app(api, <CodingProfile />);
    await userEvent.click(await screen.findByRole("button", { name: "Set your profile name" }));
    const input = screen.getByPlaceholderText("Your name or handle");
    await userEvent.type(input, "tanish_codes");
    await userEvent.click(screen.getByRole("button", { name: "Save the name" }));
    expect(api.changeLearning).toHaveBeenCalledWith({ action: "dsa_settings", handle: "tanish_codes" });
    await userEvent.click(screen.getByRole("button", { name: /Share card/ }));
    const dialog = screen.getByRole("dialog", { name: "Share your DSA profile" });
    expect(await within(dialog).findByText("This browser could not draw the picture.")).toBeInTheDocument(); // jsdom has no canvas
  });

  it("Profile and Settings sit at the bottom of the sidebar, with the level", async () => {
    const api = new FakeApi();
    api.dsaProfile.mockResolvedValue(profile());
    await renderApp(api, "home");
    const nav = screen.getByRole("navigation", { name: "Mission Control" });
    const foot = nav.querySelector(".sidebar-foot") as HTMLElement;
    expect(await within(foot).findByText("Tanish")).toBeInTheDocument();
    expect(within(foot).getByText("Lv 2 · Apprentice")).toBeInTheDocument();
    expect(within(foot).getByRole("link", { name: "Settings" })).toHaveAttribute("href", "#/settings");
  });
});

const period = (over: Partial<import("../api/types").DsaPeriod> = {}): import("../api/types").DsaPeriod => ({
  solved: 3, by_level: { Easy: 2, Medium: 1, Hard: 0 }, xp: 40, minutes: 95, submissions: 6, verdicts: { accepted: 3, wrong: 2, time: 1, error: 0 },
  acceptance: 50, first_try: 1, hinted: 1, explained: 1, interviews: 0, revealed: 1, active_days: 3, avg_minutes: { Easy: 12, Medium: 31 }, ...over,
});

describe("the DSA reports and the weekly test", () => {
  it("shows the week against the week before, the charts, what went wrong and what to do", async () => {
    const api = new FakeApi();
    api.dsa.mockResolvedValue(status());
    api.dsaProblems.mockResolvedValue({ problems: [] });
    api.dsaReport.mockResolvedValue({
      period: "week", from: "2026-12-02", to: "2026-12-08", now: period(), before: period({ solved: 1, xp: 10, minutes: 30, first_try: 0 }),
      daily: Array.from({ length: 7 }, (_, i) => ({ day: `2026-12-0${i + 2}`, solved: i % 2, minutes: i * 10 })),
      strong: [{ name: "Two pointers", solved: 2, fails: 0, revealed: 0, hinted: 0, score: 4 }], weak: [{ name: "Sliding window", solved: 0, fails: 3, revealed: 1, hinted: 0, score: -6 }],
      mistakes: [{ id: 9, title: "Window Max", level: "Medium", concept: "Sliding window", status: "revealed", what: ["3 wrong answers", "gave up and saw the solution"], feedback: "" }],
      advice: ["Revise Sliding window: that is where most of the mistakes were."], streak, test: null,
    });
    api.changeLearning.mockResolvedValue({ test: { id: 1, week: "2026-W50", minutes: 70, started: null, finished: null, seconds_left: null, focus: ["Sliding window"],
      problems: [{ id: 21, title: "Test one", level: "Medium", status: "open", concept: "Sliding window", points: 0 }], solved: 0, total: 1, score: 0 } } as never);
    within_app(api, <PracticePage param={null} />);
    await userEvent.click(await screen.findByRole("tab", { name: /Reports/ }));
    expect(await screen.findByText("1 h 35 min")).toBeInTheDocument();
    expect(screen.getByText("+2 vs before")).toBeInTheDocument();  // solved 3 against 1
    expect(screen.getByRole("img", { name: /Problems solved per day/ })).toBeInTheDocument();
    expect(screen.getByRole("img", { name: /Minutes coding per day/ })).toBeInTheDocument();
    expect(screen.getByText("Window Max")).toBeInTheDocument();
    expect(screen.getByText("3 wrong answers · gave up and saw the solution")).toBeInTheDocument();
    expect(screen.getByText(/Revise Sliding window/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("tab", { name: "This month" }));
    expect(api.dsaReport).toHaveBeenLastCalledWith("month", expect.anything());
    await userEvent.click(screen.getByRole("tab", { name: "This week" }));
    await userEvent.click(await screen.findByRole("button", { name: /Make this week's test/ }));
    expect(api.changeLearning).toHaveBeenCalledWith({ action: "dsa_test" });
  });
});

describe("the workspace's clock, interview mode and the list's order", () => {
  it("interview mode (strict): the rules first, only the question and the editor, and leaving the window ends the round at once", async () => {
    const undoFull = fakeFullscreen();
    try {
    const api = new FakeApi();
    api.dsaProblem.mockResolvedValue(problem({ interview_minutes: 35, seconds: 65 }));
    const round = { started: "2026-12-11T10:00:00", elapsed: 0, limit: 35 * 60, away: 0, away_limit: 2 };
    api.changeLearning.mockImplementation(async (c: Record<string, unknown>) => (c.action === "dsa_interview"
      ? { problem: problem({ interview_minutes: 35, seconds: 65, interview: c.op === "start" ? round : null,
        interview_ended: c.op === "terminate" ? { result: "terminated", reason: "window", why: "you left the interview window", seconds: 12, at: "" } : null }) }
      : { ok: true }) as never);
    within_app(api, <PracticePage param="7" />);
    await screen.findByRole("heading", { name: "Car Fleet" });
    expect(screen.getByRole("button", { name: "Time on this problem" })).toHaveTextContent("1:05");  // time already spent on it
    await userEvent.click(screen.getByRole("button", { name: /Interview/ }));
    const rules = screen.getByRole("dialog", { name: /Interview mode/ });
    expect(within(rules).getByText(/35 minutes for a Medium problem/)).toBeInTheDocument();
    await userEvent.click(within(rules).getByRole("button", { name: "Start the interview" }));
    expect(api.changeLearning).toHaveBeenCalledWith({ action: "dsa_interview", id: 7, op: "start" });  // the round is kept by XENIO
    expect(await screen.findByRole("timer", { name: "Interview time left" })).toHaveTextContent("35:00");  // not 33:55: the 65 s before do not count
    expect(screen.getAllByRole("tab").map((t) => t.textContent?.trim())).toEqual(["Description", "Testcase", "Test result"]);  // nothing else
    expect(screen.queryByRole("link", { name: /Problems/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /Previous problem|Next problem|Full screen|Leave full screen/ })).toBeNull();
    expect(document.fullscreenElement).not.toBeNull();  // real full screen, not the window merely filled
    const later = Date.now() + 3000;  // past full screen's own animation
    const clock = vi.spyOn(Date, "now").mockReturnValue(later);
    act(() => { Object.defineProperty(document, "visibilityState", { value: "hidden", configurable: true }); document.dispatchEvent(new Event("visibilitychange")); });
    act(() => { Object.defineProperty(document, "visibilityState", { value: "visible", configurable: true }); });
    clock.mockRestore();
    expect(api.changeLearning).toHaveBeenCalledWith({ action: "dsa_interview", id: 7, op: "terminate", reason: "window" });
    const ended = await screen.findByRole("dialog", { name: /Interview terminated/ });
    expect(within(ended).getByText(/you left the interview window/)).toBeInTheDocument();
    expect(screen.queryByRole("timer", { name: "Interview time left" })).toBeNull();
    } finally { undoFull(); }
  });

  it("a weekly-test problem asks to start under interview rules", async () => {
    const api = new FakeApi();
    api.dsaProblem.mockResolvedValue(problem({ kind: "test" }));
    within_app(api, <PracticePage param="7" />);
    expect(await screen.findByRole("dialog", { name: /Weekly test: interview rules/ })).toBeInTheDocument();
  });

  it("Previous and Next follow the list the problem was opened from, writing a problem not written yet", async () => {
    sessionStorage.setItem("xenio-dsa-queue", JSON.stringify([{ title: "A", problem: 6 }, { title: "Car Fleet", problem: 7 }, { title: "C", problem: null, start: { action: "dsa_sheet_item", id: 12 } }]));
    const api = new FakeApi();
    api.dsaProblem.mockResolvedValue(problem());
    api.changeLearning.mockResolvedValue({ problem: problem({ id: 8 }) } as never);
    within_app(api, <PracticePage param="7" />);
    await screen.findByRole("heading", { name: "Car Fleet" });
    await userEvent.click(screen.getByRole("button", { name: "Previous problem" }));
    expect(window.location.hash).toBe("#/practice/6");
    await userEvent.click(screen.getByRole("button", { name: "Next problem" }));
    expect(api.changeLearning).toHaveBeenCalledWith({ action: "dsa_sheet_item", id: 12 });
    await waitFor(() => expect(window.location.hash).toBe("#/practice/8"));
    sessionStorage.clear();
  });
});

describe("the profile picture", () => {
  it("is chosen from a file and refused plainly where the browser cannot resize it", async () => {
    const api = new FakeApi();
    api.dsaProfile.mockResolvedValue(profile());
    within_app(api, <CodingProfile />);
    await userEvent.click(await screen.findByRole("button", { name: "Add a profile picture" }));
    const user = userEvent.setup({ applyAccept: false });  // the picker's filter can be bypassed (drag and drop): XENIO checks again
    await user.upload(screen.getByLabelText("Profile picture file"), new File(["x"], "me.txt", { type: "text/plain" }));
    expect(await screen.findByText(/choose a picture/)).toBeInTheDocument();
    expect(api.changeLearning).not.toHaveBeenCalled();
  });

  it("a saved picture shows, and can be removed", async () => {
    const api = new FakeApi();
    api.dsaProfile.mockResolvedValue(profile({ avatar: "data:image/jpeg;base64,/9j/AAAA" }));
    api.changeLearning.mockResolvedValue({ avatar: null } as never);
    within_app(api, <CodingProfile />);
    expect(await screen.findByRole("button", { name: "Change your profile picture" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Remove" }));
    expect(api.changeLearning).toHaveBeenCalledWith({ action: "dsa_avatar", avatar: "" });
  });
});

describe("the LeetCode-style judge", () => {
  const fn = (over: Partial<DsaProblem> = {}) => problem({
    style: "function", title: "Two Sum", input_format: "", output_format: "", time_limit: 10,
    signature: { function: "twoSum", params: [{ name: "nums", type: "int[]" }, { name: "target", type: "int" }], returns: "int[]", compare: "exact" },
    examples: [{ input: "nums = [2,7,11,15], target = 9", output: "[0,1]", explain: "", args: ["[2,7,11,15]", "9"] }],
    starter: { python: "class Solution:\n    def twoSum(self, nums: List[int], target: int) -> List[int]:\n        \n" },
    tests: Array.from({ length: 150 }, (_, i) => `Test ${i + 1}`), chat: [], ...over,
  });

  it("Run sends the edited testcases (one value per parameter) and shows each answer beside the expected one", async () => {
    const api = new FakeApi();
    api.dsaProblem.mockResolvedValue(fn());
    api.changeLearning.mockImplementation(async (change: Record<string, unknown>) => {
      if (change.action === "dsa_run") return { result: { phase: "run", error: "", ms: 31, all_passed: false, cases: [
        { input: ["nums = [2,7,11,15]", "target = 9"], output: "[0,1]", expected: "[0,1]", stdout: "", passed: true, error: "", timed_out: false, ran: true },
        { input: ["nums = [2,7,11,15]", "target = 18"], output: "[0,0]", expected: "[1,2]", stdout: "debug 3", passed: false, error: "", timed_out: false, ran: true }] } } as never;
      return {} as never;
    });
    within_app(api, <PracticePage param="7" />);
    expect(await screen.findByLabelText("nums for case 1")).toHaveValue("[2,7,11,15]");
    expect(screen.queryByLabelText("Input for the program")).not.toBeInTheDocument();  // no stdin here: the method gets its arguments
    expect((screen.getByLabelText("Your code") as HTMLTextAreaElement).value).toContain("class Solution");
    await userEvent.click(screen.getByRole("button", { name: "Add a testcase" }));
    const target = screen.getByLabelText("target for case 2");
    await userEvent.clear(target);
    await userEvent.type(target, "18");
    await userEvent.click(screen.getByRole("button", { name: /^Run/ }));
    expect(api.changeLearning).toHaveBeenCalledWith(expect.objectContaining({ action: "dsa_run", id: 7, cases: [["[2,7,11,15]", "9"], ["[2,7,11,15]", "18"]] }));
    expect(await screen.findByText("Wrong Answer")).toBeInTheDocument();
    expect(screen.getByText("[1,2]")).toBeInTheDocument();  // the failing case is shown first, with what the code printed
    expect(screen.getByText("debug 3")).toBeInTheDocument();
  });

  it("the code editor closes brackets and keeps the indent on Enter, as on the coding sites", async () => {
    const api = new FakeApi();
    api.dsaProblem.mockResolvedValue(fn());
    within_app(api, <PracticePage param="7" />);
    const editor = await screen.findByLabelText("Your code") as HTMLTextAreaElement;
    await userEvent.clear(editor);
    await userEvent.type(editor, "    if (x) {{{Enter}y = \"a");
    expect(editor.value).toBe('    if (x) {\n        y = "a"\n    }');
  });

  it("Submit says how many of the testcases passed and shows the one that failed", async () => {
    const api = new FakeApi();
    api.dsaProblem.mockResolvedValue(fn());
    const results = Array.from({ length: 150 }, (_, i) => ({ name: `Test ${i + 1}`, stdin: "", expected: "", got: "", error: "", timed_out: false, passed: i < 37, hidden: true, skipped: i > 37 }));
    results[37] = { ...results[37]!, name: "Random test 30", stdin: "nums = [3,3]\ntarget = 6", expected: "[0,1]", got: "[]", passed: false, skipped: false };
    api.changeLearning.mockResolvedValue({ ok: true, passed: 37, total: 150, all_passed: false, verdict: "wrong", solved_now: false, counted: false, flags: [], why: "", points: 0,
      awards: [], xp, streak, problem: fn(), results } as never);
    within_app(api, <PracticePage param="7" />);
    await userEvent.click(await screen.findByRole("button", { name: /^Submit/ }));
    expect(await screen.findByText("37 / 150 testcases passed")).toBeInTheDocument();
    expect(screen.getByText("Wrong Answer")).toBeInTheDocument();
    expect(screen.getByRole("progressbar", { name: "Testcases passed" })).toHaveAttribute("aria-valuenow", "37");
    expect(screen.getByText(/Testcase 38 of 150/)).toBeInTheDocument();
    expect(screen.getByText("nums = [3,3]\ntarget = 6", { normalizer: (t) => t })).toBeInTheDocument();
  });

  it("Format and Fix write into the editor, and Undo puts your code back", async () => {
    const api = new FakeApi();
    api.dsaProblem.mockResolvedValue(fn({ code: "class Solution{public: int f(){return 1;}};" }));
    api.changeLearning.mockImplementation(async (change: Record<string, unknown>) => {
      if (change.action === "dsa_format") return { code: "class Solution {\npublic:\n    int f() {\n        return 1;\n    }\n};\n" } as never;
      if (change.action === "dsa_fix") return { code: "fixed code\n", changed: 1, changes: [{ line: 3, what: "brace" }], check: null, counted_as_hint: true,
        problem: fn({ chat: [{ role: "you", text: "Fix the small mistakes in my code", at: "" }, { role: "xenio", text: "Fixed 1 small mistake and wrote it into your code:\n- line 3: brace", at: "" }] }) } as never;
      return {} as never;
    });
    within_app(api, <PracticePage param="7" />);
    const editor = await screen.findByLabelText("Your code") as HTMLTextAreaElement;
    await userEvent.click(screen.getByRole("button", { name: "Format my code" }));
    await waitFor(() => expect(editor.value).toBe("class Solution {\npublic:\n    int f() {\n        return 1;\n    }\n};\n"));
    await userEvent.click(screen.getByRole("button", { name: "Undo XENIO's fix" }));
    expect(editor.value).toBe("class Solution{public: int f(){return 1;}};");
    await userEvent.click(screen.getByRole("button", { name: /Fix small mistakes/ }));
    await waitFor(() => expect(editor.value).toBe("fixed code\n"));
    expect(api.changeLearning).toHaveBeenCalledWith(expect.objectContaining({ action: "dsa_fix", id: 7, code: "class Solution{public: int f(){return 1;}};" }));
    expect(await screen.findByText(/Fixed 1 small mistake/)).toBeInTheDocument();  // the Ask tab opened to say what changed
    expect(screen.getByRole("button", { name: /Undo the fix/ })).toBeInTheDocument();
  });

  it("an accepted submission shows its runtime and, by itself, your code's complexity against the expected one", async () => {
    const api = new FakeApi();
    api.dsaProblem.mockResolvedValue(fn({ complexity: { time: "O(n)", space: "O(n)" } }));
    const results = Array.from({ length: 3 }, (_, i) => ({ name: `Test ${i + 1}`, stdin: "", expected: "", got: "", error: "", timed_out: false, passed: true, hidden: true, skipped: false }));
    api.changeLearning.mockImplementation(async (change: Record<string, unknown>) => {
      if (change.action === "dsa_submit") return { ok: true, passed: 3, total: 3, all_passed: true, verdict: "accepted", solved_now: false, counted: true, flags: [], why: "",
        points: 0, awards: [], xp, streak, problem: fn(), results, ms: 42, time_limit: 5 } as never;
      if (change.action === "dsa_complexity") return { time: "O(n)", space: "O(n)", why: "One pass with a map.", expected: { time: "O(n)", space: "O(n)" }, problem: fn() } as never;
      return {} as never;
    });
    within_app(api, <PracticePage param="7" />);
    expect(await screen.findByText("Expected complexity")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /^Submit/ }));
    expect(await screen.findByText("42 ms")).toBeInTheDocument();
    expect(await screen.findByText(/Matches the expected Time O\(n\)/)).toBeInTheDocument();  // no click (2026-12-09)
    expect(api.changeLearning).toHaveBeenCalledWith(expect.objectContaining({ action: "dsa_complexity", id: 7, auto: true }));
    expect(screen.getByText("One pass with a map.")).toBeInTheDocument();
  });

  it("Ask XENIO coaches while the problem is open, and says the first question counts as a hint", async () => {
    const api = new FakeApi();
    api.dsaProblem.mockResolvedValue(fn());
    api.changeLearning.mockResolvedValue({ ok: true, reply: "What do you need to have seen before index i?", counted_as_hint: true,
      problem: fn({ chat: [{ role: "you", text: "I'm stuck: what should I notice first?", at: "" }, { role: "xenio", text: "What do you need to have seen before index i?", at: "" }] }) } as never);
    within_app(api, <PracticePage param="7" />);
    await userEvent.click(await screen.findByRole("tab", { name: /Ask XENIO/ }));
    expect(screen.getByText(/first question counts as a hint/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "I'm stuck: what should I notice first?" }));
    expect(api.changeLearning).toHaveBeenCalledWith(expect.objectContaining({ action: "dsa_ask", id: 7, text: "I'm stuck: what should I notice first?" }));
    expect(await screen.findByText("What do you need to have seen before index i?")).toBeInTheDocument();
  });

  it("an open problem in the older stdin format offers to be rewritten LeetCode style", async () => {
    const api = new FakeApi();
    api.dsaProblem.mockResolvedValue(problem({ style: "stdin" }));
    api.changeLearning.mockResolvedValue({ problem: fn() } as never);
    within_app(api, <PracticePage param="7" />);
    await userEvent.click(await screen.findByRole("button", { name: /Rewrite it LeetCode style/ }));
    expect(api.changeLearning).toHaveBeenCalledWith({ action: "dsa_upgrade", id: 7 });
    expect(await screen.findByLabelText("nums for case 1")).toBeInTheDocument();
    expect((screen.getByLabelText("Your code") as HTMLTextAreaElement).value).toContain("def twoSum");
  });

  it("the solution is in the language being written: never Python unless it is asked for", async () => {
    const over = { status: "solved" as const, style: "function" as const, language: "cpp", approach: "One pass.", solution: "print('python')", solutions: {}, code: "int mine;",
      starter: { python: "class Solution:", cpp: "class Solution {};" } };
    const api = new FakeApi();
    api.dsa.mockResolvedValue(status());
    api.dsaProblem.mockResolvedValue(problem(over as never));
    let asked = 0;
    api.changeLearning.mockImplementation(async (c: Record<string, unknown>) => {
      if (c.action !== "dsa_solution") return { ok: true } as never;
      expect(c.language).toBe("cpp");
      if (++asked <= 2) throw new Error("XENIO could not answer now: the models are busy. Try again in a moment");
      return { problem: problem({ ...over, solutions: { cpp: "int theirs;" } } as never) } as never;
    });
    const { container } = within_app(api, <PracticePage param="7" />);
    await userEvent.click(await screen.findByRole("tab", { name: /Solution/ }));
    expect(await screen.findByText(/the models are busy/)).toBeInTheDocument();
    expect(asked).toBe(2);  // tried twice before saying so, and said beside the solution: no message left over the page
    expect(container.querySelector(".px-toast")).toBeNull();
    expect(container.textContent).not.toContain("print('python')");
    await userEvent.click(screen.getByRole("button", { name: /Show the Python one meanwhile/ }));
    expect(container.textContent).toContain("print('python')");
    await userEvent.click(screen.getByRole("button", { name: /Write it in C\+\+/ }));
    await waitFor(() => expect(container.querySelector(".px-solution")?.textContent).toContain("int theirs;"));
    expect(container.textContent).not.toContain("print('python')");
  });

  it("an error leaves by itself after a few seconds, or when it is closed", async () => {
    const api = new FakeApi();
    api.dsa.mockResolvedValue(status());
    api.dsaProblem.mockResolvedValue(problem({ code: "x = 1" }));
    api.changeLearning.mockImplementation(async (c: Record<string, unknown>) => { if (c.action === "dsa_submit") throw new Error("it broke"); return { ok: true } as never; });
    within_app(api, <PracticePage param="7" />);
    const submit = await screen.findByRole("button", { name: /^Submit/ });
    await userEvent.click(submit);
    expect(await screen.findByText("it broke")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Close this message" }));
    expect(screen.queryByText("it broke")).toBeNull();
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      await userEvent.click(submit);
      expect(await screen.findByText("it broke")).toBeInTheDocument();
      await act(async () => { vi.advanceTimersByTime(6500); });
      expect(screen.queryByText("it broke")).toBeNull();
    } finally { vi.useRealTimers(); }
  });
});
