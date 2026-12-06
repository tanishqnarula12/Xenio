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
    assert preview["target"] == "index.html" and "/xenio-code-previews/" in preview["path"] and Path(preview["path"]).exists()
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
