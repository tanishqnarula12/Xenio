"""Your day, planned the evening before (app/cloud/placing.py, dayplan.py, planning.py), and the Sunday review (week.py): how it is asked for, where things go, what happens when the day goes another way."""

from datetime import timedelta

import pytest

from app.cloud import placing
from app.cloud.service import Refused
from app.integrations.nabh import NabhError
from tests.test_evening import HOUR, NIGHT, evenings, pick_up, tomorrow
from tests.test_mail_cloud import NOON, iso
from tests.test_phone_app import phone  # noqa: F401 - fixture
from tests.test_phone_round import says
from tests.test_talk import me  # noqa: F401 - fixture

DAY = 86400
DSA = {"streak": 13, "done": True, "goal": 1, "today": 2, "day": "2026-12-23"}


def thing(title, minutes=60, at="", part="", kind="focus", must=False, id=""):
    return {"id": id, "title": title, "minutes": minutes, "at": at, "part": part, "kind": kind, "must": must}


def wish(c, *items, **more):
    c.model.says = {"about": True, "chill": False, "from": "", "until": "", "items": list(items), **more}


@pytest.fixture
def eve(phone):  # noqa: F811
    phone.ask("POST", "/api/mac", {"tz": "Asia/Kolkata", "brief_at": "", "tasks": [], "todo": [{"id": "7", "title": "Send the lab file", "due": ""}], "dsa": DSA, "finished_day": "2026-12-23"})
    phone.at.at = NIGHT - 60
    phone.got.clear()
    phone.store.put("habits_asked", ["gym"])  # tests/test_habits.py asks about it
    phone.calendar_items = phone.talk.calendar.items
    return phone


def plan_of(c, days=1):
    return c.talk.plan.get(c.talk.plan.today() + timedelta(days=days))


def at(c, days=1):
    return [(placing.clock(x["at"]), x["title"]) for x in plan_of(c, days)["items"] if x["state"] == "open"]


def go_to(c, hour, day=1):
    c.at.at = NOON + day * DAY + (hour - 12) * HOUR


@pytest.fixture
def planned(eve):
    """It is 8:00 on the day after, and it was planned."""
    wish(eve, thing("Finish the assignment", 90), thing("Gym", 60, at="18:00", kind="move"), thing("Call the bank", 20, kind="light"))
    eve.say("plan tomorrow: the assignment, gym at 6 and call the bank, no dsa")
    go_to(eve, 8)
    eve.got.clear()
    return eve


# ---- where things go ----

def it(title, minutes=60, at=None, part="", kind="focus", must=False):
    return {"id": title, "title": title, "minutes": minutes, "at": at, "fixed": at is not None, "part": part, "kind": kind, "must": must}


def spots(placed):
    return {x["title"] + str((x.get("piece") or [""])[0]): placing.clock(x["at"]) for x in placed}


def test_hard_things_come_first_and_nothing_runs_into_anything():
    busy = [(10 * 60, 11 * 60), (15 * 60, 16 * 60)]
    placed, left = placing.arrange([it("Mom", 20, kind="light"), it("Essay", 180), it("Gym", 60, at=18 * 60, kind="move"), it("Doctor", 30, at=12 * 60, kind="people")], busy)
    assert left == [] and spots(placed)["Doctor"] == "12 PM" and spots(placed)["Gym"] == "6 PM"
    taken = sorted([*busy, *placing.MEALS, *((x["at"], x["at"] + x["minutes"]) for x in placed)])
    assert all(a[1] <= b[0] for a, b in zip(taken, taken[1:]))
    essay = [x for x in placed if x.get("whole") == "Essay"]
    assert [x["piece"][0] for x in essay] == [1, 2, 3, 4] and [x["at"] for x in essay] == sorted(x["at"] for x in essay) and sum(x["minutes"] for x in essay) == 180
    assert placing.whole(placed)[0]["minutes"] in (20, 30, 60, 180) and next(x for x in placing.whole(placed) if x["id"] == "Essay")["minutes"] == 180


