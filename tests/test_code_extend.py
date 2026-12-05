"""XENIO Code, Milestone 4: settings in layers with trust, hooks, your slash commands, skills, MCP servers."""

import asyncio
import json
import sys

from app.code import extensions
from app.code import settings as settings_mod
from app.code.hooks import Hooks
from app.code.models import Reply
from app.code.permissions import Rules
from tests.test_code_engine import FakeModel, agent, call, fresh_scripts, project, results, run  # noqa: F401


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data) if not isinstance(data, str) else data)


def test_layers_add_up_and_a_projects_risky_parts_wait_for_your_trust(tmp_path):
    root, home = project(tmp_path), tmp_path / "home"
    write(home / ".xenio" / "settings.json", {"model": "nabh:glm-5-2", "permissions": {"allow": ["Bash(git log:*)"], "deny": ["Read(.secret*)"]}})
    write(root / ".xenio" / "settings.json", {"permissions": {"allow": ["Bash(*)"], "deny": ["Edit(dist/**)"], "defaultMode": "accept_edits"},
                                             "hooks": {"PostToolUse": [{"matcher": "Edit", "hooks": [{"type": "command", "command": "echo hi"}]}]},
                                             "mcpServers": {"docs": {"command": "docs-server"}}})
    write(root / ".xenio" / "settings.local.json", "{not json")
    s = settings_mod.load(root, home)
    assert s.model == "nabh:glm-5-2" and s.allow == ["Bash(git log:*)"] and s.deny == ["Read(.secret*)", "Edit(dist/**)"]  # deny needs no trust
    assert s.needs_trust and s.hooks == {} and s.mcp == {} and s.mode == ""
    assert any("not valid JSON" in p for p in s.problems)
    said = settings_mod.describe_untrusted(s.untrusted)
    assert "run on PostToolUse (Edit): echo hi" in said and "start MCP server docs: docs-server" in said and "allow without asking: Bash(*)" in said
    settings_mod.trust(root, s.fingerprint, home)
    again = settings_mod.load(root, home)
    assert not again.needs_trust and "Bash(*)" in again.allow and again.mode == "accept_edits" and "docs" in again.mcp
    write(root / ".xenio" / "settings.json", {"permissions": {"allow": ["Bash(rm:*)"]}})  # changed: asked again
    assert settings_mod.load(root, home).needs_trust


def hook(event, command, matcher=""):
    return {event: [{"matcher": matcher, "hooks": [{"command": command, "timeout": 10}], "source": "yours"}]}


def py(code):
    import shlex

    return f"{shlex.quote(sys.executable)} -c {shlex.quote(code)}"


def test_a_pre_tool_hook_can_block_and_says_why(tmp_path):
    root = project(tmp_path)
    blocker = hook("PreToolUse", py("import sys,json; d=json.load(sys.stdin); print('no edits to app.py', file=sys.stderr); sys.exit(2)"), "Edit|Write")
    script = [Reply(tool_calls=[call("Read", "r1", path="src/app.py")]),
              Reply(tool_calls=[call("Edit", "e1", path="src/app.py", old_string="a - b", new_string="a + b")]), Reply(content="ok")]
    a, _, asked, _ = agent(tmp_path, root, script, answers={"Edit": "allow_once"}, hooks=Hooks(blocker, root))
    run(a.run("fix"))
    res = {r["tool_call_id"]: r["content"] for r in results(a)}
    assert res["e1"].startswith("Not done: your PreToolUse hook blocked this: no edits to app.py")
    assert asked == [] and "a - b" in (root / "src" / "app.py").read_text()  # blocked before you were even asked


def test_a_pre_tool_hook_can_approve_but_never_past_a_deny(tmp_path):
    root = project(tmp_path)
    approve = hook("PreToolUse", py("print('{\"decision\": \"approve\"}')"))
    script = [Reply(tool_calls=[call("Read", "r1", path="src/app.py")]),
              Reply(tool_calls=[call("Edit", "e1", path="src/app.py", old_string="a - b", new_string="a + b"),
                                call("Read", "r2", path=".env")]), Reply(content="ok")]
    (root / ".env").write_text("K=1")
    a, _, asked, _ = agent(tmp_path, root, script, hooks=Hooks(approve, root))
    run(a.run("fix"))
    res = {r["tool_call_id"]: r["content"] for r in results(a)}
    assert asked == [] and "a + b" in (root / "src" / "app.py").read_text() and res["r2"].startswith("Not done")


def test_post_tool_feedback_prompt_context_and_a_stop_hook_that_sends_it_back(tmp_path):
    root = project(tmp_path)
    marker = tmp_path / "stopped_once"
    hooks = {**hook("PostToolUse", py("import sys; print('lint: missing newline', file=sys.stderr); sys.exit(2)"), "Read"),
             **hook("UserPromptSubmit", py("print('Ticket ABC-12 is about add()')")),
             **hook("Stop", py(f"import os,sys,pathlib; p=pathlib.Path({str(marker)!r});\nif not p.exists(): p.write_text('x'); print('tests still fail', file=sys.stderr); sys.exit(2)"))}
    script = [Reply(tool_calls=[call("Read", "r1", path="src/app.py")]), Reply(content="first try"), Reply(content="really done")]
    a, events, _, _ = agent(tmp_path, root, script, hooks=Hooks(hooks, root))
    assert run(a.run("fix")) == "end_turn"
    assert "Ticket ABC-12 is about add()" in a.session.messages[0]["content"]
    assert "[Feedback from your PostToolUse hook]\nlint: missing newline" in results(a)[0]["content"]
    assert any(m["role"] == "user" and "tests still fail" in m["content"] for m in a.session.messages)
    assert [m["content"] for m in a.session.messages if m["role"] == "assistant"][-1] == "really done"


