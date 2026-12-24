"""XENIO Code, Milestone 2 (and its Claude-Code-level redesign): the interactive terminal, driven by a scripted keyboard."""

import asyncio
import contextlib
import time

from rich.console import Console

from app.code import render
from app.code.loop import Agent
from app.code.models import ModelError, Reply
from app.code.sessions import SessionStore
from app.code.tui import Tui
from tests.test_code_engine import FakeModel, call, fresh_scripts, project  # noqa: F401


class ScriptedIO:
    """Lines you type at the prompt, and keys you press while XENIO works or a picker is open (each consumed in order).
    An answer to a question is delivered only once the question is on screen, and after a person's pause."""

    def __init__(self, lines, keys=(), key_delay=0.0):
        self.lines = list(lines)
        self.key_list = list(keys)
        self.key_delay = key_delay
        self.tui = None

    async def read_line(self, tui):
        if not self.lines:
            raise EOFError
        line = self.lines.pop(0)
        if isinstance(line, BaseException):
            raise line
        return line

    @contextlib.asynccontextmanager
    async def keys(self):
        io = self

        class K:
            async def get(self):
                if io.key_list:
                    await asyncio.sleep(io.key_delay)
                    if io.key_list[0] not in ("escape", "c-c") and io.tui is not None and io.tui._turn_task is not None:
                        for _ in range(500):  # an answer: only once the question is on screen
                            if io.tui._asking:
                                break
                            await asyncio.sleep(0.01)
                        await asyncio.sleep(0.3)  # and after a person's pause (tui.SETTLE)
                    return io.key_list.pop(0)
                await asyncio.sleep(3600)
        yield K()


def make(tmp_path, root, lines, keys=(), script=(), model="nabh:main", key_delay=0.0):
    FakeModel.scripts[model] = list(script)
    console = Console(record=True, width=120, force_terminal=False, color_system=None)
    tui = Tui(console, SessionStore(tmp_path / "s"), ScriptedIO(lines, keys, key_delay), model=model, cwd=root,
              agent_factory=lambda session, store, ask, emit, **kw: Agent(session, store, ask, emit, model_factory=FakeModel,
                                                                          home=tmp_path / "home"))
    tui.io.tui = tui
    return tui, console


def screen(console):
    return console.export_text()  # empties the record: read it once


EDIT = [Reply(tool_calls=[call("Read", "r1", path="src/app.py")]),
        Reply(tool_calls=[call("Edit", "e1", path="src/app.py", old_string="    return a - b", new_string="    return a + b")]),
        Reply(content="Fixed **add**.")]


def test_the_welcome_box_greets_you_with_the_model_folder_tips_and_recent_sessions(tmp_path):
    root = project(tmp_path)
    store = SessionStore(tmp_path / "s")
    old = store.new(root, "nabh:main")
    old.messages = [{"role": "user", "content": "fix the login page"}]
    store.save(old)
    tui, console = make(tmp_path, root, [])
    asyncio.run(tui.run())
    out = screen(console)
    assert f"XENIO Code v{render.VERSION}" in out and "Welcome back" in out and "███      ███" in out and "██████" in out and "nabh:main" in out
    assert "Run /init to create a XENIO.md" in out and "fix the login page" in out and "/resume for more" in out


def test_a_turn_shows_cards_a_numbered_diff_in_the_question_and_your_choice_decides(tmp_path):
    root = project(tmp_path)
    tui, console = make(tmp_path, root, ["fix add"], keys=["1"], script=list(EDIT))
    assert asyncio.run(tui.run()) == 0
    out = screen(console)
    assert "⏺ Read(src/app.py)" in out and "⎿  Read 2 lines" in out and "⏺ Update(src/app.py)" in out
    assert "Edit file" in out and "Do you want to make this edit to app.py?" in out
    assert "    2 -    return a - b" in out and "    2 +    return a + b" in out  # line-numbered
    assert "❯ 1. Yes" in out and "Updated src/app.py with 1 addition and 1 removal" in out
    assert out.count("+    return a + b") == 1  # the diff once: in the question, not again after
    assert "Fixed add." in out and "a + b" in (root / "src" / "app.py").read_text()


