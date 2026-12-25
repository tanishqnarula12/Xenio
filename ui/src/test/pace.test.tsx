import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it } from "vitest";
import type { DsaPace } from "../api/types";
import { AppController } from "../state/controller";
import { AppProvider } from "../state/context";
import { Store } from "../state/store";
import { brackets, marked } from "../teach/brackets";
import { CodeUnder } from "../teach/code";
import { DayDetail } from "../teach/DayDetail";
import { doneBy, DsaPaceCard, Pace } from "../teach/Pace";
import { FakeApi } from "./fakes";

const PACE: DsaPace = {
  started: true, early: false, days_needed: 0, goal: 1, since: "2026-12-08", window: 18, score: 68, level: "Finding your rhythm", change: 4,
  parts: [{ key: "days", score: 83, text: "Goal met on 15 of 18 days" }, { key: "own", score: 42, text: "5 of 12 solves with no hint, fix or solution" }],
  weeks: [{ from: "2026-12-14", solved: 7, days: 6 }, { from: "2026-12-21", solved: 5, days: 4 }],
  weekday: ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((name, i) => ({ name, met: i ? 2 : 0, of: 2 })),
  hours: [{ name: "morning", sent: 3, passed: 2 }, { name: "afternoon", sent: 0, passed: 0 }, { name: "evening", sent: 3, passed: 3 }, { name: "night", sent: 17, passed: 15 }],
  patterns: [{ kind: "time", title: "You are a night coder", text: "17 of your 23 submissions come at night.", good: null }, { kind: "late", title: "Often in the last hour", text: "Start earlier.", good: false }],
  per_week: 3.5, xp_per_week: 35, xp_left: 70, next_level: 4, left: [{ name: "My sheet", left: 70 }], next: "Try longer alone.",
};

function mount(node: React.ReactNode, set: (api: FakeApi) => void) {
  const api = new FakeApi();
  set(api);
  const store = new Store();
  return render(<AppProvider store={store} app={new AppController(api, store)}>{node}</AppProvider>);
}

describe("Pace", () => {
  it("shows the level of discipline, what it is made of, the patterns and where it leads", async () => {
    mount(<Pace />, (api) => api.dsaPace.mockResolvedValue(PACE));
    expect(await screen.findByRole("img", { name: "Discipline 68 out of 100: Finding your rhythm" })).toBeInTheDocument();
    expect(screen.getByText(/Up 4 on a week ago/)).toBeInTheDocument();
    expect(screen.getByText("Goal met on 15 of 18 days")).toBeInTheDocument();
    expect(screen.getByText("You are a night coder")).toBeInTheDocument();
    expect(screen.getByLabelText("To work on")).toBeInTheDocument();
    fireEvent.mouseEnter(screen.getByLabelText("Night: 17 sent, 15 passed"));
    expect(screen.getByText("Night: 17 sent, 15 passed")).toBeInTheDocument();
    const ahead = within(screen.getByRole("region", { name: "Where it takes you" }));
    const before = ahead.getAllByRole("listitem").map((x) => x.textContent);
    fireEvent.click(ahead.getByRole("button", { name: "2 a day" }));
    expect(ahead.getByText(/14 new problems a week/)).toBeInTheDocument();
    expect(ahead.getAllByRole("listitem").map((x) => x.textContent)).not.toEqual(before);
  });

  it("is honest in the first days, and before the first", async () => {
    const { unmount } = mount(<Pace />, (api) => api.dsaPace.mockResolvedValue({ ...PACE, score: null, level: "", early: true, days_needed: 2, next: "", patterns: [], change: null }));
    expect(await screen.findByText("Too early for a score")).toBeInTheDocument();
    expect(screen.getByText(/2 more days/)).toBeInTheDocument();
    unmount();
    mount(<Pace />, (api) => api.dsaPace.mockResolvedValue({ started: false, goal: 1 } as DsaPace));
    expect(await screen.findByText("Your pace starts with your first solve")).toBeInTheDocument();
  });

  it("says when what is left is done", () => {
    const now = new Date("2026-12-25T12:00:00");
    expect(doneBy(14, 7, now)).toMatch(/January/);
    expect(doneBy(14, 7, now)).toMatch(/8/);
    expect(doneBy(452, 7, now)).toMatch(/2028/);
    expect(doneBy(452, 0.5, now)).toBe("in about 17 years");
    expect(doneBy(5, 0, now)).toBe("not at this pace");
  });

  it("comes as a card in the chat", async () => {
    mount(<DsaPaceCard />, (api) => api.dsaPace.mockResolvedValue(PACE));
    expect(await screen.findByRole("link", { name: /Open Pace/ })).toHaveAttribute("href", expect.stringContaining("practice/pace"));
  });

  it("a day saved by a lifeline says so", async () => {
    mount(<DayDetail day="2026-12-21" onClose={() => {}} />, (api) => api.dsaDay.mockResolvedValue({
      day: "2026-12-21", lifeline: "2026-12-22", empty: true, xp: 0, minutes: 0, submissions: 0, accepted: 0, solved: [], worked: [], lessons: [], drills: [], interviews: [], contests: [], tests: [], awards: [] }));
    expect(await screen.findByText(/Covered by a lifeline, used on/)).toBeInTheDocument();
    expect(screen.getByText("Nothing solved. A lifeline kept your streak.")).toBeInTheDocument();
  });
});

