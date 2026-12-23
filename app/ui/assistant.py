"""What XENIO is doing right now, from real signals only (the orb's backend half).

LISTENING and SPEAKING come from whoever really holds the microphone or the speaker: XENIO's talk engine (``voice``,
see app/ui/voice.py), or the browser when it records or plays itself. Everything else is decided here:

    DISCONNECTED / CONNECTING / INITIALIZING   the Hermes connection
    PAUSED                                     the user paused XENIO
    WAITING_APPROVAL                           a confirmation is open in the PermissionGate
    SPEAKING / LISTENING / PROCESSING          the talk engine is playing a reply / recording / transcribing. "Checking..."
                                               said over a search is not a reply: the search shows (``saying``)
    PROCESSING -> THINKING / SEARCHING /       a chat turn: started, then by the tool Hermes is really running
      EXECUTING / PLANNING
    ERROR                                      the last turn failed (shown until the next request or a dismissal)
    COMPLETED                                  the last turn finished well (a short moment, then idle)
    PLANNING / ORCHESTRATING / EXECUTING       nothing in the foreground, but the V6 team is really working
    IDLE

Foreground and background are reported separately (``background``), so "speaking while two agents work" is shown
without contradiction.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

STATES = ("DISCONNECTED", "CONNECTING", "INITIALIZING", "IDLE", "LISTENING", "PROCESSING", "THINKING", "SEARCHING",
          "PLANNING", "ORCHESTRATING", "EXECUTING", "SPEAKING", "WAITING_APPROVAL", "PAUSED", "COMPLETED", "ERROR")
COMPLETED_SECONDS = 2.5

# tools that look things up (files, the web, mail, the screen) -> SEARCHING; everything else that acts -> EXECUTING
_LOOKUP_TOOLS = {"web_search", "web_extract", "read_file", "search_files", "session_search", "skills_list", "skill_view",
                 "xenio_list_directory", "xenio_inspect_path", "xenio_email_search", "xenio_email_read",
                 "xenio_calendar_events", "xenio_github", "xenio_daily_briefing", "xenio_project", "xenio_tasks",
                 "xenio_notifications", "xenio_integrations", "xenio_find_ui", "xenio_list_apps", "xenio_look_at_screen",
                 "vision_analyze", "browser_snapshot", "browser_vision", "todo_list"}
_LOOKUP_KINDS = {"read", "search", "fetch"}


def tool_name(title: str) -> str:
    return (title or "").split(":", 1)[0].strip()


def phase_for_tool(title: str, kind: str = "") -> str:
    name = tool_name(title)
    if name == "xenio_engineering":
        return "PLANNING"
    if name in _LOOKUP_TOOLS or (kind or "").lower() in _LOOKUP_KINDS:
        return "SEARCHING"
    if (kind or "").lower() == "think":
        return "THINKING"
    return "EXECUTING"


@dataclass
class AssistantState:
    connection: str = "connecting"  # connecting | initializing | connected | disconnected
    paused: bool = False
    approvals: int = 0
    turn: str | None = None  # the running chat turn's id
    phase: str = "PROCESSING"
    tool: str = ""  # the tool the running turn is using (its name only)
    error: str = ""
    completed_at: float = 0.0
    background: dict = field(default_factory=lambda: {"state": None, "runs": 0, "agents": 0})
    voice: str = ""  # the talk engine: listening | transcribing | speaking ("" = not using the mic or speaker)
    saying: str = ""  # while a turn runs and voice is "speaking": "quiet" = only a filler ("Checking...") or nothing is heard now
    voice_since: float = 0.0  # when that phase began (epoch ms): the orb measures how fast it appeared
    action: dict | None = None  # what XENIO's hands are doing inside the running tool (looking, acting, verifying...)
    phantom: dict | None = None  # Phantom Mode: its 30-second offer, or the session running (app/live/phantom.py)
    meeting: dict | None = None  # a meeting being captured: its state, time and sources (app/meetings/capture.py)
    running: dict = field(default_factory=dict)  # the tool calls under way in this turn: id -> (name, phase)
    hands: bool = False  # hands mode (the chat's hands button): always listening, the screen agent acts, text replies
    heard: str = ""  # in hands mode: the words heard so far of what the user is saying (shown under the orb)
    playing: dict | None = None  # the song playing on this Mac now (Spotify or Music): the agent on Home moves to it
    net: str = ""  # why this turn takes long, when it is the internet connection ("" = it is not, or not known)
    clock: object = time.monotonic

    def derive(self) -> str:
        if self.connection == "disconnected":
            return "DISCONNECTED"
        if self.connection == "connecting":
            return "CONNECTING"
        if self.connection == "initializing":
            return "INITIALIZING"
        if self.paused:
            return "PAUSED"
        if self.approvals > 0:
            return "WAITING_APPROVAL"
        # A reply is spoken sentence by sentence while Hermes still writes: SPEAKING. But the talk engine counts as speaking from
        # its first sound to the end of the turn, so a ten-second search after "Checking..." showed as speaking (2026-12-22):
        # a tool that is running, or silence, shows what XENIO is really doing.
        if self.voice == "speaking" and not (self.turn is not None and (self.running or self.saying == "quiet")):
            return "SPEAKING"
        if self.voice == "listening" and not (self.hands and self.turn is not None):  # Reflex's ear is always open: its work shows
            return "LISTENING"
        if self.voice == "transcribing" and self.turn is None:
            return "PROCESSING"
        if self.turn is not None:
            return self.phase
        if self.error:
            return "ERROR"
        if self.completed_at and self.clock() - self.completed_at < COMPLETED_SECONDS:
            return "COMPLETED"
        return self.background.get("state") or "IDLE"

    def snapshot(self) -> dict:
        return {"state": self.derive(), "connection": self.connection, "paused": self.paused,
                "approvals": self.approvals, "turn": self.turn, "tool": self.tool or None,
                "error": self.error or None, "background": dict(self.background), "voice": self.voice or None,
                "voice_since": int(self.voice_since) or None, "action": self.action, "phantom": self.phantom,
                "meeting": self.meeting, **({"playing": self.playing} if self.playing else {}), **({"net": self.net} if self.net and self.turn else {}), **({"hands": True, "heard": self.heard or None} if self.hands else {})}

    # ---- transitions (each returns nothing; the controller publishes the new snapshot) -------------------------

    def turn_started(self, turn_id: str) -> None:
        self.turn, self.phase, self.tool, self.error, self.completed_at = turn_id, "PROCESSING", "", "", 0.0
        self.running, self.saying, self.net = {}, "", ""

    def first_output(self) -> None:
        if self.turn is not None and self.phase == "PROCESSING":
            self.phase = "THINKING"

    def tool_changed(self, title: str, kind: str, status: str, call_id: str = "") -> None:
        """Followed by call, not by name: a call that finishes under another title still ends, and with tools running side by side the orb shows
        one that is really still running."""
        if self.turn is None:
            return
        key, name = call_id or tool_name(title), tool_name(title)
        if status in ("pending", "in_progress"):
            known = self.running.get(key)
            self.running[key] = (name, phase_for_tool(title, kind)) if name or not known else known  # an update without a title changes nothing
            self.tool, self.phase = self.running[key]
        elif status in ("completed", "failed"):
            self.running.pop(key, None)
            self.action = None
            if self.running:
                self.tool, self.phase = list(self.running.values())[-1]
            else:
                self.phase, self.tool = "THINKING", ""

    def turn_finished(self, ok: bool, error: str = "", cancelled: bool = False) -> None:
        self.turn, self.tool, self.action, self.running = None, "", None, {}
        if cancelled:
            self.error, self.completed_at = "", 0.0
        elif ok:
            self.error, self.completed_at = "", self.clock()
        else:
            self.error, self.completed_at = error or "the request failed", 0.0

    def dismiss_error(self) -> None:
        self.error = ""

    def set_background(self, runs: list[dict]) -> None:
        """From the V6 service: planning runs, and how many agents are really working."""
        active = [r for r in runs if r.get("status") in ("planning", "running", "verifying", "reviewing")]
        agents = sum(len(r.get("running") or []) for r in active)
        state = None
        if agents > 1:
            state = "ORCHESTRATING"
        elif any(r.get("status") == "planning" for r in active):
            state = "PLANNING"  # the planner's turn is the one agent working
        elif agents == 1 or any(r.get("status") in ("verifying", "reviewing") for r in active):
            state = "EXECUTING"
        self.background = {"state": state, "runs": len(active), "agents": agents}
