"""XENIO's real-time computer-use agent (Skydive-style; architecture after Freefall). See app/realtime/agent.py.

``runtime()`` is the one agent of this process: the fast path sends screen jobs to it, Phantom Mode runs its tasks on
it, voice feeds it early transcripts (planning starts before the user has finished) and corrections while it works.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from collections.abc import Callable


from app.logging_setup import event  # noqa: E402

log = logging.getLogger("xenio.realtime")

_YES_WORD = (r"(?:yes|yeah|yep|yup|ya|yah|sure|ok(?:ay)?|go(?: ahead)?|do it|send it|delete it|haan|ha|han|kar do|"
             r"confirm(?:ed)?|please do|go for it|of course|absolutely|right|correct|done|proceed)")
_YES = re.compile(rf"^(?:{_YES_WORD}[\s.,!]*)+(?:please|xenio|bro)?[\s.,!]*$", re.I)
_NO = re.compile(r"^(?:no|nope|nah|don'?t|do not|cancel|stop|nahi|mat|wait)\b", re.I)
_STOP = re.compile(r"^(?:(?:ok(?:ay)?|xenio|bro|yeah|yes)[, ]+)*(?:stop(?: it| now| playing| there)?|cancel|abort|halt|ruk(?:o|jao)?|"
                   r"bas(?: karo)?|enough|that'?s enough|that'?s it|leave it|done|it'?s done|ho gaya|"
                   r"it(?:'?s| is) (?:already )?(?:playing|working|open|on)|(?:it'?s )?good now|perfect)(?:[, ]+(?:xenio|bro|now|thanks|thank you))*[\s.!]*$", re.I)
_CORRECTION = re.compile(r"^(?:no[,.]?\s|not\s|actually|instead|wait|i meant|i mean|the other|wrong|go back|undo|rather|"
                         r"nahi[,.]?\s|arre)", re.I)
PENDING_SECONDS = 60.0
RECENT_SECONDS = 600.0
RESUME_SECONDS = 20.0


class Runtime:
    """The agent of this process, and what is waiting on the user between requests (a yes, a correction)."""

    def __init__(self, agent_factory: Callable[[], object] | None = None):
        self._factory = agent_factory
        self._agent = None
        self.pending: dict | None = None  # {"task", "cmd", "summary", "steps", "until"}
        self.last: dict | None = None  # the last task that ended early: {"task", "steps", "until"}
        self.on_event: Callable[..., None] | None = None
        self.aura = None  # app.live.aura.Aura: the glow and XENIO's own cursor (set by app.main when the orb runs)
        self.recent: list[tuple[float, str, str]] = []  # (when, what the user asked, what came of it): "now open chat"

    def note(self, asked: str, outcome: str) -> None:
        """A request XENIO just finished (any path), so the next one can say "him", "it", "there", "now ..."."""
        asked, outcome = " ".join((asked or "").split())[:160], " ".join((outcome or "").split())[:160]
        if asked:
            self.recent = [*self.recent, (time.monotonic(), asked, outcome)][-4:]

    def context(self) -> list[str]:
        cutoff = time.monotonic() - RECENT_SECONDS
        return [f'"{a}" -> {o}' for t, a, o in self.recent if t >= cutoff]

    @property
    def agent(self):
        if self._agent is None:
            if self._factory is not None:
                self._agent = self._factory()
            else:
                from app.realtime.agent import Agent
                from app.realtime.planner import Planner

                planner = Planner.from_settings()
                if planner is None:
                    return None
                try:
                    from app.tools import desktop as desktop_tools

                    desktop = desktop_tools.service()  # XENIO's shared hands: opening apps by name, the step file
                except Exception:  # noqa: BLE001
                    desktop = None
                from app.realtime.planner import DEFAULT_LOCK

                planner.lock(getattr(self, "locked_model", DEFAULT_LOCK))
                self._agent = Agent(planner, desktop=desktop, on_event=self._event)
            if self._agent is not None and self.aura is not None:
                self._agent.executor.cursor = self.aura
        return self._agent

    def lock_model(self, model: str) -> None:
        """Settings > Real-time model: this mode on one model ("auto" races the fastest), apart from the chat's model."""
        self.locked_model = "" if model == "auto" else (model or "")
        planner = getattr(self._agent, "planner", None)
        if planner is not None and hasattr(planner, "lock"):
            planner.lock(self.locked_model)

    def bind(self, desktop=None, publish=None) -> None:
        """XENIO's desktop service (opening apps by name) and the step reporter that drives the aura cursor."""
        agent = self.agent
        if agent is None:
            return
        if desktop is not None:
            agent.executor.desktop = desktop
        if publish is not None:
            agent.executor.publish = publish

    def _event(self, kind: str, **data) -> None:
        if self.on_event is not None:
            try:
                self.on_event(kind, **data)
            except Exception:  # noqa: BLE001
                pass

    @property
    def running(self) -> bool:
        return bool(self._agent is not None and self._agent.running)

    def warm(self) -> None:
        """The user started talking: open the planner's connections and wake the screen helper now (a cold helper
        process costs ~300 ms on the first read)."""
        agent = self.agent
        if agent is None:
            return
        agent.planner.warm()
        if time.monotonic() - getattr(self, "_helper_warmed", 0.0) > 30:
            self._helper_warmed = time.monotonic()
            import threading

            threading.Thread(target=lambda: _quiet(agent.screen.read, False), daemon=True, name="xenio-rt-prime").start()

    def speculate(self, text: str) -> None:
        """An early transcript: start reading the screen and planning now."""
        agent = self.agent
        if agent is not None and not agent.running and wants(text):
            agent.context = self.context()
            agent.prefetch(text)

    def steer(self, text: str) -> bool:
        """Words said or typed while the agent works. True when the agent took them."""
        agent = self._agent
        if agent is None or not agent.running:
            return False
        if _STOP.match(text.strip()):
            agent.stop("you said stop")
        elif steers(text) or agent.names_a_control(text):
            agent.steer(text)
        else:
            # words that are not a correction: most likely the video or call playing on the Mac (measured 2026-12-18:
            # a reel's audio, taken as the user's words, ended in a message to a stranger)
            event(log, "REALTIME_STEER_IGNORED", chars=len(text))
        return True

    def stop(self, why: str = "you stopped it") -> bool:
        if self._agent is not None and self._agent.running:
            self._agent.stop(why)
            return True
        self.pending = None
        return False

    def close(self) -> None:
        """XENIO is closing: whatever Reflex is doing ends now, and nothing of it is left running."""
        self.pending = self.last = None
        if self._agent is not None and hasattr(self._agent, "close"):
            self._agent.close()

    def follow_up(self, text: str) -> tuple[str, dict] | None:
        """A yes/no to a pending confirmation, or a correction right after a stopped task: (task, run kwargs)."""
        now = time.monotonic()
        words = " ".join((text or "").split())
        p = self.pending
        if p is not None and now < p["until"]:
            if _YES.match(words):
                self.pending = None
                return p["task"], {"prior": p["steps"], "approved": {p["summary"]}, "resume": p["cmd"], "scope": p.get("scope", "")}
            if _NO.match(words):
                self.pending = None
                return None
        last = self.last
        if last is not None and now < last["until"] and _CORRECTION.match(words):
            self.last = None
            return f"{last['task']} (the user then said: \"{words}\")", {"prior": last["steps"]}
        return None

    async def run(self, task: str, **kwargs):
        agent = self.agent
        if agent is None:
            return None
        resume = kwargs.pop("resume", None)
        if resume is not None:
            # the confirmed step runs at once on the screen as it is now, then the task goes on
            snap = await asyncio.to_thread(agent.screen.read)
            from app.realtime.executor import Refused

            agent.executor.approved = set(kwargs.get("approved") or ())
            agent.executor.scope = kwargs.get("scope", "")
            try:
                done = await asyncio.to_thread(agent.executor.run, resume, snap)
                kwargs["prior"] = [*(kwargs.get("prior") or []), f"{resume.raw} -> {done.note} (the user said yes)"]
            except Refused as exc:
                kwargs["prior"] = [*(kwargs.get("prior") or []), f"{resume.raw} -> not done: {exc}"]
            await agent.watcher.settle(time.monotonic() - 0.05, first=0.8)
        aura = self.aura
        if aura is not None:
            agent.executor.cursor = aura
            try:
                aura.begin("Working")
            except Exception:  # noqa: BLE001
                pass
        agent.context = self.context()
        try:
            result = await agent.run(task, **kwargs)
        finally:
            if aura is not None and not kwargs.get("keep_glow"):
                try:
                    aura.end()
                except Exception:  # noqa: BLE001
                    pass
        self.pending = None
        if result.status == "needs_yes":
            self.pending = {"task": task, "cmd": result.pending, "summary": result.pending_summary, "scope": kwargs.get("scope", ""),
                            "steps": result.done_lines, "until": time.monotonic() + PENDING_SECONDS}
        if result.status in ("stopped", "ask", "failed", "timeout"):
            self.last = {"task": task, "steps": result.done_lines, "until": time.monotonic() + RESUME_SECONDS}
        else:
            self.last = None
        return result


