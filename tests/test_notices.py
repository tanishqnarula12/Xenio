"""Other apps' notifications, said out loud (app/notices.py): what is said, what never is, and when XENIO stays quiet."""

import threading
from types import SimpleNamespace

import pytest

from app import notices
from app.notices import Notice, Reader, asked, line, notice, together
from tests.test_engineering_service import repo, settings  # noqa: F401
from tests.test_notification_centre import BusyVoice
from tests.test_ui_backend import stack  # noqa: F401


def wa(ident="1", who="Rahul", body="Are you coming?", **more):
    return Notice(ident, "WhatsApp", who, body=body, **more)


def test_the_apps_name_is_what_stands_before_the_title():
    words = {"title": "Rahul", "subtitle": "", "body": "Hi, there"}
    assert notice("A", "WhatsApp, Rahul, Hi, there", words) == Notice("A", "WhatsApp", "Rahul", "", "Hi, there")
    assert notice("A", "Notes, Shared, Sub, x", {"title": "Shared", "subtitle": "Sub", "body": "x"}).app == "Notes"
    assert notice("A", "Clock, Timer is over", {"body": "Timer is over"}) == Notice("A", "Clock", "", "", "Timer is over")


def test_it_is_said_like_a_person_would():
    assert line(wa()) == "Rahul on WhatsApp: Are you coming?"
    assert line(wa(subtitle="Family")) == "Rahul, Family, on WhatsApp: Are you coming?"
    assert line(Notice("1", "Calendar", "Stand-up", body="In 10 minutes")) == "Calendar: Stand-up. In 10 minutes."
    assert line(Notice("1", "Notes", "Lunch?", body="At one!")) == "Notes: Lunch? At one!"
    assert line(wa(body="see https://example.com/a?b=c 🎉🎉")) == "Rahul on WhatsApp: see a link"
    assert line(wa(body="क्या तुम आ रहे हो?")) == "Rahul on WhatsApp: क्या तुम आ रहे हो?"
    assert line(wa(), names_only=True) == "Rahul on WhatsApp." and "coming" not in line(Notice("1", "Mail", "Are you coming"), names_only=True)
    long = line(wa(body="word " * 200))
    assert len(long) < 270 and long.endswith("and more on your screen")


@pytest.mark.parametrize("body", ["Your OTP is 482913", "482 913 is your verification code", "G-482913 is your Google verification code", "Use code AB12CD to sign in", "Your PIN: 4821"])
def test_a_code_is_never_said(body):
    n = Notice("1", "Messages", "BANK", body=body)
    for said in (line(n), line(n, True), together([n, wa()]), together([n, n]), together([wa(), wa(), n])):
        assert not any(x in said for x in ("482", "913", "AB12", "4821")), said
    assert "code" in line(n)


def test_many_are_told_in_few_words():
    assert together([wa(body="Hey"), wa("2", body="You there?")]) == "Rahul on WhatsApp: Hey. You there?"
    assert together([wa(), Notice("2", "Mail", "Acme", body="Offer")]) == "Rahul on WhatsApp: Are you coming? Mail: Acme. Offer."
    assert together([wa(), wa("2", "Priya"), Notice("3", "Mail", "Acme", body="Offer")]) == "3 notifications: 2 from WhatsApp, 1 from Mail. The last one: Mail: Acme. Offer."


class World:
    def __init__(self, how="all", apps=None):
        self.shown, self.how, self.apps, self.said, self.at, self.call, self.free = [], how, apps if apps is not None else {}, [], 0.0, False, True
        self.reader = Reader(self.say, lambda: (self.how, self.apps), lambda a: self.apps.setdefault(a, True), lambda: self.shown, lambda: self.call, lambda: self.at)

    def say(self, text):
        self.said.append(text)
        return SimpleNamespace(done=lambda: self.free)

    def look(self, *shown, after=1.0):
        self.at += after
        self.shown = None if shown == (None,) else list(shown)
        self.reader.step()
        return self.said


def test_each_is_said_once_after_a_short_wait():
    w = World()
    w.look(wa("0", body="old"))  # stood there when XENIO began
    assert w.look(wa()) == []
    assert w.look(wa(), after=2) == ["Rahul on WhatsApp: Are you coming?"]
    w.look(wa(), after=2)
    w.look(after=2)
    assert len(w.said) == 1 and w.apps == {"WhatsApp": True} and w.reader.again() == w.said[0]


