"""Your day on the Mac: it is the server's plan (app/mail/office.py), shown on the Today page and answered in the chat; without a server nothing pretends to be there."""

import asyncio

import pytest

from app.cloud import dayplan
from app.fastpath import FastPath
from app.mail.room import MailError
from app.safety.policy import PathPolicy
from app.ui.post import week_of
from tests.test_mail_cloud import NOON, move, office  # noqa: F401 - fixture


@pytest.fixture
def linked(office, tmp_path):  # noqa: F811
    c = move(office, tmp_path)
    c.talk.clock = c.room.clock
    c.server = office
    office.cloud = c
    office.at.at = max(office.at.at, NOON)
    office.hello()
    return office


def test_without_a_server_there_is_no_plan(office):  # noqa: F811
    assert office.plan() == {"on": False, "why": "none"} and office.about_plan("plan tomorrow") == "" and office.plan_line() == ""


def test_a_server_from_before_has_none_either(linked):
    linked._forget_seen()
    real = linked._ask

    def old(method, path, *a, **k):
        if path == "/api/plan":
            raise MailError("not found")
        return real(method, path, *a, **k)
    linked._ask = old
    assert linked.plan() == {"on": False, "why": "old"} and linked.about_plan("plan tomorrow") == ""


def test_the_page_shows_and_changes_the_server_s_plan(linked):
    s = linked.plan()
    assert s["on"] is True and s["away"] is False and s["today"]["planned"] is False
    s = linked.plan("chill", {"day": s["today"]["day"]})
    assert s["today"]["chill"] and s["said"].startswith("Chill day it is") and linked.plan()["today"]["chill"] and linked.plan_line() == "It is your chill day: nothing is planned."
    with pytest.raises(MailError, match="press Update the server"):  # a server from before does not know this button yet
        linked.plan("fly", {})


def test_what_you_say_in_the_chat(linked):
    assert linked.about_plan("gym every day at 6") == "Good: the gym every day at 6 PM, from now on."
    assert linked.plan()["habits"][0]["title"] == "Gym"
    asked = []
    real = linked._ask
    linked._ask = lambda *a, **k: asked.append(a[1]) or real(*a, **k)
    linked._plan_open = 0
    assert linked.about_plan("who won the match") == "" and linked.about_plan("play something") == "" and asked == []  # other things never leave for the server
    assert linked.about_plan("plan tomorrow").startswith("What do you want to get done tomorrow, sir?")
    assert linked.about_plan("chill day bro").startswith("Chill day it is") and asked == ["/api/plan"] * 2


def test_when_the_server_is_away_it_says_so_and_claims_nothing(linked):
    linked.wire.down = True
    assert linked.about_plan("plan tomorrow: gym").startswith("Your server does not answer right now") and linked.about_plan("hello") == ""
    assert linked.plan()["on"] is True and linked.plan()["away"] is True  # what it knows stays there


def test_just_opened_on_a_weak_line_it_shows_the_day_as_it_was(linked):
    linked.plan("chill", {"day": "tomorrow"})
    linked.hello()
    linked._plan, linked.wire.down, linked.cloud_problem = None, True, "XENIO Cloud cannot be reached right now"
    s = linked.plan()
    assert s["on"] is True and s["away"] is True and s["tomorrow"]["chill"] and "said" not in s and s["now"]
    linked.at.at += 86400  # the night passed, and it still does not answer: what was tomorrow is today
    after = linked.plan()
    assert after["today"] == s["tomorrow"] and after["today"]["chill"] and after["tomorrow"]["planned"] is False and after["tomorrow"]["day"] > after["today"]["day"]
    linked.at.at += 3 * 86400
    assert linked.plan()["today"]["planned"] is False  # days ago is nobody's today


def test_away_and_nothing_known_says_away(linked):
    linked._forget_seen()
    linked.wire.down = True
    assert linked.plan() == {"on": False, "why": "away"}


@pytest.mark.parametrize("text, today, ours", [("plan tomorrow: gym at 6", False, True), ("what's my plan", False, True), ("I'm running late", False, False), ("I'm running late", True, True), ("what's next", False, False),
                                               ("plan my trip to goa", True, False), ("make tomorrow a chill day", False, True), ("add walking to my daily routine", False, True), ("play my daily mix", True, False), ("remind me every day at 6 to run", True, False)])
def test_what_goes_to_the_server(text, today, ours):
    assert dayplan.about(text, today) is ours


def test_the_chat_answers_at_once_in_any_language(tmp_path):
    fast = FastPath(PathPolicy(workspace=tmp_path))
    fast.plan = lambda text: "Good." if "roz" in text else ""
    assert asyncio.run(fast.handle("gym roz shaam ko karna hai")).text == "Good."


def test_your_week_and_your_best_hours_from_the_pace_page():
    pace = {"started": True, "score": 62, "change": 4, "weeks": [{"from": "a", "solved": 5, "days": 4}, {"from": "b", "solved": 9, "days": 6}],
            "hours": [{"name": "morning", "sent": 10, "passed": 8}, {"name": "evening", "sent": 20, "passed": 9}, {"name": "night", "sent": 5, "passed": 5}, {"name": "afternoon", "sent": 2, "passed": 2}],
            "patterns": [{"title": "You come back quickly", "good": True}, {"title": "Sundays slip", "good": False}]}
    assert week_of(pace) == {"best": "morning", "week": {"solved": 9, "days": 6, "before": 5, "score": 62, "change": 4, "pattern": "Sundays slip"}}
    assert week_of({"started": False}) == {} and "best" not in week_of({"started": True, "weeks": [], "hours": pace["hours"][:1]})
