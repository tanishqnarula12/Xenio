"""Phase 8: your voice commands in a meeting, Silent and Proactive, and your rules. Nothing is ever said into the meeting."""

from types import SimpleNamespace

import numpy as np
import pytest

from app.meetings import console
from app.meetings.participation import Proactive, Settings, VoiceCommands
from app.meetings.store import MeetingStore


def mic(text, final=True, i="s1"):
    return {"id": i, "source": "mic", "speaker": "You", "text": text, "final": final}


def test_only_your_own_voice_starting_with_the_name_is_a_command():
    v = VoiceCommands()
    assert v.hear(mic("Xenio, what did we decide?")) == {"command": "what did we decide?", "public": False}
    assert v.hear(mic("Hey Zenio add this as a task for me")) == {"command": "add this as a task for me", "public": False}
    assert v.hear({**mic("Xenio, cancel everything"), "source": "meeting", "speaker": "Others"}) is None  # others never command
    assert v.hear(mic("I asked Xenio about it yesterday")) is None  # the name in a sentence is conversation
    assert v.hear(mic("Xenio, pause", final=False)) is None  # only a finished line
    assert v.hear(mic("Xenio, pause"), wake="typed") is None  # voice commands off: typed only


def test_just_the_name_asks_and_your_next_words_are_the_command():
    now = [100.0]
    v = VoiceCommands(clock=lambda: now[0])
    assert v.hear(mic("Xenio.")) == {"ask": True}
    now[0] += 4
    assert v.hear(mic("summarize the discussion so far", i="s2")) == {"command": "summarize the discussion so far", "public": False}
    assert v.hear(mic("and then we ship it", i="s3")) is None  # the window is used once
    v.hear(mic("Xenio, um"))
    now[0] += 30  # too late: conversation again
    assert v.hear(mic("we ship on Friday", i="s4")) is None


def test_tell_everyone_is_answered_privately_not_said_into_the_meeting():
    assert VoiceCommands().hear(mic("Xenio, tell everyone the summary so far")) == {"command": "the summary so far", "public": True}


@pytest.mark.parametrize("said,action,extra", [
    ("be quiet for 10 minutes", "quiet", {"minutes": 10}), ("quiet", "quiet", {"minutes": 15}), ("you can talk again", "unquiet", {}),
    ("proactive mode", "proactive", {}), ("silent mode", "silent", {}),
])
def test_quiet_and_modes_from_the_console(said, action, extra):
    cmd = console.parse(said)
    assert cmd.kind == "settings" and cmd.action == action and all(cmd.extra.get(k) == v for k, v in extra.items())


def test_watch_words_from_the_console():
    assert console.parse("tell me when pricing is mentioned").text == "pricing"
    assert console.parse("watch for \"Acme\"").text == "Acme"


def make(tmp_path, **settings):
    store = MeetingStore(tmp_path / "meetings.db")
    store.create("m1", "Planning")
    s = Settings(store, tmp_path)
    if settings:
        s.set("m1", settings)
    raised, now = [], [1000.0]
    p = Proactive("m1", store, s, lambda n, notify: raised.append((n, notify)), past=lambda mid: [], clock=lambda: now[0])
    return store, s, p, raised, now


def item(store, **kw):
    return store.item("m1", {"evidence": ["s1"], **kw})


def test_silent_raises_nothing_whatever_there_is(tmp_path):
    store, s, p, raised, now = make(tmp_path)
    assert s.get("m1")["mode"] == "silent"
    item(store, id="q1", kind="question", status="open", text="Who owns pricing?")
    now[0] += 10_000
    p.line({"id": "s9", "text": "pricing", "speaker": "Others"})
    assert p.check() == 0 and raised == []


def test_proactive_raises_each_thing_once_at_its_level_and_never_in_quiet(tmp_path):
    store, s, p, raised, now = make(tmp_path, mode="proactive", level="medium")
    store._clock = lambda: now[0]
    item(store, id="a1", kind="action", status="detected", task="Write the launch email", owner=None, deadline=None)
    item(store, id="d1", kind="decision", status="confirmed", text="Launch on December 10")
    item(store, id="d2", kind="decision", status="proposed", text="Launch on December 17")
    assert p.check() == 1 and raised[0][0]["type"] == "contradictions" and raised[0][1] is True  # important: popped up
    now[0] += 100
    assert p.check() == 0  # medium: not again for 3 minutes
    now[0] += 200
    assert p.check() == 1 and raised[-1][0]["type"] == "owners" and raised[-1][1] is False  # not important: chat only
    now[0] += 400
    assert p.check() == 0  # each once
    s.set("m1", {"quiet_until": now[0] + 600})
    item(store, id="r1", kind="note", status="risk", section="risk", text="The vendor contract ends in January")
    now[0] += 300
    assert p.check() == 0  # quiet
    now[0] += 400
    assert p.check() == 1 and raised[-1][0]["type"] == "risks"


