import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";
import type { DsaProfile } from "../api/types";
import { AppController } from "../state/controller";
import { AppProvider } from "../state/context";
import { Store } from "../state/store";
import { LevelUpCelebration, SEEN_KEY, useXpChange, XpGain } from "../teach/LevelUp";
import { FakeApi } from "./fakes";

/** 2026-12-14: "I didn't even know I levelled up": XP gained floats up, a new level is celebrated once */
type Xp = DsaProfile["xp"];
const xp = (points: number, level: number, title: string): Xp => ({ points, level, title, floor: [0, 50, 150][level - 1] ?? 0, next: [50, 150, 300][level - 1] ?? null,
  solved: { Easy: 0, Medium: 0, Hard: 0 } } as Xp);

function Harness({ value }: { value: Xp }) {
  const change = useXpChange(value);
  return <div className="me-chip"><XpGain amount={change.gained} tick={change.tick} />{change.level && <LevelUpCelebration xp={change.level} onClose={change.clearLevel} />}</div>;
}
function mount(value: Xp) {
  const store = new Store();
  const app = new AppController(new FakeApi(), store);
  const ui = (v: Xp) => <AppProvider store={store} app={app}><Harness value={v} /></AppProvider>;
  const r = render(ui(value));
  return { rerender: (v: Xp) => r.rerender(ui(v)) };
}

describe("level ups", () => {
  beforeEach(() => localStorage.clear());

  it("notes the level quietly the first time, then shows XP gained and celebrates a new level once", async () => {
    const r = mount(xp(92, 2, "Apprentice"));
    expect(screen.queryByRole("dialog")).toBeNull();  // nothing to celebrate before anything changed
    expect(JSON.parse(localStorage.getItem(SEEN_KEY)!)).toEqual({ level: 2, points: 92 });
    act(() => r.rerender(xp(98, 2, "Apprentice")));
    expect(screen.getByText("+6 XP")).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).toBeNull();
    act(() => r.rerender(xp(158, 3, "Problem solver")));
    expect(screen.getByText("+60 XP")).toBeInTheDocument();
    expect(screen.getByRole("dialog", { name: "Level 3 · Problem solver" })).toBeInTheDocument();
    expect(screen.getByText("158 XP · 142 to level 4")).toBeInTheDocument();
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("closes with Keep going and does not come back for the same level", async () => {
    localStorage.setItem(SEEN_KEY, JSON.stringify({ level: 2, points: 140 }));
    const r = mount(xp(152, 3, "Problem solver"));
    // jsdom runs no animation frames, so the card is still at its entry state (visibility: hidden): found by its text
    await userEvent.click(screen.getByText("Keep going"), { pointerEventsCheck: 0 });
    expect(screen.queryByRole("dialog")).toBeNull();
    act(() => r.rerender(xp(152, 3, "Problem solver")));
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});
