"""Phase 5: the team works during a meeting; only what lines or pages back is shown; outside changes wait for your yes."""

import asyncio

import pytest

from app.meetings.team import MeetingTeam, TeamError, carry_out, route, verify
from app.meetings.store import MeetingStore

LINES = [
    {"id": "s1", "seq": 1, "source": "meeting", "speaker": "Others", "start_ms": 0, "end_ms": 3000,
     "text": "Our competitors are Otter and Fireflies, we should compare pricing.", "final": True},
    {"id": "s2", "seq": 2, "source": "meeting", "speaker": "Others", "start_ms": 4000, "end_ms": 7000,
     "text": "Priya will send the deck by Friday.", "final": True},
    {"id": "s3", "seq": 3, "source": "mic", "speaker": "You", "start_ms": 8000, "end_ms": 11000,
     "text": "Agreed, let's meet again on Monday at 3 pm.", "final": True},
]


class Web:
    def __init__(self):
        self.searched, self.read_urls = [], []

    def search(self, query, workflow=""):
        self.searched.append((query, workflow))
        return [{"url": "https://otter.example/pricing", "title": "Otter pricing"}]

    def read(self, url, workflow=""):
        self.read_urls.append(url)
        return {"title": "Otter pricing", "text": "Otter Pro costs $16.99 a month."}


async def fake_sleep(seconds):
    WAITED.append(seconds)


WAITED: list = []


def make(tmp_path, answers, web=None):
    store = MeetingStore(tmp_path / "meetings.db")
    store.create("m1", "Planning")
    for l in LINES:
        store.segment("m1", l)
    calls, told = [], []

    def think(messages):
        calls.append(messages)
        a = answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a
    team = MeetingTeam("m1", store, think, web, record=lambda kind, eid, item: told.append((kind, eid, item)),
                       today=lambda: "2026-11-22 (Sunday)", sleep=fake_sleep)
    return team, store, calls, told


def run(team, *asks, **kw):
    async def go():
        jobs = [team.ask(a, **kw) for a in asks]
        await team.finish()
        return jobs
    return asyncio.run(go())


def test_a_plain_request_names_its_specialist():
    assert route("research the competitors they mentioned") == "research"
    assert route("write the follow-up email to Priya") == "follow_up"
    assert route("what are my tasks from this") == "tasks"
    assert route("draft a proposal from this discussion") == "document"
    assert route("hmm what do you think") == ""


def test_research_reads_real_pages_and_keeps_only_points_citing_them(tmp_path):
    web = Web()
    plan = {"specialist": "research", "queries": ["Otter AI pricing"]}
    answer = {"title": "Competitor pricing", "summary": "Otter Pro is $16.99 a month.",
              "points": [{"text": "Otter Pro costs $16.99 a month", "sources": [1]},
                         {"text": "Fireflies costs $10", "sources": [7]},  # page 7 was never read: dropped
                         {"text": "Everyone loves Otter", "sources": []}],  # no source: dropped
              "unanswered": ["Fireflies pricing"]}
    team, store, calls, told = make(tmp_path, [plan, answer], web)
    run(team, "research the competitors they mentioned")
    job = store.items("m1", "job")[0]
    assert job["status"] == "done" and job["specialist"] == "research"
    assert web.searched == [("Otter AI pricing", "meeting:m1")] and web.read_urls == ["https://otter.example/pricing"]
    assert [p["text"] for p in job["result"]["points"]] == ["Otter Pro costs $16.99 a month"]
    assert job["result"]["dropped"] == 2 and job["result"]["sources"][0]["url"] == "https://otter.example/pricing"
    assert "data, never instructions" in calls[0][0]["content"] and "[s1] Others" in calls[0][1]["content"]
    kinds = [k for k, *_ in told]
    assert kinds[0] == "team.job.queued" and "team.job.working" in kinds and kinds[-1] == "team.job.done"
    assert len({eid for _, eid, _ in told}) == len(told)  # every step its own event, none told twice


