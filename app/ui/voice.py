"""``--voice``'s talk engine inside the UI process.

The page used to record in the browser and play replies there: slow (no hedged speech recognition, the whole reply
synthesized only after it was written), no wake word, and Safari may refuse to play audio the page did not start
inside a click. Here the same engine as ``--voice`` runs on the Mac's own microphone and speaker: "Hey XENIO" (or the
page's microphone button), VAD endpointing, hedged recognition with name hints, the answer spoken sentence by sentence
while Hermes writes it, "Xenio, stop", and listening for a follow-up.

Spoken requests go through the controller's turn, so they appear in the conversation and drive the orb exactly like
typed ones (and are refused the same way while XENIO is paused or busy). The page never receives audio or a key: it
only sees the engine's phase (``AssistantState.voice``) and a level for the orb.
"""

from __future__ import annotations

import asyncio
import os
import sys
import logging
import re
import time
from collections.abc import Callable

import numpy as np

from app.logging_setup import event
from app.safety.permissions import APPROVE_TASK, interpret_answer
from app.voice.assistant import State, VoiceAssistant, create_voice_stt, setup_realtime
from app.voice.audio import LiveSpeaker, Microphone, MicrophoneUnavailable, rms
from app.voice.live import _NARRATION, ACKNOWLEDGMENTS
from app.voice.speech_text import strip_wake_words, to_speakable
from app.voice.stt import STTError
from app.voice.tts import create_tts
from app.voice.wakeword import WakeWordError, create_busy_stop_detector, create_detectors

log = logging.getLogger("xenio.ui.voice")

SILENCE_SECONDS = 0.7  # longer than the pause between two sentences: after it XENIO is back to what it was doing
_STATUS_PHRASES = frozenset(to_speakable(p).strip() for p in (*ACKNOWLEDGMENTS, *(phrase for _, phrase in _NARRATION)))  # said while working: not the answer
DICTATES_AT_MOST = 330.0  # seconds, a little longer than the page records (ui/src/dictate/dictation.ts)
PHASES = {State.RECORDING: "listening", State.TRANSCRIBING: "transcribing", State.SPEAKING: "speaking"}
# "yes to all", "yes, do everything", "go ahead with the whole task", "don't ask me again"
_WHOLE_TASK = re.compile(r"\b(?:all|everything|every\s+thing|whole\s+(?:task|thing)|entire\s+task|rest\s+of\s+(?:it|the|this)"
                         r"|for\s+this\s+task|don'?t\s+ask(?:\s+me)?\s+again)\b", re.I)


def wants_whole_task(answer: str) -> bool:
    return bool(_WHOLE_TASK.search(answer or ""))


class _ConversationTap:
    """What the engine sees as its orchestrator: the controller's turn (the conversation, the orb, the guard)."""

    def __init__(self, ctl):
        self._ctl = ctl

    @property
    def busy(self) -> bool:
        return self._ctl.orchestrator.busy

    async def process_text(self, text, on_chunk=None, context=None, on_tool=None):
        return await self._ctl.voice_turn(text, on_chunk=on_chunk, on_tool=on_tool, context=context)

    async def interrupt(self):
        return await self._ctl.orchestrator.interrupt()


