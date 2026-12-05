import { act, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { MeetingCapture } from "../api/types";
import { assistant, FakeApi, renderApp } from "./fakes";

const capture = (patch: Partial<MeetingCapture> = {}): MeetingCapture => ({
  session: "m1", state: "capturing", app: "Google Chrome", error: "", seconds: 754, started: 1,
  sources: { meeting: { chunks: 50, seconds: 5, level: 0.6, gaps: 2, dropped: 0, fresh: true },
             mic: { chunks: 40, seconds: 4, level: 0.2, gaps: 0, dropped: 0, fresh: true } }, ...patch,
});

describe("Meetings", () => {
  it("starts only on your word, after you have told the participants", async () => {
    const api = new FakeApi();
    await renderApp(api, "meetings");
    const start = await screen.findByRole("button", { name: /Start capturing/ });
    expect(start).toBeDisabled();  // not until you say you told them
    await userEvent.click(screen.getByLabelText(/told the people in the meeting/));
    await userEvent.click(start);
    expect(api.meetingCapture).toHaveBeenCalledWith("start", { mic: true });
  });

  it("shows what is really being captured, and pause and stop", async () => {
    const api = new FakeApi();
    await renderApp(api, "meetings");
    act(() => api.emit("assistant.state", { ...assistant(), meeting: capture() }));
    expect((await screen.findAllByText("Capturing")).length).toBeGreaterThan(0);  // in the live bar and the overview
    expect(screen.getAllByText("12:34").length).toBeGreaterThan(0);  // its time, from the backend
    expect(screen.getByText(/from Google Chrome/)).toBeInTheDocument();
    expect(screen.getByRole("meter", { name: "Others level" })).toHaveAttribute("aria-valuenow", "60");
    expect(screen.getByText(/2 chunks missing/)).toBeInTheDocument();  // gaps are said, never hidden
    await userEvent.click(screen.getByRole("button", { name: /Pause/ }));
    expect(api.meetingCapture).toHaveBeenCalledWith("pause", {});
    act(() => api.emit("assistant.state", { ...assistant(), meeting: capture({ state: "paused" }) }));
    expect((await screen.findAllByText(/Paused: nothing is being taken/)).length).toBeGreaterThan(0);
    await userEvent.click(screen.getByRole("button", { name: /Stop/ }));
    expect(api.meetingCapture).toHaveBeenCalledWith("stop", {});
  });

  it("shows the words as they are said: a partial line becomes its final, a taken-back one goes", async () => {
    const api = new FakeApi();
    await renderApp(api, "meetings");
    act(() => api.emit("assistant.state", { ...assistant(), meeting: capture() }));
    const line = (id: string, text: string, final: boolean, source = "meeting") => act(() => api.emit(`meeting.transcript.segment.${final ? "final" : "partial"}`,
      { meeting: "m1", id, seq: 1, source, speaker: source === "mic" ? "You" : "Others", start_ms: 65000, end_ms: 68000, text, final }));
    line("s1", "we should launch", false);
    expect(await screen.findByText("we should launch")).toBeInTheDocument();
    line("s1", "we should launch the dashboard next month", true);
    expect(await screen.findByText("we should launch the dashboard next month")).toBeInTheDocument();
    expect(screen.queryByText("we should launch")).toBeNull();  // the same line, corrected: never twice
    line("s1", "we should", false);  // a late partial never undoes a final
    expect(screen.getByText("we should launch the dashboard next month")).toBeInTheDocument();
    line("s2", "sounds good to me", true, "mic");
    expect(await within(screen.getByRole("log", { name: "Live transcript" })).findByText("You")).toBeInTheDocument();
    expect(screen.getAllByText("1:05").length).toBeGreaterThan(0);  // when it was said, into the meeting
    act(() => api.emit("meeting.transcript.segment.retracted", { meeting: "m1", id: "s2" }));
    expect(screen.queryByText("sounds good to me")).toBeNull();
  });

  it("keeps what the meeting is about, each point with the words it came from", async () => {
    const api = new FakeApi();
    await renderApp(api, "meetings");
    act(() => api.emit("assistant.state", { ...assistant(), meeting: capture() }));
    const said = (id: string, text: string, ms: number) => act(() => api.emit("meeting.transcript.segment.final",
      { meeting: "m1", id, seq: 1, source: "meeting", speaker: "Others", start_ms: ms, end_ms: ms + 3000, text, final: true }));
    said("s1", "Let's ship it mid December, agreed", 10000);
    said("s2", "Priya will own the checklist by Friday", 20000);
    // as the meeting bus sends them: each item inside an event named for what happened, with its sequence number
    let seq = 10;
    const item = (i: Record<string, unknown>) => act(() => api.emit(`meeting.${i.kind}.updated`, { meeting: "m1", seq: seq++, item: { version: 1, ...i } }));
    item({ id: "topic-1", kind: "topic", status: "current", title: "Dashboard launch", evidence: ["s1"] });
    item({ id: "decision-1", kind: "decision", status: "confirmed", text: "Ship in mid December", evidence: ["s1"] });
    item({ id: "action-1", kind: "action", status: "detected", task: "Own the release checklist", owner: "Priya", deadline: "Friday", evidence: ["s2"] });
    item({ id: "action-2", kind: "action", status: "detected", task: "Check UPI autopay", owner: null, deadline: null, evidence: ["s2"] });
    item({ id: "question-1", kind: "question", status: "open", text: "Who handles pricing?", evidence: ["s2"] });
    expect((await screen.findAllByText("Dashboard launch")).length).toBeGreaterThan(0);
    expect(screen.getByText("Decided")).toBeInTheDocument();
    expect(screen.getByText(/Priya · Friday/)).toBeInTheDocument();
    expect(screen.getByText(/unassigned · no date said/)).toBeInTheDocument();  // never an invented owner or date
    expect(screen.getByText("Open")).toBeInTheDocument();
    const from = screen.getAllByRole("button", { name: /From 0:10, Others/ });
    expect(from.length).toBeGreaterThan(0);  // every point leads back to what was said
    item({ id: "decision-1", kind: "decision", status: "confirmed", text: "Ship in mid December", evidence: ["s1"], version: 0 });  // an older copy
    expect(screen.getByText("Ship in mid December")).toBeInTheDocument();
  });

  it("each meeting is a conversation you can reopen: what was said, with XENIO's work right after it", async () => {
    const api = new FakeApi();
    api.meetingList.mockResolvedValue({ live: "", meetings: [
      { id: "old1", title: "Meeting 22 Nov 17:21", source: "mac", app: "Safari", state: "ended", started: 1795269600, ended: 1795269690,
        lines: 2, decisions: 1, actions: 0, notes: 0, open_questions: 0, first_line: "let's ship mid December" }] });
    api.meetingTranscript.mockResolvedValue({ meeting: { id: "old1", title: "Meeting 22 Nov 17:21" },
      lines: [{ id: "a", seq: 1, source: "meeting", speaker: "Others", start_ms: 0, end_ms: 2000, text: "let's ship mid December", final: true },
              { id: "b", seq: 2, source: "mic", speaker: "You", start_ms: 3000, end_ms: 4000, text: "agreed", final: true }],
      items: [{ id: "decision-1", kind: "decision", status: "confirmed", text: "Ship mid December", evidence: ["a", "b"], version: 1 }] });
    await renderApp(api, "meetings");
    expect(await screen.findByRole("button", { name: /Meeting 22 Nov 17:21/ })).toBeInTheDocument();  // in the list
    const chat = await screen.findByRole("log", { name: "Live transcript" });
    expect(await within(chat).findByText("let's ship mid December")).toBeInTheDocument();
    expect(within(chat).getByText("agreed")).toBeInTheDocument();
    expect(within(chat).getByText("Ship mid December")).toBeInTheDocument();  // XENIO's decision, inline
    expect(within(chat).getByText("Decided")).toBeInTheDocument();
    expect(api.meetingTranscript).toHaveBeenCalledWith("old1");
  });
});

describe("Meetings: XENIO's team", () => {
  const past = { id: "p1", title: "Planning", source: "mac", app: "Safari", state: "ended", started: 1, ended: 600, lines: 1,
    decisions: 0, actions: 0, notes: 0, open_questions: 0, first_line: "Priya sends the deck by Friday" };
  const line = { id: "s1", seq: 1, source: "meeting", speaker: "Others", start_ms: 0, end_ms: 3000, text: "Priya sends the deck by Friday", final: true };

  it("asks the team in your own words, or with one button for the minutes", async () => {
    const api = new FakeApi();
    api.meetingList.mockResolvedValue({ meetings: [past], live: "" });
    api.meetingTranscript.mockResolvedValue({ meeting: { id: "p1", title: "Planning" }, lines: [line], items: [] });
    await renderApp(api, "meetings");
    await userEvent.click(await screen.findByRole("button", { name: /Minutes/ }));
    expect(api.meetingTeam).toHaveBeenCalledWith("p1", "Write the minutes of this meeting", "minutes");
    await userEvent.type(screen.getByLabelText("Tell XENIO"), "make a table of who does what");
    await userEvent.click(screen.getByRole("button", { name: "Send to XENIO" }));
    expect(api.meetingCommand).toHaveBeenLastCalledWith("p1", "make a table of who does what");  // the console decides: here, the team
  });

  it("shows the minutes after the line it was asked at, and a calendar event only on your yes", async () => {
    const api = new FakeApi();
    api.meetingList.mockResolvedValue({ meetings: [past], live: "" });
    const minutes = { id: "job-1", kind: "job" as const, status: "done", evidence: ["s1"], version: 3, specialist: "minutes", ask: "minutes",
      result: { kind: "minutes" as const, title: "Minutes of the meeting", dropped: 1, summary: "The deck was planned.",
        sections: [{ heading: "Deck", body: "Priya prepares it.", evidence: ["s1"] }],
        actions: [{ task: "Send the deck", owner: "Priya", deadline: "Friday", evidence: ["s1"] }] } };
    const approval = { id: "approval-1", kind: "approval" as const, status: "pending", evidence: ["s1"], version: 1, action: "calendar.create",
      title: "Deck review", start: "2026-11-27T15:00", end: "2026-11-27T15:30", what: "Add this to your Google Calendar" };
    api.meetingTranscript.mockResolvedValue({ meeting: { id: "p1", title: "Planning" }, lines: [line], items: [minutes, approval] });
    await renderApp(api, "meetings");
    expect(await screen.findByText("The deck was planned.")).toBeInTheDocument();
    expect(screen.getByText("Send the deck")).toBeInTheDocument();
    expect(screen.getByText(/1 point left out: not backed by what was said/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Add it" }));
    expect(api.meetingApprove).toHaveBeenCalledWith("p1", "approval-1", true);
  });

  it("shows a job working, then failing honestly", async () => {
    const api = new FakeApi();
    api.meetingList.mockResolvedValue({ meetings: [past], live: "" });
    const job = { id: "job-2", kind: "job" as const, status: "working", evidence: ["s1"], version: 2, specialist: "research", ask: "research Otter", step: "searching: Otter pricing" };
    api.meetingTranscript.mockResolvedValue({ meeting: { id: "p1", title: "Planning" }, lines: [line], items: [job] });
    await renderApp(api, "meetings");
    expect(await screen.findByText(/searching: Otter pricing/)).toBeInTheDocument();
    api.meetingTranscript.mockResolvedValue({ meeting: { id: "p1", title: "Planning" }, lines: [line],
      items: [{ ...job, status: "failed", version: 3, error: "no web page could be read" }] });
    act(() => api.emit("meeting.team.job.failed", { meeting: "p1", seq: 9, item: { ...job, status: "failed", version: 3 } }));
    expect(await screen.findByText(/Could not do it: no web page could be read/)).toBeInTheDocument();
  });
});

describe("Meetings: the room", () => {
  const past = { id: "p1", title: "Meeting 22 Nov 17:21", source: "mac", app: "Safari", state: "ended", started: 1000, ended: 1600, lines: 1,
    decisions: 1, actions: 1, notes: 1, open_questions: 0, first_line: "Priya sends the deck by Friday" };
  const line = { id: "s1", seq: 1, source: "meeting", speaker: "Others", start_ms: 0, end_ms: 3000, text: "Priya sends the deck by Friday", final: true };
  const items = [
    { id: "note-1", kind: "note" as const, status: "discussion", section: "discussion", text: "The deck is due Friday", evidence: ["s1"], version: 1 },
    { id: "decision-1", kind: "decision" as const, status: "proposed", text: "Ship the deck Friday", evidence: ["s1"], version: 1 },
    { id: "action-1", kind: "action" as const, status: "detected", task: "Send the deck", owner: "Priya", deadline: "Friday", evidence: ["s1"], version: 1 },
    { id: "job-1", kind: "job" as const, status: "working", specialist: "research", ask: "research Otter", step: "reading otter.ai", evidence: ["s1"], version: 2 },
    { id: "console-1", kind: "console" as const, status: "answer", command: "what did we decide?", reply: "Nothing has been decided yet.", evidence: ["s1"], version: 1 },
  ];
  const open = async () => {
    const api = new FakeApi();
    api.meetingList.mockResolvedValue({ meetings: [past], live: "" });
    api.meetingTranscript.mockResolvedValue({ meeting: { id: "p1", title: past.title }, lines: [line], items });
    await renderApp(api, "meetings");
    await screen.findByText("Nothing has been decided yet.");  // the console's private answer, in the chat
    return api;
  };

  it("renames the meeting", async () => {
    const api = await open();
    await userEvent.click(screen.getByRole("button", { name: "Rename this meeting" }));
    const name = screen.getByLabelText("Meeting name");
    await userEvent.clear(name);
    await userEvent.type(name, "Q4 planning");
    await userEvent.click(screen.getByRole("button", { name: "Save the name" }));
    expect(api.meetingRename).toHaveBeenCalledWith("p1", "Q4 planning");
  });

  it("edits a note, shows whose it is, and corrects a decision", async () => {
    const api = await open();
    await userEvent.click(screen.getByRole("tab", { name: "Notes" }));
    expect(document.querySelector(".mt-panel .mt-whose")?.textContent).toBe("XENIO");  // whose the note is
    await userEvent.click(screen.getByRole("button", { name: "Edit this note" }));
    const box = screen.getByLabelText("this note");
    await userEvent.clear(box);
    await userEvent.type(box, "Deck due Friday, Priya");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(api.meetingEdit).toHaveBeenCalledWith("p1", "note-1", { text: "Deck due Friday, Priya" });
    await userEvent.click(screen.getByRole("tab", { name: "Decisions" }));
    await userEvent.selectOptions(screen.getByLabelText("Decision status"), "confirmed");
    expect(api.meetingEdit).toHaveBeenLastCalledWith("p1", "decision-1", { status: "confirmed" });
  });

  it("ticks a task done in the action center", async () => {
    const api = await open();
    await userEvent.click(screen.getByRole("tab", { name: "Actions" }));
    await userEvent.click(screen.getByLabelText("Done: Send the deck"));
    expect(api.meetingEdit).toHaveBeenCalledWith("p1", "action-1", { status: "done" });
  });

  it("shows the agent floor with real steps, and pauses an agent", async () => {
    const api = await open();
    await userEvent.click(screen.getByRole("tab", { name: /Agents/ }));
    expect(screen.getByText("reading otter.ai")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Pause/ }));
    expect(api.meetingJob).toHaveBeenCalledWith("p1", "job-1", "pause");
  });

  it("shows the timeline from the meeting's own log", async () => {
    const api = new FakeApi();
    api.meetingList.mockResolvedValue({ meetings: [past], live: "" });
    api.meetingTranscript.mockResolvedValue({ meeting: { id: "p1", title: past.title }, lines: [line], items: [] });
    api.meetingEvents.mockResolvedValue({ meeting: "p1", events: [
      { seq: 1, id: "e1", type: "meeting.capturing", at: 1000, body: {} },
      { seq: 2, id: "e2", type: "decision.confirmed", at: 1100, body: { item: items[1] } },
      { seq: 3, id: "e3", type: "transcript.segment.final", at: 1101, body: {} },
    ] });
    await renderApp(api, "meetings");
    await userEvent.click(await screen.findByRole("tab", { name: "Timeline" }));
    expect(await screen.findByText(/Capturing started/)).toBeInTheDocument();
    expect(screen.getByText(/Decision confirmed · Ship the deck Friday/)).toBeInTheDocument();
    expect(screen.getAllByRole("listitem").filter((li) => li.closest(".mt-timeline")).length).toBe(2);  // transcript lines are not moments
  });
});

describe("Meetings: the whiteboard", () => {
  const past = { id: "p1", title: "Planning", source: "mac", app: "Safari", state: "ended", started: 1, ended: 600, lines: 0,
    decisions: 0, actions: 0, notes: 0, open_questions: 0, first_line: null };
  const open = async (board: Partial<import("../pages/Whiteboard").BoardState> = {}) => {
    const api = new FakeApi();
    api.meetingList.mockResolvedValue({ meetings: [past], live: "" });
    api.board = { ...api.board, ...board };
    await renderApp(api, "meetings");
    await userEvent.click(await screen.findByRole("tab", { name: "Whiteboard" }));
    return api;
  };
  const sticky = { id: "b-1", kind: "board" as const, status: "live", type: "sticky" as const, version: 1, text: "Ship in December",
    color: "yellow", x: 20, y: 70, w: 200, h: 200, by: "xenio", evidence: ["s1"] };

  it("shows XENIO's stickies and adds yours", async () => {
    const api = await open({ items: [sticky] });
    expect(await screen.findByRole("note", { name: "Ship in December (XENIO)" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Sticky/ }));
    expect(api.meetingBoardOp).toHaveBeenCalledWith("p1", "add", expect.objectContaining({ type: "sticky", text: "New idea" }), undefined);
  });

  it("recolours a picked sticky with the version it was seen at", async () => {
    const api = await open({ items: [sticky] });
    const note = await screen.findByRole("note", { name: /Ship in December/ });
    act(() => { note.dispatchEvent(new PointerEvent("pointerdown", { bubbles: true, clientX: 10, clientY: 10 })); });
    act(() => { note.dispatchEvent(new PointerEvent("pointerup", { bubbles: true })); });
    await userEvent.click(await screen.findByRole("button", { name: "light green" }));
    expect(api.meetingBoardOp).toHaveBeenCalledWith("p1", "update", { id: "b-1", color: "light_green" }, 1);
  });

  it("links a Miro board for Google Meet, with the token as a password field", async () => {
    const api = await open();
    const token = screen.getByLabelText("Miro token");
    expect(token).toHaveAttribute("type", "password");
    await userEvent.type(token, "testsecretvalue-1");
    await userEvent.type(screen.getByLabelText("Miro board link"), "https://miro.com/app/board/uXjVBoard=/");
    await userEvent.click(screen.getByRole("button", { name: "Link this board" }));
    expect(api.meetingBoardMiro).toHaveBeenCalledWith("p1", { action: "connect", token: "testsecretvalue-1", board: "https://miro.com/app/board/uXjVBoard=/" });
    expect(await screen.findByText("Live in Google Meet")).toBeInTheDocument();
    expect(screen.queryByLabelText("Miro token")).toBeNull();  // linked: nothing to paste
  });

  it("goes back to a version", async () => {
    const api = await open({ items: [sticky], history: [{ seq: 4, at: 1000, op: "add", actor: "xenio", id: "b-1", text: "Ship in December" }] });
    await userEvent.selectOptions(await screen.findByLabelText("Go back to a version"), "4");
    expect(api.meetingBoardRestore).toHaveBeenCalledWith("p1", 4);
  });
});

describe("Meetings: how XENIO takes part", () => {
  const past = { id: "p1", title: "Planning", source: "mac", app: "Safari", state: "ended", started: 1, ended: 600, lines: 1,
    decisions: 0, actions: 0, notes: 0, open_questions: 0, first_line: null };
  const line = { id: "s1", seq: 1, source: "meeting", speaker: "Others", start_ms: 0, end_ms: 3000, text: "Launch on the 10th", final: true };

  it("switches to Proactive, keeps public voice off, and saves defaults", async () => {
    const api = new FakeApi();
    api.meetingList.mockResolvedValue({ meetings: [past], live: "" });
    await renderApp(api, "meetings");
    await userEvent.click(await screen.findByText("Silent"));
    await userEvent.click(screen.getByLabelText(/Proactive: may raise things/));
    expect(api.meetingParticipationSet).toHaveBeenCalledWith("p1", { mode: "proactive" }, false);
    expect(screen.getByLabelText(/Speak into the meeting/)).toBeDisabled();
    expect(screen.getByText(/not possible: XENIO has no way to speak into a meeting/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Quiet 15 min" }));
    expect(api.meetingParticipationSet).toHaveBeenLastCalledWith("p1", { quiet_until: expect.any(Number) }, false);
    await userEvent.click(screen.getByRole("button", { name: "Use these for every meeting" }));
    expect(api.meetingParticipationSet).toHaveBeenLastCalledWith("p1", {}, true);
  });

  it("shows what XENIO noticed in the chat, dismissable, and a voice command as said", async () => {
    const api = new FakeApi();
    api.meetingList.mockResolvedValue({ meetings: [past], live: "" });
    api.meetingTranscript.mockResolvedValue({ meeting: { id: "p1", title: "Planning" }, lines: [line], items: [
      { id: "nudge-1", kind: "nudge", status: "new", type: "contradictions", text: "These decisions may not agree: “10th” and “17th”.", evidence: ["s1"], version: 1 },
      { id: "console-1", kind: "console", status: "answer", via: "voice", command: "what did we decide?", reply: "Nothing yet.", evidence: ["s1"], version: 1 }] });
    await renderApp(api, "meetings");
    expect(await screen.findByText(/These decisions may not agree/)).toBeInTheDocument();
    expect(screen.getByText(/You \(said\) → XENIO/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    expect(api.meetingNudge).toHaveBeenCalledWith("p1", "nudge-1");
  });

  it("pops up only what XENIO marked to pop up", async () => {
    const api = new FakeApi();
    await renderApp(api, "meetings");
    act(() => api.emit("meeting.nudge.raised", { meeting: "m9", seq: 1, notify: true, item: { id: "n1", kind: "nudge", status: "new", type: "deadlines", text: "Due soon: Send the deck (tomorrow)", evidence: [], version: 1 } }));
    expect(await screen.findByText("Due soon: Send the deck (tomorrow)")).toBeInTheDocument();
    act(() => api.emit("meeting.nudge.raised", { meeting: "m9", seq: 2, notify: false, item: { id: "n2", kind: "nudge", status: "new", type: "owners", text: "Nobody owns this yet: X", evidence: [], version: 1 } }));
    expect(screen.queryByText("Nobody owns this yet: X")).toBeNull();
  });
});

describe("Meetings: before the meeting", () => {
  const briefing: import("../api/types").Briefing = {
    event: { id: "ev1", title: "Dashboard launch sync", start: "2026-11-27T15:00:00+05:30", end: "2026-11-27T15:30:00+05:30", meet: "https://meet.google.com/abc-defg-hij", link: "", organizer: "priya@acme.com" },
    participants: [{ name: "Priya Sharma", email: "priya@acme.com", response: "accepted", organizer: true, you: false }], participants_note: "",
    description: "Launch date and pricing.", earlier: [{ id: "old1", title: "Dashboard launch sync", when: 1795000000, why: "same calendar series" }],
    previous_summary: ["Launch planned for December."], decided: [{ id: "d1", text: "Launch in December", meeting_title: "Dashboard launch sync" }],
    pending: [{ id: "a1", task: "Send the deck", owner: "Priya", deadline: "Friday", meeting_title: "Dashboard launch sync" }], open_questions: [],
    documents: [{ id: "link-0", title: "https://docs.google.com/document/d/abc", url: "https://docs.google.com/document/d/abc", kind: "link in the invite" }],
    projects: [], purpose: "Agree the launch date.", agenda: [{ text: "Confirm the launch date", minutes: 10, sources: ["invite"] }],
    questions: [{ text: "Is the deck ready?", sources: ["a1"] }], model: "gpt-oss-120b", dropped: 1, made_at: 1,
  };

  it("lists coming meetings, opens a briefing from the real invite, and starts the meeting from it", async () => {
    const api = new FakeApi();
    api.meetingUpcoming.mockResolvedValue({ connected: true, why: "", events: [{ id: "ev1", title: "Dashboard launch sync", start: briefing.event.start, end: briefing.event.end, meet: briefing.event.meet, organizer: "priya@acme.com", people: 1, briefed: true }] });
    api.meetingBriefing.mockResolvedValue(briefing);
    await renderApp(api, "meetings");
    await userEvent.click(await screen.findByRole("button", { name: /Dashboard launch sync.*briefing ready/ }));
    expect(await screen.findByText("Agree the launch date.")).toBeInTheDocument();
    expect(screen.getByText("Priya Sharma")).toBeInTheDocument();
    expect(screen.getByText("Send the deck")).toBeInTheDocument();
    expect(screen.getByText("Confirm the launch date")).toBeInTheDocument();
    expect(screen.getByText(/1 suggestion left out/)).toBeInTheDocument();
    const start = screen.getByRole("button", { name: /Start capturing this meeting/ });
    expect(start).toBeDisabled();
    await userEvent.click(screen.getAllByLabelText(/told the people in the meeting/).at(-1)!);
    await userEvent.click(start);
    expect(api.meetingCapture).toHaveBeenCalledWith("start", { mic: true, event: "ev1" });
  });

  it("says plainly when the calendar is not connected", async () => {
    const api = new FakeApi();
    await renderApp(api, "meetings");
    expect(await screen.findByText(/Coming up: Google Calendar is not set up/)).toBeInTheDocument();
  });
});