def test_yes_for_all_edits_switches_to_accept_edits_and_no_stops_the_turn(tmp_path):
    root = project(tmp_path)
    tui, console = make(tmp_path, root, ["fix add"], keys=["2"], script=list(EDIT))
    asyncio.run(tui.run())
    assert tui.agent.permissions.mode == "accept_edits" and "a + b" in (root / "src" / "app.py").read_text()
    (root / "src" / "app.py").write_text("def add(a, b):\n    return a - b\n")
    tui, console = make(tmp_path / "b", root, ["fix add"], keys=["3"], script=list(EDIT))  # "No, and tell XENIO…"
    asyncio.run(tui.run())
    out = screen(console)
    assert "a - b" in (root / "src" / "app.py").read_text() and "Interrupted · tell XENIO what to do instead" in out
    assert "Fixed" not in out  # the turn stopped there


def test_only_a_deliberate_choice_counts(tmp_path):
    """Measured in a real terminal: a stray Enter approved an edit. Keys waiting before the question, or pressed in its
    first moment, are dropped."""
    root = project(tmp_path)
    tui, console = make(tmp_path, root, ["fix"], keys=["n"], script=list(EDIT))
    asyncio.run(tui.run())
    assert "a - b" in (root / "src" / "app.py").read_text()

    async def stray_then_choice():
        tui2, _ = make(tmp_path / "c", root, [], script=[])
        q: asyncio.Queue = asyncio.Queue()
        for k in ("c-m", "1"):  # both waiting before the question: dropped
            q.put_nowait(k)
        tui2._answers = q

        async def later():
            await asyncio.sleep(0.4)
            q.put_nowait("3")
        asyncio.ensure_future(later())
        tui2._pending = {"id": "e1", "tool": "Edit", "args": {"path": "src/app.py", "old_string": "a - b", "new_string": "a + b"}}
        return await tui2._ask("Edit", "src/app.py", "Edit src/app.py")
    assert asyncio.run(stray_then_choice()) == "deny"


def test_esc_stops_a_turn_at_once(tmp_path):
    root = project(tmp_path)

    def slow(messages, cancelled):
        for _ in range(500):
            if cancelled.is_set():
                raise ModelError("stopped", "cancelled")
            time.sleep(0.01)
        return Reply(content="too late")
    tui, console = make(tmp_path, root, ["think hard"], keys=["escape"], script=[slow], key_delay=0.1)
    t = time.monotonic()
    asyncio.run(tui.run())
    out = screen(console)
    assert time.monotonic() - t < 2 and "Interrupted" in out and "too late" not in out


def test_an_at_mention_attaches_the_file_and_counts_as_read(tmp_path):
    root = project(tmp_path)
    script = [Reply(tool_calls=[call("Edit", "e1", path="src/app.py", old_string="a - b", new_string="a + b")]), Reply(content="ok")]
    tui, console = make(tmp_path, root, ["fix @src/app.py please"], keys=["y"], script=script)
    asyncio.run(tui.run())
    sent = tui.agent.session.messages[0]["content"]
    assert '<file path="src/app.py">' in sent and "return a - b" in sent and "a + b" in (root / "src" / "app.py").read_text()
    assert "⏺ Read(src/app.py)" in screen(console)


def test_model_picker_with_arrows_and_a_model_that_cannot_call_tools_is_refused(tmp_path):
    root = project(tmp_path)
    FakeModel.probes["nabh:deepseek-v4-pro"] = 0.4
    tui, console = make(tmp_path, root, ["/model"], keys=["down", "down", "c-m"])  # row 3 of the measured list: deepseek-v4-pro
    asyncio.run(tui.run())
    assert tui.agent.session.model == "nabh:deepseek-v4-pro" and "Now using nabh:deepseek-v4-pro" in screen(console)
    FakeModel.probes["nabh:chatty"] = ModelError("nabh:chatty did not call a tool when asked", "refused")
    tui, console = make(tmp_path / "b", root, ["/model nabh:chatty", "/model"], keys=["escape"])
    asyncio.run(tui.run())
    out = screen(console)
    assert "Not switched" in out and "Kept nabh:main" in out and tui.agent.session.model == "nabh:main"


