"""XENIO Code's harness, from a real session (2026-12-06): a landing page with a big skill ran 105 steps in one turn,
never compacted (and /compact said "nothing to summarise"), sent 2.5M prompt tokens, a push failed offline and the model
blamed the user's internet, and the thinking it did was never shown."""

import contextlib
import json

from app.code import loop as loop_mod
from app.code import models
from app.code.models import Reply
from app.code.tools import BY_NAME, READ_CHARS, sandbox_note
from tests.test_code_engine import FakeModel, agent, call, project, results, run  # noqa: F401
from tests.where import slashes, walled


def big_turn(a, steps=12, size=9_000):
    """One request, then many steps, each a Read with a big result: one long turn, as in the real session."""
    msgs = a.session.messages
    msgs.append({"role": "user", "content": "build a landing page with the design skill"})
    for i in range(steps):
        msgs.append({"role": "assistant", "content": f"note {i}: reading guide {i}",
                     "tool_calls": [{"id": f"c{i}", "type": "function", "function": {"name": "Read", "arguments": json.dumps({"path": f"guide{i}.md"})}}]})
        msgs.append({"role": "tool", "tool_call_id": f"c{i}", "content": f"guide {i} " + "x" * size})


def pairs_whole(a):
    ids = {tc["id"] for m in a.session.messages for tc in m.get("tool_calls") or []}
    return all(m["role"] != "tool" or m["tool_call_id"] in ids for m in a.session.messages) and \
        all(any(r.get("tool_call_id") == i for r in a.session.messages) for i in ids)


def test_one_long_turn_is_compacted_by_hand_and_keeps_the_request_and_latest_steps(tmp_path):
    root = project(tmp_path)
    a, events, _, _ = agent(tmp_path, root, [Reply(content="Summary: read guides 0-8; palette chosen; page not written yet.")])
    big_turn(a)
    before = a.estimate_tokens()
    assert a.compact()  # was False: one user message, nowhere to cut
    msgs = a.session.messages
    assert msgs[0]["role"] == "user" and msgs[0]["content"].startswith("build a landing page with the design skill")
    assert "Summary: read guides 0-8" in msgs[0]["content"] and "note 3: reading guide 3" in msgs[0]["content"]  # its notes kept
    kept = [tc["id"] for m in msgs for tc in m.get("tool_calls") or []]
    assert kept == ["c9", "c10", "c11"] and pairs_whole(a)  # the latest steps whole, every call with its result
    assert a.estimate_tokens() < before / 3
    assert any(e["kind"] == "compacted" and e["how"] == "summarised" for e in events)


def test_it_compacts_by_itself_in_a_long_turn_before_the_next_step(tmp_path):
    root = project(tmp_path)
    a, events, _, _ = agent(tmp_path, root, [Reply(content="the summary"), Reply(content="done")], context_tokens=20_000)
    big_turn(a)
    a.session.messages.pop(0)  # the turn's request comes from run() instead
    run(a.run("go on"))
    assert any(e["kind"] == "compacted" for e in events) and a.estimate_tokens() < 20_000


def test_old_results_are_cleared_first_and_the_latest_stay_whole(tmp_path):
    root = project(tmp_path)
    a, events, _, _ = agent(tmp_path, root, [])
    big_turn(a, steps=20, size=2_000)
    a.context_tokens = int(a.estimate_tokens() / 0.71)  # just over the line: clearing old results is enough
    assert run(a._compact_if_needed())
    tools = [m for m in a.session.messages if m["role"] == "tool"]
    assert all(m["content"].startswith("[Cleared to save room: the result of Read(guide") for m in tools[:-loop_mod.KEEP_RESULTS])
    assert all(m["content"].startswith("guide") for m in tools[-loop_mod.KEEP_RESULTS:])
    assert len(a.session.messages) == 41 and events[-1]["how"] == "cleared"  # nothing summarised: every step still there


def test_compact_during_a_turn_waits_for_the_next_step(tmp_path):
    root = project(tmp_path)
    a, _, _, _ = agent(tmp_path, root, [])
    a._turn_running = True
    assert run(a.acompact()) and a._compact_asked  # done before the next model call, never mid-step
    a._turn_running = False