def test_what_is_never_said():
    w = World(apps={"Slack": False})
    w.look()
    w.look(Notice("1", "Slack", "Bo", body="hi"), Notice("2", "Script Editor", "XENIO", body="mine"))
    w.look(after=5)
    w.look(*[wa(str(i), body=str(i)) for i in range(10, 16)])  # Notification Center was opened
    w.look(after=5)
    w.call = True
    w.look(wa("20"))
    w.look(after=5)
    w.call = False
    w.look(None)  # locked
    w.look(after=5)
    assert w.said == []


def test_off_reads_nothing_and_on_begins_with_the_next():
    w = World(how="off")
    w.reader.look = lambda: pytest.fail("it looked")
    w.look(wa())
    w.reader.look, w.how = lambda: w.shown, "all"
    w.look(wa())
    w.look(wa(), after=5)
    assert w.said == []


def test_it_waits_while_xenio_talks_and_counts_what_is_old():
    w = World()
    w.look()
    w.free = False
    w.look(wa("1", body="one"))
    w.look(after=2)
    w.look(wa("2", body="two"))
    w.look(after=5)
    assert w.said == ["Rahul on WhatsApp: one"]
    w.free = True
    assert w.look(after=400)[-1] == "While we were busy: 1 notification: 1 from WhatsApp."


def test_a_call_is_another_apps_microphone():
    def ps(parent, name):
        return lambda *a, **k: SimpleNamespace(stdout=f"{parent} {name}\n")
    me = notices.os.getpid()
    assert notices.in_a_call(lambda: {me}, None) is False
    assert notices.in_a_call(lambda: {99999}, ps(me, "/x/hear")) is False
    assert notices.in_a_call(lambda: {99999}, ps(1, "/System/Library/corespeechd")) is False
    assert notices.in_a_call(lambda: {99999}, ps(1, "/Applications/zoom.us.app/zoom.us")) is True


def test_what_you_can_say():
    for text in ("read my notifications out loud", "Read out my notifications", "start reading notifications aloud please", "speak my notifications"):
        assert asked(text) == "all", text
    for text in ("stop reading my notifications", "don't read my notifications", "stop reading notifications out loud"):
        assert asked(text) == "off", text
    for text in ("read that again", "what was that notification?", "repeat that"):
        assert asked(text) == "again", text
    assert asked("only say who it is for notifications") == "names"
    for text in ("read my mail", "turn on notifications in Slack", "what does this page say", "read the notifications section of the docs"):
        assert asked(text) == "", text


class Quiet(BusyVoice):
    async def announce(self, text, chime=True):
        assert not chime  # the Mac made its own sound already
        return await super().announce(text)


def test_through_xenio(stack, monkeypatch):  # noqa: F811
    monkeypatch.setattr(notices.Reader, "start", lambda self: None)
    voice = stack.ctl.voice = Quiet()
    try:
        reader = stack.ctl.read_mac_notices()
        at, shown = [0.0], []
        reader.look, reader.busy, reader.clock = lambda: list(shown), lambda: False, lambda: at[0]
        assert stack.ctl.ui_settings()["read_notices"] == "off"
        assert "out loud" in stack.ctl.notices_said("read my notifications out loud") and stack.ctl.ui_settings()["read_notices"] == "all"
        reader.step()
        shown.append(wa())
        reader.step()
        at[0] = 3
        reader.step()
        assert voice.done.wait(5) and voice.said == ["Rahul on WhatsApp: Are you coming?"]
        assert stack.ctl.ui_settings()["notice_apps"] == {"WhatsApp": True}
        assert stack.ctl.notices_said("read that again") == voice.said[0]
        assert stack.ctl.notices_said("what is the weather") is None
        assert "no longer" in stack.ctl.notices_said("stop reading my notifications") and stack.ctl.ui_settings()["read_notices"] == "off"
    finally:
        stack.ctl.voice = None


def test_the_list_of_apps_is_checked(stack):  # noqa: F811
    from app.ui.controller import UiError

    for bad in (["WhatsApp"], {"WhatsApp": "no"}, {"": True}, {str(i): True for i in range(99)}):
        with pytest.raises(UiError):
            stack.ctl.save_ui_settings({"notice_apps": bad})


def test_important_mail_is_said_too(stack, monkeypatch):  # noqa: F811
    said, done = [], threading.Event()
    monkeypatch.setattr(stack.ctl, "speak_notice", lambda t: (said.append(t), done.set()))
    stack.ctl.save_ui_settings({"desktop_notifications": False})
    stack.ctl.post.tell("Acme: your yes?", "They ask when you can start. An answer is ready.", tag="L1", phones=False)
    assert said == ["Sir, Acme wrote to you. They ask when you can start. My answer is ready: I only need your yes."]
