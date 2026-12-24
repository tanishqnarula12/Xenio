"""The real-time agent's model client: fast first line, no tail.

Measured on Nabh (2026-12-17, the planner prompt with an 80-control table): glm-5-2 1.4-2.0 s, qwen2-5-vl-72b 1.2-2.2 s,
llama-3-70b 1.4-1.7 s, but the same model at times took 9.6 s or 16 s. One slow answer is what makes an agent feel slow,
so every turn is a *hedged* request: the first model starts at once, a second one starts if the first has not answered
within ``hedge_after`` seconds, and whichever writes first wins; the other is cut off (its socket closed).

Connections are kept open between turns (a fresh TLS handshake costs 100-300 ms) and opened in advance when the user
starts talking (``warm``). The answer is read as a stream and handed on line by line, so with a provider that streams the
first command runs while the rest is still being written; Nabh currently delivers the whole answer at once.
"""

from __future__ import annotations

import asyncio
import http.client
import json
import logging
import os
import ssl
import threading
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass
from urllib.parse import urlsplit

log = logging.getLogger("xenio.realtime.planner")

# Measured 2026-12-17 (the planner prompt, an Instagram inbox): llama-3-70b 1.3-2.3 s and plans the whole chain;
# deepseek-v4-1-flash with thinking off 1.2-1.3 s (and reads screenshots); qwen2-5-vl-72b 1.2-3.8 s. glm-5-2 thinks
# first (41 reasoning chunks for one line) and on a busy screen used its whole budget thinking: an empty answer after 9 s.
TEXT_MODELS = ("llama-3-70b-instruct", "deepseek-v4-1-flash", "qwen2-5-vl-72b")
VISION_MODELS = ("qwen2-5-vl-72b", "deepseek-v4-1-flash")
PLAIN_MODELS = {"llama-3-70b-instruct", "qwen2-5-vl-72b", "mistral-small-24b"}  # no thinking switch to send them
RACE = 2  # this many models start at once: the first to answer wins (one slow reply no longer stalls a step)
HEDGE_AFTER = 1.0
IDLE_REUSE_S = 10.0  # a kept connection older than this is not trusted (the server had dropped them: RemoteDisconnected)
_STALE = ("RemoteDisconnected", "BrokenPipeError", "ConnectionResetError", "SSLEOFError", "ConnectionAbortedError",
          "IncompleteRead", "BadStatusLine")
TIMEOUT = 14.0
REASK_AFTER = 2.5  # every attempt started and none has answered: ask again this often
REASKS = 3
# Locked to one model (the default), nothing else was asked until it failed outright: on 2026-12-21 it held a request for 21 s and the task
# ended with "couldn't reach the planning model". Now the same model is asked again on a new connection, then another one steps in.
LOCKED_REASK = 2.5
LOCKED_BACKUP = 3.0  # ...this much later
# The models the user can lock the real-time mode to (Settings > Real-time model), best first. "auto" races them.
LOCKABLE = ("llama-3-70b-instruct", "deepseek-v4-1-flash", "qwen2-5-vl-72b", "mistral-small-24b")
# Measured 2026-12-17 on three long chained tasks in the lab: locked to deepseek-v4-1-flash 3/3 done in 10-27 s with
# 0.5-2.5 s steps; llama-3-70b 2/3 and slower; racing (auto) 2/3 with 15-17 s stalls. Hands mode uses this unless changed.
DEFAULT_LOCK = "deepseek-v4-1-flash"
SEES = {"qwen2-5-vl-72b", "deepseek-v4-1-flash"}  # models that read screenshots
MAX_TOKENS = 260


class PlannerError(Exception):
    pass


class TurnCut(Exception):
    """The turn in flight was cut (the user spoke, or stopped it). Its own kind of exception, never asyncio's CancelledError: that one means
    XENIO is closing, and swallowing it kept the backend alive after a quit (2026-12-20)."""


@dataclass
class Turn:
    model: str = ""
    first_ms: float = 0.0
    total_ms: float = 0.0
    hedged: bool = False
    text: str = ""


