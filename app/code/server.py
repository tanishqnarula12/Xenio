"""XENIO Code's engine over stdio: the one process the terminal UI, the VS Code extension and any ACP-style editor talk to.

Methods (params checked by app/code/protocol.py before anything runs):
  initialize        {protocolVersion, clientInfo?, capabilities?{permissions: bool}} -> versions and what this engine does
  session/new       {cwd, model?, mode?}           -> {sessionId, model, mode, memory}
  session/load      {sessionId}                    -> the session, resumed
  session/list      {cwd?}                         -> recent sessions
  session/prompt    {sessionId, text}              -> {stopReason, usage}; meanwhile session/update notifications stream
  session/cancel    {sessionId}                    -> stops the running turn (also as a notification)
  session/set_model {sessionId, model}             -> switched only after the model passed a real tool-call probe
  session/set_mode  {sessionId, mode}              -> default | accept_edits | plan
  models/list       {}                             -> the measured models
  $/cancel          {id}                           -> cancels that request

The engine asks the client ``session/request_permission`` {sessionId, tool, target, summary, options} and waits; a client
that did not say it can answer (capabilities.permissions) gets every such call refused: nothing runs unasked.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

from app import __version__
from app.code import protocol as P
from app.code.loop import PARALLEL, Agent
from app.code.models import DEFAULT_MODEL, ModelError, OpenAICompatible
from app.code.permissions import MODES
from app.code.sessions import SessionStore
from app.code.tools import TOOLS

NOT_INITIALIZED = -32002
DEFAULT_FALLBACKS = ["nabh:glm-5-2", "nabh:kimi-k2-7-code", "openrouter:nvidia/nemotron-3.5-super-vl:free"]


def measured_models() -> list[dict]:
    from app.hermes.models import MEASURED

    out = []
    for m in MEASURED:
        mid = m["id"].replace("custom:nabh:", "nabh:")
        out.append({**m, "id": mid})
    return out


class Engine:
    def __init__(self, store: SessionStore, model_factory=OpenAICompatible, default_model: str = DEFAULT_MODEL,
                 fallbacks: list[str] | None = None, runner=None):
        self.store = store
        self.conn: P.Connection | None = None
        self._factory = model_factory
        self.default_model = default_model
        self.fallbacks = list(DEFAULT_FALLBACKS if fallbacks is None else fallbacks)
        self._runner = runner
        self.initialized = False
        self.can_ask = False
        self.agents: dict[str, Agent] = {}
        self.turns: dict[str, asyncio.Task] = {}

    # ---- plumbing ------------------------------------------------------------------------------------------------------

    def _emit(self, sid: str):
        def emit(update: dict) -> None:
            if self.conn is not None:
                self.conn.notify("session/update", {"sessionId": sid, "update": update})
        return emit

    def _ask(self, sid: str):
        async def ask(tool: str, target: str, summary: str) -> str:
            if not self.can_ask or self.conn is None:
                return "deny"
            try:
                answer = await self.conn.request("session/request_permission", {
                    "sessionId": sid, "tool": tool, "target": target, "summary": summary,
                    "options": ["allow_once", "allow_always", "deny"]})
            except P.RpcError:
                return "deny"
            outcome = (answer or {}).get("outcome") if isinstance(answer, dict) else None
            return outcome if outcome in ("allow_once", "allow_always") else "deny"
        return ask

    def _agent(self, sid: str) -> Agent:
        agent = self.agents.get(sid)
        if agent is None:
            raise P.RpcError(P.INVALID_PARAMS, f"no open session {sid}: session/new or session/load first")
        return agent

    def _make(self, session) -> Agent:
        from app.code import settings as settings_mod
        from app.code.permissions import Permissions, Rules

        conf = settings_mod.load(Path(session.cwd))  # a folder's own hooks/servers/allow rules only once you trusted it
        agent = Agent(session, self.store, self._ask(session.id), self._emit(session.id), model_factory=self._factory,
                      fallbacks=[m for m in self.fallbacks if m != session.model], runner=self._runner, settings=conf,
                      permissions=Permissions(Path(session.cwd), session.mode, Rules(allow=list(conf.allow), deny=list(conf.deny))))
        self.agents[session.id] = agent
        return agent

    # ---- methods -------------------------------------------------------------------------------------------------------

    async def handle(self, method: str, params: dict, request_id) -> dict:
        if method == "initialize":
            if params["protocolVersion"] != P.PROTOCOL_VERSION:
                raise P.RpcError(P.INVALID_PARAMS, f"this engine speaks protocol version {P.PROTOCOL_VERSION}, not {params['protocolVersion']}",
                                 {"supported": [P.PROTOCOL_VERSION]})
            self.initialized = True
            self.can_ask = bool((params.get("capabilities") or {}).get("permissions"))
            return {"protocolVersion": P.PROTOCOL_VERSION, "serverInfo": {"name": "xenio-code", "version": __version__},
                    "capabilities": {"tools": [t.name for t in TOOLS], "modes": list(MODES), "parallelTools": PARALLEL,
                                     "cancel": True, "resume": True}}
        if not self.initialized:
            raise P.RpcError(NOT_INITIALIZED, "initialize first")
        if method == "models/list":
            return {"default": self.default_model, "models": measured_models()}
        if method == "session/list":
            return {"sessions": self.store.list(Path(params["cwd"]) if params.get("cwd") else None)}
        if method == "session/new":
            cwd = Path(params["cwd"]).expanduser()
            if not cwd.is_dir():
                raise P.RpcError(P.INVALID_PARAMS, f"{cwd} is not a folder")
            mode = params.get("mode") or "default"
            if mode not in MODES:
                raise P.RpcError(P.INVALID_PARAMS, f"mode must be one of {', '.join(MODES)}")
            try:
                session = self.store.new(cwd, params.get("model") or self.default_model, mode)
                agent = self._make(session)
            except ModelError as exc:
                raise P.RpcError(P.INVALID_PARAMS, str(exc)) from None
            self.store.save(session)
            return {"sessionId": session.id, "model": session.model, "mode": session.mode, "memory": agent.note_files}
        if method == "session/load":
            try:
                session = self.store.load(params["sessionId"])
            except (FileNotFoundError, ValueError) as exc:
                raise P.RpcError(P.INVALID_PARAMS, str(exc)) from None
            agent = self._make(session)
            return {"sessionId": session.id, "model": session.model, "mode": session.mode, "cwd": session.cwd,
                    "messages": len(session.messages), "todos": session.todos, "memory": agent.note_files}
        sid = params["sessionId"]
        agent = self._agent(sid)
        if method == "session/prompt":
            running = self.turns.get(sid)
            if running is not None and not running.done():
                raise P.RpcError(P.SERVER_BUSY, "this session is already working: cancel it or wait")
            task = asyncio.ensure_future(agent.run(params["text"]))
            self.turns[sid] = task
            try:
                reason = await asyncio.shield(task)
            except asyncio.CancelledError:
                agent.cancel()
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
                raise
            return {"stopReason": reason, "usage": agent.session.usage}
        if method == "session/cancel":
            agent.cancel()
            task = self.turns.get(sid)
            if task is not None and not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
            return {"cancelled": True}
        if method == "session/set_model":
            if self.turns.get(sid) is not None and not self.turns[sid].done():
                raise P.RpcError(P.SERVER_BUSY, "switch models while the session is idle")
            try:
                seconds = await asyncio.to_thread(agent.set_model, params["model"], True)
            except ModelError as exc:
                raise P.RpcError(P.INVALID_PARAMS, f"not switched: {exc}") from None
            agent.fallbacks = [m for m in self.fallbacks if m != params["model"]]
            return {"model": params["model"], "probeSeconds": seconds}
        if method == "session/set_mode":
            try:
                agent.set_mode(params["mode"])
            except ValueError as exc:
                raise P.RpcError(P.INVALID_PARAMS, str(exc)) from None
            return {"mode": params["mode"]}
        raise P.RpcError(P.METHOD_NOT_FOUND, f"no such method: {method}")


async def serve_stdio(engine: Engine) -> None:
    loop = asyncio.get_running_loop()
    reader = asyncio.StreamReader(limit=16 * 1024 * 1024)
    await loop.connect_read_pipe(lambda: asyncio.StreamReaderProtocol(reader), sys.stdin)
    out = sys.stdout.buffer

    def write(line: str) -> None:
        out.write(line.encode("utf-8"))
        out.flush()
    engine.conn = P.Connection(reader, write, engine.handle)
    await engine.conn.serve()


__all__ = ["Engine", "serve_stdio", "measured_models", "DEFAULT_FALLBACKS"]
