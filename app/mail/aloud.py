"""How a notification sounds when XENIO reads it to you: as somebody would say it to you across the room. It calls you "sir"; your name is only in the morning briefing
(2026-12-23, the user). Plain code, no model.
The app on your phone (native/phone) says these words; what stands on the screen stays short. The Mac and the server word it the same way."""

from __future__ import annotations

import re

YOU = "sir"
BYTES = 1500  # a push note holds 3900 with everything else, and Hindi takes three for each letter
_LETTER = re.compile(r"L\w+|mail-(?!trouble)\w+")
_SMALL = {"Your", "An", "A", "The", "How", "No", "Nothing", "One", "This", "Can", "What", "When", "Answering", "It", "Some"}
_TIMES = ((re.compile(r"\bin (\d+) min\b"), lambda m: f"in {m[1]} minute{'' if m[1] == '1' else 's'}"), (re.compile(r"\bXENIO (want|need)s\b"), lambda m: f"I {m[1]}"))


def first(name: object) -> str:
    return str(name or "").strip().split(" ")[0]


_CLOCK = re.compile(r"\b([01]?\d|2[0-3]):([0-5]\d)\b(?! ?[AaPp]\.?[Mm])")


def _hour(m: re.Match) -> str:
    h = int(m[1])
    return f"{h % 12 or 12}{'' if m[2] == '00' else ':' + m[2]} {'PM' if h >= 12 else 'AM'}"


def _ended(text: str) -> str:
    return text if not text or text[-1] in ".!?।:…" else text + "."


def short(text: str, limit: int = BYTES) -> str:
    """As it is said: whole sentences only, and the hour as people name it."""
    text = _CLOCK.sub(_hour, text)  # "16:00" is read as sixteen hundred
    if len(text.encode()) <= limit:
        return text
    cut = text.encode()[:limit].decode("utf-8", "ignore")
    stop = max(cut.rfind(x) for x in (". ", "? ", "! ", "। "))
    return cut[: stop + 1] if stop > 80 else cut[: max(1, cut.rfind(" "))].rstrip(" ,;:") + "."


def _breaths(text: str) -> list[str]:
    out = []
    while len(text) > 90:
        cut = max(text.rfind(x, 30, 90) for x in (", ", "; ", ": "))
        if cut < 0:
            break
        out.append(text[: cut + 2])
        text = text[cut + 2 :]
    return [*out, text]


def pieces(text: str) -> list[str]:
    """As the app asks for them, one after the other (Words.java, mouth.ts): whole sentences, short ones together. The first two are small, so that the sound is
    there soon and the next is made before it ends; a long sentence is cut where one breathes, at a comma."""
    out: list[str] = []
    for whole in re.findall(r'[^.!?।\n]+[.!?।]*["”’)]*\s*', str(text or "")):
        for part in _breaths(whole):
            if not part.strip():
                continue
            if out and len(out[-1]) + len(part) < (70 if len(out) == 1 else 90 if len(out) == 2 else 160):
                out[-1] += part
            else:
                out.append(part)
    return [p.strip() for p in out]


def said(text: str) -> str:
    for wrong, right in _TIMES:
        text = wrong.sub(right, text)
    return text


def words(title: str, body: str, tag: str = "") -> str:
    title, body = " ".join(str(title or "").split()), " ".join(str(body or "").split())
    hello = f"{YOU.capitalize()}, "
    if tag == "answer":  # something you asked for: the answer itself
        return short(body or title)
    if tag.startswith("ring-soon-"):
        return short(f"{hello}{title[:1].lower()}{title[1:]}: {_ended(body)}")
    if title == "Reminder" or tag.startswith(("rem-", "ring-")):
        return short(f"{hello}reminder: {_ended(body or title)}")
    if _LETTER.fullmatch(tag) and title.endswith(": your yes?"):
        about = body.replace("An answer is ready.", "").strip()
        return short(f"{hello}{title.removesuffix(': your yes?')} wrote to you. {_ended(about)} My answer is ready: I only need your yes.".replace("  ", " "))
    if tag.startswith("mail-") and tag not in ("mail-trouble",) and not re.search(r"\b(answered|waits?|gone|go|did|is|are|has|have)\b", title):
        return short(f"{hello}{title} wrote to you. {_ended(body)}".strip())
    if tag == "calendar" or tag.startswith("interview-"):
        body = "" if body in ("On your calendar", "It is in your calendar") else body
    all_ = said(f"{_ended(title)} {_ended(body)}".strip())
    if title.split(" ")[0] in _SMALL:
        all_ = all_[0].lower() + all_[1:]
    return short(hello + all_)
