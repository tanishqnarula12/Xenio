import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { DsaProblem, DsaStatus } from "../api/types";
import { AppController } from "../state/controller";
import { AppProvider } from "../state/context";
import { Store } from "../state/store";
import { DsaCard, DsaWorkbench } from "../teach/Dsa";
import { PracticePage } from "../teach/Practice";
import { FakeApi } from "./fakes";

function within_app(api: FakeApi, node: React.ReactNode) {
  const store = new Store();
  const app = new AppController(api, store);
  return { app, ...render(<AppProvider store={store} app={app}>{node}</AppProvider>) };
}

const problem = (over: Partial<DsaProblem> = {}): DsaProblem => ({
  id: 3, day: "2026-12-08", kind: "daily", stage: "Arrays & hashing", concept: "Counting with a hash map", level: "Easy", title: "Village Election Winner", status: "open", runs: 0,
  statement: "Find the **winner**.", input_format: "n, then n ids", output_format: "id and votes", constraints: ["1 <= n <= 1000"],
  examples: [{ input: "5\n1 2 1 3 1", output: "1 3", explain: "1 appears three times" }], hints: [], hints_left: 3, tests: ["Example 1", "single ballot", "ties"],
  approach: "", solution: "", starter: { python: "import sys\n# TODO", cpp: "// TODO" }, language: "python", languages: { python: "Python", cpp: "C++" }, code: "", solved_at: null,
  secret_tests: 1, points: 0, explained: 0, explain_left: 3, feedback: "", flags: [], source: "", link: "", classic: 0, ...over,
});

const streak = { current: 4, best: 9, today: 0, goal: 1, done_today: false, at_risk: true };

