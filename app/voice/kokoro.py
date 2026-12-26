"""Kokoro v1.0, XENIO's own voice, as it runs on this Mac (app/voice/local_tts.py) and on your server (app/cloud/voice.py): the same model, the same
speaker, the same cleaning of the words. Only sherpa-onnx is needed, and only once something is said."""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path

MODEL_DIR = "kokoro-int8-multi-lang-v1_0"
# Kokoro v1.0's voices in the model's own order (its metadata, "speaker2id"): the index is the speaker id
VOICES = ("af_alloy af_aoede af_bella af_heart af_jessica af_kore af_nicole af_nova af_river af_sarah af_sky am_adam am_echo am_eric "
          "am_fenrir am_liam am_michael am_onyx am_puck am_santa bf_alice bf_emma bf_isabella bf_lily bm_daniel bm_fable bm_george "
          "bm_lewis ef_dora em_alex ff_siwis hf_alpha hf_beta hm_omega hm_psi if_sara im_nicola jf_alpha jf_gongitsune jf_nezumi "
          "jf_tebukuro jm_kumo pf_dora pm_alex pm_santa zf_xiaobei zf_xiaoni zf_xiaoxiao zf_xiaoyi zm_yunjian zm_yunxi zm_yunxia "
          "zm_yunyang em_santa").split()
ENGLISH = tuple(v for v in VOICES if v[0] in "ab")  # American and British: those you can choose in Settings (the others are for other languages)
LATIN_ONLY = re.compile(r"^[\x00-\x7F -ɏ‐-›€]*$")  # English and Latin text, punctuation, quotes, dashes
# 2026-12-16 ("still the old voice playing"): one ₹ or emoji sent a whole English sentence to the remote voice. Symbols are now
# said or dropped here; only letters of another script (Hindi, Chinese...) still go to the remote voice.
_SAID = {"₹": " rupees ", "£": " pounds ", "¥": " yen ", "°": " degrees ", "×": " times ", "→": ", ", "←": ", ", "•": ", ", "·": ", ", "…": "..."}


def cleaned(text: str) -> str:
    """The text with symbols said in words or dropped (emoji, pictographs, arrows): what Kokoro reads."""
    out = []
    for ch in text or "":
        if ch in _SAID:
            out.append(_SAID[ch])
        elif LATIN_ONLY.match(ch) or unicodedata.category(ch)[0] in "LMN":  # letters of another script stay, so they are routed away
            out.append(ch)
        elif unicodedata.category(ch) == "Zs":
            out.append(" ")
        # anything else (emoji, symbols, marks) is not read aloud
    return re.sub(r"\s+([,.!?])", r"\1", re.sub(r"[ \t]{2,}", " ", "".join(out))).strip()


def can_speak(text: str) -> bool:
    return bool(LATIN_ONLY.match(cleaned(text)))


def available(directory: Path) -> bool:
    """The model's files are all in ``directory``."""
    d = Path(directory)
    return all((d / f).exists() for f in ("model.int8.onnx", "voices.bin", "tokens.txt", "lexicon-us-en.txt", "espeak-ng-data"))


def engine(directory: Path, threads: int):
    """Loaded: generate(text, sid, speed) -> .samples, .sample_rate."""
    import sherpa_onnx as so

    d = Path(directory)
    kokoro = so.OfflineTtsKokoroModelConfig(model=str(d / "model.int8.onnx"), voices=str(d / "voices.bin"), tokens=str(d / "tokens.txt"),
                                            data_dir=str(d / "espeak-ng-data"), lexicon=str(d / "lexicon-us-en.txt"), lang="en-us")
    return so.OfflineTts(so.OfflineTtsConfig(model=so.OfflineTtsModelConfig(kokoro=kokoro, num_threads=threads, provider="cpu")))