def test_what_does_not_fit_is_said_and_what_must_be_done_goes_first():
    placed, left = placing.place(placing.split([it("A", 240), it("B", 240), it("C", 90, must=True)]), [(9 * 60, 13 * 60)])
    assert "C" in spots(placed) and {x.get("whole") for x in left} & {"A", "B"}


def test_your_best_hours_and_your_words_decide():
    assert spots(placing.place([it("Essay")], [], best="evening")[0])["Essay"] == "5 PM"
    assert spots(placing.place([it("Walk", part="morning", kind="move")], [])[0])["Walk"] == "6 AM"
    assert spots(placing.place([it("Read", part="night")], [])[0])["Read"] == "8:45 PM"


def test_a_plain_list_is_understood_without_a_model():
    got = placing.cut("so tomorrow i want to finish my assignment for two hours, gym at 6 and then call mom, study os in the evening for 90 minutes")
    assert [(x["title"], x["minutes"], x["at"], x["part"], x["kind"]) for x in got] == [("Finish my assignment", 120, None, "", "focus"), ("Gym", 60, 1080, "", "move"), ("Call mom", 20, None, "", "light"), ("Study os", 90, None, "evening", "focus")]


@pytest.mark.parametrize("minutes, said", [(30, "half an hour"), (45, "45 minutes"), (60, "an hour"), (90, "an hour and a half"), (120, "2 hours"), (135, "2 hours and 15 minutes")])
def test_how_long_in_words(minutes, said):
    assert placing.long(minutes) == said


# ---- in the evening call ----

def test_the_evening_call_asks_plans_and_wakes_you_for_it(eve):
    tomorrow(eve, "Mentor call", 11)
    said = pick_up(eve, evenings(eve)[0])
    assert said["text"].endswith("Nothing waits for you tonight. What do you want to get done tomorrow, sir? Tell me everything in one go, or say chill day.") and said["long"] is True
    assert eve.ask("GET", "/api/talk", {})["messages"][-1]["ask"] == {"id": said["ask"]["id"], "text": "What do you want to get done tomorrow?", "yes": "You decide", "no": "Chill day"}
    wish(eve, thing("One DSA problem", 45, id="p1"), thing("Finish my assignment", 90, must=True), thing("Gym", 60, at="18:00", kind="move"))
    text, end = says(eve, "finish my assignment and gym at 6")
    assert text == "Okay, sir. At 9 AM finish your assignment for an hour and a half, at 12:15 PM one DSA problem for 45 minutes and at 6 PM gym for an hour. Shall I wake you with a call at 8 AM?"
    assert end["messages"][-1]["did"] == ["Tomorrow: planned"] and "Mentor call" in eve.model.asked[-1][0]["content"]
    assert says(eve, "yes")[0] == "Good, I call you tomorrow at 8 AM. That was everything for today. Sleep well. Shall I hang up, sir?"
    assert [r["text"] for r in eve.watch.reminders() if r.get("call")] == ["Time to get up. Your plan begins with finish your assignment, which is at 9 AM."]


@pytest.mark.parametrize("words", ["nothing", "chill day bro", "no it's a chill day", "nothing much", "I want to chill"])
def test_a_chill_day_needs_no_model_and_no_second_question(eve, words):
    pick_up(eve, evenings(eve)[0])
    text, end = says(eve, words)
    assert text.startswith("Chill day it is, sir. I stay quiet. One small problem keeps your DSA streak. That was everything") and end["messages"][-1]["did"] == ["Tomorrow: a chill day"]
    assert text.endswith("That was everything for today. Sleep well. Shall I hang up, sir?") and plan_of(eve)["chill"] and not eve.model.asked


