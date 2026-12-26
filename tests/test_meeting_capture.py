"""Phase 1: the meeting's sound, with the user's say-so. A stand-in for XENIO Orb writes to the real socket; a real Google
Meet on the Mac is the acceptance test (docs/MEETING_MANAGER_ARCHITECTURE_AUDIT.md)."""

import asyncio
import base64
import json

import pytest

from app.meetings import capture as cap
from app.meetings.capture import CaptureError, MeetingCapture, level_of
from tests.where import not_on_windows, private

TONE = (b"\x00\x40" * 1600)  # 0.1 s of a loud constant sound
QUIET = (b"\x00\x00" * 1600)
mac_sound = not_on_windows("a meeting's sound comes from the Mac's own window app")


class FakeOrb:
    """What XENIO Orb does with the commands: connects to the socket and streams numbered chunks."""

    def __init__(self):
        self.commands = []
        self.writer = None
        self.seq = 0
        self.running = True

    def send(self, command):
        self.commands.append(command)
        if command["action"] == "start":
            asyncio.get_running_loop().create_task(self._connect(command))
        return self.running

    async def _connect(self, command):
        _r, self.writer = await asyncio.open_unix_connection(command["socket"])
        self.session = command["session"]
        await self.status("capturing", app="Google Chrome")

    async def line(self, msg):
        self.writer.write((json.dumps(msg) + "\n").encode())
        await self.writer.drain()
        await asyncio.sleep(0.01)

    async def status(self, state, **kw):
        await self.line({"type": "status", "session": self.session, "state": state, **kw})

    async def audio(self, pcm=TONE, seq=None, session=None):
        self.seq = seq if seq is not None else self.seq + 1
        await self.line({"type": "audio", "session": session or self.session, "seq": self.seq, "t": self.seq * 0.1, "rate": 16000,
                         "pcm": base64.b64encode(pcm).decode()})


async def settle(cond, rounds=200):
    for _ in range(rounds):
        if cond():
            return True
        await asyncio.sleep(0.01)
    return False


def make(tmp_path, orb, mic=None):
    events = []
    c = MeetingCapture(tmp_path, orb.send, on_event=lambda kind, data: events.append((kind, data)), mic=mic,
                       sleep=lambda s: asyncio.sleep(0.01))
    return c, events


@mac_sound
def test_the_meetings_sound_reaches_xenio_and_only_while_capturing(tmp_path):
    async def scenario():
        orb = FakeOrb()
        c, events = make(tmp_path, orb)
        await c.start()
        assert await settle(lambda: c.st.state == "capturing")
        assert c.status()["app"] == "Google Chrome" and private(c.socket_path, 0o600)  # the user's alone
        for _ in range(5):
            await orb.audio()
        assert await settle(lambda: c.st.sources["meeting"].chunks == 5)
        got = []
        async def drain():
            async for chunk in c.chunks():
                got.append(chunk)
        reader = asyncio.ensure_future(drain())
        assert await settle(lambda: len(got) == 5)
        assert got[0].source == "meeting" and got[0].pcm == TONE and abs(got[0].seconds - 0.1) < 1e-6
        assert c.status()["sources"]["meeting"]["level"] > 0.5

        await c.pause()  # paused: what still arrives is not kept
        assert orb.commands[-1]["action"] == "pause" and c.st.state == "paused"
        await orb.audio()
        await asyncio.sleep(0.05)
        assert len(got) == 5
        await c.resume()
        assert orb.commands[-1]["action"] == "resume" and c.st.state == "capturing"
        await orb.audio()
        assert await settle(lambda: len(got) == 7 or len(got) == 6)

        await c.stop()
        assert orb.commands[-1]["action"] == "stop" and c.st.state == "stopped" and not c.socket_path.exists()
        assert await settle(lambda: reader.done())  # nothing carries on after stop
        kinds = [k for k, _ in events]
        assert "audio.capture.started" in kinds and "audio.capture.paused" in kinds and "audio.capture.stopped" in kinds

    asyncio.run(scenario())


