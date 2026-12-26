"""``xenio code``: the interactive terminal, built to feel like Claude Code (in XENIO's own look).

  * A welcome box: you, XENIO's orb, the model, the folder, tips, your recent sessions.
  * The input between two lines; under it "? for shortcuts" and the mode (Shift+Tab: ask -> accept edits -> plan).
  * While it works: a live line "✻ Thinking… (12s · ↓ 1.2k tokens · esc to interrupt)", the answer streaming as Markdown,
    each tool call as a card (``⏺ Update(calc.py)``) with a one-line summary under it and, for a change, a numbered diff.
  * Questions as boxes with options (↑/↓ or the number, Enter): "Yes" / "Yes, allow all edits this session" /
    "No, and tell XENIO what to do differently (esc)", which stops the turn so you can say what you want instead.
    Only a deliberate choice counts: keys waiting when the question appears, and any in its first moment, are dropped.
  * Pickers for /model and /resume. ? shows the shortcuts. \\ + Enter (or Alt+Enter) starts a new line. Ctrl+C twice exits.

All input goes through ``io`` (``read_line``, ``keys``), so the whole interface is tested with a scripted one.
"""

from __future__ import annotations

import asyncio
import contextlib
import random
import time
from pathlib import Path

from rich.console import Console, Group
from rich.live import Live
from rich.markdown import Markdown
from rich.text import Text

from app.code import render
from app.code.loop import Agent
from app.code.models import ModelError
from app.code.permissions import MODES
from app.code.sessions import SessionStore
from app.code.tools import BY_NAME

COMMANDS = {
    "/help": "commands and shortcuts", "/model": "choose the model (checked with a real tool call first)", "/mode": "Manual | Accept edits | Plan | Auto",
    "/clear": "start a new session", "/compact": "summarise the conversation to free context", "/cost": "tokens used",
    "/resume": "carry on an earlier session", "/sessions": "recent sessions here", "/todos": "the to-do list",
    "/memory": "the notes XENIO read (XENIO.md…)", "/permissions": "mode, rules, what you allowed", "/agents": "the helpers",
    "/hooks": "your hooks", "/mcp": "MCP servers and their tools", "/skills": "skills XENIO can load",
    "/rewind": "go back to before a message: code, conversation or both (or Esc twice)", "/bashes": "background commands",
    "/init": "write XENIO.md for this project", "/team": "hand a job to XENIO's War Room; get one diff back", "/exit": "leave",
}
INIT_PROMPT = ("Explore this repository and write XENIO.md at its root, for a coding agent working here later: how to install, "
               "run, test and lint it (the exact commands you can find), the layout of the code, and conventions you can see. "
               "Short and factual; nothing you did not see. If XENIO.md exists, improve it instead and keep any section called "
               "'Your notes' exactly as it is.")
YES, ALWAYS, NO = "allow_once", "allow_always", "deny"
SETTLE = 0.25           # seconds after a question appears in which no key counts as its answer
EXIT_WINDOW = 2.0       # Ctrl+C twice within this, at the prompt, leaves