def _models(env: str, default: tuple[str, ...]) -> tuple[str, ...]:
    value = os.environ.get(env, "").strip()
    return tuple(m.strip() for m in value.split(",") if m.strip()) or default


class _Pool:
    """Idle keep-alive connections to one host."""

    def __init__(self, base_url: str):
        parts = urlsplit(base_url)
        self.host, self.port = parts.hostname or "", parts.port or 443
        self.path = (parts.path or "").rstrip("/")
        self._idle: list[tuple[float, http.client.HTTPSConnection]] = []
        self._lock = threading.Lock()
        self._ctx = _ssl_context()

    def new(self) -> http.client.HTTPSConnection:
        return http.client.HTTPSConnection(self.host, self.port, timeout=TIMEOUT, context=self._ctx)

    def get(self) -> tuple[http.client.HTTPSConnection, bool]:
        """A connection, and whether it was kept from before (a kept one may have been dropped by the server)."""
        now = time.monotonic()
        with self._lock:
            while self._idle:
                since, conn = self._idle.pop()
                if conn.sock is not None and now - since < IDLE_REUSE_S:
                    return conn, True
                conn.close()
        return self.new(), False

    def put(self, conn: http.client.HTTPSConnection) -> None:
        with self._lock:
            if len(self._idle) < 6 and conn.sock is not None:
                self._idle.append((time.monotonic(), conn))
                return
        conn.close()

    def fresh(self) -> int:
        now = time.monotonic()
        with self._lock:
            return sum(1 for since, conn in self._idle if conn.sock is not None and now - since < IDLE_REUSE_S - 2)

    def close(self) -> None:
        with self._lock:
            idle, self._idle = self._idle, []
        for _since, conn in idle:
            conn.close()

    def warm(self, count: int = 2) -> None:
        def connect():
            try:
                conn = http.client.HTTPSConnection(self.host, self.port, timeout=TIMEOUT, context=self._ctx)
                conn.connect()
                self.put(conn)
            except OSError:
                pass
        missing = count - self.fresh()
        for _ in range(max(0, missing)):
            threading.Thread(target=connect, daemon=True, name="xenio-rt-warm").start()


def _ssl_context() -> ssl.SSLContext:
    try:
        from app.integrations.nabh import _ssl_context as nabh_ctx

        return nabh_ctx()
    except Exception:  # noqa: BLE001
        return ssl.create_default_context()


