"""Turn-taking: early transcription, finished/unfinished sentences, closers, noise, talk-over, warm-up."""

import asyncio

import httpx
import numpy as np

from app.config import Secret, STTSettings
from app.hermes.client import HermesReply
from app.voice._http import KEEPALIVE_SECONDS, ConnectionWarmer
from app.voice.assistant import MSG_STT_FAILED, State, _echoes_prompt
from app.voice.audio import FRAME_SAMPLES, TalkOverDetector, UtteranceRecorder, rms
from app.voice.live import PHRASES
from app.voice.stt import OpenAICompatibleSTT
from app.voice.turns import EarlyTranscriber, classify_utterance, closing_reply, sounds_unfinished
from tests.test_orchestrator import FakeHermes
from tests.test_voice_assistant import SPEECH, FakeSTT, _level_frame, make_assistant

LOUD, QUIET = _level_frame(400), _level_frame(5)


class LevelVad:
    """Stands in for Silero: a frame is speech when it is loud."""

    def __init__(self):
        self.calls = 0

    def is_speech(self, frame):
        self.calls += 1
        return rms(frame) > 100

    def reset(self):
        pass


# ---- what was said -----------------------------------------------------------------------------------------

def test_unfinished_sentences_are_recognised():
    for text in ("Open the", "Search for, um", "What's the weather and", "Send it to", "Tell me about...",
                 "Hey Xenio", "Remind me to call mom at", ""):
        assert sounds_unfinished(text), text
    for text in ("Open the downloads folder.", "What time is it?", "Open Chrome please.", "Play Starboy on YouTube.",
                 "Close all the tabs and close Chrome on my laptop."):
        assert not sounds_unfinished(text), text


def test_requests_closers_and_noise():
    # the user's real session: these were sent to Hermes as requests before
    assert classify_utterance("Stop Xenio.") == "closer"
    assert classify_utterance("Xenio, stop.") == "closer"
    assert classify_utterance("Never mind.") == "closer"
    assert classify_utterance("Thanks Xenio!") == "closer"
    assert classify_utterance("That's all, thanks.") == "closer"
    assert classify_utterance("Bye!") == "closer"
    # requests stay requests, even when they start like a closer
    assert classify_utterance("Stop the music.") == "request"
    assert classify_utterance("No, open the other one.") == "request"
    assert classify_utterance("Close all the tabs and close Chrome on my laptop.") == "request"
    # Whisper's well-known phantoms on silence or music
    for phantom in ("you", "Thanks for watching!", "[Music]", "  ...  ", "Subtitles by the Amara.org community", "Hey Xenio."):
        assert classify_utterance(phantom) == "noise", phantom


def test_okay_and_no_answer_a_question_instead_of_closing():
    for answer in ("No.", "Okay.", "Sure.", "Nope"):
        assert classify_utterance(answer) == "closer"
        assert classify_utterance(answer, after_question=True) == "request", answer
    assert classify_utterance("No thanks.", after_question=True) == "closer"  # declines AND closes
    assert classify_utterance("Never mind.", after_question=True) == "closer"


def test_closing_replies_are_cached_phrases():
    assert closing_reply("Thank you so much.") == "Anytime."
    assert closing_reply("Okay bye.") == "Bye for now."
    assert closing_reply("Stop Xenio.") == "Okay."
    assert closing_reply("No thanks.") == "Okay."
    for reply in ("Okay.", "Anytime.", "Bye for now.", MSG_STT_FAILED):
        assert reply in PHRASES  # pre-synthesized: spoken without any delay


def test_whisper_echoing_its_prompt_is_not_speech():
    prompt = "Xenio, hello.txt. File names are written like notes.txt or report.pdf."
    assert _echoes_prompt("File names are written like notes.txt.", prompt)
    assert not _echoes_prompt("Open notes.txt", prompt)
    assert not _echoes_prompt("Xenio.", prompt)  # too short to judge
    assert _echoes_prompt("File names are written like this.", prompt)  # measured: part of it, with a word of its own
    assert not _echoes_prompt("Rename the file notes.txt to report.pdf", prompt)


