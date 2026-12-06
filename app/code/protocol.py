"""XENIO Code's wire: JSON-RPC 2.0, one JSON object per line, over stdio. Shaped like ACP (Agent Client Protocol).

Strict on purpose:
  * every request has an id; a notification has none and never gets an answer;
  * every method's params are checked against its schema before anything runs (wrong or missing: -32602, nothing done);
  * the protocol has a version, agreed in ``initialize``: a client asking for a newer major version is refused;
  * a request can be cancelled: ``$/cancel {"id": ...}``; it then answers -32800 and whatever it started is stopped.

Both sides can make requests: the engine asks the client for permission (``session/request_permission``) and waits.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

PROTOCOL_VERSION = 1

PARSE_ERROR, INVALID_REQUEST, METHOD_NOT_FOUND, INVALID_PARAMS, INTERNAL_ERROR = -32700, -32600, -32601, -32602, -32603
CANCELLED = -32800
SERVER_BUSY = -32001

_STR, _INT, _BOOL, _OBJ, _LIST = (str,), (int,), (bool,), (dict,), (list,)

# method -> {param: (types, required)}
SCHEMAS: dict[str, dict[str, tuple[tuple, bool]]] = {
    "initialize": {"protocolVersion": (_INT, True), "clientInfo": (_OBJ, False), "capabilities": (_OBJ, False)},
    "session/new": {"cwd": (_STR, True), "model": (_STR, False), "mode": (_STR, False)},
    "session/load": {"sessionId": (_STR, True)},
    "session/list": {"cwd": (_STR, False)},
    "session/prompt": {"sessionId": (_STR, True), "text": (_STR, True), "images": (_LIST, False)},
    "session/cancel": {"sessionId": (_STR, True)},
    "session/set_model": {"sessionId": (_STR, True), "model": (_STR, True)},
    "session/set_mode": {"sessionId": (_STR, True), "mode": (_STR, True)},
    "session/checkpoints": {"sessionId": (_STR, True)},
    "session/rewind": {"sessionId": (_STR, True), "index": (_INT, True), "code": (_BOOL, False), "conversation": (_BOOL, False)},
    "commands/list": {"cwd": (_STR, False)},
    "session/command": {"sessionId": (_STR, True), "text": (_STR, True)},
    "session/team": {"sessionId": (_STR, True), "request": (_STR, True), "mode": (_STR, False)},
    "models/list": {},
    "$/cancel": {"id": ((int, str), True)},
}


class RpcError(Exception):
    def __init__(self, code: int, message: str, data: Any = None):
        super().__init__(message)
        self.code, self.message, self.data = code, message, data

    def to_json(self) -> dict:
        out = {"code": self.code, "message": self.message}
        if self.data is not None:
            out["data"] = self.data
        return out


def check_params(method: str, params: Any) -> dict:
    """The params, checked: an object, the required keys there, every known key of the right type, no unknown keys."""
    schema = SCHEMAS.get(method)
    if schema is None:
        raise RpcError(METHOD_NOT_FOUND, f"no such method: {method}")
    if params is None:
        params = {}
    if not isinstance(params, dict):
        raise RpcError(INVALID_PARAMS, "params must be an object")
    unknown = sorted(set(params) - set(schema))
    if unknown:
        raise RpcError(INVALID_PARAMS, f"unknown params: {', '.join(unknown)}")
    for key, (types, required) in schema.items():
        if key not in params:
            if required:
                raise RpcError(INVALID_PARAMS, f"missing param: {key}")
            continue
        value = params[key]
        if isinstance(value, bool) and bool not in types:  # True is an int in Python; not here
            raise RpcError(INVALID_PARAMS, f"{key} has the wrong type")
        if not isinstance(value, types):
            raise RpcError(INVALID_PARAMS, f"{key} has the wrong type")
    return params


@dataclass
class Incoming:
    kind: str           # request | notification | response
    method: str = ""
    id: Any = None
    params: Any = None
    result: Any = None
    error: Any = None


def parse(line: str) -> Incoming:
    try:
        msg = json.loads(line)
    except ValueError:
        raise RpcError(PARSE_ERROR, "not valid JSON") from None
    if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0":
        raise RpcError(INVALID_REQUEST, "not a JSON-RPC 2.0 message")
    if "method" in msg:
        if not isinstance(msg["method"], str):
            raise RpcError(INVALID_REQUEST, "method must be a string")
        if "id" in msg:
            if not isinstance(msg["id"], (int, str)) or isinstance(msg["id"], bool):
                raise RpcError(INVALID_REQUEST, "id must be a number or a string")
            return Incoming("request", msg["method"], msg["id"], msg.get("params"))
        return Incoming("notification", msg["method"], None, msg.get("params"))
    if "id" in msg and ("result" in msg or "error" in msg):
        return Incoming("response", id=msg["id"], result=msg.get("result"), error=msg.get("error"))
    raise RpcError(INVALID_REQUEST, "neither a request nor a response")


Handler = Callable[[str, dict, Any], Awaitable[Any]]


class Connection:
    """One peer over a reader/writer pair. ``handler(method, params, request_id)`` answers requests and notifications."""

    def __init__(self, reader: asyncio.StreamReader, write: Callable[[str], None], handler: Handler):
        self._reader = reader
        self._write = write
        self._handler = handler
        self._running: dict[Any, asyncio.Task] = {}      # their requests we are working on, by id
        self._waiting: dict[Any, asyncio.Future] = {}    # our requests to them, by id
        self._next_id = 0

    def send(self, msg: dict) -> None:
        self._write(json.dumps({"jsonrpc": "2.0", **msg}, ensure_ascii=False, separators=(",", ":")) + "\n")

    def notify(self, method: str, params: dict) -> None:
        self.send({"method": method, "params": params})

    async def request(self, method: str, params: dict, timeout: float | None = None) -> Any:
        self._next_id += 1
        rid = f"x{self._next_id}"
        fut: asyncio.Future = asyncio.get_running_loop().create_future()
        self._waiting[rid] = fut
        self.send({"id": rid, "method": method, "params": params})
        try:
            return await asyncio.wait_for(fut, timeout)
        finally:
            self._waiting.pop(rid, None)

    async def serve(self) -> None:
        while True:
            line = await self._reader.readline()
            if not line:
                break
            text = line.decode("utf-8", "replace").strip()
            if text:
                self._dispatch(text)
        for task in list(self._running.values()):
            task.cancel()
        if self._running:
            await asyncio.gather(*self._running.values(), return_exceptions=True)

    def _dispatch(self, text: str) -> None:
        try:
            msg = parse(text)
        except RpcError as exc:
            self.send({"id": None, "error": exc.to_json()})
            return
        if msg.kind == "response":
            fut = self._waiting.get(msg.id)
            if fut is not None and not fut.done():
                if msg.error is not None:
                    fut.set_exception(RpcError(int((msg.error or {}).get("code", INTERNAL_ERROR)), str((msg.error or {}).get("message", "error"))))
                else:
                    fut.set_result(msg.result)
            return
        if msg.method == "$/cancel":
            try:
                params = check_params("$/cancel", msg.params)
            except RpcError:
                return
            task = self._running.get(params["id"])
            if task is not None:
                task.cancel()
            return
        if msg.kind == "notification":
            asyncio.ensure_future(self._run_notification(msg))
            return
        if msg.id in self._running:
            self.send({"id": msg.id, "error": RpcError(INVALID_REQUEST, "that id is already in use").to_json()})
            return
        self._running[msg.id] = asyncio.ensure_future(self._run_request(msg))

    async def _run_notification(self, msg: Incoming) -> None:
        try:
            await self._handler(msg.method, check_params(msg.method, msg.params), None)
        except Exception:  # noqa: BLE001 - a notification never answers, even on error
            pass

    async def _run_request(self, msg: Incoming) -> None:
        try:
            params = check_params(msg.method, msg.params)
            result = await self._handler(msg.method, params, msg.id)
            self.send({"id": msg.id, "result": result})
        except asyncio.CancelledError:
            self.send({"id": msg.id, "error": RpcError(CANCELLED, "cancelled").to_json()})
        except RpcError as exc:
            self.send({"id": msg.id, "error": exc.to_json()})
        except Exception as exc:  # noqa: BLE001 - said to the client, never a crash of the engine
            self.send({"id": msg.id, "error": RpcError(INTERNAL_ERROR, f"{type(exc).__name__}: {str(exc)[:300]}").to_json()})
        finally:
            self._running.pop(msg.id, None)


__all__ = ["PROTOCOL_VERSION", "SCHEMAS", "RpcError", "check_params", "parse", "Connection", "CANCELLED", "INVALID_PARAMS",
           "METHOD_NOT_FOUND", "SERVER_BUSY"]
