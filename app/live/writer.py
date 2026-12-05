"""Who writes Phantom Mode's replies, fast.

Measured 2026-11-21: Nabh's main model (glm-5-2) thinks before it answers and came back empty or after 18 s; its fast model
answers in about 5 s but made up facts about the user ("coding a shaadi app"). Phantom Mode stalled behind both.

Measured next: Hermes in a fresh session took over 12 s (a new session carries its whole system prompt and tools). So
Nabh's fast model writes first (~5 s; told never to invent facts, and every reply is checked before it goes out), and
Hermes' own model, in a session of its own that may not use tools, answers when Nabh fails.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time

from app.logging_setup import event

log = logging.getLogger("xenio.phantom.writer")

HERMES_SECONDS = 20.0
FAST_SECONDS = 12.0  # Nabh's client never starts a request with under 10 s left: 9 s made it give up at once, every time


def _first_json(text: str) -> dict | None:
    start = text.find("{")
    while start >= 0:
        depth, quoted, escaped = 0, False, False
        for i in range(start, len(text)):
            ch = text[i]
            if quoted:
                escaped = not escaped and ch == "\\"
                if ch == '"' and not escaped:
                    quoted = False
                continue
            if ch == '"':
                quoted = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    try:
                        found = json.loads(text[start:i + 1])
                        return found if isinstance(found, dict) else None
                    except ValueError:
                        break
        start = text.find("{", start + 1)
    return None


class HermesWriter:
    """Asks Hermes for one reply in a session of its own. ``client`` is an app.hermes.adapter.HermesAcpClient made for
    Phantom Mode alone (no saved session); ``loop`` is XENIO's loop, where the client lives."""

    def __init__(self, client, loop: asyncio.AbstractEventLoop):
        self.client = client
        self.loop = loop
        self._started = False

        async def refuse(_request) -> bool:  # nothing a reply needs asks for permission: every such request is refused
            return False
        client.set_permission_handler(refuse)

    async def _ask(self, messages: list[dict]) -> dict:
        if not self._started:
            await self.client.start(open_session=False)
            self._started = True
        await self.client.new_session()  # fresh each time: the chat itself is in the prompt
        system = next((m["content"] for m in messages if m["role"] == "system"), "")
        user = "\n\n".join(m["content"] for m in messages if m["role"] != "system")
        prompt = (f"{system}\n\n{user}\n\nDo not use any tools. Answer with the JSON object only.")
        tried_tool = []

        def on_tool(activity) -> None:
            if not tried_tool:
                tried_tool.append(getattr(activity, "title", "") or "a tool")
                asyncio.ensure_future(self.client.cancel())

        reply = await self.client.send_message(prompt, on_tool=on_tool)
        if tried_tool:
            raise RuntimeError(f"the model reached for a tool ({tried_tool[0]}) instead of writing a reply")
        found = _first_json(reply.text or "")
        if found is None:
            raise RuntimeError("the reply was not the JSON asked for")
        return found

    def warm(self) -> None:
        """Connect now, while Phantom Mode starts, so its first reply does not pay for Hermes starting."""
        async def connect():
            if not self._started:
                await self.client.start(open_session=False)
                self._started = True
        asyncio.run_coroutine_threadsafe(connect(), self.loop)

    def __call__(self, messages: list[dict]) -> dict:
        future = asyncio.run_coroutine_threadsafe(self._ask(messages), self.loop)
        try:
            return future.result(HERMES_SECONDS)
        except BaseException:
            future.cancel()
            raise


def chain(*writers, names: tuple[str, ...] = ()):
    """The first writer that answers in time; the next one when it is slow or fails. Each try is logged with its time."""
    def write(messages: list[dict]) -> dict:
        problem: BaseException | None = None
        for i, writer in enumerate(writers):
            name = names[i] if i < len(names) else f"writer {i + 1}"
            started = time.monotonic()
            try:
                out = writer(messages)
                event(log, "Phantom Mode reply written", by=name, ms=int((time.monotonic() - started) * 1000))
                return out
            except Exception as exc:  # noqa: BLE001 - the next one tries
                problem = exc
                event(log, "Phantom Mode writer failed", logging.WARNING, by=name, ms=int((time.monotonic() - started) * 1000),
                      error=f"{type(exc).__name__}: {str(exc)[:120]}")
        raise problem or RuntimeError("no writer")
    return write


REPLY_MODEL = "gpt-oss-120b"  # measured 2026-11-21 on a real Hinglish chat: 3.1-3.5 s, natural ("chill bro, agla paper pakka
# smash karenge"); qwen2-5-vl-72b was flat, mistral-nemo-12b garbled ("exam se pehle holders pe bhar le")


def nabh_model(nabh, model: str = REPLY_MODEL, max_tokens: int = 600):
    """A Nabh model for Phantom Mode's replies. Its answers are checked like any other before they go out."""
    def write(messages: list[dict]) -> dict:
        return nabh.chat_json(messages, model=model, max_tokens=max_tokens, temperature=0.8, timeout=FAST_SECONDS, retries=0)
    return write


def nabh_fast(nabh):
    """Nabh's fast model (~2 s; weaker Hinglish): the backup."""
    return nabh_model(nabh, nabh.fast_model, 300)


__all__ = ["HermesWriter", "chain", "nabh_fast", "nabh_model", "REPLY_MODEL"]