# ---- early transcription -----------------------------------------------------------------------------------

def _recorder(patience=1.6):
    return UtteranceRecorder(silence_seconds=patience, max_seconds=15, start_timeout=6, vad=LevelVad())


async def _feed(recorder, early, frames):
    """Feed frames like the listen loop (one every 80 ms of audio, the event loop running in between).
    Returns the number of frames fed when the turn ended (None if it did not end)."""
    for i, frame in enumerate(frames, 1):
        done = recorder.feed(frame)
        if not done and early.update(recorder):
            recorder.finish()
            done = True
        for _ in range(3):
            await asyncio.sleep(0)
        if done:
            return i
    return None


async def test_a_finished_sentence_ends_the_turn_when_its_transcript_arrives():
    calls = []

    async def transcribe(audio):
        calls.append(len(audio))
        return "What's on my calendar tomorrow?"

    rec = _recorder()
    early = EarlyTranscriber(transcribe, end_seconds=0.55, patience_seconds=1.6)
    ended = await _feed(rec, early, [LOUD] * 10 + [QUIET] * 30)
    # speech 10 frames, then the early transcript starts after 0.25 s of silence and ends the turn at 0.55 s
    assert ended is not None and ended - 10 <= round(0.55 / 0.08) + 1
    assert early.ended_early and early.requests == 1
    assert await early.result(rec, rec.audio()) == "What's on my calendar tomorrow?"
    assert len(calls) == 1  # the early transcript was reused: no second request


async def test_a_sentence_that_trails_off_gets_more_time():
    async def transcribe(audio):
        return "Open the"

    rec = _recorder(patience=1.6)
    early = EarlyTranscriber(transcribe, end_seconds=0.55, patience_seconds=1.6)
    ended = await _feed(rec, early, [LOUD] * 10 + [QUIET] * 40)
    assert ended is not None and (ended - 10) * 0.08 >= 1.6 - 0.01  # waited the full patience
    assert not early.ended_early


async def test_speaking_again_discards_the_early_transcript():
    texts = iter(["Open the", "Open the downloads folder."])
    calls = []

    async def transcribe(audio):
        calls.append(len(audio))
        await asyncio.sleep(0)
        return next(texts)

    rec = _recorder()
    early = EarlyTranscriber(transcribe, end_seconds=0.55, patience_seconds=1.6)
    # "open the" ... (0.4 s pause) ... "downloads folder" ... silence
    ended = await _feed(rec, early, [LOUD] * 6 + [QUIET] * 5 + [LOUD] * 8 + [QUIET] * 30)
    assert ended is not None and early.requests == 2
    final = await early.result(rec, rec.audio())
    assert final == "Open the downloads folder." and calls[1] > calls[0]  # the second covers the whole request


async def test_a_failed_early_request_falls_back_to_the_whole_turn():
    attempts = []

    async def transcribe(audio):
        attempts.append(1)
        if len(attempts) == 1:
            raise RuntimeError("network")
        return "hello"

    rec = _recorder(patience=0.8)
    early = EarlyTranscriber(transcribe, end_seconds=0.55, patience_seconds=0.8)
    assert await _feed(rec, early, [LOUD] * 6 + [QUIET] * 20) is not None
    assert await early.result(rec, rec.audio()) == "hello" and len(attempts) == 2


async def test_the_assistant_uses_the_early_transcript(make_settings):
    stt = FakeSTT(["What's the time?"])  # only ONE answer: a second request would fail the test
    a, lines, hermes = make_assistant(make_settings, [])
    a.stt, a.vad = stt, LevelVad()
    recorder = a._begin_recording()
    for frame in [LOUD] * 8 + [QUIET] * 25:
        a.feed_frame(frame)
        for _ in range(3):
            await asyncio.sleep(0)
        if a._recorder is None:
            break
    audio = await a._finish_recording(recorder)
    assert audio is not None
    assert await a.handle_utterance(audio) is True
    assert hermes.messages[0].startswith("What's the time?")


