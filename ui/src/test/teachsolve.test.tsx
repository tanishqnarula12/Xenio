import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { DsaLesson, DsaPath } from "../api/types";
import { AppController } from "../state/controller";
import { AppProvider } from "../state/context";
import { Store } from "../state/store";
import { TeachSolve } from "../teach/TeachSolve";
import { FakeApi } from "./fakes";

const step = (idea: string, over: object = {}) => ({
  stage_key: "arrays", stage: "Arrays & hashing", idea, lesson: { state: "none", reached: 0, steps: 0 }, learned: false, solved: 0, goal: 3, done: false,
  problems: [{ number: 1, title: "Two Sum", level: "Easy", problem: null, status: "" }], ...over,
});
const path = (over: object = {}): { path: DsaPath } => ({ path: { steps: [step("Counting with a hash map", over), step("Prefix sums", { locked: true })], current: 0, done: 0, total: 2, language: "cpp" } as DsaPath });
const lesson = (reached: number, right = false): DsaLesson => ({
  state: reached >= 2 ? "done" : "started", reached, stage_key: "arrays", idea: "Counting with a hash map", title: "Hash maps", hook: "Count in one pass.", total: 2,
  recap: reached >= 2 ? ["One pass, a map of counts."] : [],
  steps: [
    { title: "The slow way", teach: "Counting with two loops is O(n^2).", again: "", answered: right ? { right: true, tries: 1 } : null,
      check: { kind: "choice", question: "Two nested loops over n items cost?", options: ["O(n)", "O(n^2)"], ...(right ? { answer: 1, why: "Every pair." } : {}) } },
    ...(reached >= 1 ? [{ title: "A claim", teach: "A map lookup is O(1) on average.", again: "", answered: null,
      check: { kind: "choice" as const, tf: true, question: "A hash map lookup is O(n) on average.", options: ["True", "False"] } }] : []),
  ],
});

function within(api: FakeApi, focus: boolean[] = []) {
  const store = new Store();
  const started: unknown[] = [];
  render(<AppProvider store={store} app={new AppController(api, store)}>
    <TeachSolve start={async (_l, p) => { started.push(p); }} open={() => undefined} onFocus={(on) => focus.push(on)} /></AppProvider>);
  return started;
}