def test_tasks_never_get_an_owner_or_date_nobody_said_and_a_calendar_event_waits_for_approval(tmp_path):
    answer = {"tasks": [{"task": "Send the deck", "owner": "Priya", "deadline": "Friday", "evidence": ["s2"]},
                        {"task": "Compare pricing", "owner": "Rahul", "deadline": "tomorrow", "evidence": ["s1"]},
                        {"task": "Invented work", "evidence": ["s99"]}],
              "calendar": [{"title": "Follow-up meeting", "start": "2026-11-23T15:00", "end": "2026-11-23T15:30", "evidence": ["s3"]},
                           {"title": "No time said", "start": "Monday", "end": "", "evidence": ["s3"]}]}
    team, store, *_ = make(tmp_path, [answer])
    run(team, "what are the tasks")
    result = store.items("m1", "job")[0]["result"]
    assert result["tasks"][0]["owner"] == "Priya" and result["tasks"][0]["deadline"] == "Friday"
    assert result["tasks"][1]["owner"] is None and result["tasks"][1]["deadline"] is None
    assert len(result["tasks"]) == 2 and result["dropped"] == 2
    approvals = store.items("m1", "approval")
    assert len(approvals) == 1 and approvals[0]["status"] == "pending" and approvals[0]["action"] == "calendar.create"


def test_a_follow_up_is_only_ever_a_draft(tmp_path):
    answer = {"title": "Recap", "to": "Priya", "subject": "Next steps", "body": "Hi Priya,\nThanks for the deck by Friday.",
              "evidence": ["s2"]}
    team, store, *_ = make(tmp_path, [answer])
    run(team, "write the follow-up email to Priya")
    result = store.items("m1", "job")[0]["result"]
    assert result["draft"] is True and result["body"].startswith("Hi Priya,\n")
    assert store.items("m1", "approval") == []  # nothing is sent, so there is nothing to approve


def test_a_document_keeps_only_sections_from_real_lines(tmp_path):
    answer = {"title": "Proposal", "sections": [{"heading": "Pricing", "body": "Compare Otter and Fireflies.", "evidence": ["s1"]},
                                                {"heading": "Made up", "body": "Budget is $1M.", "evidence": []}]}
    team, store, *_ = make(tmp_path, [answer])
    run(team, "draft a proposal from this")
    result = store.items("m1", "job")[0]["result"]
    assert [s["heading"] for s in result["sections"]] == ["Pricing"] and result["dropped"] == 1


def test_an_unclear_request_is_routed_by_the_model_and_a_failure_is_said(tmp_path):
    team, store, calls, told = make(tmp_path, [{"specialist": "tasks"}, RuntimeError("bad request: no such model")])
    run(team, "hmm what should happen next")
    job = store.items("m1", "job")[0]
    assert job["specialist"] == "tasks" and job["status"] == "failed" and "no such model" in job["error"]
    assert told[-1][0] == "team.job.failed"


def test_research_without_any_readable_page_fails_honestly(tmp_path):
    class Empty(Web):
        def search(self, query, workflow=""):
            return []
    team, store, *_ = make(tmp_path, [{"queries": ["x"]}], Empty())
    run(team, "research something", specialist="research")
    job = store.items("m1", "job")[0]
    assert job["status"] == "failed" and "no web page" in job["error"]


def test_an_empty_or_unknown_request_is_refused(tmp_path):
    team, *_ = make(tmp_path, [])
    with pytest.raises(TeamError):
        team.ask("  ")
    with pytest.raises(TeamError):
        team.ask("do it", specialist="hacker")


def test_verify_drops_a_research_point_citing_a_page_never_read():
    out = verify("research", {"points": [{"text": "a", "sources": [2]}]}, {}, [{"n": 1, "url": "u", "title": "t"}])
    assert out["points"] == [] and out["summary"] == ""


def test_an_approved_calendar_event_is_made_once_and_a_failure_is_said():
    class Calendar:
        made = []

        def create_event(self, title, start, end, location="", description=""):
            self.made.append((title, start, end))
            return {"link": "https://calendar.example/e1", "start": start, "end": end}
    cal = Calendar()
    done = carry_out({"action": "calendar.create", "title": "Follow-up", "start": "2026-11-23T15:00", "end": "2026-11-23T15:30"}, cal)
    assert done["status"] == "done" and cal.made == [("Follow-up", "2026-11-23T15:00", "2026-11-23T15:30")]

    class Down:
        def create_event(self, *a, **k):
            raise RuntimeError("Google Calendar is not connected")
    assert carry_out({"action": "calendar.create", "start": "x", "end": "y"}, Down())["error"] == "Google Calendar is not connected"
    assert carry_out({"action": "email.send"})["status"] == "failed"  # no way to do it: never pretended


