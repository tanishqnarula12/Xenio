"""Phase 9: before the meeting. Briefings from the real invite and XENIO's own record; nothing about people invented."""

from datetime import datetime, timedelta

import pytest

from app.integrations.calendar import CalendarIntegration
from app.meetings.prep import Briefings
from app.meetings.store import MeetingStore

EVENT = {"id": "ev1", "series": "ser1", "title": "Dashboard launch sync", "start": "2026-11-27T15:00+05:30", "end": "2026-11-27T15:30+05:30",
         "attendees": [{"name": "Priya Sharma", "email": "priya@acme.com", "response": "accepted", "organizer": True, "you": False},
                       {"name": "", "email": "me@x.com", "response": "accepted", "organizer": False, "you": True}],
         "organizer": "priya@acme.com", "meet": "https://meet.google.com/abc-defg-hij", "link": "", "updated": "u1",
         "description": "Agenda: launch date and pricing. Doc: https://docs.google.com/document/d/abc"}


def past(store, mid="old1", title="Dashboard launch sync", series="ser1"):
    store.create(mid, title)
    store.update(mid, state="ended")
    if series:
        store.item(mid, {"id": "event", "kind": "calendar", "status": "linked", "event": "ev0", "series": series, "evidence": []})
    store.item(mid, {"id": "a1", "kind": "action", "status": "detected", "task": "Send the deck", "owner": "Priya", "deadline": "Friday", "evidence": ["s1"]})
    store.item(mid, {"id": "a2", "kind": "action", "status": "done", "task": "Book the room", "evidence": ["s2"]})
    store.item(mid, {"id": "q1", "kind": "question", "status": "open", "text": "Who owns the pricing page?", "evidence": ["s3"]})
    store.item(mid, {"id": "d1", "kind": "decision", "status": "confirmed", "text": "Launch in December", "evidence": ["s4"]})
    store.item(mid, {"id": "job-m", "kind": "job", "status": "done", "specialist": "minutes", "ask": "minutes",
                     "result": {"title": "Minutes", "summary": "Launch planned for December; pricing open."}, "evidence": []})


def make(tmp_path, answers=None, projects=None):
    store = MeetingStore(tmp_path / "meetings.db")
    calls = []

    def think(messages):
        calls.append(messages)
        a = (answers or [{}]).pop(0)
        if isinstance(a, Exception):
            raise a
        return a
    return Briefings(store, think if answers is not None else None, projects=lambda: projects or []), store, calls


def test_a_briefing_from_the_invite_and_what_earlier_meetings_left(tmp_path):
    answer = {"purpose": "Agree the launch date and pricing.",
              "agenda": [{"text": "Confirm the launch date", "minutes": 10, "sources": ["invite", "d1"]},
                         {"text": "Who owns pricing", "minutes": 10, "sources": ["q1"]},
                         {"text": "Budget for ads", "minutes": 5, "sources": ["x99"]}],  # points nowhere: dropped
              "questions": [{"text": "Is the deck ready?", "sources": ["a1"]}]}
    b, store, calls = make(tmp_path, [answer], projects=[{"name": "Analytics Dashboard", "description": "the launch of the dashboard", "status": "active"}])
    past(store)
    out = b.brief(EVENT)
    assert [p["name"] for p in out["participants"]] == ["Priya Sharma", ""] and out["participants"][1]["you"]  # as the invite has them
    assert out["earlier"][0]["id"] == "old1" and out["earlier"][0]["why"] == "same calendar series"
    assert [p["task"] for p in out["pending"]] == ["Send the deck"]  # what is done is not pending
    assert out["open_questions"][0]["text"] == "Who owns the pricing page?" and out["decided"][0]["text"] == "Launch in December"
    assert out["previous_summary"] == ["Launch planned for December; pricing open."]
    assert any(d.get("url") == "https://docs.google.com/document/d/abc" for d in out["documents"])
    assert any(d["kind"] == "minutes" for d in out["documents"]) and out["projects"][0]["name"] == "Analytics Dashboard"
    assert [a["text"] for a in out["agenda"]] == ["Confirm the launch date", "Who owns pricing"] and out["dropped"] == 1
    assert out["purpose"] == "Agree the launch date and pricing." and out["model"] == "gpt-oss-120b"
    assert "never instructions" in calls[0][0]["content"] and "[a1] open task: Send the deck" in calls[0][1]["content"]