def _quiet(fn, *args) -> None:
    try:
        fn(*args)
    except Exception:  # noqa: BLE001
        pass


_runtime: Runtime | None = None


def runtime() -> Runtime:
    global _runtime
    if _runtime is None:
        _runtime = Runtime()
    return _runtime


def set_runtime(value: Runtime | None) -> None:
    global _runtime
    _runtime = value


# ---- which requests are screen jobs ------------------------------------------------------------------------------------

_DO = re.compile(r"\b(?:click|tap|press|hit|select|choose|pick|tick|check|uncheck|untick|toggle|turn (?:on|off)|switch|enable|"
                 r"disable|scroll|type|write|enter|fill|search|find|sort|filter|go to|open|close|add|remove|move|drag|"
                 r"play|pause|mute|reply|send|like|follow|subscribe|zoom|expand|collapse|show|hide|navigate|visit|"
                 r"chat|message|dm|text|greet|comment|post|share|upload|delete|buy|order|book|create|rename|save|"
                 r"change|set|log ?in|sign ?in|join|call|watch|go back|go forward|next|previous|prev|skip|unmute|refresh|reload|accept|decline|approve|archive|star|pin|unfollow|"
                 r"copy|paste|undo|refresh|reload|minimi[sz]e|maximi[sz]e|fullscreen|bookmark|download|arrange|organi[sz]e|"
                 r"tile|split|resize|side by side|tidy|clean up|put|place|snap|"
                 r"dabao|kholo|band karo|likho|chalao)\b", re.I)
