"""A chat's name, the way Claude and ChatGPT name theirs (2026-12-15, the user: "the chat title must be professional, not my first message").

Two steps. The moment a chat starts it gets a tidy provisional name from its first words, with no model: fillers and greetings dropped ("bro",
"hey", "please", "can you"), emoticons and "!!" gone, a capital first letter. After XENIO's first answer a fast Nabh model is asked once, in
the background, for a short topic title ("Heatmap Day Details", "Python Async Debugging"); what comes back is checked and tidied before it is
used. No model, a slow one or a strange answer: the provisional name stays. A name the user gave is never replaced.
"""

from __future__ import annotations

import logging
import re

log = logging.getLogger(__name__)

MAX_CHARS = 48          # a provisional name: cut at a word under this
TITLE_MAX = 60          # a model's title longer than this is not used
TIMEOUT = 15.0          # seconds each model gets
FREE_MODEL = "nvidia/nemotron-3.5-super-vl:free"  # OpenRouter's free model XENIO already uses for short answers: about 2-3 s
_EMOTICON = re.compile(r"(?<!\w)[:;=8xX][-']?[)(DPpOo0/\\|*3\]\[mM](?!\w)|[☀-➿\U0001F000-\U0001FAFF]")
_FILLER_ANYWHERE = re.compile(r"\b(?:bro|bruh|bhai|dude|yaar|pls|plz|please|kindly)\b[,!.]*", re.IGNORECASE)
_OPENERS = re.compile(
    r"^(?:hey|hi|hello|yo|ok(?:ay)?|so|and|also|xenio|now|just|one more thing|one thing|listen|"
    r"can you|could you|would you|will you|can u|could u|i want you to|i need you to|i want to|i'd like you to|help me(?: to)?)\b[\s,!.:-]*",
    re.IGNORECASE)
_PUNCT_RUN = re.compile(r"([!?.,])\1+")


def provisional(words: str) -> str:
    """How the chat began, tidied: no model."""
    line = _EMOTICON.sub(" ", str(words or ""))
    line = _FILLER_ANYWHERE.sub(" ", line)
    line = " ".join(line.split())
    for _ in range(6):  # "ok so can you ..." loses every opener
        cut = _OPENERS.sub("", line, count=1).lstrip(" ,!.:-")
        if cut == line or len(cut.split()) < 2:  # "hello there" stays itself
            break
        line = cut
    line = _PUNCT_RUN.sub(r"\1", line).strip(" ,;:-!?.") or " ".join(str(words or "").split()).strip(" ,;:-!?.")
    if not line:
        return "New chat"
    if len(line) > MAX_CHARS:
        line = line[:MAX_CHARS].rsplit(" ", 1)[0].rstrip(" ,;:-")
    return line[0].upper() + line[1:]


_ASK = ("You name chat conversations, the way Claude and ChatGPT do. Reply with only the title: 2 to 6 words, Title Case, naming the topic "
        "(not the user's tone), no quotes, no emoji, no ending punctuation, no word like 'Chat' or 'Conversation'. Write it in English unless the "
        "conversation is in another language. Examples: 'Python Async Debugging', 'Weekly DSA Progress Report', 'Trip Plan for Goa'.")


def tidy(answer: str) -> str | None:
    """A model's title, checked: one short line of words, else nothing."""
    line = str(answer or "").strip().splitlines()[0] if str(answer or "").strip() else ""
    line = re.sub(r"^(?:title\s*:\s*)", "", line, flags=re.IGNORECASE)
    line = line.strip().strip("\"'`*#").strip().rstrip(".!?:;,")
    line = " ".join(_EMOTICON.sub(" ", line).split())
    if not line or len(line) > TITLE_MAX or len(line.split()) > 10 or "http" in line.lower() or "<" in line:
        return None
    return line


def _models() -> list[tuple[object, str]]:
    """Who is asked, in order: OpenRouter's free model (fast), then Nabh's fast model (2026-12-15: Nabh's timed out twice in a row)."""
    out: list[tuple[object, str]] = []
    try:
        from app.code.models import PROVIDERS, key_for
        from app.integrations.nabh import Nabh

        key = key_for("openrouter")
        if key:
            out.append((Nabh(key, PROVIDERS["openrouter"]), FREE_MODEL))
    except Exception:  # noqa: BLE001 - no free model: Nabh alone
        log.debug("No OpenRouter client for chat titles", exc_info=True)
    from app.integrations import nabh

    paid = nabh.client()
    if paid is not None:
        out.append((paid, paid.fast_model))
    return out


def make_title(first_user: str, first_reply: str) -> str | None:
    """A short topic title from the first exchange; None when no model gives a good one."""
    said = f"User: {str(first_user)[:1500]}\n\nAssistant: {str(first_reply)[:1500]}"
    for model, name in _models():
        try:
            answer = model.chat([{"role": "system", "content": _ASK}, {"role": "user", "content": said}],
                                model=name, max_tokens=24, temperature=0.2, timeout=TIMEOUT)
        except Exception as exc:  # noqa: BLE001 - the next model, or the provisional name stays
            log.info("No chat title from %s: %s", name, type(exc).__name__)
            continue
        title = tidy(answer)
        if title:
            return title
    return None
