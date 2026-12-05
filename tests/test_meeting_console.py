"""Phase 6: the meeting room's console and your own edits. Plain commands free and at once; yours never written over."""

import asyncio
from types import SimpleNamespace

import pytest

from app.meetings import console
from app.meetings.bus import MeetingBus
from app.meetings.intel import MeetingIntel
from app.meetings.store import MeetingStore
from app.meetings.team import MeetingTeam, TeamError
from app.ui.controller import UiController, UiError


@pytest.mark.parametrize("said,kind,action", [
    ("pause", "capture", "pause"), ("Xenio, pause listening", "capture", "pause"), ("resume", "capture", "resume"),
    ("stop the meeting", "capture", "stop"), ("what decisions have we made?", "answer", "decisions"),
    ("Xenio, what questions remain unresolved?", "answer", "questions"), ("what are the tasks", "answer", "tasks"),
    ("what are we discussing", "answer", "topic"), ("task: send the deck to Priya", "task", ""),
    ("add this as a task for me", "task", ""), ("note: pricing is still open", "note", ""),
    ("rename to Q4 planning", "rename", ""), ("cancel the job", "job", "cancel"), ("pause the research", "job", "pause"),
    ("retry the last job", "job", "resume"), ("approve", "approval", "yes"), ("reject", "approval", "no"),
    ("Xenio, research the competitors mentioned", "team", ""), ("prepare the follow-up email", "team", ""),
    ("help", "help", ""), ("board: pricing tiers", "sticky", ""), ("Xenio, create a mind map", "team", ""),
])
def test_what_you_type_is_understood_without_a_model(said, kind, action):
    cmd = console.parse(said)
    assert (cmd.kind, cmd.action) == (kind, action)


def test_the_text_of_a_task_note_or_name_is_yours_word_for_word():
    assert console.parse("task: Send the deck to Priya").text == "Send the deck to Priya"
    assert console.parse("rename to \"Q4 Planning\"").text == "Q4 Planning"
    assert console.parse("Xenio, research Otter pricing").text == "research Otter pricing"


def test_answers_come_from_what_is_held_and_say_when_there_is_none():
    items = [{"kind": "decision", "status": "confirmed", "text": "Ship in December"},
             {"kind": "question", "status": "open", "text": "Who owns pricing?"},
             {"kind": "question", "status": "answered", "text": "Which tool?"},
             {"kind": "action", "status": "detected", "task": "Send deck", "owner": "Priya", "deadline": "Friday"}]
    assert "Ship in December (confirmed)" in console.answer("decisions", items)
    assert "Who owns pricing?" in console.answer("questions", items) and "Which tool" not in console.answer("questions", items)
    assert "Send deck · Priya · Friday" in console.answer("tasks", items)
    assert console.answer("decisions", []) == "Nothing has been decided yet."


def host(tmp_path, live=False):
    store = MeetingStore(tmp_path / "meetings.db")
    store.create("m1", "Meeting 22 Nov 17:21")
    store.segment("m1", {"id": "s1", "seq": 1, "source": "meeting", "speaker": "Others", "start_ms": 0, "end_ms": 3000,
                         "text": "Can you send me the deck tomorrow?", "final": True})
    bus = MeetingBus(store)
    captured = []
    h = SimpleNamespace(meeting_store=lambda: store, meeting_bus=lambda: bus, _intel=None, _meeting_id="m1" if live else "",
                        _meetings=SimpleNamespace(st=SimpleNamespace(state="capturing")) if live else None,
                        meeting_capture=lambda p: captured.append(p["action"]) or {"state": "paused"}, EDITABLE=UiController.EDITABLE)
    h._user_item = lambda mid, item, kind: UiController._user_item(h, mid, item, kind)
    h._boards, h._miro = {}, {}
    h.meeting_board = lambda mid: UiController.meeting_board(h, mid)
    h._miro_send = lambda mid, op, item: None
    h._board_follow = lambda mid, item: UiController._board_follow(h, mid, item)
    h.meeting_edit = lambda p: UiController.meeting_edit(h, p)
    h.meeting_approve = lambda p: UiController.meeting_approve(h, p)
    h.meeting_team = lambda p: {"job": {"id": "job-x", "ask": p["ask"]}}
    return h, store, captured