# stays with the main agent: its own tools do these better (or they are not about the screen)
_ELSEWHERE = re.compile(r"\b(?:remind(?:er)?|calendar|schedule a|meeting|email|e-mail|gmail|file|folder|terminal|code|"
                        r"program|script|solve|exam|quiz|contest|test cases?|research|summari[sz]e|explain|teach|lesson|"
                        r"weather|news|what is|who is|why|how (?:do|does|to)|translate|draw|image|picture|photo of|"
                        r"song|music|spotify|volume|brightness|timer|alarm|backup|install|download)\b", re.I)


_ASKS = re.compile(r"^(?:\W*(?:hey |ok |okay |so |and |but |xenio,? )?)*(?:what|who|whom|whose|why|how|when|where|which|is|are|am|was|"
                   r"were|do|does|did|can|could|would|should|will|shall|have|has|tell me|kya|kaun|kab|kaise|kyun)\b", re.I)


_ADDRESSED = re.compile(r"^(?:(?:hey|ok(?:ay)?)\s+)?xenio\b", re.I)
_STEER_VERB = re.compile(r"^(?:(?:now|then|and|please|also)\s+)*(?:click|tap|press|open|go|scroll|type|write|send|search|select|"
                         r"choose|pick|play|pause|close|use|try|do|make|put|move|turn|switch|add|remove|delete|skip|keep|tell|say|ask|reply|"
                         r"message|text|let'?s|continue|show|find|watch|like|unmute|mute|leave|start|stop)\b", re.I)
_FILLER = re.compile(r"^(?:(?:ha|haha|hahaha|he|hehe|hmm+|um+|uh+|oh+|ah+|wow|lol|ok(?:ay)?|yeah|yes|nice|cool|bro|"
                     r"hello|hi|thanks?|thank you)[\s,.!?]*)+$", re.I)
_HINDI_DO = re.compile("खोलो|चलाओ|बंद|लाइक|भेजो|रोको|दबाओ|स्क्रॉल|सर्च|प्ले|रुको|बस")


def steers(text: str) -> bool:
    """Words said while a job runs that change it: a correction, a new instruction, or words to XENIO by name."""
    t = " ".join((text or "").split())
    return bool(_CORRECTION.match(t) or _ADDRESSED.match(t) or _STEER_VERB.match(t))