def test_slash_commands_shortcuts_and_ctrl_c_twice(tmp_path):
    root = project(tmp_path)
    tui, console = make(tmp_path, root, ["?", "/help", "/mode plan", "/cost", "/memory", "/todos", "/clear", "/sessions", "/nope",
                                         KeyboardInterrupt(), "/permissions", KeyboardInterrupt(), KeyboardInterrupt(), "never read"])
    assert asyncio.run(tui.run()) == 0
    out = screen(console)
    assert "Shortcuts" in out and "shift+tab" in out and "/compact" in out and "Mode: Plan · Explores" in out and "from the cache" in out
    assert "No XENIO.md" in out and "No to-do list yet" in out and "New session" in out and "No such command: /nope" in out
    assert out.count("Press Ctrl+C again to exit") == 2 and tui.agent.permissions.mode == "plan"


def test_shift_tab_cycles_the_modes_and_the_footer_says_so(tmp_path):
    root = project(tmp_path)
    tui, _ = make(tmp_path, root, [])
    assert tui.footer() == ("? for shortcuts", "")
    assert tui.cycle_mode() == "accept_edits" and "accept edits on" in tui.footer()[1]
    assert tui.cycle_mode() == "plan" and "plan mode on" in tui.footer()[1]
    assert tui.cycle_mode() == "auto" and "auto mode on" in tui.footer()[1]
    assert tui.cycle_mode() == "default" and "nabh:main · default · 0 new tokens (0 cached)" in tui.status()


def test_to_dos_and_resume_with_the_picker(tmp_path):
    root = project(tmp_path)
    todos = [{"content": "Find the bug", "status": "completed"}, {"content": "Fix it", "status": "in_progress"}]
    tui, console = make(tmp_path, root, ["plan it"], script=[Reply(tool_calls=[call("TodoWrite", "t1", todos=todos)]), Reply(content="ok")])
    asyncio.run(tui.run())
    out = screen(console)
    assert "⏺ Update Todos" in out and "☒ Find the bug" in out and "◐ Fix it" in out
    sid = tui.agent.session.id
    again, console2 = make(tmp_path, root, ["/resume", "/todos"], keys=["c-m"])
    asyncio.run(again.run())
    out2 = screen(console2)
    assert f"Resumed {sid}" in out2 and "◐ Fix it" in out2


def test_cached_tokens_are_counted_apart(tmp_path):
    root = project(tmp_path)
    tui, _ = make(tmp_path, root, ["hi"], script=[Reply(content="hello", usage={"prompt_tokens": 1000, "completion_tokens": 10,
                                                                            "prompt_tokens_details": {"cached_tokens": 900}})])
    asyncio.run(tui.run())
    assert tui.agent.session.usage["cached_tokens"] == 900 and "110 new tokens (900 cached)" in tui.status()


def test_render_helpers():
    assert render.tool_title("Bash", {"command": "npm   test"}) == "Bash(npm test)"
    assert render.tool_title("Grep", {"pattern": "TODO", "glob": "*.py"}) == 'Search(pattern: "TODO", glob: *.py)'
    assert render.mentions("look at @src/a.py and @README.md, not me@mail") == ["src/a.py", "README.md"]
    assert render.summarize("Bash", {}, "exit code 0 (0.2s)\n3 passed\n", True) == "3 passed  [exit code 0 (0.2s)]"
    assert render.summarize("Glob", {}, "a.py\nb.py", True) == "Found 2 files"
    assert render.ago(1000, now=1000 + 125) == "2m ago"


def test_the_mode_picker_like_claudes(tmp_path):
    root = project(tmp_path)
    tui, console = make(tmp_path, root, ["/mode", "/mode manual", "/mode"], keys=["down", "down", "down", "c-m", "escape"])
    asyncio.run(tui.run())
    out = screen(console)
    assert "Mode: Auto · Runs what it judges lower-risk, blocks the rest, rarely asks" in out
    assert "Mode: Manual · Asks before edits and most commands" in out and "Kept Manual" in out
