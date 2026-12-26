"""Your chats on your phone while the Mac is off: the server's copy (app/cloud/chats.py), what the Mac brings, and going on with one."""

import pytest

from app.cloud import chats
from app.cloud.chats import Chats, bring
from app.ui.history import ChatHistory
from tests.test_talk import me  # noqa: F401 - fixture
from tests.where import private


class Mac:
    """The Mac's own list, and its line to the server."""

    def __init__(self, cloud, folder):
        self.cloud, self.known, self.asked, self.now = cloud, {}, [], 1000.0
        self.list = ChatHistory(folder / "mac.db", clock=lambda: self.now)

    def chat(self, *said, title=""):
        self.now += 1
        chat_id = self.list.start(said[0])
        for i, text in enumerate(said):
            self.list.add(chat_id, {"id": f"{chat_id}{i}", "role": "assistant" if i % 2 else "user", "text": text, "at": "2026-12-20T10:00:00"})
        if title:
            self.list.name(chat_id, title, by_user=True)
        return chat_id

    def ask(self, body):
        self.asked.append(body["op"])
        return self.cloud.ask("POST", "/api/chats", body)

    def meet(self, later=60.0, **more):
        self.now += later
        self.asked = []
        self.known = bring(self.list, self.ask, self.cloud.chats.digest(), self.known, self.now, more or {"heard": 0, "now": {}})
        return self.asked


@pytest.fixture
def mac(me, tmp_path):  # noqa: F811
    return Mac(me, tmp_path)


def names(me, q=""):  # noqa: F811
    return [c["title"] for c in me.ask("POST", "/api/chats", {"q": q})["chats"]]


def test_the_macs_chats_come_over_and_stay_the_same(me, mac):  # noqa: F811
    trip, exam = mac.chat("Plan a trip to Goa", "Take the night train.\n\nIt is cheap.", title="Goa"), mac.chat("When is my exam?", "On Monday.", title="Exam")
    assert mac.meet() == ["have", "sync"] and names(me) == ["Exam", "Goa"]
    read = me.ask("POST", "/api/chats", {"op": "read", "id": trip})
    assert [(m["who"], m["text"]) for m in read["messages"]] == [("you", "Plan a trip to Goa"), ("xenio", "Take the night train.\n\nIt is cheap.")]
    assert mac.meet() == []  # nothing changed: nothing is asked
    mac.list.name(trip, "Goa in January", by_user=True)
    mac.list.pin(trip, True)
    mac.list.delete(exam)
    assert mac.meet() == ["sync"] and names(me) == ["Goa in January"]
    mac.list.add(trip, {"role": "user", "text": "And the hotel?", "at": "2026-12-20T10:05:00"})
    assert mac.meet(later=2) == [] and mac.meet(later=60) == ["sync"]  # not while you write in it
    assert me.ask("POST", "/api/chats", {"op": "read", "id": trip})["messages"][-1]["text"] == "And the hotel?"
    me.chats.wipe()  # another server, or one that lost them
    assert mac.meet() == ["have", "sync"] and names(me) == ["Goa in January"]


def test_a_search_finds_what_was_said(me, mac):  # noqa: F811
    mac.chat("Plan a trip", "x " * 200 + "take the NIGHT train to Goa " + "y " * 200, title="Travel")
    mac.chat("Is 100% enough?", "Yes.", title="Marks")
    mac.meet()
    found = me.ask("POST", "/api/chats", {"q": "night  train"})["chats"]
    assert [c["title"] for c in found] == ["Travel"] and "NIGHT train" in found[0]["text"] and len(found[0]["text"]) < 130
    assert names(me, "100%") == ["Marks"] and names(me, "0% e") == ["Marks"] and names(me, "_") == [] and names(me, "travel") == ["Travel"] and names(me, "zebra") == []


def test_many_chats_go_in_pieces_and_the_rest_the_next_time(me, mac, monkeypatch):  # noqa: F811
    monkeypatch.setattr(chats, "AT_ONCE", 3000)
    monkeypatch.setattr(chats, "ROUNDS", 2)
    for i in range(12):
        mac.chat(f"Question {i}", "word " * 200)
    assert mac.meet() == ["have", "sync", "sync"]
    first = len(names(me))
    assert 0 < first < 12 and "Question 11" in names(me)  # the newest are there first
    while len(names(me)) < 12:
        assert mac.meet() == ["sync", "sync"] or len(names(me)) == 12
    assert mac.meet() == []