# ---- conversation control --------------------------------------------------------------------------------

async def test_a_closer_ends_the_conversation_without_hermes(make_settings):
    for said, reply in (("Thanks, that's all.", "Anytime."), ("Stop Xenio.", "Okay."), ("Bye!", "Bye for now.")):
        a, lines, hermes = make_assistant(make_settings, [said])
        assert await a.handle_utterance(SPEECH, follow_up=True) is False
        assert hermes.messages == [] and f"XENIO: {reply}" in lines


async def test_noise_during_a_follow_up_is_ignored_silently(make_settings):
    a, lines, hermes = make_assistant(make_settings, ["Thanks for watching!"])
    assert await a.handle_utterance(SPEECH, follow_up=True) is True  # keep listening
    assert hermes.messages == [] and not any(line.startswith("XENIO:") for line in lines)
    a, lines, hermes = make_assistant(make_settings, ["you"])
    await a.handle_utterance(SPEECH)  # after the wake word the user expects an answer
    assert f"XENIO: {MSG_STT_FAILED}" in lines


async def test_no_is_an_answer_after_a_question(make_settings):
    a, lines, hermes = make_assistant(make_settings, ["Open my downloads", "No."],
                                      hermes=FakeHermes(HermesReply("Do you mean the Downloads folder?")))
    await a.handle_utterance(SPEECH)
    assert await a.handle_utterance(SPEECH, follow_up=True) is True
    assert [m.split("\n")[0] for m in hermes.messages] == ["Open my downloads", "No."]


async def test_closer_ends_conversation_mode_in_the_loop(make_settings):
    from tests.test_voice_assistant import FakeSpeaker, FakeTTS, FireOnce, ScriptedMic
    from app.orchestrator import Orchestrator
    from app.safety.permissions import PermissionGate
    from app.voice.assistant import VoiceAssistant
    from pathlib import Path

    settings = make_settings(XENIO_FOLLOW_UP_SECONDS="5", XENIO_SILENCE_SECONDS="0.4")
    hermes = FakeHermes(HermesReply("It's ten o'clock."))
    lines = []
    script = ([QUIET] * 5 + [_level_frame(300)] * 6 + [_level_frame(300)] * 6 + [QUIET] * 8
              + [_level_frame(300)] * 6 + [QUIET] * 8)
    mic = ScriptedMic(script)
    a = VoiceAssistant(settings, Orchestrator(hermes, PermissionGate(None), Path(settings.hermes.workspace)),
                       FakeSTT(["what's the time", "thanks"]), FakeTTS(), mic, FakeSpeaker(), FireOnce(at=11), None,
                       out=lines.append)
    mic.assistant = a
    run = asyncio.ensure_future(a.run())
    for _ in range(500):
        await asyncio.sleep(0.01)
        if any("when you need me" in line for line in lines):
            break
    run.cancel()
    try:
        await run
    except asyncio.CancelledError:
        pass
    assert [m.split("\n")[0] for m in hermes.messages] == ["what's the time"]  # "thanks" never reached Hermes
    assert "XENIO: Anytime." in lines and any("when you need me" in line for line in lines)


# ---- interrupting ------------------------------------------------------------------------------------------

class PlayingSpeaker:
    def __init__(self):
        self.playing = False
        self.stopped = 0

    async def play(self, pcm, rate):
        return True

    def stop(self):
        self.stopped += 1


def test_talk_over_needs_speech_not_just_a_loud_sound():
    t = TalkOverDetector()
    t.begin_playback()
    for _ in range(30):
        t.update(2, 100)  # no echo: armed
    t.end_playback(interrupted=False)
    assert [t.update(400, 100, speech=False) for _ in range(6)] == [False] * 6  # a door, a cough, music
    assert [t.update(400, 100, speech=True) for _ in range(4)][-1] is True


