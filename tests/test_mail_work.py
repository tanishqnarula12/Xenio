"""What the mailroom says it does now, for the map on the Mail page (app/mail/work.py)."""

import threading

import pytest

from app.mail.work import Work


def test_the_innermost_step_shows_and_each_one_is_kept_when_it_ends():
    now = [100.0]
    work = Work(lambda: now[0])
    with work.on("read"):
        work.about("Priya")
        with work.on("write", "Priya"):
            assert [x["step"] for x in work.state()["now"]] == ["write"]
        now[0] = 105.0
        assert [(x["step"], x["who"]) for x in work.state()["now"]] == [("read", "Priya")]
    state = work.state()
    assert state["now"] == [] and [(x["step"], x["at"]) for x in state["ended"]] == [("write", 100.0), ("read", 105.0)]
    assert len({x["n"] for x in state["ended"]}) == 2
    now[0] += 7200
    assert work.state()["ended"] == []  # hours later it is no news


def test_a_step_that_fails_ends_too_and_two_threads_do_not_mix():
    work = Work()
    with pytest.raises(ValueError), work.on("sent", "Asha", "yes"):
        raise ValueError
    assert work.state()["now"] == [] and work.state()["ended"][0]["way"] == "yes"
    inside, go = threading.Event(), threading.Event()

    def other():
        with work.on("find", "Cobalt"):
            inside.set()
            go.wait(5)

    t = threading.Thread(target=other)
    with work.on("read", "Priya"):
        t.start()
        inside.wait(5)
        work.about("Priya Nair")
        assert {(x["step"], x["who"]) for x in work.state()["now"]} == {("read", "Priya Nair"), ("find", "Cobalt")}
        go.set()
        t.join()


def test_a_mail_leaves_its_way_on_the_map(tmp_path):
    from tests.test_mail_cloud import Clock, Gmail, Model
    from app.mail.room import Mailroom
    from app.mail.store import MailStore

    clock, gmail, model = Clock(), Gmail(), Model()
    store = MailStore(tmp_path, clock)
    room = Mailroom(store, gmail, lambda: model, clock=clock)
    room.act("settings", {"on": True, "name": "Sam", "tz": "Asia/Kolkata"})
    room.look(True)
    gmail.friends = {"asha@example.org"}
    seen = []
    whole, send = gmail.whole, gmail.send
    gmail.whole = lambda mid: seen.append(room.at_work()["work"]["now"][0]["step"]) or whole(mid)
    gmail.send = lambda raw, thread="": seen.append(room.at_work()["work"]["now"][0]["step"]) or send(raw, thread)
    before = len(room.work.state()["ended"])
    gmail.put("m1")
    clock.at += 61
    room.step()
    assert [(x["step"], x["who"]) for x in room.work.state()["ended"][before:]] == [("gmail", ""), ("write", "Asha"), ("tell", "Asha"), ("read", "Asha")]
    clock.at += 190
    room.send_due()
    last = room.state()["work"]["ended"][-1]
    assert (last["step"], last["way"]) == ("sent", "alone") and seen == ["read", "sent"]
    assert room.at_work()["version"] == room.state()["version"] and room.at_work()["work"]["now"] == []
    store.close()
