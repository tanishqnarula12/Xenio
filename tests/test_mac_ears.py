"""Hearing without a key (app/voice/mac_ears.py) and the model downloads (app/voice/models.py)."""

import asyncio
import hashlib
import io
import urllib.error

import numpy as np
import pytest

from app.voice import models
from app.voice.audio import encode_wav
from app.voice.mac_ears import NOT_ALLOWED, AppleSTT, MacEars, locale_for
from app.voice.stt import STTError

WAV = encode_wav(np.ones(40_000, dtype=np.int16))


class Hear:
    def __init__(self, words="open safari", ready=True, failed=""):
        self.words, self.ready, self.failed = words, ready, failed
        self.fed, self.turns, self.open = 0, 0, False

    def prepare(self): pass

    def begin(self):
        assert not self.open, "two recordings at once"
        self.open, self.fed = True, 0
        return True

    def feed(self, frame): self.fed += len(frame)

    async def end(self, timeout):
        await asyncio.sleep(0.01)
        self.open, self.turns = False, self.turns + 1
        return self.words

    async def aclose(self): pass


class Backup:
    async def transcribe(self, audio, **_kw): return "from the backup"
    async def aclose(self): pass


def test_a_whole_recording_goes_in_and_two_wait_for_each_other(tmp_path):
    hear = Hear()

    async def go():
        ears = AppleSTT(tmp_path, "en-IN", hear)
        return await asyncio.gather(ears.transcribe(WAV), ears.transcribe(WAV))

    assert asyncio.run(go()) == ["open safari"] * 2 and hear.turns == 2 and hear.fed == 40_000


def test_not_allowed_says_where_to_allow_it_and_the_backup_hears(tmp_path):
    refused = AppleSTT(tmp_path, "en-IN", Hear(ready=False, failed="speech recognition: denied"))
    with pytest.raises(STTError, match="Privacy & Security > Speech Recognition"):
        asyncio.run(refused.transcribe(WAV))
    assert asyncio.run(MacEars(refused, Backup).transcribe(WAV)) == "from the backup"
    with pytest.raises(STTError) as why:
        asyncio.run(MacEars(refused, lambda: None).transcribe(WAV))
    assert str(why.value) == NOT_ALLOWED


def test_what_is_not_wav_is_left_to_the_others(tmp_path):
    with pytest.raises(STTError, match="not WAV"):
        asyncio.run(AppleSTT(tmp_path, "en-IN", Hear()).transcribe(b"\x1aE\xdf\xa3", content_type="audio/webm"))


@pytest.mark.parametrize("region,language,out", [("en_IN", "", "en-IN"), ("hi_IN@numbers=latn", "en", "en-IN"), ("de_DE", "", "en-US"), ("en-GB", "", "en-GB"), ("", "", "en-US"),
                                                 ("en_IN", "hi", "hi-IN")])
def test_english_as_it_is_spoken_there(region, language, out):
    from types import SimpleNamespace

    assert locale_for(language, run=lambda *_a, **_k: SimpleNamespace(stdout=region + "\n")) == out


# ---- downloads --------------------------------------------------------------------------------------------------------------

DATA = bytes(range(256)) * 4000
SHA = hashlib.sha256(DATA).hexdigest()


class Answer(io.BytesIO):
    def __init__(self, data, status, breaks_at=None):
        super().__init__(data if breaks_at is None else data[:breaks_at])
        self.status, self.headers = status, {"Content-Length": str(len(data))}


def server(*breaks):
    left, asked = list(breaks), []

    def opener(request, timeout):
        start = int((request.get_header("Range") or "bytes=0-")[6:-1])
        asked.append(start)
        return Answer(DATA[start:], 206 if start else 200, left.pop(0) if left else None)

    opener.asked = asked
    return opener


def test_a_broken_download_goes_on_where_it_stopped(tmp_path):
    opener = server(300_000, 100_000)
    out = models.fetch("https://x.example/m", tmp_path / "m", SHA, opener=opener, sleep=lambda _s: None)
    assert out.read_bytes() == DATA and opener.asked == [0, 300_000, 400_000] and not (tmp_path / "m.part").exists()
    assert models.fetch("https://x.example/m", tmp_path / "m", SHA, opener=None) == out  # here already


def test_a_damaged_one_is_never_used(tmp_path):
    with pytest.raises(models.DownloadError, match="damaged"):
        models.fetch("https://x.example/m", tmp_path / "m", "0" * 64, opener=server(), sleep=lambda _s: None)
    assert list(tmp_path.iterdir()) == []


def test_gone_is_said_at_once(tmp_path):
    tried = []

    def opener(request, timeout):
        tried.append(1)
        raise urllib.error.HTTPError("u", 404, "gone", {}, None)

    with pytest.raises(models.DownloadError, match="404"):
        models.fetch("https://x.example/m", tmp_path / "m", SHA, opener=opener, sleep=lambda _s: None)
    assert len(tried) == 1
