"""2026-12-15, the user: "XENIO's TTS is lagging while speaking". nabh.cloud sent audio at 0.13x real time, so speech played as it
streamed stopped mid-sentence. English is now spoken by Kokoro on this Mac; a slow stream waits until it can play without a gap."""

import asyncio
import io
import wave
from types import SimpleNamespace

import numpy as np
import pytest

from app.voice import local_tts
from app.voice.live import SpeechQueue, ready_to_play
from app.voice.local_tts import VOICES, LocalKokoroTTS, RoutedTTS
from app.voice.tts import OpenAICompatibleTTS, TTSError, create_tts


class FakeEngine:
    def __init__(self, fail=False):
        self.calls, self.fail = [], fail

    def generate(self, text, sid, speed):
        self.calls.append((text, sid, speed))
        if self.fail:
            raise RuntimeError("model file is broken")
        return SimpleNamespace(samples=[0.1] * 2400, sample_rate=24000)


class FakeRemote:
    def __init__(self):
        self.said = []

    def can_speak(self, text):
        return True

    def voice_for(self, text):
        return "hf_alpha"

    async def synthesize(self, text):
        self.said.append(text)
        return b"RIFF-remote"

    async def synthesize_stream(self, text):
        self.said.append(text)
        yield 24000, np.zeros(240, dtype=np.int16)

    def warm(self):
        pass

    async def aclose(self):
        pass


def model_folder(tmp_path):
    d = tmp_path / "data" / "models" / local_tts.MODEL_DIR
    (d / "espeak-ng-data").mkdir(parents=True)
    for name in ("model.int8.onnx", "voices.bin", "tokens.txt", "lexicon-us-en.txt"):
        (d / name).write_bytes(b"x")
    return d


class TestTheLocalVoice:
    def test_it_speaks_in_the_configured_voice_and_gives_real_wav(self, tmp_path):
        engine = FakeEngine()
        tts = LocalKokoroTTS(tmp_path, voice="af_heart", speed=1.05, engine=engine)
        audio = asyncio.run(tts.synthesize("Hello there."))
        with wave.open(io.BytesIO(audio)) as f:
            assert f.getframerate() == 24000 and f.getnframes() == 2400 and f.getsampwidth() == 2
        assert engine.calls == [("Hello there.", VOICES.index("af_heart"), 1.05)] and VOICES.index("af_bella") == 2

    def test_an_unknown_voice_falls_back_to_bella_and_hindi_is_not_its_to_speak(self, tmp_path):
        tts = LocalKokoroTTS(tmp_path, voice="not_a_voice", engine=FakeEngine())
        assert tts.voice == "af_bella"
        assert tts.can_speak("It's 9:30 — “done”, café.") and not tts.can_speak("नमस्ते, कैसे हो?")

    def test_english_here_hindi_remote_and_a_broken_model_hands_over_for_good(self, tmp_path):
        engine, remote = FakeEngine(), FakeRemote()
        routed = RoutedTTS(LocalKokoroTTS(tmp_path, engine=engine), remote)

        async def run():
            english = [p async for p in routed.synthesize_stream("Good morning.")]
            hindi = [p async for p in routed.synthesize_stream("सुप्रभात")]
            return english, hindi

        english, hindi = asyncio.run(run())
        assert len(english) == 1 and english[0][0] == 24000 and remote.said == ["सुप्रभात"] and len(hindi) == 1
        engine.fail = True
        assert asyncio.run(routed.synthesize("Still talking.")) == b"RIFF-remote"
        engine.fail = False
        asyncio.run(routed.synthesize("And again."))
        assert remote.said[-1] == "And again."  # once broken, the remote voice keeps speaking

    def test_a_symbol_or_emoji_never_sends_english_to_the_old_remote_voice(self, tmp_path):
        """2026-12-16: "still the old voice playing": one ₹ or emoji made the whole brief go to the remote voice."""
        engine, remote = FakeEngine(), FakeRemote()
        routed = RoutedTTS(LocalKokoroTTS(tmp_path, engine=engine), remote)
        asyncio.run(routed.synthesize("You spent ₹4 today • streak 12 days 🔥. It's 12°C."))
        assert remote.said == []
        assert engine.calls[-1][0] == "You spent rupees 4 today, streak 12 days. It's 12 degrees C."
        asyncio.run(routed.synthesize("नमस्ते, कैसे हो?"))
        assert remote.said == ["नमस्ते, कैसे हो?"]  # another script still goes to the remote voice, unchanged

    def test_without_a_remote_voice_a_local_failure_is_said(self, tmp_path):
        routed = RoutedTTS(LocalKokoroTTS(tmp_path, engine=FakeEngine(fail=True)), None)
        with pytest.raises(TTSError, match="local voice failed"):
            asyncio.run(routed.synthesize("Hello."))


class TestWhichVoiceIsUsed:
    def test_remote_only_without_the_model(self, make_settings):
        assert isinstance(create_tts(make_settings().tts), OpenAICompatibleTTS)

    def test_local_for_english_when_the_model_is_there(self, make_settings, tmp_path):
        model_folder(tmp_path)
        tts = create_tts(make_settings().tts)
        assert isinstance(tts, RoutedTTS) and isinstance(tts.remote, OpenAICompatibleTTS) and tts.local.voice == "af_bella"

    def test_the_remote_voice_can_be_chosen(self, make_settings, tmp_path):
        model_folder(tmp_path)
        assert isinstance(create_tts(make_settings(TTS_ENGINE="remote").tts), OpenAICompatibleTTS)
        local_only = create_tts(make_settings(TTS_ENGINE="local").tts)
        assert isinstance(local_only, RoutedTTS) and local_only.remote is None


class TestNoGapsWhenTheStreamIsSlow:
    def test_a_fast_stream_starts_at_once_a_slow_one_waits(self):
        text = "x" * 62  # about 4 s of speech
        assert ready_to_play(text, got_seconds=1.0, elapsed=0.4, ahead_seconds=0)        # 2.5x real time: play now
        assert not ready_to_play(text, got_seconds=0.5, elapsed=3.0, ahead_seconds=0)    # 0.17x: it would run dry
        assert ready_to_play(text, got_seconds=0.5, elapsed=3.0, ahead_seconds=30)       # what is still playing covers it
        assert not ready_to_play(text, got_seconds=0.0, elapsed=1.0, ahead_seconds=5)

    def test_a_slow_sentence_is_held_until_it_can_play_through(self):
        class SlowTTS:
            async def synthesize_stream(self, text):
                for _ in range(4):
                    await asyncio.sleep(0.05)  # 0.05 s of audio every 0.05 s... at a tenth of the size: 0.1x real time
                    yield 24000, np.zeros(120, dtype=np.int16)

        class Speaker:
            def __init__(self):
                self.got = []

            async def play(self, pcm, rate):
                self.got.append(len(pcm))
                return True

        speaker = Speaker()
        q = SpeechQueue(SlowTTS(), speaker)

        async def run():
            q.say("A sentence that takes a while to arrive.")
            await q.drain()

        asyncio.run(run())
        assert speaker.got == [120, 120, 120, 120]  # all of it, in order, nothing lost while it was held