class Planner:
    def __init__(self, base_url: str, api_key: str, text_models: tuple[str, ...] | None = None,
                 vision_models: tuple[str, ...] | None = None, hedge_after: float = HEDGE_AFTER):
        self._key = api_key
        self._pool = _Pool(base_url)
        self.text_models = text_models or _models("XENIO_REALTIME_MODELS", TEXT_MODELS)
        self.vision_models = vision_models or _models("XENIO_REALTIME_VISION_MODELS", VISION_MODELS)
        self.hedge_after = hedge_after
        self.race = RACE
        self.locked = ""
        self.only_model = ""  # Nabh's free plan has one model: it plans everything
        self._defaults = (self.text_models, self.vision_models, hedge_after)
        self.last = Turn()
        self._slow: dict[str, float] = {}  # model -> until when it is skipped as the first choice (it failed or timed out)

    @classmethod
    def from_settings(cls) -> "Planner | None":
        from app.integrations import nabh

        client = nabh.client()
        base, key = getattr(client, "base_url", None), getattr(client, "_key", None)
        if not isinstance(base, str) or not key:
            return None  # not a real Nabh client (tests) or no key: the realtime agent stays off and quick plan takes over
        out = cls(base, key)  # noqa: SLF001 - same process, same key, never logged
        out.only_model = str(getattr(client, "only_model", "") or "")
        return out

    def lock(self, model: str) -> None:
        """Real-time mode on one model (the user's pick, apart from the chat's model): every step asks only it, and
        another is asked only when it fails outright. "auto" (or "") goes back to racing the fastest models."""
        model = (model or "").strip()
        if model in ("", "auto"):
            self.text_models, self.vision_models, self.hedge_after = self._defaults
            self.race, self.locked = RACE, ""
            return
        rest = tuple(m for m in self._defaults[0] if m != model)
        self.text_models = (model, *rest)
        sees = [m for m in self._defaults[1] if m != model]
        self.vision_models = (model, *sees) if model in SEES else self._defaults[1]
        self.race, self.locked, self.hedge_after = 1, model, TIMEOUT  # no racing: a second model only after a failure
        self._slow.pop(model, None)

    def close(self) -> None:
        self._pool.close()

    def warm(self) -> None:
        self._pool.warm(self.race + 1)

    def _order(self, models: tuple[str, ...]) -> list[str]:
        if self.locked:
            return list(models)  # locked: always the chosen model first, even right after it failed once
        now = time.monotonic()
        good = [m for m in models if self._slow.get(m, 0) <= now]
        return good + [m for m in models if m not in good]

    # ---- one attempt, in a thread ---------------------------------------------------------------------------------

    def _attempt(self, key: str, model: str, messages: list[dict], max_tokens: int, push, cancelled: threading.Event,
                 holder: dict) -> None:
        if self.only_model:  # Nabh's free plan: the one model it has
            model = self.only_model
        payload = {"model": model, "messages": messages, "stream": True, "temperature": 0, "max_tokens": max_tokens}
        if model not in PLAIN_MODELS:
            payload["reasoning"] = {"enabled": False}  # a planner that thinks first is a planner that answers late
        if self.only_model:
            from app.integrations.nabh import on_free_plan

            payload = on_free_plan(payload, self.only_model)
        body = json.dumps(payload).encode("utf-8")
        conn, kept = self._pool.get()
        holder["conn"] = conn
        ok = False
        headers = {"Authorization": f"Bearer {self._key}", "Content-Type": "application/json", "Accept": "text/event-stream",
                   "User-Agent": "XENIO realtime agent", "Connection": "keep-alive"}
        try:
            try:
                conn.request("POST", self._pool.path + "/chat/completions", body=body, headers=headers)
                resp = conn.getresponse()
            except Exception as exc:  # noqa: BLE001
                if not kept or type(exc).__name__ not in _STALE or cancelled.is_set():
                    raise
                conn.close()  # the server had closed that kept connection: once more at once, on a new one
                conn = self._pool.new()
                holder["conn"] = conn
                conn.request("POST", self._pool.path + "/chat/completions", body=body, headers=headers)
                resp = conn.getresponse()
            if resp.status != 200:
                detail = resp.read(300).decode("utf-8", "replace")
                push(key, None, f"HTTP {resp.status}: {detail[:120]}")
                return
            got = False
            while not cancelled.is_set():
                raw = resp.readline()
                if not raw:
                    break
                line = raw.decode("utf-8", "replace").strip()
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    chunk = json.loads(data)
                except ValueError:
                    continue
                choices = chunk.get("choices") or [{}]
                piece = (choices[0].get("delta") or choices[0].get("message") or {}).get("content") or ""
                if piece:
                    got = True
                    push(key, piece, None)
            ok = got and not cancelled.is_set()
            if ok:
                resp.read()
            push(key, "", None if got else "empty answer")
        except Exception as exc:  # noqa: BLE001
            if not cancelled.is_set():
                push(key, None, f"{type(exc).__name__}: {str(exc)[:100]}")
        finally:
            if ok:
                self._pool.put(conn)
            else:
                conn.close()

    # ---- a hedged turn ----------------------------------------------------------------------------------------------

    async def stream(self, messages: list[dict], *, vision: bool = False, max_tokens: int = MAX_TOKENS,
                     cancel: asyncio.Event | None = None) -> AsyncIterator[str]:
        """The answer's text pieces, from whichever model writes first. Raises PlannerError when none answers."""
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue = asyncio.Queue()
        models = self._order(self.vision_models if vision else self.text_models)
        started = time.monotonic()
        attempts: dict[str, tuple[threading.Event, dict]] = {}
        winner: str | None = None
        failed: dict[str, str] = {}
        turn = Turn()

        def push(model, piece, error):
            loop.call_soon_threadsafe(queue.put_nowait, (model, piece, error))

        def launch(model: str) -> None:
            key = model if model not in attempts else f"{model}#{len(attempts) + 1}"
            flag, holder = threading.Event(), {}
            attempts[key] = (flag, holder)
            threading.Thread(target=self._attempt, args=(key, model, messages, max_tokens, push, flag, holder), daemon=True,
                             name=f"xenio-rt-{key}").start()

        def cut(model: str) -> None:
            flag, holder = attempts[model]
            flag.set()
            conn = holder.get("conn")
            if conn is not None and conn.sock is not None:
                try:
                    conn.sock.shutdown(2)
                except OSError:
                    pass

        pending = [models[0], *models] if self.locked else list(models)
        for _ in range(min(self.race, len(pending))):
            launch(pending.pop(0))
        turn.hedged = len(attempts) > 1
        # a single vision model hedges against itself: a second request often lands first
        if vision and not pending and not self.locked:
            pending = [models[0]]
        next_hedge = started + (LOCKED_REASK if self.locked else self.hedge_after)
        again = 0  # fresh re-requests of the first model when every attempt hangs (Nabh at times holds one for 16-25 s)
        if not pending:
            next_hedge = started + max(self.hedge_after, REASK_AFTER)
        try:
            while True:
                if cancel is not None and cancel.is_set():
                    raise TurnCut
                timeout = 0.05 if cancel is not None else None
                if winner is None and (pending or again < REASKS):
                    timeout = max(0.0, min(timeout or 1e9, next_hedge - time.monotonic()))
                if time.monotonic() - started > TIMEOUT * 1.5:
                    raise PlannerError("no model answered in time")
                try:
                    model, piece, error = await asyncio.wait_for(queue.get(), timeout) if timeout is not None \
                        else await queue.get()
                except asyncio.TimeoutError:
                    if winner is None and time.monotonic() >= next_hedge:
                        if pending:
                            launch(pending.pop(0))
                            turn.hedged = True
                            next_hedge = time.monotonic() + (LOCKED_BACKUP if self.locked else self.hedge_after if pending else REASK_AFTER)
                        elif again < REASKS:
                            again += 1
                            launch(models[0])  # the same request again, on a new connection: it often lands first
                            turn.hedged = True
                            next_hedge = time.monotonic() + REASK_AFTER
                    continue
                if winner is not None and model != winner:
                    continue
                if error is not None:
                    failed[model] = error
                    if not error.split(":")[0] in _STALE:  # a dropped connection says nothing about the model
                        self._slow[model.split("#")[0]] = time.monotonic() + 120
                    log.info("planner attempt failed", extra={"fields": {"model": model, "error": error[:120]}})
                    if winner == model:
                        raise PlannerError(error)
                    if len(failed) >= len(attempts) and not pending and again >= REASKS:
                        raise PlannerError("; ".join(f"{m}: {e}" for m, e in failed.items())[:300])
                    if pending or (len(failed) >= len(attempts) and again < REASKS):
                        next_hedge = time.monotonic()  # start the next one (or ask again) now
                    continue
                if piece == "":  # end of the winner's answer
                    if winner is None:
                        continue
                    break
                if winner is None:
                    winner = model
                    turn.model = model.split("#")[0]
                    turn.first_ms = (time.monotonic() - started) * 1000
                    for other in attempts:
                        if other != model:
                            cut(other)
                turn.text += piece
                yield piece
        finally:
            for model in attempts:
                if model != winner:
                    cut(model)
            if winner is not None and (cancel is not None and cancel.is_set()):
                cut(winner)
            turn.total_ms = (time.monotonic() - started) * 1000
            self.last = turn
            if winner and turn.total_ms > TIMEOUT * 1000 * 0.6:
                self._slow[turn.model] = time.monotonic() + 60


__all__ = ["Planner", "PlannerError", "Turn", "TurnCut"]
