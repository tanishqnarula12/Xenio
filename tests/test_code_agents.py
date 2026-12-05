"""XENIO Code, Milestone 3: helpers (the Task tool) with limited tools, a budget, a timeout and an output contract; plan mode."""

import asyncio
import json
import time

from rich.console import Console

from app.code import agents
from app.code.loop import Agent
from app.code.models import ModelError, Reply
from app.code.permissions import Permissions
from app.code.sessions import SessionStore
from app.code.tools import BY_NAME
from tests.test_code_engine import FakeModel, agent, call, fresh_scripts, project, results, run  # noqa: F401

RESULT = "## Result\nadd() subtracts.\n## Evidence\nsrc/app.py:2\n## Open points\nnone"


def task(cid, kind, prompt="find it", description="find the bug"):
    return call("Task", cid, subagent_type=kind, prompt=prompt, description=description)


def helper_file(root, name, tools, model="", extra=""):
    folder = root / ".xenio" / "agents"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.md").write_text(f"---\nname: {name}\ndescription: {name} helper\ntools: {tools}\n"
                                       + (f"model: {model}\n" if model else "") + extra + "---\nBe precise.\n")


def test_helpers_come_built_in_and_from_your_files_with_only_known_tools(tmp_path):
    root = project(tmp_path)
    helper_file(root, "finder", "Read, Grep, Task, Rocket", extra="timeout: 99999\nmax_steps: 7\n")
    found = agents.load(root, tmp_path / "home", set(BY_NAME))
    assert {"explore", "general", "review", "finder"} <= set(found)
    f = found["finder"]
    assert f.tools == ("Read", "Grep") and f.timeout == 1800.0 and f.max_steps == 7 and f.source == "this project"
    assert found["explore"].read_only and not found["general"].read_only


def test_a_helper_works_in_its_own_context_with_its_own_tools_and_only_its_result_comes_back(tmp_path):
    root = project(tmp_path)
    script = [Reply(tool_calls=[task("t1", "explore")]),
              # the helper: tries to edit (not its tool), searches, then answers in the contract's shape
              Reply(tool_calls=[call("Edit", "h1", path="src/app.py", old_string="a", new_string="b"), call("Grep", "h2", pattern="return")]),
              Reply(content=RESULT, usage={"prompt_tokens": 100, "completion_tokens": 20}),
              Reply(content="The bug is in add().")]
    a, events, asked, _ = agent(tmp_path, root, script)
    assert run(a.run("where is the bug?")) == "end_turn"
    res = results(a)[0]["content"]
    assert res.startswith("Helper explore#1 (2 steps") and "## Result\nadd() subtracts." in res
    assert "a - b" in (root / "src" / "app.py").read_text() and asked == []  # it could not edit, so nobody was asked
    started = [e["tool"] for e in events if e.get("agent") == "explore#1" and e["kind"] == "tool_start"]
    assert started == ["Grep"]  # its Edit was refused as "not one of your tools" before anything ran
    assert len(a.session.messages) == 4  # you, the Task call, its one result, the answer: the helper's work stayed its own
    assert a.session.usage["prompt_tokens"] >= 100  # its tokens are counted
    kinds = [e["kind"] for e in events]
    assert "task_start" in kinds and [e for e in events if e["kind"] == "task_end"][0]["ok"] is True


def test_no_helper_can_start_helpers_and_the_contract_is_asked_for_once(tmp_path):
    root = project(tmp_path)
    script = [Reply(tool_calls=[task("t1", "general")]),
              Reply(tool_calls=[task("x1", "explore")]),  # a helper trying to start a helper
              Reply(content="it is add"),                 # not in the contract's shape
              Reply(content=RESULT),                      # after being asked once
              Reply(content="done")]
    a, events, _, _ = agent(tmp_path, root, script)
    run(a.run("go"))
    res = results(a)[0]["content"]
    assert "## Result" in res and "Helper general#1" in res
    child_specs = [s["function"]["name"] for s in Agent(a.session, None, a._ask, lambda e: None, model_factory=FakeModel,
                                                         tools=agents.BUILT_IN["general"].tools, role=agents.BUILT_IN["general"]).specs()]
    assert "Task" not in child_specs and "ExitPlanMode" not in child_specs and "Edit" in child_specs


