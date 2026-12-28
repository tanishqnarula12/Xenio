"""What you got done, asked in the evening call (app/cloud/ticked.py, planning.py, dayplan.py). The user, 2026-12-26: "in the evening call xenio can ask that have i done what i asked for and mark as done or not done automatically"."""

import pytest

from app.cloud import ticked
from tests.test_dayplan import at, eve, go_to, plan_of, planned, thing, wish  # noqa: F401 - fixtures
from tests.test_evening import evenings, pick_up
from tests.test_phone_app import phone  # noqa: F401 - fixture
from tests.test_phone_round import says
from tests.test_talk import me  # noqa: F401 - fixture

THINGS = ["Finish the assignment", "Gym", "Call the bank"]


def put(got):
    return None if got is None else "".join("+-~"[k] + str(i) for k, side in enumerate((got.done, got.not_, got.later)) for i in sorted(side)) + ("" if got.sure else "?")


@pytest.mark.parametrize("said, want", [
    ("yes", "+0+1+2"), ("yeah bro i did everything", "+0+1+2"), ("sab ho gaya", "+0+1+2"), ("i've done it all", "+0+1+2"), ("none", "-0-1-2"), ("not yet", "-0-1-2"), ("kuch bhi nahi kiya", "-0-1-2"), ("i did nothing today", "-0-1-2"),
    ("everything except the gym", "+0+2-1"), ("all but the gym", "+0+2-1"), ("sab ho gaya sirf gym nahi", "+0+2-1"), ("all done, just the bank is pending", "+0+1-2"),
    ("only the gym, that's all", "+1-0-2"), ("nothing except the gym", "+1-0-2"), ("no i only did the gym", "+1-0-2"), ("sirf gym", "+1-0-2"),
    ("i went to the gym and called the bank", "+1+2"), ("i did the gym but i couldn't finish the assignment", "+1-0"), ("gym ho gaya, assignment nahi hua", "+1-0"), ("gym nahi hua baaki sab ho gaya", "+0+2-1"), ("the first two", "+0+1"),
    ("i finished the assignment, the rest not", "+0-1-2"), ("assignment done, gym done, bank tomorrow", "+0+1-2"), ("i'll do the gym tonight", "~1"), ("i did not call the bank because the assignment took all day", "-2"),
    ("no", None), ("some of them", None), ("one of them", None), ("what is the weather tomorrow", None), ("play some music", None)])
def test_an_answer_is_read_without_a_model(said, want):
    assert put(ticked.read(said, THINGS)) == want
    assert ticked.some(said) is (said in ("no", "some of them", "one of them"))


@pytest.mark.parametrize("said", ["gym done bank not done assignment done", "gym yes bank no", "i worked out and called the bank", "yes everything is done, only not the gym", "sab kar liya gym ke alawa"])
def test_what_the_rules_are_not_sure_of_is_never_ticked_by_them(said):
    assert not ticked.read(said, THINGS).sure


@pytest.mark.parametrize("said, want", [("yes i went", "+0"), ("haan gaya tha", "+0"), ("no", "-0"), ("i skipped it", "-0"), ("no i forgot", "-0"), ("half of it", "-0"), ("i'll do it now", "~0"), ("yes i called mom", "+0?"), ("i was too tired", None)])
def test_with_one_thing_a_short_word_is_enough(said, want):
    assert put(ticked.read(said, ["Gym"])) == want


def test_the_model_can_name_nothing_that_was_not_asked():
    assert put(ticked.checked({"about": True, "done": [1, 9, True, "2"], "not_done": [3]}, 3)) == "+0-2"
    assert ticked.checked({"about": True, "done": [1], "not_done": [1]}, 3) is None and ticked.checked({"about": False, "done": [1]}, 3) is None and ticked.checked({"about": True, "done": "all"}, 3) is None


# ---- in the call ----

@pytest.fixture
def night(planned):  # noqa: F811
    go_to(planned, 21.49)
    planned.got.clear()
    return planned


def state(c):
    return {x["title"]: x["state"] for x in plan_of(c, 0)["items"]}


def test_it_asks_and_marks_the_day(night):
    said = pick_up(night, evenings(night)[0])
    assert "Still open in your plan: finish the assignment, call the bank and gym. Did you do them all, or only some?" in said["text"] and "Still open: " not in said["text"]
    assert (said["ask"]["yes"], said["ask"]["no"]) == ("All done", "None of it")
    text, end = says(night, "the gym and the bank, but not the assignment")
    assert text.startswith("Ticked: call the bank and gym. I take along what is open: finish the assignment. ")
    assert state(night) == {"Finish the assignment": "moved", "Call the bank": "done", "Gym": "done"} and end["messages"][-1]["did"] == ["Done: Call the bank, Gym", "Not today: Finish the assignment"]
    assert says(night, "wait, i did the assignment too")[0].startswith("Good, ticked: finish the assignment. So, what do you want to get done tomorrow")  # and the question comes again
    assert set(state(night).values()) == {"done"}
    says(night, "nothing")
    assert plan_of(night)["chill"] is True


