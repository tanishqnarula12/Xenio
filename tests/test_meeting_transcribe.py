"""Phase 2: live lines from the meeting's sound, each from its source, never invented."""

import asyncio
import math
import struct

from app.meetings.capture import Chunk
from app.meetings.store import MeetingStore
from app.meetings.transcribe import LiveTranscriber, SourceGate, invented
from tests.where import private


def tone(seconds: float, loud: int = 6000) -> bytes:
    n = int(16000 * seconds)
    return b"".join(struct.pack("<h", int(loud * math.sin(i * 0.2))) for i in range(n))


def silence(seconds: float) -> bytes:
    return b"\x00\x00" * int(16000 * seconds)


class FakeWhisper:
    def __init__(self, answers, fail=False):
        self.answers, self.calls, self.fail = list(answers), [], fail
        self.last_language = "en"

    async def transcribe(self, wav, prompt=None):
        self.calls.append(len(wav))
        await asyncio.sleep(0)
        if self.fail:
            raise RuntimeError("Nabh is down")
        return self.answers.pop(0) if self.answers else "and the rest"


def chunks(source, pcm, start=1000.0, size=0.1):
    step = int(16000 * size) * 2
    for i in range(0, len(pcm), step):
        piece = pcm[i:i + step]
        yield Chunk(source, "m1", i // step + 1, 0.0, start + (i + len(piece)) / 32000, 16000, piece)


def run(transcriber, *streams):
    async def go():
        transcriber.start(1000.0)
        for stream in streams:
            for c in stream:
                await transcriber.feed(c)
                await asyncio.sleep(0)
        await transcriber.flush()
    asyncio.run(go())


def test_a_sentence_and_a_pause_make_one_final_line_with_partials_before_it():
    out = []
    whisper = FakeWhisper(["we should launch", "we should launch the new dashboard next month"])
    t = LiveTranscriber(whisper, lambda kind, line: out.append((kind, line)))
    run(t, chunks("meeting", tone(4.0) + silence(1.2)))
    finals = [line for kind, line in out if kind == "transcript.segment.final"]
    partials = [line for kind, line in out if kind == "transcript.segment.partial"]
    assert partials and partials[0]["text"] == "we should launch"
    assert len(finals) == 1 and finals[0]["text"] == "we should launch the new dashboard next month"
    assert finals[0]["id"] == partials[0]["id"]  # the partial is corrected under the same id, never duplicated
    assert finals[0]["speaker"] == "Others" and finals[0]["source"] == "meeting"  # what the source says, not a guess
    assert 0 <= finals[0]["start_ms"] < 400 and 3800 <= finals[0]["end_ms"] <= 5400  # times from the meeting's start


def test_silence_and_coughs_are_not_sent_and_whispers_inventions_are_dropped():
    out = []
    whisper = FakeWhisper(["Thanks for watching!"])
    t = LiveTranscriber(whisper, lambda kind, line: out.append((kind, line)))
    run(t, chunks("meeting", silence(3.0) + tone(0.1) + silence(1.0)))
    assert whisper.calls == []  # a cough is not speech
    run(t, chunks("meeting", tone(0.8) + silence(1.0), start=2000.0))  # under a second: one request, no partial
    assert len(whisper.calls) == 1 and not any(kind == "transcript.segment.final" for kind, _ in out)
    assert t.stats["dropped_invented"] == 1
    assert invented("Subtitles by Amara.org") and invented("[Music]") and not invented("thank you all for joining today")


def test_your_microphone_hearing_the_meeting_is_credited_to_others():
    out = []
    said = "the budget for the next quarter is approved by the finance team today"
    whisper = FakeWhisper([said, said])
    t = LiveTranscriber(whisper, lambda kind, line: out.append((kind, line)))
    run(t, chunks("meeting", tone(1.5) + silence(1.0)), chunks("mic", tone(1.5) + silence(1.0)))
    finals = [line for kind, line in out if kind == "transcript.segment.final"]
    assert [f["speaker"] for f in finals] == ["Others"] and t.stats["dropped_echo"] == 1


def test_a_failed_request_is_a_gap_not_invented_words():
    out = []
    t = LiveTranscriber(FakeWhisper([], fail=True), lambda kind, line: out.append((kind, line)))
    run(t, chunks("mic", tone(1.2) + silence(1.0)))
    assert [kind for kind, _ in out] == ["transcript.gap"] and "Nabh is down" in out[0][1]["error"]


def test_the_gate_follows_the_room():
    gate = SourceGate("mic")
    noisy = b"".join(struct.pack("<h", int(150 * math.sin(i))) for i in range(16000 * 2))  # a humming room
    events = list(gate.feed(noisy, 0.0))
    assert not any(kind == "start" for kind, _ in events)


def test_lines_are_kept_in_order_and_a_partial_becomes_its_final(tmp_path):
    store = MeetingStore(tmp_path / "meetings.db")
    store.create("m1", "Planning", app="Google Chrome")
    store.segment("m1", {"id": "s1", "seq": 1, "source": "meeting", "speaker": "Others", "start_ms": 0, "end_ms": 2000,
                         "text": "we should", "final": False})
    store.segment("m1", {"id": "s1", "seq": 2, "source": "meeting", "speaker": "Others", "start_ms": 0, "end_ms": 4000,
                         "text": "we should launch it my key is sk-abcdefghijklmnopqrstuvwx", "final": True})
    lines = store.transcript("m1")
    assert len(lines) == 1 and lines[0]["final"] == 1 and lines[0]["end_ms"] == 4000
    assert "sk-abcdefghijklmnop" not in lines[0]["text"]  # a key said aloud is not kept
    first = store.event("m1", "transcript.segment.final", "same-id", text="x")
    again = store.event("m1", "transcript.segment.final", "same-id", text="x")
    assert first["seq"] is not None and again["seq"] is None  # the same event twice is kept once
    assert [e["type"] for e in store.events("m1")] == ["meeting.started", "transcript.segment.final"]
    assert private(store.path, 0o600)
