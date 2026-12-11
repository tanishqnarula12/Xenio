"""Voice ID (app/voice/voiceid.py): XENIO acts on spoken requests and spoken approvals only in its owner's voice.

The speaker model is faked (a voice is a fixed direction in 192 numbers); its HTTP side is checked against a mock
transport. The engine, the controller and the server are real."""

import asyncio
import json
import os
import stat
from types import SimpleNamespace

import httpx
import numpy as np
import pytest

from app.voice.assistant import MSG_ACCESS_DENIED, MSG_NOT_OWNER, MSG_TOO_SHORT_TO_TELL, MSG_VOICE_UNCHECKED
from app.voice.audio import encode_wav
from app.voice.voiceid import DEFAULT_THRESHOLD, LOWEST_THRESHOLD, SpeakerModel, VoiceId, VoiceIdError, threshold_for
from tests.test_ui_backend import call, stack  # noqa: F401 - fixtures
from tests.test_engineering_service import repo, settings  # noqa: F401 - fixtures
from tests.test_ui_voice import engine_for, on_loop
from tests.test_voice_assistant import FakeTTS, make_assistant

RNG = np.random.default_rng(7)
OWNER = RNG.normal(size=192)
STRANGER = RNG.normal(size=192)


def voice(base, wobble=0.25, seed=0):
    """One recording of a speaker: their direction plus a little of the day's noise."""
    return base + wobble * np.linalg.norm(base) / np.sqrt(192) * np.random.default_rng(seed).normal(size=192)


class FakeModel:
    configured = True

    def __init__(self):
        self.speaker = OWNER
        self.calls = 0
        self.last_len = 0
        self.fail: Exception | None = None

    async def embed(self, wav):
        self.calls += 1
        self.last_len = len(wav)
        if self.fail:
            raise self.fail
        return voice(self.speaker, seed=self.calls), 2.0

    async def aclose(self):
        pass


async def enrol(vid):
    for _ in range(3):
        await vid.add_sample(b"wav", 3.0)
    vid.finish_enrolment()
    return vid


def enrolled(tmp_path, model=None):
    return asyncio.run(enrol(VoiceId(tmp_path, model or FakeModel())))


# ---- the voiceprint ---------------------------------------------------------------------------------------------------

def test_three_phrases_make_a_voiceprint_kept_owner_only(tmp_path):
    vid = enrolled(tmp_path)
    assert vid.active and vid.enrolled
    mode = stat.S_IMODE(os.stat(tmp_path / "voiceid.json").st_mode)
    assert mode == 0o600  # a biometric: readable by the owner only
    saved = json.loads((tmp_path / "voiceid.json").read_text())
    assert len(saved["voiceprint"]) == 192 and saved["enabled"] is True
    again = VoiceId(tmp_path, FakeModel())  # read back after a restart
    assert again.active and again.threshold == vid.threshold


def test_the_owner_passes_and_a_stranger_does_not(tmp_path):
    model = FakeModel()
    vid = enrolled(tmp_path, model)
    you = asyncio.run(vid.check(b"wav", 2.0))
    assert you.kind == "you" and you.trusted and you.score > 0.8
    model.speaker = STRANGER
    other = asyncio.run(vid.check(b"wav", 2.0))
    assert other.kind == "not_you" and not other.trusted and other.score < 0.3


def test_too_short_to_tell_is_not_trusted_and_costs_no_call(tmp_path):
    model = FakeModel()
    vid = enrolled(tmp_path, model)
    before = model.calls
    v = asyncio.run(vid.check(b"wav", 0.7))
    assert v.kind == "unsure" and not v.trusted and model.calls == before


def test_when_the_model_cannot_be_reached_nothing_is_trusted(tmp_path):
    model = FakeModel()
    vid = enrolled(tmp_path, model)
    model.fail = VoiceIdError("the speaker model could not be reached")
    v = asyncio.run(vid.check(b"wav", 2.0))
    assert v.kind == "error" and not v.trusted and "reached" in v.why


def test_off_checks_nothing_and_forget_deletes_the_file(tmp_path):
    model = FakeModel()
    vid = enrolled(tmp_path, model)
    vid.set_enabled(False)
    assert asyncio.run(vid.check(b"wav", 2.0)).kind == "off"
    assert asyncio.run(vid.check(b"wav", 2.0, force=True)).kind == "you"  # Settings' Test still works
    vid.forget()
    assert not (tmp_path / "voiceid.json").exists() and not vid.enrolled
    with pytest.raises(VoiceIdError):
        vid.set_enabled(True)