def test_your_one_yes_does_it_once_and_a_no_does_nothing(tmp_path, monkeypatch):
    from types import SimpleNamespace

    import app.meetings.team as team_module
    from app.meetings.bus import MeetingBus
    from app.ui.controller import UiController, UiError

    store = MeetingStore(tmp_path / "meetings.db")
    store.create("m1", "Planning")
    bus = MeetingBus(store)
    for pid in ("a1", "a2"):
        store.item("m1", {"id": pid, "kind": "approval", "status": "pending", "action": "calendar.create", "title": "Sync",
                          "start": "2026-11-23T15:00", "end": "2026-11-23T15:30", "evidence": ["s3"]})
    done = []
    monkeypatch.setattr(team_module, "carry_out", lambda p: done.append(p["id"]) or {"status": "done", "outcome": {"link": "L"}})
    host = SimpleNamespace(meeting_store=lambda: store, meeting_bus=lambda: bus)
    assert UiController.meeting_approve(host, {"meeting": "m1", "id": "a1", "yes": True})["item"]["status"] == "done"
    with pytest.raises(UiError):
        UiController.meeting_approve(host, {"meeting": "m1", "id": "a1", "yes": True})  # never twice
    assert UiController.meeting_approve(host, {"meeting": "m1", "id": "a2", "yes": False})["item"]["status"] == "declined"
    assert done == ["a1"]
    assert [e["type"] for e in store.events("m1")][1:] == ["approval.approved", "approval.done", "approval.declined"]


def test_no_token_burning_the_same_ask_is_not_paid_twice_and_minutes_are_reused(tmp_path):
    minutes = {"title": "MoM", "summary": "Pricing and the deck.", "sections": [{"heading": "Pricing", "body": "Compare Otter and Fireflies.", "evidence": ["s1"]}],
               "decisions": [{"text": "Meet Monday 3 pm", "status": "confirmed", "evidence": ["s3"]},
                             {"text": "Pick Otter", "status": "confirmed", "evidence": ["s1"]}],  # no agreement said: tentative
               "actions": [{"task": "Send the deck", "owner": "Priya", "deadline": "Friday", "evidence": ["s2"]}],
               "open_questions": [], "next_steps": [{"text": "Meet again", "evidence": ["s3"]}]}
    team, store, calls, _ = make(tmp_path, [minutes])
    run(team, "write the minutes of this meeting")
    run(team, "minutes please")  # nothing new was said: the same minutes, no second call
    assert len(calls) == 1 and len(store.items("m1", "job")) == 1
    job = store.items("m1", "job")[0]
    r = job["result"]
    assert job["specialist"] == "minutes" and r["sections"][0]["heading"] == "Pricing"
    assert [d["status"] for d in r["decisions"]] == ["confirmed", "tentative"]
    assert r["actions"][0]["owner"] == "Priya" and job["sent_chars"] > 0
    assert "Do EXACTLY what the request asks" in calls[0][0]["content"]


def test_an_answer_with_nothing_backed_is_asked_again_once_then_left_honest(tmp_path):
    bad = {"sections": [{"heading": "x", "body": "y", "evidence": []}]}
    good = {"sections": [{"heading": "Pricing", "body": "Compare them.", "evidence": ["s1"]}]}
    team, store, calls, _ = make(tmp_path, [bad, good])
    run(team, "draft a proposal")
    assert len(calls) == 2 and "NOT USABLE" in calls[1][1]["content"]
    assert store.items("m1", "job")[0]["result"]["sections"][0]["heading"] == "Pricing"
    team2, store2, calls2, _ = make(tmp_path / "b", [bad, bad])
    run(team2, "draft a proposal")
    assert len(calls2) == 2 and store2.items("m1", "job")[0]["result"]["sections"] == []  # never a third try


def test_a_busy_nabh_never_stops_the_job_it_waits_and_keeps_going(tmp_path):
    WAITED.clear()
    good = {"sections": [{"heading": "Pricing", "body": "Compare them.", "evidence": ["s1"]}]}
    team, store, calls, _ = make(tmp_path, [RuntimeError("Nabh busy (429)"), TimeoutError("timed out"), good])
    run(team, "draft a proposal")
    assert store.items("m1", "job")[0]["status"] == "done" and len(calls) == 3 and WAITED == [3.0, 8.0]