class Tui:
    def __init__(self, console: Console, store: SessionStore, io, *, model: str, mode: str = "default", cwd: Path,
                 agent_factory=Agent, agent_kwargs: dict | None = None, resume: str = "", cont: bool = False, settings=None,
                 home: Path | None = None):
        self.console = console
        self.store = store
        self.io = io
        self.cwd = Path(cwd).resolve()
        self._factory = agent_factory
        self._kw = dict(agent_kwargs or {})
        self._answers: asyncio.Queue = asyncio.Queue()
        self._asking = False
        self._live: Live | None = None
        self._buf = ""
        self._args: dict[str, dict] = {}         # tool call id -> its arguments, for the summary under its card
        self._shown_diff: set[str] = set()       # calls whose diff was already shown in their question
        self._pending: dict = {}
        self._turn_task: asyncio.Task | None = None
        self._started = 0.0
        self._verb = "Thinking"
        self._tokens = 0
        self._live_chars = self._out_tokens = self._turn_base = 0
        self._last_ctrl_c = 0.0
        self.prefill = ""  # put back in the input after /rewind, to edit and send again
        self.pasted: dict[str, object] = {}  # "[Image #1]" -> images.Attached, from Ctrl+V
        self.settings = settings
        self.home = home
        from app.code import extensions

        self.custom = extensions.commands(self.cwd, home)
        session = (store.load(resume) if resume else (store.latest(self.cwd) if cont else None)) or store.new(self.cwd, model, mode)
        self.agent = self._make(session)

    def _make(self, session) -> Agent:
        return self._factory(session, self.store, self._ask, self._on_event, **self._kw)

    # ---- the session -----------------------------------------------------------------------------------------------------

    async def run(self) -> int:
        a = self.agent
        recent = [s for s in self.store.list(self.cwd, 4) if s["id"] != a.session.id]
        name = render.first_name()

        self.console.print(render.welcome(name, a.session.model, a.permissions.mode, str(self.cwd), bool(a.note_files), recent))
        if a.session.messages:
            self.console.print(Text(f"  ⎿  Resumed: {len(a.session.messages)} messages", style="dim"))
        for problem in getattr(self.settings, "problems", []) or []:
            self.console.print(Text(f"  ⎿  Settings: {problem}", style="yellow"))
        if self.settings is not None and self.settings.needs_trust:
            await self._ask_trust()
        while True:
            try:
                line = await self.io.read_line(self)
            except EOFError:
                return 0
            except KeyboardInterrupt:
                if time.monotonic() - self._last_ctrl_c < EXIT_WINDOW:
                    return 0
                self._last_ctrl_c = time.monotonic()
                self.console.print(Text("  Press Ctrl+C again to exit", style="dim"))
                continue
            if line is None:
                return 0
            self._last_ctrl_c = 0.0  # you typed something: Ctrl+C counts from one again
            line = line.strip()
            if not line:
                continue
            if line == "?":
                self.console.print(render.shortcuts())
                continue
            if line.startswith("/"):
                if await self.command(line) == "exit":
                    return 0
                continue
            await self.turn(line)

    def status(self) -> str:
        a = self.agent
        u = a.session.usage
        fresh = u.get("prompt_tokens", 0) - u.get("cached_tokens", 0) + u.get("completion_tokens", 0)
        return f" {a.session.model} · {a.permissions.mode} · {fresh:,} new tokens ({u.get('cached_tokens', 0):,} cached) · ~{a.estimate_tokens():,} in context "

    def footer(self) -> tuple[str, str]:
        """(left, right) under the input: the shortcut hint and the mode."""
        m = self.agent.permissions.mode
        right = {"default": "", "accept_edits": "⏵⏵ accept edits on (shift+tab to cycle)", "plan": "⏸ plan mode on (shift+tab to cycle)",
                 "auto": "⏵⏵ auto mode on (shift+tab to cycle)"}[m]
        return "? for shortcuts", right

    def cycle_mode(self) -> str:
        i = MODES.index(self.agent.permissions.mode)
        self.agent.set_mode(MODES[(i + 1) % len(MODES)])
        return self.agent.permissions.mode

    # ---- one turn --------------------------------------------------------------------------------------------------------

    def paste_image(self) -> str:
        """Ctrl+V: the clipboard's image (a screenshot), kept for the next message; its placeholder, or "" if none."""
        from app.code import images

        data = clipboard_image()
        if not data:
            return ""
        tag = f"[Image #{len(self.pasted) + 1}]"
        self.pasted[tag] = images.Attached(tag.strip("[]"), "image/png", data)
        return tag

    def attached_images(self, text: str) -> list:
        """The images for this message: pasted ones whose [Image #n] is still in it, and @image.png mentions."""
        from app.code import images

        out = [img for tag, img in self.pasted.items() if tag in text]
        for path in render.mentions(text):
            kind = IMAGE_KINDS.get(Path(path).suffix.lower())
            if not kind:
                continue
            try:
                full = self.agent.permissions.inside(path)
            except ValueError:
                continue
            if full.is_file() and full.stat().st_size <= images.MAX_BYTES:
                out.append(images.Attached(full.name, kind, full.read_bytes()))
        self.pasted = {}
        return out

    async def with_mentions(self, text: str) -> str:
        """Each @path that is a file in the project is read (through the Read tool, so it counts as read) and attached."""
        out = text
        for path in render.mentions(text):
            if Path(path).suffix.lower() in IMAGE_KINDS:
                continue  # an image: read by the vision model (attached_images)
            try:
                full = self.agent.permissions.inside(path)
            except ValueError:
                continue
            if not full.is_file():
                continue
            verdict = self.agent.permissions.decide("Read", "read", path)
            if verdict.outcome != "allow":
                self.console.print(Text(f"  @{path} not attached: {verdict.reason}", style="yellow"))
                continue
            body = await BY_NAME["Read"].run({"path": path}, self.agent.ctx)
            out += f"\n\n<file path=\"{path}\">\n{body[:render.MENTION_CHARS]}\n</file>"
            self.console.print(Text("⏺ ", style=render.ACCENT2) + Text(f"Read({path})", style="bold"))
            self.console.print(Text(f"  ⎿  {render.summarize('Read', {'path': path}, body, True)}", style="dim"))
        return out

    def _view(self):
        parts = []
        if self._buf.strip():
            parts.append(Markdown(self._buf))
        parts.append(render.working(self._verb, time.monotonic() - self._started, self._tokens, int(time.monotonic() * 8)))
        return Group(*parts)

    def _start_live(self) -> None:
        if self._live is None:
            self._live = Live(get_renderable=self._view, console=self.console, refresh_per_second=10, transient=True)
            self._live.start()

    def _stop_live(self) -> None:
        if self._live is not None:
            self._live.stop()
            self._live = None

    def _commit(self) -> None:
        """What has streamed so far, printed for good above the working line."""
        text, self._buf = self._buf, ""
        if text.strip():
            self.console.print(Markdown(text))

    async def turn(self, text: str, job=None) -> str:
        """One turn: your message to the agent, or ``job`` (a coroutine, e.g. /team's War Room run) with the same
        working line, Esc to stop and questions."""
        pictures = [] if job is not None else self.attached_images(text)
        message = text if job is not None else await self.with_mentions(text)
        self._buf, self._started, self._tokens = "", time.monotonic(), 0
        self._live_chars, self._out_tokens = 0, 0
        self._turn_base = int((getattr(self.agent, "session", None) and self.agent.session.usage or {}).get("completion_tokens", 0))
        self._verb = random.choice(render.VERBS)
        reason = "cancelled"
        async with self.io.keys() as keys:
            self._start_live()
            task = asyncio.ensure_future(job if job is not None else self.agent.run(message, pictures) if pictures else self.agent.run(message))
            self._turn_task = task
            watcher = asyncio.ensure_future(self._watch(keys, task))
            try:
                reason = await task
            except asyncio.CancelledError:
                reason = "cancelled"
            finally:
                watcher.cancel()
                await asyncio.gather(watcher, return_exceptions=True)
                self._stop_live()
                self._commit()
                self._turn_task = None
        if reason == "cancelled":
            self.console.print(Text("  ⎿  Interrupted · tell XENIO what to do instead", style="#fca5a5"))
        elif reason == "max_steps":
            self.console.print(Text("  ⎿  Paused after many steps: say 'go on' to continue", style="yellow"))
        return reason

    async def _watch(self, keys, task: asyncio.Task) -> None:
        """Keys while a turn runs: an answer to a question, or Esc / Ctrl+C to stop."""
        while True:
            key = await keys.get()
            if self._asking:
                self._answers.put_nowait(key)
            elif key in ("escape", "c-c"):
                self.agent.cancel()
                task.cancel()
                return

    # ---- what the agent does while it works -------------------------------------------------------------------------

    def _on_event(self, ev: dict) -> None:
        kind = ev.get("kind")
        if kind == "text":
            self._buf += ev["text"]
            self._live_chars += len(ev["text"])
            self._tokens = self._out_tokens + self._live_chars // 4
            return
        if kind == "thinking":  # its reasoning, counted live (the ↓ tokens of the working line, as in Claude Code)
            self._live_chars += int(ev.get("chars") or 0)
            self._tokens = self._out_tokens + self._live_chars // 4
            return
        if kind == "usage":  # the real count at the end of each step: what it wrote this turn, thinking included
            u = ev.get("usage") or {}
            self._out_tokens = max(0, int(u.get("completion_tokens", 0)) - self._turn_base)
            self._live_chars = 0
            self._tokens = self._out_tokens
            return
        if kind == "preview":  # a live preview: the address, to open in your browser (Cmd+click)
            self._commit()
            url = str(ev.get("url", ""))
            self.console.print(Text(f"  ⎿  Live preview of {ev.get('target', '')}: ", style="dim") + Text(url, style=f"link {url}")
                               + Text("  (reloads by itself)", style="dim"))
            return
        if kind == "image_preview":  # a Screenshot: the file, and the picture itself where the terminal can draw one
            self._commit()
            self.console.print(Text(f"  ⎿  Screenshot of {ev.get('target', '')} · {ev.get('width')}×{ev.get('height')}: ", style="dim")
                               + Text(str(ev.get("path", "")), style=f"link file://{ev.get('path', '')}"))
            inline = render.inline_image(str(ev.get("path", "")))
            if inline:
                was_live = self._live is not None
                self._stop_live()  # the spinner redraws over raw output: pause it while the picture is written
                self.console.file.write(inline)
                self.console.file.flush()
                if was_live:
                    self._start_live()
            return
        if kind == "thought":
            self._commit()
            n = int(ev.get("tokens") or 0)
            self.console.print(Text(f"∴ Thought for {max(1, round(ev.get('seconds') or 0))}s" + (f" · {n:,} tokens" if n else ""), style="dim italic"))
            return
        self._commit()
        p = self.console.print
        if ev.get("agent") and kind in ("tool_start", "tool_end"):  # a helper's step, under its card
            if kind == "tool_start":
                p(Text("    ↳ ", style="dim") + Text(f"{ev['agent']} ", style=render.ACCENT) + Text(render.tool_title(ev["tool"], ev.get("args") or {}), style="dim"))
            return
        if kind == "task_start":
            p(Text("⏺ ", style=render.ACCENT) + Text(f"Task({ev.get('description', '')})", style="bold") + Text(f"  {ev['agent']}", style="dim"))
        elif kind == "task_end":
            how = "Done" if ev.get("ok") else {"timeout": "Timed out", "max_steps": "Out of steps", "cancelled": "Stopped"}.get(ev.get("reason"), "Incomplete")
            p(Text(f"  ⎿  {ev['agent']} {how.lower()} · {ev.get('steps', 0)} steps · {ev.get('seconds', 0)}s", style="dim" if ev.get("ok") else "yellow"))
        elif kind == "plan":
            pass  # shown in its question box
        elif kind == "team_start":
            p(Text("⏺ ", style=render.ACCENT) + Text("War Room", style="bold") + Text(f"({ev.get('request', '')[:90]})"))
        elif kind == "team_event":
            p(Text(f"  ⎿  {ev.get('text', '')}", style="dim"))
        elif kind == "team_end":
            ok = ev.get("status") == "done"
            p(Text(f"  ⎿  {ev.get('outcome') or ev.get('status')}", style="green" if ok else "yellow"))
            if ev.get("answer"):
                p(Markdown(ev["answer"]))
            if ev.get("diff"):
                lines = ev["diff"].splitlines()
                p(render.diff_text(lines, 80))
                if len(lines) > 80 or ev.get("more"):
                    p(Text(f"  … the whole diff is in Mission Control (run {ev.get('run')})", style="dim"))
        elif kind == "team_applied":
            p(Text(f"  ⎿  Applied {len(ev.get('files') or [])} file(s) to your working tree (not committed)", style="green"))
        elif kind == "image_reading":
            p(Text("⏺ ", style=render.ACCENT2) + Text(f"Look({ev.get('name')})", style="bold"))
        elif kind == "image_read":
            p(Text(f"  ⎿  Read the image · {ev.get('seconds', 0)}s", style="dim"))
        elif kind == "tool_start":
            self._args[ev["id"]] = ev.get("args") or {}
            colour = render.ACCENT2 if ev["tool"] in ("Read", "Grep", "Glob") else "#86efac"
            p(Text("⏺ ", style=colour) + Text(render.tool_title(ev["tool"], ev.get("args") or {}), style="bold"))
        elif kind == "tool_end":
            args = self._args.pop(ev.get("id"), None)
            ok = bool(ev.get("ok"))
            if args is None or ev.get("seconds") is None:  # refused before it ran: it never had a card
                p(Text("⏺ ", style="#fca5a5") + Text(f"{render.NAMES.get(ev['tool'], ev['tool'])}({ev.get('target', '')})", style="bold"))
                args = args or {}
            summary = render.summarize(ev["tool"], args, ev.get("output") or ev.get("summary") or "", ok)
            p(Text(f"  ⎿  {summary.replace(str(self.agent.root) + '/', '')}", style="dim" if ok else "#fca5a5"))
            if ok and ev["tool"] in ("Edit", "MultiEdit", "Write") and ev.get("id") not in self._shown_diff:
                diff = render.change_preview(ev["tool"], args, self.agent.root, after=True)
                if diff is not None:
                    p(diff)
        elif kind == "permission":
            self._args.setdefault(ev.get("id") or "", ev.get("args") or {})
            self._pending = ev
        elif kind == "todos":
            p(Text("⏺ ", style="#86efac") + Text("Update Todos", style="bold"))
            p(render.todo_text(ev["todos"]))
        elif kind == "compacted":
            how = "Old tool results cleared" if ev.get("how") == "cleared" else "Conversation summarised"
            p(Text(f"  ⎿  {how}: ~{ev['before_tokens']:,} → ~{ev['after_tokens']:,} tokens", style="dim"))
        elif kind == "model_switched":
            p(Text(f"  ⎿  The model was refused ({ev.get('why', '')[:80]}); switched to {ev['model']}", style="yellow"))
        elif kind == "error":
            p(Text(f"  ⎿  {ev.get('text')}", style="#fca5a5"))
        elif kind == "notice":
            p(Text(f"  ⎿  {ev.get('text')}", style="yellow"))

    # ---- choices: questions and pickers -----------------------------------------------------------------------------

    async def choose(self, draw, count: int, next_key, cancel: int | None, settle: float = SETTLE) -> int | None:
        """↑/↓ (or k/j) to move, the number to pick at once, Enter to pick, Esc for ``cancel``. ``draw(selected)`` makes
        the box. Keys already waiting, and any in the first moment, are dropped: only a deliberate choice counts."""
        selected = 0
        live = Live(draw(selected), console=self.console, refresh_per_second=20, transient=True)
        live.start()
        shown = time.monotonic()
        try:
            while True:
                key = await next_key()
                if time.monotonic() - shown < settle:
                    continue
                if key in ("up", "k") and selected > 0:
                    selected -= 1
                elif key in ("down", "j") and selected < count - 1:
                    selected += 1
                elif key.isdigit() and 1 <= int(key) <= count:
                    selected = int(key) - 1
                    break
                elif key in ("c-m", "enter", "c-j"):
                    break
                elif key in ("y", "Y") and cancel is not None:  # questions: y = the first option, n = the "no" one
                    selected = 0
                    break
                elif key in ("n", "N") and cancel is not None:
                    selected = cancel
                    break
                elif key in ("escape", "c-c"):
                    if cancel is None:
                        return None
                    selected = cancel
                    break
                live.update(draw(selected))
        finally:
            live.stop()
        return selected

    async def _ask(self, tool: str, target: str, summary: str) -> str:
        self._stop_live()
        self._commit()
        ev = self._pending or {}
        args = ev.get("args") if ev.get("tool") == tool else {}
        rel = target.replace(str(self.agent.root) + "/", "")
        if tool in ("Edit", "MultiEdit", "Write"):
            exists = (self.agent.root / rel).exists()
            title = "Edit file" if exists else "Create file"
            diff = render.change_preview(tool, args or {}, self.agent.root)
            body = Group(Text(rel, style="bold"), diff) if diff is not None else Text(rel, style="bold")
            prompt = f"Do you want to {'make this edit to' if exists else 'create'} {Path(rel).name}?"
            options = ["Yes", "Yes, allow all edits during this session (shift+tab)", "No, and tell XENIO what to do differently (esc)"]
            self._shown_diff.add(ev.get("id") or "")
        elif tool == "Team":
            title, body = "The War Room's plan", Markdown(summary)
            prompt = "Should the War Room's team go ahead?"
            options = ["Yes, go ahead", "No, cancel the run"]
        elif tool == "TeamApply":
            title, body = "The War Room finished", Text(summary, style="bold")
            prompt = "Apply its changes to your files? (XENIO asks you to confirm too, on the orb)"
            options = ["Yes, apply them", "No, leave them in the War Room"]
        elif tool == "ExitPlanMode":
            title, body = "Ready to code?", Markdown(summary)
            prompt = "Here is XENIO's plan. Would you like to proceed?"
            options = ["Yes, and auto-accept edits", "Yes, and manually approve edits", "No, keep planning"]
        else:
            title = "Bash command" if tool == "Bash" else tool
            body = Text(target, style="bold")
            prompt = "Do you want to proceed?"
            again = "for this site" if tool == "WebFetch" else "for this command"
            if tool == "WebFetch":
                title, body = "Read a web page", Text(f"{target.removeprefix('domain:')}", style="bold")
            options = ["Yes", f"Yes, and don't ask again {again} this session", "No, and tell XENIO what to do differently (esc)"]
        while not self._answers.empty():
            self._answers.get_nowait()
        self._asking = True
        try:
            picked = await self.choose(lambda s: render.question(title, body, prompt, options, s), len(options), self._answers.get,
                                       cancel=len(options) - 1)
        finally:
            self._asking = False
        self.console.print(render.question(title, body, prompt, options, picked or 0, chosen=picked))
        if tool == "ExitPlanMode":
            answer = {0: ALWAYS, 1: YES}.get(picked, NO)
        elif tool in ("Team", "TeamApply"):  # two choices: yes or no
            answer = YES if picked == 0 else NO
        elif picked == 0:
            answer = YES
        elif picked == 1:
            if tool in ("Edit", "MultiEdit", "Write"):
                self.agent.set_mode("accept_edits")
                answer = YES
            else:
                answer = ALWAYS
        else:
            answer = NO
            if self._turn_task is not None:  # "No, and tell XENIO what to do differently": the turn stops for you
                self.agent.cancel()
                asyncio.get_running_loop().call_soon(self._turn_task.cancel)
        if self._turn_task is not None and answer != NO:
            self._start_live()
        return answer

    async def rewind(self) -> None:
        """Back to before one of your messages: the code (only files still as XENIO left them), the conversation, or both."""
        cp = self.agent.checkpoints
        turns = list(reversed(cp.list())) if cp is not None else []
        if not turns:
            self.console.print(Text("  ⎿  Nothing to go back to yet", style="dim"))
            return
        rows = [f"{render.ago(t['at']):>8}  {t['prompt'][:64] or '(empty)'}  " + (f"({len(t['files'])} file{'s' if len(t['files']) != 1 else ''})" if t["files"] else "(no file changes)")
                for t in turns]
        picked = await self._pick("Rewind: go back to before…", rows)
        if picked is None:
            return
        turn = turns[picked]
        options = ["Restore code and conversation", "Restore conversation only", "Restore code only", "Never mind"]
        async with self.io.keys() as keys:
            how = await self.choose(lambda sel: render.question("Rewind", Text(turn["prompt"][:200], style="bold"),
                                                              "What should go back?", options, sel), 4, keys.get, cancel=3, settle=0.0)
        if how in (None, 3):
            self.console.print(Text("  ⎿  Nothing changed", style="dim"))
            return
        report = self.agent.rewind(turn["index"], code=how in (0, 2), conversation=how in (0, 1))
        for f in report.restored:
            self.console.print(Text(f"  ⎿  Restored {f}", style="green"))
        for f in report.removed:
            self.console.print(Text(f"  ⎿  Removed {f} (XENIO had created it)", style="green"))
        for f in report.kept_yours:
            self.console.print(Text(f"  ⎿  Kept {f}: it changed after XENIO left it, so it is yours now", style="yellow"))
        if how in (0, 2) and not (report.restored or report.removed or report.kept_yours):
            self.console.print(Text("  ⎿  No files to restore (changes made by commands are not tracked)", style="dim"))
        if report.conversation:
            self.prefill = turn["prompt"]
            self.console.print(Text(f"  ⎿  Conversation back to before that message ({report.messages_now} messages); it is in the input to edit", style="dim"))

    async def _ask_trust(self) -> None:
        from app.code import settings as settings_mod

        asked = self.settings.untrusted
        body = Text("\n".join("• " + line for line in settings_mod.describe_untrusted(asked)))
        options = ["Yes, trust this folder (asked again if these change)", "No, ignore them this time"]
        async with self.io.keys() as keys:
            picked = await self.choose(lambda sel: render.question("Do you trust this folder?", body,
                                                                 "Its settings want to:", options, sel), 2, keys.get, cancel=1, settle=0.0)
        self.console.print(render.question("Do you trust this folder?", body, "Its settings want to:", options, picked or 0, chosen=picked))
        if picked == 0:
            settings_mod.trust(self.cwd, self.settings.fingerprint, self.home or Path.home())
            settings_mod.apply_project(self.settings, asked)
            session = self.agent.session
            if self.settings.mode and not session.messages:
                session.mode = self.settings.mode
            self.agent = self._make(session)
            self.console.print(Text("  ⎿  Trusted: its hooks, MCP servers and rules apply", style="green"))
        else:
            self.console.print(Text("  ⎿  Ignored: its hooks, MCP servers and allow rules are off this session", style="dim"))

    # ---- slash commands --------------------------------------------------------------------------------------------------

    async def _pick(self, title: str, rows: list[str]) -> int | None:
        async with self.io.keys() as keys:
            return await self.choose(lambda s: render.picker(title, rows, s), len(rows), keys.get, cancel=None, settle=0.0)

    async def command(self, line: str) -> str:
        name, _, arg = line.partition(" ")
        arg = arg.strip()
        a = self.agent
        say = lambda text, style="": self.console.print(Text(text, style=style))  # noqa: E731
        if name in ("/exit", "/quit"):
            return "exit"
        if name == "/help":
            for cmd, what in COMMANDS.items():
                say(f"  {cmd:13s} {what}")
            for c in self.custom.values():
                say(f"  /{c.name:12s} {c.description}" + (f"  {c.hint}" if c.hint else "") + f"  ({c.source})", "cyan")
            self.console.print(render.shortcuts())
        elif name == "/model":
            from app.code.server import measured_models

            models = measured_models()
            if arg:
                target = models[int(arg) - 1]["id"] if arg.isdigit() and 0 < int(arg) <= len(models) else arg
            else:
                rows = [f"{'●' if m['id'] == a.session.model else ' '} {m['id']:46s} {('~' + str(m['seconds']) + 's') if m['seconds'] else '':7s} {m['note']}"
                        for m in models]
                picked = await self._pick("Select model", rows)
                if picked is None:
                    say("  ⎿  Kept " + a.session.model, "dim")
                    return ""
                target = models[picked]["id"]
            if target == a.session.model:
                say(f"  ⎿  Already using {target}", "dim")
                return ""
            say(f"  ⎿  Checking {target} with a real tool call…", "dim")
            try:
                seconds = await asyncio.to_thread(a.set_model, target, True)
                say(f"  ⎿  Now using {target} (a tool call took {seconds}s)", "green")
            except ModelError as exc:
                say(f"  ⎿  Not switched: {exc}", "#fca5a5")
        elif name == "/mode":
            from app.code.permissions import MODE_INFO

            try:
                if arg:
                    a.set_mode({"manual": "default", "accept": "accept_edits", "accept-edits": "accept_edits"}.get(arg.lower(), arg.lower()))
                else:
                    async with self.io.keys() as keys:
                        picked = await self.choose(lambda sel: render.mode_picker(a.permissions.mode, sel), len(MODES), keys.get,
                                                   cancel=None, settle=0.0)
                    if picked is None:
                        say(f"  ⎿  Kept {MODE_INFO[a.permissions.mode][0]}", "dim")
                        return ""
                    a.set_mode(MODES[picked])
                label, what = MODE_INFO[a.permissions.mode]
                say(f"  ⎿  Mode: {label} · {what}", "green")
            except ValueError as exc:
                say(f"  ⎿  {exc}", "#fca5a5")
        elif name == "/clear":
            self.agent = self._make(self.store.new(self.cwd, a.session.model, a.permissions.mode))
            say(f"  ⎿  New session {self.agent.session.id}", "dim")
        elif name == "/compact":
            say("  ⎿  Summarised" if await a.acompact() else "  ⎿  Nothing to summarise yet", "dim")
        elif name == "/cost":
            u = a.session.usage
            cached = u.get("cached_tokens", 0)
            say(f"  ⎿  {u.get('prompt_tokens', 0):,} tokens in ({cached:,} of them from the cache, which is cheap and fast), "
                f"{u.get('completion_tokens', 0):,} out this session · ~{a.estimate_tokens():,} in the conversation now")
        elif name in ("/resume", "/sessions"):
            found = [s for s in self.store.list(self.cwd, 30) if s["id"] != a.session.id]
            if name == "/resume" and arg:
                target = arg
            elif not found:
                say("  ⎿  No earlier sessions here", "dim")
                return ""
            elif name == "/sessions":
                for s in found:
                    say(f"  {render.ago(s['updated']):>8}  {s['title'][:60]}  ({s['messages']} messages)  {s['id']}")
                return ""
            else:
                picked = await self._pick("Resume a session", [f"{render.ago(s['updated']):>8}  {s['title'][:56]}  ({s['messages']} messages)" for s in found])
                if picked is None:
                    return ""
                target = found[picked]["id"]
            try:
                self.agent = self._make(self.store.load(target))
                say(f"  ⎿  Resumed {target}: {len(self.agent.session.messages)} messages", "green")
            except (FileNotFoundError, ValueError) as exc:
                say(f"  ⎿  {exc}", "#fca5a5")
        elif name == "/todos":
            self.console.print(render.todo_text(a.ctx.todos) if a.ctx.todos else Text("  ⎿  No to-do list yet", style="dim"))
        elif name == "/memory":
            say("  ⎿  " + (", ".join(a.note_files) if a.note_files else "No XENIO.md, CLAUDE.md or AGENTS.md here (/init writes one)"))
        elif name == "/permissions":
            say(f"  mode: {a.permissions.mode}")
            say(f"  allow: {', '.join(a.permissions.rules.allow) or '(none)'}   deny: {', '.join(a.permissions.rules.deny) or '(none)'}")
            say(f"  allowed for this session: {', '.join(f'{t}({x})' for t, x in a.permissions.always) or '(none)'}")
        elif name == "/agents":
            for d in a.agent_defs.values():
                say(f"  {d.name:10s} {d.description}")
                say(f"             tools: {', '.join(d.tools)} · {d.max_steps} steps · {int(d.timeout)}s · {d.context:,} tokens · {d.source}", "dim")
            say("  your own: .xenio/agents/<name>.md (name, description, tools, model, max_steps, timeout, context; the body = instructions)", "dim")
        elif name == "/hooks":
            hooks = getattr(a.hooks, "config", {}) or {}
            if not hooks:
                say("  ⎿  No hooks. Add them in ~/.xenio/settings.json or .xenio/settings.json (\"hooks\": {\"PostToolUse\": …})", "dim")
            for ev, groups in hooks.items():
                for g in groups:
                    for h in g["hooks"]:
                        say(f"  {ev:16s} {g['matcher'] or '*':14s} {h['command'][:70]}  ({g.get('source', '')})")
        elif name == "/mcp":
            if not a._mcp_config:
                say("  ⎿  No MCP servers. Add them in settings: \"mcpServers\": {\"name\": {\"command\": …} or {\"url\": …}}", "dim")
            else:
                if not a._mcp_started:
                    await asyncio.to_thread(a._start_mcp)
                for srv in a._mcp_config:
                    n = sum(1 for (sv, _t, _s) in a._mcp_tools.values() if sv == srv)
                    say(f"  {srv:16s} {'connected · ' + str(n) + ' tools' if srv in a._mcp else 'not connected'}")
        elif name == "/skills":
            if not a.skills:
                say("  ⎿  No skills. Add .xenio/skills/<name>/SKILL.md (front matter: name, description)", "dim")
            for sk in a.skills.values():
                say(f"  {sk.name:18s} {sk.description[:80]}  ({sk.source})")
        elif name == "/rewind":
            await self.rewind()
        elif name == "/bashes":
            jobs = a.ctx.background
            if not jobs:
                say("  ⎿  No background commands", "dim")
            for jid, job in jobs.items():
                code = job["proc"].poll()
                say(f"  {jid:5s} {'running' if code is None else f'exit {code}':10s} {job['command'][:80]}")
        elif name == "/init":
            await self.turn(INIT_PROMPT)
        elif name == "/team":
            from app.code import team as team_mod

            mode, _, job = arg.partition(" ") if arg.split(" ")[0] in ("plan", "review", "explain", "test") else ("", "", arg)
            if not job.strip():
                say("  ⎿  /team <the job>  ·  /team plan|review|explain|test <the job>: XENIO's War Room does it in its own copy", "dim")
            else:
                await self.turn(job, job=team_mod.run_job(a, job, mode))
        elif name[1:] in self.custom:
            from app.code import extensions

            cmd = self.custom[name[1:]]
            self.console.print(Text(f"  ⎿  /{cmd.name}" + (f" {arg}" if arg else "") + f"  ({cmd.source})", style="dim"))
            await self.turn(extensions.expand(cmd, arg))
        else:
            say(f"  ⎿  No such command: {name} (/help)", "#fca5a5")
        return ""