def test_phrases_from_two_people_are_refused(tmp_path):
    model = FakeModel()
    vid = VoiceId(tmp_path, model)

    async def go():
        await vid.add_sample(b"wav", 3.0)
        model.speaker = STRANGER
        await vid.add_sample(b"wav", 3.0)
        model.speaker = OWNER
        await vid.add_sample(b"wav", 3.0)

    asyncio.run(go())
    with pytest.raises(VoiceIdError, match="one voice"):
        vid.finish_enrolment()
    assert not vid.enrolled


def test_short_phrases_and_too_few_are_refused(tmp_path):
    vid = VoiceId(tmp_path, FakeModel())
    with pytest.raises(VoiceIdError, match="too short"):
        asyncio.run(vid.add_sample(b"wav", 1.2))
    with pytest.raises(VoiceIdError, match="all 3"):
        vid.finish_enrolment()


def test_threshold_is_060_lowered_only_for_a_varied_voice_and_never_under_045():
    assert threshold_for([OWNER, OWNER * 2, OWNER + 0.01]) == DEFAULT_THRESHOLD
    varied = [voice(OWNER, 0.9, s) for s in range(3)]
    t = threshold_for(varied)
    assert LOWEST_THRESHOLD <= t < DEFAULT_THRESHOLD
    assert threshold_for([OWNER, STRANGER, -OWNER]) == LOWEST_THRESHOLD


def test_an_unreadable_file_starts_without_a_voiceprint(tmp_path):
    (tmp_path / "voiceid.json").write_text("{not json")
    assert not VoiceId(tmp_path, FakeModel()).enrolled


# ---- Nabh's endpoint ----------------------------------------------------------------------------------------------------

def test_speaker_model_posts_the_wav_and_reads_192_numbers():
    seen = {}

    def handler(request: httpx.Request):
        seen["url"], seen["auth"] = str(request.url), request.headers["Authorization"]
        seen["body"] = request.content
        return httpx.Response(200, json={"model": "speechbrain/spkrec-ecapa-voxceleb", "dim": 192, "duration_s": 2.5,
                                         "embedding": [0.1] * 192})

    m = SpeakerModel("nbh_testkey123456", "https://api.nabh.cloud/v1/", transport=httpx.MockTransport(handler))
    vec, secs = asyncio.run(m.embed(b"RIFFdata"))
    assert seen["url"] == "https://api.nabh.cloud/v1/audio/speaker/embed" and seen["auth"] == "Bearer nbh_testkey123456"
    assert b'name="file"' in seen["body"] and b"RIFFdata" in seen["body"]
    assert vec.shape == (192,) and secs == 2.5


@pytest.mark.parametrize("status,words", [(400, "too short"), (401, "refused"), (500, "answered 500")])
def test_speaker_model_errors_are_words_without_the_key(status, words):
    m = SpeakerModel("nbh_testkey123456", "https://x/v1",
                     transport=httpx.MockTransport(lambda r: httpx.Response(status, text="Bearer nbh_testkey123456 bad")))
    with pytest.raises(VoiceIdError) as err:
        asyncio.run(m.embed(b"x"))
    assert words in str(err.value) and "nbh_" not in str(err.value)


def test_no_key_no_model(tmp_path):
    from app.voice.voiceid import create_voice_id

    s = SimpleNamespace(data_dir=tmp_path, nabh=SimpleNamespace(api_key=SimpleNamespace(reveal=lambda: ""), base_url="https://x"))
    vid = create_voice_id(s)
    assert vid.model is None and vid.status()["configured"] is False


def test_the_real_settings_give_voice_id_its_key(tmp_path):
    """The Nabh key sits at settings.hermes.nabh: read through the real loader, not a hand-made namespace (the 2026-12-11 bug)."""
    from app.config import load_settings
    from app.voice.voiceid import create_voice_id

    env = {"HERMES_COMMAND": "hermes acp", "XENIO_DATA_DIR": str(tmp_path), "NABH_API_KEY": "nbh_testkey123456",
           "STT_API_URL": "https://api.nabh.cloud/v1/audio/transcriptions", "STT_API_KEY": "nbh_testkey123456"}
    vid = create_voice_id(load_settings(tmp_path / "none.env", environ=env))
    assert vid.status()["configured"] is True


# ---- spoken requests -------------------------------------------------------------------------------------------------------

