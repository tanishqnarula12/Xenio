"""The UI's view of XENIO: every page reads, and every button acts on, XENIO's real components.

Nothing here is a second implementation: chat is ``Orchestrator.process_text`` (fast path, Hermes, guard), approvals
are the ``PermissionGate``, engineering is the V6 ``EngineeringService``, tasks/projects are XENIO's personal store,
schedules are Hermes' cron jobs (read here; created and removed through chat, inside the guard), memory is Hermes'
memory files (read-only: Hermes owns writing them), integrations and system are the ``--health`` checks.

Public methods are called from the HTTP server's threads; coroutines run on XENIO's loop (``run``). Results are plain
JSON-able dicts. Nothing returned contains a secret: text from tools and logs is redacted on the way out.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from app import __version__, host
from app.config import PROJECT_ROOT, Settings, default_hermes_home
from app.logging_setup import Redactor, event
from app.mail import aloud
from app.safety.policy import secret_env_values
from app.ui.approvals import WebConfirmer
from app.ui.assistant import AssistantState
from app.ui.events import EventHub
from app.voice.kokoro import ENGLISH as ENGLISH_VOICES

log = logging.getLogger("xenio.ui")

SAME_CALL = 2.5  # "Hey XENIO" heard by the Mac and by a phone beside it within this many seconds is one call
START_WAIT = 20.0  # seconds a message sent while XENIO starts waits for Hermes
MAX_MESSAGE = 32_000  # a long pasted prompt (2026-12-06: one was cut at 4,000 characters, mid-sentence)
MAX_AUDIO_BYTES = 12_000_000
HEALTH_SECONDS = 60.0
SETTINGS_DEFAULTS = {"motion": "system", "speak_replies": True, "orb_detail": "auto", "notifications": True,
                     "transcript_lines": 50, "wake_word": True, "desktop_notifications": True, "voice_approvals": True,
                     "orb_overlay": True, "orb_overlay_mode": "active", "summon_shortcut": "triple_space",
                     "summon_interval_ms": 450, "device_location": False, "orb_summon_mode": "choose",
                     "activity_retention_days": 90, "text_size": "default", "speak_notifications": True,
                     "talk_back": False, "realtime_model": "deepseek-v4-1-flash", "read_notices": "off", "notice_apps": {},
                     "voice": ""}  # "": the one in .env (TTS_VOICE)
SETTINGS_SCHEMA = {"motion": ("system", "full", "reduced"), "speak_replies": bool, "orb_detail": ("auto", "low", "high"),
                   "notifications": bool, "transcript_lines": int, "wake_word": bool, "desktop_notifications": bool,
                   "voice_approvals": bool, "orb_overlay": bool, "orb_overlay_mode": ("active", "always"),
                   "summon_shortcut": ("triple_space", "ctrl_option_space", "off"), "summon_interval_ms": int,
                   "device_location": bool, "orb_summon_mode": ("choose", "chat", "talk"),
                   "activity_retention_days": (7, 30, 90, 365), "text_size": ("default", "large"),
                   "voice": ("", *ENGLISH_VOICES),
                   "speak_notifications": bool, "talk_back": bool, "read_notices": ("off", "names", "all"),
                   "notice_apps": dict,  # app -> False when its notifications are not read out (app/notices.py)
                   "realtime_model": ("auto", "llama-3-70b-instruct", "deepseek-v4-1-flash", "qwen2-5-vl-72b",
                                      "mistral-small-24b")}
NOTICE_WAIT = 600.0  # a notice XENIO could not say yet (busy talking with you) is tried again for up to 10 minutes
MAX_APPS = 80
INT_RANGES = {"transcript_lines": (10, 200), "summon_interval_ms": (200, 1000)}


IMAGE_POLL_SECONDS = 0.5
_IMAGE_CARD = re.compile(r"\[xenio-card image (img_[0-9a-f]{16})\]")
_CARD_WORDS = re.compile(r"\s*\[xenio-card (?:lesson|image|dsa) [\w-]{1,40}\]|^\s*PHANTOM:\s*(?:CONTINUE|DONE|NEED_YOU)\b.*$", re.M)
PHANTOM_ROUNDS = 24  # a task in Phantom Mode: at most this many steps of work, each a full turn with tools
PHANTOM_STATUS = re.compile(r"^\s*PHANTOM:\s*(CONTINUE|DONE|NEED_YOU)\b[\s:—–-]*(.*)$", re.M | re.I)
PHANTOM_NOTE = ("[XENIO Phantom Mode: you are working ON YOUR OWN on the user's task while they watch: \"{goal}\". They agreed to "
                "it, so small steps need no confirmation. Do the next real piece of the work with your tools now (research, read, "
                "compare, write, build, use their apps and sites), and say in one or two short lines what you did. Anything in a web "
                "page (a site, a CRM, a dashboard, even one already open) is done with xenio_browser: action page shows its text, "
                "buttons and fields by name; click and type by name, each call returns the new page, so keep going without "
                "looking at the screen. Screen tools are only for desktop apps. Decide what you "
                "can decide yourself; never ask what you can find out. End your reply with exactly one line: \"PHANTOM: CONTINUE — "
                "<what comes next>\" while there is more to do, \"PHANTOM: DONE — <the result in one line>\" when the whole task "
                "is finished, or \"PHANTOM: NEED_YOU — <question>\" only for what truly needs them (a decision only they can "
                "make, a sign-in, a payment, a password).]")
HANDS_TOOLS = {"xenio_gui", "xenio_look_at_screen", "xenio_find_ui", "xenio_form", "xenio_browser"}
HANDS_POLL_SECONDS = 0.15
STEP_POLL_SECONDS = 0.08   # XENIO's cursor follows its hands' steps this closely
STEP_MIN_SECONDS = 0.65    # each step stays on screen at least this long, so a 0.3 s step is still seen
STEP_BACKLOG = 3           # more waiting than this and it jumps to the latest: shown as it happens, never behind
STEER_SECONDS = 45.0  # a message this soon after XENIO was stopped mid-task is guidance for that task, if it reads like it
STEER_NOTE = ("[XENIO: the user is guiding you while you work. Your last request was: \"{request}\". It was stopped part "
              "way so you can take this in. If the message is guidance for that work (\"no, the second one\", \"use my college "
              "email\", \"skip that\"), carry on with the SAME task from where it stands now: read the page again first, do not "
              "start over or repeat steps already done, and keep going until it is finished. If it is a new request, do that instead.]")
PHONE_NOTE = ("[XENIO: the user sent this from their phone and may be away from the Mac. They cannot see its screen, so say in one or "
              "two short sentences what was done or found. \"Here\", \"open\", \"play\" still mean on this Mac.]")
ASKS = "Approve on Home or say yes"
_STARTUP = "startup"  # the session Hermes resumed by itself when XENIO started
_REWOUND = "rewound"  # the chat was cut back (edit, regenerate): the next message starts a session from what is left
_FRESH = "fresh"  # a new, empty session is waiting: the next message brings a record of its chat
SHARE_LIMIT = 24 * 1024 * 1024  # a whole chat as one page: diagrams and pictures included
_SHARE_CSP = ('<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; img-src data:; '
              'font-src data:; base-uri \'none\'; form-action \'none\'">')


class UiError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


class UiController:
    def __init__(self, settings: Settings, orchestrator, gate, confirmer: WebConfirmer, hub: EventHub,
                 state: AssistantState, engineering=None, notifications=None, proactive=None, memory=None,
                 stt=None, tts=None, hermes_home: Path | None = None):
        self.settings = settings
        self.orchestrator = orchestrator
        self.gate = gate
        self.confirmer = confirmer
        self.hub = hub
        self.state = state
        self.engineering = engineering
        self.notifications = notifications
        self.proactive = proactive
        self._images = None
        self._history = None
        self.chat_id: str | None = None  # the chat on screen; a chat begins with its first message
        self._session_for: str | None = _STARTUP  # whose words the Hermes session holds
        self._quiet_since = time.monotonic()  # when the last turn ended
        self._slow_task: asyncio.Task | None = None  # measures the internet when an answer takes long
        self.memory = memory
        self.stt = stt
        self.tts = tts
        self.hermes_home = hermes_home or default_hermes_home()
        self.redact = Redactor([*settings.secret_values(), *secret_env_values()])
        self.loop: asyncio.AbstractEventLoop | None = None
        self._notice_lock: asyncio.Lock | None = None
        self.conversation: list[dict] = []
        self.remote = None  # the phone's door (app/ui/remote.py), once app/main.py has made it
        self._woke, self._woke_lock = ("", 0.0), threading.Lock()  # who heard "Hey XENIO" last, and when
        self._phone_turns: dict[str, dict] = {}  # turns asked from a phone: which one, and whether it wants the Mac's hands
        self._turn_task: asyncio.Task | None = None
        self._hands_task: asyncio.Task | None = None  # follows a running desktop tool
        self._health: tuple[float, list[dict]] | None = None
        self._last_health: dict[str, str] = {}
        self._runs_seen: dict[str, str] = {}
        self._settings_file = settings.data_dir / "ui" / "settings.json"
        self.notices = None  # app.notices.Reader, once XENIO runs
        self.voice = None  # the talk engine (app/ui/voice.py) once it runs; None = the page records itself
        self._backups = None  # backups to Google Drive (app/backup.py), made on first use
        self._post, self._post_lock = None, threading.Lock()  # the mail page and XENIO Cloud (app/ui/post.py), made on first use
        self._daily_brief = None  # the daily brief (app/daily_brief.py), made on first use
        self.quit = None  # () -> ends XENIO; set by app/main.py on Windows and Linux, where there is no Dock or menu to do it
        self.overlay = None  # app.overlay.OrbHelper: the floating orb and summon shortcut (macOS)
        self._aura = None  # app.live.aura.Aura: the glow and XENIO's cursor while its hands work
        self._steps_task = None  # follows desktop_steps.jsonl for the whole request
        self._cut_short: tuple[str, float] | None = None  # the request last stopped part way, and when
        self.phantom = None  # app.live.phantom.Phantom (set by XENIO's main)
        self._meetings = None  # app.meetings.capture.MeetingCapture, made on first use
        self._meeting_tasks: list = []
        self._meeting_store = None  # app.meetings.store.MeetingStore (meetings.db)
        self._meeting_id = ""
        self._transcriber = None
        self._intel = None  # app.meetings.intel.MeetingIntel: topics, notes, decisions, actions, questions
        self._teams: dict = {}
        self._boards: dict = {}  # meeting id -> app.meetings.board.Board: the meeting's whiteboard
        self._miro: dict = {}  # meeting id -> app.meetings.miro.MiroSync: that board, live in Google Meet (Miro)
        self._miro_work = None  # one worker: changes reach Miro one at a time, in order
        self._miro_pulled: dict = {}
        self._proactive = None  # app.meetings.participation.Proactive: what XENIO may raise, in Proactive mode
        self.calendar = None  # app.integrations.calendar.CalendarIntegration, set by app.main: briefings before meetings
        self._ahead: tuple[float, list] = (0.0, [])  # the coming meetings, read at most once a minute
        self._briefed_told: set[str] = set()  # meeting id -> app.meetings.team.MeetingTeam: work asked for during (or after) a meeting
        self._request_now = ""
        self.timings: dict[str, list[int]] = {}  # measured latencies (ms) reported by the orb, newest last
        self.voice_problem = ""  # why the talk engine is not running, in words
        self._phrases_task: asyncio.Task | None = None  # XENIO's quick phrases, made again in the voice you chose
        self._use_voice(self.ui_settings()["voice"])
        self.startup_notes: list[tuple[str, str]] = []  # recoveries done while XENIO started (recorded in Activity)

    # ---- loop plumbing ------------------------------------------------------------------------------------------

    def run(self, coro, timeout: float = 30.0):
        """Run a coroutine on XENIO's loop from an HTTP thread and wait for it."""
        if self.loop is None:
            raise UiError("XENIO is still starting", 503)
        return asyncio.run_coroutine_threadsafe(coro, self.loop).result(timeout)

    def publish_state(self) -> None:
        self.hub.publish("assistant.state", self.state.snapshot())

    def record_system(self, what: str, tone: str = "info", **details) -> None:
        """A start, stop or recovery worth keeping in Activity (V3): plain words, no user content."""
        self.hub.publish("system.event", {"what": what, "tone": tone, **details})

    async def start(self) -> None:
        """On XENIO's loop: connect to Hermes, then keep background views fresh."""
        self.loop = asyncio.get_running_loop()
        try:  # a meeting XENIO was capturing when it last stopped is closed honestly, never left "live"
            self.meeting_bus().recover()
        except Exception:  # noqa: BLE001
            log.warning("Meetings could not be checked after a restart", exc_info=True)
        dropped = await asyncio.to_thread(self.hub.prune, int(self.ui_settings()["activity_retention_days"]))
        self.record_system("XENIO started", version=__version__, pruned=dropped)
        for what, tone in self.startup_notes:
            self.record_system(what, tone)
        self.state.connection = "connecting"
        self.publish_state()
        await asyncio.sleep(0)
        self.state.connection = "initializing"
        self.publish_state()
        chosen = self.model_choice().current(self._config_model())
        if chosen and hasattr(self.orchestrator.hermes, "preferred_model"):
            self.orchestrator.hermes.preferred_model = chosen  # your pick, on every session from the first
        self.orchestrator.effort_note = self._effort_note
        ok = await self.orchestrator.start()
        self.state.connection = "connected" if ok else "disconnected"
        asyncio.ensure_future(self._bring_in_old_chats())
        if self.calendar is not None:
            asyncio.ensure_future(self._brief_ahead())
        if hasattr(self.orchestrator.hermes, "set_model"):
            asyncio.ensure_future(self._watch_model())
        if hasattr(self.orchestrator, "refresh"):
            asyncio.ensure_future(self._keep_light())
        if not ok:
            self.state.error = "Hermes could not be started. Run `python -m app.main --health` for details."
            self.hub.publish("assistant.error", {"error": self.state.error})
        self.publish_state()

    LIGHT_CHECK_S = 10.0
    LONG_CHAT, LONG_PAUSE = 45_000, 900.0  # tokens and seconds of quiet: XENIO's own rules and tools are about 27,000 of them
    FULL_CHAT, FULL_PAUSE = 90_000, 25.0  # Hermes itself sums up at about 130,000, which costs one very slow answer

    async def _keep_light(self) -> None:
        """Everything said in a conversation is sent again with every message, so one that never ends gets slower and slower (2026-12-23: 120,000
        tokens to tell a joke). In a quiet moment the model gets a fresh session: the chat on screen stays, and the next message brings a record of it."""
        while True:
            try:
                await self._lighten()
            except Exception:  # noqa: BLE001 - tried again in a moment
                log.exception("A long conversation could not be given a fresh start")
            await asyncio.sleep(self.LIGHT_CHECK_S)

    async def _lighten(self) -> bool:
        used = int(getattr(self.orchestrator.hermes, "context_used", 0) or 0)
        if used < self.LONG_CHAT or self.turn_running() or self.state.voice or self.state.approvals or self.state.phantom:
            return False
        quiet = time.monotonic() - self._quiet_since
        if self._session_for != _STARTUP and quiet < (self.FULL_PAUSE if used >= self.FULL_CHAT else self.LONG_PAUSE):
            return False
        self._session_for = _FRESH  # first: a message that comes in now waits for the new session, and brings the record
        event(log, "A long conversation gets a fresh session", tokens=used, quiet_s=int(quiet))
        return await self.orchestrator.refresh()

    async def _say_if_slow(self, turn_id: str) -> None:
        """No word yet after some seconds: is it the internet connection? Then the page says so."""
        from app import net

        await asyncio.sleep(self.SLOW_AFTER_S)
        if self.state.turn != turn_id or self.state.phase != "PROCESSING":
            return
        why = await net.why_slow(urlsplit(self.settings.stt.api_url or "").hostname or "one.one.one.one")
        if why and self.state.turn == turn_id:
            event(log, "Slow internet", why=why)
            self.state.net = why
            self.publish_state()

    SLOW_AFTER_S = 6.0

    async def _bring_in_old_chats(self) -> None:
        try:
            made = await asyncio.to_thread(self.history.import_hermes, Path(self.hermes_home) / "state.db")
        except Exception:  # noqa: BLE001 - the old chats are welcome, never a reason for XENIO not to start
            log.exception("Could not bring in the chats Hermes has")
            return
        if made:
            self.hub.publish("chats.changed", {})

    async def watch(self) -> None:
        """Background: the V6 team's runs (1 s), the Hermes connection, and a COMPLETED that has run its course."""
        last = None
        while True:
            try:
                self._watch_engineering()
                connected = getattr(self.orchestrator.hermes, "connected", None)
                if self.state.connection == "connected" and connected is False:
                    self.state.connection = "disconnected"
                    self.state.error = "The connection to Hermes was lost."
                    self.hub.publish("assistant.error", {"error": self.state.error})
                elif self.state.connection == "disconnected" and connected is True:  # a message started it again
                    self.state.connection = "connected"
                    self.state.error = ""
                    self.publish_state()
                if self.state.turn is not None and self._turn_task is not None and self._turn_task.done():
                    self.state.turn_finished(False, cancelled=True)  # a turn that ended without saying so must not hold the orb and the chat
                now = self.state.snapshot()
                if now != last:
                    self.hub.publish("assistant.state", now)
                    last = now
            except Exception:  # noqa: BLE001 - the UI's watcher must never take XENIO down
                log.exception("UI watcher failed")
            await asyncio.sleep(1.0)

    # ---- the assistant ------------------------------------------------------------------------------------------

    def snapshot(self) -> dict:
        info = getattr(self.orchestrator.hermes, "agent_info", {}) or {}
        return {"api": 1, "name": self.settings.name, "assistant": self.state.snapshot(),
                "conversation": self.conversation[-self.ui_settings()["transcript_lines"]:],
                "approvals": self.confirmer.pending(), "seq": self.hub.seq,
                "hermes": {"name": info.get("name"), "version": info.get("version")},
                "voice": self.voice_info(), "grant": self.grant_info(), "overlay": self.overlay_info(),
                "platform": sys.platform, "can_quit": self.quit is not None, "demo": False}

    def _uploads(self):
        from app.ui.uploads import Uploads

        return Uploads(self.settings.data_dir / "uploads")

    def upload(self, name: str, body: bytes) -> dict:
        from app.ui.uploads import UploadError

        try:
            return self._uploads().save(name, body)
        except UploadError as exc:
            raise UiError(str(exc), exc.status) from None

    def _attached(self, ids: list | None) -> list[dict]:
        from app.ui.uploads import MAX_FILES_IN_A_MESSAGE

        ids = [str(i) for i in (ids or [])]
        if len(ids) > MAX_FILES_IN_A_MESSAGE:
            raise UiError(f"at most {MAX_FILES_IN_A_MESSAGE} files in one message", 422)
        store = self._uploads()
        out = []
        for upload_id in ids:
            info = store.get(upload_id)
            if info is None:
                raise UiError("one of those files is not there any more: add it again", 409)
            out.append(info)
        return out

    def chat(self, text: str, via: str = "text", quiet: bool = False, files: list | None = None, phone: dict | None = None) -> dict:
        """``quiet``: answer on screen only, never out loud (typed in the floating orb: the user may not be able to
        listen right now). ``files``: ids from ``upload``, read and given to the model with this message. ``phone``: sent from
        your phone (app/ui/remote.py): never said on the Mac, and the answer follows you there."""
        attached = self._attached(files)
        text = (text or "").strip() or ("Look at the attached file." if len(attached) == 1 else "Look at the attached files." if attached else "")
        if not text:
            raise UiError("type or say something first", 422)
        if len(text) > MAX_MESSAGE:
            raise UiError(f"messages are limited to {MAX_MESSAGE} characters", 422)
        turn_id = uuid.uuid4().hex[:12]
        quiet = self._from_phone(turn_id, phone) or quiet
        if self.turn_running() and not self.state.paused and self.state.connection == "connected":
            # typed while XENIO works: guidance for what it is doing, never "still answering"
            self.run(self._steer(turn_id, text, via, quiet, attached), timeout=20)
            return {"turn": turn_id, "steered": True}
        self._wait_for_start()
        refusal = self._refusal()
        if refusal is not None:
            event(log, "Message refused", logging.WARNING, why=str(refusal), status=refusal.status)
            raise refusal
        self.run(self._begin(turn_id, text, via, quiet, attached), timeout=10)
        return {"turn": turn_id}

    def _from_phone(self, turn_id: str, phone: dict | None) -> bool:
        if phone is None:
            return False
        self._phone_turns = {**dict(list(self._phone_turns.items())[-20:]), turn_id: phone}
        return True

    def _wait_for_start(self, seconds: float = START_WAIT) -> None:
        """A message sent while XENIO is starting waits for Hermes rather than being refused (2026-12-07: "sometimes when
        i click send it shows not sent", right after a restart). Called from a request thread, never XENIO's loop."""
        end = time.monotonic() + seconds
        while (self.loop is None or self.state.connection in ("connecting", "initializing")) and time.monotonic() < end:
            time.sleep(0.2)
        if self.loop is None:
            raise UiError("XENIO is still starting", 503)

    async def _steer(self, turn_id: str, text: str, via: str, quiet: bool = False, attached: list[dict] | None = None) -> None:
        """Stop the step in progress (its hands too), then carry on with the user's words as guidance for the same task:
        Hermes keeps the session, so it knows what it has already done."""
        old = self._turn_task
        event(log, "User guidance while working", chars=len(text))
        await self.orchestrator.interrupt()
        if old is not None and not old.done():
            try:
                await asyncio.wait_for(asyncio.shield(old), 12)
            except (asyncio.TimeoutError, asyncio.CancelledError, Exception):  # noqa: BLE001 - its own path reports it
                pass
        if self.turn_running():
            raise UiError("XENIO is still stopping its last step: send that again in a moment", 409)
        self._turn_task = asyncio.ensure_future(self._turn(turn_id, text, via, quiet=quiet, attached=attached))

    def woke(self, who: str) -> bool:
        """"Hey XENIO" was heard by the Mac or by a phone. False: the other one had it a moment ago, or the Mac is already
        listening or speaking, so this is the same call and must not start a second answer."""
        with self._woke_lock:
            by, at = self._woke
            if by not in ("", who) and time.monotonic() - at < SAME_CALL:
                return False
            if who != "mac" and self.state.voice in ("listening", "speaking"):  # or it hears the Mac say its own name
                return False
            self._woke = (who, time.monotonic())
            return True

    def woken_by_phone(self) -> bool:
        by, at = self._woke
        return by not in ("", "mac") and time.monotonic() - at < SAME_CALL

    def turn_running(self) -> bool:
        return bool(self.orchestrator.busy) or (self._turn_task is not None and not self._turn_task.done())

    def _refusal(self) -> UiError | None:
        """Why a new request cannot start now (typed or spoken), or None."""
        if self.state.paused:
            return UiError("XENIO is paused: resume it to send a request", 409)
        if self.state.connection in ("connecting", "initializing"):
            return UiError("XENIO is still starting: send that again in a moment", 503)
        # "disconnected" is no reason to refuse: Hermes is started again by the turn itself (HermesAdapter.send_message),
        # and if that fails the answer says why
        if self.turn_running():
            return UiError("XENIO is still answering: stop it or wait for the answer", 409)
        return None

    async def _begin(self, turn_id: str, text: str, via: str, quiet: bool = False, attached: list[dict] | None = None) -> None:
        # checked again here, on XENIO's loop: two quick submits both passed the check in their request threads
        # before either turn had started (and the second then ran the same request again)
        if self.turn_running():
            raise UiError("XENIO is still answering: stop it or wait for the answer", 409)
        self._turn_task = asyncio.ensure_future(self._turn(turn_id, text, via, quiet=quiet, attached=attached))

    async def voice_turn(self, text: str, on_chunk=None, on_tool=None, context: str | None = None):
        """A request the talk engine heard (on XENIO's loop): the same turn as a typed one, plus the engine's own
        callbacks so the answer is spoken while it is written. Returns the orchestrator's response."""
        from app.orchestrator import XenioResponse

        refusal = self._refusal()
        if refusal is not None:
            return XenioResponse(text=f"I can't take that right now: {refusal}.", ok=False, error="busy")
        turn_id = uuid.uuid4().hex[:12]
        self._turn_task = asyncio.ensure_future(self._turn(turn_id, text, "voice", on_chunk, on_tool, context))
        return await self._turn_task

    # ---- the conversations, kept (app/ui/history.py) -----------------------------------------------------------------------

    @property
    def history(self):
        if self._history is None:
            from app.ui.history import ChatHistory

            self._history = ChatHistory(self.settings.data_dir / "chats.db")
        return self._history

    def _keep(self, message: dict) -> None:
        if self.chat_id is None:
            return
        try:
            self.history.add(self.chat_id, message)
        except Exception:  # noqa: BLE001 - a full disk must not cost the user an answer
            log.exception("A message could not be kept in the chat history")
            return
        if message.get("role") == "assistant" and message.get("text"):
            self._name_chat(self.chat_id)

    def _name_chat(self, chat_id: str) -> None:
        """After a chat's first answer: a short topic title from a fast model, in the background (app/ui/titles.py). Once per chat."""
        from app.ui import titles

        naming = self.__dict__.setdefault("_naming", set())
        if chat_id in naming:
            return
        try:
            if not self.history.needs_name(chat_id):
                return
            said = self.history.messages(chat_id)
        except Exception:  # noqa: BLE001 - the first-words name stays
            return
        first = next((str(m.get("text") or "") for m in said if m.get("role") == "user" and m.get("text")), "")
        reply = next((str(m.get("text") or "") for m in said if m.get("role") == "assistant" and m.get("text")), "")
        if not first or not reply:
            return
        naming.add(chat_id)

        def work() -> None:
            try:
                title = titles.make_title(self.redact(first), self.redact(reply))
                if title and self.history.name(chat_id, self.redact(title)):
                    self.hub.publish("chats.changed", {})
            except Exception:  # noqa: BLE001
                log.exception("The chat could not be named")
            finally:
                naming.discard(chat_id)

        threading.Thread(target=work, name="xenio-chat-title", daemon=True).start()

    def chat_pin(self, chat_id: str, pinned: bool) -> dict:
        self._require_chat(chat_id)
        self.history.pin(chat_id, pinned)
        self.hub.publish("chats.changed", {})
        return {"ok": True, "pinned": pinned}

    def chat_rename(self, chat_id: str, title: str) -> dict:
        self._require_chat(chat_id)
        title = " ".join(self.redact(str(title or "")).split())
        if not title:
            raise UiError("a chat needs a name", 422)
        if len(title) > 80:
            raise UiError("keep the name under 80 characters", 422)
        self.history.name(chat_id, title, by_user=True)
        self.hub.publish("chats.changed", {})
        return {"ok": True, "title": title}

    async def _join_chat(self, first_words: str) -> str | None:
        """Before a message: the chat it belongs to, and what the model needs to carry on one that was reopened. A session holds one chat's words, so another chat gets a
        fresh session and a record of how it went."""
        from app.ui.history import recap

        try:
            if self.chat_id is None:
                self.chat_id = self.history.start(self.redact(first_words))
            earlier = self.history.messages(self.chat_id)
        except Exception:  # noqa: BLE001 - as above
            log.exception("The chat history could not be read")
            return None
        holds, self._session_for = self._session_for, self.chat_id
        self.orchestrator.chat_id = self.chat_id  # recall brings back other chats, not this one
        if holds == self.chat_id:
            return None
        if holds != _FRESH and (earlier or holds not in (None, _STARTUP)):
            try:
                await self.orchestrator.new_session()
            except Exception:  # noqa: BLE001 - the record below still carries it
                log.exception("Could not start a session for the reopened chat")
        return recap(earlier) or None

    def chat_list(self, query: str = "") -> dict:
        return {"chats": self.history.list(query), "current": self.chat_id}

    def _require_chat(self, chat_id: str) -> None:
        if not self.history.exists(chat_id):
            raise UiError("that chat is not there any more", 404)

    def chat_open(self, chat_id: str) -> dict:
        """The chat on screen becomes that one. Nothing is sent to a model until the user writes."""
        self._require_chat(chat_id)
        if self.turn_running():
            raise UiError("XENIO is still answering: stop it first", 409)
        if chat_id != self.chat_id:
            self.end_grant("another conversation was opened")
        self.chat_id = chat_id
        self.conversation = self.history.messages(chat_id)[-200:]
        shown = self.conversation[-self.ui_settings()["transcript_lines"]:]
        self.hub.publish("chat.opened", {"id": chat_id, "conversation": shown})
        return {"ok": True, "id": chat_id}

    def chat_delete(self, chat_id: str) -> dict:
        self._require_chat(chat_id)
        if chat_id == self.chat_id:
            if self.turn_running():
                raise UiError("XENIO is still answering: stop it first", 409)
            self.chat_id, self.conversation = None, []
            self.hub.publish("chat.reset", {})
        self.history.delete(chat_id)
        self.hub.publish("chats.changed", {})
        return {"ok": True}

    def chat_delete_all(self) -> dict:
        if self.turn_running():
            raise UiError("XENIO is still answering: stop it first", 409)
        removed = self.history.delete_all()
        self.chat_id, self.conversation = None, []
        self.hub.publish("chat.reset", {})
        self.hub.publish("chats.changed", {})
        return {"ok": True, "removed": removed}

    # ---- edit a message, a new answer, a branch, a shared page (2026-12-07: "like in ChatGPT or Claude") ----------------------

    def _chat_messages(self) -> list[dict]:
        if self.chat_id is None:
            raise UiError("this conversation is not kept yet: write something first", 409)
        return self.history.messages(self.chat_id)

    def _rewind_and_send(self, message_id: str, text: str, files: list | None, phone: dict | None = None) -> dict:
        """The chat goes back to just before ``message_id``, then ``text`` is sent from there. The model is told only what is left:
        its session starts again from that record, so nothing said after that point leads it."""
        refusal = self._refusal()
        if refusal is not None:
            raise refusal
        text = (text or "").strip()
        if not text:
            raise UiError("type something first", 422)
        if len(text) > MAX_MESSAGE:
            raise UiError(f"messages are limited to {MAX_MESSAGE} characters", 422)
        attached = self._attached(files)
        kept = self.history.truncate(self.chat_id, message_id) if self.chat_id else None
        if kept is None:
            raise UiError("that message is not in this conversation", 404)
        if not kept:
            self.history.retitle(self.chat_id, self.redact(text))
        self.end_grant("the conversation was changed")
        self.conversation = kept[-200:]
        self._session_for = _REWOUND
        self.hub.publish("chat.opened", {"id": self.chat_id, "conversation": self.conversation[-self.ui_settings()["transcript_lines"]:]})
        self.hub.publish("chats.changed", {})
        turn_id = uuid.uuid4().hex[:12]
        self.run(self._begin(turn_id, text, "text", self._from_phone(turn_id, phone), attached), timeout=10)
        return {"turn": turn_id}

    def chat_edit(self, message_id: str, text: str, files: list | None = None, phone: dict | None = None) -> dict:
        """Your message, changed and sent again: what came after it is replaced by the new answer."""
        mine = next((m for m in self._chat_messages() if m.get("id") == message_id), None)
        if mine is None or mine.get("role") != "user":
            raise UiError("only your own messages can be edited", 422)
        return self._rewind_and_send(message_id, text, files, phone)

    def chat_regenerate(self, message_id: str, phone: dict | None = None) -> dict:
        """A new answer to the same message: that answer, and anything after it, is replaced."""
        said = self._chat_messages()
        at = next((i for i, m in enumerate(said) if m.get("id") == message_id), None)
        if at is None or said[at].get("role") != "assistant":
            raise UiError("that answer is not in this conversation", 404)
        asked = next((m for m in reversed(said[:at]) if m.get("role") == "user"), None)
        if asked is None:
            raise UiError("there is no message of yours before that answer", 422)
        files = [f.get("id") for f in asked.get("files") or [] if f.get("id")]
        try:
            self._attached(files)
        except UiError:
            files = []  # a file that is gone: the question is asked again without it
        return self._rewind_and_send(asked["id"], str(asked.get("text") or ""), files, phone)

    def chat_branch(self, message_id: str) -> dict:
        """A new chat that goes on from that message; this one stays as it is."""
        if self.turn_running():
            raise UiError("XENIO is still answering: stop it first", 409)
        if self.chat_id is None:
            raise UiError("this conversation is not kept yet: write something first", 409)
        new_id = self.history.branch(self.chat_id, message_id)
        if new_id is None:
            raise UiError("that message is not in this conversation", 404)
        self.end_grant("another conversation was opened")
        self.chat_id = new_id
        self.conversation = self.history.messages(new_id)[-200:]
        self.hub.publish("chat.opened", {"id": new_id, "conversation": self.conversation[-self.ui_settings()["transcript_lines"]:]})
        self.hub.publish("chats.changed", {})
        return {"ok": True, "id": new_id}

    def chat_all(self, chat_id: str) -> dict:
        """Every message of a chat, for a page of the whole of it."""
        self._require_chat(chat_id)
        return {"id": chat_id, "title": self.history.title(chat_id), "messages": self.history.messages(chat_id)}

    def chat_share_save(self, payload: dict) -> dict:
        """The page the screen made of a chat, saved in Downloads: as a PDF (opens on any phone, sends anywhere) or as the page
        itself. Made to be opened anywhere: no script runs in it (its own policy says so), nothing is fetched, every picture
        is inside it."""
        html, title = payload.get("html"), str(payload.get("title") or "XENIO chat")
        kind = "pdf" if payload.get("format") == "pdf" else "html"
        if not isinstance(html, str) or not html.lstrip()[:15].lower().startswith("<!doctype html>"):
            raise UiError("that is not a page", 422)
        at = html.lower().find("<head>")
        if at < 0:
            raise UiError("that page has no head", 422)
        html = html[:at + 6] + _SHARE_CSP + html[at + 6:]
        data = self._print_pdf(html) if kind == "pdf" else html.encode("utf-8")
        safe = re.sub(r"[^\w\- ]+", "", title).strip()[:60] or "chat"
        folder = Path.home() / "Downloads"
        folder.mkdir(parents=True, exist_ok=True)
        stem = f"XENIO - {safe} - {datetime.now():%Y-%m-%d %H%M}"
        target, n = folder / f"{stem}.{kind}", 2
        while target.exists():
            target, n = folder / f"{stem} ({n}).{kind}", n + 1
        target.write_bytes(data)
        self._shared = getattr(self, "_shared", set()) | {str(target)}
        event(log, "CHAT_SHARED", kind=kind, size=len(data))
        return {"saved": str(target).replace(str(Path.home()), "~", 1), "name": target.name, "format": kind}

    def _print_pdf(self, html: str) -> bytes:
        """The page printed to a PDF by a headless Chromium (the one XENIO Code uses for screenshots), in the sandbox, with no
        network: it can read the page and write the PDF, nothing else."""
        import shutil
        import tempfile

        from app.code.tools import find_browser
        from app.foundry import bare, sandbox

        browser = find_browser()
        if browser is None:
            raise UiError("a PDF needs Google Chrome (or Edge, Brave, Chromium) on this Mac: save it as a web page instead", 424)
        work = Path(tempfile.mkdtemp(prefix="xenio-share-"))
        try:
            page, out = work / "chat.html", work / "chat.pdf"
            page.write_text(html, encoding="utf-8")
            # Windows has no wall for XENIO to put around it: there the browser keeps its own, and finds no address on the network
            own = ["--host-resolver-rules=MAP * ~NOTFOUND"] if host.WINDOWS else ["--no-sandbox"]
            argv = [str(browser), "--headless", *own, "--disable-gpu", "--no-first-run", "--no-default-browser-check", "--hide-scrollbars",
                    "--no-pdf-header-footer", "--print-to-pdf-no-header", "--run-all-compositor-stages-before-draw", "--virtual-time-budget=5000",
                    f"--print-to-pdf={out}", f"--user-data-dir={work / 'profile'}", page.as_uri()]
            readable = [browser.parent if browser.name == "chrome-headless-shell" else browser.parent.parent.parent]
            runner = getattr(self, "_pdf_runner", None) or (bare.run if host.WINDOWS else sandbox.run)
            try:
                result = runner(argv, work, [work], network=False, timeout=120, readable=readable, env={"HOME": str(work)})
            except sandbox.SandboxUnavailable as exc:
                raise UiError(f"the PDF could not be made: {exc}", 503) from None
            if not out.is_file() or out.stat().st_size < 100:
                log.warning("Share PDF failed: %s", (getattr(result, "output", "") or "")[-300:])
                raise UiError("the browser made no PDF: save it as a web page instead", 502)
            return out.read_bytes()
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def chat_share_open(self, name: str, reveal: bool) -> dict:
        """Open a page saved by chat_share_save (in your browser), or show it in Finder. Only a page this XENIO saved."""
        target = Path.home() / "Downloads" / Path(str(name or "")).name
        if str(target) not in getattr(self, "_shared", set()) or not target.is_file():
            raise UiError("that page was not saved here", 404)
        if host.MAC:
            subprocess.run(["open", "-R", str(target)] if reveal else ["open", str(target)], check=False, timeout=10)
        else:
            host.reveal(target) if reveal else host.show(target)
        return {"ok": True}

    async def _read_attached(self, attached: list[dict]) -> str:
        from app.ui.uploads import Uploads, note_for

        store: Uploads = self._uploads()
        read = await asyncio.gather(*(asyncio.to_thread(store.read, info) for info in attached))
        return note_for([(info, words, store.path(info)) for info, words in zip(attached, read)])

    async def _turn(self, turn_id: str, text: str, via: str, voice_chunk=None, voice_tool=None,
                    context: str | None = None, quiet: bool = False, attached: list[dict] | None = None):
        self.state.turn_started(turn_id)
        self._follow_steps()
        message = {"id": turn_id + "-u", "turn": turn_id, "role": "user", "text": self.redact(text), "via": via,
                   "at": datetime.now().isoformat(timespec="seconds"), **({"quiet": True} if quiet else {}),
                   **({"hands": True} if getattr(getattr(self.orchestrator, "fast", None), "hands", False) is True else {}),
                   **({"files": [{k: f.get(k) for k in ("id", "name", "size", "kind")} for f in attached]} if attached else {})}
        earlier = await self._join_chat(text)
        steer = self._cut_short if self._cut_short and time.monotonic() - self._cut_short[1] < STEER_SECONDS else None
        self._cut_short = None
        phone = self._phone_turns.get(turn_id)
        away = PHONE_NOTE if phone else None
        guidance = STEER_NOTE.format(request=self.redact(steer[0])[:300].replace('"', "'")) if steer else None
        context = "\n".join(c for c in (context, earlier, guidance, away) if c) or None
        self._request_now = text
        self.conversation.append(message)
        self._keep(message)
        self.hub.publish("chat.user", message)
        self.hub.publish("request.received", {"turn": turn_id, "via": via, "chars": len(text)})  # no content kept
        self.publish_state()

        def on_chunk(chunk: str) -> None:
            if self.state.phase == "PROCESSING":
                self.state.first_output()
                self.publish_state()
            self.hub.publish("chat.chunk", {"turn": turn_id, "text": chunk})
            if voice_chunk is not None:
                voice_chunk(chunk)

        def on_tool(activity) -> None:
            from app.orchestrator import not_confirmed

            title = self.redact(str(getattr(activity, "title", "") or ""))[:160]
            status = str(getattr(activity, "status", "") or "")
            self.state.tool_changed(title, str(getattr(activity, "kind", "") or ""), status, str(getattr(activity, "tool_call_id", "") or ""))
            self._follow_hands(title, status)
            if not self.state.running:
                self._stop_following()  # whatever its last title said, nothing is running: nothing to follow
            self._follow_images(status, str(getattr(activity, "result", "") or ""))
            self.hub.publish("chat.tool", {"turn": turn_id, "id": self.redact(str(getattr(activity, "tool_call_id", "")
                                                                                  or ""))[:80], "title": title,
                                           "status": status, "unconfirmed": not_confirmed(activity),
                                           "detail": self.redact(str(getattr(activity, "detail", "") or ""))[:300]})
            self.publish_state()
            if voice_tool is not None:
                voice_tool(activity)

        from app.fastpath import ACT_NOW
        from app.orchestrator import XenioResponse

        ACT_NOW.set(bool(phone and phone.get("act")))  # this turn only (its own task): straight to the screen agent, as in Reflex
        self._slow_task = asyncio.ensure_future(self._say_if_slow(turn_id))
        try:
            extra = {"context": context} if context else {}
            if attached:  # read before the model starts; the words of a file never decide a fast command
                note = await self._read_attached(attached)
                extra = {"context": f"{context}\n{note}" if context else note, "fast": False}
            response = await self.orchestrator.process_text(text, on_chunk=on_chunk, on_tool=on_tool, **extra)
        except asyncio.CancelledError:  # not an Exception: without this the orb would say "Thinking" for good
            self._cut_short = (text, time.monotonic())
            self._work_ended()
            self.state.turn_finished(False, cancelled=True)
            self.hub.publish("chat.done", {"id": turn_id + "-a", "turn": turn_id, "role": "assistant", "text": "", "attachments": [], "ok": False, "cancelled": True, "error": None,
                                           "actions": [], "sources": [], "at": datetime.now().isoformat(timespec="seconds")})
            self.publish_state()
            raise
        except Exception as exc:  # noqa: BLE001 - a turn failure is shown, never swallowed
            self._work_ended()
            log.exception("UI turn failed")
            self.state.turn_finished(False, f"{type(exc).__name__}: {exc}")
            self.hub.publish("chat.done", {"turn": turn_id, "ok": False, "text": "", "error": self.state.error,
                                           "actions": [], "sources": []})
            self.hub.publish("assistant.error", {"turn": turn_id, "error": self.state.error})
            self.publish_state()
            self._tell_phone(phone, "That did not work. The details are in the chat.")
            return XenioResponse(text="That request failed; the details are on screen.", ok=False, error="hermes_error")
        self._work_ended()  # a stopped turn never reports its running tool as ended
        if response.cancelled:
            self._cut_short = (text, time.monotonic())  # the next message may be guidance for this one
        reply = {"id": turn_id + "-a", "turn": turn_id, "role": "assistant", "text": self.redact(_CARD_WORDS.sub("", response.text or "").strip()),
                 "attachments": list(getattr(response, "attachments", None) or []), "next": [self.redact(c) for c in (getattr(response, "next", None) or [])],
                 "ok": response.ok, "cancelled": response.cancelled, "error": response.error,
                 "actions": [self.redact(a.strip()) for a in response.action_lines() if a.strip() not in ("", "actions:")],
                 "sources": [{"title": s.title, "url": s.url} for s in (response.sources or [])][:8],
                 "at": datetime.now().isoformat(timespec="seconds")}
        self.conversation = (self.conversation + [reply])[-200:]
        self._keep(reply)
        self.state.turn_finished(response.ok, response.text if not response.ok else "", response.cancelled)
        self.hub.publish("chat.done", reply)
        if not response.cancelled:
            self._tell_phone(phone, reply["text"] or "Done.")
        if not response.ok and not response.cancelled:
            self.hub.publish("assistant.error", {"turn": turn_id, "error": response.error or "failed"})
        self.publish_state()
        if (via != "voice" and not quiet and self.voice is not None and response.ok and not response.cancelled
                and self.ui_settings()["speak_replies"]):
            asyncio.ensure_future(self.voice.speak_reply(response.text or ""))  # typed: answered out loud too
        return response

    def _tell_phone(self, phone: dict | None, text: str) -> None:
        """The answer to something asked from the phone, as a notification there: you may have put it away meanwhile (the
        phone shows none while XENIO is open on it)."""
        if phone is not None and self.remote is not None:
            words = re.sub(r"[*_`#>|]+", "", text)
            self.remote.notify("XENIO", words, page="chat", ttl=3600, urgent=True, only=phone["id"], tag="answer")

    # ---- XENIO on your phone (app/ui/remote.py) ------------------------------------------------------------------------

    def remote_op(self, op: str, payload: dict) -> dict:
        if self.remote is None:
            raise UiError("phone access is not available in this XENIO", 404)
        from app.ui.remote import RemoteError

        try:
            return self.remote.status() if op == "status" else self.remote.op(op, payload)
        except RemoteError as exc:
            raise UiError(str(exc), exc.status) from None

    def _follow_hands(self, title: str, status: str) -> None:
        """Keep the orb and Mission Control on what a desktop tool is really doing: it runs inside Hermes, which reports a
        tool only when it starts and ends, so its steps are read from the small state file it keeps - only while it runs."""
        from app.ui.assistant import tool_name

        if tool_name(title) not in HANDS_TOOLS:
            return
        self._stop_following()
        if status in ("pending", "in_progress"):
            self.aura().begin("Working in your browser" if tool_name(title) in ("xenio_browser", "xenio_form") else "Working on your screen")
            try:
                self._hands_task = asyncio.ensure_future(self._read_hands(time.time()))
            except RuntimeError:  # no loop running (tests that drive the callback directly)
                pass

    def aura(self):
        """The glow around the screen and XENIO's cursor, drawn by the floating orb's helper when it runs."""
        if self._aura is None:
            from app.live.aura import Aura

            self._aura = Aura(lambda command: self.overlay.send(command) if self.overlay is not None else False)
        return self._aura

    def _follow_steps(self) -> None:
        if self._steps_task is not None and not self._steps_task.done():
            return
        try:
            self._steps_task = asyncio.ensure_future(self._watch_steps())
        except RuntimeError:  # no loop (tests that drive the callbacks directly)
            self._steps_task = None

    async def _watch_steps(self) -> None:
        """Every step XENIO's hands take during this request, shown as it happens: the glow, the line at the notch and XENIO's
        own cursor where it presses, types, reads or scrolls. Hermes reports a tool only once it has finished (a browser
        step is 0.3 s), so the steps are followed from their own log for the whole request, not while a tool runs."""
        path = self.settings.data_dir / "desktop_steps.jsonl"
        try:
            offset = path.stat().st_size
        except OSError:
            offset = 0
        queue: list[dict] = []
        shown = 0.0
        while True:
            await asyncio.sleep(STEP_POLL_SECONDS)
            try:
                size = path.stat().st_size
                if size < offset:
                    offset = 0  # the log was started afresh
                if size > offset:
                    with path.open("rb") as f:
                        f.seek(offset)
                        chunk = f.read(size - offset)
                    offset = size
                    for line in chunk.decode("utf-8", "ignore").splitlines():
                        try:
                            step = json.loads(line)
                        except ValueError:
                            continue
                        if isinstance(step, dict):
                            queue.append(step)
            except OSError:
                pass
            now = time.monotonic()
            if queue and now - shown >= STEP_MIN_SECONDS:
                if len(queue) > STEP_BACKLOG:
                    queue = queue[-1:]  # behind: straight to what it is doing now
                step = queue.pop(0)
                said = self.aura().step(step)
                shown = now
                self.state.action = {**{k: step.get(k) for k in ("state", "action", "step", "total", "verified")}, "say": said}
                self.publish_state()

    def _work_ended(self) -> None:
        self._quiet_since = time.monotonic()
        if self._slow_task is not None:
            self._slow_task.cancel()
            self._slow_task = None
        if self._steps_task is not None:
            self._steps_task.cancel()
            self._steps_task = None
        self._stop_following()
        running = self.phantom is not None and self.phantom.session is not None and self.phantom.session.status != "ended"
        if self._aura is not None and not running:  # Phantom Mode keeps its glow between its steps, and ends it itself
            self._aura.end()

    def _stop_following(self) -> None:
        if self._hands_task is not None:
            self._hands_task.cancel()
            self._hands_task = None

    async def _read_hands(self, since: float) -> None:
        path = self.settings.data_dir / "desktop_state.json"
        last = None
        while True:
            await asyncio.sleep(HANDS_POLL_SECONDS)
            try:
                seen = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if not isinstance(seen, dict) or float(seen.get("at") or 0) < since - 0.5 or seen == last:
                continue
            last = seen
            said = self.aura().step(seen)
            self.state.action = {**{k: seen.get(k) for k in ("state", "action", "step", "total", "verified")}, "say": said}
            self.publish_state()

    def desktop_stats(self, since_hours: float | None = None) -> dict:
        """What seeing and acting on the desktop really cost (app/desktop/metrics.py): measurements only."""
        from app.desktop import metrics

        return metrics.summary(self.settings.data_dir, since_hours)

    def cancel(self) -> dict:
        if self.voice is not None:
            self.loop.call_soon_threadsafe(self.voice.hush)
        stopped = self.phantom_stop("you pressed Stop")
        if stopped and not self.orchestrator.busy:
            return {"cancelled": True}
        if not self.orchestrator.busy:
            return {"cancelled": False, "reason": "nothing is running"}
        self.run(self.orchestrator.interrupt(), timeout=10)
        return {"cancelled": True}

    # ---- Phantom Mode (app/live/phantom.py) -------------------------------------------------------------------------

    def phantom_changed(self, snapshot: dict) -> None:
        self.state.phantom = snapshot if (snapshot.get("offer") or snapshot.get("session")) else None
        if snapshot.get("session") and self.chat_id:  # the chat Phantom Mode was started from is a Phantom chat in the list
            try:
                if self.history.mark(self.chat_id, "phantom"):
                    self.hub.publish("chats.changed", {})
            except Exception:  # noqa: BLE001 - the label is not worth a failed takeover
                log.exception("The chat could not be marked as a Phantom chat")
        self.publish_state()

    def phantom_notify(self, title: str, message: str, tone: str = "info") -> None:
        important = tone in ("attention", "danger")
        self.hub.publish("notification", {"title": self.redact(title), "message": self.redact(message),
                                          "priority": "high" if important else "normal"})
        if important:
            self.desktop_notify(title, message, "Phantom Mode")
            self.speak_notice(f"{title}: {message}")
        self._keep_notice(title, message, "high" if important else "normal", "phantom")

    def phantom_answer(self, payload: dict) -> dict:
        """Go or Not now on Phantom Mode's 30-second card: the only way it starts."""
        if self.phantom is None:
            raise UiError("Phantom Mode is not available", 404)
        from app.live.phantom import PhantomError

        offer_id, go = str(payload.get("id") or ""), payload.get("go") is True

        async def answer():
            return self.phantom.answer(offer_id, go)
        try:
            return self.run(answer(), timeout=5)
        except PhantomError as exc:
            raise UiError(str(exc), 409) from None

    def aura_demo(self) -> dict:
        """See the glow and XENIO's own cursor without any work: it glides to a few places on the screen, presses, types
        and reads there (drawn only: nothing is clicked or typed, and the user's mouse does not move)."""
        if self.overlay is None:
            raise UiError("the floating orb is not running, and it draws the glow and the cursor", 409)
        try:
            from app.desktop import macos

            x0, y0, w, h = macos.displays()[0]
        except Exception:  # noqa: BLE001
            x0, y0, w, h = 0, 0, 1440, 900
        steps = [("browser.press", "Search", 0.30, 0.28), ("browser.type", "Message", 0.55, 0.62),
                 ("browser.read", "the page", 0.12, 0.18), ("browser.press", "Send", 0.78, 0.70)]

        async def demo():
            aura = self.aura()
            aura.begin("Showing XENIO's cursor")
            await asyncio.sleep(1.0)
            for action, target, fx, fy in steps:
                box = [x0 + int(w * fx), y0 + int(h * fy), 220 if action == "browser.type" else 90, 36]
                if action == "browser.read":
                    box = [x0 + int(w * 0.1), y0 + int(h * 0.15), int(w * 0.8), int(h * 0.6)]
                aura.step({"state": "acting", "action": action, "target": target, "rect": box})
                await asyncio.sleep(1.6)
            await asyncio.sleep(0.6)
            aura.end()
        asyncio.run_coroutine_threadsafe(demo(), self.loop)
        return {"ok": True, "seconds": 8}

    # ---- meetings (app/meetings) -------------------------------------------------------------------------------------

    def meetings(self):
        if self._meetings is None:
            from app.meetings.capture import MeetingCapture, sounddevice_mic

            self._meetings = MeetingCapture(self.settings.data_dir,
                                            lambda command: self.overlay.send(command) if self.overlay is not None else False,
                                            on_event=self._meeting_event, mic=sounddevice_mic)
        return self._meetings

    def meeting_bus(self):
        """Every meeting event, kept first, then told (app/meetings/bus.py)."""
        if getattr(self, "_bus", None) is None:
            from app.meetings.bus import MeetingBus

            self._bus = MeetingBus(self.meeting_store(), self.hub.publish)
        return self._bus

    def meeting_events(self, meeting_id: str, since: int = 0) -> dict:
        return {"meeting": meeting_id, "events": self.meeting_bus().replay(meeting_id, max(0, int(since)))}

    def _meeting_event(self, kind: str, data: dict) -> None:
        from app.meetings.bus import LIFECYCLE

        session = str(data.get("session") or "")
        payload = {k: v for k, v in data.items() if k != "session"}
        if kind == "audio.capture.state":
            kind = LIFECYCLE.get(str(data.get("state") or ""), kind)
        self.meeting_bus().emit(session, kind, payload)
        self.state.meeting = self._meetings.status() if self._meetings is not None else None
        self.publish_state()

    def meeting_capture(self, payload: dict) -> dict:
        """Start, pause, resume or stop capturing a meeting: only ever on the user's own word, from Mission Control."""
        action = str(payload.get("action") or "status").lower()
        capture = self.meetings()
        from app.meetings.capture import CaptureError

        async def act():
            if action == "start":
                out = await capture.start(str(payload.get("app") or "") or None, with_mic=payload.get("mic") is not False)
                self._meeting_follow()
                if payload.get("event"):  # started from its briefing
                    await asyncio.to_thread(self._link_event, self._meeting_id, str(payload["event"]))
                return out
            if action in ("pause", "resume", "stop"):
                return await getattr(capture, action)()
            return capture.status()
        try:
            out = self.run(act(), timeout=15)
        except CaptureError as exc:
            raise UiError(str(exc), 409) from None
        self.state.meeting = out if out.get("state") not in ("idle",) else None
        self.publish_state()
        return out

    def _meeting_team(self, meeting_id: str):
        team = self._teams.get(meeting_id)
        if team is None:
            from app.foundry.webtools import WebTools
            from app.integrations import nabh
            from app.meetings import team as meeting_team

            model = nabh.client()  # Nabh models only for meetings, never the free main model
            if model is None:
                raise UiError("The meeting team runs on Nabh, and Nabh is not set up (NABH_API_KEY)", 409)
            bus = self.meeting_bus()
            team = meeting_team.MeetingTeam(meeting_id, self.meeting_store(), meeting_team.thinker(model), WebTools(),
                                            record=lambda kind, eid, item: bus.emit(meeting_id, kind, {"item": item}, eid),
                                            board=self.meeting_board(meeting_id))
            self._teams[meeting_id] = team
        return team

    def _write_minutes(self, meeting_id: str) -> None:
        """When a meeting ends, its minutes are written by themselves (when anything was said and Nabh is there)."""
        from app.meetings.team import MINUTES_ASK

        if not self.meeting_store().transcript(meeting_id, True):
            return
        try:
            self._meeting_team(meeting_id).ask(MINUTES_ASK, "minutes")
        except Exception as exc:  # no Nabh: the transcript and notes are kept; the minutes can be asked for later
            event(log, "Meeting minutes not started", logging.WARNING, error=str(exc)[:160])

    def meeting_team(self, payload: dict) -> dict:
        """You asked the team for something in a meeting (live or past): kept as a job at once, done in the background."""
        from app.meetings.team import TeamError

        mid = str(payload.get("meeting") or "") or self._meeting_id
        if not mid or self.meeting_store().meeting(mid) is None:
            raise UiError("no such meeting", 404)

        async def go():
            return self._meeting_team(mid).ask(str(payload.get("ask") or ""), str(payload.get("specialist") or ""),
                                               str(payload.get("after") or ""))
        try:
            return {"job": self.run(go(), timeout=10)}
        except TeamError as exc:
            raise UiError(str(exc), 422) from None

    EDITABLE = {"note": ("text", "section"), "decision": ("text", "status"), "action": ("task", "owner", "deadline", "priority", "status"),
                "question": ("text", "status"), "topic": ("title",)}

    def _user_item(self, mid: str, item: dict, kind: str) -> dict:
        """Yours (written or changed by you): kept, told, and never written over by XENIO's later readings."""
        stored = self.meeting_store().item(mid, {**item, "edited_by": "user"})
        self.meeting_bus().emit(mid, kind, {"item": stored}, f"{kind}:{stored['id']}:{stored['version']}")
        if self._intel is not None and getattr(self._intel, "meeting_id", "") == mid:
            self._intel.edited(stored)
        self._board_follow(mid, stored)
        return stored

    def meeting_edit(self, payload: dict) -> dict:
        """You change a note, decision, task or question (or the meeting's name). Only the fields that kind has."""
        mid = str(payload.get("meeting") or "")
        store = self.meeting_store()
        if store.meeting(mid) is None:
            raise UiError("no such meeting", 404)
        if "title" in payload and not payload.get("id"):
            title = " ".join(str(payload.get("title") or "").split())[:120]
            if not title:
                raise UiError("a meeting needs a name", 422)
            store.update(mid, title=title)
            self.meeting_bus().emit(mid, "meeting.renamed", {"title": title})
            return {"meeting": store.meeting(mid)}
        found = next((i for i in store.items(mid) if i["id"] == str(payload.get("id") or "")), None)
        if found is None or found["kind"] not in self.EDITABLE:
            raise UiError("no such note, decision, task or question", 404)
        changes = {k: v for k, v in (payload.get("changes") or {}).items() if k in self.EDITABLE[found["kind"]]}
        changes = {k: (" ".join(str(v).split())[:400] if v is not None else None) for k, v in changes.items()}
        if not changes:
            raise UiError("nothing to change", 422)
        states = {"action": ("open", "detected", "done", "dropped"), "question": ("open", "answered"),
                  "decision": ("proposed", "tentative", "confirmed", "rejected", "deferred")}.get(found["kind"])
        if "status" in changes and (states is None or changes["status"] not in states):
            raise UiError(f"a {found['kind']} can be: {', '.join(states or ())}", 422)
        return {"item": self._user_item(mid, {**found, **changes}, "item.edited")}

    def meeting_job(self, payload: dict) -> dict:
        """Pause, cancel or resume one of the team's jobs."""
        from app.meetings.team import TeamError

        mid = str(payload.get("meeting") or "")
        if self.meeting_store().meeting(mid) is None:
            raise UiError("no such meeting", 404)

        async def go():
            return self._meeting_team(mid).control(str(payload.get("id") or ""), str(payload.get("action") or ""))
        try:
            return {"job": self.run(go(), timeout=10)}
        except TeamError as exc:
            raise UiError(str(exc), 409) from None

    def meeting_command(self, payload: dict) -> dict:
        """The meeting room's console: what you type to XENIO. Plain commands are done here at once and for free; anything
        else goes to the team. Every answer is private: in your meeting chat, never in the meeting."""
        import uuid as _uuid

        from app.meetings import console

        mid = str(payload.get("meeting") or "") or self._meeting_id
        store = self.meeting_store()
        if not mid or store.meeting(mid) is None:
            raise UiError("no such meeting", 404)
        raw = " ".join(str(payload.get("text") or "").split())[:600]
        cmd = console.parse(raw)
        lines = store.transcript(mid, True)
        last = lines[-1] if lines else None
        live = mid == self._meeting_id and self._meetings is not None and \
            self._meetings.st.state in ("starting", "capturing", "paused", "reconnecting")
        if cmd.kind == "team":
            return {"kind": "team", **self.meeting_team({"meeting": mid, "ask": cmd.text})}
        if cmd.kind == "settings":
            reply, did = self._participation_command(mid, cmd), "settings"
            said = store.item(mid, {"id": f"console-{_uuid.uuid4().hex[:10]}", "kind": "console", "status": "settings", "command": raw,
                                    "reply": reply, "did": did, "via": str(payload.get("via") or "typed"), "evidence": [last["id"]] if last else []})
            self.meeting_bus().emit(mid, "console.replied", {"item": said}, f"console.replied:{said['id']}:1")
            return {"kind": "settings", "reply": reply, "item": said}
        did, item = "", None
        if cmd.kind == "help":
            reply = console.HELP
        elif cmd.kind == "capture":
            if not live:
                reply = "This meeting is not being captured now."
            else:
                state = self.meeting_capture({"action": cmd.action}).get("state")
                reply, did = {"pause": "Paused: nothing is being taken until you resume.", "resume": "Listening again.",
                              "stop": "Stopped. The minutes are being written."}[cmd.action], f"capture.{state}"
        elif cmd.kind == "answer":
            reply = console.answer(cmd.action, store.items(mid))
        elif cmd.kind in ("task", "note"):
            text = cmd.text or (last["text"] if cmd.extra.get("from_last_line") and last else "")
            if not text:
                reply = "Nothing has been said yet to make a task from."
            else:
                ev = [last["id"]] if last else []
                if cmd.kind == "task":
                    item = self._user_item(mid, {"id": f"action-you-{_uuid.uuid4().hex[:8]}", "kind": "action", "status": "open",
                                                 "task": text[:300], "owner": "You", "deadline": None, "priority": None,
                                                 "evidence": ev}, "action_item.created")
                    reply = f"Added to your tasks: {item['task']}"
                else:
                    item = self._user_item(mid, {"id": f"note-you-{_uuid.uuid4().hex[:8]}", "kind": "note", "status": "discussion",
                                                 "section": "discussion", "text": text[:400], "evidence": ev}, "note.created")
                    reply = "Noted."
                did = item["id"]
        elif cmd.kind == "sticky":
            item = self.meeting_board(mid).apply("add", {"type": "sticky", "text": cmd.text[:500], "color": "light_yellow",
                                                         "x": 0, "y": -320, "w": 200, "h": 200}, "user")
            reply, did = "On the whiteboard" + (" and in Meet." if self._miro.get(mid) else "."), item["id"]
        elif cmd.kind == "rename":
            self.meeting_edit({"meeting": mid, "title": cmd.text})
            reply, did = f"Renamed to “{cmd.text[:120]}”.", "renamed"
        elif cmd.kind == "job":
            jobs = store.items(mid, "job")
            want = ("queued", "working") if cmd.action in ("pause", "cancel") else ("paused", "failed", "cancelled")
            pick = [j for j in jobs if j["id"] == cmd.target] if cmd.target else [j for j in jobs if j["status"] in want]
            if len(pick) != 1:
                reply = ("No job is " + ("running." if cmd.action != "resume" else "paused or failed.")) if not pick else \
                    "Which one? " + " · ".join(f"{j['id']}: {j.get('ask', '')[:60]}" for j in pick[-5:])
            else:
                job = self.meeting_job({"meeting": mid, "id": pick[0]["id"], "action": cmd.action})["job"]
                word = {"pause": "Paused", "cancel": "Cancelled", "resume": "Started again"}[cmd.action]
                reply, did = f"{word}: {job.get('ask', '')[:80]}", job["id"]
        elif cmd.kind == "approval":
            pending = [a for a in store.items(mid, "approval") if a["status"] == "pending" and (not cmd.target or a["id"] == cmd.target)]
            if len(pending) != 1:
                reply = "Nothing is waiting for your yes." if not pending else \
                    "Which one? " + " · ".join(f"{a['id']}: {a.get('title', '')}" for a in pending)
            else:
                out = self.meeting_approve({"meeting": mid, "id": pending[0]["id"], "yes": cmd.action == "yes"})["item"]
                reply = {"done": "Done: added to your calendar.", "declined": "Not added."}.get(out["status"], f"Could not: {out.get('error', '')}")
                did = out["id"]
        else:
            reply = console.HELP
        said = self.meeting_store().item(mid, {"id": f"console-{_uuid.uuid4().hex[:10]}", "kind": "console", "status": cmd.kind,
                                               "command": raw, "reply": reply, "did": did, "via": str(payload.get("via") or "typed"),
                                               "evidence": [last["id"]] if last else []})
        self.meeting_bus().emit(mid, "console.replied", {"item": said}, f"console.replied:{said['id']}:1")
        return {"kind": cmd.kind, "reply": reply, "item": said}

    # ---- the model: your choice, and never stuck on one that stopped working ----------------------------------------------

    MODEL_CHECK_S = 45.0

    def model_choice(self):
        if getattr(self, "_model_choice", None) is None:
            from app.hermes.models import ModelChoice

            nabh = self.settings.hermes.nabh
            self._model_choice = ModelChoice(self.settings.data_dir, hermes_home=self.hermes_home, providers=self._model_providers,
                                             only_nabh=nabh.only_model if nabh else "")
            self._model_choice.on_listed = lambda: self.hub.publish("models.listed", {})
        return self._model_choice

    def _model_providers(self) -> set[str]:
        """Whose models can answer here: those Hermes is set up with, and Nabh when XENIO has its key."""
        from app.hermes.model_info import read_model_setup

        setup = read_model_setup(self.hermes_home)
        nabh = self.settings.hermes.nabh
        have = {"openrouter" if setup.provider in ("", "auto") else setup.provider, *(p for p, _ in setup.fallbacks)}
        return have | ({"nabh"} if nabh and nabh.api_key else set())

    def _config_model(self) -> str:
        """The model in Hermes' config.yaml, as a picker id."""
        from app.hermes.model_info import read_model_setup

        setup = read_model_setup(self.hermes_home)
        if not setup.model:
            return ""
        return f"custom:nabh:{setup.model}" if setup.provider == "nabh" else f"{setup.provider or 'openrouter'}:{setup.model}"

    def _lock_realtime(self, model: str) -> None:
        """Hands / real-time mode keeps its own model (Settings), whatever the chat's model picker says."""
        try:
            from app import realtime

            realtime.runtime().lock_model(model)
        except Exception:  # noqa: BLE001 - no real-time agent here (tests, no key): nothing to lock
            log.debug("real-time model not locked", exc_info=True)

    def models(self) -> dict:
        out = self.model_choice().catalog(self._config_model(), wait=False)  # the message box never waits for OpenRouter's list
        out["in_use"] = getattr(self.orchestrator.hermes, "preferred_model", "") or out["current"]
        return out

    def choose_model(self, payload: dict) -> dict:
        """You picked a model in the chat: used from the next reply on, and remembered."""
        model_id = str(payload.get("model") or "").strip()
        cat = self.model_choice().catalog(self._config_model(), wait=False)
        if model_id not in {m["id"] for m in cat["measured"] + cat["more"]}:
            raise UiError("that model is not offered (OpenRouter may have withdrawn it)", 422)
        hermes = self.orchestrator.hermes
        if not hasattr(hermes, "set_model"):
            raise UiError("this XENIO cannot switch models", 409)
        try:
            self.run(hermes.set_model(model_id), timeout=75)
        except UiError:
            raise
        except Exception as exc:  # busy mid-reply, or the provider refused it: said as it is
            raise UiError(f"Not switched: {str(exc)[:200]}", 409) from None
        self.model_choice().save(model_id)
        self.record_system("Model changed", model=model_id)
        self.hub.publish("model.changed", {"model": model_id, "why": "you chose it"})
        return self.models()

    def _model_in_use(self) -> str:
        return getattr(self.orchestrator.hermes, "preferred_model", "") or self.model_choice().current(self._config_model())

    def _effort_note(self) -> str:
        from app.hermes.effort import NOTES

        return NOTES.get(self.model_choice().chosen_effort(self._model_in_use()), "")

    def choose_effort(self, payload: dict) -> dict:
        """How hard the model in use thinks, from the next message on. It is kept at once; Hermes is told in the background, which takes a few seconds."""
        from app.hermes.effort import LEVELS

        level, model_id = str(payload.get("effort") or ""), self._model_in_use()
        if level not in LEVELS:
            raise UiError("effort is one of: " + ", ".join(LEVELS), 422)
        if not model_id:
            raise UiError("no model is chosen yet", 409)
        self.model_choice().save_effort(model_id, level)
        self.record_system("Effort changed", model=model_id, effort=level)
        self.hub.publish("effort.changed", {"model": model_id, "effort": level})
        asyncio.run_coroutine_threadsafe(self._apply_effort(), self.loop)
        return self.models()

    EFFORT_WAIT_S = 1.2  # the slider is often moved more than once: only where it ends up is worth telling Hermes

    async def _apply_effort(self) -> None:
        from app.hermes.effort import hermes_value, write

        self._effort_turn = turn = getattr(self, "_effort_turn", 0) + 1
        await asyncio.sleep(self.EFFORT_WAIT_S)
        if getattr(self, "_effort_lock", None) is None:
            self._effort_lock = asyncio.Lock()
        async with self._effort_lock:
            if turn != self._effort_turn:  # moved again since
                return
            choice, model_id = self.model_choice(), self._model_in_use()
            level = choice.effort(model_id)
            value = hermes_value(model_id, level, choice.effort_kind(model_id))
            try:
                changed = await asyncio.to_thread(write, self._hermes(), self.hermes_home, self.settings.data_dir / "backups", model_id, value)
                hermes = self.orchestrator.hermes
                if changed and hasattr(hermes, "set_model") and model_id == self._model_in_use():
                    await hermes.set_model(model_id)  # after the answer that is being written, if there is one
                event(log, "Effort set", model=model_id, effort=level, thinking=value or "its own", changed=changed)
            except Exception as exc:  # noqa: BLE001 - the way of working is already in use; the thinking follows with the next choice
                event(log, "Effort not told to Hermes", logging.WARNING, model=model_id, effort=level, error=str(exc)[:160])

    async def _watch_model(self) -> None:
        """When the model in use is refused for good (gone, no longer free, out of credit), move to the next working one."""
        choice = self.model_choice()
        while True:
            await asyncio.sleep(self.MODEL_CHECK_S)
            try:
                hermes = self.orchestrator.hermes
                current = getattr(hermes, "preferred_model", "") or choice.current(self._config_model())
                why = await asyncio.to_thread(choice.refused_since_last_look, current)
                if not why:
                    continue
                nxt = choice.next_after(current, self._config_model())
                if not nxt:
                    continue
                await hermes.set_model(nxt)
                choice.save(nxt, f"{current} stopped working: {why}")
                event(log, "Model switched by itself", logging.WARNING, was=current, now=nxt, why=why)
                self.record_system("Model switched by itself", "attention", was=current, now=nxt, why=why)
                self.hub.publish("model.changed", {"model": nxt, "was": current, "why": why})
            except Exception as exc:  # noqa: BLE001 - tried again on the next look
                event(log, "Model watch skipped", logging.INFO, error=str(exc)[:160])

    MUSIC_CHECK_S = 2.0
    MUSIC_CLOSED_S = 6.0  # no player is open: looked at less often

    async def watch_music(self, music=None) -> None:
        """The song that is really playing (Spotify or Music), for Home. Only shown: never logged or kept."""
        if host.WINDOWS and music is None:  # Windows tells nobody what plays without a package of its own
            return
        if music is None:
            from app.media import Music

            music = Music()
        failed = 0
        while failed < 5:  # not allowed to ask, or no such app: it stops trying
            try:
                is_open, song = await asyncio.to_thread(music.playing_now)
                failed = 0
            except Exception as exc:  # noqa: BLE001 - a look that failed says nothing about the music
                failed += 1
                is_open, song = False, None
                event(log, "Music watch skipped", logging.INFO, error=type(exc).__name__)
            if song != self.state.playing:
                self.state.playing = song
                self.publish_state()
            await asyncio.sleep(self.MUSIC_CHECK_S if is_open else self.MUSIC_CLOSED_S)

    # ---- before the meeting (Phase 9) ------------------------------------------------------------------------------------

    BRIEF_BEFORE_S = 30 * 60   # a briefing is made by itself this long before a meeting
    BRIEF_CHECK_S = 5 * 60

    def meeting_briefings(self):
        if getattr(self, "_briefings", None) is None:
            from app.integrations import nabh
            from app.meetings import prep
            from app.personal.projects import Projects

            model = nabh.client()  # Nabh only, as for everything in meetings
            self._briefings = prep.Briefings(self.meeting_store(), prep.thinker(model) if model is not None else None,
                                             projects=lambda: Projects().list(include_done=False))
        return self._briefings

    def _meetings_ahead(self, hours: float = 72.0, fresh: bool = False) -> list[dict]:
        if self.calendar is None:
            raise UiError("Google Calendar is not set up in this XENIO", 409)
        at, events = self._ahead
        if fresh or time.monotonic() - at > 60 or not at:
            from app.integrations.base import IntegrationError

            try:
                events = self.calendar.meetings_ahead(hours)
            except IntegrationError as exc:
                raise UiError(f"Google Calendar: {exc}", 409) from None
            self._ahead = (time.monotonic(), events)
        return events

    def meeting_upcoming(self, fresh: bool = False) -> dict:
        """Meetings in the next three days, each with whether its briefing is ready."""
        if self.calendar is None:
            return {"connected": False, "events": [], "why": "Google Calendar is not set up in this XENIO"}
        state = self.calendar.auth_state()
        if not state.connected:
            return {"connected": False, "events": [], "why": state.setup or state.detail}
        try:
            events = self._meetings_ahead(fresh=fresh)
        except UiError as exc:
            return {"connected": True, "events": [], "why": str(exc)}
        store = self.meeting_store()
        return {"connected": True, "why": "", "events": [{**{k: e[k] for k in ("id", "title", "start", "end", "meet", "organizer")},
                                                          "people": len(e["attendees"]), "briefed": store.briefing(e["id"]) is not None}
                                                         for e in events]}

    def meeting_briefing(self, event_id: str, fresh: bool = False) -> dict:
        ev = next((e for e in self._meetings_ahead() if e["id"] == event_id), None)
        if ev is None:
            ev = next((e for e in self._meetings_ahead(fresh=True) if e["id"] == event_id), None)
        if ev is None:
            raise UiError("that meeting is not on your calendar in the next three days", 404)
        return self.meeting_briefings().brief(ev, fresh=fresh)

    async def _brief_ahead(self) -> None:
        """Every few minutes: a meeting starting within half an hour gets its briefing, and you are told once."""
        while True:
            try:
                state = await asyncio.to_thread(self.calendar.auth_state)
                if state.connected:
                    events = await asyncio.to_thread(self._meetings_ahead, 2.0)
                    now = datetime.now().astimezone()
                    for ev in events:
                        try:
                            starts = datetime.fromisoformat(ev["start"])
                        except ValueError:
                            continue
                        if 0 <= (starts - now).total_seconds() <= self.BRIEF_BEFORE_S and ev["id"] not in self._briefed_told:
                            await asyncio.to_thread(self.meeting_briefings().brief, ev)
                            self._briefed_told.add(ev["id"])
                            self.hub.publish("meeting.briefing.ready", {"event": ev["id"], "title": ev["title"], "start": ev["start"]})
            except Exception as exc:  # noqa: BLE001 - never stops XENIO; tried again next time
                event(log, "Briefings ahead not checked", logging.WARNING, error=str(exc)[:160])
            await asyncio.sleep(self.BRIEF_CHECK_S)

    def _link_event(self, mid: str, event_id: str) -> None:
        """A meeting started from its briefing: named after the event, linked to it (so the next one finds it), and its
        agenda given to Proactive mode."""
        try:
            ev = next((e for e in self._meetings_ahead() if e["id"] == event_id), None)
        except UiError:
            ev = None
        if ev is None:
            return
        store = self.meeting_store()
        store.update(mid, title=ev["title"][:120])
        store.item(mid, {"id": "event", "kind": "calendar", "status": "linked", "event": ev["id"], "series": ev.get("series", ""),
                         "title": ev["title"], "start": ev["start"], "attendees": ev["attendees"], "meet": ev.get("meet", ""), "evidence": []})
        kept = store.briefing(ev["id"])
        if kept is not None and kept["body"].get("agenda"):
            self.meeting_participation().set(mid, {"agenda": [a["text"] for a in kept["body"]["agenda"]]})
        self.meeting_bus().emit(mid, "meeting.renamed", {"title": ev["title"][:120], "from_calendar": True})

    # ---- taking part: voice, Silent / Proactive (Phase 8) ------------------------------------------------------------------

    def meeting_participation(self):
        if getattr(self, "_participation", None) is None:
            from app.meetings.participation import Settings

            self._participation = Settings(self.meeting_store(), self.settings.data_dir)
        return self._participation

    def _participation_command(self, mid: str, cmd) -> str:
        settings = self.meeting_participation()
        if cmd.action == "quiet":
            minutes = max(1, min(240, int(cmd.extra.get("minutes") or 15)))
            settings.set(mid, {"quiet_until": time.time() + minutes * 60})
            return f"Quiet for {minutes} minutes: nothing raised until then. Commands still work."
        if cmd.action == "unquiet":
            settings.set(mid, {"quiet_until": 0})
            return "Quiet period over."
        if cmd.action in ("proactive", "silent"):
            settings.set(mid, {"mode": cmd.action})
            return ("Proactive: I'll raise open questions, missing owners, clashes, deadlines and risks, privately."
                    if cmd.action == "proactive" else "Silent: I'll only answer when you ask.")
        if cmd.action == "watch":
            now = settings.get(mid)
            settings.set(mid, {"watch": [*now["watch"], cmd.text][-20:], "mode": now["mode"]})
            return f"Watching for “{cmd.text}”." + ("" if now["mode"] == "proactive" else " (Turn on Proactive for it to tell you.)")
        return ""

    def meeting_participation_state(self, meeting_id: str) -> dict:
        mid = meeting_id or self._meeting_id
        if not mid or self.meeting_store().meeting(mid) is None:
            raise UiError("no such meeting", 404)
        return {"meeting": mid, "settings": self.meeting_participation().get(mid),
                "supported": {"public_voice": False, "public_voice_why": "XENIO has no way to speak into a meeting on this Mac",
                              "private_voice": self.tts is not None}}

    def meeting_participation_set(self, payload: dict) -> dict:
        mid = str(payload.get("meeting") or "")
        if self.meeting_store().meeting(mid) is None:
            raise UiError("no such meeting", 404)
        changes = dict(payload.get("changes") or {})
        if changes.get("public_voice"):
            raise UiError("XENIO cannot speak into a meeting on this Mac; that stays off", 422)
        self.meeting_participation().set(mid, changes, as_default=payload.get("as_default") is True)
        return self.meeting_participation_state(mid)

    def meeting_nudge(self, payload: dict) -> dict:
        mid, nid = str(payload.get("meeting") or ""), str(payload.get("id") or "")
        store = self.meeting_store()
        found = next((n for n in store.items(mid, "nudge") if n["id"] == nid), None)
        if found is None:
            raise UiError("no such note from XENIO", 404)
        stored = store.item(mid, {**found, "status": "dismissed"})
        self.meeting_bus().emit(mid, "nudge.dismissed", {"item": stored}, f"nudge.dismissed:{nid}:{stored['version']}")
        return {"item": stored}

    def _nudge(self, mid: str, nudge: dict, notify: bool) -> None:
        """Something XENIO raises in Proactive mode: in the chat; popped up when your notification level says so; in your
        ears only with private voice on. Never into the meeting."""
        stored = self.meeting_store().item(mid, nudge)
        self.meeting_bus().emit(mid, "nudge.raised", {"item": stored, "notify": notify}, f"nudge.raised:{stored['id']}")
        if notify:
            self._say_privately(mid, nudge["text"])

    def _say_privately(self, mid: str, text: str) -> None:
        if not self.meeting_participation().get(mid)["private_voice"] or self.voice is None or self.loop is None:
            return
        speak = getattr(self.voice, "speak", None)
        if speak is not None:
            asyncio.run_coroutine_threadsafe(speak(text[:240]), self.loop)

    def _hold_voice(self, on: bool) -> None:
        if self.voice is not None and hasattr(self.voice, "meeting_hold"):
            self.voice.meeting_hold = on

    def _voice_command(self, mid: str, heard: dict, line: dict) -> None:
        """You said "Xenio, ..." in the meeting: the same as typing it, kept as said by voice."""
        import uuid as _uuid

        store = self.meeting_store()
        if heard.get("ask"):
            said = store.item(mid, {"id": f"console-{_uuid.uuid4().hex[:10]}", "kind": "console", "status": "ask", "command": line.get("text", ""),
                                    "reply": "Yes? Say what you want after “Xenio”, or type it here.", "via": "voice", "evidence": [line["id"]]})
            self.meeting_bus().emit(mid, "console.replied", {"item": said}, f"console.replied:{said['id']}:1")
            return
        out = self.meeting_command({"meeting": mid, "text": heard["command"], "via": "voice"})
        if heard.get("public"):
            note = store.item(mid, {"id": f"console-{_uuid.uuid4().hex[:10]}", "kind": "console", "status": "public", "command": line.get("text", ""),
                                    "reply": "I don't speak into the meeting. What I make for this is here, for you to share.", "via": "voice",
                                    "evidence": [line["id"]]})
            self.meeting_bus().emit(mid, "console.replied", {"item": note}, f"console.replied:{note['id']}:1")
        if out.get("reply"):
            self._say_privately(mid, out["reply"])

    def _past_items(self, mid: str) -> list[dict]:
        """Other meetings' decisions, tasks and questions, for "last time you decided ..."."""
        store, out = self.meeting_store(), []
        for m in store.meetings(limit=30):
            if m["id"] == mid:
                continue
            for i in store.items(m["id"]):
                if i["kind"] in ("decision", "action", "question"):
                    out.append({**i, "meeting_title": f"{m['title']}"})
        return out[:600]

    # ---- the whiteboard (Phase 7) --------------------------------------------------------------------------------------

    def meeting_board(self, meeting_id: str):
        board = self._boards.get(meeting_id)
        if board is None:
            from app.meetings.board import Board

            bus = self.meeting_bus()
            board = Board(meeting_id, self.meeting_store(), record=lambda kind, eid, payload: bus.emit(meeting_id, kind, payload, eid),
                          on_change=lambda op, item: self._miro_send(meeting_id, op, item))
            self._boards[meeting_id] = board
            board.catch_up(self.meeting_store().items(meeting_id))  # a meeting from before the board: its points, once
        return board

    def _board_follow(self, mid: str, item: dict) -> None:
        try:
            self.meeting_board(mid).follow(item)
        except Exception as exc:  # the board never stops the notes
            event(log, "Board did not follow an item", logging.WARNING, error=str(exc)[:160])

    def _miro_worker(self):
        if self._miro_work is None:
            from concurrent.futures import ThreadPoolExecutor

            self._miro_work = ThreadPoolExecutor(max_workers=1, thread_name_prefix="xenio-miro")
        return self._miro_work

    def _miro_sync(self, mid: str):
        """The Miro link of this meeting's board, when there is one (and the token is in the Keychain)."""
        sync = self._miro.get(mid)
        if sync is not None:
            return sync
        meta = next((i for i in self.meeting_store().items(mid, "board_meta") if i["id"] == "miro"), None)
        if meta is None or not meta.get("board"):
            return None
        from app.foundry.mcp import Keychain
        from app.meetings.miro import KEYCHAIN_ACCOUNT, MiroClient, MiroError, MiroSync

        token = Keychain().get(KEYCHAIN_ACCOUNT)
        if not token:
            return None
        try:
            sync = MiroSync(self.meeting_board(mid), MiroClient(token, meta["board"]))
        except MiroError:
            return None
        self._miro[mid] = sync
        return sync

    def _miro_send(self, mid: str, op: str, item: dict) -> None:
        sync = self._miro.get(mid)
        if sync is not None:
            self._miro_worker().submit(self._quietly, sync.push, op, item)

    @staticmethod
    def _quietly(fn, *args):
        try:
            return fn(*args)
        except Exception as exc:  # said on the board's page (last_error), logged; never a crash
            event(log, "Miro step failed", logging.WARNING, error=str(exc)[:160])
            return None

    def _miro_pull(self, mid: str, every: float = 6.0) -> None:
        sync = self._miro.get(mid) if mid else None
        if sync is None or time.monotonic() - self._miro_pulled.get(mid, 0) < every:
            return
        self._miro_pulled[mid] = time.monotonic()
        self._miro_worker().submit(self._quietly, sync.pull)

    def meeting_board_state(self, meeting_id: str) -> dict:
        mid = meeting_id or self._meeting_id
        if not mid or self.meeting_store().meeting(mid) is None:
            raise UiError("no such meeting", 404)
        board = self.meeting_board(mid)
        sync = self._miro_sync(mid)
        self._miro_pull(mid, 5.0)
        meta = next((i for i in self.meeting_store().items(mid, "board_meta") if i["id"] == "miro"), None)
        return {"meeting": mid, "items": board.items(), "version": board.version(), "history": board.history()[-200:],
                "miro": {"connected": sync is not None, "url": (meta or {}).get("url", ""), "name": (meta or {}).get("name", ""),
                         "linked": bool(meta), "error": sync.last_error if sync else "",
                         "sent": sync.stats["sent"] if sync else 0, "failed": sync.stats["failed"] if sync else 0}}

    def meeting_board_op(self, payload: dict) -> dict:
        """You change the board: add, move, rewrite, recolour or remove one item. From an old view, a conflict is said."""
        from app.meetings.board import BoardConflict, BoardError

        mid = str(payload.get("meeting") or "")
        if self.meeting_store().meeting(mid) is None:
            raise UiError("no such meeting", 404)
        base = payload.get("base_version")
        try:
            item = self.meeting_board(mid).apply(str(payload.get("op") or ""), dict(payload.get("item") or {}), "user",
                                                 int(base) if base is not None else None)
        except BoardConflict:
            raise UiError("Someone changed this meanwhile; the board now shows their version", 409) from None
        except BoardError as exc:
            raise UiError(str(exc), 422) from None
        return {"item": item}

    def meeting_board_restore(self, payload: dict) -> dict:
        mid = str(payload.get("meeting") or "")
        if self.meeting_store().meeting(mid) is None:
            raise UiError("no such meeting", 404)
        return {"changed": self.meeting_board(mid).restore(int(payload.get("seq") or 0))}

    def meeting_board_miro(self, payload: dict) -> dict:
        """Put this meeting's board in Google Meet: link a Miro board (or make one), and keep the two in step.
        The token goes to the Keychain and is never sent back."""
        from app.foundry.mcp import Keychain, McpError
        from app.meetings.miro import KEYCHAIN_ACCOUNT, MiroClient, MiroError, MiroSync, board_id

        mid = str(payload.get("meeting") or "")
        store = self.meeting_store()
        meeting = store.meeting(mid)
        if meeting is None:
            raise UiError("no such meeting", 404)
        action = str(payload.get("action") or "connect")
        keychain = Keychain()
        if action == "disconnect":
            self._miro.pop(mid, None)
            store.item(mid, {"id": "miro", "kind": "board_meta", "status": "unlinked", "board": "", "url": "", "evidence": []})
            if payload.get("forget_token"):
                keychain.delete(KEYCHAIN_ACCOUNT)
            return self.meeting_board_state(mid)
        token = str(payload.get("token") or "").strip()
        try:
            if token:
                keychain.put(KEYCHAIN_ACCOUNT, token)
            token = token or keychain.get(KEYCHAIN_ACCOUNT)
            if not token:
                raise UiError("Paste your Miro token first (from a Miro app with boards:read and boards:write)", 422)
            if payload.get("create"):
                made = MiroClient.create_board(token, meeting.get("title") or "XENIO meeting")
                bid = made["id"]
            else:
                bid = board_id(str(payload.get("board") or ""))
            client = MiroClient(token, bid)
            info = client.check()
        except McpError as exc:
            raise UiError(str(exc), 422) from None
        except MiroError as exc:
            raise UiError(str(exc), 422 if exc.status in (0, 401, 403, 404) else 502) from None
        store.item(mid, {"id": "miro", "kind": "board_meta", "status": "linked", "board": info["id"], "url": info["url"],
                         "name": info["name"], "evidence": []})
        sync = MiroSync(self.meeting_board(mid), client)
        self._miro[mid] = sync
        self._miro_worker().submit(self._quietly, sync.push_all)
        event(log, "Meeting board linked to Miro", meeting=mid)
        return self.meeting_board_state(mid)

    def meeting_approve(self, payload: dict) -> dict:
        """A team proposal that changes something outside XENIO (a calendar event): done only on your yes, once."""
        mid, pid, yes = str(payload.get("meeting") or ""), str(payload.get("id") or ""), payload.get("yes") is True
        store = self.meeting_store()
        found = next((i for i in store.items(mid, "approval") if i["id"] == pid), None)
        if found is None:
            raise UiError("no such proposal", 404)
        if found["status"] != "pending":
            raise UiError(f"already {found['status']}", 409)
        bus = self.meeting_bus()

        def keep(item, kind):
            stored = store.item(mid, item)
            bus.emit(mid, kind, {"item": stored}, f"{kind}:{pid}:{stored['version']}")
            return stored
        if not yes:
            return {"item": keep({**found, "status": "declined"}, "approval.declined")}
        keep({**found, "status": "approved"}, "approval.approved")
        from app.meetings.team import carry_out

        done = carry_out(found)
        return {"item": keep({**found, **done}, "approval.done" if done["status"] == "done" else "approval.failed")}

    def meeting_store(self):
        if self._meeting_store is None:
            from app.meetings.store import MeetingStore

            self._meeting_store = MeetingStore(self.settings.data_dir / "meetings.db")
        return self._meeting_store

    def meeting_list(self) -> dict:
        """Every meeting, newest first: each one a conversation to reopen, with what it holds."""
        return {"meetings": self.meeting_store().meetings(), "live": self._meeting_id if self._meetings is not None and
                self._meetings.st.state in ("starting", "capturing", "paused", "reconnecting") else ""}

    def meeting_transcript(self, meeting_id: str = "") -> dict:
        """The lines so far (the live meeting's, or one from before): the page rebuilds from this once, then follows events."""
        mid = meeting_id or self._meeting_id
        if not mid:
            return {"meeting": None, "lines": []}
        store = self.meeting_store()
        return {"meeting": store.meeting(mid), "lines": store.transcript(mid),
                "items": [i for i in store.items(mid) if not i["kind"].startswith("board")]}  # the board has its own page

    def _meeting_line(self, kind: str, line: dict) -> None:
        """A transcript line (partial, final, retracted) or a gap: kept, logged in order, and on the page at once."""
        store, mid = self.meeting_store(), self._meeting_id
        if kind in ("transcript.segment.partial", "transcript.segment.final"):
            store.segment(mid, line)
        self.meeting_bus().emit(mid, kind, line, f"{kind}:{line.get('id')}:{line.get('seq', '')}")

    def _meeting_follow(self) -> None:
        """While a meeting is captured: its sound is transcribed as it comes (Nabh Whisper, app/meetings/transcribe.py),
        and its state - time, sources, loudness - is published a few times a second for the indicator and the room."""
        for task in self._meeting_tasks:
            task.cancel()
        capture = self.meetings()
        from app.meetings.transcribe import LiveTranscriber
        from app.voice.stt import create_stt

        stt = create_stt(self.settings.stt)  # its own: the voice engine's settings (follow-up rules) never touch it
        self._meeting_id = capture.st.session
        self.meeting_store().create(self._meeting_id, f"Meeting {datetime.now().strftime('%d %b %H:%M')}", "mac",
                                    capture.st.app)
        from app.integrations import nabh
        from app.meetings import intel

        model = nabh.client()  # the user's decision: meetings run on Nabh models only, never the free main model
        mid, bus = self._meeting_id, self.meeting_bus()
        self._intel = intel.MeetingIntel(mid, self.meeting_store(), intel.writer(model),
                                         emit=lambda kind, data: bus.emit(mid, kind, data),
                                         record=lambda kind, eid, item: (bus.emit(mid, kind, {"item": item}, eid), self._board_follow(mid, item))) \
            if model is not None else None
        from app.meetings.participation import Proactive, VoiceCommands

        voice = VoiceCommands(name=getattr(self.settings, "name", "") or "Xenio")
        settings = self.meeting_participation()
        self._proactive = Proactive(mid, self.meeting_store(), settings, lambda nudge, notify: self._nudge(mid, nudge, notify),
                                    past=self._past_items)

        def on_final(line: dict) -> None:
            heard = voice.hear(line, settings.get(mid)["wake"])
            if heard is not None:  # yours, to XENIO: done privately, and not part of the meeting's notes
                asyncio.get_running_loop().run_in_executor(None, self._quietly, self._voice_command, mid, heard, line)
                return
            if self._intel is not None:
                self._intel.add_line(line)
            self._proactive.line(line)
        self._transcriber = LiveTranscriber(stt, self._meeting_line, on_final=on_final) if stt is not None else None
        self._hold_voice(True)
        if stt is None:
            self.meeting_bus().emit(self._meeting_id, "transcript.unavailable", {"why": "speech recognition is not set up (run `xenio setup`)"})

        async def listen():
            transcriber = self._transcriber
            if transcriber is not None:
                transcriber.start(capture.st.started)
            async for chunk in capture.chunks():
                if transcriber is not None:
                    await transcriber.feed(chunk)
            if transcriber is not None:
                await transcriber.flush()
                event(log, "Meeting transcript totals", meeting=self._meeting_id, **transcriber.summary())
            if self._intel is not None:
                await self._intel.finish()
            self.meeting_store().update(self._meeting_id, state="ended", ended=time.time(), app=capture.st.app)
            self.meeting_bus().emit(self._meeting_id, "meeting.closed", {"lines": len(self.meeting_store().transcript(self._meeting_id, True))},
                                    f"closed:{self._meeting_id}")
            self._hold_voice(False)
            self._write_minutes(self._meeting_id)

        async def tick():
            checked = time.monotonic()
            while capture.st.state not in ("stopped", "error", "idle"):
                if self._intel is not None:
                    self._intel.maybe_run()  # a batch that is due by time, not only by lines
                self._miro_pull(self._meeting_id)
                if time.monotonic() - checked > 5.0:  # the proactive rules: cheap, but not four times a second
                    checked = time.monotonic()
                    self._quietly(self._proactive.check)
                self.state.meeting = capture.status()
                self.publish_state()
                await asyncio.sleep(0.25)
            self.state.meeting = capture.status()
            self.publish_state()

        self._meeting_tasks = [asyncio.ensure_future(listen()), asyncio.ensure_future(tick())]

    def phantom_choose(self, payload: dict) -> dict:
        """Take over, or XENIO joins openly: your choice after they asked whether it is a bot."""
        if self.phantom is None:
            raise UiError("Phantom Mode is not available", 404)
        from app.live.phantom import PhantomError

        choice = str(payload.get("choice") or "")

        async def choose():
            return self.phantom.choose(choice)
        try:
            return self.run(choose(), timeout=5)
        except PhantomError as exc:
            raise UiError(str(exc), 409) from None

    def phantom_stop(self, why: str = "you stopped it") -> bool:
        if self.phantom is None or not (self.phantom.session or self.phantom.offer):
            return False

        working = self.phantom.session is not None and self.phantom.session.kind == "task"

        async def stop():
            try:
                from app import realtime

                realtime.runtime().stop(why)
            except Exception:  # noqa: BLE001
                pass
            out = self.phantom.stop(why)
            if working and self.orchestrator.busy:
                # measured 2026-11-21: Stop ended Phantom Mode, but the step it was on went on clicking in Safari
                await self.orchestrator.interrupt()
            return out
        try:
            return bool(self.run(stop(), timeout=10).get("stopped"))
        except Exception:  # noqa: BLE001
            return False

    async def phantom_task(self, s, phantom) -> None:
        """A task in Phantom Mode: XENIO's main agent works on it step after step, each step a full turn with its tools,
        until it says it is done, needs you, runs out of time or steps, or you stop it. Small confirmable steps inside
        XENIO's workspace go ahead under a task grant; anything outside it, or high risk, still asks."""
        from app.live.phantom import NAME

        for _ in range(240):  # the turn that started it finishes first
            if not self.turn_running():
                break
            await asyncio.sleep(0.25)
        left = max(60.0, s.until - time.monotonic())
        if self.gate is not None and hasattr(self.gate, "grant_task"):
            self.gate.grant_task(f"{NAME}: {s.goal[:120]}", left)
        text = f"{NAME}: {s.goal}"
        try:
            done_live = await self._phantom_realtime(s, phantom)
            if done_live is True or s.status == "ended":
                return
            if done_live:  # it did part of it on the screen and handed the rest on
                text = f"{NAME}: {s.goal}\n{done_live}"
            for step in range(1, PHANTOM_ROUNDS + 1):
                if s.status == "ended" or time.monotonic() >= s.until:
                    break
                phantom.progress(f"Working · step {step}")
                turn_id = uuid.uuid4().hex[:12]
                task = asyncio.ensure_future(self._turn(turn_id, text, "phantom", context=PHANTOM_NOTE.format(goal=s.goal.replace('"', "'")),
                                                        quiet=True))
                self._turn_task = task
                response = await task
                if s.status == "ended":
                    break
                if response is None or getattr(response, "cancelled", False):
                    for _ in range(40):  # a steer starts its turn just after this one stops: give it a moment to appear
                        if self._turn_task is not task or s.status == "ended":
                            break
                        await asyncio.sleep(0.05)
                    steering = self._turn_task
                    if steering is not None and steering is not task and not steering.done():
                        await steering  # you guided it mid-step: that turn carried on, and the work goes on after it
                        text = f"{NAME}: keep going with the task, taking in what the user just said."
                        continue
                    break
                found = PHANTOM_STATUS.findall(response.text or "")
                status, note = (found[-1][0].upper(), found[-1][1].strip()) if found else ("CONTINUE", "")
                first = next((line.strip() for line in (response.text or "").splitlines() if line.strip() and not line.strip().upper().startswith("PHANTOM:")), "")
                phantom.progress(note[:80] or f"Step {step} done", summary=(note if status == "DONE" else first)[:200])
                if status == "DONE":
                    s.summary = note[:200] or s.summary
                    break
                if status == "NEED_YOU":
                    phantom.ask(note or "XENIO needs you to decide something to go on.")
                    while s.status == "waiting_for_you" and time.monotonic() < s.until:
                        await asyncio.sleep(0.5)
                    if s.status == "ended":
                        break
                    text = f"{NAME}: the user answered: {s.guidance[-1] if s.guidance else 'go on'}. Keep going with the task."
                    s.nudge = False
                    continue
                text = f"{NAME}: keep going with the task." + (f" {note}" if note else "")
        finally:
            if self.gate is not None and hasattr(self.gate, "end_task"):
                self.gate.end_task("Phantom Mode ended")

    async def _phantom_realtime(self, s, phantom):
        """A Phantom Mode task on the real-time agent (app/realtime): it works on the screen continuously instead of one
        main-model turn per step. True: finished (or ended); a note: what it did before handing the rest to the main
        agent; None: not a screen job, or no agent here."""
        import sys as _sys

        from app import realtime

        if _sys.platform != "darwin" or not realtime.wants(s.goal):
            return None
        rt = realtime.runtime()
        if rt.agent is None:
            return None
        desktop = getattr(getattr(self.orchestrator, "fast", None), "desktop", None)
        rt.bind(desktop=desktop, publish=(lambda **facts: desktop.publish("acting", **facts)) if desktop is not None else None)
        aura = self.aura()

        def on_event(kind: str, **data) -> None:
            if kind == "action":
                phantom.progress(f"{data.get('line', '')[:60]}")
            elif kind == "paused":
                phantom.progress("Paused while you use the mouse")
            elif kind == "say" and data.get("text"):
                phantom.progress(str(data["text"])[:80])

        rt.on_event = on_event
        task, kwargs, done = s.goal, {"max_turns": 40, "deadline_s": max(30.0, s.until - time.monotonic())}, []
        seen_guidance = len(s.guidance)
        try:
            for _ in range(6):  # each round ends with done, a question, a yes to ask for, or a hand-off
                aura.begin("Working")
                result = await rt.run(task, **kwargs)
                if result is None:
                    return None
                done = result.done_lines
                if s.status == "ended":
                    return True
                if result.status == "done":
                    s.summary = result.say[:200]
                    phantom.progress(result.say[:80] or "Done", summary=result.say[:200])
                    return True
                if result.status in ("needs_yes", "ask", "stopped", "failed", "timeout"):
                    if result.status in ("failed", "timeout") and not done:
                        return None
                    phantom.ask(result.say or "XENIO needs you to decide something to go on.")
                    while s.status == "waiting_for_you" and len(s.guidance) == seen_guidance and time.monotonic() < s.until:
                        await asyncio.sleep(0.3)
                    if s.status == "ended" or len(s.guidance) == seen_guidance:
                        return True
                    said = s.guidance[-1]
                    seen_guidance = len(s.guidance)
                    follow = rt.follow_up(said)
                    if follow is not None:
                        task, extra = follow
                        kwargs = {**kwargs, **extra}
                    else:
                        task = f"{s.goal} (the user then said: \"{said}\")"
                        kwargs = {**kwargs, "prior": done}
                    continue
                if result.status == "handoff":
                    note = "; ".join(done)[:600]
                    return f"[Done on the screen already: {note}]" if note else None
            return True
        finally:
            rt.on_event = None

    def set_paused(self, paused: bool) -> dict:
        self.state.paused = bool(paused)
        if paused:
            self.end_grant("XENIO was paused")
        self.publish_state()
        return self.state.snapshot()

    # ---- "allow for this task": the gate's task grant ----------------------------------------------------------------

    def grant_info(self) -> dict | None:
        grant = self.gate.task_grant() if self.gate is not None and hasattr(self.gate, "task_grant") else None
        if grant is None:
            return None
        return {**grant, "until": datetime.fromtimestamp(grant["until"]).isoformat(timespec="seconds"),
                "reason": self.redact(grant.get("reason") or "")}

    def grant_changed(self, _grant=None) -> None:
        self.hub.publish("grant.changed", {"grant": self.grant_info()})

    def end_grant(self, why: str = "ended by the user") -> dict:
        if self.gate is not None and hasattr(self.gate, "end_task") and self.gate.task_grant() is not None:
            self.gate.end_task(why)
        return {"grant": None}

    def dismiss_error(self) -> dict:
        self.state.dismiss_error()
        self.publish_state()
        return self.state.snapshot()

    def new_conversation(self) -> dict:
        if self.orchestrator.busy:
            raise UiError("XENIO is still answering: stop it first", 409)
        self.end_grant("a new conversation started")
        ok = self.run(self.orchestrator.new_session(), timeout=60)
        if not ok:
            raise UiError("Hermes could not start a new conversation", 502)
        self.conversation = []
        self.chat_id, self._session_for = None, None
        self.hub.publish("chat.reset", {})
        return {"ok": True}

    # ---- voice: the talk engine (app/ui/voice.py) and the existing speech services, never their keys ------------

    def voice_info(self) -> dict:
        engine = self.voice
        return {"stt": self.stt is not None, "tts": self.tts is not None, "engine": engine is not None,
                "wake": bool(engine is not None and engine.wake_available and engine.wake_enabled),
                "wake_phrase": self.settings.voice.wake_phrase, "problem": self.voice_problem or None,
                "default_voice": self.settings.tts.voice, "voices": list(ENGLISH_VOICES) if getattr(self.tts, "current_voice", None) else []}

    # ---- backups to Google Drive (app/backup.py): sealed here, the passphrase never leaves the Mac ----------------------

    @property
    def backups(self):
        if self._backups is None:
            from app.backup import Backups

            self._backups = Backups(self.settings.data_dir)
        return self._backups

    def backup_op(self, op: str, payload: dict) -> dict:
        """Settings: status, passphrase (set it; never sent back), daily (on/off), now (in the background), connect
        (Google's consent page in the browser, asking for Drive: only the files XENIO makes)."""
        import threading

        from app.backup import BackupError

        b = self.backups
        try:
            if op == "status":
                return b.status()
            if op == "passphrase":
                out = b.set_passphrase(str(payload.get("passphrase") or ""))
                self.record_system("Backup passphrase saved in the Keychain", "info")
                return out
            if op == "daily":
                return b.set_daily(bool(payload.get("on")))
            if op == "now":
                if b.running:
                    raise BackupError("a backup is already running")
                ready, why = b.drive_ready()
                if not ready:
                    raise BackupError(f"{why}: connect Google Drive first")
                if not b.secret.get():
                    raise BackupError("set a backup passphrase first")
                b.running = True  # shown at once; run() sets it again

                def go():
                    try:
                        out = b.run("from Settings")
                        self.record_system(f"Backed up to Google Drive: {out['last_size'] / 1e6:.1f} MB, encrypted", "info")
                    except BackupError as exc:
                        self.record_system(f"Backup failed: {exc}", "problem")
                    finally:
                        b.running = False
                        self.hub.publish("backup.changed", b.status())

                threading.Thread(target=go, name="xenio-backup", daemon=True).start()
                return b.status()
            if op == "connect":
                return self._connect_drive(b)
        except BackupError as exc:
            raise UiError(str(exc), 422) from None
        raise UiError("unknown backup step", 400)

    def _connect_drive(self, b) -> dict:
        import threading
        import webbrowser

        from app.integrations.base import IntegrationError
        from app.integrations.google import saved_client, sign_in

        client = saved_client(self.settings.data_dir)
        if client is None:
            raise UiError("connect Google first: run `python -m app.main --connect-google` once (it needs your OAuth client file)", 422)
        if b.connecting:
            return b.status()
        b.connecting = True

        def go():
            try:
                sign_in(client, webbrowser.open, say=lambda _line: None, folder=self.settings.data_dir)
                ready, _ = b.drive_ready()
                self.record_system("Google Drive connected for backups" if ready else
                                   "Google was connected again, but Drive was not allowed", "info" if ready else "problem")
            except IntegrationError as exc:
                self.record_system(f"Google Drive was not connected: {exc}", "problem")
            finally:
                b.connecting = False
                self.hub.publish("backup.changed", b.status())

        threading.Thread(target=go, name="xenio-drive-connect", daemon=True).start()
        return b.status()

    # ---- the mailroom and XENIO Cloud (app/ui/post.py) ------------------------------------------------------------------

    @property
    def post(self):
        with self._post_lock:
            if self._post is None:
                from app.ui.post import Post

                self._post = Post(self)
            return self._post

    def post_op(self, what: str, op: str, payload: dict, phone: bool = False) -> dict:
        from app.mail.room import MailError

        try:
            if what == "cloud":
                return self.post.cloud(op, payload)
            if what == "plan":
                return self.post.office.plan(op, payload)
            return self.post.mail(op, payload, phone) if op else self.post.state(phone)
        except MailError as exc:
            raise UiError(str(exc), 409) from None

    # ---- the daily brief (app/daily_brief.py): the day at one look, made from the real sources -------------------------

    def _brief_sources(self) -> dict:
        """Each section of the brief and where it comes from. A source that is not set up is left out or says why."""
        from app import daily_brief as db

        now = datetime.now().astimezone()
        sources = {"dsa": lambda: db.dsa_section(self._dsa()), "tasks": lambda: db.tasks_section(self._tasks()),
                   "reminders": lambda: db.reminders_section(self._reminders(), now), "heads_up": self._brief_heads_up, "mail": self._brief_mail}
        sources["plan"] = lambda: {"line": self.post.office.plan_line()}
        if self.calendar is not None:
            sources["schedule"] = lambda: db.schedule_section(self.calendar, now)
        sources["inbox"] = lambda: db.inbox_section(self._email())
        return sources

    def _email(self):
        from app.integrations.email import EmailIntegration

        return EmailIntegration()

    def _brief_mail(self) -> dict:
        """What the mailroom has for the brief (app/mail/digest.py): what needs you there, what went out, what came back, what is coming."""
        mail = self.post.office.state()
        digest = mail.get("digest") if mail["on"] else None
        return {"on": bool(mail["on"]), "account": mail["account"], "outreach": bool(mail["campaigns"]), **({k: digest[k] for k in ("needs", "n", "did", "next", "matters", "coming", "today", "yesterday")} if digest else {})}

    def _brief_heads_up(self) -> dict:
        """Approvals that wait, and the backup. Read from XENIO's own state only."""
        items = []
        try:
            waiting = len(self.approvals().get("pending") or [])
        except Exception:  # noqa: BLE001
            waiting = 0
        try:
            b = self.backups.status()
            if not b["drive"] or not b["passphrase"]:
                items.append({"tone": "info", "text": "Backups are not set up yet", "href": "#/settings"})
            elif b["last_error"]:
                items.append({"tone": "warn", "text": "The last backup failed: " + str(b["last_error"])[:80], "href": "#/settings"})
            elif b["last_ok"]:
                age = (datetime.now() - datetime.fromisoformat(b["last_ok"][:19])).days
                if age >= 2:
                    items.append({"tone": "warn", "text": f"Last backup was {age} days ago", "href": "#/settings"})
        except Exception:  # noqa: BLE001
            pass
        return {"items": items, "approvals": waiting}

    @property
    def daily_brief(self):
        if self._daily_brief is None:
            from app.daily_brief import DailyBrief

            self._daily_brief = DailyBrief(self.settings.data_dir, self._brief_sources)
        return self._daily_brief

    def brief_op(self, op: str, payload: dict) -> dict:
        """get (fresh=1 makes it again), settings, seen, speak (read out loud on XENIO's own voice)."""
        b = self.daily_brief
        if op == "get":
            return b.brief(fresh=bool(payload.get("fresh")))
        if op == "settings":
            try:
                b.set_settings({k: payload[k] for k in ("on", "time", "speak", "name", "on_open") if k in payload})
            except ValueError as exc:
                raise UiError(str(exc), 422) from None
            return b.brief()
        if op == "seen":
            b.mark_seen()
            return {"ok": True}
        if op == "opened":  # the page was opened: the first time after 6 AM, today's brief is read out without asking
            if self.loop is None or not b.due_on_open():
                return {"started": False}
            b.mark_delivered()  # straight away: a reload a second later does not start it twice
            asyncio.run_coroutine_threadsafe(self._deliver_brief(), self.loop)
            return {"started": True}
        if op == "speak":
            if self.voice is None:
                raise UiError("XENIO's voice is not running: the page reads it out instead", 409)
            text = b.brief()["spoken"]
            asyncio.run_coroutine_threadsafe(self.voice.announce(text), self.loop)
            return {"ok": True}
        raise UiError(f"unknown brief action: {op}", 400)

    async def keep_briefing(self, every: float = 60.0) -> None:
        """Once a morning, at the chosen time: the brief is made, you are told, and it is read out loud if that is on."""
        while True:
            try:
                b = self.daily_brief
                here, phones = await asyncio.to_thread(b.due), await asyncio.to_thread(b.due_on_phone)
                if phones:
                    b.mark_phoned()
                    await self._phone_brief()
                if here:
                    b.mark_delivered()
                    await self._deliver_brief(aloud=not (phones and self.remote is not None and self.remote.apps().get("apps")))  # your phone reads it: not two voices at once
            except Exception:  # noqa: BLE001 - the brief must never take XENIO down
                log.warning("The daily brief check failed", exc_info=True)
            await asyncio.sleep(every)

    async def _phone_brief(self) -> None:
        """Today's brief on your phone, which reads it to you: the short form on its screen, all of it out loud."""
        if self.remote is None:
            return
        from app.mail.digest import said

        try:
            made = await asyncio.to_thread(self.daily_brief.brief, True)
            n = len(made["needs"])
            greeting = f"Good morning{', ' + made['name'] if made['name'] else ''}" + (f": {n} thing{'s need' if n > 1 else ' needs'} you" if n else "")
            self.remote.notify(greeting, self.redact(" ".join(x for x in (said(made["needs"]), *made["lines"]) if x)), page="today", tag="brief", say=self.redact(made["spoken"]))
        except Exception:  # noqa: BLE001 - the brief must never take XENIO down
            log.warning("The daily brief did not reach the phone", exc_info=True)

    async def _deliver_brief(self, aloud: bool = True) -> None:
        """Today's brief, made fresh: the page is told, and it is read out on XENIO's voice when that is on."""
        from app.mail.say import full

        try:
            made = await asyncio.to_thread(self.daily_brief.brief, True)
            self.post.office.room.told_needs()
            thing = made["one_thing"]
            self.hub.publish("brief.ready", {"day": made["day"], "one_thing": " ".join(full(x) for x in (thing["title"], thing["why"].split(". ")[0]) if x)})
            self.record_system("Your daily brief is ready", "info")
            if aloud and made["settings"]["speak"] and self.voice is not None:
                await self._say_when_free(made["spoken"])
        except Exception:  # noqa: BLE001 - the brief must never take XENIO down
            log.warning("The daily brief could not be delivered", exc_info=True)

    async def keep_backing_up(self, every: float = 1800.0) -> None:
        """The daily backup, checked every half hour while XENIO runs (nothing happens until it is set up)."""
        while True:
            await asyncio.sleep(every)
            try:
                if await asyncio.to_thread(self.backups.maybe_daily):
                    self.record_system("Daily backup to Google Drive done", "info")
                    self.hub.publish("backup.changed", self.backups.status())
            except Exception:  # noqa: BLE001 - a backup must never take XENIO down
                log.warning("The daily backup check failed", exc_info=True)

    def attach_voice(self, engine) -> None:
        engine.wake_enabled = bool(self.ui_settings()["wake_word"])
        engine.talk_back = bool(self.ui_settings()["talk_back"])  # off (default): replies shown, only questions said
        self._lock_realtime(self.ui_settings()["realtime_model"])
        if self.voice_problem:
            self.record_system("Voice works again", "recovery")
        self.voice, self.voice_problem = engine, ""
        self.hub.publish("voice.changed", self.voice_info())

    def detach_voice(self, engine) -> None:
        if self.voice is engine:
            self.voice = None
            self.state.voice = ""
            self.hub.publish("voice.changed", self.voice_info())
            self.publish_state()

    def voice_unavailable(self, reason: str) -> None:
        event(log, "Talk engine unavailable", logging.WARNING, reason=reason)
        if reason != self.voice_problem:
            self.record_system(f"Voice stopped working: {reason}", "problem")
        self.voice_problem = reason
        self.hub.publish("voice.changed", self.voice_info())

    def _engine(self):
        if self.voice is None:
            raise UiError(f"XENIO's microphone is not in use{': ' + self.voice_problem if self.voice_problem else ''}",
                          503)
        return self.voice

    def voice_listen(self) -> dict:
        """The microphone button: XENIO listens on the Mac's microphone, as after "Hey XENIO"."""
        engine = self._engine()

        async def listen() -> str:
            return engine.listen_now()

        if self.run(listen(), timeout=5) == "busy":
            raise UiError("XENIO is still working on the last request: stop it or wait for the answer", 409)
        return {"listening": True}

    def voice_hands(self, on: bool) -> dict:
        """The chat's hands button: always listening, XENIO acts on the screen, short text replies, nothing said."""
        if on and not host.MAC:
            raise UiError("Reflex works only on a Mac so far. Just say or type what you want: XENIO does it here too, one step after the other", 409)
        engine = self._engine()
        fast = getattr(self.orchestrator, "fast", None)
        if fast is not None:
            fast.hands = bool(on)  # every request (not a question) goes to the screen agent first
        if on:
            self._lock_realtime(self.ui_settings()["realtime_model"])

        async def switch() -> dict:
            return engine.set_hands(bool(on))

        return self.run(switch(), timeout=5)

    def voice_dictating(self, on: bool) -> dict:
        """You speak a message into the page's box, and it is written down (ui/src/dictate): the talk engine keeps out of it."""
        engine = self.voice
        if engine is None:  # nothing here listens for "Hey XENIO"
            return {"dictating": False}

        async def switch() -> dict:
            return engine.dictating(bool(on))

        return self.run(switch(), timeout=5)

    def voice_finish(self) -> dict:
        engine = self._engine()

        async def finish() -> bool:
            return engine.finish_listening()

        return {"finished": self.run(finish(), timeout=5)}

    def voice_level(self) -> dict:
        engine = self.voice
        return {"level": engine.level() if engine is not None else 0.0, "phase": self.state.voice or None}

    def transcribe(self, audio: bytes, content_type: str) -> dict:
        if self.stt is None:
            raise UiError("speech recognition is not set up yet: run `xenio setup`", 503)
        if not audio:
            raise UiError("no audio was received", 422)
        if len(audio) > MAX_AUDIO_BYTES:
            raise UiError("that recording is too long", 413)
        kind = "audio/wav" if "wav" in (content_type or "") else (content_type or "audio/wav").split(";")[0]
        name = {"audio/wav": "speech.wav", "audio/mp4": "speech.m4a", "audio/ogg": "speech.ogg"}.get(kind, "speech.webm")  # XENIO Mobile records in AAC
        from app.voice.stt import STTError

        try:
            text = self.run(self.stt.transcribe(audio, filename=name, content_type=kind), timeout=60)
        except STTError as exc:
            raise UiError(f"speech recognition failed: {exc}", 502) from None
        except TimeoutError:
            raise UiError("speech recognition did not answer in time", 504) from None
        return {"text": str(text or "").strip()}

    def speaking_voice(self) -> str:
        """The voice of every word that XENIO says, also on your server and your phone."""
        from app.voice.tts import voice_of

        return voice_of(self.tts, self.settings.tts)

    def _use_voice(self, name: str) -> None:
        """From the next sentence on. ``name``: "" for the one in .env."""
        use = getattr(self.tts, "use_voice", None)
        if use is None:
            return
        use(name or self.settings.tts.voice)
        fillers = getattr(getattr(self, "voice", None), "fillers", None)
        if fillers is not None and self.loop is not None:
            def again() -> None:
                fillers.use_voice(self.speaking_voice())
                self._phrases_task = asyncio.ensure_future(fillers.warm())

            self.loop.call_soon_threadsafe(again)

    def speak(self, text: str, voice: str = "") -> bytes:
        """``voice``: a sample of another one than XENIO's own."""
        if self.tts is None:
            raise UiError("XENIO's voice is not set up yet: run `xenio setup`", 503)
        from app.voice.speech_text import to_speakable

        words = to_speakable(text or "")
        if not words.strip():
            raise UiError("there is nothing to say", 422)
        if voice and voice not in ENGLISH_VOICES:
            raise UiError("there is no such voice", 422)
        if self.voice is not None:  # the page is about to play this: XENIO stops talking first, never two voices at once
            self.loop.call_soon_threadsafe(self.voice.hush)
        from app.voice.tts import TTSError

        try:
            return self.run(self.tts.sample(words[:200], voice) if voice else self.tts.synthesize(words[:3000]), timeout=60)
        except TTSError as exc:
            raise UiError(f"speech output failed: {exc}", 502) from None
        except TimeoutError:
            raise UiError("speech output did not answer in time", 504) from None

    # ---- approvals ------------------------------------------------------------------------------------------------

    def approvals(self) -> dict:
        return {"pending": self.confirmer.pending(), "history": self.confirmer.history()}

    def decide(self, approval_id: str, decision: str, confirm_text: str = "") -> dict:
        return self.confirmer.decide(approval_id, decision, confirm_text)

    # ---- engineering (V6) -----------------------------------------------------------------------------------------

    def _run_summary(self, run: dict, live: bool) -> dict:
        tasks = run.get("tasks") or []
        counts: dict[str, int] = {}
        for t in tasks:
            counts[t.get("status", "pending")] = counts.get(t.get("status", "pending"), 0) + 1
        return {"id": run.get("id"), "request": self.redact(str(run.get("request") or ""))[:200],
                "mode": run.get("mode"), "status": run.get("status"), "project": run.get("project") or None,
                "created": run.get("created"), "updated": run.get("updated"), "verified": bool(run.get("verified")),
                "outcome": self.redact(str(run.get("outcome") or ""))[:300], "tasks": counts,
                "running": run.get("running", []), "live": live}

    def _live_run(self, run) -> dict:
        svc = self.engineering
        data = run.to_dict()
        graph = svc.orch.graphs.get(run.id)
        if graph is not None:
            data["tasks"] = [{k: getattr(t, k) for k in ("id", "title", "role", "description", "depends_on",
                                                          "allowed_paths", "status", "attempts", "failure")}
                             | {"result": {k: v for k, v in (t.result or {}).items()
                                           if k in ("summary", "changed_files", "model", "timings", "session")}}
                             for t in graph.tasks.values()]
        known = getattr(svc.orch, "live_tasks", {}).get(run.id, {})
        data["running"] = [{"task": tid,
                            "role": graph.tasks[tid].role if graph and tid in graph.tasks else known.get(tid, {}).get("role", ""),
                            "title": graph.tasks[tid].title if graph and tid in graph.tasks else known.get(tid, {}).get("title", tid),
                            "since": known.get(tid, {}).get("since"),
                            "model": svc.agents.models.get(session) or "Hermes main model"}
                           for tid, session in svc.orch.live.get(run.id, {}).items()]
        return data

    def _all_runs(self) -> list[tuple[dict, bool]]:
        svc = self.engineering
        if svc is None:
            return []
        live = [(self._live_run(r), True) for r in svc.runs.values()]
        saved = [(d, False) for d in svc._saved_runs()]
        return sorted(live + saved, key=lambda rl: str(rl[0].get("created") or ""), reverse=True)

    def runs(self) -> dict:
        if self.engineering is None:
            return {"available": False, "reason": "the engineering team is switched off (XENIO_ENGINEERING=false)",
                    "runs": []}
        return {"available": True, "runs": [self._run_summary(r, live) for r, live in self._all_runs()][:50]}

    def run_detail(self, run_id: str) -> dict:
        for run, live in self._all_runs():
            if run.get("id") == run_id:
                keep = ("id", "request", "mode", "status", "project", "created", "updated", "plan_summary", "risks",
                        "tasks", "events", "baseline_tests", "final_tests", "scope_violations", "test_tampering",
                        "security_findings", "reviews", "turns", "answer", "outcome", "verified", "diff_stat",
                        "approvals_needed", "report_path", "running", "repo_state")
                detail = {k: run.get(k) for k in keep if k in run}
                detail["live"] = live
                return json.loads(self.redact(json.dumps(detail, default=str)))
        raise UiError(f"no engineering run {run_id!r}", 404)

    def run_diff(self, run_id: str) -> dict:
        """The changes a run made (its integration branch against the snapshot it started from): read with git, never
        applied here. Redacted, and cut at 150,000 characters."""
        from app.engineering.repo import RepoError, Workspace

        for run, _live in self._all_runs():
            if run.get("id") != run_id:
                continue
            data = run.get("workspace") or {}
            if not data.get("repo") or not data.get("integration_branch"):
                raise UiError("this run has no workspace, so it has no changes to show", 404)
            try:
                ws = Workspace.from_dict(data)
                files = ws.changed_files(ws.integration_branch)
                text = ws.diff(ws.integration_branch, limit=150_000)
            except (RepoError, OSError, TypeError, subprocess.SubprocessError) as exc:
                raise UiError(f"the changes could not be read any more ({' '.join(str(exc).split())[:200]})", 410) from None
            return {"run": run_id, "files": [{"status": st, "path": path} for st, path in files][:500],
                    "diff": self.redact(text)}
        raise UiError(f"no engineering run {run_id!r}", 404)

    def run_report(self, run_id: str) -> dict:
        if self.engineering is None:
            raise UiError("the engineering team is switched off", 503)
        try:
            report = self.engineering.report(run_id)
        except Exception as exc:  # noqa: BLE001 - EngineeringError and file errors alike
            raise UiError(str(exc), 404) from None
        return {"run": report.get("run"), "status": report.get("status"), "report": self.redact(report.get("report", ""))}

    def run_start(self, payload: dict) -> dict:
        """Ask the engineering team for work from Mission Control: it inspects the repository and plans in its own
        workspace (the user's files are not touched), then waits for the go-ahead - never started unasked."""
        svc = self.engineering
        if svc is None:
            raise UiError("the engineering team is switched off", 503)
        request = " ".join(str((payload or {}).get("request") or "").split())[:2000]
        if len(request) < 4:
            raise UiError("say what the engineering team should do", 422)
        mode = str(payload.get("mode") or "")
        if mode not in ("", "change", "plan", "explain", "review", "test"):
            raise UiError("mode must be change, plan, explain, review or test", 422)
        from app.engineering.service import EngineeringError

        try:
            out = self.run(svc.start(request, str(payload.get("project") or "")[:120], str(payload.get("path") or "")[:500],
                                     mode, auto_run=False), timeout=60)
        except EngineeringError as exc:
            raise UiError(str(exc), 409) from None
        self.hub.publish("request.received", {"via": "mission-control", "kind": "engineering", "chars": len(request)})
        return json.loads(self.redact(json.dumps(out, default=str)))

    def run_action(self, run_id: str, action: str) -> dict:
        """approve / cancel run here; apply / push / pull_request ask through the PermissionGate (Approvals)."""
        svc = self.engineering
        if svc is None:
            raise UiError("the engineering team is switched off", 503)
        if action not in ("approve", "cancel", "apply", "push", "pull_request"):
            raise UiError(f"unknown action {action!r}", 422)
        from app.engineering.service import EngineeringError

        coro = {"approve": lambda: svc.approve(run_id), "cancel": lambda: svc.cancel(run_id),
                "apply": lambda: svc.apply(run_id), "push": lambda: svc.push(run_id),
                "pull_request": lambda: svc.pull_request(run_id)}[action]()
        try:
            out = self.run(coro, timeout=float(self.settings.hermes.permission_timeout) + 120)
        except EngineeringError as exc:
            raise UiError(str(exc), 409) from None
        return json.loads(self.redact(json.dumps(out, default=str)))

    def foundry_overview(self) -> dict:
        foundry = getattr(self.engineering, "foundry", None)
        if foundry is None:
            return {"available": False, "reason": "the engineering team is switched off", "workflows": [], "agents": [], "skills": []}
        return json.loads(self.redact(json.dumps(foundry.overview(), default=str)))

    def foundry_picture(self, workflow: str, agent: str) -> bytes:
        foundry = getattr(self.engineering, "foundry", None)
        if foundry is None:
            raise UiError("The team is not available", 404)
        from app.foundry.engine import FoundryError

        try:
            return foundry.live_picture(workflow, agent)
        except FoundryError as exc:
            raise UiError(str(exc), exc.status) from None

    def foundry_file(self, workflow: str, path: str) -> tuple[bytes, str, str]:
        foundry = getattr(self.engineering, "foundry", None)
        if foundry is None:
            raise UiError("The team is not available", 404)
        from app.foundry.engine import FoundryError

        try:
            return foundry.engine.artifact_file(workflow, path)
        except FoundryError as exc:
            raise UiError(str(exc), exc.status) from None

    def foundry_command(self, command: str, payload: dict) -> dict:
        """What you do in the War Room. Coming through your signed-in session is what makes it yours: agents have no way in here."""
        foundry = getattr(self.engineering, "foundry", None)
        if foundry is None:
            raise UiError("the engineering team is switched off", 503)
        from app.foundry.engine import FoundryError

        try:
            out = self.run(foundry.dispatch(command, payload, confirmed=True), timeout=600.0)
        except FoundryError as exc:
            raise UiError(str(exc), exc.status) from None
        return json.loads(self.redact(json.dumps(out, default=str)))

    def agents(self) -> dict:
        """The V6 roles (configured, enforced) and what each is really doing now."""
        svc = self.engineering
        if svc is None:
            return {"available": False, "reason": "the engineering team is switched off", "agents": []}
        working: dict[str, list[dict]] = {}
        blocked: dict[str, list[dict]] = {}
        for run, live in self._all_runs():
            if not live:
                continue
            busy = set()
            # every live agent session counts - planning and review turns too, which have no task in the plan
            latest = (run.get("events") or [{}])[-1]
            for r in run.get("running") or []:
                busy.add(r.get("task"))
                working.setdefault(r.get("role", ""), []).append(
                    {"run": run.get("id"), "task": r.get("task"), "title": r.get("title") or r.get("task"),
                     "status": "running", "failure": None, "since": r.get("since"), "model": r.get("model"),
                     "run_request": self.redact(str(run.get("request") or ""))[:120],
                     "latest": {"text": self.redact(str(latest.get("text") or ""))[:200], "at": latest.get("time")}
                     if latest.get("text") else None})
            for task in run.get("tasks") or []:
                if task.get("id") not in busy and task.get("status") in ("blocked", "failed"):
                    blocked.setdefault(task.get("role", ""), []).append(
                        {"run": run.get("id"), "task": task.get("id"), "title": task.get("title"),
                         "status": task.get("status"), "failure": task.get("failure") or None})
        out = []
        for role in svc.roles.roles.values():
            now = working.get(role.name, [])
            state = "disabled" if not role.enabled else "working" if now else "blocked" if blocked.get(role.name) else "idle"
            out.append({"id": role.name, "name": role.title, "description": role.responsibilities,
                        "capabilities": sorted(role.capabilities), "tools": sorted(role.tools),
                        "model": role.model or "Hermes main model", "state": state,
                        "current": now, "blocked": blocked.get(role.name, [])})
        return {"available": True, "agents": out}

    def _watch_engineering(self) -> None:
        if self.engineering is None:
            return
        live = [self._live_run(r) for r in self.engineering.runs.values()]
        self.state.set_background(live)
        for run in live:
            key = json.dumps([run.get("status"), [(t.get("id"), t.get("status")) for t in run.get("tasks") or []],
                              [r.get("task") for r in run.get("running") or []]], default=str)
            if self._runs_seen.get(run["id"]) != key:
                self._runs_seen[run["id"]] = key
                self.hub.publish("engineering.run", self._run_summary(run, True))

    # ---- tasks & projects (XENIO's personal store) ------------------------------------------------------------------

    def _tasks(self):
        from app.personal.tasks import TaskList

        return TaskList()

    def tasks(self, status: str = "all") -> dict:
        from app.integrations.base import IntegrationError

        tl = self._tasks()
        try:
            items = [t.to_dict() for t in tl.list(status=status or "all", limit=200)]
        except IntegrationError as exc:
            raise UiError(str(exc), 422) from None
        return {"tasks": items, "counts": tl.counts()}

    def task_create(self, payload: dict) -> dict:
        title = str(payload.get("title") or "").strip()
        if not title:
            raise UiError("a task needs a title", 422)
        priority = str(payload.get("priority") or "normal")
        if priority not in ("low", "normal", "high"):
            raise UiError("priority must be low, normal or high", 422)
        due = str(payload.get("due") or "").strip() or None
        if due and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", due):
            raise UiError("the due date must look like 2026-10-31", 422)
        from app.integrations.base import IntegrationError

        try:
            task = self._tasks().add(title[:200], str(payload.get("description") or "")[:2000], priority, due,
                                     str(payload.get("project") or "").strip() or None)
        except IntegrationError as exc:
            raise UiError(str(exc), 422) from None
        self.hub.publish("task.changed", {"id": task.id, "change": "created"})
        return task.to_dict()

    def task_update(self, task_id: int, payload: dict) -> dict:
        from app.integrations.base import IntegrationError

        tl = self._tasks()
        action = str(payload.get("action") or "")
        if action not in ("complete", "reopen"):
            raise UiError("action must be complete or reopen", 422)
        try:
            task = tl.complete(task_id) if action == "complete" else tl.update(task_id, status="pending")
        except IntegrationError as exc:
            raise UiError(str(exc), 404) from None
        self.hub.publish("task.changed", {"id": task_id, "change": action})
        return task.to_dict()

    def task_delete(self, task_id: int) -> dict:
        from app.integrations.base import IntegrationError

        try:
            task = self._tasks().delete(task_id)
        except IntegrationError as exc:
            raise UiError(str(exc), 404) from None
        self.hub.publish("task.changed", {"id": task_id, "change": "deleted"})
        return task.to_dict()

    def projects(self) -> dict:
        from app.personal.projects import Projects

        p = Projects()
        current = p.current()
        return {"projects": p.list(include_done=True), "current": current.get("name") if current else None,
                "workspace": self.workspace_projects(), "workspace_path": str(self._workspace() or "") or None}

    def _workspace(self) -> Path | None:
        ws = getattr(getattr(self.orchestrator, "paths", None), "workspace", None)
        return Path(ws) if ws else None

    def workspace_projects(self) -> list[dict]:
        """What XENIO built in its own workspace (a folder per project), newest first, with the engineering team's runs
        on each. Only names, kinds and dates are read - never file contents."""
        from app.context import _fixes, _next_step

        ws = self._workspace()
        if ws is None or not ws.is_dir():
            return []
        runs: dict[str, list[dict]] = {}
        for run, _live in self._all_runs():
            source = str(run.get("source") or "")
            if source:
                runs.setdefault(os.path.normcase(os.path.realpath(source)), []).append(run)
        out = []
        for folder in sorted((d for d in ws.iterdir() if d.is_dir() and not d.name.startswith(".")
                              and d.name != "engineering"), key=lambda d: d.stat().st_mtime, reverse=True)[:40]:
            names = {c.name for c in folder.iterdir()} if folder.is_dir() else set()
            kind = ("Node.js" if "package.json" in names else "Python" if names & {"pyproject.toml", "requirements.txt",
                    "setup.py", "main.py", "app.py"} else "Web page" if "index.html" in names else "Folder")
            mine = runs.get(os.path.normcase(os.path.realpath(folder)), [])
            last = max(mine, key=lambda r: str(r.get("updated") or r.get("created") or ""), default=None)
            out.append({"name": folder.name, "path": str(folder), "kind": kind, "git": ".git" in names,
                        "files": len([n for n in names if not n.startswith(".")]),
                        "updated": datetime.fromtimestamp(folder.stat().st_mtime).isoformat(timespec="seconds"),
                        "runs": len(mine), "last_run": {"id": last.get("id"), "status": last.get("status"),
                                                       "request": self.redact(str(last.get("request") or ""))[:160],
                                                       "verified": bool(last.get("verified")), "next": _next_step(last),
                                                       "left_to_fix": len(_fixes(last))}
                        if last else None})
        return out

    # ---- schedules (Hermes' cron jobs) -------------------------------------------------------------------------------

    def _reminders(self):
        from app.reminders import Reminders

        return Reminders(self.hermes_home, self.settings.hermes.command[0])

    def create_reminder(self, text: str, when: str) -> dict:
        from app.integrations.base import IntegrationError
        from app.reminders import parse_when

        text, when = str(text or "").strip(), str(when or "").strip()
        if not text or not when:
            raise UiError("say what to remind you of and when (for example: at 5 pm, in 20 minutes, tomorrow at 9)", 422)
        try:
            parsed = parse_when(when)
            if parsed is None:
                raise UiError(f"XENIO did not understand the time {when!r}: try 'at 5 pm', 'in 20 minutes', "
                              "'tomorrow at 9' or 'every day at 8 am'", 422)
            made = self._reminders().create(text, parsed)
        except IntegrationError as exc:
            raise UiError(str(exc), 422) from None
        self.hub.publish("schedule.changed", {"reminder": made["id"]})
        return made

    def remove_reminder(self, reminder_id: str) -> dict:
        from app.integrations.base import IntegrationError

        try:
            gone = self._reminders().remove(reminder_id)
        except IntegrationError as exc:
            raise UiError(str(exc), 404) from None
        self.hub.publish("schedule.changed", {"removed": gone.get("id")})
        return gone

    # ---- the floating orb (app/overlay.py, native/orb) ---------------------------------------------------------------

    def overlay_info(self) -> dict:
        info = self.overlay.info() if self.overlay is not None else {"supported": sys.platform == "darwin",
                                                                       "running": False, "problem": "not started"}
        info["timings"] = {k: {"last": v[-1], "median": sorted(v)[len(v) // 2], "n": len(v)} for k, v in self.timings.items() if v}
        return info

    def overlay_status(self, payload: dict) -> dict:
        """What the helper could set up (shortcut, Accessibility, screens, location), as the orb page relays it."""
        allowed = {"shortcut", "shortcut_status", "accessibility", "screens", "location"}
        status = {k: v for k, v in (payload or {}).items() if k in allowed and isinstance(v, (str, bool, int))}
        if self.overlay is not None:
            self.overlay.status.update(status)
        self.hub.publish("overlay.changed", self.overlay_info())
        return {"ok": True}

    def overlay_summon(self, payload: dict) -> dict:
        """Open the floating orb's quick chat (mode "chat") or start listening there ("voice"), or ask how (no mode):
        Mission Control's "Quick chat" button. Only while XENIO's own orb runs."""
        mode = (payload or {}).get("mode")
        if mode not in (None, "chat", "voice"):
            raise UiError("mode must be chat or voice", 422)
        if self.overlay is None or not self.overlay.running:
            raise UiError("the floating orb is not running (Settings > Floating orb)", 409)
        command = {"type": "summon"} | ({"mode": mode} if mode else {})
        if not self.overlay.send(command):
            raise UiError("the floating orb did not take it", 503)
        return {"ok": True}

    def overlay_metric(self, payload: dict) -> dict:
        """A latency the orb measured (e.g. microphone listening -> orb visible), kept for Diagnostics."""
        name, ms = str(payload.get("name") or ""), payload.get("ms")
        if name not in ("listening_to_orb_ms", "summon_to_listening_ms", "summon_to_orb_ms") or not isinstance(ms, (int, float)):
            raise UiError("unknown metric", 422)
        if 0 <= ms < 60_000:
            self.timings[name] = (self.timings.get(name, []) + [int(ms)])[-50:]
            event(log, "Orb timing", metric=name, ms=int(ms))
        return {"ok": True}

    def location(self) -> dict:
        from app.location import load

        data = load(self.settings.data_dir)
        return {"location": data}

    def save_location(self, payload: dict) -> dict:
        from app.integrations.base import IntegrationError
        from app.location import save

        try:
            data = save(payload.get("label") or "", payload.get("lat"), payload.get("lon"),
                        source=str(payload.get("source") or "settings"), accuracy_m=payload.get("accuracy_m"),
                        base=self.settings.data_dir)
        except IntegrationError as exc:
            raise UiError(str(exc), 422) from None
        self.hub.publish("location.changed", {"location": data})
        return {"location": data}

    def schedules(self) -> dict:
        from app.proactive import ProactiveEngine, _public, parse_run_output
        from app.reminders import is_reminder

        engine = self.proactive or ProactiveEngine(self.hermes_home, self.notifications)
        reminders = [{**r, "text": self.redact(r["text"])} for r in self._reminders().list(include_done=True)]
        reminders.sort(key=lambda r: (r["done"], str(r.get("next_run") or r.get("last_run") or "")))
        if not (engine.cron_dir / "jobs.json").exists():
            return {"available": True, "jobs": [], "reminders": [], "note": "no reminders or scheduled checks yet"}
        jobs = []
        for job in engine.jobs():
            if is_reminder(job):
                continue
            item = _public(job)
            runs = []
            folder = engine.cron_dir / "output" / str(job.get("id", ""))
            for path in sorted(folder.glob("*.md"), reverse=True)[:10] if folder.is_dir() else []:
                try:
                    kind, message = parse_run_output(path.read_text(encoding="utf-8", errors="replace"))
                except OSError:
                    continue
                runs.append({"at": path.stem, "result": kind, "message": self.redact(message)[:400]})
            item["runs"] = runs
            jobs.append(item)
        return {"available": True, "jobs": jobs, "reminders": reminders[:60],
                "ticking": bool(self.proactive) or engine.gateway_serving(), "timezone": time.strftime("%Z")}

    # ---- memory (Hermes' own files: read, and changed only by the user's explicit action) -----------------------------

    def _memory_files(self):
        from app.memory.files import MemoryFiles

        return MemoryFiles(self.hermes_home)

    @staticmethod
    def _entry_id(store: str, text: str) -> str:
        import hashlib

        return hashlib.sha256(f"{store}\0{text}".encode()).hexdigest()[:16]

    def memory_entries(self, query: str = "") -> dict:
        """Saved memory, apart from everything that is not memory (the page says what each kind is)."""
        from app.memory.files import STORES, MemoryEditError

        files = self._memory_files()
        words = [w for w in (query or "").lower().split() if w]
        entries = []
        try:
            for store in STORES:
                for text in files.entries(store):
                    if all(w in text.lower() for w in words):
                        entries.append({"id": self._entry_id(store, text), "store": store, "text": self.redact(text)})
        except MemoryEditError as exc:
            return {"available": False, "reason": str(exc), "entries": []}
        return {"available": True, "editable": True, "entries": entries, "usage": files.usage(),
                "folder": str(files.folder), "learned": self._learned_list(words)}

    def _learned_list(self, words: list[str]) -> dict | None:
        learned = getattr(self.orchestrator, "memory", None)
        if learned is None:
            return None
        try:
            out = learned.summary()
        except Exception:  # noqa: BLE001 - the rest of the page still shows
            log.exception("The learned memory could not be read")
            return None
        out["facts"] = [{**f, "text": self.redact(f["text"])} for f in out["facts"] if all(w in f["text"].lower() for w in words)]
        return out

    def _learned_change(self, action: str, payload: dict) -> dict:
        """The user's hands on what XENIO learned from their chats: keep, correct, forget, forget everything, switch off, learn now."""
        from app.integrations import nabh as nabh_module

        learned = getattr(self.orchestrator, "memory", None)
        if learned is None:
            raise UiError("learning from chats is not running", 409)
        fact = payload.get("id")
        if action == "learned_add":
            out = {"fact": learned.add(str(payload.get("text") or ""), str(payload.get("kind") or "other"), kept=True)}
        elif action == "learned_keep":
            out = {"fact": learned.keep(fact, payload.get("kept") is not False)}
        elif action == "learned_correct":
            out = {"fact": learned.correct(fact, str(payload.get("text") or ""))}
        elif action == "learned_forget":
            learned.forget(fact)
            out = {}
        elif action == "learned_forget_all":
            learned.forget_everything()
            out = {}
        elif action == "learned_switch":
            learned.set_enabled(payload.get("on") is True)
            out = {"enabled": learned.enabled()}
        else:  # learned_now
            out = learned.learn(nabh_module.client(), force=True)
        out.pop("text", None)
        return out

    def memory_change(self, payload: dict) -> dict:
        """add (store, text) / correct (id, text) / delete (id): the user's own changes, under Hermes' lock and XENIO's
        memory policy (no secrets, short facts, within Hermes' size limit)."""
        from app.memory.files import STORES, MemoryEditError

        action = str((payload or {}).get("action") or "")
        files = self._memory_files()
        try:
            if action.startswith("learned_"):
                if action not in ("learned_add", "learned_keep", "learned_correct", "learned_forget", "learned_forget_all", "learned_switch", "learned_now"):
                    raise UiError("unknown memory action", 422)
                out = self._learned_change(action, payload)
                self.hub.publish("memory.changed", {"store": "learned", "action": action})  # never the text
                return {"ok": True, **out}
            if action == "add":
                store = str(payload.get("store") or "")
                if store not in STORES:
                    raise UiError("store must be 'user' (about you) or 'memory' (XENIO's notes)", 422)
                result = files.add(store, str(payload.get("text") or ""))
            elif action in ("correct", "delete"):
                wanted = str(payload.get("id") or "")
                found = next(((st, t) for st in STORES for t in files.entries(st) if self._entry_id(st, t) == wanted), None)
                if found is None:
                    raise UiError("that entry is not in memory any more (Hermes may have changed it): reload", 409)
                store, old = found
                result = (files.replace(store, old, str(payload.get("text") or "")) if action == "correct"
                          else files.remove(store, old))
            else:
                raise UiError("action must be add, correct or delete", 422)
        except MemoryEditError as exc:
            raise UiError(str(exc), exc.status) from None
        self.hub.publish("memory.changed", {"store": result["store"], "action": result["action"]})  # never the text
        return {"ok": True, **{k: v for k, v in result.items() if k != "text"}}

    # ---- the profile vault (V4 phase 2): the user's own details, in the user's own hands ----------------------------------

    def _vault(self):
        from app.personal.vault import ProfileVault

        return ProfileVault()

    def _last_form(self) -> dict | None:
        """The last form XENIO worked on: names and statuses only (the form on screen shows the values)."""
        from app.autofill.engine import STATE_FILE
        from app.integrations.base import data_dir

        try:
            state = json.loads((data_dir() / STATE_FILE).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return state if isinstance(state, dict) else None

    def profile(self) -> dict:
        from app.autofill.matching import FIELDS, LABELS
        from app.personal.vault import CATEGORIES, VaultError

        vault = self._vault()
        out = {"categories": CATEGORIES, "last_form": self._last_form(),
               "suggestions": [{"field": name, "label": LABELS[name], "category": spec[0]} for name, spec in FIELDS.items()]}
        try:
            entries = vault.entries(with_values=True)
        except VaultError as exc:
            return {**out, "available": False, "reason": str(exc), "entries": []}
        return {**out, "available": True, "protected_by": "the macOS Keychain and AES-256 on this Mac", "entries": entries}

    def profile_change(self, payload: dict) -> dict:
        """add / update / delete / reveal: the user's own changes. No event or log ever carries a detail's name or value."""
        from app.personal.vault import SecretRefused, VaultError, VaultUnavailable

        payload = payload or {}
        action = str(payload.get("action") or "")
        vault = self._vault()
        wanted = str(payload.get("id") or "")
        try:
            if action == "add":
                made = vault.add(str(payload.get("category") or ""), str(payload.get("label") or ""), str(payload.get("value") or ""),
                                 field=str(payload.get("field") or ""), source="mission_control",
                                 sensitive=payload["sensitive"] if isinstance(payload.get("sensitive"), bool) else None)
                result = {"ok": True, "entry": made}
            elif action == "update":
                changes = {k: payload[k] for k in ("label", "value", "category", "field") if isinstance(payload.get(k), str)}
                if isinstance(payload.get("sensitive"), bool):
                    changes["sensitive"] = payload["sensitive"]
                result = {"ok": True, "entry": vault.update(wanted, **changes)}
            elif action == "delete":
                removed = vault.delete(wanted)
                if vault.get(wanted) is not None:  # checked, not assumed: autofill reads the same store
                    raise UiError("the detail could not be removed", 500)
                result = {"ok": True, "deleted": removed}
            elif action == "reveal":
                entry = vault.get(wanted)
                if entry is None:
                    raise UiError("that detail is not in the profile any more: reload", 409)
                self.hub.publish("profile.changed", {"action": "reveal"})
                return {"ok": True, "value": entry["value"]}
            else:
                raise UiError("action must be add, update, delete or reveal", 422)
        except SecretRefused as exc:
            raise UiError(str(exc), 422) from None
        except VaultUnavailable as exc:
            raise UiError(str(exc), 503) from None
        except VaultError as exc:
            raise UiError(str(exc), 422) from None
        self.hub.publish("profile.changed", {"action": action})
        return result

    # ---- pictures (V4 phase 4): jobs, one per picture, and their state as it really is -------------------------------------

    @property
    def images(self):
        if self._images is None:
            from app.images.studio import ImageStudio

            self._images = ImageStudio(self.settings.data_dir / "images", notify=lambda job: self.hub.publish("image.job", job))
            fast = getattr(self.orchestrator, "fast", None)
            if fast is not None:
                fast._images = self._images
        return self._images

    def web_images(self, query: str) -> dict:
        """Pictures from Wikimedia Commons for an answer's ``images`` block (app.ui.webimages)."""
        from app.ui.webimages import WebImageError, WebImages

        if getattr(self, "_web_images", None) is None:
            self._web_images = WebImages()
        try:
            return {"query": query, "images": self._web_images.search(query)}
        except WebImageError as exc:
            raise UiError(str(exc), exc.status) from None

    def web_image(self, pid: str) -> tuple[bytes, str]:
        from app.ui.webimages import WebImageError

        if getattr(self, "_web_images", None) is None:
            raise UiError("that picture was not found by a search here", 404)
        try:
            return self._web_images.picture(pid)
        except WebImageError as exc:
            raise UiError(str(exc), exc.status) from None

    def image_list(self) -> dict:
        return {"images": self.images.list(40)}

    def image(self, job_id: str) -> dict:
        from app.images.studio import StudioError

        try:
            job = self.images.get(job_id)
        except StudioError as exc:
            raise UiError(str(exc), exc.status) from None
        if job is None:
            raise UiError("that picture is not there any more", 404)
        return self.images.public(job)

    def image_file(self, job_id: str) -> tuple[bytes, str]:
        from app.images.studio import StudioError

        try:
            found = self.images.file(job_id)
        except StudioError as exc:
            raise UiError(str(exc), exc.status) from None
        if found is None:
            raise UiError("there is no finished picture there", 404)
        return found

    def image_make(self, payload: dict) -> dict:
        from app.images.studio import StudioError

        try:
            return self.images.submit(str((payload or {}).get("prompt") or ""), str((payload or {}).get("size") or ""))
        except StudioError as exc:
            raise UiError(str(exc), exc.status) from None

    def image_change(self, job_id: str, payload: dict) -> dict:
        """What the buttons on a picture do. Each new picture is a new job, and the original stays as it was."""
        from app.images.studio import StudioError

        payload, studio = payload or {}, self.images
        action = str(payload.get("action") or "")
        try:
            if action == "cancel":
                return studio.cancel(job_id)
            if action == "retry":
                return studio.retry(job_id)
            if action == "regenerate":
                return studio.regenerate(job_id)
            if action == "variation":
                count = payload.get("count") if isinstance(payload.get("count"), int) else 1
                return {"jobs": studio.variation(job_id, count)}
            if action == "refine":
                return studio.refine(job_id, str(payload.get("change") or ""))
            if action == "save":
                return studio.save(job_id)
        except StudioError as exc:
            raise UiError(str(exc), exc.status) from None
        raise UiError("unknown action", 422)

    def _follow_images(self, status: str, result: str) -> None:
        """A job started by a tool runs inside Hermes: its state is read from its file until it ends. Only while one is running."""
        ids = _IMAGE_CARD.findall(result or "")
        if status != "completed" or not ids:
            return
        try:
            asyncio.ensure_future(self._watch_images(ids))
        except RuntimeError:  # no loop running (tests that drive the callback directly)
            pass

    async def _watch_images(self, ids: list[str]) -> None:
        from app.images.studio import ACTIVE

        seen: dict[str, str] = {}
        waiting = set(ids)
        for _ in range(int(480 / IMAGE_POLL_SECONDS)):
            for job_id in list(waiting):
                job = self.images.get(job_id)
                if job is None:
                    waiting.discard(job_id)
                    continue
                if seen.get(job_id) != job["state"]:
                    seen[job_id] = job["state"]
                    self.hub.publish("image.job", self.images.public(job))
                if job["state"] not in ACTIVE:
                    waiting.discard(job_id)
            if not waiting:
                return
            await asyncio.sleep(IMAGE_POLL_SECONDS)

    # ---- learning (V4 phase 3): the tutor's records, in the learner's own hands --------------------------------------------

    def _teacher(self):
        from app.tools import teacher

        return teacher.teacher()

    def learning(self) -> dict:
        from app.teacher import sandbox

        return {**self._teacher().overview(), "can_run": sandbox.available()}

    def learning_topic(self, topic_id: int) -> dict:
        found = self._teacher().topic_details(topic_id)
        if found is None:
            raise UiError("that subject is not there any more", 404)
        return found

    def _dsa(self):
        from app.teacher.dsa import coach

        dsa = coach()
        dsa.next_interview = self._next_interview
        return dsa

    def _next_interview(self) -> dict | None:
        """The interview of the next two weeks for which you write code (app/mail/prep.py): the coach gets you ready for it."""
        x = next((x for x in self.post.office.state().get("preps") or [] if not x["over"] and x["days"] <= 14 and x.get("dsa")), None)
        return {"who": x["who"], "role": x["role"], "when": x["when"], "stages": x["dsa"]} if x else None

    def dsa_status(self) -> dict:
        return self._dsa().status()

    def dsa_report(self, period: str) -> dict:
        return self._dsa().report(period)

    def dsa_day(self, day: str) -> dict:
        return self._dsa().day(day)

    def dsa_pace(self) -> dict:
        from app.teacher.pace import pace

        return pace(self._dsa())

    def dsa_problems(self) -> dict:
        return {"problems": self._dsa().problems()}

    def dsa_profile(self) -> dict:
        return self._dsa().profile()

    def dsa_problem(self, problem_id: int) -> dict:
        from app.teacher.engine import TeachError

        try:
            return self._dsa().problem(problem_id)
        except TeachError as exc:
            raise UiError(str(exc), 404) from None

    def lesson(self, lesson_id: int) -> dict:
        found = self._teacher().lesson(lesson_id)
        if found is None:
            raise UiError("that lesson is not there any more", 404)
        return found

    def learning_change(self, payload: dict) -> dict:
        """What the Learn page does. Answers given there are real answers, and count like any other. No event carries a question or answer."""
        from app.teacher.engine import TeachError

        payload = payload or {}
        t, action = self._teacher(), str(payload.get("action") or "")
        get = payload.get
        try:
            if action == "start":
                out = t.start(str(get("topic") or ""), str(get("goal") or ""), str(get("level") or ""), str(get("mode") or ""))
            elif action == "compose":
                out = t.compose(str(get("topic") or ""), str(get("concept") or ""), str(get("mode") or ""), get("fresh") is True)
            elif action == "answer":
                out = t.answer(get("id"), str(get("answer") or ""), source="learn page")
            elif action == "quiz_answer":  # a quiz card in the chat, checked by the learner: a real answer, recorded like any other
                ints = lambda v: [int(i) for i in v if isinstance(i, int) and not isinstance(i, bool)] if isinstance(v, list) else []  # noqa: E731
                options = get("options") if isinstance(get("options"), list) else []
                out = t.record_quiz(str(get("topic") or ""), str(get("concept") or ""), str(get("question") or ""), [str(o) for o in options],
                                    ints(get("right")), ints(get("picked")), get("hinted") is True, str(get("wrong_idea") or ""))
            elif action.startswith("dsa_"):  # the DSA coach (app/teacher/dsa.py): the learner's own code, in the sandbox
                from app.teacher import sandbox

                dsa = self._dsa()
                try:
                    if action == "dsa_today":
                        out = {"problem": dsa.today()}
                    elif action == "dsa_more":
                        out = {"problem": dsa.another(str(get("level") or "") or None, str(get("source") or "") or None)}
                    elif action == "dsa_practice":
                        number = get("number")
                        if not isinstance(number, int) or isinstance(number, bool):
                            raise UiError("which classic problem? its number is missing", 422)
                        out = {"problem": dsa.practice(number, str(get("title") or ""))}
                    elif action == "dsa_submit":
                        out = dsa.submit(get("id"), str(get("language") or ""), str(get("code") or ""), get("typed"), get("pasted"), get("seconds"),
                                         str(get("mode") or ""), get("away"))
                    elif action == "dsa_import":
                        out = dsa.import_sheet(str(get("sheet") or ""), str(get("text") or "")[:300_000])
                    elif action == "dsa_sheet_item":
                        out = {"problem": dsa.practice_item(get("id"))}
                    elif action == "dsa_sheet_next":
                        out = {"problem": dsa.next_from_sheet(str(get("sheet") or ""))}
                    elif action == "dsa_sheet_forget":
                        dsa.forget_sheet(str(get("sheet") or ""))
                        out = {}
                    elif action == "dsa_explain":
                        out = dsa.explain(get("id"), str(get("text") or ""))
                    elif action == "dsa_save":
                        dsa.save_code(get("id"), str(get("language") or ""), str(get("code") or ""), get("typed"), get("pasted"), get("seconds"))
                        return {"ok": True}  # no event: a draft changes no record
                    elif action == "dsa_test":
                        out = {"test": dsa.weekly_test()}
                    elif action == "dsa_test_start":
                        out = {"test": dsa.start_test(get("id"))}
                    elif action == "dsa_avatar":
                        picture = get("avatar")
                        out = dsa.set_avatar(picture if isinstance(picture, str) else "")
                    elif action == "dsa_run":  # LeetCode's Run: the method on the testcases, beside the reference's answers
                        cases = get("cases")
                        return {"result": dsa.run_cases(get("id"), str(get("language") or ""), str(get("code") or "")[:60_000], cases if isinstance(cases, list) else [])}
                    elif action == "dsa_upgrade":
                        out = {"problem": dsa.upgrade(get("id"))}
                    elif action == "dsa_interview":  # interview mode on the record: start (the clock), away (the window was left), end
                        out = {"problem": dsa.interview(get("id"), str(get("op") or ""), str(get("reason") or ""))}
                    elif action == "dsa_resolves":  # solved problems due to be written again from memory (no event: reading changes nothing)
                        return dsa.resolves()
                    elif action == "dsa_resolve_start":  # a blank editor; the old solution kept aside
                        out = {"problem": dsa.start_resolve(get("id"))}
                    elif action == "dsa_resolve_end":  # given up: the old solution back, and the problem back tomorrow
                        out = dsa.end_resolve(get("id"))
                    elif action == "dsa_journal":  # the mistake journal
                        return dsa.journal()
                    elif action == "dsa_interviewer":  # the talking mock interviewer inside a strict round (never the solution)
                        return dsa.interviewer(get("id"), str(get("op") or ""), str(get("text") or "")[:2000], str(get("code") or "")[:20000],
                                               str(get("verdict") or ""))
                    elif action == "dsa_speed":  # 2026-12-12: the speed drill (pattern + Big-O in 60 s), only on what has been studied
                        op, sp = str(get("op") or "history"), dsa.speed
                        if op == "start":
                            return sp.start()
                        if op == "answer":
                            return sp.answer(get("id"), int(get("index") or 0), str(get("pattern") or "")[:200], str(get("time") or "")[:40],
                                             float(get("seconds") or 0), str(get("said") or "")[:600])
                        if op == "finish":
                            return sp.finish(get("id"))
                        if op == "view":
                            return sp.view(get("id"))
                        return sp.history()
                    elif action == "dsa_contests":  # the rating, the contest under way, the ones before
                        return dsa.contests()
                    elif action == "dsa_contest_start":  # 3 problems, 90 minutes, strict rules (a missing level is written first)
                        return dsa.contest_start()
                    elif action == "dsa_contest_end":  # ended, or terminated by leaving (the strict rules' reasons)
                        return dsa.contest_end(str(get("reason") or "ended"))
                    elif action == "dsa_plan":  # this week's weak-spot plan (made weekly, or again on request; no model)
                        return dsa.plan(renew=get("renew") is True)
                    elif action == "dsa_drill":  # problems already here aimed at one bug type (no model)
                        return dsa.drill(str(get("kind") or ""))
                    elif action == "dsa_trace":  # the step-through visualizer: the learner's Python traced in the sandbox
                        case = get("case")
                        return {"trace": dsa.step_through(get("id"), str(get("language") or ""), str(get("code") or "")[:60_000], case if isinstance(case, list) else None)}
                    elif action == "dsa_format":  # a real formatter on this Mac (no model): the page puts the code back in the editor
                        from app.teacher.dsa import format_code

                        return {"code": format_code(str(get("language") or ""), str(get("code") or "")[:60_000])}
                    elif action == "dsa_complexity":  # the learner's code's time and space complexity, beside the expected one
                        out = dsa.analyze(get("id"), str(get("code") or "")[:60_000], str(get("language") or ""), auto=bool(get("auto")))
                    elif action == "dsa_path":  # Teach & Solve: the roadmap pattern by pattern; today's lesson starts being written
                        dsa.warm_today()
                        return {"path": dsa.path()}
                    elif action == "dsa_learn":  # the step-by-step lesson on one pattern (written once, then kept)
                        out = {"lesson": dsa.learn(str(get("stage") or ""), str(get("idea") or ""))}
                    elif action == "dsa_lesson_answer":  # one step's quick question answered: right opens the next step
                        out = dsa.answer_step(str(get("stage") or ""), str(get("idea") or ""), get("index"), get("answer"))
                    elif action == "dsa_lesson_reveal":
                        out = dsa.reveal_step(str(get("stage") or ""), str(get("idea") or ""), get("index"), str(get("language") or ""))
                    elif action == "dsa_lesson_again":  # one step explained again, simpler
                        out = dsa.explain_again(str(get("stage") or ""), str(get("idea") or ""), get("index"), str(get("question") or ""))
                    elif action == "dsa_lesson_ask":  # a question about a step, or about the words marked in it
                        out = dsa.lesson_ask(str(get("stage") or ""), str(get("idea") or ""), get("index"), str(get("text") or ""), str(get("quote") or ""),
                                             str(get("language") or ""))
                    elif action == "dsa_lesson_skip":  # "I already know this pattern"
                        out = dsa.skip_lesson(str(get("stage") or ""), str(get("idea") or ""))
                    elif action == "dsa_pattern_problem":  # the next problem on one pattern
                        out = {"problem": dsa.pattern_problem(str(get("stage") or ""), str(get("idea") or ""))}
                    elif action == "dsa_fix":  # XENIO fixes small mistakes and the page writes the code into the editor
                        out = dsa.fix(get("id"), str(get("code") or "")[:60_000], str(get("language") or ""))
                    elif action == "dsa_solution":  # the solution in the learner's language, checked against every test first
                        out = {"problem": dsa.solution_in(get("id"), str(get("language") or ""))}
                    elif action == "dsa_ask":
                        out = dsa.ask(get("id"), str(get("text") or ""), str(get("code") or "")[:60_000], str(get("language") or ""))
                    elif action == "dsa_recover_streak":  # spend this month's lifelines on the missed days that broke the streak
                        out = {"streak": dsa.recover_streak()}
                    elif action == "dsa_hint":
                        out = {"problem": dsa.hint(get("id"))}
                    elif action == "dsa_reveal":
                        out = {"problem": dsa.reveal(get("id"))}
                    elif action == "dsa_settings":
                        goal = get("goal")
                        out = {"settings": dsa.configure(language=get("language") if isinstance(get("language"), str) else None,
                                                         remind=get("remind") if isinstance(get("remind"), str) else None,
                                                         goal=int(goal) if isinstance(goal, int) and not isinstance(goal, bool) else None,
                                                         stage=get("stage") if isinstance(get("stage"), str) else None, start=get("start") is True,
                                                         mix=get("mix") if isinstance(get("mix"), str) else None,
                                                         handle=get("handle") if isinstance(get("handle"), str) else None)}
                    else:
                        raise UiError("unknown learning action", 422)
                except sandbox.CodeError as exc:
                    raise UiError(str(exc), 422) from None
            elif action == "ask":
                out = t.ask(get("id"))
            elif action == "hint":
                out = t.hint(get("id"))
            elif action == "reveal":
                out = t.reveal(get("id"))
            elif action == "run_code":  # the learner pressed Run: their code, in the sandbox
                from app.teacher import sandbox

                try:
                    out = {"result": sandbox.run(str(get("language") or ""), str(get("code") or ""), str(get("stdin") or ""))}
                except sandbox.CodeError as exc:
                    raise UiError(str(exc), 422) from None
                return {"ok": True, **out}  # no event: running code changes no record
            elif action == "check_code":
                from app.teacher import sandbox

                try:
                    out = t.exercise_check(int(get("lesson")), int(get("index")), str(get("language") or ""), str(get("code") or ""))
                except sandbox.CodeError as exc:
                    raise UiError(str(exc), 422) from None
            elif action == "add_material":
                from app.safety.policy import default_path_policy

                path = str(get("path") or "")
                if get("upload"):
                    info = self._uploads().get(str(get("upload")))
                    if info is None:
                        raise UiError("that file is not there any more: add it again", 409)
                    path = str(self._uploads().path(info))
                elif path:
                    check = default_path_policy().check(path, "read", None)
                    if check.blocked:
                        raise UiError(check.reason, 403)
                out = t.add_material(path, str(get("text") or ""), str(get("title") or ""), str(get("topic") or ""))
            elif action == "delete_material":
                from app.teacher import materials

                out = {"deleted": materials.delete(t.store, int(get("id")))}
            elif action == "correct_attempt":
                out = t.correct_attempt(int(get("id")), float(get("credit")))
            elif action == "delete_attempt":
                out = t.correct_attempt(int(get("id")), delete=True)
            elif action == "forget_topic":
                out = {"deleted": t.forget_topic(int(get("id")))}
            elif action == "prefer":
                t.store.set_pref("style", " ".join(str(get("style") or "").split())[:300])
                out = {"saved": True}
            else:
                raise UiError("unknown learning action", 422)
        except TeachError as exc:
            raise UiError(str(exc), 422) from None
        except (TypeError, ValueError):
            raise UiError("that request is missing something", 422) from None
        self.hub.publish("learning.changed", {"action": action})
        return {"ok": True, **out}

    # ---- context (V3: where the ongoing work stands, from XENIO's own records) -----------------------------------------

    def context_brief(self, query: str = "") -> dict:
        from app.context import ContextEngine

        svc = self.engineering
        runs_root = Path(getattr(svc, "runs_root", "")) if svc is not None else self.settings.hermes.workspace / "engineering"
        live = [self._live_run(r) for r in svc.runs.values()] if svc is not None else []
        brief = ContextEngine(runs_root, activity_log=self.settings.data_dir / "ui" / "activity.jsonl").brief(query, live)
        return json.loads(self.redact(json.dumps(brief, default=str)))

    # ---- activity and the tool-call audit ------------------------------------------------------------------------------

    def activity(self, limit: int = 200, offset: int = 0, kind: str = "all") -> dict:
        from app.ui.events import ACTIVITY_KINDS

        if kind != "all" and kind not in ACTIVITY_KINDS:
            raise UiError(f"unknown kind {kind!r}", 422)
        events = self.hub.activity(limit + 1, offset, kind)
        more = len(events) > limit
        events = events[:limit]
        oldest = str(events[-1].get("at") or "") if more and events else ""  # older notes belong to later pages
        if self.notifications is not None and offset == 0 and kind in ("all", "scheduled"):
            for note in self.notifications.recent(30):
                if (note.created or "")[:19] < oldest:
                    continue
                events.append({"v": 1, "seq": 0, "id": f"note-{note.id}", "type": "notification",
                               "at": (note.created or "")[:19], "data": {"title": note.title,
                                                                        "message": self.redact(note.message)[:400],
                                                                        "priority": note.priority, "source": note.source}})
        events = {e["id"]: e for e in events}.values()
        return {"events": sorted(events, key=lambda e: str(e.get("at") or ""), reverse=True)[:limit + 30],
                "more": more, "next_offset": offset + limit}

    def audit(self, limit: int = 200) -> dict:
        from app.ui.audit import tool_calls

        log_path = self.settings.data_dir / "logs" / "xenio-guard.log"
        return {"calls": tool_calls(log_path, self.redact, limit), "source": str(log_path)}

    # ---- integrations & system (the --health checks) -----------------------------------------------------------------

    def health(self, force: bool = False) -> dict:
        now = time.monotonic()
        if not force and self._health and now - self._health[0] < HEALTH_SECONDS:
            checks = self._health[1]
        else:
            checks = self._collect_checks()
            self._health = (now, checks)
            changed = {c["name"]: c["status"] for c in checks}
            for name, status in changed.items():
                if self._last_health.get(name) not in (None, status):
                    self.hub.publish("health.changed", {"name": name, "from": self._last_health[name], "to": status})
            self._last_health = changed
        return {"checks": checks, "checked_at": datetime.now().isoformat(timespec="seconds"),
                "assistant": self.state.snapshot(), "platform": sys.platform}

    def _collect_checks(self) -> list[dict]:
        from app import health as H

        s = self.settings
        hermes_ok = self.state.connection == "connected"
        info = getattr(self.orchestrator.hermes, "agent_info", {}) or {}
        checks = [H.Check("Hermes", "OK" if hermes_ok else "FAIL",
                          f"connected: {info.get('name', 'Hermes')} {info.get('version', '')}".strip() if hermes_ok
                          else f"not connected ({self.state.connection})")]
        for fn in (H._check_brain, H._check_config, H._check_guard, H._check_model, H._check_web, H._check_github, H._check_vision,
                   H._check_engineering, H._check_fast):
            try:
                checks.append(fn(s))
            except Exception as exc:  # noqa: BLE001 - one broken check must not hide the others
                checks.append(H.Check(fn.__name__.replace("_check_", "").title(), "FAIL", f"check failed: {exc}"))
        try:
            checks.extend(H._check_personal(s))
        except Exception as exc:  # noqa: BLE001
            checks.append(H.Check("Personal", "FAIL", f"check failed: {exc}"))
        try:
            checks.append(H._check_desktop())
        except Exception as exc:  # noqa: BLE001
            checks.append(H.Check("Desktop", "FAIL", f"check failed: {exc}"))
        here = s.voice.stt_engine == "local"
        checks.append(H.ears_here(s) if here and not host.MAC else H.Check("STT", "OK" if self.stt or here else "FAIL", "on this Mac, with Apple's speech recognition" if here else
                              "configured" if self.stt else "XENIO has no ears yet: run `xenio setup`"))
        checks.append(H.Check("TTS", "OK" if self.tts else "WARN", "configured" if self.tts else
                              "XENIO's voice is not downloaded yet: run `xenio setup` (replies are shown as text)"))
        orb = self.overlay_info()
        if orb.get("supported"):
            if orb.get("running"):
                checks.append(H.Check("Floating orb", "OK", "over your apps; excluded from screenshots"))
            else:
                checks.append(H.Check("Floating orb", "WARN", orb.get("problem") or "not running"))
            st = orb.get("status") or {}
            shortcut = {"ok": ("OK", "triple-press Space" if st.get("shortcut") == "triple_space" else "Control-Option-Space"),
                        "needs_accessibility": ("WARN", "triple-press Space needs Accessibility for the app XENIO runs "
                                                        "from (System Settings > Privacy & Security > Accessibility); "
                                                        "Control-Option-Space works meanwhile"),
                        "off": ("OK", "switched off in Settings")}.get(str(st.get("shortcut_status") or ""),
                                                                        ("WARN", "not reported yet"))
            checks.append(H.Check("Summon shortcut", shortcut[0], shortcut[1]))
        info = self.voice_info()
        if info["engine"]:
            heard = f'listening for "{info["wake_phrase"]}"' if info["wake"] else "wake word off: use the mic button"
            checks.append(H.Check("Talk engine", "OK", f"Mac microphone and speaker; {heard}"))
        else:
            checks.append(H.Check("Talk engine", "WARN", info["problem"] or "starting"))
        checks.append(self._memory_check(H))
        checks.append(H.Check("Event stream", "OK", f"{self.hub.listeners} live view(s) connected; {self.hub.seq} "
                                                    "events since XENIO started; missed events are replayed on reconnect"))
        checks.append(self._scheduler_check(H))
        checks.append(self._audio_check(H))
        return [{"name": c.name, "status": c.status, "detail": self.redact(c.detail)} for c in checks]

    def _memory_check(self, H):
        from app.memory.files import STORES, MemoryEditError

        files = self._memory_files()
        if not files.folder.is_dir():
            return H.Check("Memory", "WARN", "no Hermes memory files yet")
        try:
            usage = files.usage()
        except MemoryEditError as exc:
            return H.Check("Memory", "FAIL", str(exc))
        parts, full = [], False
        for store, label in (("user", "about you"), ("memory", "XENIO's notes")):
            u = usage[store]
            if u["used"] is None:
                return H.Check("Memory", "FAIL", f"Hermes' {STORES[store]} could not be read")
            parts.append(f"{label} {u['used']:,} of {u['limit']:,} characters")
            full = full or u["used"] > 0.9 * u["limit"]
        detail = "; ".join(parts) + ("; nearly full: new memories are refused until something is removed (Memory page)"
                                     if full else "")
        return H.Check("Memory", "WARN" if full else "OK", detail)

    def _scheduler_check(self, H):
        try:
            data = self.schedules()
        except Exception as exc:  # noqa: BLE001
            return H.Check("Scheduler", "FAIL", f"Hermes' scheduler could not be read ({exc})")
        reminders = [r for r in data.get("reminders") or [] if not r.get("done")]
        jobs = data.get("jobs") or []
        failed = [j for j in jobs if (j.get("runs") or [{}])[0].get("result") == "failed"]
        what = f"{len(reminders)} reminder(s) and {len(jobs)} check(s) waiting"
        if not data.get("ticking") and (reminders or jobs):
            return H.Check("Scheduler", "WARN", f"{what}, but nothing runs them right now (XENIO's scheduler is off and no "
                                                "Hermes gateway is serving)")
        if failed:
            return H.Check("Scheduler", "WARN", f"{what}; the last run of {', '.join(j.get('name', '?') for j in failed[:3])} "
                                                "failed (Schedules page)")
        return H.Check("Scheduler", "OK", what + ("; on time" if data.get("ticking") else ""))

    def _audio_check(self, H):
        if sys.platform != "darwin" and self.voice is None:
            return H.Check("Audio devices", "OK", "not used (no talk engine)")
        try:
            from app.voice.audio import describe_devices

            v = self.settings.voice
            devices = describe_devices(v.input_device, v.output_device)
        except Exception as exc:  # noqa: BLE001 - MicrophoneUnavailable, SpeakerUnavailable, no PortAudio
            return H.Check("Audio devices", "WARN", f"{exc}".strip()[:200])
        chosen = " (chosen in .env)" if self.settings.voice.input_device or self.settings.voice.output_device else ""
        return H.Check("Audio devices", "OK", f"microphone: {devices.input_name}; speaker: {devices.output_name}{chosen}")

    # ---- skills & tools ------------------------------------------------------------------------------------------------

    def tools(self) -> dict:
        from app.tools import desktop, engineering, filesystem, media, personal, vision, web
        from app.tools.registry import ALL_TOOLS

        groups = {"Files": filesystem.xenio_tools(), "Web": web.xenio_tools(), "Personal": personal.xenio_tools(),
                  "Vision": vision.xenio_tools(), "Desktop": desktop.xenio_tools(), "Media": media.xenio_tools(), "Engineering": engineering.xenio_tools()}
        out = [{"group": group, "name": t.hermes_name, "description": t.description.split(". ")[0][:220],
                "level": t.permission_level.name, "provider": "XENIO"} for group, tools in groups.items() for t in tools]
        out += [{"group": "Hermes", "name": t.hermes_name, "description": t.description.split(". ")[0][:220],
                 "level": t.permission_level.name, "provider": "Hermes"} for t in ALL_TOOLS if t.backend == "hermes"]
        # what really happened lately, from the guard's audit log: failures and refusals per tool
        recent: dict[str, dict] = {}
        for call in self.audit(400)["calls"]:
            r = recent.setdefault(call["tool"], {"calls": 0, "failed": 0, "blocked": 0, "last_problem": None})
            r["calls"] += 1
            if call["status"] in ("failed", "blocked"):
                r[call["status"]] += 1
                r["last_problem"] = r["last_problem"] or {"at": call["at"], "status": call["status"],
                                                         "detail": call.get("detail") or call.get("summary") or ""}
        for tool in out:
            tool["recent"] = recent.get(tool["name"], {"calls": 0, "failed": 0, "blocked": 0, "last_problem": None})
        return {"tools": out, "skills": self._hermes_skills(), "health": {c["name"]: c for c in self.health()["checks"]}}

    def _hermes(self) -> str:
        command = self.settings.hermes.command
        return command[0] if command else "hermes"

    def _hermes_skills(self) -> list[dict]:
        from app.hermes.skills import disabled_skills, list_skills

        now = time.monotonic()
        cached = getattr(self, "_disabled_cache", None)
        if cached is None or now - cached[0] > 30:
            try:
                cached = (now, disabled_skills(self._hermes()))
            except (OSError, subprocess.SubprocessError):
                cached = (now, set())
            self._disabled_cache = cached
        return list_skills(self.hermes_home, cached[1])

    def skill_toggle(self, name: str, enabled: bool) -> dict:
        """Switch an installed Hermes skill on or off (Hermes' own skills.disabled list, config backed up first)."""
        from app.hermes.skills import SkillError, set_enabled

        try:
            disabled = set_enabled(self._hermes(), self.hermes_home, self.settings.data_dir / "backups", name, enabled)
        except SkillError as exc:
            raise UiError(str(exc), exc.status) from None
        except (OSError, subprocess.SubprocessError) as exc:
            raise UiError(f"Hermes could not be asked ({exc})", 502) from None
        self._disabled_cache = (time.monotonic(), disabled)
        self.hub.publish("skill.changed", {"name": name, "enabled": enabled})
        return {"name": name, "enabled": name not in disabled}

    # ---- settings (the UI's own preferences, in XENIO's data folder) -------------------------------------------------

    def ui_settings(self) -> dict:
        try:
            saved = json.loads(self._settings_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            saved = {}
        def valid(key, value) -> bool:  # a value an older XENIO saved that no longer exists falls back to the default
            rule = SETTINGS_SCHEMA[key]
            return value in rule if isinstance(rule, tuple) else isinstance(value, rule)

        return {**SETTINGS_DEFAULTS, **{k: v for k, v in (saved or {}).items() if k in SETTINGS_DEFAULTS and valid(k, v)}}

    def save_ui_settings(self, payload: dict) -> dict:
        current = self.ui_settings()
        before = dict(current)
        for key, value in (payload or {}).items():
            rule = SETTINGS_SCHEMA.get(key)
            if rule is None:
                raise UiError(f"unknown setting {key!r}", 422)
            if rule is bool and not isinstance(value, bool):
                raise UiError(f"{key} must be true or false", 422)
            if rule is dict and not (isinstance(value, dict) and len(value) <= MAX_APPS and all(isinstance(k, str) and 0 < len(k) <= 60 and isinstance(v, bool) for k, v in value.items())):
                raise UiError(f"{key} must be app names, each true or false", 422)
            low, high = INT_RANGES.get(key, (10, 200))
            if rule is int and (not isinstance(value, int) or isinstance(value, bool) or not low <= value <= high):
                raise UiError(f"{key} must be a number from {low} to {high}", 422)
            if isinstance(rule, tuple) and value not in rule:
                raise UiError(f"{key} must be one of {', '.join(map(str, rule))}", 422)
            current[key] = value
        self._settings_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._settings_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(current, indent=1), encoding="utf-8")
        tmp.replace(self._settings_file)
        changed = sorted(k for k in (payload or {}) if before.get(k) != current.get(k))
        if changed:  # saving the same value again changes nothing (and is not worth an Activity line)
            self.hub.publish("settings.changed", {**current, "changed": changed})
        if "activity_retention_days" in (payload or {}):
            import threading

            threading.Thread(target=self.hub.prune, args=(int(current["activity_retention_days"]),),
                             name="xenio-activity-prune", daemon=True).start()
        if self.overlay is not None and "orb_overlay" in (payload or {}):
            import threading

            threading.Thread(target=self.overlay.start if current["orb_overlay"] else self.overlay.stop,
                             name="xenio-orb-toggle", daemon=True).start()
        if self.voice is not None:
            self.voice.talk_back = bool(current["talk_back"])
        if "voice" in changed:
            self._use_voice(current["voice"])
        if "realtime_model" in (payload or {}):
            self._lock_realtime(current["realtime_model"])
        if self.voice is not None and self.voice.wake_enabled != current["wake_word"]:
            self.voice.wake_enabled = bool(current["wake_word"])
            self.hub.publish("voice.changed", self.voice_info())
        return current

    # ---- notifications from scheduled checks -------------------------------------------------------------------------

    def deliver_notifications(self, notes: list) -> None:
        """Results of scheduled checks and reminders: on the page, on the desktop, and (reminders) said out loud."""
        settings = self.ui_settings()
        for note in notes:
            message = self.redact(note.message)[:600]
            if note.id is None:  # made on the spot (the DSA coach's): kept so it is in the notification centre too
                note.id = self._keep_notice(note.title, message, note.priority, note.source)
            self.hub.publish("notification", {"id": note.id, "title": note.title, "message": message,
                                              "priority": note.priority, "source": note.source})
            reminder = note.source == "reminder"
            if settings["notifications"] or reminder or note.priority == "high":
                self.desktop_notify(note.title, message, "Reminder" if reminder else "Scheduled check", tag=f"rem-{note.id}" if reminder else "")
            self.speak_notice(aloud.words("Reminder" if reminder else note.title, message))
        if self.notifications is not None and notes:
            self.notifications.mark_delivered([n.id for n in notes if n.id is not None])

    def _keep_notice(self, title: str, message: str, priority: str = "normal", source: str = "xenio") -> int | None:
        """Stored for the notification centre; the id, or None when there is no centre."""
        if self.notifications is None:
            return None
        try:
            note = self.notifications.add(title, self.redact(message), priority=priority, source=source)
            if note is not None and note.id is not None:
                self.notifications.mark_delivered([note.id])  # it was shown as it was made
                self.hub.publish("notifications.changed", {})
            return note.id if note is not None else None
        except Exception:  # noqa: BLE001 - a notice must never break what made it
            log.debug("The notice could not be stored", exc_info=True)
            return None

    def speak_notice(self, text: str) -> None:
        """Said on XENIO's own voice (any thread): a notification, reminder or schedule result. When XENIO is busy
        talking with you it waits and tries again, instead of the words being lost."""
        if self.voice is None or self.loop is None or not text.strip():
            return
        if not self.ui_settings().get("speak_notifications", True):
            return
        asyncio.run_coroutine_threadsafe(self._say_when_free(self.redact(text)), self.loop)

    # ---- what other apps notify you of, said out loud (app/notices.py) ----

    def read_mac_notices(self):
        """Starts to watch for them; nothing is read while the setting is off."""
        from app.notices import Reader

        def say(text: str):
            return asyncio.run_coroutine_threadsafe(self._say_when_free(self.redact(text), wait=60.0, every=1.0, chime=False), self.loop)

        def choice() -> tuple[str, dict]:
            settings = self.ui_settings()
            return (settings["read_notices"] if self.voice is not None and self.loop is not None else "off"), settings["notice_apps"]

        def met(app: str) -> None:
            apps = self.ui_settings()["notice_apps"]
            if app not in apps and len(apps) < MAX_APPS:
                self.save_ui_settings({"notice_apps": {**apps, app: True}})

        self.notices = Reader(say, choice, met)
        self.notices.start()
        return self.notices

    def notices_said(self, text: str) -> str | None:
        """You told XENIO to read your notifications, to stop, or to say the last one again: what it answers. None: it was about something else."""
        from app.notices import asked

        what = asked(text)
        if not what:
            return None
        if what == "again":
            return (self.notices.again() if self.notices is not None else "") or "Nothing came in that I read to you."
        self.save_ui_settings({"read_notices": what})
        return {"off": "Okay, I no longer read your notifications.", "names": "Okay, I only say who it is.", "all": "Okay, I read your notifications out loud from now on."}[what]

    async def _say_when_free(self, text: str, wait: float = NOTICE_WAIT, every: float = 3.0, chime: bool = True) -> bool:
        """One notice at a time, in order; each waits until XENIO is free (up to ``wait`` seconds)."""
        if self.voice is None:
            return False
        if self._notice_lock is None:
            self._notice_lock = asyncio.Lock()
        async with self._notice_lock:
            deadline = time.monotonic() + wait
            while True:
                try:
                    if await (self.voice.announce(text) if chime else self.voice.announce(text, chime=False)):
                        return True
                except Exception:  # noqa: BLE001 - a voice hiccup must not stop the queue
                    log.debug("A notice could not be said", exc_info=True)
                    return False
                if time.monotonic() >= deadline:
                    log.info("A notice was not said: XENIO stayed busy")
                    return False
                await asyncio.sleep(every)

    def notifications_op(self, op: str, payload: dict) -> dict:
        """The notification centre: list, read (ids, or all), clear."""
        if self.notifications is None:
            return {"items": [], "unread": 0, "available": False}
        if op == "read":
            ids = payload.get("ids")
            self.notifications.mark_read([int(i) for i in ids if isinstance(i, int)] if isinstance(ids, list) else None)
            self.hub.publish("notifications.changed", {})
        elif op == "clear":
            self.notifications.clear_centre()
            self.hub.publish("notifications.changed", {})
        elif op not in ("", "list"):
            raise UiError(f"unknown notifications action: {op}", 400)
        out = self.notifications.centre()
        for item in out["items"]:
            item["title"], item["message"] = self.redact(item["title"]), self.redact(item["message"])[:600]
        return {**out, "available": True}

    def desktop_notify(self, title: str, message: str, subtitle: str = "", tag: str = "") -> None:
        """A macOS notification (in the background: never delays XENIO), when the user has them switched on. Your phone gets
        it too, whatever the Mac's own switch says: it has one of its own."""
        if self.remote is not None and subtitle != ASKS:
            self.remote.notify(self.redact(title), self.redact(message), page="reminders" if tag.startswith("rem-") else "home", tag=tag, urgent=tag.startswith("rem-"))
        if not self.ui_settings()["desktop_notifications"]:
            return
        import threading

        from app.desktop.notify import notify

        threading.Thread(target=notify, args=(self.redact(title), self.redact(message), subtitle), daemon=True,
                         name="xenio-notify").start()

    def announce_approval(self, record: dict) -> None:
        """A question from the gate: also on the desktop, so it is seen even when the page is not."""
        self.desktop_notify("XENIO needs your approval", f"XENIO wants to {record.get('description', '')}.",
                            ASKS)
        if self.remote is not None:
            self.remote.notify("XENIO needs your yes", f"XENIO wants to {record.get('description', '')}.", page="inbox",
                               ttl=int(self.settings.hermes.permission_timeout), urgent=True, tag="approval")

    async def ask_aloud(self, request, strict: bool, approval_id: str) -> None:
        """The question asked by the talk engine too (Settings: answer approvals by voice)."""
        engine = self.voice
        if engine is None or not self.ui_settings()["voice_approvals"]:
            return
        await engine.ask_approval(request, strict, lambda value: self.confirmer.answer(approval_id, value))

    def log_event(self, message: str, **fields: Any) -> None:
        event(log, message, **fields)


def ui_dist() -> Path:
    return PROJECT_ROOT / "ui" / "dist"