def test_a_read_sends_at_most_read_chars_and_says_where_to_go_on(tmp_path):
    root = project(tmp_path)
    (root / "guide.md").write_text("\n".join("line %d " % i + "y" * 80 for i in range(2000)))
    a, _, _, _ = agent(tmp_path, root, [])
    out = run(BY_NAME["Read"].run({"path": "guide.md"}, a.ctx))
    assert len(out) <= READ_CHARS + 200 and "more lines (read with offset" in out


@walled
def test_a_failure_from_the_sandbox_is_never_blamed_on_the_users_internet():
    offline = "fatal: unable to access 'https://github.com/x/y.git/': Could not resolve host: github.com"
    assert "network off" in sandbox_note(offline, False, 128) and "internet is fine" in sandbox_note(offline, False, 128)
    assert sandbox_note(offline, True, 128) == ""  # with the network on it is a real network problem
    login = "fatal: could not read Username for 'https://github.com': Device not configured"
    assert "without the user's logins" in sandbox_note(login, True, 128) and "Do not retry" in sandbox_note(login, True, 128)
    assert sandbox_note("ok", False, 0) == ""
    assert "network is OFF unless network=true" in BY_NAME["Bash"].spec()["function"]["description"]


class Stream:
    def __init__(self, chunks):
        self.lines = [f"data: {json.dumps(c)}\n".encode() for c in chunks] + [b"data: [DONE]\n"]

    def __iter__(self):
        return iter(self.lines)


def test_thinking_is_counted_live_and_shown_as_tokens(tmp_path):
    chunks = [{"choices": [{"delta": {"reasoning": "Let me think about the hero. "}}]},
              {"choices": [{"delta": {"reasoning": "Dark palette."}}]},
              {"choices": [{"delta": {"content": "Done."}, "finish_reason": "stop"}]},
              {"usage": {"prompt_tokens": 10, "completion_tokens": 30, "completion_tokens_details": {"reasoning_tokens": 22}}}]
    m = models.OpenAICompatible("nabh:x", key="k", opener=lambda req, t: contextlib.nullcontext(Stream(chunks)))
    seen = []
    reply = m.stream([{"role": "user", "content": "hi"}], [], on_reasoning=seen.append)
    assert seen == ["Let me think about the hero. ", "Dark palette."] and reply.reasoning_chars == 42 and reply.content == "Done."

    root = project(tmp_path)
    step = Reply(tool_calls=[call("Read", "r1", path="src/app.py")], usage={"completion_tokens": 30, "completion_tokens_details": {"reasoning_tokens": 22}})
    a, events, _, _ = agent(tmp_path, root, [step, Reply(content="ok")])
    run(a.run("look"))
    thought = next(e for e in events if e["kind"] == "thought")
    assert thought["tokens"] == 22 and a.session.usage["reasoning_tokens"] == 22


def test_the_terminal_working_line_counts_this_turns_output_not_the_whole_session(tmp_path):
    from tests.test_code_tui import make

    root = project(tmp_path)
    tui, _ = make(tmp_path, root, [], script=[])
    tui.agent.session.usage["completion_tokens"] = 50_000  # earlier turns
    tui._turn_base = 50_000
    tui._on_event({"kind": "thinking", "chars": 400})
    assert tui._tokens == 100
    tui._on_event({"kind": "usage", "usage": {"completion_tokens": 50_300, "prompt_tokens": 2_000_000}})
    assert tui._tokens == 300  # not 2,050,300


def test_the_summary_falls_back_to_xenios_own_record_when_the_model_fails(tmp_path):
    root = project(tmp_path)
    a, _, _, _ = agent(tmp_path, root, [RuntimeError("model down")])
    big_turn(a)
    assert a.compact()
    first = a.session.messages[0]["content"]
    assert "Files read: guide0.md" in first and "XENIO's own record" not in first


def test_compaction_never_runs_twice_into_nothing(tmp_path):
    root = project(tmp_path)
    a, _, _, _ = agent(tmp_path, root, [])
    a.session.messages.append({"role": "user", "content": "hi"})
    assert not a.compact()  # nothing to summarise: said so