# ---- the real terminal ---------------------------------------------------------------------------------------------------


class _RealKeys:
    """Raw keys while a turn runs or a picker is open. A lone Esc byte is flushed after a moment: the reader would otherwise
    wait for a second key to tell it from an arrow-key sequence (measured: Esc did nothing until the next key)."""

    def __init__(self):
        from prompt_toolkit.input import create_input

        self.inp = create_input()
        self.queue: asyncio.Queue = asyncio.Queue()
        self._stack = contextlib.ExitStack()
        self._flush = None

    async def __aenter__(self):
        self._loop = asyncio.get_running_loop()
        self._stack.enter_context(self.inp.raw_mode())
        self._stack.enter_context(self.inp.attach(self._read))
        return self

    def _put(self, presses) -> None:
        for press in presses:
            key = press.key
            self.queue.put_nowait(key if isinstance(key, str) and len(key) == 1 else getattr(key, "value", str(key)))

    def _read(self) -> None:
        self._put(self.inp.read_keys())
        if self._flush is not None:
            self._flush.cancel()
        self._flush = self._loop.call_later(0.05, lambda: self._put(self.inp.flush_keys()))

    async def __aexit__(self, *exc):
        if self._flush is not None:
            self._flush.cancel()
        self._stack.close()

    async def get(self) -> str:
        return await self.queue.get()