async def test_talk_over_only_learns_from_real_playback(make_settings):
    a, lines, _ = make_assistant(make_settings, [], speaker=PlayingSpeaker())
    a.vad = LevelVad()
    a.set_state(State.SPEAKING)
    for _ in range(20):  # Hermes still thinking after "One moment.": nothing is playing
        a.feed_frame(QUIET)
    assert a._talkover._levels == [] and a.vad.calls == 0
    a.speaker.playing = True
    a.feed_frame(QUIET)
    assert len(a._talkover._levels) == 1 and a.vad.calls == 1


async def test_words_said_while_interrupting_are_kept(make_settings):
    a, lines, _ = make_assistant(make_settings, [], speaker=PlayingSpeaker())
    a._threshold = 100.0
    a._stop = None
    a.set_state(State.SPEAKING)
    a.speaker.playing = True
    a._talkover.echo_level, a._talkover.echo_peak = 2.0, 5.0  # headphones: talk-over armed
    for _ in range(4):  # "No, I meant..." over XENIO's voice
        a.feed_frame(_level_frame(400))
    assert a.interrupted and a._interrupt_recorder is not None
    recorder = a._interrupt_recorder
    for frame in [_level_frame(400)] * 5 + [QUIET] * 14:  # "...the other one"
        a.feed_frame(frame)
    audio = await a._finish_recording(recorder)
    assert audio is not None and len(audio) >= (4 + 5) * FRAME_SAMPLES  # the first words are in the recording


# ---- connections ------------------------------------------------------------------------------------------

class _Warmable:
    def __init__(self):
        self.warmed = 0

    def warm(self):
        self.warmed += 1


async def test_connections_are_warmed_when_the_user_starts_talking(make_settings):
    a, _, _ = make_assistant(make_settings, [])
    a.stt, a.tts = _Warmable(), _Warmable()
    a._threshold = 100.0
    recorder = a._begin_recording()
    a.feed_frame(QUIET)
    assert a.stt.warmed == 0
    a.feed_frame(LOUD)
    assert a.stt.warmed == 1 and a.tts.warmed == 1
    a.feed_frame(LOUD)
    assert a.stt.warmed == 1  # once per utterance
    recorder.finish()


async def test_warm_up_sends_no_credentials_and_keeps_the_connection():
    seen = []

    def handler(request: httpx.Request):
        seen.append((request.method, str(request.url), request.headers.get("authorization")))
        return httpx.Response(200, json={"text": "hi"})

    settings = STTSettings(api_key=Secret("sk-test-not-real"), api_url="https://api.example.test/v1/audio/transcriptions",
                           model="whisper", language="", timeout=10, max_retries=0)
    stt = OpenAICompatibleSTT(settings, transport=httpx.MockTransport(handler))
    stt.warm()
    stt.warm()  # rate-limited: one warm-up
    await asyncio.sleep(0.05)
    assert seen == [("HEAD", "https://api.example.test/", None)]
    await stt.transcribe(b"RIFF....WAVE")
    stt.warm()  # just used: nothing to warm
    await asyncio.sleep(0.05)
    assert [s[0] for s in seen] == ["HEAD", "POST"] and seen[1][2] == "Bearer sk-test-not-real"
    assert KEEPALIVE_SECONDS >= 60
    await stt.aclose()


async def test_warmer_without_a_loop_or_url_does_nothing():
    warmer = ConnectionWarmer(httpx.AsyncClient(), "")
    warmer.warm()
    assert warmer._task is None


# ---- what music and a TV make up, and a loud room --------------------------------------------------------

