"""The models for your mail, with what they cost: rupees by the price list, this month and for each campaign, and a limit that you set."""

from __future__ import annotations

from app.integrations.nabh import SPEECH_A_MINUTE, VOICE_A_LETTER, rupees


class OverBudget(RuntimeError):
    """This month's limit is reached: nothing is asked of a model until you raise it or the month ends."""


class Meter:
    """``model``: an app.integrations.nabh.Nabh. ``room``: the mailroom that pays. ``campaign``: whose letter this is for."""

    def __init__(self, model, room, campaign: str = ""):
        self._model, self._room, self._campaign = model, room, campaign

    def _month(self) -> str:
        """This month, when there is something left of its limit."""
        store, month = self._room.store, self._room.now().strftime("%Y-%m")
        limit = store.settings()["budget"]
        if store.get("spent", {}).get(month, 0) >= limit:
            if store.get("budget_told") != month:
                store.put("budget_told", month)
                self._room.tell("This month's mail budget is used up", f"Reading and writing your mail, and talking to XENIO Cloud, has cost ₹{limit}. New letters wait until you raise the limit in Mail settings, or until next month.", urgent=True, tag="budget")
            raise OverBudget("this month's limit is reached")
        return month

    def chat_json(self, messages: list[dict], **more) -> dict:
        month = self._month()
        return self._model.chat_json(messages, used=lambda name, usage: self._room.store.spend(month, rupees(name, usage), self._campaign), **more)

    def turn(self, messages: list[dict], tools: list[dict], name: str, *, on_piece=None, keep_going=None, max_tokens: int = 900, timeout: float = 60.0) -> dict:
        """One step of a talk (app/cloud/talk.py): words, or tools to use. {"content", "tool_calls", ...}"""
        month = self._month()
        payload = {"model": name, "messages": messages, "max_tokens": max_tokens, "temperature": 0.3, "reasoning": {"enabled": False}, **({"tools": tools} if tools else {})}
        out = self._model.stream_message(payload, timeout, keep_going, on_piece)
        usage = out.get("usage") or {"prompt_tokens": len(str(messages) + str(tools)) // 4, "completion_tokens": len(str(out["content"]) + str(out["tool_calls"])) // 4}
        self._room.store.spend(month, rupees(name, usage), self._campaign)
        return out

    def hear(self, audio: bytes, kind: str, seconds: float, **more) -> str:
        """Your words from the phone's microphone."""
        month = self._month()
        said = self._model.hear(audio, kind, **more)
        self._room.store.spend(month, seconds / 60 * SPEECH_A_MINUTE, self._campaign)
        return said

    def say(self, text: str, voice: str, timeout: float = 30.0) -> bytes:
        """XENIO's words as sound."""
        month = self._month()
        made = self._model.say(text, voice, timeout)
        self._room.store.spend(month, len(text) * VOICE_A_LETTER, self._campaign)
        return made


__all__ = ["Meter", "OverBudget"]