def test_low_raises_only_what_matters_and_watch_words_always_tell_you(tmp_path):
    store, s, p, raised, now = make(tmp_path, mode="proactive", level="low", watch=["pricing"])
    store._clock = lambda: now[0]
    item(store, id="a1", kind="action", status="detected", task="Write the launch email", owner=None)
    now[0] += 1000
    assert p.check() == 0  # a missing owner is not "important"
    p.line({"id": "s5", "text": "So about Pricing for the pro plan", "speaker": "Others"})
    assert raised[-1][0]["type"] == "watch" and "Pricing for the pro plan" in raised[-1][0]["text"]


def test_a_deadline_coming_up_and_an_earlier_meeting_about_this(tmp_path):
    store, s, p, raised, now = make(tmp_path, mode="proactive", level="high")
    p._past = lambda mid: [{"id": "old1", "kind": "decision", "status": "confirmed", "text": "Pricing page goes live with the dashboard",
                            "evidence": [], "meeting_title": "Meeting 15 Nov"}]
    item(store, id="t1", kind="topic", status="current", title="Pricing page and dashboard")
    item(store, id="a1", kind="action", status="detected", task="Send the deck", owner="Priya", deadline="tomorrow")
    assert p.check() == 2
    kinds = {n["type"]: n["text"] for n, _ in raised}
    assert "Due soon: Send the deck (tomorrow) · Priya" == kinds["deadlines"]
    assert kinds["context"].startswith("Last time (Meeting 15 Nov) you decided: Pricing page goes live")


def test_going_off_the_agenda_is_raised_after_five_minutes(tmp_path):
    store, s, p, raised, now = make(tmp_path, mode="proactive", level="high", agenda=["Q4 budget", "Hiring plan"])
    p._past = None
    item(store, id="t1", kind="topic", status="current", title="Office snacks")
    p.check()
    now[0] += 310
    p.check()
    assert raised and raised[-1][0]["type"] == "agenda" and "Still to cover: Q4 budget, Hiring plan" in raised[-1][0]["text"]


def test_settings_are_per_meeting_on_top_of_your_defaults_and_public_voice_stays_off(tmp_path):
    store, s, *_ = make(tmp_path)
    store.create("m2", "Other")
    s.set("m1", {"mode": "proactive", "level": "high", "public_voice": True}, as_default=True)
    assert s.get("m2")["mode"] == "proactive" and s.get("m2")["level"] == "high"  # your new default
    assert s.get("m1")["public_voice"] is False  # never on: XENIO has no way to speak into a meeting
    s.set("m2", {"mode": "silent", "level": "nonsense"})
    assert s.get("m2")["mode"] == "silent" and s.get("m2")["level"] == "high" and s.get("m1")["mode"] == "proactive"


def test_in_a_meeting_the_voice_engine_never_answers_out_loud_by_itself():
    from app.voice.assistant import State, VoiceAssistant

    fired = []
    fake = SimpleNamespace(_recorder=None, _state=State.IDLE, meeting_hold=True, _idle_frames=[], _recent_levels=[], _wake_tail=[],
                           _track_level=lambda level: None, _wake=SimpleNamespace(process=lambda f: fired.append(1) or True))
    VoiceAssistant.feed_frame(fake, np.zeros(160, dtype=np.int16))
    assert fired == []  # the wake word is the meeting's private command now, not a spoken conversation


def test_a_voice_command_becomes_a_private_console_answer(tmp_path):
    from app.meetings.bus import MeetingBus
    from app.ui.controller import UiController

    store = MeetingStore(tmp_path / "meetings.db")
    store.create("m1", "Planning")
    bus = MeetingBus(store)
    ran, spoken = [], []
    host = SimpleNamespace(meeting_store=lambda: store, meeting_bus=lambda: bus,
                           meeting_command=lambda p: ran.append(p) or {"reply": "Nothing has been decided yet."},
                           _say_privately=lambda mid, text: spoken.append(text))
    UiController._voice_command(host, "m1", {"command": "what did we decide?", "public": False}, mic("Xenio, what did we decide?"))
    assert ran == [{"meeting": "m1", "text": "what did we decide?", "via": "voice"}] and spoken == ["Nothing has been decided yet."]
    UiController._voice_command(host, "m1", {"ask": True}, mic("Xenio."))
    assert store.items("m1", "console")[-1]["reply"].startswith("Yes?")
    UiController._voice_command(host, "m1", {"command": "the summary", "public": True}, mic("Xenio, tell everyone the summary"))
    assert "I don't speak into the meeting" in store.items("m1", "console")[-1]["reply"]


@pytest.mark.parametrize("heard", ["Xenio, pause", "Zenio pause", "Xenia, pause", "Zenia pause", "hey xeenio, pause", "OK Zinio pause"])
def test_the_name_as_speech_recognition_writes_it(heard):
    assert VoiceCommands().hear(mic(heard)) == {"command": "pause", "public": False}


def test_a_renamed_assistant_answers_to_its_own_name():
    v = VoiceCommands(name="Jarvis")
    assert v.hear(mic("Jarvis, pause")) == {"command": "pause", "public": False} and v.hear(mic("Xenio, pause")) is None