def test_you_change_it_until_it_fits(eve):
    pick_up(eve, evenings(eve)[0])
    wish(eve, thing("Assignment", 90), thing("Gym", 60, at="18:00", kind="move"), thing("Buy milk", 20, kind="light"))
    says(eve, "assignment, gym at 6, buy milk, no dsa")
    assert [t for _, t in at(eve)] == ["Assignment", "Buy milk", "Gym"]
    wish(eve, thing("Assignment", 90, id="p1"), thing("Gym", 60, at="07:00", kind="move", id="p3"))
    text, _ = says(eve, "no milk, and the gym at seven in the morning")
    assert "Buy milk is out." in text and text.endswith("Shall I wake you with a call at 6 AM?") and at(eve) == [("7 AM", "Gym"), ("9 AM", "Assignment")]
    wish(eve, thing("Gym", 60, at="07:00", kind="move", id="p1"))
    assert "Assignment is out." in says(eve, "take the assignment out")[0]
    assert at(eve) == [("7 AM", "Gym")]


def test_another_question_in_between_does_not_lose_it(eve):
    pick_up(eve, evenings(eve)[0])
    eve.model.says = {"about": False}
    assert says(eve, "what is the weather like there?", "It is cold, sir.")[0] == "It is cold, sir. So, what do you want to get done tomorrow, sir? Tell me everything in one go, or say chill day."
    assert says(eve, "next")[0].startswith("Okay. That was everything") and plan_of(eve) is None


def test_silence_plans_nothing(eve):
    pick_up(eve, evenings(eve)[0])
    eve.ask("POST", "/api/talk/quiet", {})
    assert eve.ask("POST", "/api/talk/quiet", {})["bye"] is True and plan_of(eve) is None


def test_you_decide_takes_what_waits(eve):
    pick_up(eve, evenings(eve)[0])
    text, _ = says(eve, "you decide")
    assert "one DSA problem" in text and "send the lab file" in text and not eve.model.asked


def test_without_a_model_a_plain_list_still_works(eve):
    pick_up(eve, evenings(eve)[0])
    eve.model.says = NabhError("provider", "down")
    text, _ = says(eve, "gym at 6 and call mom")
    assert "at 6 PM gym for an hour" in text and "call mom" in text


def test_it_does_not_ask_twice_or_when_you_do_not_want_it(eve):
    eve.say("tomorrow is a chill day")
    assert "It is your chill day." in pick_up(eve, evenings(eve)[0])["text"] and "get done tomorrow" not in eve.ask("GET", "/api/talk", {})["messages"][-1]["text"]
    assert eve.ask("POST", "/api/evening", {"plan": False})["plan"] is False
    eve.at.at = NIGHT + 2 * DAY - 60
    assert "get done" not in pick_up(eve, evenings(eve)[0])["text"]


def test_what_stayed_open_comes_along(planned):
    planned.say("done with the assignment")
    go_to(planned, 21.6)
    planned.watch.hello({"tz": "Asia/Kolkata", "brief_at": "", "dsa": DSA | {"day": "2026-12-24"}, "finished_day": "2026-12-24", "todo": []})
    planned.at.at += 200
    text = planned.talk.preview([{"n": 999, "tag": "evening", "title": "", "body": "", "at": planned.at.at}])
    assert "You did 1 of the 3 things that you planned. " in text and "Still open in your plan: call the bank and gym. Did you do both, or only one?" in text
    pick_up(planned, evenings(planned)[0])
    assert "I take along what is open: call the bank and gym. What do you want to get done tomorrow, sir?" in says(planned, "neither of them")[0]  # tests/test_ticked.py
    planned.say("tomorrow is a chill day")
    go_to(planned, 21.6, 2)
    assert [x["title"] for x in planned.talk.plan.carried(planned.talk.plan.next_day())] == ["Call the bank", "Gym"]  # a chill day forgets nothing


# ---- the day itself ----