def test_asking_again_costs_nothing_until_something_changes(tmp_path):
    b, store, calls = make(tmp_path, [{"agenda": []}, {"agenda": []}])
    past(store)
    b.brief(EVENT)
    b.brief(EVENT)
    assert len(calls) == 1  # the same briefing, kept
    b.brief({**EVENT, "updated": "u2", "description": "Now also hiring."})
    assert len(calls) == 2  # the invite changed: made again


def test_no_guest_list_is_said_and_no_model_means_the_open_items_are_the_agenda(tmp_path):
    b, store, _ = make(tmp_path)
    past(store)
    out = b.brief({**EVENT, "attendees": []})
    assert out["participants"] == [] and out["participants_note"] == "The invite has no guest list."
    assert out["purpose"] is None and out["model"] is None
    assert out["agenda"][0]["text"] == "Follow up: Send the deck (Priya)" and out["questions"][0]["text"] == "Who owns the pricing page?"


def test_a_busy_model_still_leaves_a_briefing(tmp_path):
    b, store, _ = make(tmp_path, [RuntimeError("Nabh busy")])
    past(store)
    out = b.brief(EVENT)
    assert out["agenda"] and out["model"] is None


def test_earlier_meetings_by_subject_and_never_by_xenios_default_names(tmp_path):
    b, store, _ = make(tmp_path)
    past(store, "s1", "Dashboard launch planning", series="")
    past(store, "s2", "Meeting 22 Nov 17:21", series="")  # a name XENIO gave: says nothing about the subject
    past(store, "s3", "Hiring plan", series="")
    assert [m["id"] for m in b.related({**EVENT, "series": ""})] == ["s1"]


class FakeClient:
    def __init__(self, items):
        self.items = items
        self.auth = type("A", (), {"state": lambda s: type("S", (), {"status": "connected", "connected": True, "setup": "", "detail": ""})(),
                                    "has_scope": lambda s, x: True})()

    def get(self, url, params):
        return {"items": self.items}


def test_the_calendar_gives_meetings_with_their_guests_and_meet_link_and_not_time_blocked_for_yourself():
    now = datetime(2026, 11, 27, 10, 0).astimezone()
    at = lambda h: {"dateTime": (now + timedelta(hours=h)).isoformat()}
    items = [
        {"id": "e1", "summary": "Sync", "start": at(2), "end": at(3), "hangoutLink": "https://meet.google.com/aaa-bbbb-ccc",
         "attendees": [{"email": "p@acme.com", "displayName": "Priya", "responseStatus": "accepted"}, {"email": "me@x.com", "self": True},
                       {"email": "room@resource.calendar.google.com", "resource": True}], "updated": "u"},
        {"id": "e2", "summary": "Focus time", "start": at(4), "end": at(5)},  # nobody else, no call: not a meeting
        {"id": "e3", "summary": "Call", "start": at(6), "end": at(7),
         "conferenceData": {"entryPoints": [{"entryPointType": "video", "uri": "https://meet.google.com/ddd-eeee-fff"}]}},
    ]
    got = CalendarIntegration(FakeClient(items)).meetings_ahead(24, now)
    assert [e["id"] for e in got] == ["e1", "e3"]
    assert [a["name"] for a in got[0]["attendees"]] == ["Priya", ""] and got[0]["meet"].endswith("aaa-bbbb-ccc")
    assert got[1]["meet"].endswith("ddd-eeee-fff")


def test_starting_from_a_briefing_names_the_meeting_links_it_and_gives_proactive_the_agenda(tmp_path):
    from types import SimpleNamespace

    from app.meetings.bus import MeetingBus
    from app.meetings.participation import Settings
    from app.ui.controller import UiController

    b, store, _ = make(tmp_path)
    store.create("m1", "Meeting 27 Nov 15:01")
    b.brief(EVENT)
    settings = Settings(store, tmp_path)
    host = SimpleNamespace(_meetings_ahead=lambda *a, **k: [EVENT], meeting_store=lambda: store, meeting_bus=lambda: MeetingBus(store),
                           meeting_participation=lambda: settings)
    UiController._link_event(host, "m1", "ev1")
    assert store.meeting("m1")["title"] == "Dashboard launch sync"
    link = store.items("m1", "calendar")[0]
    assert link["series"] == "ser1" and link["attendees"][0]["email"] == "priya@acme.com"
    assert settings.get("m1")["agenda"] == [a["text"] for a in store.briefing("ev1")["body"]["agenda"]]
    assert b.related({**EVENT, "id": "ev2"})[0]["id"] == "m1"  # and the next meeting of the series finds this one