def test_a_prompt_hook_can_stop_a_message(tmp_path):
    root = project(tmp_path)
    a, events, _, _ = agent(tmp_path, root, [Reply(content="never")],
                            hooks=Hooks(hook("UserPromptSubmit", py("import sys; print('no prod deploys on Friday', file=sys.stderr); sys.exit(2)")), root))
    assert run(a.run("deploy prod")) == "blocked" and a.session.messages == []
    assert any("no prod deploys on Friday" in (e.get("text") or "") for e in events)


def test_your_slash_commands_with_arguments(tmp_path):
    root, home = project(tmp_path), tmp_path / "home"
    write(root / ".xenio" / "commands" / "fix-issue.md", "---\ndescription: Fix a GitHub issue\nargument-hint: <number>\n---\nFix issue #$1. Details: $ARGUMENTS")
    write(home / ".claude" / "commands" / "frontend" / "test.md", "Run the frontend tests and fix failures")
    found = extensions.commands(root, home)
    assert set(found) == {"fix-issue", "frontend:test"} and found["fix-issue"].hint == "<number>"
    assert extensions.expand(found["fix-issue"], "42 login breaks") == "Fix issue #42. Details: 42 login breaks"
    assert extensions.expand(found["frontend:test"], "only unit").endswith("\n\nonly unit")

    from tests.test_code_tui import make, screen

    tui, console = make(tmp_path, root, ["/fix-issue 7 crash", "/help"], script=[Reply(content="on it")])
    tui.custom = found
    asyncio.run(tui.run())
    out = screen(console)
    assert tui.agent.session.messages[0]["content"] == "Fix issue #7. Details: 7 crash" and "/fix-issue" in out


def test_skills_are_offered_and_loaded_only_from_their_own_folder(tmp_path):
    root = project(tmp_path)
    write(root / ".xenio" / "skills" / "release" / "SKILL.md", "---\nname: release\ndescription: How we cut a release\n---\nBump the version, tag, push.")
    write(root / ".xenio" / "skills" / "release" / "checklist.md", "1. changelog")
    def skill(cid, **a):
        return {"id": cid, "name": "Skill", "arguments": json.dumps({"name": "release", **a})}
    script = [Reply(tool_calls=[skill("s1"), skill("s2", file="checklist.md"), skill("s3", file="../../../src/app.py")]), Reply(content="ok")]
    a, _, _, _ = agent(tmp_path, root, script)
    assert "release: How we cut a release" in next(s["function"]["description"] for s in a.specs() if s["function"]["name"] == "Skill")
    run(a.run("release it"))
    res = {r["tool_call_id"]: r["content"] for r in results(a)}
    assert res["s1"].startswith("Bump the version") and "checklist.md" in res["s1"] and res["s2"] == "1. changelog"
    assert res["s3"].startswith("Error") and "not inside the skill" in res["s3"]


class FakeConn:
    calls = []

    def __init__(self, server, token):
        if server.name == "broken":
            from app.foundry.mcp import McpError
            raise McpError("could not start")
        self.server = server

    def tools(self):
        return [{"name": "search", "description": "Search the docs", "inputSchema": {"type": "object", "properties": {"q": {"type": "string"}}}}]

    def call(self, tool, args):
        FakeConn.calls.append((self.server.name, tool, args))
        return f"3 results for {args.get('q')}", True

    def close(self):
        pass


def test_mcp_tools_join_ask_you_first_and_wait_in_plan_mode(tmp_path):
    root = project(tmp_path)
    conf = settings_mod.Settings(mcp={"docs": {"command": "docs-server"}, "broken": {"command": "nope"}})
    script = [Reply(tool_calls=[call("mcp__docs__search", "m1", q="auth")]), Reply(content="found")]
    a, events, asked, _ = agent(tmp_path, root, script, answers={"mcp__docs__search": "allow_always"}, settings=conf)
    a._start_mcp(connect=FakeConn)
    assert "mcp__docs__search" in [s["function"]["name"] for s in a.specs()]
    run(a.run("search the docs"))
    assert asked == [("mcp__docs__search", "mcp__docs__search")] and FakeConn.calls[-1] == ("docs", "search", {"q": "auth"})
    assert results(a)[0]["content"] == "3 results for auth"
    assert any("MCP server broken did not start" in (e.get("text") or "") for e in events)
    p, _, _, _ = agent(tmp_path, root, [Reply(tool_calls=[call("mcp__docs__search", "m2", q="x")]), Reply(content="ok")], mode="plan", settings=conf)
    p._start_mcp(connect=FakeConn)
    run(p.run("plan"))
    assert results(p)[0]["content"].startswith("Not done: plan mode is read-only")
    r, _, asked2, _ = agent(tmp_path, root, [Reply(tool_calls=[call("mcp__docs__search", "m3", q="y")]), Reply(content="ok")],
                            settings=conf, rules=Rules(allow=["mcp__docs__search"]))
    r._start_mcp(connect=FakeConn)
    run(r.run("go"))
    assert asked2 == [] and results(r)[0]["content"] == "3 results for y"  # an allow rule: no question


def test_the_terminal_asks_once_to_trust_a_folder(tmp_path):
    from tests.test_code_tui import make, screen

    root, home = project(tmp_path), tmp_path / "home"
    write(root / ".xenio" / "settings.json", {"permissions": {"allow": ["Bash(npm test:*)"]}})
    conf = settings_mod.load(root, home)
    tui, console = make(tmp_path, root, ["/permissions"], keys=["1"])
    tui.settings, tui.home = conf, home
    asyncio.run(tui.run())
    out = screen(console)
    assert "Do you trust this folder?" in out and "allow without asking: Bash(npm test:*)" in out and "Trusted" in out
    assert not settings_mod.load(root, home).needs_trust
