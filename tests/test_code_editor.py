"""XENIO Code, Milestone 6 (engine side): an attached editor applies the changes (undoable there), answers editor tools,
and gets each change's text with the question, so it can show the real diff."""

import asyncio
import json

from app.code import protocol as P
from app.code.models import Reply
from app.code.server import Engine
from app.code.sessions import SessionStore
from tests.test_code_engine import FakeModel, call, fresh_scripts, project  # noqa: F401
from tests.where import slashes


def drive(tmp_path, root, script, editor_answers, capabilities):
    """An engine over a scripted wire; the 'editor' answers its requests from ``editor_answers``."""
    FakeModel.scripts["nabh:deepseek-v4-pro"] = list(script)
    asked = []

    async def go():
        engine = Engine(SessionStore(tmp_path / "s"), model_factory=FakeModel, fallbacks=[])
        reader = asyncio.StreamReader()
        out = []

        def write(line):
            msg = json.loads(line)
            out.append(msg)
            if "method" in msg and "id" in msg:  # the engine asks the editor
                asked.append((msg["method"], msg["params"]))
                answer = editor_answers(msg["method"], msg["params"])
                reader.feed_data((json.dumps({"jsonrpc": "2.0", "id": msg["id"], "result": answer}) + "\n").encode())
        engine.conn = P.Connection(reader, write, engine.handle)
        serving = asyncio.ensure_future(engine.conn.serve())
        init = await engine.handle("initialize", {"protocolVersion": 1, "capabilities": capabilities}, 1)
        sid = (await engine.handle("session/new", {"cwd": str(root)}, 2))["sessionId"]
        specs = [s["function"]["name"] for s in engine.agents[sid].specs()]
        done = await engine.handle("session/prompt", {"sessionId": sid, "text": "go"}, 3)
        reader.feed_eof()
        await serving
        return init, specs, done, out, engine.agents[sid]
    init, specs, done, out, agent = asyncio.run(go())
    return init, specs, done, out, agent, asked


def test_an_editor_applies_each_change_itself_after_showing_its_diff(tmp_path):
    root = project(tmp_path)
    applied = []

    def editor(method, params):
        if method == "session/request_permission":
            return {"outcome": "allow_once"}
        if method == "workspace/applyEdit":
            applied.append(params)
            (root / "src" / "app.py").write_text(params["text"])  # what VS Code does: apply, save
            return {"applied": True}
        return {}
    script = [Reply(tool_calls=[call("Read", "r1", path="src/app.py")]),
              Reply(tool_calls=[call("Edit", "e1", path="src/app.py", old_string="a - b", new_string="a + b")]), Reply(content="fixed")]
    init, specs, done, out, agent, asked = drive(tmp_path, root, script, editor, {"permissions": True, "applyEdit": True})
    question = next(p for m, p in asked if m == "session/request_permission")
    assert question["args"] == {"path": "src/app.py", "old_string": "a - b", "new_string": "a + b"}  # the diff, shown before
    assert applied and slashes(applied[0]["path"]).endswith("src/app.py") and "a + b" in applied[0]["text"]
    assert done["stopReason"] == "end_turn" and "a + b" in (root / "src" / "app.py").read_text()
    assert "Diagnostics" not in specs  # editor tools only when the editor offers them


def test_an_editor_that_refuses_the_change_is_said_to_the_model(tmp_path):
    root = project(tmp_path)

    def editor(method, params):
        return {"outcome": "allow_once"} if method == "session/request_permission" else {"applied": False, "reason": "file is read-only"}
    script = [Reply(tool_calls=[call("Read", "r1", path="src/app.py")]),
              Reply(tool_calls=[call("Edit", "e1", path="src/app.py", old_string="a - b", new_string="a + b")]), Reply(content="ok")]
    *_, agent, asked = drive(tmp_path, root, script, editor, {"permissions": True, "applyEdit": True})
    res = [m["content"] for m in agent.session.messages if m.get("role") == "tool"]
    assert "the editor did not apply the change: file is read-only" in res[-1] and "a - b" in (root / "src" / "app.py").read_text()


def test_editor_tools_answer_from_the_language_server(tmp_path):
    root = project(tmp_path)

    def editor(method, params):
        if method == "editor/diagnostics":
            return {"diagnostics": [{"path": str(root / "src" / "app.py"), "line": 2, "character": 12, "severity": "error",
                                     "message": "Operator '-' looks wrong", "source": "pylance"}]}
        if method == "editor/references":
            assert params["symbol"] == "add" and params["line"] == 1
            return {"locations": [{"path": str(root / "src" / "app.py"), "line": 1, "text": "def add(a, b):"},
                                  {"path": str(root / "tests" / "t.py"), "line": 4, "text": "assert add(1, 2) == 3"}]}
        return {}
    script = [Reply(tool_calls=[call("Diagnostics", "d1"), call("References", "f1", path="src/app.py", line=1, symbol="add")]), Reply(content="seen")]
    init, specs, done, out, agent, asked = drive(tmp_path, root, script, editor, {"permissions": True, "editorTools": True})
    assert {"Diagnostics", "Definition", "References"} <= set(specs) and "Diagnostics" in init["capabilities"]["tools"]
    res = {m["tool_call_id"]: m["content"] for m in agent.session.messages if m.get("role") == "tool"}
    assert res["d1"] == "src/app.py:2:12 error: Operator '-' looks wrong [pylance]"
    assert res["f1"] == "src/app.py:1: def add(a, b):\ntests/t.py:4: assert add(1, 2) == 3"
    ends = [m["params"]["update"] for m in out if m.get("method") == "session/update" and m["params"]["update"]["kind"] == "tool_end"]
    assert all("display" in e for e in ends)


def test_tool_events_carry_a_summary_and_a_preview_for_the_panel(tmp_path):
    root = project(tmp_path)

    def editor(method, params):
        return {"outcome": "allow_once"}
    script = [Reply(tool_calls=[call("Write", "w1", path="src/new.py", content="\n".join(f"x{i} = {i}" for i in range(20)))]),
              Reply(tool_calls=[call("Read", "r1", path="src/app.py")]),
              Reply(tool_calls=[call("Edit", "e1", path="src/app.py", old_string="a - b", new_string="a + b")]), Reply(content="done")]
    *_, out, agent, asked = drive(tmp_path, root, script, editor, {"permissions": True})
    ends = {u["id"]: u for u in (m["params"]["update"] for m in out if m.get("method") == "session/update") if u["kind"] == "tool_end"}
    assert ends["w1"]["display"] == "20 lines" and ends["w1"]["preview"]["kind"] == "code" and ends["w1"]["preview"]["more"] == 6
    assert ends["e1"]["display"] == "+1 −1" and ends["e1"]["preview"]["text"] == "-a - b\n+a + b"
    assert ends["r1"]["display"] == "Read 2 lines"
    kinds = [m["params"]["update"]["kind"] for m in out if m.get("method") == "session/update"]
    assert "thought" in kinds  # steps with no words: "Thought for 1s" in the panel
