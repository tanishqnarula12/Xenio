"""Phase 4: every meeting event kept first, then told; never shown twice; replayed; a crashed meeting closed honestly."""

import asyncio

from app.meetings.bus import MeetingBus
from app.meetings.intel import MeetingIntel
from app.meetings.store import MeetingStore


def make(tmp_path):
    store = MeetingStore(tmp_path / "meetings.db")
    shown = []
    return store, MeetingBus(store, lambda kind, data: shown.append((kind, data))), shown


def test_kept_first_then_told_once_even_when_delivered_twice(tmp_path):
    store, bus, shown = make(tmp_path)
    store.create("m1", "Planning")
    first = bus.emit("m1", "transcript.segment.final", {"id": "s1", "text": "ship it"}, "final:s1:1")
    again = bus.emit("m1", "transcript.segment.final", {"id": "s1", "text": "ship it"}, "final:s1:1")
    assert first is not None and again is None
    assert [k for k, _ in shown] == ["meeting.transcript.segment.final"]  # shown once
    assert shown[0][1]["seq"] == first["seq"] and shown[0][1]["meeting"] == "m1"  # with its place in the order
    assert bus.emit("", "anything", {}) is None  # no meeting, nothing


def test_replay_gives_everything_after_a_point_in_order(tmp_path):
    store, bus, _ = make(tmp_path)
    store.create("m1", "Planning")
    seqs = [bus.emit("m1", "note.created", {"n": i})["seq"] for i in range(5)]
    after = bus.replay("m1", since=seqs[1])
    assert [e["body"]["n"] for e in after] == [2, 3, 4]
    assert [e["seq"] for e in after] == sorted(e["seq"] for e in after)


def test_a_meeting_left_live_by_a_crash_is_closed_honestly_once(tmp_path):
    store, bus, shown = make(tmp_path)
    store.create("m1", "Crashed")
    bus.emit("m1", "transcript.segment.final", {"id": "s1"})
    store.create("m2", "Finished")
    store.update("m2", state="ended")
    assert bus.recover() == ["m1"]
    m1 = store.meeting("m1")
    assert m1["state"] == "interrupted" and m1["ended"] is not None
    ended = [e for e in store.events("m1") if e["type"] == "meeting.ended"]
    assert ended and ended[0]["body"]["interrupted"] is True and "XENIO stopped" in ended[0]["body"]["why"]
    assert store.meeting("m2")["state"] == "ended"  # a finished meeting is left as it was
    assert bus.recover() == []  # and only once


def test_xenios_items_go_through_the_bus_with_their_versions(tmp_path):
    store, bus, shown = make(tmp_path)
    store.create("m1", "Planning")
    lines = [{"id": "s1", "seq": 1, "source": "meeting", "speaker": "Others", "start_ms": 0, "end_ms": 3000,
              "text": "Let's go with mid December, agreed.", "final": True}]
    answer = {"decisions": [{"text": "Ship mid December", "status": "confirmed", "evidence": ["s1"]}]}
    intel = MeetingIntel("m1", store, lambda m: answer, batch_lines=1,
                         record=lambda kind, eid, item: bus.emit("m1", kind, {"item": item}, eid))

    async def go():
        intel.add_line(lines[0])
        await intel.finish()
    asyncio.run(go())
    kinds = [k for k, _ in shown]
    assert kinds == ["meeting.decision.confirmed"] and shown[0][1]["item"]["version"] == 1
    assert [e["type"] for e in store.events("m1")][-1] == "decision.confirmed"


def test_the_whole_life_of_a_capture_is_kept(tmp_path, monkeypatch):
    """The controller turns the capture's own states into meeting events in the log (not only on the page)."""
    from types import SimpleNamespace

    from app.ui.controller import UiController

    store, bus, shown = make(tmp_path)
    host = SimpleNamespace(meeting_bus=lambda: bus, _meetings=None, state=SimpleNamespace(meeting=None), publish_state=lambda: None)
    for kind, data in [("audio.capture.started", {"session": "m1", "app": ""}), ("audio.capture.state", {"session": "m1", "state": "capturing", "error": ""}),
                       ("audio.capture.paused", {"session": "m1"}), ("audio.capture.state", {"session": "m1", "state": "stopped", "error": ""}),
                       ("audio.gap", {"session": "m1", "source": "meeting", "missing": 3})]:
        UiController._meeting_event(host, kind, data)
    assert [e["type"] for e in store.events("m1")] == ["audio.capture.started", "meeting.capturing", "audio.capture.paused",
                                                       "meeting.ended", "audio.gap"]
