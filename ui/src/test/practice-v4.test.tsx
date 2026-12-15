import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { AppController } from "../state/controller";
import { AppProvider } from "../state/context";
import { Store } from "../state/store";
import { ReplayPage } from "../teach/Replay";
import { SpeedDrillPage } from "../teach/SpeedDrill";
import { FakeApi } from "./fakes";

/** 2026-12-12: the speed drill (only studied patterns, current + earlier) and the interview replay */
function mount(api: FakeApi, node: React.ReactNode) {
  const store = new Store();
  const app = new AppController(api, store);
  return render(<AppProvider store={store} app={app}>{node}</AppProvider>);
}

const result = (over = {}) => ({
  pattern: "", time_answer: "O(n)", pattern_ok: true, time_ok: true, seconds: 12, points: 2, said: "", timed_out: false, asked_pattern: false,
  idea: "Counting with a hash map", stage: "Arrays & hashing", time: "O(n)", space: "O(n)", key_idea: "Count each value once.", title: "Two Sum", ...over,
});
const card = (i: number, topic: string, patterns: string[] = []) => ({
  i, statement: `Card ${i} problem text`, constraints: "1 <= n <= 10^5", level: "Easy", patterns, times: ["O(n)", "O(n log n)", "O(n^2)"], topic,
});
const drill = (cards: ReturnType<typeof card>[], over = {}) => ({
  id: 3, seconds: 60, fast: 20, cards, finished: false, score: 0, correct: 0, total: cards.length,
  topics: { current: ["Counting with a hash map"], earlier: [] }, summary: null, ...over,
});

describe("the speed drill", () => {
  it("shows only the studied topics, and with one pattern studied asks the Big-O without a pattern question", async () => {
    const api = new FakeApi();
    const first = card(0, "current");
    let live = drill([first, card(1, "current")]);
    api.changeLearning.mockImplementation(async (c: Record<string, unknown>) => {
      if (c.op === "history") return { drills: [], best: null, patterns: [], cards: 10, seconds: 60, studied: { current: ["Counting with a hash map"], earlier: [] } } as never;
      if (c.op === "start") return live as never;
      if (c.op === "answer") { live = { ...live, cards: [{ ...first, result: result() } as typeof first, live.cards[1]!] }; return { drill: live } as never; }
      return {} as never;
    });
    mount(api, <SpeedDrillPage />);
    const topics = await screen.findByLabelText("What this drill covers");
    expect(within(topics).getByText("Counting with a hash map")).toBeInTheDocument();
    expect(within(topics).queryByText("Earlier")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: /Start/ }));
    expect(await screen.findByText("Card 0 problem text")).toBeInTheDocument();
    expect(screen.queryByText("Which pattern solves it?")).toBeNull();
    expect(screen.getByText(/no pattern question yet/)).toBeInTheDocument();
    const lock = screen.getByRole("button", { name: /Lock in/ });
    expect(lock).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: "O(n)" }));
    await userEvent.click(lock);
    await waitFor(() => expect(api.changeLearning).toHaveBeenCalledWith(expect.objectContaining({ action: "dsa_speed", op: "answer", id: 3, index: 0, time: "O(n)", pattern: "" })));
    const reveal = await screen.findByRole("status");
    expect(within(reveal).getByText(/Big-O/)).toBeInTheDocument();
    expect(within(reveal).queryByText("Pattern", { selector: "span" })).toBeNull();
    expect(screen.getByText("Count each value once.")).toBeInTheDocument();
  });

  it("marks each card current or earlier, and asks the pattern among studied ones once two are studied", async () => {
    const api = new FakeApi();
    const choices = ["Counting with a hash map", "Prefix sums", "Brute force: check every possibility"];
    api.changeLearning.mockImplementation(async (c: Record<string, unknown>) => {
      if (c.op === "history") return { drills: [], best: null, patterns: [], cards: 10, seconds: 60, studied: { current: ["Prefix sums"], earlier: ["Counting with a hash map"] } } as never;
      if (c.op === "start") return drill([card(0, "earlier", choices), card(1, "current", choices)], { topics: { current: ["Prefix sums"], earlier: ["Counting with a hash map"] } }) as never;
      return {} as never;
    });
    mount(api, <SpeedDrillPage />);
    const topics = await screen.findByLabelText("What this drill covers");
    expect(within(topics).getByText("Earlier")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Start/ }));
    expect(await screen.findByText("Earlier topic")).toBeInTheDocument();
    const group = screen.getByRole("group", { name: "Which pattern solves it?" });
    expect(within(group).getAllByRole("button").map((b) => b.textContent)).toEqual(choices);
    await userEvent.click(screen.getByRole("button", { name: "O(n)" }));
    expect(screen.getByRole("button", { name: /Lock in/ })).toBeDisabled();  // the pattern is still to pick
    await userEvent.click(within(group).getByRole("button", { name: "Prefix sums" }));
    expect(screen.getByRole("button", { name: /Lock in/ })).toBeEnabled();
  });

  it("refuses to start before anything is studied", async () => {
    const api = new FakeApi();
    api.changeLearning.mockResolvedValue({ drills: [], best: null, patterns: [], cards: 10, seconds: 60, studied: { current: [], earlier: [] } } as never);
    mount(api, <SpeedDrillPage />);
    expect(await screen.findByText(/Study a pattern first/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Start/ })).toBeDisabled();
  });
});

