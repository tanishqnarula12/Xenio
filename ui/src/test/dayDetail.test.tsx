import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { DsaDay } from "../api/types";
import { AppController } from "../state/controller";
import { AppProvider } from "../state/context";
import { Store } from "../state/store";
import { DayDetail } from "../teach/DayDetail";
import { FakeApi } from "./fakes";

/** 2026-12-14: "if I click on a particular day it must show which lesson and whatever progress is completed on that day" */
const DAY: DsaDay = {
  day: "2026-12-11", empty: false, xp: 22, minutes: 41, submissions: 4, accepted: 1,
  solved: [{ id: 7, title: "Two Sum", level: "Easy", concept: "Counting with a hash map", points: 12, seen: false, fixes: 0, mode: "", at: "2026-12-11T20:00:00" }],
  worked: [{ id: 9, title: "Subarray Sum Equals K", level: "Medium", concept: "Prefix sums", status: "open", submissions: 3 }],
  lessons: [{ stage: "arrays", idea: "Prefix sums", steps_done: 4, steps: 8, reached: 8, state: "done", finished: true, opened: true, xp: 10 },
            { stage: "arrays", idea: "Sliding window", steps_done: 2, steps: 6, reached: 2, state: "started", finished: false, opened: true, xp: 0 }],
  drills: [{ id: 1, score: 9, correct: 7, total: 10 }], interviews: [], contests: [], tests: [], awards: ["First solve"],
};

function mount(day: DsaDay | Error) {
  const api = new FakeApi();
  api.dsaDay.mockImplementation(async () => { if (day instanceof Error) throw day; return day; });
  const store = new Store();
  render(<AppProvider store={store} app={new AppController(api, store)}><DayDetail day="2026-12-11" onClose={() => {}} /></AppProvider>);
  return api;
}

describe("a day on the heat map", () => {
  it("shows the day's solves, lessons with their progress, attempts, drills and badges", async () => {
    const api = mount(DAY);
    expect(await screen.findByText("Two Sum")).toHaveAttribute("href", expect.stringContaining("7"));
    expect(api.dsaDay).toHaveBeenCalledWith("2026-12-11", expect.anything());
    expect(screen.getByText(/1 solved · 41 min · 4 submissions · \+22 XP/)).toBeInTheDocument();
    expect(screen.getByText("Prefix sums", { selector: "strong" })).toBeInTheDocument();
    expect(screen.getByText("Finished · 4 steps this day")).toBeInTheDocument();
    expect(screen.getByText("2 steps done · 2 of 6")).toBeInTheDocument();
    expect(screen.getByText("Subarray Sum Equals K")).toBeInTheDocument();
    expect(screen.getByText("3 submissions · not solved yet")).toBeInTheDocument();
    expect(screen.getByText("7 of 10 right")).toBeInTheDocument();
    expect(screen.getByText("First solve")).toBeInTheDocument();
  });

  it("shows an old problem solved again as done, not as unfinished", async () => {
    mount({ ...DAY, solved: [], xp: 0, minutes: 32, submissions: 2, again: [{ id: 2, title: "Valid Anagram", level: "Easy", concept: "Counting" }] });
    expect(await screen.findByText("1 solved again · 32 min · 2 submissions")).toBeInTheDocument();
    expect(screen.getByText("Solved again")).toBeInTheDocument();
    expect(screen.getByText("Counting · counts for your streak")).toBeInTheDocument();
  });

  it("says so when nothing was done", async () => {
    mount({ ...DAY, empty: true, solved: [], worked: [], lessons: [], drills: [], awards: [], minutes: 0, xp: 0, submissions: 0 });
    expect(await screen.findByText("Nothing recorded on this day.")).toBeInTheDocument();
  });
});
