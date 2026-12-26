"""The model XENIO Code thinks with: any OpenAI-compatible provider, streamed, stoppable, and checked before it is trusted.

Ids name the provider: ``nabh:deepseek-v4-pro``, ``openrouter:nvidia/nemotron-3.5-super-vl:free``. Keys: Nabh's from XENIO's
settings (the same account as everywhere); OpenRouter's from the OPENROUTER_API_KEY environment variable or the macOS
Keychain (account "openrouter"), never a file XENIO Code writes.

The conversation is kept in one standard shape (OpenAI chat messages with tool_calls and tool results paired by id), so
switching models mid-session keeps every tool call and its result together. A model is switched to only after ``probe``
has seen it make a real tool call: one that cannot call tools would break the loop, so it is refused instead.
"""

from __future__ import annotations

import json
import sys
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field

DEFAULT_MODEL = "nabh:deepseek-v4-pro"
FREE_MODEL = "openrouter:nvidia/nemotron-3.5-super-vl:free"
PROVIDERS = {"nabh": "https://api.nabh.cloud/v1", "openrouter": "https://openrouter.ai/api/v1"}
STALL = 90.0  # seconds without a piece of the answer: given up


class ModelError(Exception):
    def __init__(self, message: str, kind: str = "provider"):
        super().__init__(message)
        self.kind = kind  # provider | auth | refused (gone for good) | cancelled | timeout


@dataclass
class Reply:
    content: str = ""
    tool_calls: list[dict] = field(default_factory=list)   # [{"id", "name", "arguments" (str)}]
    finish: str = ""
    usage: dict = field(default_factory=dict)
    reasoning_chars: int = 0  # how much the model thought before answering (its reasoning stream), in characters
    seconds: float = 0.0


def split(model_id: str) -> tuple[str, str]:
    provider, _, model = model_id.partition(":")
    if provider not in PROVIDERS or not model:
        raise ModelError(f"model ids look like nabh:deepseek-v4-pro or openrouter:<model>, not {model_id!r}", "refused")
    return provider, model


def key_for(provider: str) -> str:
    import os

    if provider == "nabh":
        from app.config import load_settings

        nabh = load_settings().hermes.nabh
        return nabh.api_key.reveal() if nabh else ""
    if provider == "openrouter":
        if os.environ.get("OPENROUTER_API_KEY"):
            return os.environ["OPENROUTER_API_KEY"]
        from dotenv import dotenv_values

        from app.config import DEFAULT_ENV_FILE
        from app.foundry.mcp import Keychain

        return str(dotenv_values(DEFAULT_ENV_FILE).get("OPENROUTER_API_KEY") or "") or (Keychain().get("openrouter") if sys.platform == "darwin" else "")
    return ""


def first_model() -> str:
    """What to begin with when nobody chose a model: one that the key which is there can use. A free OpenRouter key alone used to begin on a Nabh model."""
    from app.config import ConfigError, load_settings

    try:
        nabh = load_settings().hermes.nabh
        if nabh and nabh.api_key:
            return f"nabh:{nabh.only_model}" if nabh.only_model else DEFAULT_MODEL
        return FREE_MODEL if key_for("openrouter") else DEFAULT_MODEL
    except (ConfigError, OSError):
        return DEFAULT_MODEL