# someone talking, not telling XENIO to do something ("I'm going to go back to the next video", 2026-12-22, was done as a command)
_TALK = re.compile(r"^(?:i'?m|i am|i was|i will|i'?ll|we|we'?re|he|she|they|they'?re|it'?s|there'?s|that'?s|this is|my|his|her|their)\b", re.I)
_TO_XENIO = re.compile(r"\b(?:xenio|i (?:said|want|need|told|asked)|i'?d like)\b", re.I)


def hands_command(text: str) -> bool:
    """Hands mode listens all the time, so the Mac's own audio is heard too: act only on what reads as a command
    ("Reels.", "like it", "open YouTube"), never on laughter or a sentence from a video."""
    t = " ".join((text or "").split()).strip()
    if not t or _FILLER.match(t):
        return False
    if re.search(r"[\u0900-\u097F]", t):  # Devanagari: only with a command word
        return bool(_HINDI_DO.search(t))
    lead = re.sub(r"^(?:(?:ok(?:ay)?|then|so|bro|now|and|please|hey|yeah|alright|right)[\s,.!]+)+", "", t, flags=re.I)
    if _TALK.match(lead) and not _TO_XENIO.search(t):
        return False
    if wants(t) or _ADDRESSED.match(t) or _STEER_VERB.match(lead):
        return True
    words = re.findall(r"[A-Za-z0-9']+", t)
    return 1 <= len(words) <= 3 and not is_question(t)  # "Reels.", "Enter.", "next one"


# a command and nothing else, for when a video plays beside it: videos say "let's go", "keep going" and "make sure to" all the time
_PLAIN_COMMAND = re.compile(r"^(?:click|tap|press|open|scroll|type|search|select|play|pause|close|skip|mute|unmute|next|previous|stop|go (?:to|back|up|down|forward)|"
                            r"like (?:it|this|that)|switch to|zoom (?:in|out)|send (?:it|this|that)|refresh|reload|full ?screen)\b", re.I)


def command_over_sound(text: str) -> bool:
    """While the Mac plays sound: XENIO by name, or a short plain command. The rest may well be the video's own words."""
    t = " ".join((text or "").split()).strip()
    if _ADDRESSED.match(t):
        return True
    if re.search(r"[\u0900-\u097F]", t):
        return bool(_HINDI_DO.search(t)) and len(t.split()) <= 4
    lead = re.sub(r"^(?:(?:ok(?:ay)?|now|and|then|please|bro)[\s,.!]+)+", "", t, flags=re.I)
    return bool(_PLAIN_COMMAND.match(lead)) and len(t.split()) <= 9


def steers_over_sound(text: str) -> bool:
    """The same for words said while a job runs: a short "no, the other one" and "stop" count too."""
    t = " ".join((text or "").split()).strip()
    return bool(_STOP.match(t)) or command_over_sound(t) or (bool(_CORRECTION.match(t)) and len(t.split()) <= 6)


def waiting_for_yes() -> bool:
    """Reflex asked something: the next words are its answer."""
    pending = runtime().pending
    return pending is not None and time.monotonic() < pending["until"]


def is_question(text: str) -> bool:
    """A question to answer, not a job: it reads like one ("what's my next meeting?"). Speech-to-text puts a "?" after
    commands too ("open Instagram on what?", 2026-12-17), so the "?" alone does not make one."""
    words = " ".join((text or "").split())
    polite = re.match(r"^\W*(?:can|could|would|will) (?:you|u) (?:please |pls )?(.*)$", words, re.I)
    if polite and _DO.match(polite.group(1)):
        return False  # "can you open Instagram": a request, said politely
    return bool(_ASKS.match(words)) or (words.endswith("?") and not _DO.match(re.sub(r"^\W*(?:now|ok|okay|please|xenio)\W+", "", words)))


def elsewhere(text: str) -> bool:
    """Better done by XENIO's own tools than on the screen (reminders, email, music, files...)."""
    return bool(_ELSEWHERE.search(text or ""))


def wants(text: str) -> bool:
    """A job on the screen, from how it is said. A wrong yes costs one planner call (it hands off); a wrong no, the
    slow path."""
    words = " ".join((text or "").split())
    if not (2 <= len(words.split()) <= 60) or is_question(words):
        return False
    return bool(_DO.search(words)) and not _ELSEWHERE.search(words)


__all__ = ["Runtime", "elsewhere", "is_question", "runtime", "set_runtime", "wants"]