IMAGE_KINDS = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp"}


def clipboard_image() -> bytes:
    """The clipboard's picture as PNG bytes, or b"" when it holds none (or, on Linux, neither wl-paste nor xclip is there)."""
    import base64
    import re
    import subprocess
    import sys

    if sys.platform == "win32":
        script = ("Add-Type -AssemblyName System.Windows.Forms,System.Drawing; $i = [Windows.Forms.Clipboard]::GetImage(); if ($i) { $m = New-Object IO.MemoryStream; "
                  "$i.Save($m, [Drawing.Imaging.ImageFormat]::Png); [Convert]::ToBase64String($m.ToArray()) }")
        try:
            got = subprocess.run(["powershell", "-NoProfile", "-STA", "-Command", script], capture_output=True, text=True, timeout=10, stdin=subprocess.DEVNULL)
            return base64.b64decode(got.stdout.strip() or "")
        except (OSError, ValueError, subprocess.SubprocessError):
            return b""
    if sys.platform != "darwin":
        for command in (["wl-paste", "--no-newline", "--type", "image/png"], ["xclip", "-selection", "clipboard", "-target", "image/png", "-out"]):
            try:
                got = subprocess.run(command, capture_output=True, timeout=5, stdin=subprocess.DEVNULL)
            except (OSError, subprocess.SubprocessError):
                continue
            if got.returncode == 0 and got.stdout.startswith(b"\x89PNG"):
                return got.stdout
        return b""
    try:
        done = subprocess.run(["/usr/bin/osascript", "-e", "the clipboard as «class PNGf»"], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return b""
    m = re.search(r"«data PNGf([0-9A-Fa-f]+)»", done.stdout or "")
    return bytes.fromhex(m.group(1)) if m and done.returncode == 0 else b""


class TerminalIO:
    def __init__(self, history: Path, console: Console):
        from prompt_toolkit import PromptSession
        from prompt_toolkit.history import FileHistory

        history.parent.mkdir(parents=True, exist_ok=True)
        self.session = PromptSession(history=FileHistory(str(history)))
        self.console = console
        self._files: list[str] | None = None

    def keys(self):
        return _RealKeys()

    async def read_line(self, tui: Tui) -> str:
        from prompt_toolkit.completion import Completer, Completion
        from prompt_toolkit.filters import has_completions
        from prompt_toolkit.formatted_text import HTML
        from prompt_toolkit.key_binding import KeyBindings
        from prompt_toolkit.styles import Style

        files = self._files = self._files if self._files is not None else render.files_for_completion(tui.cwd)

        class Complete(Completer):
            def get_completions(self, document, event):
                word = document.get_word_before_cursor(WORD=True)
                if word.startswith("/") and document.text_before_cursor.strip() == word:
                    for cmd, what in {**COMMANDS, **{f"/{c.name}": f"{c.description} ({c.source})" for c in tui.custom.values()}}.items():
                        if cmd.startswith(word):
                            yield Completion(cmd, -len(word), display_meta=what)
                elif word.startswith("@"):
                    part = word[1:].lower()
                    for f in files:
                        if part in f.lower():
                            yield Completion("@" + f, -len(word))

        kb = KeyBindings()

        @kb.add("c-v")
        def _(event):  # a screenshot in the clipboard: attached as [Image #n], as in Claude Code
            tag = tui.paste_image()
            if tag:
                event.current_buffer.insert_text(tag + " ")

        @kb.add("s-tab")
        def _(event):
            tui.cycle_mode()
            event.app.invalidate()

        @kb.add("escape", "enter")
        def _(event):
            event.current_buffer.insert_text("\n")

        @kb.add("escape", "escape")
        def _(event):  # Esc twice at an empty prompt: rewind, as in Claude Code
            if not event.current_buffer.text.strip():
                event.current_buffer.text = "/rewind"
                event.current_buffer.validate_and_handle()

        @kb.add("enter", filter=~has_completions)
        def _(event):
            buf = event.current_buffer
            if buf.document.text_before_cursor.endswith("\\"):  # \ + Enter: a new line, as in Claude Code
                buf.delete_before_cursor(1)
                buf.insert_text("\n")
            else:
                buf.validate_and_handle()

        def toolbar():
            left, right = tui.footer()
            width = max(20, self.console.width)
            gap = max(2, width - len(left) - len(right) - 2)
            return HTML(f'<style fg="#555555">{"─" * width}</style>\n  <style fg="#8b8b9a">{left}</style>{" " * gap}'
                        f'<style fg="{render.ACCENT}">{right}</style>')

        self.console.rule(style="#555555")
        default, tui.prefill = tui.prefill, ""
        return await self.session.prompt_async(default=default, message=
            HTML(f'<style fg="{render.ACCENT}">&gt; </style>'), completer=Complete(), complete_while_typing=True, key_bindings=kb,
            bottom_toolbar=toolbar, multiline=False, placeholder=HTML('<style fg="#666666">Try "fix the failing test" or "explain @file"</style>'),
            style=Style.from_dict({"bottom-toolbar": "noreverse bg:default", "bottom-toolbar.text": "noreverse"}))


def run_terminal(store: SessionStore, *, model: str, mode: str, cwd: Path, rules=None, resume: str = "", cont: bool = False,
                 history: Path, settings=None) -> int:
    from app.code.permissions import Permissions, Rules
    from app.code.server import DEFAULT_FALLBACKS

    console = Console()

    class Factory:
        def __call__(self, session, store, ask, emit, **kw):
            base = rules or Rules()
            merged = Rules(allow=[*(getattr(settings, "allow", []) or []), *base.allow], deny=[*(getattr(settings, "deny", []) or []), *base.deny])
            perms = Permissions(Path(session.cwd), session.mode, merged)
            return Agent(session, store, ask, emit, permissions=perms, fallbacks=[m for m in DEFAULT_FALLBACKS if m != session.model],
                         settings=settings)
    tui = Tui(console, store, TerminalIO(history, console), model=model, mode=mode, cwd=cwd, agent_factory=Factory(), resume=resume,
              cont=cont, settings=settings)
    try:
        return asyncio.run(tui.run())
    finally:
        tui.agent.close()


__all__ = ["Tui", "TerminalIO", "run_terminal", "COMMANDS"]
