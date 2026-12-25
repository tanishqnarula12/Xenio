"""Things that you do every day (app/cloud/habits.py): how XENIO notices them, asks once, and what then stands in every plan."""

import pytest

from app.cloud import habits
from app.cloud.service import Refused
from app.integrations.nabh import NabhError
from tests.test_dayplan import DAY, DSA, NIGHT, at, eve, go_to, plan_of, thing, wish  # noqa: F401 - fixture
from tests.test_evening import evenings, pick_up
from tests.test_phone_app import phone  # noqa: F401 - fixture
from tests.test_phone_round import says
from tests.test_talk import me  # noqa: F401 - fixture


@pytest.fixture
def fit(eve):  # noqa: F811
    eve.store.put("habits_asked", [])
    eve.watch.hello({"tz": "Asia/Kolkata", "brief_at": "", "dsa": {}, "todo": []})
    return eve


def shown(c):
    return {h["title"]: h for h in c.ask("GET", "/api/plan", {})["habits"]}


@pytest.mark.parametrize("title, key", [("Gym", "gym"), ("Go to the gym", "gym"), ("Evening walk", "walk:evening"), ("a quick run", "run"), ("Read", "reading"), ("Read chapter 5", ""), ("Run the tests", ""),
                                        ("Walk the dog to the vet", ""), ("Running shoes", ""), ("Finish the assignment", "")])
def test_it_knows_what_people_do_again_and_again(title, key):
    assert habits.key(title) == key


@pytest.mark.parametrize("text, days", [("every day", habits.ALL), ("daily except sunday", [0, 1, 2, 3, 4, 5]), ("monday to friday", [0, 1, 2, 3, 4]), ("mondays and thursdays", [0, 3]), ("mon, wed, fri", [0, 2, 4]), ("on monday", None), ("tomorrow at six", None), ("weekends", [5, 6]), ("roz", habits.ALL)])
def test_which_days_you_mean(text, days):
    assert habits.days_of(text) == days


def test_one_day_alone_is_enough_when_it_was_asked():
    assert habits.days_of("only monday", loose=True) == [0] and habits.days_of("yes but not on sunday", loose=True) == [0, 1, 2, 3, 4, 5] and habits.days_of("okay", loose=True) is None


@pytest.mark.parametrize("text", ["remind me every day at 6 to go to the gym", "what do i do every day", "gym every day but I'm tired", "play gym music daily", "add milk to my list", "should i run every day?", "how many people walk every day", "send Sam a mail every day", "gym every day at 6 and call the bank"])
def test_other_sentences_are_left_alone(text):
    assert habits.wanted(text) is None


def test_the_evening_call_asks_once_and_then_it_is_there_every_day(fit):
    pick_up(fit, evenings(fit)[0])
    wish(fit, thing("Assignment", 90), thing("Gym", 60, at="18:00", kind="move"), thing("Evening walk", 30, kind="move", part="evening"))
    text, end = says(fit, "assignment, gym at 6 and an evening walk")
    assert text.endswith("Shall I put your evening walk and the gym in every day, sir?") and end["messages"][-1]["ask"]["yes"] == "Every day" and end["messages"][-1]["ask"]["no"] == "Only this time"
    text, end = says(fit, "yes")
    assert text.startswith("Good: your evening walk and the gym every day, from now on. Shall I wake you") and end["messages"][-1]["did"] == ["Your daily things"]
    assert [(h["title"], h["at"]) for h in fit.talk.plan.habits.all()] == [("Evening walk", None), ("Gym", 1080)] and [t for _, t in at(fit)].count("Gym") == 1
    go_to(fit, 20, 1)
    wish(fit, thing("Assignment", 60))  # a small model that forgets what stood there
    said = fit.say("plan tomorrow: assignment")["text"]
    assert "Shall" not in said and sorted(t for _, t in at(fit)) == ["Assignment", "Evening walk", "Gym"] and ("6 PM", "Gym") in at(fit)
    wish(fit, thing("Assignment", 60, id="p1"), thing("Evening walk", 30, id="p2"))
    assert "Gym is out." in fit.say("change my plan: no gym")["text"] and "Gym" not in [t for _, t in at(fit)] and "Gym" in shown(fit)