def test_only_what_has_your_time_gets_a_note_and_that_is_silent(planned):
    assert at(planned, 0) == [("9 AM", "Finish the assignment"), ("12 PM", "Call the bank"), ("6 PM", "Gym")]
    for hour in (9.01, 12.01):
        go_to(planned, hour)
        planned.step()
    assert planned.got == []  # those times are mine, not yours: they stand on the page
    go_to(planned, 18.01)
    planned.step()
    planned.step()
    note, = planned.got
    assert note["title"] == "Now: Gym" and note["body"] == "Until 7 PM. It is the last one for today. Is this done: call the bank?" and note["page"] == "plan" and note["quiet"] is True and not note["call"]
    assert [(a["label"], a["op"]) for a in note["acts"]] == [("Done", "plan_done"), ("Not now", "plan_later")]
    assert planned.ask("POST", "/api/plan", {"op": "done", "id": note["acts"][0]["id"]})["said"].startswith("Done: gym.")


def test_notes_stop_when_nobody_answers_them(eve):
    wish(eve, *[thing(f"Thing {i}", 20, at=f"{9 + i:02d}:00", kind="light") for i in range(7)])
    eve.say("plan tomorrow: seven things, no dsa")
    eve.got.clear()
    for i in range(7):
        go_to(eve, 9.01 + i)
        eve.step()
        if i == 4:
            eve.say("what now")
    assert [n["title"] for n in eve.got] == ["Now: Thing 0", "Now: Thing 1", "Now: Thing 5", "Now: Thing 6"]


def test_no_notes_at_all_when_you_do_not_want_them(planned):
    planned.ask("POST", "/api/evening", {"nudge": False})
    go_to(planned, 18.01)
    planned.step()
    assert planned.got == []


def test_it_stops_asking_when_you_let_it_pass(eve):
    said = []
    for day in range(5):
        eve.at.at = NIGHT + day * DAY - 60
        eve.store.put("evening", {"on": True, "at": "21:30", "week": False})
        eve.watch.hello({"tz": "Asia/Kolkata", "brief_at": "", "dsa": DSA, "todo": []})
        eve.at.at += 1
        said.append("get done tomorrow" in pick_up(eve, evenings(eve, 10)[0])["text"])
    assert said == [True, True, True, False, False]
    assert eve.say("plan tomorrow")["text"].startswith("What do you want to get done tomorrow")  # it is there when you want it


def test_done_says_what_is_next(planned):
    go_to(planned, 9.5)
    assert planned.say("done with the assignment")["text"] == "Done: finish the assignment. You are an hour ahead. Next, at 12 PM call the bank."


def test_you_are_late_and_the_day_is_put_again(planned):
    go_to(planned, 11)
    m = planned.say("I just woke up")
    assert m["text"].startswith("No problem, sir. Now it goes like this: at 11:15 AM finish the assignment for an hour and a half") and "at 6 PM gym" in m["text"]
    assert m["did"] == ["The rest of today is put again"]
    go_to(planned, 20)
    text = planned.say("I am running late")["text"]
    assert "goes to tomorrow" in text or "go to tomorrow" in text


def test_longer_later_and_another_time(planned):
    go_to(planned, 9.5)
    assert planned.say("I need more time")["text"] == "Okay, until 10:45 AM."
    assert planned.say("move the call to 11")["text"] != "" and ("11 AM", "Call the bank") in at(planned, 0)
    assert planned.say("do the bank later")["did"] == ["Call the bank: later"] and ("11 AM", "Call the bank") not in at(planned, 0)
    assert "goes to tomorrow" in planned.say("move the gym to tomorrow")["text"] and "Gym" not in [t for _, t in at(planned, 0)]


def test_tired_is_a_question_and_then_a_lighter_day(planned):
    m = planned.say("I'm so tired today")
    assert m["text"] == "Then let us make today lighter: I would move finish the assignment and call the bank to tomorrow and keep only gym. Shall I?" and m["ask"]["yes"] == "Yes, lighter"
    assert planned.say("no")["text"] == "Okay, it stays as it is." and len(at(planned, 0)) == 3
    planned.say("make today easier")
    assert "wait until tomorrow" in planned.say("yes")["text"] and [t for _, t in at(planned, 0)] == ["Gym"]