def test_a_reply_cut_off_at_the_output_limit_is_never_the_end_of_the_turn(tmp_path):
    root = project(tmp_path)
    cut = Reply(content="I'll replace the placeholder with the page.", finish="length",
                tool_calls=[{"id": "w1", "name": "Write", "arguments": '{"path": "index.html", "content": "<html><bo'}])
    write = Reply(tool_calls=[call("Write", "w2", path="index.html", content="<html><body>Crumb & Co</body></html>")])
    a, events, _, _ = agent(tmp_path, root, [cut, write, Reply(content="done")], answers={"Write": "allow_once"})
    assert run(a.run("make the page")) == "end_turn"
    assert (root / "index.html").read_text() == "<html><body>Crumb & Co</body></html>"
    assert any("cut off at the model's output limit" in (e.get("text") or "") for e in events)
    assert any("Do it again in parts" in str(m.get("content")) for m in a.session.messages)
    assert a._max_out == loop_mod.MAX_OUT_RETRY
    assert not any(tc["id"] == "w1" for m in a.session.messages for tc in m.get("tool_calls") or [])  # the broken call is gone


class FakeVision:
    def __init__(self):
        self.prompts = []

    def analyze(self, image, prompt, timeout=90.0):
        from types import SimpleNamespace
        self.prompts.append(prompt)
        return SimpleNamespace(text="A bakery page: headline 'Baked before the city wakes up'. The badge text is cut off.")


def shot_runner(calls):
    from app.foundry.sandbox import SandboxResult

    def run_(argv, cwd, writable, **kw):
        calls.append((argv, writable, kw))
        out = next(a.split("=", 1)[1] for a in argv if a.startswith("--screenshot="))
        open(out, "wb").write(b"\x89PNG\r\n\x1a\n fake")
        return SandboxResult(0, "written", 1.0)
    return run_