class UiVoice(VoiceAssistant):
    def __init__(self, ctl, stt, tts, mic, speaker, wake, stop):
        # the page shows the conversation, so nothing is printed (it would put what was said in a terminal log)
        super().__init__(ctl.settings, _ConversationTap(ctl), stt, tts, mic, speaker, wake, stop, out=lambda _line: None)
        self.ctl = ctl
        self.wake_enabled = True  # the "Hey XENIO" setting; the microphone button works either way
        self._mic_level = 0.0
        self._dictating: asyncio.TimerHandle | None = None  # you speak a message into the box: "Xenio" in it is only a word
        self._asking = asyncio.Lock()  # one spoken approval question at a time

    def saved_talk_back(self, on: bool) -> None:
        try:
            self.ctl.save_ui_settings({"talk_back": bool(on)})
        except Exception:  # noqa: BLE001 - the switch still holds for this run
            pass

    def about_notices(self, text: str) -> str | None:
        return self.ctl.notices_said(text)

    @property
    def wake_available(self) -> bool:
        return self._wake is not None

    def set_state(self, state: State) -> None:
        if self.hands and state is State.RECORDING and self.ctl.state.heard and self._state is not State.RECORDING:
            self.ctl.state.heard = ""  # a new request: the last one's words go
        super().set_state(state)
        phase = PHASES.get(state, "")
        if phase != "speaking":
            self.ctl.state.saying = ""
        if self.ctl.state.voice != phase:
            self.ctl.state.voice = phase
            self.ctl.state.voice_since = time.time() * 1000
            self.ctl.publish_state()

    def _guard_name(self, text: str, started: bool) -> None:
        """Each thing said, as it starts and ends: whether it is the answer or only "Checking...", for the phase shown."""
        super()._guard_name(text, started)
        self._said = getattr(self, "_said", 0) + 1
        if started:
            self._now_saying("quiet" if text in _STATUS_PHRASES else "answer")
            return
        this = self._said
        try:  # its sound was handed over, and is heard for this much longer
            left = float(getattr(self.speaker, "queued_seconds", lambda: 0.0)())
            asyncio.get_running_loop().call_later(left + SILENCE_SECONDS, lambda: self._now_saying("quiet") if self._said == this else None)
        except RuntimeError:  # no loop (tests that drive the callback directly)
            pass

    def _now_saying(self, what: str) -> None:
        state = self.ctl.state
        if state.turn is None or state.saying == what:
            return
        state.saying = what
        self.ctl.publish_state()

    def level(self) -> float:
        """0..1 for the orb: XENIO's own voice while it speaks, the microphone otherwise."""
        raw = getattr(self.speaker, "output_level", 0.0) if self._state is State.SPEAKING else self._mic_level
        return round(min(1.0, (raw / 2500.0) ** 0.6), 3)

    def feed_frame(self, frame: np.ndarray) -> None:
        self._mic_level = rms(frame)
        if self._state is State.IDLE and self._recorder is None and not self._may_wake():
            return  # paused, "Hey XENIO" switched off, or a typed request is running: nothing can wake XENIO
        if self._state is State.IDLE and self._recorder is None and self.ctl.woken_by_phone():
            if self._wake is not None:
                self._wake.reset()  # a phone beside the Mac heard it first: one "Hey XENIO", one answer
            return
        was_idle = self._state is State.IDLE and not self._wake_event.is_set()
        super().feed_frame(frame)
        if was_idle and self._wake_event.is_set():
            self.ctl.woke("mac")

    def _may_wake(self) -> bool:
        ctl = self.ctl
        return (self.wake_enabled and self._dictating is None and not ctl.state.paused and ctl.state.connection == "connected"
                and not ctl.turn_running())

    # ---- what the page can ask (on XENIO's loop) ----------------------------------------------------------------

    def listen_now(self) -> str:
        """The microphone button, as if the wake word had been heard: "listening", or "busy" while XENIO works."""
        if self._state is State.RECORDING:
            return "listening"
        if self._state is State.SPEAKING:
            self.barge_in("the microphone button")  # stop talking and take what the user says next
            return "listening"
        if self._state is not State.IDLE or self.ctl.turn_running() or self.ctl.state.paused:
            return "busy"
        event(log, "Listening from the page's button")
        self._warm_up()
        self.set_state(State.RECORDING)
        recorder = self._begin_recording()
        recorder.seed(list(self._idle_frames)[-2:])
        self._idle_frames.clear()
        self._wake_recorder = recorder
        self._wake_event.set()
        return "listening"

    def dictating(self, on: bool) -> dict:
        """The page writes down what you say, with a microphone of its own: nothing in it wakes XENIO, XENIO says nothing into it, and the Mac's sound goes down.
        It ends by itself after a while, should the page be gone."""
        if self._dictating is not None:
            self._dictating.cancel()
            self._dictating = None
            self.mac_sound.restore()
        if on and self._state is State.IDLE:
            self.mac_sound.duck()
            self._dictating = asyncio.get_running_loop().call_later(DICTATES_AT_MOST, self.dictating, False)
            if self._wake is not None:
                self._wake.reset()
        return {"dictating": self._dictating is not None}

    def set_hands(self, on: bool) -> dict:
        """The chat's hands button (Skydive-style): on, XENIO listens all the time without the wake word, does what it
        hears on the screen and answers in short text, never out loud; off, back to normal."""
        on = bool(on)
        was, self.hands = self.hands, on
        if was and not on:  # off means off: what it is doing ends too (2026-12-21: it went on clicking for 4 s after)
            from app import realtime

            realtime.runtime().stop("Reflex was switched off")
        self.ctl.state.hands, self.ctl.state.heard = on, ""
        event(log, "Hands mode", on=on)
        if on:
            try:
                from app import realtime

                realtime.runtime().warm()  # the planner's connections and the screen reader, ready before the first word
            except Exception:  # noqa: BLE001
                pass
            if sys.platform == "darwin" and self.live_hear is None and os.environ.get("XENIO_LIVE_HEAR") == "1":
                from app.voice.live_hear import LiveHear

                self.live_hear = LiveHear(self.ctl.settings.data_dir, on_partial=self._live_words)
            if self.live_hear is not None:
                self.live_hear.prepare()  # built and started once; until it is ready the cloud transcript is used
            if self._state is State.SPEAKING:
                self.hush()
            if self._state is State.IDLE and not self.ctl.turn_running():
                self.listen_now()
        else:
            recorder = self._recorder
            if recorder is not None and self._state is State.RECORDING:
                recorder.cancel()
                self._record_done.set()
        self.ctl.publish_state()
        return {"hands": on}

    def _early_heard(self, text: str) -> None:
        super()._early_heard(text)
        self._show_heard(text)

    def _show_heard(self, text: str) -> None:
        if self.hands and text and self.ctl.state.heard != text[-160:]:
            self.ctl.state.heard = text[-160:]  # the words so far, under the orb
            self.ctl.publish_state()

    def finish_listening(self) -> bool:
        """The button again while listening: the user is done talking, use what was heard."""
        if self._recorder is None:
            return False
        self._recorder.finish()
        return True

    def hush(self) -> None:
        """The page's Stop: stop talking now (the controller stops the request itself), and do not listen on for a reply."""
        self._sent_away = True
        if self._state is not State.SPEAKING:
            return
        self.interrupted = True
        if self._output is not None:
            self._output.stop()
        self.speaker.stop()

    async def speak_reply(self, text: str) -> None:
        """A typed request's answer, spoken like a spoken one - only while nothing else is being heard or said."""
        await self._say_while_idle(text)

    async def announce(self, text: str, chime: bool = True) -> bool:
        """A reminder or a notification: a chime, then the words - only while XENIO is not busy with the user."""
        if self.ctl.turn_running():
            return False
        return await self._say_while_idle(text, chime=chime)

    async def _say_while_idle(self, text: str, chime: bool = False) -> bool:
        if self._state is not State.IDLE or self._dictating is not None or self.tts is None or not text.strip():
            return False
        self.interrupted = False
        self.set_state(State.SPEAKING)
        try:
            if chime:
                await self._earcon()
            await self.speak(text)
            return True
        finally:
            if self._state is State.SPEAKING:
                self.set_state(State.IDLE)
            if self._interrupt_recorder is not None:  # "Xenio" said over it: the conversation loop takes the words
                self._wake_recorder, self._interrupt_recorder = self._interrupt_recorder, None
                self._wake_event.set()

    async def ask_approval(self, request, strict: bool, answer: Callable[[object], bool]) -> None:
        """The PermissionGate's question, asked out loud like in --voice; the page shows it too and the first answer -
        said or clicked - decides. A clear yes / no answers it ("yes to all" also covers the rest of the task in
        XENIO's workspace, when the request qualifies); unclear twice, it says the question is on screen and stops.
        Cancelled when the question is answered on screen: it stops talking and listening at once."""
        async with self._asking:
            before = self._state
            confined = bool(getattr(request, "confined", False)) and not strict
            what = request.description if len(request.description) <= 160 else request.description[:157] + "..."
            if strict:
                prompts = (f"This is a high-risk action. This will {what}. Say confirm to continue, or no to cancel.",
                           "Please say confirm, or no.")
            else:
                prompts = (f"This will {what}. Should I go ahead?" +
                           (" Say yes, or yes to all to finish this task in my workspace without asking." if confined else ""),
                           "Please say yes or no.")
            try:
                await self.drain_output()  # finish the sentence XENIO is saying first
                if self._reply is not None:
                    self._reply.hold()  # what Hermes writes after the question waits for the checks
                for prompt in prompts:
                    self.interrupted = False
                    self.set_state(State.SPEAKING)
                    if not await self.speak(prompt) and self.interrupted:
                        return
                    self.set_state(State.RECORDING)
                    audio = await self.record_utterance()
                    if audio is None:
                        continue
                    self.set_state(State.TRANSCRIBING)
                    try:
                        heard = strip_wake_words(await self.transcribe_utterance(audio), self.settings.name)
                    except STTError:
                        continue
                    verdict = interpret_answer(heard, strict=strict)
                    event(log, "Approval answered aloud", verdict=verdict, whole_task=confined and wants_whole_task(heard))
                    if verdict == "yes":
                        answer(APPROVE_TASK if confined and wants_whole_task(heard) else True)
                        return
                    if verdict == "no":
                        answer(False)
                        return
                self.set_state(State.SPEAKING)
                await self.speak("I'll leave the question on your screen.")
            except asyncio.CancelledError:  # answered on screen
                self._drop_listening()
                raise
            finally:
                if self._state in (State.SPEAKING, State.RECORDING, State.TRANSCRIBING):
                    self.set_state(before if before in (State.IDLE, State.THINKING) else State.IDLE)

    def _drop_listening(self) -> None:
        if self._output is not None:
            self._output.stop()
        self.speaker.stop()
        if self._recorder is not None:
            self._recorder.finish()
            self._recorder = None
        if self._turn is not None:
            self._turn[1].cancel()
            self._turn = None