def test_what_now_and_a_free_hour(planned):
    assert planned.say("what's next?")["text"] == "Next, at 9 AM finish the assignment for an hour and a half."
    go_to(planned, 9.5)
    assert planned.say("what now")["text"] == "By your plan, finish the assignment, for an hour more. Next, at 12 PM call the bank."
    assert planned.say("I have half an hour")["text"].startswith("Take call the bank: it needs 20 minutes")
    assert planned.say("what is my plan")["text"].startswith("At 9 AM finish the assignment")


def test_what_the_mac_saw_is_ticked_off(eve):
    eve.say("tomorrow is a chill day")
    eve.say("plan tomorrow")
    wish(eve, thing("Send the lab file", 30, id="t1", kind="light"), thing("One DSA problem", 45, id="p1"))
    eve.say("send the lab file")
    go_to(eve, 13)
    eve.ask("POST", "/api/mac", {"tz": "Asia/Kolkata", "brief_at": "", "dsa": DSA | {"day": "2026-12-24"}, "finished": ["Send the lab file"], "finished_day": "2026-12-24", "todo": []})
    eve.step()
    assert at(eve, 0) == [] and eve.talk.plan.how_it_went() == "You did all 2 things that you planned."


def test_a_chill_day_is_quiet_but_not_deaf(eve):
    eve.say("tomorrow is a chill day")
    go_to(eve, 12)
    eve.got.clear()
    eve.tell("3 letters went out", "To Acme", tag="outreach")
    assert eve.got == []
    eve.tell("Your exam", "It is moved", tag="mail-x1")
    eve.tell("Reminder", "Take the ID card", urgent=True, tag="rem-1")
    assert [n["title"] for n in eve.got] == ["Your exam", "Reminder"]
    assert eve.say("what now")["text"] == "Nothing, sir. It is your chill day."
    assert "It is your chill day: nothing is planned." in eve.watch.brief(eve.room.state()["digest"])["lines"]


def test_the_morning_tells_the_plan(planned):
    assert planned.watch.brief(planned.room.state()["digest"])["lines"][0] == "You planned 3 things: at 9 AM finish the assignment for an hour and a half, then call the bank and 1 more."
    assert [(x["title"], x["what"]) for x in planned.phones.glance(False)["next"]][:1] == [("Finish the assignment", "plan")]


# ---- the page ----

def test_the_page_shows_and_changes_it(planned):
    s = planned.ask("GET", "/api/plan", {})
    assert [x["title"] for x in s["today"]["items"]] == ["Finish the assignment", "Call the bank", "Gym"] and s["today"]["planned"] and not s["tomorrow"]["planned"]
    assert [(t["title"], t["planned"]) for t in s["todo"]] == [("Send the lab file", False)] and len(s["week"]) == 7 and s["week"][-1]["all"] == 3
    x = s["today"]["items"][0]["id"]
    assert planned.ask("POST", "/api/plan", {"op": "done", "id": x})["today"]["items"][0]["state"] == "done"
    assert planned.ask("POST", "/api/plan", {"op": "undo", "id": x})["today"]["items"][0]["state"] == "open"
    assert planned.ask("POST", "/api/plan", {"op": "chill", "day": s["tomorrow"]["day"]})["tomorrow"]["chill"] is True
    s = planned.ask("POST", "/api/plan", {"op": "todo_add", "title": "Buy a charger"})
    assert [t["title"] for t in s["todo"]] == ["Send the lab file", "Buy a charger"]
    assert [t["title"] for t in planned.ask("POST", "/api/plan", {"op": "todo_done", "id": "7"})["todo"]] == ["Buy a charger"]
    for bad in ({"op": "fly"}, {"op": "done", "id": "nope"}, {"op": "tell", "text": " "}):
        with pytest.raises(Refused):
            planned.ask("POST", "/api/plan", bad)