describe("the interview replay", () => {
  const data = {
    id: 5, problem_id: 7, title: "Car Fleet", level: "Hard", style: "Bar raiser", started: "2026-12-12T10:00:00", length: 600, limit: 2700, language: "python",
    events: [
      { t: 0, kind: "interviewer", text: "Walk me through it." },
      { t: 30, kind: "you", text: "I'd sort by position." },
      { t: 40, kind: "code", snap: 0, lines: 1 },
      { t: 400, kind: "interviewer", text: "Think about the time each car needs.", hint: true },
      { t: 500, kind: "code", snap: 1, lines: 2 },
      { t: 560, kind: "submit", verdict: "accepted", passed: 5, total: 5 },
    ],
    snaps: ["cars = sorted(cars)", "cars = sorted(cars)\nfleets = 0"],
    quiet: [{ from: 60, to: 380, seconds: 320, said_before: "I'd sort by position.", asked: "Walk me through it.", snap: 0, advise: true,
      say: "I'm sorting by position; now I'm checking if a car behind catches the one ahead.", why: "Saying the check out loud lets the interviewer help." }],
    quiet_after: 72, score: { hire: "Lean hire" }, talked: 1, advice_ready: true,
  };

  it("loads the round, shows the code at the moment scrubbed to, and the advice for a quiet moment", async () => {
    const api = new FakeApi();
    api.changeLearning.mockResolvedValue({ replay: data } as never);
    mount(api, <ReplayPage problemId={7} mockId={5} />);
    expect(await screen.findByRole("heading", { name: "Interview replay" })).toBeInTheDocument();
    expect(api.changeLearning).toHaveBeenCalledWith({ action: "dsa_interviewer", id: 7, op: "replay", text: "5" });
    expect(screen.getByText(/1 quiet moment/)).toBeInTheDocument();
    const moments = screen.getByRole("region", { name: "Quiet moments" });
    expect(within(moments).getByText(/now I'm checking if a car behind/)).toBeInTheDocument();
    // at 0:00 only the first words, no code
    expect(screen.getByLabelText("Your code at this moment")).toHaveTextContent("No code yet.");
    await userEvent.click(within(moments).getByRole("button", { name: "1:00–6:20" }));
    expect(screen.getByLabelText("Your code at this moment")).toHaveTextContent("cars = sorted(cars)");
    expect(screen.getByLabelText("Your code at this moment")).not.toHaveTextContent("fleets");
    expect(screen.getByText(/You went quiet here for 5:20/)).toBeInTheDocument();
    const talk = screen.getByLabelText("What was said, up to this moment");
    expect(within(talk).getByText(/sort by position/)).toBeInTheDocument();
    expect(within(talk).queryByText(/time each car needs/)).toBeNull();
  });

  it("says so when the round had no long silences", async () => {
    const api = new FakeApi();
    api.changeLearning.mockResolvedValue({ replay: { ...data, quiet: [] } } as never);
    mount(api, <ReplayPage problemId={7} mockId={null} />);
    expect(await screen.findByText(/no long silences/)).toBeInTheDocument();
    expect(api.changeLearning).toHaveBeenCalledWith({ action: "dsa_interviewer", id: 7, op: "replay", text: "" });
    expect(screen.getByText(/you kept talking or typing the whole round/)).toBeInTheDocument();
  });
});

describe("the DSA report in the chat (2026-12-13)", () => {
  const period = (over = {}) => ({
    solved: 4, by_level: { Easy: 3, Medium: 1, Hard: 0 }, xp: 40, minutes: 42, submissions: 9, verdicts: { accepted: 7, wrong: 2, time: 0, error: 0 },
    acceptance: 78, first_try: 3, hinted: 0, explained: 1, interviews: 0, revealed: 0, active_days: 4, avg_minutes: {}, ...over,
  });
  const report = {
    period: "week", from: "2026-12-07", to: "2026-12-13", now: period(), before: period({ solved: 0 }), daily: [],
    strong: [{ name: "Prefix sums", solved: 2, fails: 0, revealed: 0, hinted: 0, score: 4 }],
    weak: [{ name: "Counting with a hash map", solved: 1, fails: 3, revealed: 0, hinted: 0, score: -1 }],
    mistakes: [], advice: [], streak: { current: 3, best: 3, today: 0, goal: 1, done_today: false, at_risk: true }, test: null,
  };

  it("shows the headline numbers and opens the full report", async () => {
    const { DsaReportCard } = await import("../teach/DsaReports");
    const api = new FakeApi();
    api.dsaReport.mockResolvedValue(report as never);
    mount(api, <DsaReportCard period="week" />);
    const card = await screen.findByRole("region", { name: "Your DSA report, this week" });
    expect(within(card).getByText("+4 vs last week")).toBeInTheDocument();
    expect(within(card).getByText("78%")).toBeInTheDocument();
    expect(within(card).getByText("needs a solve today")).toBeInTheDocument();
    expect(within(card).getByText(/Revise: Counting with a hash map/)).toBeInTheDocument();
    expect(within(card).getByRole("link", { name: /Open the full report/ })).toHaveAttribute("href", "#/practice/reports");
  });
});