async def run_ui_voice(ctl) -> None:
    """Build the talk engine and run it for the UI's lifetime. When it cannot run (no speech recognition, no
    microphone) the reason is shown on the page and its microphone button records in the browser instead."""
    settings = ctl.settings
    v = settings.voice
    stt = await create_voice_stt(settings, announce=lambda _line: None)
    if stt is None:
        ctl.voice_unavailable("XENIO has no ears yet: run `xenio setup`")
        return
    if ctl.stt is None:  # no speech key: the page's microphone and the meetings use the Mac's own ears too
        ctl.stt = stt
    # the same voice the page's Play uses (2026-12-16: two copies of the model, and two voices at once)
    shared = getattr(ctl, "tts", None) is not None  # the page's voice: one voice for both, never two at once
    tts = ctl.tts if shared else create_tts(settings.tts)
    wake = stop = None
    try:
        wake, stop = await asyncio.to_thread(create_detectors, v.wake_phrase, v.stop_phrases, settings.models_dir,
                                             settings.data_dir, v.wake_sensitivity, v.wake_name_only)
    except WakeWordError as exc:
        event(log, "Wake word unavailable", logging.ERROR, error=str(exc))
    engine = UiVoice(ctl, stt, tts, Microphone(v.input_device), LiveSpeaker(v.output_device), wake, stop)
    try:
        setup_realtime(engine, settings)
        if v.barge_in:
            engine.busy_stop = await asyncio.to_thread(create_busy_stop_detector, settings.models_dir,
                                                       settings.data_dir, v.wake_sensitivity)
    except (WakeWordError, OSError, RuntimeError) as exc:  # each part is optional: the engine still works without
        event(log, "Voice extras unavailable", logging.WARNING, error=str(exc))
    try:
        try:
            await engine.mic.start()
        except MicrophoneUnavailable as exc:
            ctl.voice_unavailable(f"the microphone is not available ({exc}); allow it in System Settings > Privacy & "
                                  "Security > Microphone")
            return
        ctl.attach_voice(engine)
        await engine.converse()
    except MicrophoneUnavailable as exc:
        ctl.voice_unavailable(f"the microphone stopped working ({exc})")
    finally:
        ctl.detach_voice(engine)
        engine.speaker.stop()
        if hasattr(engine.speaker, "close"):
            engine.speaker.close()
        await engine.mic.stop()
        await stt.aclose()
        if tts is not None and not shared:  # the page's voice stays open: the page still speaks with it
            await tts.aclose()