def test_the_console_does_plain_things_at_once_and_keeps_each_answer_in_the_chat(tmp_path):
    h, store, captured = host(tmp_path, live=True)
    out = UiController.meeting_command(h, {"meeting": "m1", "text": "Xenio, add this as a task for me"})
    task = store.items("m1", "action")[0]
    assert task["task"] == "Can you send me the deck tomorrow?" and task["owner"] == "You" and task["edited_by"] == "user"
    assert "Added to your tasks" in out["reply"]
    assert UiController.meeting_command(h, {"meeting": "m1", "text": "pause"})["reply"].startswith("Paused") and captured == ["pause"]
    assert UiController.meeting_command(h, {"meeting": "m1", "text": "rename to Q4 planning"})["reply"].startswith("Renamed")
    assert store.meeting("m1")["title"] == "Q4 planning"
    consoles = store.items("m1", "console")
    assert len(consoles) == 3 and consoles[0]["command"] == "Xenio, add this as a task for me"
    team = UiController.meeting_command(h, {"meeting": "m1", "text": "research Otter pricing"})
    assert team["kind"] == "team" and team["job"]["ask"] == "research Otter pricing"


def test_capture_commands_only_for_the_meeting_being_captured(tmp_path):
    h, store, captured = host(tmp_path, live=False)
    assert "not being captured" in UiController.meeting_command(h, {"meeting": "m1", "text": "stop"})["reply"] and captured == []


def test_an_unclear_approval_asks_which_one_instead_of_guessing(tmp_path):
    h, store, _ = host(tmp_path)
    for pid in ("approval-aa", "approval-bb"):
        store.item("m1", {"id": pid, "kind": "approval", "status": "pending", "title": "Sync", "evidence": []})
    assert UiController.meeting_command(h, {"meeting": "m1", "text": "approve"})["reply"].startswith("Which one?")
    assert all(a["status"] == "pending" for a in store.items("m1", "approval"))


def test_your_edit_is_kept_and_xenios_later_reading_never_writes_over_it(tmp_path):
    h, store, _ = host(tmp_path)
    ok = {"actions": [{"id": None, "task": "Send the deck", "owner": None, "deadline": "tomorrow", "evidence": ["s1"]}]}
    intel = MeetingIntel("m1", store, lambda m: ok, batch_lines=1)
    h._intel = intel
    line = store.transcript("m1")[0]

    async def go(answer):
        intel._write = lambda m: answer
        intel.add_line({**line, "id": f"s{len(intel.lines) + 1}" if intel.lines else "s1"})
        await intel.finish()
    asyncio.run(go(ok))
    aid = store.items("m1", "action")[0]["id"]
    edited = UiController.meeting_edit(h, {"meeting": "m1", "id": aid, "changes": {"owner": "Rahul", "status": "done", "evidence": ["hack"]}})
    assert edited["item"]["owner"] == "Rahul" and edited["item"]["evidence"] == ["s1"]  # only the fields a task has
    asyncio.run(go({"actions": [{"id": aid, "task": "Send the deck", "owner": None, "deadline": "Monday", "evidence": ["s1"]}]}))
    now = store.items("m1", "action")[0]
    assert now["owner"] == "Rahul" and now["status"] == "done" and now["deadline"] == "tomorrow"
    with pytest.raises(UiError):
        UiController.meeting_edit(h, {"meeting": "m1", "id": aid, "changes": {"nonsense": 1}})


def test_a_job_can_be_paused_cancelled_and_resumed(tmp_path):
    store = MeetingStore(tmp_path / "meetings.db")
    store.create("m1", "x")
    gate = {"go": None}

    def think(messages):
        import time
        while gate["go"] is None:
            time.sleep(0.01)
        return {"sections": [{"heading": "A", "body": "b", "evidence": []}]}
    team = MeetingTeam("m1", store, think)

    async def go():
        job = team.ask("draft a brief")
        await asyncio.sleep(0.05)
        team.control(job["id"], "pause")
        gate["go"] = True
        await asyncio.sleep(0.05)
        assert team.job(job["id"])["status"] == "paused"
        with pytest.raises(TeamError):
            team.control(job["id"], "pause")  # not running
        team.control(job["id"], "resume")
        await team.finish()
        assert team.job(job["id"])["status"] == "done"
    asyncio.run(go())


def test_an_edit_can_only_set_a_real_status(tmp_path):
    h, store, _ = host(tmp_path)
    store.item("m1", {"id": "d1", "kind": "decision", "status": "proposed", "text": "Ship", "evidence": ["s1"]})
    with pytest.raises(UiError):
        UiController.meeting_edit(h, {"meeting": "m1", "id": "d1", "changes": {"status": "whatever"}})
    assert UiController.meeting_edit(h, {"meeting": "m1", "id": "d1", "changes": {"status": "confirmed"}})["item"]["status"] == "confirmed"
