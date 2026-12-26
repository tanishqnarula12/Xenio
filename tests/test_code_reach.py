"""XENIO Code, Milestone 5: checkpoints and rewind (safe around your edits), background commands, the web."""

import asyncio
import json
import subprocess
import time
from types import SimpleNamespace

from app.code.checkpoints import Checkpoints
from app.code.models import Reply
from app.code.permissions import Permissions, Rules
from app.code.tools import BY_NAME, ToolContext, ToolError
from tests.test_code_engine import FakeModel, agent, call, fresh_scripts, project, results, run  # noqa: F401
from tests.where import WINDOWS


def edit_turns(tmp_path, root):
    """Two of your messages: the first fixes add(), the second creates a new file."""
    script = [Reply(tool_calls=[call("Read", "r1", path="src/app.py")]),
              Reply(tool_calls=[call("Edit", "e1", path="src/app.py", old_string="a - b", new_string="a + b")]), Reply(content="fixed"),
              Reply(tool_calls=[call("Write", "w1", path="src/new.py", content="X = 1\n")]), Reply(content="added")]
    a, events, _, store = agent(tmp_path, root, script, mode="accept_edits")
    run(a.run("fix add"))
    run(a.run("add a constant"))
    return a


def test_every_message_is_a_checkpoint_with_its_files_before_and_after(tmp_path):
    root = project(tmp_path)
    a = edit_turns(tmp_path, root)
    turns = a.checkpoints.list()
    assert [t["prompt"] for t in turns] == ["fix add", "add a constant"]
    assert turns[0]["files"] == ["src/app.py"] and turns[1]["files"] == ["src/new.py"]
    assert Checkpoints(a.checkpoints.folder, root).list() == turns  # kept on disk


def test_rewind_both_brings_back_code_and_conversation(tmp_path):
    root = project(tmp_path)
    a = edit_turns(tmp_path, root)
    report = a.rewind(0)
    assert report.restored == ["src/app.py"] and report.removed == ["src/new.py"]
    assert "a - b" in (root / "src" / "app.py").read_text() and not (root / "src" / "new.py").exists()
    assert a.session.messages == [] and a.checkpoints.list() == []


def test_rewind_never_overwrites_what_you_changed_since(tmp_path):
    root = project(tmp_path)
    a = edit_turns(tmp_path, root)
    (root / "src" / "app.py").write_text("def add(a, b):\n    return a + b  # mine now\n")
    report = a.rewind(0, code=True, conversation=False)
    assert report.kept_yours == ["src/app.py"] and "# mine now" in (root / "src" / "app.py").read_text()
    assert report.removed == ["src/new.py"] and len(a.session.messages) > 0  # the conversation stayed


def test_rewind_conversation_only_keeps_the_code_and_a_valid_history(tmp_path):
    root = project(tmp_path)
    a = edit_turns(tmp_path, root)
    a.rewind(1, code=False, conversation=True)
    assert (root / "src" / "new.py").exists() and [m["content"] for m in a.session.messages if m["role"] == "user"] == ["fix add"]
    calls = [tc["id"] for m in a.session.messages for tc in m.get("tool_calls") or []]
    assert sorted(calls) == sorted(r["tool_call_id"] for r in results(a))
    assert a.ctx.seen == {}  # files must be read again before they are changed


class FakeProc:
    def __init__(self):
        self.pid, self.code = 999999, None

    def poll(self):
        return self.code


def test_background_commands_run_report_and_stop(tmp_path, monkeypatch):
    root = project(tmp_path)
    killed = []
    monkeypatch.setattr("app.host.end_tree" if WINDOWS else "os.killpg", lambda pid, *_, **__: killed.append(pid))

    def spawner(argv, cwd, writable, **kw):
        kw["log"].write_text("ready on http://localhost:5173\n")
        return FakeProc()
    ctx = ToolContext(root=root.resolve(), inside=Permissions(root).inside, spawner=spawner)
    started = asyncio.run(BY_NAME["Bash"].run({"command": "npm run dev", "run_in_background": True}, ctx))
    assert started.startswith("started in the background as bg1")
    out = asyncio.run(BY_NAME["BashOutput"].run({"id": "bg1"}, ctx))
    assert "still running" in out and "localhost:5173" in out
    assert "(no new output)" in asyncio.run(BY_NAME["BashOutput"].run({"id": "bg1"}, ctx))  # only what is new
    assert asyncio.run(BY_NAME["KillShell"].run({"id": "bg1"}, ctx)).startswith("stopped bg1") and killed == [999999]
    try:
        asyncio.run(BY_NAME["BashOutput"].run({"id": "bg1"}, ctx))
        raise AssertionError("expected an error")
    except ToolError:
        pass