TWO_SECONDS = np.tile(np.array([3000, -3000], dtype=np.int16), 16000)
HALF_SECOND = TWO_SECONDS[:8000]


async def locked(make_settings, tmp_path, answers, speaker=OWNER):
    tts = FakeTTS()
    a, lines, hermes = make_assistant(make_settings, answers, tts=tts)
    model = FakeModel()
    a.voice_id = await enrol(VoiceId(tmp_path, model))
    model.speaker = speaker
    return a, hermes, tts, model


async def test_the_owners_request_goes_through(make_settings, tmp_path):
    a, hermes, _, model = await locked(make_settings, tmp_path, ["what can you do"])
    await a.handle_utterance(TWO_SECONDS)
    assert len(hermes.messages) == 1 and model.calls == 4  # 3 phrases + this request


async def test_someone_else_is_refused_out_loud_and_nothing_is_done(make_settings, tmp_path):
    a, hermes, tts, _ = await locked(make_settings, tmp_path, ["delete my files"], speaker=STRANGER)
    assert await a.handle_utterance(TWO_SECONDS) is True
    assert hermes.messages == [] and tts.texts == [MSG_NOT_OWNER] and MSG_NOT_OWNER.startswith("Access denied")


async def test_someone_else_without_the_wake_word_is_denied_and_the_conversation_ends(make_settings, tmp_path):
    a, hermes, tts, _ = await locked(make_settings, tmp_path, ["and also send the email"], speaker=STRANGER)
    assert await a.handle_utterance(TWO_SECONDS, follow_up=True) is False
    assert hermes.messages == [] and tts.texts == [MSG_ACCESS_DENIED]


async def test_too_short_to_tell_asks_for_more_but_thanks_thats_all_still_closes(make_settings, tmp_path):
    a, hermes, tts, _ = await locked(make_settings, tmp_path, ["open spotify"])
    await a.handle_utterance(HALF_SECOND)
    assert hermes.messages == [] and tts.texts == [MSG_TOO_SHORT_TO_TELL]
    a, hermes, tts, _ = await locked(make_settings, tmp_path, ["thanks, that's all"])
    assert await a.handle_utterance(HALF_SECOND) is False  # closing the conversation is harmless
    assert hermes.messages == []


WAKE_PHRASE = (TWO_SECONDS[:11200], 0.7)  # "Hey XENIO": 0.7 s of the owner's speech before the detector fired


async def test_a_bare_hey_xenio_is_not_refused_and_keeps_listening(make_settings, tmp_path):
    """The 2026-12-11 log: "Hey Xenio." alone (0.56 s) was refused with "say a little longer"."""
    a, hermes, tts, _ = await locked(make_settings, tmp_path, ["Hey Xenio."])
    assert await a.handle_utterance(HALF_SECOND) is True
    assert hermes.messages == [] and tts.texts == []


async def test_a_bare_hey_xenio_in_someone_elses_voice_is_refused(make_settings, tmp_path):
    a, hermes, tts, _ = await locked(make_settings, tmp_path, ["Hey Xenio."], speaker=STRANGER)
    a._pending_wake = WAKE_PHRASE  # with the wake phrase there is enough voice to tell: it is not the owner
    await a.handle_utterance(HALF_SECOND)
    assert hermes.messages == [] and tts.texts == [MSG_NOT_OWNER]


async def test_a_short_request_is_checked_together_with_the_wake_phrase(make_settings, tmp_path):
    a, hermes, tts, model = await locked(make_settings, tmp_path, ["open spotify"])
    a._pending_wake = WAKE_PHRASE
    await a.handle_utterance(HALF_SECOND)  # 0.5 s alone is too short; 0.7 + 0.5 s is enough
    assert len(hermes.messages) == 1 and MSG_TOO_SHORT_TO_TELL not in tts.texts  # answered, not refused
    assert model.last_len > len(encode_wav(HALF_SECOND, 16000))  # the wake phrase was in the clip that was checked
    assert a._pending_wake is None  # used once: the next request is checked on its own words


async def test_hey_xenio_then_a_pause_then_a_short_request(make_settings, tmp_path):
    """"Hey XENIO" ... (XENIO listens) ... "open spotify": the wake phrase carries over to the request."""
    a, hermes, tts, _ = await locked(make_settings, tmp_path, ["Hey Xenio.", "open spotify"])
    a._pending_wake = WAKE_PHRASE
    assert await a.handle_utterance(HALF_SECOND) is True
    assert a._pending_wake is not None
    await a.handle_utterance(HALF_SECOND, follow_up=True)
    assert len(hermes.messages) == 1 and MSG_TOO_SHORT_TO_TELL not in tts.texts