def test_only_on_some_days_and_no_is_final(fit):
    wish(fit, thing("Gym", 60, kind="move"))
    assert fit.say("plan tomorrow: gym")["text"].endswith("Shall I put the gym in every day, sir?")
    assert fit.say("only monday to friday")["text"] == "Good: the gym on weekdays, from now on."
    wish(fit, thing("Run", 30, kind="move"), thing("Gym", 60, id="p1"))
    assert fit.say("plan tomorrow: a run")["text"].endswith("Shall I put running in every day, sir?")
    assert fit.say("no")["text"] == "Okay, only this time."
    fit.say("tomorrow is a chill day")
    wish(fit, thing("Run", 30, kind="move"))
    assert "every day" not in fit.say("plan tomorrow: run")["text"] and list(shown(fit)) == ["Gym"]


def test_silence_makes_nothing_daily_and_it_does_not_ask_again(fit):
    wish(fit, thing("Yoga", 30, kind="move"))
    fit.say("plan tomorrow: yoga")
    assert not shown(fit)
    wish(fit, thing("Yoga", 30, id="p1"), thing("Shop", 30))
    assert "yoga in every day" not in fit.say("plan tomorrow: yoga and shopping")["text"] and not shown(fit)


def test_your_own_words_need_no_question(fit):
    assert fit.say("I go to the gym every day at 6")["text"] == "Good: the gym every day at 6 PM, from now on."
    assert fit.say("add walking to my daily routine in the morning")["text"] == "Good: walking every day in the morning, from now on."
    assert fit.say("what's my routine")["text"] == "Your daily things: the gym every day at 6 PM and walking every day in the morning."
    assert fit.say("gym every day at 7")["text"] == "Good: the gym every day at 7 AM, from now on." and len(shown(fit)) == 2  # another time, not a second gym
    assert fit.say("gym is not daily any more")["text"] == "Okay, the gym is not a daily thing any more." and list(shown(fit)) == ["Walking"]
    assert not fit.model.asked


def test_every_day_said_in_a_plan_with_and_without_a_model(fit):
    wish(fit, thing("Gym", 60, at="18:00", kind="move") | {"days": "daily"}, thing("Call the bank", 20, kind="light") | {"days": ""})
    assert fit.say("plan tomorrow: gym every day at 6 and call the bank")["text"].endswith("The gym is in it every day at 6 PM from now on.")
    fit.model.says = NabhError("provider", "down")
    assert "Yoga is in it every day from now on." in fit.say("plan tomorrow: yoga every day")["text"]
    assert list(shown(fit)) == ["Gym", "Yoga"]


def test_a_model_that_invents_every_day_changes_nothing(fit):
    fit.store.put("habits_asked", ["gym"])
    wish(fit, thing("Gym", 60, kind="move") | {"days": "daily"})
    fit.say("plan tomorrow: gym")
    assert not shown(fit)


def test_a_day_without_a_plan_still_has_them(fit):
    fit.say("gym every day at 6 pm")
    fit.store.put("plan_asked", ["2026-12-22"])
    go_to(fit, 4)
    fit.step()
    assert plan_of(fit, 0) is None
    go_to(fit, 7)
    fit.step()
    assert at(fit, 0) == [("6 PM", "Gym")] and fit.store.get("plan_asked") == ["2026-12-22"]
    assert fit.watch.brief(fit.room.state()["digest"])["lines"][0] == "As always: at 6 PM gym for an hour."
    wish(fit, thing("Gym", 60, id="p1"), thing("Essay", 60))
    fit.say("plan today: an essay")
    assert [t for _, t in at(fit, 0)] == ["Essay", "Gym"] and "alone" not in plan_of(fit, 0)