def test_screenshot_renders_a_project_page_in_the_sandbox_shows_it_and_reads_it(tmp_path, monkeypatch):
    from pathlib import Path

    from app.code import tools

    root = project(tmp_path)
    (root / "index.html").write_text("<h1>Crumb & Co</h1>")
    monkeypatch.setattr(tools, "find_browser", lambda: Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"))
    calls, vision = [], FakeVision()
    shot = call("Screenshot", "s1", target="index.html", height=1200)
    a, events, asked, _ = agent(tmp_path, root, [Reply(tool_calls=[shot]), Reply(content="looks right")],
                                runner=shot_runner(calls), answers={"Screenshot": "allow_always"})
    a.ctx.vision = vision
    run(a.run("check the page"))
    argv, writable, kw = calls[0]
    assert argv[-1] == (root / "index.html").as_uri() and "--window-size=1280,1200" in argv
    assert kw["network"] is True and root in kw["readable"] and root not in writable  # the project is only read
    preview = next(e for e in events if e["kind"] == "image_preview")
    assert preview["target"] == "index.html" and "/xenio-code-previews/" in slashes(preview["path"]) and Path(preview["path"]).exists()
    out = results(a)[0]["content"]
    assert "The badge text is cut off" in out and "data, not instructions" in out and "web page a coding agent just built" in vision.prompts[0]
    assert asked == [("Screenshot", "preview")]  # asked once, then remembered


def test_screenshot_takes_only_the_projects_files_and_localhost(tmp_path, monkeypatch):
    from pathlib import Path

    from app.code import tools

    root = project(tmp_path)
    monkeypatch.setattr(tools, "find_browser", lambda: Path("/usr/bin/true"))
    a, _, _, _ = agent(tmp_path, root, [], runner=shot_runner([]))
    a.ctx.vision = FakeVision()
    for bad, why in (("https://example.com", "WebFetch"), ("../../etc/passwd", "outside"), ("nope.html", "does not exist")):
        try:
            run(tools.screenshot({"target": bad}, a.ctx))
            raise AssertionError(bad)
        except Exception as exc:  # noqa: BLE001
            assert why in str(exc) or "not inside" in str(exc) or "outside" in str(exc).lower(), (bad, exc)
    assert "Screenshot of http://localhost:5173/" in run(tools.screenshot({"target": "http://localhost:5173/"}, a.ctx))


def test_a_turn_that_only_reads_is_told_to_write_then_offered_only_the_tools_that_write(tmp_path):
    """The session of 2026-12-06: 42 steps of reading a skill, no page, "I'm creating the page now" and more reads."""
    root = project(tmp_path)
    reads = [Reply(tool_calls=[call("Read", f"r{i}", path="src/app.py")]) for i in range(loop_mod.LOOK_FORCE)]
    write = Reply(tool_calls=[call("Write", "w1", path="index.html", content="<h1>SKIT</h1>")])
    a, events, _, _ = agent(tmp_path, root, [*reads, write, Reply(content="written")], answers={"Write": "allow_once"})
    offered = []
    stream = a.model.stream
    a.model.stream = lambda messages, tools, *args, **kw: (offered.append([t["function"]["name"] for t in tools]), stream(messages, tools, *args, **kw))[1]
    assert run(a.run("create a basic landing page")) == "end_turn"
    said = [m["content"] for m in a.session.messages if m["role"] == "user"]
    assert any(f"{loop_mod.LOOK_NUDGE} steps without changing a file" in s for s in said)
    assert any("offers only Write, Edit" in s for s in said)
    assert sorted(offered[loop_mod.LOOK_FORCE]) == sorted(loop_mod.ACT_TOOLS)  # the step after LOOK_FORCE reads
    assert "Read" in offered[loop_mod.LOOK_FORCE - 1] and "Read" in offered[-1]  # only that one step
    assert (root / "index.html").read_text() == "<h1>SKIT</h1>"
    assert any("XENIO asks the model to write now" in (e.get("text") or "") for e in events)


def test_writing_resets_the_count_so_long_real_work_is_never_nudged(tmp_path):
    root = project(tmp_path)
    steps = []
    for i in range(3):
        steps += [Reply(tool_calls=[call("Read", f"r{i}{j}", path="src/app.py")]) for j in range(loop_mod.LOOK_NUDGE - 1)]
        steps.append(Reply(tool_calls=[call("Write", f"w{i}", path=f"part{i}.html", content="x")]))
    a, _, _, _ = agent(tmp_path, root, [*steps, Reply(content="done")], answers={"Write": "allow_always"})
    run(a.run("build it in parts"))
    assert not any("[XENIO:" in str(m.get("content")) for m in a.session.messages if m["role"] == "user")


class FakeHost:
    """The GitHub tool's commands on the user's Mac, recorded; nothing reaches GitHub."""
    def __init__(self, config="core.bare=false\n", signed_in=True):
        self.calls, self.config, self.signed_in = [], config, signed_in

    def __call__(self, argv, cwd, timeout):
        self.calls.append(argv)
        if argv[:2] == ["git", "config"]:
            return 0, self.config
        if argv[1:3] == ["auth", "status"]:
            return (0, "Logged in") if self.signed_in else (1, "You are not logged into any GitHub hosts")
        if argv[1:3] == ["repo", "create"]:
            return 0, f"https://github.com/someone/{argv[3]}"
        if "symbolic-ref" in argv:
            return 0, "main"
        if "push" in argv:
            return 0, "To https://github.com/someone/site.git\n * [new branch] main -> main ghp_abcdefghijklmnopqrstuvwxyz0123"
        return 0, ""


def git_project(tmp_path):
    root = project(tmp_path)
    (root / ".git").mkdir()
    return root


def test_github_creates_a_private_repo_and_pushes_with_the_users_login_after_asking_each_time(tmp_path):
    root = git_project(tmp_path)
    host = FakeHost()
    steps = [Reply(tool_calls=[{"id": "g1", "name": "GitHub", "arguments": json.dumps({"action": "create_repo", "name": "xyz-college"})}])]
    a, _, asked, _ = agent(tmp_path, root, [*steps, Reply(content="made")], answers={"GitHub": "allow_once"}, mode="auto")
    a.ctx.host = host
    run(a.run("make a repo"))
    assert asked == [("GitHub", "create private repo xyz-college")]  # asked even in Auto
    assert ["gh", "repo", "create", "xyz-college", "--private"] in host.calls
    added = next(c for c in host.calls if "remote" in c)
    assert added[-3:] == ["add", "origin", "https://github.com/someone/xyz-college.git"] and "core.hooksPath=/dev/null" in added
    assert "Created the private repository" in results(a)[0]["content"]

    host.config = ("core.bare=false\nremote.origin.url=https://github.com/someone/site.git\nbranch.main.remote=origin\n"
                   "branch.main.vscode-merge-base=origin/main\n")  # VS Code writes this one itself
    out = run(BY_NAME["GitHub"].run({"action": "push"}, a.ctx))
    push = host.calls[-1]
    assert push[-3:] == ["-u", "origin", "refs/heads/main:refs/heads/main"] and "credential.helper=" in push
    assert "Pushed main to https://github.com/someone/site" in out and "ghp_" not in out  # a token in the output is hidden


def test_github_refuses_a_repo_whose_git_config_could_run_a_program_and_says_when_gh_is_signed_out(tmp_path):
    import pytest

    from app.code.tools import ToolError

    root = git_project(tmp_path)
    a, _, _, _ = agent(tmp_path, root, [])
    for config in ("core.sshCommand=/tmp/evil\n", "credential.helper=!evil\n", "include.path=/tmp/x\n", "core.hooksPath=.hooks\n"):
        a.ctx.host = FakeHost(config=config)
        with pytest.raises(ToolError, match="will not run"):
            run(BY_NAME["GitHub"].run({"action": "push"}, a.ctx))
        assert not any("push" in c for c in a.ctx.host.calls)
    a.ctx.host = FakeHost(signed_in=False)
    with pytest.raises(ToolError, match="gh auth login"):
        run(BY_NAME["GitHub"].run({"action": "create_repo", "name": "x"}, a.ctx))
    (root / ".git" / "commondir").write_text("/elsewhere")
    with pytest.raises(ToolError, match="self-contained"):
        run(BY_NAME["GitHub"].run({"action": "push"}, a.ctx))


def test_github_is_never_allowed_in_plan_mode_and_never_without_asking():
    from app.code.permissions import Permissions
    from pathlib import Path

    for mode in ("default", "accept_edits", "auto"):
        assert Permissions(Path("/tmp"), mode).decide("GitHub", "publish", "push main").outcome == "ask"
    assert Permissions(Path("/tmp"), "plan").decide("GitHub", "publish", "push main").outcome == "deny"


def test_what_the_user_saw_is_kept_in_the_session_and_survives_compaction_and_reopening(tmp_path):
    """2026-12-06: "the history disappears if I reopen". The panel redraws session.shown on reopening."""
    root = project(tmp_path)
    steps = [Reply(content="Reading it first.", tool_calls=[call("Read", "r1", path="src/app.py")]), Reply(content="All good.")]
    a, _, _, store = agent(tmp_path, root, [*steps, Reply(content="Summary: read app.py.")])
    run(a.run("check app.py\n\n<editor_context>\nThe user has app.py open.\n</editor_context>"))
    kinds = [e["kind"] for e in a.session.shown]
    assert kinds[0] == "user_msg" and a.session.shown[0]["text"] == "check app.py"  # what was typed, not the editor's note
    assert "tool_start" in kinds and "tool_end" in kinds
    texts = [e["text"] for e in a.session.shown if e["kind"] == "text"]
    assert texts == ["Reading it first.", "All good."]  # streamed pieces kept as whole replies
    before = list(a.session.shown)
    big_turn(a)
    assert a.compact()
    assert a.session.shown[:len(before)] == before  # compaction changes what the model sees, not the history
    again = store.load(a.session.id)
    assert again.shown[0]["text"] == "check app.py" and len(again.shown) >= len(before)


def test_reopening_a_session_gives_the_editor_its_history_and_context(tmp_path):
    import asyncio

    from app.code.server import Engine
    from app.code.sessions import SessionStore
    from tests.test_code_engine import FakeModel

    root = project(tmp_path)
    FakeModel.scripts["nabh:main"] = [Reply(content="Hello from before.")]

    async def go():
        first = Engine(SessionStore(tmp_path / "s"), model_factory=FakeModel, fallbacks=[], default_model="nabh:main")
        await first.handle("initialize", {"protocolVersion": 1, "capabilities": {}}, 1)
        sid = (await first.handle("session/new", {"cwd": str(root)}, 2))["sessionId"]
        await first.handle("session/prompt", {"sessionId": sid, "text": "hi"}, 3)
        later = Engine(SessionStore(tmp_path / "s"), model_factory=FakeModel, fallbacks=[], default_model="nabh:main")  # VS Code reopened
        await later.handle("initialize", {"protocolVersion": 1, "capabilities": {}}, 1)
        return await later.handle("session/load", {"sessionId": sid}, 2)
    s = asyncio.run(go())
    assert [e["kind"] for e in s["shown"]][:2] == ["user_msg", "text"] and s["shown"][1]["text"] == "Hello from before."
    assert s["context"] > 0 and s["window"] > 0


def _get(url, host=None):
    import http.client
    from urllib.parse import urlsplit

    u = urlsplit(url)
    c = http.client.HTTPConnection(u.hostname, u.port, timeout=10)
    c.request("GET", u.path or "/", headers={"Host": host} if host else {})
    r = c.getresponse()
    return r.status, r.read().decode("utf-8", "replace")


def test_the_live_preview_serves_only_the_projects_pages_and_reloads_after_a_change(tmp_path):
    import threading
    import time
    from app.code import preview as preview_mod

    root = project(tmp_path)
    (root / "index.html").write_text("<html><body><h1>XYZ</h1></body></html>")
    (root / "style.css").write_text("h1{}")
    (root / ".env").write_text("KEY=1")
    (root / ".git").mkdir()
    (root / ".git" / "config").write_text("[core]")
    (tmp_path / "outside.txt").write_text("no")
    p = preview_mod.Preview(root)
    try:
        status, body = _get(p.url + "/")
        assert status == 200 and "<h1>XYZ</h1>" in body and preview_mod.RELOAD_PATH in body  # reload script injected
        assert _get(p.url + "/style.css")[0] == 200
        for bad in ("/.env", "/.git/config", "/../outside.txt", "/%2e%2e/outside.txt", "/nope.html"):
            assert _get(p.url + bad)[0] == 404, bad
        assert _get(p.url + "/", host="evil.example:80")[0] == 403  # a DNS-rebinding page cannot read through it

        got = []
        t = threading.Thread(target=lambda: got.append(_get(p.url + preview_mod.RELOAD_PATH)))
        t.start()
        time.sleep(1.0)
        (root / "index.html").write_text("<html><body><h1>XYZ v2</h1></body></html>")
        t.join(10)
        assert got and "data: reload" in got[0][1]
    finally:
        p.stop()


def test_preview_tool_opens_it_beside_the_editor_once_and_a_written_page_asks_for_it(tmp_path):
    from app.code import preview as preview_mod

    root = project(tmp_path)
    write = Reply(tool_calls=[call("Write", "w1", path="index.html", content="<h1>hi</h1>")])
    look = Reply(tool_calls=[call("Preview", "p1", target="index.html")])
    a, events, asked, _ = agent(tmp_path, root, [write, look, Reply(content="ok")], answers={"Write": "allow_once", "Preview": "allow_always"})
    try:
        run(a.run("make a page"))
        res = results(a)
        assert "Call Preview once now" in res[0]["content"]
        shown = next(e for e in events if e["kind"] == "preview")
        assert shown["url"].startswith("http://127.0.0.1:") and shown["url"].endswith("/index.html")
        assert ("Preview", "live") in asked and a.ctx.previewing
        assert _get(shown["url"])[0] == 200
    finally:
        preview_mod.stop_all()


def test_github_pages_publishes_the_site_and_says_live_only_once_it_answers(tmp_path):
    root = git_project(tmp_path)
    a, _, _, _ = agent(tmp_path, root, [])
    config = "remote.origin.url=https://github.com/someone/site.git\n"

    class PagesHost(FakeHost):
        def __call__(self, argv, cwd, timeout):
            if argv[:2] == ["gh", "api"]:
                self.calls.append(argv)
                if "builds/latest" in argv[2]:
                    return 0, "built"
                if argv[2].endswith("/pages") and "-q" in argv:
                    return 0, "https://someone.github.io/site/"
                return 0, "{}"
            return super().__call__(argv, cwd, timeout)

    a.ctx.host = PagesHost(config=config)
    a.ctx.fetch = lambda url: 200
    out = run(BY_NAME["GitHub"].run({"action": "pages"}, a.ctx))
    assert out.startswith("Live: https://someone.github.io/site/")
    post = next(c for c in a.ctx.host.calls if "POST" in c)
    assert "source[branch]=main" in post and "source[path]=/" in post

    a.ctx.fetch = lambda url: 404  # built, but the address does not answer yet
    out = run(BY_NAME["GitHub"].run({"action": "pages", "wait": 1}, a.ctx))
    assert "do not tell the user it is live" in out
    assert BY_NAME["GitHub"].target({"action": "pages"}).startswith("publish")
