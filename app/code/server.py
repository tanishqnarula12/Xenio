"""XENIO Code's engine over stdio: the one process the terminal UI, the VS Code extension and any ACP-style editor talk to.

Methods (params checked by app/code/protocol.py before anything runs):
  initialize        {protocolVersion, clientInfo?, capabilities?{permissions: bool}} -> versions and what this engine does
  session/new       {cwd, model?, mode?}           -> {sessionId, model, mode, memory}
  session/load      {sessionId}                    -> the session, resumed
  session/list      {cwd?}                         -> recent sessions
  session/prompt    {sessionId, text, images?}     -> {stopReason, usage}; meanwhile session/update notifications stream
                                                     (images: [{name, mime, data: base64}], read by the vision model)
  session/team      {sessionId, request, mode?}    -> {status}: the job runs in XENIO's War Room (app/code/team.py)
  session/cancel    {sessionId}                    -> stops the running turn (also as a notification)
  session/set_model {sessionId, model}             -> switched only after the model passed a real tool-call probe
  session/set_mode  {sessionId, mode}              -> default | accept_edits | plan | auto
  session/checkpoints {sessionId}                  -> your messages that can be gone back to
  session/rewind    {sessionId, index, code?, conversation?} -> back to before that message (your later edits kept)
  models/list       {}                             -> the measured models
  $/cancel          {id}                           -> cancels that request

The engine asks the client ``session/request_permission`` {sessionId, tool, target, summary, args, options} and waits; a
client that did not say it can answer (capabilities.permissions) gets every such call refused: nothing runs unasked.
An editor that says ``applyEdit`` gets ``workspace/applyEdit`` {sessionId, path, text} for every change (it applies it,
so Cmd+Z undoes it there) and answers {applied, reason?}; one that says ``editorTools`` answers ``editor/diagnostics``
{path}, ``editor/definition`` and ``editor/references`` {path, line, symbol}, and XENIO gets those tools.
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
        self.can_edit = False        # the client applies edits itself (workspace/applyEdit): undoable in the editor
        self.editor_tools = False    # the client answers editor/diagnostics, editor/definition, editor/references
        self._pending_args: dict[str, dict] = {}  # session -> the arguments of the call it is about to ask about
        self.agents: dict[str, Agent] = {}
        self.turns: dict[str, asyncio.Task] = {}

    # ---- plumbing ------------------------------------------------------------------------------------------------------

    def _emit(self, sid: str):
        def emit(update: dict) -> None:
            if update.get("kind") == "permission":
                self._pending_args[sid] = {"tool": update.get("tool"), "args": update.get("args") or {}}
            if self.conn is not None:
                self.conn.notify("session/update", {"sessionId": sid, "update": update})
        return emit

    def _ask(self, sid: str):
        async def ask(tool: str, target: str, summary: str) -> str:
            if not self.can_ask or self.conn is None:
                return "deny"
            try:
                pending = self._pending_args.pop(sid, {})
                answer = await self.conn.request("session/request_permission", {
                    "sessionId": sid, "tool": tool, "target": target, "summary": summary,
                    "args": pending.get("args") if pending.get("tool") == tool else {},  # an edit's text: the editor shows the diff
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
        if self.can_edit and self.conn is not None:
            conn = self.conn

            async def writer(path, text: str) -> None:
                done = await conn.request("workspace/applyEdit", {"sessionId": session.id, "path": str(path), "text": text}, timeout=60)
                if not (isinstance(done, dict) and done.get("applied")):
                    from app.code.tools import ToolError

                    raise ToolError(f"the editor did not apply the change: {(done or {}).get('reason', 'refused') if isinstance(done, dict) else 'no answer'}")
            agent.ctx.writer = writer
        if self.editor_tools and self.conn is not None:
            conn = self.conn

            async def client(method: str, params: dict):
                return await conn.request(method, params, timeout=30)
            agent.ctx.client = client
        self.agents[session.id] = agent
        return agent

    # ---- methods -------------------------------------------------------------------------------------------------------

    async def _command(self, agent: Agent, text: str) -> dict:
        return await _command_impl(agent, text)

    async def handle(self, method: str, params: dict, request_id) -> dict:
        if method == "initialize":
            if params["protocolVersion"] != P.PROTOCOL_VERSION:
                raise P.RpcError(P.INVALID_PARAMS, f"this engine speaks protocol version {P.PROTOCOL_VERSION}, not {params['protocolVersion']}",
                                 {"supported": [P.PROTOCOL_VERSION]})
            self.initialized = True
            caps = params.get("capabilities") or {}
            self.can_ask = bool(caps.get("permissions"))
            self.can_edit = bool(caps.get("applyEdit"))
            self.editor_tools = bool(caps.get("editorTools"))
            return {"protocolVersion": P.PROTOCOL_VERSION, "serverInfo": {"name": "xenio-code", "version": __version__},
                    "capabilities": {"tools": [t.name for t in TOOLS] + (["Diagnostics", "Definition", "References"] if self.editor_tools else []),
                                     "modes": list(MODES), "parallelTools": PARALLEL,
                                     "cancel": True, "resume": True}}
        if not self.initialized:
            raise P.RpcError(NOT_INITIALIZED, "initialize first")
        if method == "models/list":
            return {"default": self.default_model, "models": measured_models()}
        if method == "commands/list":
            from app.code import extensions

            cwd = Path(params.get("cwd") or ".").expanduser()
            own = extensions.commands(cwd)
            return {"commands": [{"name": n, "description": d, "source": "built in"} for n, d in BUILT_IN_COMMANDS.items()]
                    + [{"name": f"/{c.name}", "description": c.description, "hint": c.hint, "source": c.source} for c in own.values()]}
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
                    "messages": len(session.messages), "todos": session.todos, "memory": agent.note_files,
                    "shown": session.shown, "context": agent.estimate_tokens(), "window": agent.context_tokens}
        sid = params["sessionId"]
        agent = self._agent(sid)
        if method == "session/prompt":
            running = self.turns.get(sid)
            if running is not None and not running.done():
                raise P.RpcError(P.SERVER_BUSY, "this session is already working: cancel it or wait")
            from app.code import images as images_mod

            try:
                pictures = images_mod.decode(params.get("images") or [])
            except ValueError as exc:
                raise P.RpcError(P.INVALID_PARAMS, str(exc)) from None
            task = asyncio.ensure_future(agent.run(params["text"], pictures))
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
        if method == "session/team":  # Milestone 7: the job goes to XENIO's War Room; progress streams as session/update
            from app.code import team as team_mod

            mode = params.get("mode") or ""
            if mode not in team_mod.MODES:
                raise P.RpcError(P.INVALID_PARAMS, "mode must be change, plan, explain, review or test")
            status = await team_mod.run_job(agent, params["request"], mode, data_dir=self.store.folder.parents[1])
            return {"status": status}
        if method == "session/command":
            return await self._command(agent, params["text"])
        if method == "session/checkpoints":
            cp = agent.checkpoints
            return {"checkpoints": cp.list() if cp is not None else []}
        if method == "session/rewind":
            if self.turns.get(sid) is not None and not self.turns[sid].done():
                raise P.RpcError(P.SERVER_BUSY, "rewind while the session is idle")
            try:
                report = agent.rewind(params["index"], params.get("code", True), params.get("conversation", True))
            except ValueError as exc:
                raise P.RpcError(P.INVALID_PARAMS, str(exc)) from None
            return {"restored": report.restored, "removed": report.removed, "keptYours": report.kept_yours,
                    "conversation": report.conversation, "messages": len(agent.session.messages)}
        if method == "session/set_mode":
            try:
                agent.set_mode(params["mode"])
            except ValueError as exc:
                raise P.RpcError(P.INVALID_PARAMS, str(exc)) from None
            return {"mode": params["mode"]}
        raise P.RpcError(P.METHOD_NOT_FOUND, f"no such method: {method}")


BUILT_IN_COMMANDS = {
    "/model": "choose the model (checked with a real tool call first)", "/mode": "Manual · Accept edits · Plan · Auto",
    "/clear": "start a new session", "/resume": "carry on an earlier session", "/rewind": "go back to before a message",
    "/compact": "summarise the conversation to free context", "/cost": "tokens used this session", "/init": "write XENIO.md for this project",
    "/agents": "the helpers XENIO can hand tasks to", "/team": "hand a job to XENIO's War Room; get one diff back", "/skills": "skills XENIO can load", "/mcp": "MCP servers and their tools",
    "/hooks": "your hooks", "/memory": "the notes XENIO read (XENIO.md…)", "/todos": "the to-do list", "/permissions": "mode, rules, what you allowed",
}


async def _command_impl(agent: Agent, text: str) -> dict:
    """A slash command for an editor: {"reply": text to show} or {"prompt": text to send as your message}."""
    from app.code import extensions
    from app.code.tui import INIT_PROMPT

    name, _, arg = text.strip().partition(" ")
    a = agent
    if name == "/compact":
        busy = a._turn_running
        done = await a.acompact()
        return {"reply": ("XENIO will summarise before its next step." if busy else "Summarised the conversation.") if done
                else "Nothing to summarise yet."}
    if name == "/cost":
        u = a.session.usage
        return {"reply": f"{u.get('prompt_tokens', 0):,} tokens in ({u.get('cached_tokens', 0):,} from the cache), "
                         f"{u.get('completion_tokens', 0):,} out this session ({u.get('reasoning_tokens', 0):,} of them thinking) · "
                         f"~{a.estimate_tokens():,} in the conversation now"}
    if name == "/init":
        return {"prompt": INIT_PROMPT}
    if name == "/agents":
        return {"reply": "\n".join(f"- **{d.name}**: {d.description} ({', '.join(d.tools)})" for d in a.agent_defs.values())}
    if name == "/skills":
        return {"reply": "\n".join(f"- **{k.name}**: {k.description} ({k.source})" for k in a.skills.values())
                         or "No skills. Add `.xenio/skills/<name>/SKILL.md`."}
    if name == "/mcp":
        if not a._mcp_config:
            return {"reply": "No MCP servers. Add `mcpServers` to `.xenio/settings.json` or `~/.xenio/settings.json`."}
        if not a._mcp_started:
            await asyncio.to_thread(a._start_mcp)
        return {"reply": "\n".join(f"- **{srv}**: " + (f"{sum(1 for v in a._mcp_tools.values() if v[0] == srv)} tools" if srv in a._mcp else "not connected")
                                   for srv in a._mcp_config)}
    if name == "/hooks":
        rows = [f"- {ev} `{g['matcher'] or '*'}`: `{h['command']}`" for ev, gs in (a.hooks.config or {}).items() for g in gs for h in g["hooks"]]
        return {"reply": "\n".join(rows) or "No hooks. Add `hooks` to your settings."}
    if name == "/memory":
        return {"reply": ", ".join(a.note_files) or "No XENIO.md, CLAUDE.md or AGENTS.md here (/init writes one)."}
    if name == "/todos":
        return {"reply": "\n".join(f"- {'☒' if t['status'] == 'completed' else '◐' if t['status'] == 'in_progress' else '☐'} {t['content']}" for t in a.ctx.todos)
                         or "No to-do list yet."}
    if name == "/permissions":
        p = a.permissions
        return {"reply": f"Mode: **{p.mode}** · allow: {', '.join(p.rules.allow) or 'none'} · deny: {', '.join(p.rules.deny) or 'none'} · "
                         f"allowed this session: {', '.join(f'{t}({x})' for t, x in p.always) or 'none'}"}
    own = extensions.commands(a.root)
    if name[1:] in own:
        return {"prompt": extensions.expand(own[name[1:]], arg.strip())}
    return {"reply": f"No such command: {name}"}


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