def test_the_wake_phrase_is_kept_from_the_microphone(make_settings, tmp_path):
    a, _, _ = make_assistant(make_settings, [])
    loud, quiet = np.full(1280, 4000, dtype=np.int16), np.zeros(1280, dtype=np.int16)
    a._threshold, a._noise_floor = 400.0, 100.0
    for f in [quiet] * 5 + [loud] * 9 + [quiet] * 4:  # the last 4 frames go into the recording itself
        a._wake_tail.append(f)
    a._keep_wake_phrase()
    audio, speech = a._pending_wake
    assert len(audio) == 14 * 1280 and abs(speech - 9 * 0.08) < 1e-9 and not a._wake_tail


async def test_voice_not_checkable_means_type_it(make_settings, tmp_path):
    a, hermes, tts, model = await locked(make_settings, tmp_path, ["open spotify"])
    model.fail = VoiceIdError("the speaker model did not answer in time")
    await a.handle_utterance(TWO_SECONDS)
    assert hermes.messages == [] and tts.texts == [MSG_VOICE_UNCHECKED]


async def test_with_voice_id_off_everything_works_as_before(make_settings, tmp_path):
    a, hermes, _, model = await locked(make_settings, tmp_path, ["open spotify"], speaker=STRANGER)
    a.voice_id.set_enabled(False)
    calls = model.calls
    await a.handle_utterance(HALF_SECOND)
    assert len(hermes.messages) == 1 and model.calls == calls


# ---- Settings, through the server --------------------------------------------------------------------------------------------

def test_setup_test_and_forget_from_settings(stack, tmp_path):  # noqa: F811
    model = FakeModel()
    stack.ctl._voice_id = VoiceId(tmp_path, model)
    engine = engine_for(stack)

    async def heard():
        return TWO_SECONDS, 2.0

    engine.record_sample = heard
    status, body, _ = call(stack.server, "GET", "/api/v1/voice/id")
    assert status == 200 and body["enrolled"] is False and body["needed"] == 3 and len(body["phrases"]) == 3
    for i in range(3):
        status, body, _ = call(stack.server, "POST", "/api/v1/voice/id", {"op": "sample"})
        assert status == 200 and body["samples"] == i + 1 and len(body["agree"]) == i
    status, body, _ = call(stack.server, "POST", "/api/v1/voice/id", {"op": "finish"})
    assert status == 200 and body["enabled"] is True
    assert engine.voice_id is stack.ctl.voice_id and engine.voice_id.active  # the engine checks every request now
    status, body, _ = call(stack.server, "POST", "/api/v1/voice/id", {"op": "test"})
    assert body["test"]["kind"] == "you"
    model.speaker = STRANGER
    status, body, _ = call(stack.server, "POST", "/api/v1/voice/id", {"op": "test"})
    assert body["test"]["kind"] == "not_you"
    status, body, _ = call(stack.server, "POST", "/api/v1/voice/id", {"op": "forget"})
    assert body["enrolled"] is False and not (tmp_path / "voiceid.json").exists()
    status, body, _ = call(stack.server, "POST", "/api/v1/voice/id", {"op": "test"})
    assert status == 422 and "set up" in json.dumps(body)
    status, body, _ = call(stack.server, "POST", "/api/v1/voice/id", {"op": "nonsense"})
    assert status == 400


def test_a_spoken_approval_in_another_voice_goes_to_the_screen(stack, tmp_path):  # noqa: F811
    model = FakeModel()
    stack.ctl._voice_id = enrolled(tmp_path, model)
    engine = engine_for(stack)
    model.speaker = STRANGER
    said, answers = [], []

    async def speak(text):
        said.append(text)
        return True

    async def record():
        return TWO_SECONDS

    async def transcribe(_audio):
        return "yes, go ahead"

    engine.speak, engine.record_utterance, engine.transcribe_utterance = speak, record, transcribe
    request = SimpleNamespace(description="delete the folder Projects", confined=False)
    on_loop(stack, engine.ask_approval(request, False, answers.append))
    assert answers == []  # never approved by someone else's "yes"
    assert "Say: yes, go ahead" in said[0] and said[-1].startswith("Access denied")
    model.speaker = OWNER
    said.clear()
    on_loop(stack, engine.ask_approval(request, False, answers.append))
    assert answers == [True]