@mac_sound
def test_one_capture_at_a_time_and_other_sessions_never_mixed_in(tmp_path):
    async def scenario():
        orb = FakeOrb()
        c, _ = make(tmp_path, orb)
        await c.start()
        assert await settle(lambda: c.st.state == "capturing")
        with pytest.raises(CaptureError):
            await c.start()
        await orb.audio(session="someone-else")
        await asyncio.sleep(0.05)
        assert c.st.sources["meeting"].chunks == 0
        await c.stop()

    asyncio.run(scenario())


@mac_sound
def test_gaps_are_counted_and_said_and_the_queue_stays_bounded(tmp_path, monkeypatch):
    monkeypatch.setattr(cap, "QUEUE_SECONDS", 0.35)

    async def scenario():
        orb = FakeOrb()
        c, events = make(tmp_path, orb)
        await c.start()
        assert await settle(lambda: c.st.state == "capturing")
        await orb.audio(seq=1)
        await orb.audio(seq=5)  # 2, 3 and 4 never came
        assert await settle(lambda: c.st.sources["meeting"].gaps == 3)
        assert any(k == "audio.gap" and d["missing"] == 3 for k, d in events)
        for _ in range(6):  # nobody is listening: the oldest go, and are counted
            await orb.audio()
        assert await settle(lambda: c.st.sources["meeting"].dropped >= 4)
        assert sum(ch.seconds for ch in c._queue) <= 0.35 + 1e-6
        await c.stop()

    asyncio.run(scenario())


@mac_sound
def test_a_lost_connection_is_the_same_session_reconnected_not_a_new_one(tmp_path):
    async def scenario():
        orb = FakeOrb()
        c, _ = make(tmp_path, orb)
        await c.start()
        assert await settle(lambda: c.st.state == "capturing")
        session = c.st.session
        orb.writer.close()  # XENIO Orb's connection drops
        assert await settle(lambda: len([x for x in orb.commands if x["action"] == "start"]) == 2)
        assert orb.commands[-1]["session"] == session  # asked to carry on the same session
        assert await settle(lambda: c.st.state == "capturing")
        await orb.audio()
        assert await settle(lambda: c.st.sources["meeting"].chunks == 1)
        await c.stop()

    asyncio.run(scenario())


@mac_sound
def test_without_xenio_orb_it_says_so_and_takes_nothing(tmp_path):
    async def scenario():
        orb = FakeOrb()
        orb.running = False
        c, _ = make(tmp_path, orb)
        out = await c.start()
        assert out["state"] == "error" and "XENIO Orb" in out["error"] and not c.socket_path.exists()

    asyncio.run(scenario())


@mac_sound
def test_the_microphone_is_its_own_source_and_stops_with_pause_and_stop(tmp_path):
    async def scenario():
        opened = []

        class Mic:
            def __init__(self, heard):
                self.heard, self.closed = heard, False
                opened.append(self)

            def close(self):
                self.closed = True

        orb = FakeOrb()
        c, _ = make(tmp_path, orb, mic=Mic)
        await c.start()
        assert await settle(lambda: c.st.state == "capturing") and len(opened) == 1
        opened[0].heard(TONE)
        assert await settle(lambda: c.st.sources["mic"].chunks == 1)
        await c.pause()
        assert opened[0].closed  # paused: the microphone is off, not just ignored
        await c.resume()
        assert len(opened) == 2 and not opened[1].closed
        await c.stop()
        assert opened[1].closed

    asyncio.run(scenario())


def test_loudness_for_the_meter():
    assert level_of(QUIET) == 0.0 and level_of(TONE) > 0.5 and level_of(b"") == 0.0


def test_a_computer_without_it_says_so_plainly(tmp_path, monkeypatch):
    monkeypatch.delattr(asyncio, "start_unix_server", raising=False)  # as on Windows
    with pytest.raises(CaptureError, match="only on a Mac so far"):
        asyncio.run(make(tmp_path, FakeOrb())[0].start())
