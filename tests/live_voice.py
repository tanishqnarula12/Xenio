"""XENIO speaks, and has to understand itself: python tests/live_voice.py
The real voice and the real ears that `xenio setup` fetches, without a microphone or speakers. For Windows and Linux, where the ears are Moonshine."""

from __future__ import annotations

import asyncio
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

SAID = ["Open the calendar and tell me what is planned for tomorrow.", "Your meeting with the design team starts in ten minutes."]


def words(text: str) -> list[str]:
    return re.findall(r"[a-z]+", text.lower().replace("10", "ten"))


async def main() -> int:
    from app.config import load_settings
    from app.firstrun import fetch_models
    from app.voice.kokoro import MODEL_DIR, available
    from app.voice.local_stt import MOONSHINE_NAME, MoonshineSTT, moonshine_present
    from app.voice.local_tts import LocalKokoroTTS

    settings = load_settings()
    where = settings.models_dir
    if not available(where / MODEL_DIR) or not moonshine_present(where):
        print("not everything is here yet, so it is fetched now")
        print("missing after that:", fetch_models(settings) or "nothing")
    voice, ears = LocalKokoroTTS(where / MODEL_DIR), MoonshineSTT(where / MOONSHINE_NAME)
    bad = 0
    for sentence in SAID:
        started = time.monotonic()
        wav = await voice.sample(sentence, "af_bella")
        spoken = time.monotonic()
        heard = await ears.transcribe(wav)
        done = time.monotonic()
        want, got = words(sentence), words(heard)
        share = sum(w in got for w in want) / len(want)
        bad += share < 0.8
        print(f"{'ok  ' if share >= 0.8 else 'FAIL'} said in {spoken - started:.1f} s, heard in {done - spoken:.1f} s: {heard!r}")
    print("XENIO understands itself" if not bad else "XENIO did not understand itself")
    return bool(bad)


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