const CPP = `class Solution {
  public:
    int totalDigits(int n) {
        // a } here is only text
        char c = '{';

    }
};`;

function Editor({ start, language = "cpp" }: { start: string; language?: string }) {
  const [code, setCode] = useState(start);
  return <div><CodeUnder code={code} language={language} /><textarea aria-label="Your code" value={code} onChange={(e) => setCode(e.target.value)} /></div>;
}

describe("which bracket belongs to which", () => {
  it("pairs them past strings and comments", () => {
    const { partner, alone } = brackets(CPP, "cpp");
    expect(partner.get(CPP.indexOf("n) {") + 3)).toBe(CPP.lastIndexOf("    }") + 4);
    expect(partner.get(CPP.indexOf("{"))).toBe(CPP.lastIndexOf("}"));
    expect(alone.size).toBe(0);
    expect([...brackets("d = {'a': [1, 2]}  # )", "python").alone]).toEqual([]);
    expect([...brackets('"""a ( b"""\nf(x)', "python").partner.keys()].length).toBe(2);
    expect([...brackets("x = 7 // 2 + (1)", "python").partner.keys()].length).toBe(2);
  });

  it("marks one that has no partner", () => {
    const code = "f(a[1)";
    expect([...brackets(code, "cpp").alone]).toEqual([3]);
    expect(marked(code, brackets(code, "cpp"), 4).marks.get(3)).toBe("bad");
    expect([...brackets("}", "c").alone]).toEqual([0]);
  });

  it("boxes the pair at the caret, softly the one around it, and draws the line between", () => {
    const found = brackets(CPP, "cpp"), open = CPP.indexOf("n) {") + 3;
    const at = marked(CPP, found, open + 1);
    expect([...at.marks]).toEqual([[open, "on"], [CPP.lastIndexOf("    }") + 4, "on"]]);
    expect(at.guide).toEqual({ column: 4, from: 3, lines: 3 });
    expect(marked(CPP, found, CPP.indexOf("char")).marks.get(open)).toBe("in");
    expect(marked(CPP, found, 0).marks.size).toBe(0);
    expect(marked(CPP, found, -1).marks.size).toBe(0);
  });

  it("follows the caret in the editor and goes when you leave it, and the code stays the same text", async () => {
    const { container } = render(<Editor start={CPP} />);
    const box = screen.getByLabelText<HTMLTextAreaElement>("Your code");
    expect(container.querySelector(".tok-match")).toBeNull();
    box.focus();
    box.setSelectionRange(CPP.lastIndexOf("    }") + 5, CPP.lastIndexOf("    }") + 5);
    fireEvent.keyUp(box);
    await waitFor(() => expect(container.querySelectorAll(".tok-match--on")).toHaveLength(2));
    expect(container.querySelector(".tok-guide")).not.toBeNull();
    expect(container.querySelector("code")!.textContent).toBe(`${CPP}\n`);
    box.blur();
    await waitFor(() => expect(container.querySelector(".tok-match")).toBeNull());
  });
});