describe("Teach & Solve", () => {
  it("today's pattern is learned one small step at a time, and its problems open only after the core idea", async () => {
    const api = new FakeApi();
    api.changeLearning.mockImplementation(async (c: Record<string, unknown>) => {
      if (c.action === "dsa_path") return path() as never;
      if (c.action === "dsa_learn") return { lesson: lesson(0) } as never;
      if (c.action === "dsa_lesson_answer") return (c.answer === 0 ? { right: false, tries: 1, hint: "That is one loop.", lesson: lesson(0), result: null }
        : { right: true, tries: 2, why: "Every pair.", lesson: lesson(1, true), result: null }) as never;
      return {} as never;
    });
    const focus: boolean[] = [];
    within(api, focus);
    expect(await screen.findByText("Counting with a hash map", { selector: "h2" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Prefix sums/ })).toBeDisabled();  // the next pattern is locked: one step at a time
    expect(screen.getByText(/Opens once you've built the core idea/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Solve Two Sum/ })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Start learning it/ }));
    expect(await screen.findByText("Counting with two loops is O(n^2).")).toBeInTheDocument();
    expect(focus[focus.length - 1]).toBe(true);  // the lesson alone on the page: no header, tabs or progress cards
    expect(screen.queryByText("A map lookup is O(1) on average.")).not.toBeInTheDocument();  // the next idea waits
    expect(screen.queryByRole("button", { name: /O\(n\)$/ })).not.toBeInTheDocument();  // the lesson is read first, then the question
    await userEvent.click(screen.getByRole("button", { name: /Got it, check my understanding/ }));
    await userEvent.click(screen.getByRole("button", { name: /O\(n\)$/ }));
    expect(await screen.findByText("That is one loop.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /O\(n\^2\)/ }));
    expect(await screen.findByText("Every pair.")).toBeInTheDocument();
    expect(screen.queryByText("A map lookup is O(1) on average.")).not.toBeInTheDocument();  // nothing moves on by itself
    await userEvent.click(screen.getByRole("button", { name: /Continue/ }));
    expect(await screen.findByText("A map lookup is O(1) on average.")).toBeInTheDocument();
    expect(screen.queryByText("Counting with two loops is O(n^2).")).not.toBeInTheDocument();  // one step on screen at a time
    await userEvent.click(screen.getByRole("button", { name: /Got it, check my understanding/ }));
    expect(screen.getByText(/Your turn · true or false/)).toBeInTheDocument();
    expect(api.changeLearning).toHaveBeenCalledWith(expect.objectContaining({ action: "dsa_lesson_answer", stage: "arrays", idea: "Counting with a hash map", index: 0, answer: 1 }));
    await userEvent.keyboard("{Escape}");
    expect(await screen.findByRole("button", { name: /Continue the lesson|Start learning it/ })).toBeInTheDocument();  // Esc: back to the path
    expect(focus[focus.length - 1]).toBe(false);
  });

  it("a stage not reached yet is one locked line, so the path stays short", async () => {
    const api = new FakeApi();
    const later = { ...step("Pointers from both ends", { locked: true }), stage_key: "two_pointers", stage: "Two pointers" };
    api.changeLearning.mockImplementation(async (c: Record<string, unknown>) => (c.action === "dsa_path"
      ? { path: { ...path().path, steps: [...path().path.steps, later], total: 3 } } : {}) as never);
    within(api);
    expect(await screen.findByLabelText("2. Two pointers: locked")).toHaveTextContent("1 pattern");
    expect(screen.queryByRole("button", { name: /Pointers from both ends/ })).not.toBeInTheDocument();
  });

  it("once the idea is learned, the pattern's problems open, small ones first", async () => {
    const api = new FakeApi();
    api.changeLearning.mockImplementation(async (c: Record<string, unknown>) => (c.action === "dsa_path" ? path({ learned: true, lesson: { state: "done", reached: 2, steps: 2 } }) : {}) as never);
    const started = within(api);
    await userEvent.click(await screen.findByRole("button", { name: /Solve Two Sum/ }));
    await waitFor(() => expect(started).toEqual([{ action: "dsa_pattern_problem", stage: "arrays", idea: "Counting with a hash map" }]));
  });

  /** select an element's words, as the mouse would */
  const markWords = (el: Element) => {
    const range = document.createRange();
    range.selectNodeContents(el);
    const sel = window.getSelection()!;
    sel.removeAllRanges(); sel.addRange(range);
    document.dispatchEvent(new Event("pointerup", { bubbles: true }));
  };
  const talkingApi = (answer: () => Promise<unknown>) => {
    const api = new FakeApi();
    api.changeLearning.mockImplementation(async (c: Record<string, unknown>) => (c.action === "dsa_path" ? path() : c.action === "dsa_learn" ? { lesson: lesson(0) }
      : c.action === "dsa_lesson_ask" ? answer() : {}) as never);
    return api;
  };

  it("marked words are asked about in the panel, with the answer kept beside the lesson", async () => {
    const api = talkingApi(async () => ({ reply: "Each item meets every item.", left: 59, talk: [
      { step: 0, role: "you", quote: "Counting with two loops is O(n^2).", text: "why n squared?", at: "1" },
      { step: 0, role: "xenio", quote: "", text: "Each item meets every item.", at: "1" }] }));
    within(api);
    await userEvent.click(await screen.findByRole("button", { name: /Start learning it/ }));
    markWords(await screen.findByText("Counting with two loops is O(n^2)."));
    await userEvent.click(await screen.findByRole("button", { name: "Ask XENIO" }));
    const panel = screen.getByRole("complementary", { name: /Ask XENIO about this step/ });
    expect(panel).toHaveTextContent("Counting with two loops is O(n^2).");  // the words are held in the question box
    await userEvent.type(screen.getByLabelText("Your question"), "why n squared?{Enter}");
    expect(await screen.findByText("Each item meets every item.")).toBeInTheDocument();
    expect(api.changeLearning).toHaveBeenCalledWith(expect.objectContaining({ action: "dsa_lesson_ask", stage: "arrays", index: 0, text: "why n squared?",
      quote: "Counting with two loops is O(n^2).", language: "cpp" }));
    expect(screen.getByRole("button", { name: /Got it, check my understanding/ })).toBeInTheDocument();  // Enter in the panel did not move the lesson on
    await userEvent.keyboard("{Escape}");  // the panel closes, the lesson stays
    expect(screen.getByText("Counting with two loops is O(n^2).", { selector: ".tsf-teach *" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Ask" })).toHaveAttribute("aria-expanded", "false");
  });

  it("Explain this asks at once, and a failed answer can be tried again", async () => {
    let tries = 0;
    const api = talkingApi(async () => {
      if (++tries === 1) throw new Error("XENIO could not answer now: the models are busy. Try again in a moment");
      return { reply: "Plainly.", talk: [{ step: 0, role: "you", quote: "x", text: "Explain this part to me.", at: "2" }, { step: 0, role: "xenio", quote: "", text: "Plainly.", at: "2" }] };
    });
    within(api);
    await userEvent.click(await screen.findByRole("button", { name: /Start learning it/ }));
    markWords(await screen.findByText("Counting with two loops is O(n^2)."));
    await userEvent.click(await screen.findByRole("button", { name: "Explain this" }));
    expect(await screen.findByText(/the models are busy/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Try again/ }));
    expect(await screen.findByText("Plainly.")).toBeInTheDocument();
    expect(tries).toBe(2);
  });
});
