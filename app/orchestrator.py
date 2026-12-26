"""XENIO orchestrator: one entry point for every interface (terminal, voice, later others).

input text -> Hermes -> response, with graceful failure messages, logging, interruption,
and Hermes' permission prompts routed through the safety gate.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from app import followups
from app.hermes.client import (
    ChunkHandler,
    HermesClient,
    HermesError,
    HermesPermissionRequest,
    HermesTimeout,
    HermesUnavailable,
)
from app.language.detect import language_note
from app.logging_setup import event
from app.safety.permissions import PermissionGate, from_hermes_request
from app.safety.policy import PathPolicy
from app.sources import Source, SourceLog

log = logging.getLogger("xenio.orchestrator")

MSG_HERMES_UNAVAILABLE = "I can't reach my reasoning engine right now."
MSG_HERMES_TIMEOUT = "My reasoning engine is taking too long to answer. Please try again."
MSG_HERMES_ERROR = "Something went wrong in my reasoning engine. Please try again."
MSG_EMPTY_REPLY = "My reasoning engine returned an empty answer."
MSG_DUPLICATE = "I'm already working on that exact request - I'll answer it once."
TELL_AGAIN = 30  # messages after which a standing rule is told in full again


_STATUS_LABEL = {"completed": "done", "failed": "FAILED", "in_progress": "unfinished", "pending": "not run"}

# Hermes' model sometimes explains a result wrongly. Where XENIO's own records prove the reply false,
# XENIO says so in the reply itself (printed and spoken).
_DECLINE_CLAIM = re.compile(r"\b(because you (declined|rejected|denied|refused)|you (have )?(declined|rejected|denied|refused|"
                            r"said no)|(declined|rejected|denied) by you|you chose not to|you (have )?explicitly rejected)",
                            re.IGNORECASE)
_DONE_VERBS = (r"created|deleted|moved|renamed|pushed|sent|submitted|saved|downloaded|installed|committed|added|updated|"
               r"scheduled|removed|completed|opened|booked")
_SUCCESS_CLAIM = re.compile(rf"(\b(successfully|i('ve| have) ({_DONE_VERBS})|(has|have) been ({_DONE_VERBS})|is now ({_DONE_VERBS}))\b"
                            r"|^\s*(done|all done|finished|completed)\b)", re.IGNORECASE)
_FAILED_ACTION_CLAIM = re.compile(
    r"\b(?:i (?:couldn'?t|could not|was unable to|wasn'?t able to|failed to)|unable to|failed to) (?P<verb>create|delete|move|"
    r"rename|save|push|send|add|complete|finish|open|download|update|schedule|remove|install|commit)\b"
    rf"|\b(?:was|were|has|have)(?:n'?t| not)(?: been)? (?P<done>{_DONE_VERBS})\b", re.IGNORECASE)


# Code on the user's screen (2026-10-25): replies said "compiled with no errors" and "compile finished clean" when the
# run showed no result at all, and "Done - pasted full C++ solution in the editor" in a turn that ran no tool.
_CODE_COMPILE_CLAIM = re.compile(
    r"\bcompil\w*\b(?:(?![.!?]).){0,40}?\b(?:clean(?:ly)?|fine|successful(?:ly)?|without (?:any )?errors?|with no errors?"
    r"|no errors?|ok(?:ay)?)\b|\bno (?:compile|compilation) errors?\b|\b(?:it|code|program|solution) compiles\b", re.I)
_CODE_PASS_CLAIM = re.compile(
    r"\b(?:test ?cases?|tests?|examples?|sample)\b(?:(?![.!?]).){0,25}?\bpass(?:ed|es)?\b"
    r"|\bpasse[sd]\b(?:(?![.!?]).){0,25}?\b(?:tests?|test ?cases?|examples?|sample)\b|\bmatches the expected\b", re.I)
_CODE_WRITE_CLAIM = re.compile(
    r"\b(?:pasted|typed|wrote|written|entered)\b(?:(?![.!?]).){0,60}?\b(?:in|into)\b(?:(?![.!?]).){0,30}?\beditor\b", re.I)


def claims_outcome(text: str) -> bool:
    """True when ``text`` states how an action ended ("Done.", "I've created...", "you declined", "I couldn't
    push", "it compiled", "the tests passed"). Voice mode holds such sentences back until the checks have compared
    them with the tool results."""
    return bool(_SUCCESS_CLAIM.search(text) or _DECLINE_CLAIM.search(text) or _FAILED_ACTION_CLAIM.search(text)
                or _CODE_COMPILE_CLAIM.search(text) or _CODE_PASS_CLAIM.search(text) or _CODE_WRITE_CLAIM.search(text))


def code_claim_check(text: str, tool_calls: list) -> str:
    """A reply about code on the screen that says more than the tool results do: written into the editor when no
    write ran in this request, compiled or passed when the last run of this request does not show it. The result's
    outcome (what XENIO measured) is the truth. Silent when nothing was written or run in this request and the reply
    does not claim a write: a claim about compiling may then come from the user's own run on screen."""
    from app.desktop.task import code_facts

    gui = [t for t in tool_calls if str(getattr(t, "title", "") or "").startswith("xenio_gui")]
    facts = [f for f in (code_facts(str(getattr(t, "result", "") or "")) for t in gui) if f]
    if _CODE_WRITE_CLAIM.search(text or ""):
        if not gui:  # (a plain text written with xenio_gui has no code outcome: then nothing is said)
            return "(XENIO correction: no desktop action ran in this request, so nothing was written into an editor.)"
        if facts and not any(f["entered"] for f in facts):
            return f"(XENIO correction: {facts[-1]['say']})"
    if not facts:
        return ""
    last = facts[-1]
    if (_CODE_COMPILE_CLAIM.search(text or "") and last["compiled"] is not True) or \
            (_CODE_PASS_CLAIM.search(text or "") and last["tests_passed"] is not True):
        return f"(XENIO correction: {last['say']})"
    return ""


def truth_check(text: str, tool_calls: list, declined: list[str], approved: list[str]) -> tuple[str, bool]:
    """Where XENIO's own records (the tool results) prove the reply wrong: (correction, replace).

    The tool result is the source of truth, not the model: a reply claiming success when nothing succeeded
    is REPLACED by what really happened (before it is spoken); other contradictions get a correction note.
    ('', False) when the reply agrees with the records."""
    failed = [t for t in tool_calls if getattr(t, "status", "") == "failed"]
    completed = [t for t in tool_calls if getattr(t, "status", "") == "completed"]
    if approved and not declined and _DECLINE_CLAIM.search(text):
        what = (f" It ran, but failed: {(failed[0].detail or failed[0].title)[:160]}" if failed
                else " It was allowed to run.")
        return f"(XENIO correction: you said yes in this turn - nothing was declined.{what})", False
    if (failed or declined) and not completed and _SUCCESS_CLAIM.search(text):
        if failed:
            reason = " ".join((failed[0].detail or f"{failed[0].title} failed").split())[:200]
            return f"The operation failed: {reason}.", True
        return f"That was not done: {' '.join(declined[0].split())[:200]}.", True
    claim = _FAILED_ACTION_CLAIM.search(text) if completed and not failed and not declined else None
    if claim:
        stem = (claim.group("verb") or claim.group("done") or "").lower()[:4]
        matching = [t for t in completed if stem and stem in (t.title or "").lower()]
        if matching:  # the same kind of action the reply says failed actually succeeded
            return f"(XENIO correction: the tool reported success: {' '.join((matching[0].title or '').split())[:120]}.)", False
    return "", False


_REMINDER_CLAIM = re.compile(r"\b(?:reminder\b[^.?!]{0,40}\b(?:set|scheduled|active|created|added)\b|(?:i'?ll|i will|will)"
                             r" (?:remind|notify|nudge) you\b|reminder (?:is |has been )?(?:set|scheduled|active))", re.I)


def reminder_claim_check(text: str, tool_calls: list, pending_reminders: Callable[[], int]) -> str:
    """A reply that says a reminder is set, in a turn where no reminder was made, while XENIO's scheduler holds none at
    all: the model is repeating something it believed earlier (observed: "reminder already set" when nothing was).
    The scheduler is the truth. Silent whenever a reminder really is pending (it may be the one meant)."""
    if not _REMINDER_CLAIM.search(text or ""):
        return ""
    if any("xenio_schedule" in (getattr(t, "title", "") or "") or "reminder set" in (getattr(t, "title", "") or "")
           for t in tool_calls):
        return ""
    try:
        if pending_reminders() > 0:
            return ""
    except Exception:  # noqa: BLE001 - when the scheduler cannot be read, say nothing rather than guess
        return ""
    return ("(XENIO correction: no reminder is set - XENIO's scheduler has none. Say \"remind me at ... to ...\" and "
            "it will be set.)")


def _pending_reminders() -> int:
    from app.config import default_hermes_home
    from app.reminders import Reminders

    return len(Reminders(default_hermes_home()).list())


def not_confirmed(call) -> bool:
    """A tool call that ended without an error but whose result was not confirmed (status UNVERIFIED in its report):
    the page did not show what it should have, or nothing could check it. Never shown as done."""
    return "**status:** UNVERIFIED" in str(getattr(call, "result", "") or "")


_CARD = re.compile(r"\[xenio-card (lesson|image|dsa) ([\w-]{1,40})\]")


def cards_of(tool_calls: list) -> list[dict]:
    """The cards a turn's tools made, in order, each once: what a tool says it made, never what the model's words say."""
    seen: list[dict] = []
    for call in tool_calls:
        for kind, card in _CARD.findall(str(getattr(call, "result", "") or "")):
            item = {"kind": kind, "id": int(card) if kind in ("lesson", "dsa") and card.isdigit() else card}
            if item not in seen:
                seen.append(item)
    return seen


def describe_actions(tool_calls: list, declined: list[str] | None = None) -> list[str]:
    """Ground truth under each reply: what Hermes actually ran and how each tool call ended, plus the
    actions the user declined (Hermes reports no tool call for those)."""
    lines = [f"   [declined] {' '.join(d.split())[:110]}" for d in declined or []]
    for call in tool_calls:
        title = " ".join((getattr(call, "title", "") or getattr(call, "tool_call_id", "")).split())
        status = _STATUS_LABEL.get(getattr(call, "status", ""), getattr(call, "status", "") or "?")
        if not_confirmed(call):
            status = "NOT CONFIRMED"
        detail = getattr(call, "detail", "") if getattr(call, "status", "") == "failed" else ""
        lines.append(f"   [{status}] {title[:110]}" + (f" - {detail[:140]}" if detail else ""))
    return (["   actions:"] + lines) if lines else []


@dataclass
class XenioResponse:
    text: str
    ok: bool
    error: str | None = None  # empty_input | hermes_unavailable | hermes_timeout | hermes_error | empty_reply
    cancelled: bool = False
    command_id: str = ""  # this request's own id (logs, duplicate suppression)
    tool_calls: list = field(default_factory=list)  # what Hermes actually did (ToolActivity), for display
    sources: list[Source] = field(default_factory=list)  # web pages this answer used (recorded by the plugin)
    declined: list[str] = field(default_factory=list)  # actions the user said no to (or did not confirm)
    next: list[str] = field(default_factory=list)  # what the reply offers to do next: buttons under it (app/followups.py)
    attachments: list[dict] = field(default_factory=list)  # cards shown with the reply: {"kind": "lesson" | "image", "id"}

    def action_lines(self) -> list[str]:
        return describe_actions(self.tool_calls, self.declined)


class Orchestrator:
    def __init__(self, hermes: HermesClient, gate: PermissionGate | None, paths: PathPolicy | Path,
                 sources_file: Path | None = None, fast_path=None, tutor=None):
        self.hermes = hermes
        self.tutor = tutor  # app.teacher.tutor.Tutor: someone wanting to understand something gets a real teacher
        self.memory = None  # app.memory.learned.LearnedMemory: what XENIO has learned about the user, as a note before an answer
        self.chat_id: str | None = None  # the chat this conversation is (set by the UI), so recall brings back other chats, not this one
        self._told: set[int] = set()  # learned facts already in this conversation: each is told once
        self.coach_lock: Callable[[], str] | None = None  # app.teacher.dsa: while a problem is open, hints only (set by the UI)
        self._talk: list[dict] = []  # the conversation so far, for the teacher
        self._taught_last = False
        self.fast = fast_path  # app.fastpath.FastPath: simple commands without the model (None = always Hermes)
        self.pending_reminders: Callable[[], int] = _pending_reminders  # XENIO reminders waiting in Hermes' scheduler
        self.effort_note: Callable[[], str] = lambda: ""  # how much work an answer is worth: the Effort slider (app/hermes/effort.py)
        self._local_notes: list[str] = []  # what the fast path did since Hermes' last turn
        self._rules: dict[str, tuple[str, str | None, int]] = {}  # standing rules this conversation has been told: text, session, messages since
        self.gate = gate
        self.paths = paths if isinstance(paths, PathPolicy) else PathPolicy(workspace=paths)
        self.sources = SourceLog(sources_file)
        self._declined: list[str] = []
        self._approved: list[str] = []  # actions the user explicitly said yes to in this turn
        self._busy = asyncio.Lock()
        self._in_flight: dict[str, str] = {}  # the words of each request running or waiting -> its command id
        self.stop_dir: Path | None = None  # XENIO's data folder: a stop also stops desktop actions (set by main)
        hermes.set_permission_handler(self._on_hermes_permission)

    @property
    def busy(self) -> bool:
        return self._busy.locked()

    def _accepts_on_tool(self) -> bool:
        """Older/other HermesClient implementations may not take ``on_tool``; then tool events are simply skipped."""
        import inspect

        try:
            params = inspect.signature(self.hermes.send_message).parameters
        except (TypeError, ValueError):
            return False
        return "on_tool" in params or any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values())

    async def start(self) -> bool:
        try:
            await self.hermes.start()
            return True
        except HermesError as exc:
            event(log, "Hermes unavailable at startup", logging.ERROR, error=str(exc))
            return False

    async def process_text(
        self, text: str, on_chunk: ChunkHandler | None = None, context: str | None = None,
        on_tool: Callable[[object], None] | None = None, fast: bool = True,
    ) -> XenioResponse:
        """``context`` is an interface note for Hermes (e.g. "this is a spoken conversation"),
        appended after the user's words so Hermes can adapt its answer. ``on_tool`` sees every tool
        start/finish while the turn runs (voice mode narrates them).

        Every request gets a command id. The same words again while that request is still running (or waiting for
        the one before it) are not run a second time: a double submit, or one request reaching XENIO twice (the quick
        chat and voice), would otherwise solve and type the same thing twice. Once it has ended, the same words are a
        new request and run normally."""
        text = text.strip()
        if not text:
            return XenioResponse("", ok=False, error="empty_input")
        if fast and self.fast is not None:
            # the real-time agent is at work on the screen: what the user says now steers it (or stops it) at once,
            # instead of waiting behind it
            from app import realtime

            rt = realtime.runtime()
            if rt.running and rt.steer(text):
                stopping = not rt.running or bool(getattr(rt.agent, "_stopped", False))
                return XenioResponse("Stopping." if stopping else "Got it.", ok=True)
        key, command_id = " ".join(text.casefold().split()), uuid.uuid4().hex[:12]
        if key in self._in_flight:
            event(log, "DUPLICATE_COMMAND_SUPPRESSED", logging.WARNING, command_id=command_id,
                  running=self._in_flight[key])
            return XenioResponse(MSG_DUPLICATE, ok=False, error="duplicate", command_id=command_id)
        self._in_flight[key] = command_id
        from app.desktop.stop import end_work, grant_work

        grant_work(command_id, self.stop_dir)  # XENIO's hands may act only while this request of the user's runs
        try:
            response = await self._process(text, command_id, on_chunk, context, on_tool, fast)
        finally:
            self._in_flight.pop(key, None)
            if not self._in_flight:
                end_work(self.stop_dir)
        response.command_id = command_id
        return response

    async def _process(self, text: str, command_id: str, on_chunk: ChunkHandler | None, context: str | None,
                       on_tool: Callable[[object], None] | None, allow_fast: bool = True) -> XenioResponse:
        async with self._busy:
            event(log, "User command received", chars=len(text), command_id=command_id)
            log.debug("User command text: %s", text)
            started = time.monotonic()
            if self.fast is not None and allow_fast:
                self.fast.progress, self.fast.on_tool = on_chunk, on_tool
                fast = await self.fast.handle(text)
                if fast is not None:  # done by XENIO itself, in well under a second
                    if fast.note:
                        self._local_notes = [*self._local_notes, fast.note][-5:]
                    if on_chunk is not None:
                        on_chunk(fast.text)
                    self._remember(text, fast.text, taught=False)
                    _note_realtime(text, fast.text)
                    # a failed step is a normal reply ("That didn't work: ..."), marked [FAILED] in the action list
                    return XenioResponse(fast.text, ok=True, tool_calls=fast.actions, attachments=list(fast.attachments))
                handoff = getattr(self.fast, "handoff", "")
                if isinstance(handoff, str) and handoff:
                    self._local_notes = [*self._local_notes, handoff][-5:]
            taught = await self._teach(text, context, on_chunk, has_file=not allow_fast)
            if taught is not None:
                return taught
            # V5.5: the language this request was spoken in (reply in it) and its language-independent intents
            local, self._local_notes = "\n".join(self._local_notes), []
            notes = "\n".join(n for n in (self._standing(context), local, self.effort_note(), await self._memory_note(text), await self._coach_note(), language_note(text)) if n)
            message = f"{text}\n\n{notes}" if notes else text
            mark = self.sources.mark()
            self._declined, self._approved = [], []
            try:
                extra_args = {"on_tool": on_tool} if on_tool is not None and self._accepts_on_tool() else {}
                visible = followups.StreamFilter()
                shown = None if on_chunk is None else lambda piece: (lambda words: on_chunk(words) if words else None)(visible.feed(piece))
                reply = await self.hermes.send_message(message, on_chunk=shown, **extra_args)
                if on_chunk is not None and (rest := visible.flush()):
                    on_chunk(rest)
            except HermesTimeout as exc:
                event(log, "Hermes timed out", logging.ERROR, error=str(exc))
                return XenioResponse(MSG_HERMES_TIMEOUT, ok=False, error="hermes_timeout")
            except HermesUnavailable as exc:
                event(log, "Hermes unavailable", logging.ERROR, error=str(exc))
                return XenioResponse(MSG_HERMES_UNAVAILABLE, ok=False, error="hermes_unavailable")
            except HermesError as exc:
                event(log, "Hermes error", logging.ERROR, error=str(exc))
                return XenioResponse(MSG_HERMES_ERROR, ok=False, error="hermes_error")

            event(
                log,
                "Hermes response received",
                chars=len(reply.text),
                ms=int((time.monotonic() - started) * 1000),
                stop=reply.stop_reason,
                tools=len(reply.tool_calls),
            )
            tools = list(reply.tool_calls)
            if any(str(getattr(t, "title", "") or "").startswith(("xenio_gui", "xenio_look_at_screen", "xenio_find_ui"))
                   for t in tools):
                from app.desktop import metrics

                metrics.record("task", (time.monotonic() - started) * 1000, self.stop_dir, tools=len(tools),
                               ok=not reply.cancelled, cancelled=reply.cancelled)
            # read after the turn: Hermes may have moved to a new session during it (lost-session recovery)
            sources = self.sources.since(mark, getattr(self.hermes, "session_id", None))
            if sources:
                event(log, "Web sources used", count=len(sources), sites=",".join(sorted({s.site for s in sources}))[:200])
            extra = {"tool_calls": tools, "sources": sources, "declined": list(self._declined), "attachments": cards_of(tools)}
            if reply.cancelled:
                return XenioResponse(followups.split(reply.text)[0], ok=True, cancelled=True, **extra)
            if not reply.text:
                return XenioResponse(MSG_EMPTY_REPLY, ok=False, error="empty_reply", **extra)
            correction, replace = truth_check(reply.text, tools, self._declined, self._approved)
            if not correction:
                correction = await asyncio.to_thread(reminder_claim_check, reply.text, tools, self.pending_reminders)
            if not correction:
                correction = code_claim_check(reply.text, tools)
            if correction:
                event(log, "REPLY_CORRECTED", logging.WARNING, note=correction, replaced=replace)
                if replace:
                    log.debug("Replaced model reply: %s", reply.text)
                    return XenioResponse(correction, ok=True, **extra)
                return XenioResponse(f"{followups.split(reply.text)[0]}\n\n{correction}", ok=True, **extra)
            words, offered = followups.split(reply.text)
            self._remember(text, words, taught=False)
            return XenioResponse(words, ok=True, next=offered, **extra)

    async def interrupt(self) -> None:
        if self.tutor is not None:
            self.tutor.stop()
        """Stop the Hermes turn in progress, if any (barge-in, Ctrl+C, the UI's stop) - and XENIO's hands with it:
        Hermes abandons a running tool call on a stop, but the thread typing it would go on."""
        try:
            from app import realtime

            realtime.runtime().stop("you stopped it")
        except Exception:  # noqa: BLE001
            pass
        if self.busy:
            if self.stop_dir is not None:
                from app.desktop.stop import request_stop

                request_stop("cancel", self.stop_dir)
            await self.hermes.cancel()

    def _remember(self, said: str, answered: str, taught: bool) -> None:
        self._talk = [*self._talk, {"role": "user", "content": said[:6000]}, {"role": "assistant", "content": answered[:6000]}][-14:]
        self._taught_last = taught

    async def _teach(self, text: str, context: str | None, on_chunk: ChunkHandler | None, has_file: bool) -> XenioResponse | None:
        """A typed question about understanding something, answered by the teacher. Spoken requests stay with the main model, which is made for being heard."""
        from app.teacher.tutor import wants_teaching

        if self.tutor is None or (context and "XENIO voice mode" in context) or not wants_teaching(text, self._taught_last, has_file) or not self.tutor.available():
            return None
        visible = followups.StreamFilter()
        started = time.monotonic()

        def shown(piece: str) -> None:
            words = visible.feed(piece)
            if words and on_chunk is not None:
                on_chunk(words)

        out = await self.tutor.answer(text, self._talk, context, shown)
        if out is None:
            event(log, "TUTOR_DEFERRED", reason="the teacher could not answer: the main model takes it")
            return None
        written, stopped = out
        words, offered = followups.split(written)
        if not words.strip() and not stopped:
            # nothing but the next-steps line (2026-12-08: "Quiz me on ECC" showed "No answer came back"): nothing was shown,
            # so the main model answers instead
            event(log, "TUTOR_EMPTY", logging.WARNING, chars=len(written or ""), offered=len(offered), quiz="```quiz" in (written or ""))
            return None
        if on_chunk is not None and (rest := visible.flush()):
            on_chunk(rest)
        event(log, "TUTOR_ANSWERED", ms=int((time.monotonic() - started) * 1000), words=len(words.split()), diagram="```mermaid" in words, stopped=stopped)
        self._remember(text, words, taught=True)
        about = " ".join(text.split())[:160].replace("]", " ")
        self._local_notes = [*self._local_notes, f"[XENIO taught this itself just now, in the chat: {about}]"][-5:]
        return XenioResponse(words, ok=True, cancelled=stopped, next=[] if stopped else offered)

    async def _coach_note(self) -> str:
        if self.coach_lock is None:
            return ""
        try:
            note = await asyncio.to_thread(self.coach_lock)
        except Exception:  # noqa: BLE001 - never a reason for no answer
            log.exception("The DSA coach could not be asked")
            return ""
        from app.teacher.dsa import DsaCoach

        return self._once("coach", note, DsaCoach.lock_reminder(note)) if note else ""

    # ---- rules that stand for the whole conversation: every copy stays in it and is sent again with each message ----

    def _once(self, kind: str, full: str, short: str) -> str:
        """``full`` the first time in this conversation (and again when it changed or was long ago), ``short`` after that."""
        session = getattr(self.hermes, "session_id", None)
        told = self._rules.get(kind)
        self._rules[kind] = (full, session, told[2] + 1) if told and told[:2] == (full, session) and told[2] < TELL_AGAIN else (full, session, 0)
        return short if self._rules[kind][2] else full

    def _standing(self, context: str | None) -> str | None:
        """The note of a spoken request: what else the context holds (a file, a record of the chat) goes as it is."""
        from app.voice.assistant import VOICE_CONTEXT, VOICE_REMINDER

        return context.replace(VOICE_CONTEXT, self._once("voice", VOICE_CONTEXT, VOICE_REMINDER)) if context and VOICE_CONTEXT in context else context

    async def _memory_note(self, text: str) -> str:
        """What XENIO has learned about the user that fits this message (app/memory/learned.py). Never a reason for no answer."""
        if self.memory is None:
            return ""
        try:
            return await asyncio.to_thread(self.memory.note, text, self._told, self.chat_id)
        except Exception:  # noqa: BLE001
            log.exception("The learned memory could not be read")
            return ""

    async def new_session(self) -> bool:
        self._talk, self._taught_last, self._told, self._rules = [], False, set(), {}
        try:
            await self.hermes.new_session()
            return True
        except HermesError as exc:
            event(log, "Could not start a new session", logging.ERROR, error=str(exc))
            return False

    async def refresh(self) -> bool:
        """A fresh session for the conversation that is going on. The caller tells the model how it went so far; the teacher keeps its view of it."""
        talk, taught = self._talk, self._taught_last
        ok = await self.new_session()
        self._talk, self._taught_last = talk, taught
        return ok

    async def close(self) -> None:
        await self.hermes.close()

    async def _on_hermes_permission(self, req: HermesPermissionRequest) -> bool:
        request = from_hermes_request(req, self.paths)
        event(log, "Hermes requested permission", action=request.action, risk=request.risk.name)
        if self.gate is None:
            self._declined.append(f"{request.description} (no one to confirm it)")
            return False
        decision = await self.gate.check(request)
        if not decision.approved:
            self._declined.append(f"{request.description} ({decision.reason})")
        elif decision.reason == "user approved":
            self._approved.append(request.description)
        return decision.approved


def _note_realtime(asked: str, outcome: str) -> None:
    """The real-time agent hears what was just done ("Open Instagram" -> then "now open chat" means Instagram's)."""
    import sys

    if sys.platform != "darwin":
        return
    try:
        from app import realtime

        realtime.runtime().note(asked, outcome)
    except Exception:  # noqa: BLE001
        pass