def test_a_helper_that_runs_past_its_timeout_returns_what_it_has_marked_incomplete(tmp_path):
    root = project(tmp_path)
    helper_file(root, "slowpoke", "Read", model="nabh:slow", extra="timeout: 10\n")
    FakeModel.scripts["nabh:slow"] = [lambda m, c: (time.sleep(0.01), Reply(tool_calls=[call("Read", "s1", path="README.md")]))[1]] * 3
    a, events, _, _ = agent(tmp_path, root, [Reply(tool_calls=[task("t1", "slowpoke")]), Reply(content="ok")])
    a.agent_defs["slowpoke"].timeout = 0.05

    async def slow_read(args, ctx):
        await asyncio.sleep(1)
        return "x"
    original, BY_NAME["Read"].run = BY_NAME["Read"].run, slow_read
    try:
        run(a.run("look"))
    finally:
        BY_NAME["Read"].run = original
    res = results(a)[0]["content"]
    assert "timed out after" in res and "incomplete" in res
    assert [e for e in events if e["kind"] == "task_end"][0]["reason"] == "timeout"


def test_read_only_helpers_run_side_by_side(tmp_path):
    root = project(tmp_path)
    for n in ("one", "two"):
        helper_file(root, n, "Read, Grep", model=f"nabh:{n}")
        FakeModel.scripts[f"nabh:{n}"] = [lambda m, c: (time.sleep(0.3), Reply(content=RESULT))[1]]
    a, _, _, _ = agent(tmp_path, root, [Reply(tool_calls=[task("t1", "one"), task("t2", "two")]), Reply(content="both done")])
    t = time.monotonic()
    run(a.run("look twice"))
    assert time.monotonic() - t < 0.55  # two 0.3 s helpers at once
    assert [r["tool_call_id"] for r in results(a)] == ["t1", "t2"]


def test_a_helper_works_under_your_permissions(tmp_path):
    root = project(tmp_path)
    script = [Reply(tool_calls=[task("t1", "general", prompt="fix add")]),
              Reply(tool_calls=[call("Read", "h1", path="src/app.py")]),
              Reply(tool_calls=[call("Edit", "h2", path="src/app.py", old_string="a - b", new_string="a + b")]),
              Reply(content=RESULT), Reply(content="ok")]
    a, _, asked, _ = agent(tmp_path, root, script)  # you answer no
    run(a.run("fix it with a helper"))
    assert asked == [("Edit", "src/app.py")] and "a - b" in (root / "src" / "app.py").read_text()


def test_stopping_the_turn_stops_its_helpers(tmp_path):
    root = project(tmp_path)

    def busy(messages, cancelled):
        for _ in range(300):
            if cancelled.is_set():
                raise ModelError("stopped", "cancelled")
            time.sleep(0.01)
        return Reply(content=RESULT)
    a, _, _, _ = agent(tmp_path, root, [Reply(tool_calls=[task("t1", "explore")]), busy])

    async def go():
        t = asyncio.ensure_future(a.run("look"))
        await asyncio.sleep(0.15)
        a.cancel()
        t.cancel()
        try:
            await t
        except asyncio.CancelledError:
            pass
    started = time.monotonic()
    run(go())
    assert time.monotonic() - started < 1.5 and a._children == set()


def test_plan_mode_offers_the_plan_for_approval_and_your_answer_sets_the_mode(tmp_path):
    root = project(tmp_path)
    plan = [Reply(tool_calls=[call("ExitPlanMode", "p1", plan="1. Fix add\n2. Run tests")]), Reply(content="starting")]
    for answer, mode in (("allow_once", "default"), ("allow_always", "accept_edits"), ("deny", "plan")):
        a, events, asked, _ = agent(tmp_path, root, list(plan), mode="plan", answers={"ExitPlanMode": answer})
        assert "ExitPlanMode" in [s["function"]["name"] for s in a.specs()]
        run(a.run("plan the fix"))
        assert a.permissions.mode == mode and asked == [("ExitPlanMode", "plan")]
        assert any(e["kind"] == "plan" and "Fix add" in e["plan"] for e in events)
    a, _, _, _ = agent(tmp_path, root, [], mode="default")
    assert "ExitPlanMode" not in [s["function"]["name"] for s in a.specs()]


def test_the_terminal_shows_helper_cards_and_the_plan(tmp_path):
    from tests.test_code_tui import make, screen

    root = project(tmp_path)
    script = [Reply(tool_calls=[task("t1", "explore", description="find the add bug")]),
              Reply(tool_calls=[call("Grep", "h1", pattern="return")]), Reply(content=RESULT), Reply(content="It is add().")]
    tui, console = make(tmp_path, root, ["where is the bug?", "/agents"], script=script)
    asyncio.run(tui.run())
    out = screen(console)
    assert "⏺ Task(find the add bug)  explore#1" in out and '↳ explore#1 Search(pattern: "return")' in out
    assert "explore#1 done · 2 steps" in out and "explore    Find code" in out