def test_a_plain_no_is_asked_further_and_okay_ticks_nothing(night):
    pick_up(night, evenings(night)[0])
    assert says(night, "okay")[0].startswith("Okay. So, still open in your plan") and set(state(night).values()) == {"open"}
    assert says(night, "no")[0] == "Which ones did you do?"
    assert says(night, "none")[0].startswith("Okay, no problem. I take along what is open") and set(state(night).values()) == {"moved"}


def test_all_done_is_an_answer_and_not_the_end_of_the_call(night):
    pick_up(night, evenings(night)[0])
    text, end = says(night, "all done")
    assert text.startswith("Well done, sir. All 3 are ticked. What do you want") and not end.get("bye")


def test_all_done_bye_is_both(night):
    pick_up(night, evenings(night)[0])
    text, end = says(night, "all done, bye")
    assert text == "Well done, sir. All 3 are ticked. Talk to you soon, sir." and end["bye"] and set(state(night).values()) == {"done"}


def test_other_words_go_to_the_model_and_without_it_nothing_is_guessed(night):
    pick_up(night, evenings(night)[0])
    night.model.says = {"about": True, "done": [3], "not_done": [1]}
    assert says(night, "i worked out but the paper is only half way")[0].startswith("Ticked: gym. ")
    assert state(night) == {"Finish the assignment": "moved", "Call the bank": "open", "Gym": "done"}


def test_no_model_answers(night, monkeypatch):
    pick_up(night, evenings(night)[0])
    monkeypatch.setattr("app.cloud.planning.reader._ask", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("away")))
    assert says(night, "gym yes bank no")[0] == "I did not get that. Which ones did you do?"
    assert says(night, "gym yes bank no")[0].startswith("I could not follow that, so I leave it open.") and set(state(night).values()) == {"open"}


def test_something_else_in_between_is_done_and_the_question_comes_back(night):
    pick_up(night, evenings(night)[0])
    text, _ = says(night, "remind me to call mom at 10 tomorrow")
    assert "I'll remind you to call mom" in text and text.endswith("Did you do them all, or only some?") and set(state(night).values()) == {"open"}


def test_only_what_had_its_time_is_asked_for(planned):  # noqa: F811
    go_to(planned, 18.5)
    assert [x["title"] for x in planned.talk.plan.unsure()] == ["Finish the assignment", "Call the bank"]  # the gym goes on until seven
    planned.talk.plan.skip(next(x["id"] for x in plan_of(planned, 0)["items"] if x["title"] == "Call the bank"))
    assert [x["title"] for x in planned.talk.plan.unsure()] == ["Finish the assignment"]


def test_the_card_does_it_too(night):
    said = pick_up(night, evenings(night)[0])
    night.ask("POST", "/api/talk/answer", {"id": said["ask"]["id"], "yes": True})
    assert set(state(night).values()) == {"done"}


def test_it_goes_to_a_tomorrow_that_is_planned_already_and_comes_back_out(night):
    wish(night, thing("Dentist", 30, at="11:00", kind="people"))
    night.say("plan tomorrow: dentist at 11")
    pick_up(night, evenings(night)[0])
    assert "No problem, gym goes to tomorrow." in says(night, "i did all but the gym")[0]
    assert {"Gym", "Dentist"} <= {t for _, t in at(night)} and not {"Call the bank", "Finish the assignment"} & {t for _, t in at(night)}  # what is done is not done twice
    says(night, "sorry, i did the gym")
    assert "Gym" not in [t for _, t in at(night)] and state(night)["Gym"] == "done"


def test_it_stops_when_you_do_not_want_it(night):
    pick_up(night, evenings(night)[0])
    assert says(night, "don't ask me this every day")[0].startswith("Okay, I do not ask that any more.")
    assert night.talk.evening.settings()["ticks"] is False and not night.talk.plan.asks_back() and set(state(night).values()) == {"open"}


def test_three_evenings_without_an_answer_and_it_stops(night):
    night.store.put("ticks_asked", ["2026-12-21", "2026-12-22"])
    assert night.talk.plan.asks_back()
    night.store.put("ticks_asked", ["2026-12-21", "2026-12-22", "2026-12-23"])
    assert not night.talk.plan.asks_back() and "Did you do" not in pick_up(night, evenings(night)[0])["text"]
    night.ask("POST", "/api/evening", {"ticks": True})
    assert night.talk.plan.asks_back()


def test_a_note_on_the_screen_still_says_what_is_open(night):
    assert "Still open: finish the assignment, call the bank and gym." in evenings(night)[0]["body"]
