"""The voice that you choose in Settings (issue 1): from the next sentence on, and the same one on your Mac, your server and your phone."""

import asyncio
import json
from types import SimpleNamespace

import numpy as np
import pytest

from app.voice.kokoro import ENGLISH, VOICES
from app.voice.live import FillerBank
from app.voice.local_tts import LocalKokoroTTS, RoutedTTS, wav_bytes
from app.voice.tts import TTSError, voice_of
from tests.test_ui_backend import call, settings, stack, wait_for  # noqa: F401 - fixture


class Engine:
    def __init__(self):
        self.said = []

    def generate(self, text, sid, speed):
        self.said.append((text, VOICES[sid]))
        return SimpleNamespace(samples=np.full(2400, 0.1, dtype=np.float32), sample_rate=24000)


class Remote:
    voice = "af_bella"

    def use_voice(self, voice):
        self.voice = voice


def test_only_the_english_ones_can_be_chosen_and_their_numbers_stay():
    assert len(ENGLISH) == 28 and VOICES[:28] == list(ENGLISH) and "hf_alpha" not in ENGLISH


def test_a_new_voice_speaks_from_the_next_sentence_and_a_sample_changes_nothing(tmp_path):
    engine, remote = Engine(), Remote()
    tts = RoutedTTS(LocalKokoroTTS(tmp_path, voice="af_heart", engine=engine), remote)
    asyncio.run(tts.synthesize("One."))
    assert asyncio.run(tts.sample("Two.", "bm_george")).startswith(b"RIFF") and tts.current_voice() == "af_heart"
    tts.use_voice("am_adam")
    asyncio.run(tts.synthesize("Three."))
    assert [v for _, v in engine.said] == ["af_heart", "bm_george", "am_adam"] and remote.voice == "am_adam"
    tts.use_voice("nobody")
    assert tts.local.voice == "am_adam"
    with pytest.raises(TTSError):
        asyncio.run(tts.sample("Two.", "nobody"))
    assert voice_of(tts, SimpleNamespace(voice="x")) == "am_adam" and voice_of(None, SimpleNamespace(voice="x")) == "x"


def test_the_quick_phrases_are_made_again_and_never_in_the_wrong_voice(tmp_path):
    """XENIO's "One moment" comes from a store of sounds. After a change it must not go on in the old voice."""
    now = {"voice": "a"}
    made = []

    class Tts:
        async def synthesize(self, text):
            voice = now["voice"]
            await asyncio.sleep(0)
            made.append((voice, text))
            return wav_bytes(np.full(100, 1 if voice == "a" else 2, dtype=np.int16), 24000)

    async def go():
        bank = FillerBank(Tts(), tmp_path, "a", ("One.", "Two."))
        await bank.warm()
        assert bank.get("One.")[0][0] == 1
        now["voice"] = "b"
        bank.use_voice("b")
        assert bank.get("One.") is None  # rather nothing than the old one
        first = asyncio.ensure_future(bank.warm())
        await asyncio.sleep(0)
        now["voice"] = "c"  # and you change your mind while they are made
        bank.use_voice("c")
        await asyncio.gather(first, bank.warm())
        again = FillerBank(Tts(), tmp_path, "b", ("One.", "Two."))
        return bank, sorted(p.name for p in tmp_path.iterdir()), again._path("One.").name

    bank, files, of_b = asyncio.run(go())
    assert bank.get("One.")[0][0] == 2 and len(files) == 4 and of_b not in files  # nothing half way is kept under b's name


def test_the_choice_is_kept_used_at_once_and_goes_to_the_server(stack, tmp_path):  # noqa: F811
    s, ctl, engine = stack.server, stack.ctl, Engine()
    before, voice = ctl.tts, ctl.voice
    warmed = []

    async def warm():
        warmed.append(bank.voice)
    bank = SimpleNamespace(voice="", warm=warm)
    bank.use_voice = lambda v: setattr(bank, "voice", v)
    ctl.tts, ctl.voice = LocalKokoroTTS(tmp_path, voice=ctl.settings.tts.voice, engine=engine), SimpleNamespace(fillers=bank, hush=lambda: None, talk_back=False, wake_enabled=True, wake_available=True)
    try:
        assert ctl.voice_info()["voices"] == list(ENGLISH) and ctl.voice_info()["default_voice"] == ctl.settings.tts.voice
        assert call(s, "PUT", "/api/v1/settings", {"voice": "hf_alpha"})[0] == 422
        assert call(s, "POST", "/api/v1/voice/speak", {"text": "Hi.", "voice": "bf_emma"})[0] == 200 and engine.said[-1][1] == "bf_emma"
        assert call(s, "POST", "/api/v1/voice/speak", {"text": "Hi.", "voice": "../x"})[0] == 422
        assert ctl.speaking_voice() == ctl.settings.tts.voice
        assert call(s, "PUT", "/api/v1/settings", {"voice": "bm_george"})[1]["voice"] == "bm_george"
        assert ctl.speaking_voice() == "bm_george" and wait_for(lambda: warmed == ["bm_george"])
        assert call(s, "POST", "/api/v1/voice/speak", {"text": "Hi."})[0] == 200 and engine.said[-1][1] == "bm_george"
        assert json.loads(ctl._settings_file.read_text())["voice"] == "bm_george"  # and after the next start, see _use_voice in its __init__
        assert call(s, "PUT", "/api/v1/settings", {"motion": "full"})[0] == 200 and warmed == ["bm_george"]
        call(s, "PUT", "/api/v1/settings", {"voice": ""})
        assert ctl.speaking_voice() == ctl.settings.tts.voice
    finally:
        ctl.tts, ctl.voice = before, voice