def test_what_is_open_from_before_is_not_lost_on_such_a_day(fit):
    wish(fit, thing("Essay", 60))
    fit.say("plan tomorrow: essay")
    fit.say("gym every day at 6 pm")
    go_to(fit, 9, 2)  # the day after was not planned
    fit.step()
    assert at(fit, 0) == [("6 PM", "Gym")] and [x["title"] for x in fit.talk.plan.carried(fit.talk.plan.next_day())] == ["Essay"]


def test_streaks_live_through_a_chill_day_and_end_with_a_missed_one(fit):
    fit.say("gym every day at 6 pm")
    for day in (1, 2, 4, 5):
        go_to(fit, 12, day)
        fit.step()
        said = fit.say("done with the gym")["text"]
        go_to(fit, 13, day)
        if day == 2:
            fit.say("tomorrow is a chill day")
    assert said.startswith("Done: gym, 4 in a row.") and shown(fit)["Gym"]["streak"] == 4
    assert [d["done"] for d in shown(fit)["Gym"]["week"]] == [False, False, True, True, False, True, True]
    go_to(fit, 9, 6)
    fit.step()
    assert shown(fit)["Gym"]["streak"] == 4  # today is not over
    go_to(fit, 9, 7)
    fit.step()
    assert shown(fit)["Gym"]["streak"] == 0


def test_not_today_is_not_tomorrow(fit):
    fit.say("gym every day at 6 pm")
    go_to(fit, 9)
    fit.step()
    x = plan_of(fit, 0)["items"][0]["id"]
    assert fit.ask("POST", "/api/plan", {"op": "skip", "id": x})["said"].startswith("Okay, not today: gym.")
    assert fit.talk.plan.carried(fit.talk.plan.next_day()) == []


def test_the_page_makes_changes_and_drops_them(fit):
    wish(fit, thing("Essay", 60))
    fit.say("plan tomorrow: essay")
    s = fit.ask("POST", "/api/plan", {"op": "habit_add", "text": "walk at 7 am on weekdays"})
    h = s["habits"][0]
    assert (h["title"], h["at"], h["days"], h["when"]) == ("Walk", 420, [0, 1, 2, 3, 4], "on weekdays at 7 AM") and ("7 AM", "Walk") in at(fit)
    s = fit.ask("POST", "/api/plan", {"op": "habit_change", "id": h["id"], "days": [0, 1, 2, 3, 4, 5, 6], "at": "08:00"})
    assert s["said"] == "Walking: every day at 8 AM." and ("8 AM", "Walk") in at(fit)
    s = fit.ask("POST", "/api/plan", {"op": "habit_drop", "id": h["id"]})
    assert s["habits"] == [] and [t for _, t in at(fit)] == ["Essay"]
    for bad in ({"op": "habit_add", "text": " "}, {"op": "habit_drop", "id": "x"}, {"op": "habit_change", "id": "x", "days": []}):
        with pytest.raises(Refused):
            fit.ask("POST", "/api/plan", bad)


def test_something_else_that_comes_again_is_asked_about_too(fit):
    for day in range(3):
        fit.at.at = NIGHT + day * DAY - 60
        wish(fit, thing("Guitar", 30, kind="light"))
        said = fit.say("plan tomorrow: guitar")["text"]
        assert said.endswith("Shall I put guitar in every day, sir?") is (day == 2)


# ---- from the chat of your Mac ----

def mac(c, text):
    out = c.ask("POST", "/api/plan", {"op": "say", "text": text})
    return out["said"], out["open"]


def test_the_mac_hands_over_what_you_say_there(fit):
    assert mac(fit, "plan tomorrow") == ("What do you want to get done tomorrow, sir? Tell me everything in one go, or say chill day.", True)
    wish(fit, thing("Essay", 60), thing("Gym", 60, at="18:00", kind="move"))
    said, more = mac(fit, "essay and gym at 6")
    assert said.endswith("Shall I put the gym in every day, sir?") and more
    assert mac(fit, "yes") == ("Good: the gym every day at 6 PM, from now on.", True)
    assert mac(fit, "who won the match")[0] == "" and fit.ask("GET", "/api/talk", {})["messages"] == []
    assert mac(fit, "what's my plan for tomorrow")[0].startswith("At 9 AM essay for an hour")