def test_weak_internet_loses_nothing(me, mac):  # noqa: F811
    mac.chat("Hello", "Hi.")
    asks = mac.ask

    def broken(body):
        if body["op"] == "sync":
            asks(body)  # it came through, but the answer did not
            raise ConnectionError
        return asks(body)
    mac.ask = broken
    with pytest.raises(ConnectionError):
        mac.meet()
    mac.ask = asks
    mac.meet()
    assert len(names(me)) == 1 and mac.meet() == []


def test_a_new_chat_keeps_the_one_before_until_the_mac_has_it(me, mac):  # noqa: F811
    me.say("Tell me about Goa", "It is by the sea.")
    n = me.talk.last()
    assert names(me) == []  # you are in it
    me.ask("POST", "/api/talk/clear", {})
    assert names(me) == ["Tell me about Goa"] and me.talk.state()["messages"] == []
    own = me.ask("POST", "/api/chats", {})["chats"][0]["id"]
    assert me.ask("POST", "/api/chats", {"op": "read", "id": own})["messages"][1]["text"] == "It is by the sea."
    me.say("What is 2 plus 2, in words?", "Four.")
    back = me.ask("POST", "/api/mac", {"talk_after": 0})["talk"]
    assert [m["c"] for m in back] == [0, 0, 1, 1] and back[0]["text"] == "Tell me about Goa"
    goa, now = mac.chat("Tell me about Goa", "It is by the sea.", title="Goa"), mac.chat("What is 2 plus 2, in words?", "Four.", title="Sums")
    mac.meet(heard=n + 2, now={"id": now, "c": 1, "at": 1.0})
    assert names(me) == ["Goa"] and [c["id"] for c in me.ask("POST", "/api/chats", {})["chats"]] == [goa]  # once each, and not the one that you are in
    me.ask("POST", "/api/talk/clear", {})
    assert names(me) == ["Sums", "Goa"]


def test_hours_later_it_is_another_chat(me):  # noqa: F811
    me.say("Tell me about Goa", "It is by the sea.")
    me.at.at += 7 * 3600
    me.say("And the hills?", "They are green.")
    assert [m["text"] for m in me.talk.state()["messages"]] == ["And the hills?", "They are green."] and names(me) == ["Tell me about Goa"]


def test_you_go_on_with_an_earlier_chat(me, mac):  # noqa: F811
    trip = mac.chat("Plan a trip to Goa", "Take the night train on Friday.", title="Goa")
    mac.meet()
    state = me.ask("POST", "/api/chats", {"op": "carry", "id": trip})
    assert state["messages"] == [] and state["about"] == {"id": trip, "title": "Goa"}
    me.say("And what does it cost?", lambda seen: "About 900 rupees." if "night train on Friday" in str(seen) else "What do you mean?")
    assert me.talk.state()["messages"][-1]["text"] == "About 900 rupees."
    assert {m["chat"] for m in me.ask("POST", "/api/mac", {"talk_after": 0})["talk"]} == {trip}  # so your Mac puts it there
    me.ask("POST", "/api/talk/clear", {})
    assert me.talk.state()["about"] is None
    with pytest.raises(Exception, match="not there any more"):
        me.ask("POST", "/api/chats", {"op": "read", "id": "chat_0000000000000000"})


def test_xenio_finds_what_you_two_said(me, mac):  # noqa: F811
    mac.chat("Where do I keep the lab file?", "In the blue bag.", title="Lab file")
    mac.meet()
    me.say("where was my lab file again, you told me", [("find_chat", {"query": "lab file"})], lambda seen: seen[-1]["content"])
    assert "Lab file" in me.talk.state()["messages"][-1]["text"]


def test_long_talks_are_not_cut_before_the_mac_heard_them(me):  # noqa: F811
    for i in range(35):
        me.say(f"Tell me fact {i}", f"Fact {i}.")
    back = me.ask("POST", "/api/mac", {"talk_after": 0})["talk"]
    assert len(back) == 70 and [m["n"] for m in back] == sorted(m["n"] for m in back)


def test_the_file_is_the_services_alone(tmp_path):
    assert private(Chats(tmp_path).path, 0o600)