describe("a DSA problem", () => {
  it("shows the problem, starts from the starter, and only claims what the tests say", async () => {
    const api = new FakeApi();
    api.changeLearning.mockResolvedValue({ ok: true, passed: 2, total: 3, all_passed: false, solved_now: false, streak,
      results: [{ name: "Example 1", stdin: "5\n1 2 1 3 1\n", expected: "1 3", got: "1 3", error: "", timed_out: false, passed: true, hidden: false },
        { name: "single ballot", stdin: "1\n7\n", expected: "7 1", got: "7 0", error: "", timed_out: false, passed: false, hidden: true },
        { name: "ties", stdin: "2\n1 2\n", expected: "1 1", got: "1 1", error: "", timed_out: false, passed: true, hidden: true }], problem: problem({ runs: 1 }) } as never);
    within_app(api, <DsaWorkbench problem={problem()} />);
    expect(screen.getByText("Village Election Winner")).toBeInTheDocument();
    expect(screen.getByText("winner")).toBeInTheDocument();
    expect((screen.getByRole("textbox", { name: "Your code" }) as HTMLTextAreaElement).value).toBe("import sys\n# TODO");
    expect((screen.getByRole("textbox", { name: "Input for the program" }) as HTMLTextAreaElement).value).toBe("5\n1 2 1 3 1");
    await userEvent.click(screen.getByRole("button", { name: /Submit · 3 tests/ }));
    expect(api.changeLearning).toHaveBeenCalledWith({ action: "dsa_submit", id: 3, language: "python", code: "import sys\n# TODO", typed: 0, pasted: 0 });
    expect(await screen.findByText("2 of 3 tests passed.")).toBeInTheDocument();
    expect(screen.getByText(/Got:/)).toHaveTextContent("7 0");
    expect(screen.queryByText(/Solved!/)).toBeNull();
  });

  it("switching language swaps an untouched starter, never your code", async () => {
    within_app(new FakeApi(), <DsaWorkbench problem={problem()} />);
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Language" }), "cpp");
    const editor = screen.getByRole("textbox", { name: "Your code" }) as HTMLTextAreaElement;
    expect(editor.value).toBe("// TODO");
    await userEvent.type(editor, " mine");
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Language" }), "python");
    expect(editor.value).toBe("// TODO mine");
  });

  it("solved: says so with the streak, and the model solution opens", async () => {
    const api = new FakeApi();
    api.changeLearning.mockResolvedValue({ ok: true, passed: 1, total: 1, all_passed: true, solved_now: true, streak: { ...streak, current: 5, done_today: true, at_risk: false },
      results: [{ name: "Example 1", stdin: "", expected: "1 3", got: "1 3", error: "", timed_out: false, passed: true, hidden: false }],
      problem: problem({ status: "solved", approach: "Count with a map.", solution: "print(1)" }) } as never);
    within_app(api, <DsaWorkbench problem={problem({ code: "print(1)" })} />);
    await userEvent.click(screen.getByRole("button", { name: /Submit/ }));
    expect(await screen.findByText(/5-day streak/)).toBeInTheDocument();
    expect(screen.getByText("Solved")).toBeInTheDocument();
    expect(screen.getByText("The approach and a model solution")).toBeInTheDocument();
  });

  it("the solution needs a yes, and a hint is asked for", async () => {
    const api = new FakeApi();
    api.changeLearning.mockResolvedValueOnce({ ok: true, problem: problem({ hints: ["Use a dictionary."], hints_left: 2 }) } as never);
    within_app(api, <DsaWorkbench problem={problem()} />);
    await userEvent.click(screen.getByRole("button", { name: /Hint \(3 left\)/ }));
    expect(await screen.findByText("Use a dictionary.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Show the solution/ }));
    const dialog = await screen.findByRole("alertdialog");
    expect(dialog).toHaveTextContent("comes back for review tomorrow");
    api.changeLearning.mockResolvedValueOnce({ ok: true, problem: problem({ status: "revealed", approach: "Count.", solution: "print(1)" }) } as never);
    await userEvent.click(within(dialog).getByRole("button", { name: "Show it" }));
    expect(api.changeLearning).toHaveBeenLastCalledWith({ action: "dsa_reveal", id: 3 });
    expect(await screen.findByText(/Solution shown/)).toBeInTheDocument();
  });

  it("review my code asks XENIO in the chat, with the failing test, not for the answer", async () => {
    const api = new FakeApi();
    const { app } = within_app(api, <DsaWorkbench problem={problem({ code: "print(0)" })} />);
    const sent: string[] = [];
    app.send = (async (text: string) => { sent.push(text); }) as never;
    await userEvent.click(screen.getByRole("button", { name: /Review my code/ }));
    expect(sent[0]).toContain("Village Election Winner");
    expect(sent[0]).toContain("Don't give me the full solution");
    expect(sent[0]).toContain("print(0)");
  });

  it("in the chat, the card opens the problem by its id", async () => {
    const api = new FakeApi();
    api.dsaProblem.mockResolvedValue(problem());
    within_app(api, <DsaCard id={3} />);
    expect(await screen.findByText("Village Election Winner")).toBeInTheDocument();
    expect(api.dsaProblem).toHaveBeenCalledWith(3);
  });
});

describe("an honest solve", () => {
  it("a long paste is refused in the editor and a short one is counted as pasted", async () => {
    const api = new FakeApi();
    api.changeLearning.mockResolvedValue({ ok: true, passed: 0, total: 3, all_passed: false, solved_now: false, counted: false, flags: [], why: "", points: 0, awards: [], streak,
      xp: { points: 0, level: 1, title: "Beginner", floor: 0, next: 50 }, results: [], problem: problem() } as never);
    within_app(api, <DsaWorkbench problem={problem()} />);
    const editor = screen.getByRole("textbox", { name: "Your code" }) as HTMLTextAreaElement;
    editor.setSelectionRange(editor.value.length, editor.value.length);
    await userEvent.click(editor);
    await userEvent.paste("x = sorted(ids)\nprint(max(ids, key=ids.count), ids.count(max(ids)))");
    expect(editor.value).toBe("import sys\n# TODO");
    expect(screen.getByText(/Paste is off in the coach/)).toBeInTheDocument();
    await userEvent.paste("ids");
    expect(editor.value).toContain("ids");
    await userEvent.click(screen.getByRole("button", { name: /Submit/ }));
    expect(api.changeLearning).toHaveBeenLastCalledWith(expect.objectContaining({ action: "dsa_submit", pasted: 3 }));
  });

  it("all tests passing on work that is not your own says it does not count", async () => {
    const api = new FakeApi();
    api.changeLearning.mockResolvedValue({ ok: true, passed: 1, total: 1, all_passed: true, solved_now: false, counted: false, flags: ["pasted"], why: "most of it was pasted in", points: 0, awards: [], streak,
      xp: { points: 0, level: 1, title: "Beginner", floor: 0, next: 50 }, results: [{ name: "Secret test 1", stdin: "", expected: "", got: "", error: "", timed_out: false, passed: true, hidden: true, secret: true }], problem: problem() } as never);
    within_app(api, <DsaWorkbench problem={problem({ code: "print(1)" })} />);
    await userEvent.click(screen.getByRole("button", { name: /Submit/ }));
    expect(await screen.findByText(/It doesn't count: most of it was pasted in/)).toBeInTheDocument();
    expect(screen.getByText(/secret: what it checks is never shown/)).toBeInTheDocument();
    expect(screen.queryByText(/Solved!/)).toBeNull();
  });

  it("after a solve: explain it back, and the original's link shows only now", async () => {
    const api = new FakeApi();
    const solved = problem({ status: "solved", points: 20, source: "LeetCode #1", link: "https://leetcode.com/problems/two-sum/", classic: 1 });
    api.changeLearning.mockResolvedValue({ ok: true, understood: true, complexity_right: true, feedback: "Yes: one pass with a map.", points: 5,
      awards: [{ key: "explainer", name: "I get it", what: "" }], xp: { points: 25, level: 1, title: "Beginner", floor: 0, next: 50 }, problem: { ...solved, explained: 1, feedback: "Yes: one pass with a map." } } as never);
    within_app(api, <DsaWorkbench problem={solved} />);
    expect(screen.getByRole("link", { name: /Open the original/ })).toHaveAttribute("href", "https://leetcode.com/problems/two-sum/");
    // three guided questions (2026-12-11): what to write is said, and the check waits for all three
    const check = screen.getByRole("button", { name: "Check my understanding" });
    expect(screen.getByText(/Still to answer: the key idea, why it gives the right answer, how fast it is/)).toBeInTheDocument();
    await userEvent.type(screen.getByRole("textbox", { name: /The key idea/ }), "I keep a map from value to index and look up the complement.");
    await userEvent.type(screen.getByRole("textbox", { name: /Why it gives the right answer/ }), "Each pair is found when its second number is reached.");
    expect(check).toBeDisabled();
    await userEvent.type(screen.getByRole("textbox", { name: /How fast it is/ }), "Time O(n), one pass; space O(n) for the map.");
    await userEvent.click(check);
    expect(api.changeLearning).toHaveBeenCalledWith(expect.objectContaining({ action: "dsa_explain", id: 3,
      text: expect.stringMatching(/^The key idea: I keep a map.*\nWhy it gives the right answer: Each pair.*\nHow fast it is: Time O\(n\)/s) }));
    expect(await screen.findByText(/one pass with a map/)).toBeInTheDocument();
    expect(screen.getByText(/I get it/)).toBeInTheDocument();
  });

  it("before the end, a classic says where it is from but hides the link", () => {
    within_app(new FakeApi(), <DsaWorkbench problem={problem({ source: "LeetCode #1", classic: 1 })} />);
    expect(screen.getByText(/Classic interview problem · LeetCode #1, in XENIO's own words/)).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Open the original/ })).toBeNull();
  });
});

describe("the DSA page: side column, roadmap and settings", () => {
  const status = (over: Partial<DsaStatus> = {}): DsaStatus => ({
    settings: { started: true, language: "python", languages: { python: "Python", cpp: "C++" }, remind: "21:00", goal: 1, stage: "", mix: "both", handle: "" }, streak, xp: { points: 35, level: 1, title: "Beginner", floor: 0, next: 50 },
    awards: [{ key: "first_solve", name: "First solve", what: "Solve your first problem.", earned: "2026-12-07T10:00:00" }, { key: "streak_7", name: "A full week", what: "Keep a 7-day streak.", earned: null }], sheets: [],
    heat: Array.from({ length: 84 }, (_, i) => ({ day: `d${i}`, solved: i % 5 === 0 ? 1 : 0 })),
    stages: [{ key: "arrays", name: "Arrays & hashing", ideas: [{ name: "Prefix sums", state: "not_tried", score: null, due: null, is_due: false }], mastered: 0, total: 3, done: false, current: true, classics: [{ number: 303, title: "Range Sum Query - Immutable", level: "Easy", idea: "Prefix sums", status: "" }] },
      { key: "graphs", name: "Graphs", ideas: [], mastered: 0, total: 3, done: false, current: false, classics: [{ number: 200, title: "Number of Islands", level: "Medium", idea: "Connected components", status: "solved" }] }],
    today: null, recent: [], solved: 17, due_reviews: 2, ...over,
  });

  it("the DSA page's side column shows the streak at risk and gets today's problem", async () => {
    const api = new FakeApi();
    api.dsa.mockResolvedValue(status());
    api.dsaProblems.mockResolvedValue({ problems: [] });
    api.changeLearning.mockResolvedValue({ ok: true } as never);
    within_app(api, <PracticePage param={null} />);
    expect(await screen.findByText("4-day streak")).toBeInTheDocument();
    expect(screen.getByText(/Solve one today to keep it alive/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Get today's problem/ }));
    expect(api.changeLearning).toHaveBeenCalledWith({ action: "dsa_today" });
  });

  it("Roadmap & settings: settings, choosing a stage and practising a classic go to XENIO", async () => {
    const api = new FakeApi();
    api.dsa.mockResolvedValue(status());
    api.dsaProblems.mockResolvedValue({ problems: [] });
    api.changeLearning.mockResolvedValue({ ok: true } as never);
    within_app(api, <PracticePage param={null} />);
    await userEvent.click(await screen.findByRole("tab", { name: /Roadmap & settings/ }));
    expect(screen.getByText("Prefix sums")).toBeInTheDocument();  // the current stage is open
    await userEvent.selectOptions(screen.getByRole("combobox", { name: /Language/ }), "cpp");
    expect(api.changeLearning).toHaveBeenCalledWith({ action: "dsa_settings", language: "cpp" });
    await userEvent.click(screen.getByRole("button", { name: /Practice/ }));
    expect(api.changeLearning).toHaveBeenCalledWith({ action: "dsa_practice", number: 303 });
    await userEvent.click(screen.getByRole("button", { name: /^Graphs/ }));
    await userEvent.click(screen.getByRole("button", { name: /Work on this stage/ }));
    expect(api.changeLearning).toHaveBeenCalledWith({ action: "dsa_settings", stage: "graphs" });
  });

  it("the daily reminder has a real on/off switch: on uses the time shown, off clears it", async () => {
    const api = new FakeApi();
    api.dsa.mockResolvedValue(status({ settings: { ...status().settings, remind: "" } }));
    api.dsaProblems.mockResolvedValue({ problems: [] });
    api.changeLearning.mockResolvedValue({ ok: true } as never);
    within_app(api, <PracticePage param={null} />);
    await userEvent.click(await screen.findByRole("tab", { name: /Roadmap & settings/ }));
    const off = screen.getByRole("switch", { name: "Daily reminder: off" });
    expect(off).not.toBeChecked();
    expect(screen.getByLabelText("Remind me at")).toHaveValue("21:00");
    await userEvent.click(off);
    expect(api.changeLearning).toHaveBeenCalledWith({ action: "dsa_settings", remind: "21:00", start: true });
  });

  it("a reminder that is on turns off with the switch", async () => {
    const api = new FakeApi();
    api.dsa.mockResolvedValue(status());
    api.dsaProblems.mockResolvedValue({ problems: [] });
    api.changeLearning.mockResolvedValue({ ok: true } as never);
    within_app(api, <PracticePage param={null} />);
    await userEvent.click(await screen.findByRole("tab", { name: /Roadmap & settings/ }));
    await userEvent.click(screen.getByRole("switch", { name: "Daily reminder: on" }));
    expect(api.changeLearning).toHaveBeenCalledWith({ action: "dsa_settings", remind: "" });
  });

  it("shows level and achievements, and a sheet can be imported and worked through", async () => {
    const api = new FakeApi();
    api.dsa.mockResolvedValue(status({ sheets: [{ name: "Striver A2Z", solved: 1, total: 2, items: [
      { id: 1, section: "Arrays › Easy", title: "Largest Element", link: "", number: 0, problem: 4, status: "solved", level: "Basic" },
      { id: 2, section: "Arrays › Easy", title: "Second Largest Element", link: "", number: 0, problem: null, status: "", level: "Core" }] }] }));
    api.dsaProblems.mockResolvedValue({ problems: [] });
    api.changeLearning.mockResolvedValue({ ok: true } as never);
    within_app(api, <PracticePage param={null} />);
    expect(await screen.findByText("Lv 1")).toBeInTheDocument();
    const side = screen.getByRole("complementary", { name: "Your progress" });
    expect(within(side).getByRole("heading", { name: /Achievements/ }).parentElement).toHaveTextContent("1/2");
    await userEvent.click(screen.getByRole("tab", { name: /Striver A2Z/ }));
    expect(within(screen.getByRole("table")).getByText("Core")).toBeInTheDocument();  // the sheet's own difficulty
    expect(screen.getByRole("option", { name: "Basic" })).toBeInTheDocument();  // and it filters by it
    await userEvent.click(screen.getByRole("tab", { name: /Roadmap & settings/ }));
    await userEvent.click(screen.getByRole("button", { name: "Show the list" }));
    expect(screen.getAllByText("Arrays › Easy").length).toBeGreaterThan(0);
    await userEvent.click(screen.getAllByRole("button", { name: "Practice" }).at(-1)!);
    expect(api.changeLearning).toHaveBeenCalledWith({ action: "dsa_sheet_item", id: 2 });
    await userEvent.click(screen.getByRole("button", { name: /Import a sheet/ }));
    await userEvent.type(screen.getByRole("textbox", { name: "The problems" }), "Two Sum");
    await userEvent.click(screen.getByRole("button", { name: "Import" }));
    expect(api.changeLearning).toHaveBeenCalledWith({ action: "dsa_import", sheet: "My sheet", text: "Two Sum" });
  });
});