def test_a_wild_answer_of_the_model_does_no_harm(eve):
    eve.model.says = {"about": True, "chill": "yes", "from": "late", "until": 7, "items": ["x", None, {"title": ""}, {"title": "Gym", "minutes": "many", "at": "99:99", "kind": "??", "part": "noon", "id": "p99"}, {"title": "Gym"}, {"id": "t9", "title": "Read", "minutes": -5}]}
    eve.say("plan tomorrow: gym and read, no dsa")
    assert sorted(t for _, t in at(eve)) == ["Gym", "Read"] and all(10 <= x["minutes"] <= 600 for x in plan_of(eve)["items"])


def test_two_long_evenings_do_not_mix_up_the_days(eve):
    eve.at.at = NOON + 13 * HOUR  # one in the night: "tomorrow" is the day that has just begun
    assert eve.talk.plan.day_of("tomorrow") == eve.talk.plan.today()


# ---- the Sunday review ----

SUNDAY = NIGHT + 4 * DAY


@pytest.fixture
def sunday(eve):
    wish(eve, thing("Assignment", 60), thing("Gym", 60, at="18:00", kind="move"))
    eve.say("plan tomorrow: assignment and gym at 6, no dsa")
    go_to(eve, 11)
    eve.say("done with the assignment")
    eve.at.at = SUNDAY - 60
    eve.ask("POST", "/api/mac", {"tz": "Asia/Kolkata", "brief_at": "", "todo": [], "finished": [], "finished_day": "2026-12-27", "finished_week": 6,
                                 "dsa": DSA | {"day": "2026-12-27", "week": {"solved": 9, "days": 5, "before": 6, "score": 72, "change": 4, "pattern": "Mondays slip"}}})
    eve.at.at += 1
    eve.got.clear()
    return eve


def test_the_sunday_call_tells_the_week_and_asks_for_a_goal(sunday):
    sunday.calendar_items.append({"id": "i", "title": "Interview with Acme", "start": iso(SUNDAY + 1.5 * DAY), "end": iso(SUNDAY + 1.5 * DAY + HOUR)})
    sunday.at.at += 200
    note, = evenings(sunday)
    assert note["title"] == "Your week"
    text = pick_up(sunday, note)["text"]
    assert ("Here is your week. You solved 9 DSA problems on 5 days, 3 more than the week before. Your streak stands at 13 days. Your discipline is 72 of 100, up 4. One pattern: Mondays slip. "
            "You planned 1 day and did 1 of 2 things. You ticked off 6 things on your list.") in text
    assert "Next week has 1 thing in your calendar: Interview with Acme on Tuesday at 9:30 AM." in text
    assert text.endswith("What is the one thing for next week, sir?") and len(text.split()) < 300
    text, end = says(sunday, "I want to finish all graph problems")
    assert text == "Good: finish all graph problems. I take along what is open: gym. What do you want to get done tomorrow, sir? Tell me everything in one go, or say chill day."
    assert end["messages"][-1]["did"] == ["Your goal for the week: Finish all graph problems"]
    assert sunday.ask("GET", "/api/plan", {})["goal"]["text"] == "Finish all graph problems"
    says(sunday, "chill day")
    sunday.at.at = SUNDAY + 7 * DAY
    assert "Last week you wanted this: finish all graph problems. What is the one thing for next week, sir?" in sunday.talk.preview([{"n": 999, "tag": "evening", "title": "", "body": "", "at": sunday.at.at}])


def test_the_week_can_be_asked_for_and_switched_off(sunday):
    assert "You solved 9 DSA problems" in sunday.say("how was my week?")["text"]
    sunday.ask("POST", "/api/evening", {"on": False})
    assert len(evenings(sunday)) == 1  # the review comes all the same
    sunday.at.at += 7 * DAY
    sunday.ask("POST", "/api/evening", {"week": False})
    assert evenings(sunday, 90) == []


def test_no_goal_is_fine_too(sunday):
    pick_up(sunday, evenings(sunday, 10)[0])
    assert says(sunday, "no")[0].startswith("Okay, no goal. ")


# ---- 2026-12-26: "it just added morning jog ... i can not update or delete anything" ----

JOG = "morning jog at 8 am and im gonna start studying system design and basic of nlp"


