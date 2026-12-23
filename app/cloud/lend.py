"""Your Mac lends your server its voice. The server is small and makes XENIO's voice at half the speed that it is spoken; this Mac is three times as fast and has the same model.
So while it is on, it keeps one quiet line open, is given what your phone is about to say, and sends the sound back (app/cloud/voice.py, Voice.lend). Nothing is kept here."""

from __future__ import annotations

import base64
import http.client
import json
import logging
import threading
from collections.abc import Callable

from app.cloud.voice import MAC_WAIT, sound

log = logging.getLogger("xenio.mail")


class Lender:
    def __init__(self, host: Callable[[], str], dial: Callable[[str], object], say: Callable[[str, str], tuple | None], pause: float = 3.0):
        """``host()``: your server, or "" while there is none that wants help. ``say(text, voice)``: (samples, rate), or None when this Mac has no such voice."""
        self._host, self._dial, self._say, self._pause = host, dial, say, pause
        self._stop = threading.Event()
        self._line: http.client.HTTPConnection | None = None
        self.made = 0

    def start(self) -> None:
        threading.Thread(target=self._run, name="xenio-voice-lend", daemon=True).start()

    def close(self) -> None:
        self._stop.set()
        self._hang_up()

    def _hang_up(self) -> None:
        line, self._line = self._line, None
        if line is not None:
            line.close()

    def _run(self) -> None:
        wait, done = self._pause, []
        while not self._stop.is_set():
            host = self._host()
            if not host:
                self._hang_up()
                self._stop.wait(self._pause)
                continue
            try:
                asked = self._ask(host, done)
                wait, done = self._pause, []
            except (OSError, http.client.HTTPException, ValueError) as exc:  # no internet, asleep, or a server that is being updated
                log.debug("The line for the voice: %s", type(exc).__name__)
                self._hang_up()
                done = []
                self._stop.wait(wait)
                wait = min(20.0, wait * 2)
                continue
            if isinstance(asked, dict):
                done = [{"id": asked.get("id"), "sound": self._make(str(asked.get("text") or ""), str(asked.get("voice") or ""))}]
        self._hang_up()

    def _make(self, text: str, voice: str) -> str:
        try:
            made = self._say(text, voice)
            if made is None:
                return ""
            self.made += 1
            return base64.b64encode(sound(*made)[0]).decode()
        except Exception as exc:  # noqa: BLE001 - the server makes it then
            log.info("Not said for the phone: %s", type(exc).__name__)
            return ""

    def _ask(self, host: str, done: list[dict]) -> object:
        if self._line is None:
            line = http.client.HTTPConnection(host, timeout=MAC_WAIT + 10)
            line.sock = self._dial(host)  # type: ignore[assignment]
            line.sock.settimeout(MAC_WAIT + 10)
            line.auto_open = 0  # never past your private network
            self._line = line
        self._line.request("POST", "/api/voice/lend", json.dumps({"done": done}).encode(), {"Origin": f"https://{host}", "Content-Type": "application/json"})
        answer = self._line.getresponse()
        said = json.loads(answer.read() or b"{}")
        if answer.status != 200:
            raise ValueError(f"answered {answer.status}")
        return said.get("say")