class OpenAICompatible:
    """One model. ``opener`` is urllib's (tests give a fake); ``key`` for tests, else looked up."""

    def __init__(self, model_id: str, key: str | None = None, opener=None, base_url: str = ""):
        self.model_id = model_id
        self.provider, self.model = split(model_id)
        self.base_url = (base_url or PROVIDERS[self.provider]).rstrip("/")
        self._key = key if key is not None else key_for(self.provider)
        self._open = opener or _open

    def stream(self, messages: list[dict], tools: list[dict], on_text=None, cancelled: threading.Event | None = None,
               max_tokens: int = 8000, temperature: float = 0.2, on_reasoning=None) -> Reply:
        if not self._key:
            raise ModelError(f"no API key for {self.provider}: run `xenio code --setup`", "auth")
        body = {"model": self.model, "messages": messages, "stream": True, "max_tokens": max_tokens, "temperature": temperature,
                "stream_options": {"include_usage": True}}
        if tools:
            body["tools"] = tools
            body["tool_choice"] = "auto"
        req = urllib.request.Request(self.base_url + "/chat/completions", data=json.dumps(body).encode(), method="POST",
                                     headers={"Authorization": f"Bearer {self._key}", "Content-Type": "application/json",
                                              "Accept": "text/event-stream", "User-Agent": "XENIO-Code"})
        started = time.monotonic()
        out = Reply()
        calls: dict[int, dict] = {}
        try:
            with self._open(req, STALL) as resp:
                for raw in resp:
                    if cancelled is not None and cancelled.is_set():
                        raise ModelError("stopped", "cancelled")
                    line = raw.decode("utf-8", "replace").strip() if isinstance(raw, bytes) else str(raw).strip()
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data)
                    except ValueError:
                        continue
                    if chunk.get("error"):
                        raise _error(400, json.dumps(chunk["error"]))
                    if chunk.get("usage"):
                        out.usage = chunk["usage"]
                    for choice in chunk.get("choices") or []:
                        delta = choice.get("delta") or {}
                        thought = delta.get("reasoning") or delta.get("reasoning_content")
                        if thought and isinstance(thought, str):
                            out.reasoning_chars += len(thought)
                            if on_reasoning is not None:
                                on_reasoning(thought)  # how much it thinks (counted, shown as tokens); the words are not kept
                        piece = delta.get("content")
                        if piece:
                            out.content += piece
                            if on_text is not None:
                                on_text(piece)
                        for tc in delta.get("tool_calls") or []:
                            slot = calls.setdefault(int(tc.get("index", len(calls))), {"id": "", "name": "", "arguments": ""})
                            if tc.get("id"):
                                slot["id"] = tc["id"]
                            fn = tc.get("function") or {}
                            if fn.get("name"):
                                slot["name"] += fn["name"]
                            if fn.get("arguments"):
                                slot["arguments"] += fn["arguments"]
                        if choice.get("finish_reason"):
                            out.finish = choice["finish_reason"]
        except urllib.error.HTTPError as exc:
            raise _error(exc.code, exc.read().decode("utf-8", "replace")[:600]) from None
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise ModelError(f"{self.provider} could not be reached ({type(exc).__name__})", "timeout") from None
        for n, (_, c) in enumerate(sorted(calls.items())):
            out.tool_calls.append({"id": c["id"] or f"call_{int(time.time() * 1000)}_{n}", "name": c["name"], "arguments": c["arguments"] or "{}"})
        out.seconds = round(time.monotonic() - started, 2)
        return out

    def probe(self) -> float:
        """Seconds for one real tool call; raises ModelError if the model does not call tools at all."""
        tool = {"type": "function", "function": {"name": "Read", "description": "Read a file", "parameters": {
            "type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}}}
        reply = self.stream([{"role": "user", "content": "Read the file README.md with your tool."}], [tool], max_tokens=200)
        if not reply.tool_calls or reply.tool_calls[0]["name"] != "Read":
            raise ModelError(f"{self.model_id} did not call a tool when asked: it cannot drive XENIO Code", "refused")
        return reply.seconds


def _error(code: int, text: str) -> ModelError:
    low = text.lower()
    if code in (401, 403):
        return ModelError(f"the provider refused the key ({code})", "auth")
    if code in (402, 404) or "unavailable for free" in low or "no endpoints" in low or "not a valid model" in low:
        return ModelError(f"the provider no longer serves this model ({code}): {text[:160]}", "refused")
    return ModelError(f"the provider answered {code}: {text[:200]}", "provider")


def _open(req, timeout):
    from app.integrations.nabh import _ssl_context

    return urllib.request.urlopen(req, timeout=timeout, context=_ssl_context())


__all__ = ["OpenAICompatible", "ModelError", "Reply", "split", "DEFAULT_MODEL", "PROVIDERS", "first_model"]