def dump(c):
    wish(c, thing("Morning jog", 30, at="08:00", kind="move") | {"often": True}, thing("Start studying system design", 60) | {"often": True}, thing("Basics of NLP", 45) | {"often": True})


def page(c, op, day=0, **more):
    return c.ask("POST", "/api/plan", {"op": op, "day": (c.talk.plan.today() + timedelta(days=day)).isoformat(), **more})


def ids(c, days=1):
    return {x["title"]: x["id"] for x in plan_of(c, days)["items"]}


def test_a_day_written_before_midnight_is_tomorrows_and_nothing_gets_lost(eve):
    go_to(eve, 23.9, 0)
    dump(eve)
    got = page(eve, "tell", text=JOG)
    assert [t for _, t in at(eve)] == ["Morning jog", "Study system design", "Basics of NLP", "One DSA problem"] and at(eve)[0][0] == "8 AM"
    assert "8 AM is over for today, so I planned this for tomorrow." in got["said"] and got["day"] == got["tomorrow"]["day"] and plan_of(eve, 0) is None
    assert not [t for t in got["todo"] if "NLP" in t["title"] or "design" in t["title"]]


def test_without_a_time_a_late_evening_means_tomorrow_unless_you_say_today(eve):
    go_to(eve, 22.5, 0)
    wish(eve, thing("Essay", 90), thing("Maths", 60))
    assert "Today is nearly over" in page(eve, "tell", text="essay and maths")["said"] and len(at(eve)) == 3
    wish(eve, thing("Call mom", 10, kind="light"))
    assert page(eve, "tell", text="call mom today")["day"] == eve.talk.plan.today().isoformat() and [t for _, t in at(eve, 0)][-1] == "Call mom"


def test_a_time_that_is_over_with_today_in_your_words_gets_the_next_gap(eve):
    go_to(eve, 14, 0)
    wish(eve, thing("Jog", 30, at="08:00", kind="move"))
    page(eve, "tell", text="jog at 8 am today, i missed it")
    assert next(x for x in plan_of(eve, 0)["items"] if x["title"] == "Jog")["at"] > 14 * 60


def test_your_words_name_the_day_and_not_the_page(eve):
    wish(eve, thing("Essay", 60))
    assert page(eve, "tell", day=0, text="tomorrow i write the essay")["day"] == (eve.talk.plan.today() + timedelta(days=1)).isoformat()


def test_tomorrows_things_can_be_changed_deleted_and_brought_back(planned):
    go_to(planned, 21, 0)
    page(planned, "edit", 1, id=ids(planned)["Finish the assignment"], at="16:30", minutes=120, title="Finish the OS assignment")
    assert ("4:30 PM", "Finish the OS assignment") in at(planned)
    said = page(planned, "edit", 1, id=ids(planned)["Call the bank"], at="17:00")["said"]
    assert "runs into" in said
    got = page(planned, "remove", 1, id=ids(planned)["Gym"])
    assert got["said"] == "Gym is out." and got["undo"] and "Gym" not in ids(planned)
    page(planned, "restore", 1)
    assert ("6 PM", "Gym") in at(planned)
    page(planned, "other_day", 1, id=ids(planned)["Call the bank"])
    assert "Call the bank" not in ids(planned) and "Call the bank" in ids(planned, 0)


def test_what_you_change_pushes_only_what_is_in_its_way(planned):
    before = dict((t, a) for a, t in at(planned, 0))
    page(planned, "edit", id=ids(planned, 0)["Gym"], at="09:00")
    after = dict((t, a) for a, t in at(planned, 0))
    assert after["Gym"] == "9 AM" and after["Finish the assignment"] != before["Finish the assignment"] and after["Call the bank"] == before["Call the bank"]
    with pytest.raises(Refused):
        page(planned, "edit", id=ids(planned, 0)["Gym"], at="06:00")