def test_words_that_could_not_have_been_said_are_spotted():
    from app.voice.turns import implausible

    made_up = "and I said to him that the thing about the weekend was that nobody really knew " * 5  # 400+ characters
    assert implausible(made_up, 1.9)  # a real night: 0.88 s of sound came back as 442 characters
    assert implausible("thank you thank you thank you thank you thank you", 6.0)  # one phrase over and over
    assert not implausible("Open Spotify", 1.4)
    assert not implausible("Remind me at six to call mom and tell her about the trip to Goa next week", 5.5)


async def test_made_up_words_are_never_acted_on(make_settings):
    made_up = "nobody knows what the weather will be like on the island when the tide comes in " * 6
    a, lines, hermes = make_assistant(make_settings, [made_up])
    assert await a.handle_utterance(SPEECH[: 16_000], follow_up=True) is True  # one second of sound
    assert hermes.messages == [] and not any(line.startswith("XENIO:") for line in lines)  # silently, in a follow-up
    a, lines, hermes = make_assistant(make_settings, [made_up])
    await a.handle_utterance(SPEECH[: 16_000])  # after the wake word the user expects an answer
    assert hermes.messages == [] and f"XENIO: {MSG_STT_FAILED}" in lines


async def test_a_follow_up_needs_as_much_speech_as_words(make_settings):
    from app.voice.turns import too_many_words

    assert too_many_words("I want you to get out of here.", 0.72)  # measured, nobody in the room
    assert not too_many_words("and send it to mom as well please", 1.8)
    assert not too_many_words("yes", 0.3)
    a, lines, hermes = make_assistant(make_settings, ["I want you to get out of here."])
    a._last_speech_s = 0.72
    assert await a.handle_utterance(SPEECH[: 16_000], follow_up=True) is True
    assert hermes.messages == [] and not any(line.startswith("XENIO:") for line in lines)
    a, lines, hermes = make_assistant(make_settings, ["I want you to get out of here."])
    a._last_speech_s = 0.72
    await a.handle_utterance(SPEECH[: 16_000])  # after the wake word it is still heard as said
    assert hermes.messages


async def test_a_turn_you_started_never_acts_on_words_whisper_filled_in(make_settings):
    """2026-12-16: 0.8 s of speech after the page's button came back as an 11-word sentence nobody said."""
    a, lines, hermes = make_assistant(make_settings, ["I'm going to show you what I'm going to show you."])
    a._last_speech_s = 0.8
    assert await a.handle_utterance(SPEECH[: 20_000]) is True
    assert hermes.messages == [] and f"XENIO: {MSG_STT_FAILED}" in lines  # asked again, not acted on
    a, lines, hermes = make_assistant(make_settings, ["Open the downloads folder in Finder please."])
    a._last_speech_s = 1.4  # a quick but real request
    await a.handle_utterance(SPEECH[: 32_000])
    assert hermes.messages


async def test_one_word_then_a_pause_waits_for_the_rest():
    """2026-12-16: a pause after the first word ended the turn; only "What?" was heard."""
    async def transcribe(audio):
        return "What?"

    rec = _recorder(patience=2.0)
    early = EarlyTranscriber(transcribe, end_seconds=0.8, patience_seconds=2.0)
    ended = await _feed(rec, early, [LOUD] * 5 + [QUIET] * 40)
    assert ended is not None and (ended - 5) * 0.08 >= 1.2 - 0.01  # not at 0.8 s: one word is rarely the whole request

    async def stop(audio):
        return "Stop."

    rec = _recorder(patience=2.0)
    early = EarlyTranscriber(stop, end_seconds=0.8, patience_seconds=2.0)
    ended = await _feed(rec, early, [LOUD] * 5 + [QUIET] * 40)
    assert ended is not None and (ended - 5) * 0.08 < 1.2  # "stop" still ends at once


def test_whisper_is_told_xenios_own_words(make_settings):
    from app.voice.assistant import STT_WORDS

    assert "DSA" in STT_WORDS and "LeetCode" in STT_WORDS


