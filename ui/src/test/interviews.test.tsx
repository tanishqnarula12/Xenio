import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { Interviews } from "../mail/Prep";
import { MailDesk } from "../mail/MailDesk";
import type { Interview, MailAct, MailState, Prep, PrepRound } from "../mail/types";
import { mailState } from "./fakes";

const START = Date.now() / 1000 + 4 * 86400;
const short = (p: Partial<Interview> = {}): Interview => ({ id: "D1", who: "Acme Robotics", role: "Backend intern", what: "Interview", start: START, title: "Interview with Acme Robotics", when: "Monday at 11 AM", days: 4, over: false, can_practise: true, waits: "", ready: true, score: 0, changed: 1, ...p });
const ROUND: PrepRound = { at: START - 86400, score: 6, shape: "whole", parts: [{ part: "you", name: "Introduction", score: 8 }, { part: "design", name: "Design", score: 3 }], good: ["A clear start"], better: ["Give one number"], say: "You were honest and clear.",
  answers: [{ q: "Tell me about yourself.", a: "I am Sam", score: 8, tip: "Name the result.", part: "you" }, { q: "Design a queue.", a: "", score: 1, tip: "Begin with what it must do.", part: "design", stronger: "I would ask [how many orders] first." }] };
const whole = (p: Partial<Prep> = {}): Prep => ({ ...short(), minutes: 45, person: "Priya", place: "https://meet.example/x", prospect: "", felt: "", rounds: [], plan: [{ day: "Today", do: "Read this page." }],
  sheet: { company: "Acme builds arms for small workshops.", know: ["They are 40 people."], you: [{ point: "You built a queue", why: "they move orders" }], questions: [{ q: "What is an index?", kind: "basics", hint: "A sorted list." }, { q: "Why us?", kind: "company", hint: "" }], ask: ["How do you review code?"], topics: [], dsa: [], site: "acme.example", at: 1 }, ...p });
const at = (rows: Interview[], one: Prep, patch: Partial<MailState> = {}) => {
  const spy = vi.fn<MailAct>(async () => ({ ...mailState({ on: true }), prep: one }));
  render(<Interviews mail={mailState({ on: true, preps: rows, ...patch })} act={spy} />);
  return spy;
};

describe("your interviews", () => {
  it("shows what they may ask by part, and a hint only when you open it", async () => {
    const spy = at([short()], whole());
    expect(await screen.findByRole("heading", { name: "Acme Robotics" })).toBeInTheDocument();
    expect(spy).toHaveBeenCalledWith("prep", { id: "D1" });
    expect(screen.getByRole("heading", { name: "The basics" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Design" })).toBeNull();
    const q = screen.getByRole("button", { name: "What is an index?" });
    expect(screen.getByText("A sorted list.")).not.toBeVisible();
    fireEvent.click(q);
    expect(q).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText("A sorted list.")).toBeVisible();
    expect(screen.getByRole("link", { name: "acme.example" })).toHaveAttribute("href", "https://acme.example");
  });

  it("calls you for the round that you choose", async () => {
    const spy = at([short()], whole());
    fireEvent.click(await screen.findByRole("radio", { name: /HR/ }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Coach me after each answer" }));
    fireEvent.click(screen.getByRole("button", { name: "Call me now" }));
    await waitFor(() => expect(spy).toHaveBeenCalledWith("prep_call", { id: "D1", shape: "hr", coach: true }));
    expect(await screen.findByRole("button", { name: "Your phone rings now" })).toBeDisabled();
  });

  it("says why it cannot call", async () => {
    const spy = vi.fn<MailAct>(async (op) => { if (op === "prep_call") throw new Error("XENIO can call you once its app is on your phone"); return { ...mailState({ on: true }), prep: whole() }; });
    render(<Interviews mail={mailState({ on: true, preps: [short()] })} act={spy} />);
    fireEvent.click(await screen.findByRole("button", { name: "Call me now" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("once its app is on your phone");
  });

  it("tells how it went, part by part and answer by answer", async () => {
    at([short({ score: 6 })], whole({ rounds: [{ ...ROUND, at: ROUND.at - 90000, score: 4, say: "The first one." }, ROUND] }));
    expect(await screen.findByText("You were honest and clear.")).toBeInTheDocument();
    const bars = screen.getByRole("list", { name: "Each part, of 10" });
    expect(within(bars).getByText("Design").closest("li")).toHaveTextContent("3");
    fireEvent.click(screen.getByRole("button", { name: /Design a queue\./ }));
    expect(screen.getByText("Nothing: you left it out.")).toBeVisible();
    expect(screen.getByText("I would ask [how many orders] first.")).toBeVisible();
    fireEvent.click(within(screen.getByRole("group", { name: "Your practice interviews" })).getAllByRole("button")[0]!);
    expect(screen.getByText("The first one.")).toBeInTheDocument();
  });

  it("lists several, and asks how the last one went", async () => {
    const spy = at([short(), short({ id: "D2", who: "Bolt Labs", over: true })], whole({ id: "D2", who: "Bolt Labs", over: true, plan: [], can_practise: false }));
    expect(screen.getByText("1 interview ahead of you.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Bolt Labs/ }));
    fireEvent.change(await screen.findByLabelText(/How did it go/), { target: { value: "Well" } });
    fireEvent.click(screen.getByRole("button", { name: "Keep it" }));
    await waitFor(() => expect(spy).toHaveBeenCalledWith("prep_felt", { id: "D2", text: "Well" }));
    expect(screen.queryByRole("button", { name: "Call me now" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "All interviews" }));
    expect(screen.getByRole("button", { name: /Acme Robotics/ })).toBeInTheDocument();
  });

  it("takes one that you add yourself, and is a tab of Mail on the Mac", async () => {
    const spy = vi.fn<MailAct>(async () => ({ ...mailState({ on: true }), prep: whole() }));
    render(<MailDesk mail={mailState({ on: true, preps: [] })} act={spy} />);
    fireEvent.click(screen.getByRole("tab", { name: "Interviews" }));
    expect(screen.getByRole("heading", { name: "No interview yet" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Add an interview" }));
    fireEvent.change(screen.getByLabelText("With which company?"), { target: { value: "Kite" } });
    fireEvent.change(screen.getByLabelText("When?"), { target: { value: "2026-12-29T15:00" } });
    fireEvent.click(screen.getByRole("button", { name: "Prepare me" }));
    await waitFor(() => expect(spy).toHaveBeenCalledWith("prep_add", { who: "Kite", role: "", start: "2026-12-29T15:00", place: "" }));
  });
});
