"""A call ends when you say so, in whatever words (app/cloud/goodbye.py), and the phone is told to hang up."""

import pytest

from app.cloud.goodbye import agrees, over, says_goodbye
from tests.test_phone_round import phone, says  # noqa: F401 - phone is a fixture
from tests.test_mail_cloud import office  # noqa: F401
from tests.test_talk import me  # noqa: F401


@pytest.mark.parametrize("words", [
    "bye", "You can cut the call.", "you can hung up", "Hung up.", "okay that's it, cut the call", "No, nothing else, you can cut the call.", "Okay bro, cut the call, hang up.", "I said hang up.", "disconnect", "end the call please",
    "stop listening", "call kaat do", "phone rakh do", "rakhta hoon", "कॉल काट दो", "फोन रख दो", "I have to go", "gotta go", "we're done", "done for today", "that's all, thank you", "Okay, good night, bye.", "I'm going to sleep now, bye", "that's enough"])
def test_a_goodbye_in_your_words(words):
    assert over(words) == ""


@pytest.mark.parametrize("words", [
    "don't hang up", "wait, don't cut the call", "did you cut the call?", "why did you hang up", "I have to go to Delhi tomorrow", "I am done with the DSA problem", "that's all I finished today", "cut the call with Priya at five", "stop the campaign",
    "okay", "thank you", "no", "send it", "what is left", "nothing works today", "before you hang up tell me the weather", "I'll go to the gym at six", "leave it in the calendar", ""])
def test_what_is_no_goodbye(words):
    assert over(words) is None


def test_what_you_ask_before_it_is_done_first():
    assert over("send it and cut the call") == "send it" and over("remind me at 8 to call mom and then hang up") == "remind me at 8 to call mom"


def test_done_ends_an_answer_in_a_practice_not_the_call():
    assert over("I'm done", practising=True) is None and over("that's it", practising=True) is None and over("cut the call", practising=True) == ""


def test_a_yes_to_hanging_up():
    assert all(agrees(x) for x in ("yes", "yes you can", "Thank you.", "sure thanks", "you can hung up", "ok bye"))
    assert not any(agrees(x) for x in ("no", "no wait", "yes but first tell me the weather", "one more thing", "not yet"))
    assert says_goodbye("Okay sir, good night!") and not says_goodbye("Good night is at ten. What else?")


@pytest.mark.parametrize("words", ["you can hung up now", "okay that's it, cut the call", "call kaat do"])
def test_the_phone_hangs_up_at_once_and_asks_nothing(phone, words):  # noqa: F811
    phone.ask("POST", "/api/talk/call", {})
    text, end = says(phone, words)
    assert end.get("bye") is True and "?" not in text and end["messages"][-1]["ask"] is None


def test_a_wish_first_then_it_hangs_up(phone):  # noqa: F811
    phone.ask("POST", "/api/talk/call", {})
    text, end = says(phone, "remind me to call mom in 20 minutes and then cut the call")
    assert end.get("bye") is True and "remind you" in text and "?" not in text and any("call mom" in d.lower() for d in end["messages"][-1]["did"])


def test_the_model_can_hang_up_and_its_own_goodbye_is_one(phone):  # noqa: F811
    phone.ask("POST", "/api/talk/call", {})
    _text, end = says(phone, "alright my friend let us close this conversation here", [("hang_up", {})], "Okay sir.")
    assert end.get("bye") is True
    phone.ask("POST", "/api/talk/call", {})
    _text, end = says(phone, "alright my friend it was lovely", "Sleep well, sir. Good night!")
    assert end.get("bye") is True


def test_on_the_page_there_is_nothing_to_hang_up(phone):  # noqa: F811
    phone.model.plan, phone.model.seen = ["Okay."], []
    turn = phone.talk.say("so tell me something nice about jaipur")
    end = list(phone.talk.follow(turn))[-1]
    assert not end.get("bye") and "hang_up" not in str(phone.model.seen[0].get("tools"))
