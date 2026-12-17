"""While XENIO acts on your screen you see it: a living glow around the screen's edge with a line saying what it is doing,
and XENIO's own cursor gliding to what it reads, presses or types into.

The cursor is drawn by the floating orb's helper (native/orb) on a see-through layer that never takes a click: your own
mouse and keyboard stay yours the whole time. It shows only where XENIO really acts, from the positions its hands report
(app/desktop/service.py ``publish``), never a guess.
"""

from __future__ import annotations

import logging
import os
import time
from urllib.parse import urlsplit

log = logging.getLogger("xenio.aura")

def narrate(seen: dict) -> str:
    """A step of XENIO's hands in a few plain words: "Pressing “Send”", "Typing in “Email”", "Reading the page"."""
    action = str(seen.get("action") or "")
    target = " ".join(str(seen.get("target") or "").split())[:48]
    quoted = f"“{target}”" if target else ""
    state = str(seen.get("state") or "")
    if state == "failed":
        return "That step did not work"
    if action == "browser.open":
        host = urlsplit(target if "://" in target else f"https://{target}").netloc.removeprefix("www.")
        return f"Opening {host}" if host else "Opening a page"
    if action == "browser.read":
        return "Reading the page"
    if action == "browser.press":
        return f"Pressing {quoted}".strip()
    if action == "browser.type":
        return f"Typing in {quoted}".strip()
    if action == "form":
        return "Filling the form" if state == "acting" else "Reading the form"
    if action == "look":
        return "Looking at the screen"
    if action == "check":
        return "Checking it worked"
    if action.startswith("converse."):
        return str(seen.get("say") or "In the conversation")
    if action == "scroll":
        return "Scrolling"
    words = {"click": "Clicking", "double_click": "Clicking", "right_click": "Clicking", "type": "Typing", "paste": "Typing",
             "key": f"Pressing {target}" if target else "Pressing a key", "scroll": "Scrolling", "batch": "Working through the steps",
             "move": "Moving", "drag": "Dragging", "focus": "Switching windows"}
    if action in words:
        return words[action] if action != "type" or not target else "Typing"
    return "Working"


def cursor_action(action: str) -> str:
    if action in ("browser.type", "type", "paste", "converse.type"):
        return "type"
    if action in ("browser.read", "look", "check", "form", "converse.read", "scroll"):
        return "read"
    return "click"


class Aura:
    """Turns the steps XENIO's hands report into the glow, the line under it and XENIO's cursor (one JSON line each to
    the orb's helper). ``send`` is the helper's ``send``; when it is missing (no helper, not a Mac) nothing is drawn."""

    def __init__(self, send=None, clock=time.monotonic):
        self._send = send
        self._clock = clock
        self.on = False
        self.label = ""
        self._last_step = 0.0
        self._last_cursor: tuple | None = None

    def _tell(self, command: dict) -> None:
        if self._send is not None:
            try:
                self._send(command)
            except Exception as exc:  # noqa: BLE001 - the picture is never worth failing a step over, but it is said
                # measured: the helper refused "aura" for a whole session and nothing showed it; now the log does
                log.warning("The glow could not be drawn", extra={"fields": {"command": command.get("type"), "error": str(exc)[:160]}})

    def begin(self, label: str = "Working") -> None:
        self._last_step = self._clock()
        if not self.on or label != self.label:
            self.on, self.label = True, label
            command = {"type": "aura", "on": True, "label": label}
            if os.environ.get("XENIO_AURA_GLOW", "1") == "0":
                command["glow"] = False  # the cursor and the line still show; only the edge glow is left off
            self._tell(command)

    def step(self, seen: dict) -> str:
        """One reported step: the line says it, and the cursor goes where it happens (if the hands said where)."""
        label = narrate(seen)
        self.begin(label)
        rect = seen.get("rect")
        if isinstance(rect, (list, tuple)) and len(rect) == 4 and all(isinstance(v, (int, float)) for v in rect) and rect[2] >= 0 and rect[3] >= 0:
            where = (round(rect[0]), round(rect[1]), round(rect[2]), round(rect[3]), cursor_action(str(seen.get("action") or "")))
            if where != self._last_cursor:
                self._last_cursor = where
                command = {"type": "agentCursor", "x": where[0], "y": where[1], "w": where[2], "h": where[3], "action": where[4],
                           "label": "XENIO"}
                if seen.get("fast"):
                    command["speed"] = "fast"  # the real-time agent: a quick glide that lands with the action
                self._tell(command)
        return label

    def end(self) -> None:
        if not self.on:
            return
        self.on, self.label, self._last_cursor = False, "", None
        self._tell({"type": "aura", "on": False})
        self._tell({"type": "agentCursor", "hide": True})


__all__ = ["Aura", "narrate", "cursor_action"]