@pytest.mark.parametrize("text, out", [("remove the gym", "Gym"), ("no gym", "Gym"), ("delete call the bank from my plan", "Call the bank"), ("cancel gym today please", "Gym")])
def test_taking_something_out_in_words_asks_no_model(planned, text, out):
    planned.model.says = NabhError("provider", "down")
    got = page(planned, "tell", text=text)
    assert out not in ids(planned, 0) and len(ids(planned, 0)) == 2 and got["undo"]


def test_another_time_in_words_asks_no_model_either(planned):
    planned.model.says = NabhError("provider", "down")
    page(planned, "tell", text="gym at 7 pm")
    assert ("7 PM", "Gym") in at(planned, 0) and len(ids(planned, 0)) == 3
    page(planned, "tell", text="remove the swimming")
    assert len(ids(planned, 0)) == 3  # nothing like it is there, and it is no new thing called "remove the swimming"


def test_then_and_after_that_keep_your_order(eve):
    wish(eve, thing("Wake up", 10, at="07:00", kind="light"), thing("Gym", 60, kind="move") | {"then": True}, thing("College", 240, at="09:00"), thing("Sleep a bit", 45, kind="light") | {"then": True}, thing("Project", 90) | {"then": True})
    eve.say("plan tomorrow: i wake up at 7 then gym, college from 9 to 1, after that sleep a bit and then the project, no dsa")
    assert [t for _, t in at(eve)] == ["Gym", "College", "Sleep a bit", "Project"] and at(eve)[0][0] == "7 AM"


def test_a_change_keeps_what_the_model_left_out(eve):
    wish(eve, thing("NLP", 45, part="evening"), thing("Essay", 60))
    page(eve, "tell", day=1, text="nlp in the evening and the essay")
    order = [t for _, t in at(eve)]
    wish(eve, *(thing(t, 0, id=f"p{order.index(t) + 1}") for t in order), thing("Dinner", 60, at="20:30", kind="people"))
    page(eve, "tell", day=1, text="add dinner at 8 30")
    nlp = next(x for x in plan_of(eve)["items"] if x["title"] == "NLP")
    assert nlp["at"] >= 17 * 60 and nlp["minutes"] == 45


def test_the_page_asks_once_what_is_for_every_day_and_you_choose(eve):
    dump(eve)
    got = page(eve, "tell", day=1, text=JOG)
    assert got["ask"] == ["your morning jog", "study system design", "basics of NLP"]
    got = page(eve, "habit_yes", which=[0, 1])
    assert [h["title"] for h in got["habits"]] == ["Morning jog", "Study system design"] and got["ask"] == []
    dump(eve)
    assert page(eve, "tell", day=1, text=JOG)["ask"] == []


def test_something_without_a_day_gets_one_or_goes(eve):
    page(eve, "todo_plan", 1, id="7")
    assert "Send the lab file" in ids(eve)
    assert not [t for t in page(eve, "todo_drop", id="7")["todo"]] and not eve.store.get("finished", [])


@pytest.mark.parametrize("text, is_", [(JOG, True), ("gym at 6 then i want to study maths and call mom", True), ("kal subah gym aur phir 9 baje study dsa at 9", True), ("remind me to go to the gym at 6 and study", False),
                                       ("write a function and study the code at 5", False), ("i went to the gym at 6 and studied maths", False), ("what should i study at 6, maths or physics?", False), ("play some music", False)])
def test_it_hears_when_somebody_tells_their_day(text, is_):
    from app.cloud.dayplan import is_day

    assert is_day(text) is is_


def test_in_the_talk_it_is_a_plan_and_no_reminder(eve):
    dump(eve)
    eve.say(JOG)
    assert len(at(eve)) == 4 and not eve.store.get("own_reminders", [])


def test_what_goes_to_tomorrow_arrives_in_a_plan_that_is_there(planned):
    wish(planned, thing("Essay", 60))
    page(planned, "tell", day=1, text="essay tomorrow")
    page(planned, "skip", id=ids(planned, 0)["Call the bank"])
    assert "Call the bank" in ids(planned, 1)