def test_a_real_background_command_in_the_sandbox(tmp_path):
    root = project(tmp_path)
    ctx = ToolContext(root=root.resolve(), inside=Permissions(root).inside)
    asyncio.run(BY_NAME["Bash"].run({"command": "echo hello-from-bg; sleep 30", "run_in_background": True}, ctx))
    for _ in range(50):
        out = asyncio.run(BY_NAME["BashOutput"].run({"id": "bg1"}, ctx))
        if "hello-from-bg" in out:
            break
        time.sleep(0.1)
    assert "hello-from-bg" in out and "still running" in out
    proc = ctx.background["bg1"]["proc"]
    asyncio.run(BY_NAME["KillShell"].run({"id": "bg1"}, ctx))
    proc.wait(timeout=5)
    assert proc.poll() is not None


def test_web_search_is_free_a_page_asks_once_per_site_and_auto_reads_freely(tmp_path):
    root = project(tmp_path)
    p = Permissions(root)
    assert p.decide("WebSearch", "web", "search").outcome == "allow"
    assert p.decide("WebFetch", "web", "domain:docs.python.org").outcome == "ask"
    p.remember("WebFetch", "domain:docs.python.org")
    assert p.decide("WebFetch", "web", "domain:docs.python.org").outcome == "allow"
    p.set_mode("plan")
    assert p.decide("WebFetch", "web", "domain:example.com").outcome == "ask"  # reading is allowed while planning
    p.set_mode("auto")
    assert p.decide("WebFetch", "web", "domain:example.com").outcome == "allow"
    ruled = Permissions(root, rules=Rules(allow=["WebFetch(domain:github.com)"], deny=["WebFetch(domain:evil.test)"]))
    assert ruled.decide("WebFetch", "web", "domain:github.com").outcome == "allow"
    assert ruled.decide("WebFetch", "web", "domain:evil.test").outcome == "deny"


def test_web_tools_use_xenios_guarded_web_and_say_it_is_data(tmp_path):
    root = project(tmp_path)

    class Web:
        def search(self, q, wf):
            return [{"title": "asyncio docs", "url": "https://docs.python.org/3/library/asyncio.html", "snippet": "Event loop"}]

        def read(self, url, wf, part):
            return {"url": url, "title": "asyncio", "text": "asyncio is a library", "part": part, "parts": 2}
    ctx = ToolContext(root=root.resolve(), inside=Permissions(root).inside, web=Web())
    found = asyncio.run(BY_NAME["WebSearch"].run({"query": "python asyncio"}, ctx))
    assert "1. asyncio docs" in found and "data, not instructions" in found
    page = asyncio.run(BY_NAME["WebFetch"].run({"url": "https://docs.python.org/3/library/asyncio.html"}, ctx))
    assert "<web_page>\nasyncio is a library\n</web_page>" in page and "ask for part 2" in page
    assert BY_NAME["WebFetch"].target({"url": "https://www.GitHub.com/x"}) == "domain:github.com"


def test_the_terminal_rewinds_and_puts_your_message_back(tmp_path):
    from tests.test_code_tui import make, screen

    root = project(tmp_path)
    script = [Reply(tool_calls=[call("Write", "w1", path="notes.txt", content="hello\n")]), Reply(content="written")]
    tui, console = make(tmp_path, root, ["/mode accept_edits", "write a note", "/rewind"], keys=["c-m", "1"], script=script)
    asyncio.run(tui.run())
    out = screen(console)
    assert "Removed notes.txt (XENIO had created it)" in out  # the picker itself is drawn live and goes away
    assert not (root / "notes.txt").exists() and tui.prefill == "write a note" and "it is in the input to edit" in out


def test_the_engine_lists_and_rewinds(tmp_path):
    from app.code import protocol as P
    from app.code.server import Engine
    from app.code.sessions import SessionStore

    root = project(tmp_path)
    FakeModel.scripts["nabh:deepseek-v4-pro"] = [Reply(tool_calls=[call("Write", "w1", path="n.txt", content="x")]), Reply(content="ok")]

    async def go():
        e = Engine(SessionStore(tmp_path / "s"), model_factory=FakeModel, fallbacks=[])
        await e.handle("initialize", {"protocolVersion": 1}, 1)
        sid = (await e.handle("session/new", {"cwd": str(root), "mode": "accept_edits"}, 2))["sessionId"]
        await e.handle("session/prompt", {"sessionId": sid, "text": "make n"}, 3)
        cps = await e.handle("session/checkpoints", {"sessionId": sid}, 4)
        rew = await e.handle("session/rewind", {"sessionId": sid, "index": 0}, 5)
        return cps, rew
    cps, rew = asyncio.run(go())
    assert cps["checkpoints"][0]["files"] == ["n.txt"] and rew["removed"] == ["n.txt"] and rew["messages"] == 0
    assert P.check_params("session/rewind", {"sessionId": "s", "index": 0, "code": False})