def test_a_loud_room_keeps_the_microphone_shut_until_the_wake_word(make_settings):
    a, _lines, _hermes = make_assistant(make_settings, [])
    a._noise_floor, a._last_noise = 262.0, 260.0  # a quiet room, measured
    assert a.room_is_loud() is False
    a._last_noise = 1637.0  # the same room with music on, measured
    assert a.room_is_loud() is True


def test_while_working_xenio_says_something_fitting_and_never_the_same_thing_twice_in_a_row():
    from app.voice.live import ACKNOWLEDGMENTS, FillerBank, ack_kind

    assert ack_kind("what's the capital of Peru?") == "question"
    assert ack_kind("open Spotify") == "action"
    assert ack_kind("search for the latest iPhone news") == "lookup"
    assert ack_kind("write an email to my landlord") == "make"
    bank = FillerBank.__new__(FillerBank)
    import random
    bank._rng, bank._recent_acks = random.Random(7), []
    bank._audio = {phrase: (None, 0) for phrase in ACKNOWLEDGMENTS}
    said = [bank.acknowledgment("open the downloads folder") for _ in range(8)]
    assert all(s in ("On it.", "Sure, doing that now.", "Coming right up.", "Alright.") for s in said)  # fits an action
    assert all(said[i] not in said[max(0, i - 3):i] for i in range(len(said)))  # none of the last three again
    assert len(set(bank.acknowledgment("why is the sky blue?") for _ in range(4))) == 4  # a question gets its own words


def test_an_apology_is_a_courtesy_not_a_request():
    """2026-12-13: "Sorry." went to the model, or was refused as too short to tell."""
    from app.voice.turns import courtesy_reply

    for said in ("Sorry.", "Sorry Xenio.", "Oh, I'm so sorry.", "My bad.", "Oops, sorry about that.", "Sorry, thank you."):
        assert classify_utterance(said) == "courtesy", said
    assert courtesy_reply("Sorry.") == "No worries."
    assert classify_utterance("Sorry, open Safari.") == "request"
    assert classify_utterance("Why are you sorry?") == "request"
    assert classify_utterance("Thank you.") == "closer"  # thanks still closes the conversation


async def test_each_early_transcript_is_handed_on_before_the_turn_ends():
    """The real-time agent plans on what was said so far (app.realtime: Skydive starts while you are still talking)."""
    heard = []

    async def transcribe(audio):
        return "search for headphones"

    rec = _recorder()
    early = EarlyTranscriber(transcribe, end_seconds=0.55, patience_seconds=1.6, on_early=heard.append)
    ended = await _feed(rec, early, [LOUD] * 10 + [QUIET] * 30)
    assert heard == ["search for headphones"]  # once, at the first pause
    assert ended is not None


async def test_who_has_spoken_for_a_while_may_think_between_two_sentences():
    """2026-12-24: a long request stopped after 15 s, or at the first full stop."""
    async def transcribe(audio):
        return "I built a bus tracker for my college."

    def turn(*frames):
        rec = UtteranceRecorder(silence_seconds=2.0, max_seconds=300, start_timeout=6, vad=LevelVad())
        return _feed(rec, EarlyTranscriber(transcribe, end_seconds=0.8, patience_seconds=2.0), [f for part in frames for f in part])

    talk = [LOUD] * 200  # 16 s
    assert await turn(talk, [QUIET] * 20, talk, [QUIET] * 40) > 420  # 1.6 s of thinking is no end
    assert await turn([LOUD] * 20, [QUIET] * 40) <= 20 + 12  # a short order goes at once


def test_a_television_does_not_keep_a_long_turn_open():
    rec = UtteranceRecorder(silence_seconds=2.0, max_seconds=300, start_timeout=6, vad=LevelVad())
    you, far = np.full(1280, 6000, np.int16), np.full(1280, 500, np.int16)
    frames = [you] * 160 + [far] * 400
    ended = next((i for i, f in enumerate(frames, 1) if rec.feed(f)), None)
    assert ended is not None and ended <= 160 + 26
