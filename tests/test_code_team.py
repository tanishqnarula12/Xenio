"""XENIO Code, Milestone 7 (team mode): a job handed to XENIO's War Room, followed to one diff, applied only through
XENIO's own approval. The War Room here is a scripted stand-in for XENIO's server; the server's narrow token is tested
against the real UiServer."""

import asyncio
import json
import os
import time
import urllib.error
import urllib.request

import pytest

from app.code import team as T


class FakeWarRoom:
    """XENIO's /api/engineering/runs routes, scripted: a run that plans, waits for a go-ahead, works, finishes."""

    def __init__(self, team_plan=True, finish="done"):
        self.calls = []
        self.request = ""
        self.polls = 0
        self.status = "planning"
        self.team_plan, self.finish = team_plan, finish
        self.events = []

    def __call__(self, method, path, body):
        self.calls.append((method, path))
        if method == "POST" and path == "/engineering/runs":
            self.request = body["request"]
            return {"status": "started"}
        if method == "GET" and path == "/engineering/runs":
            if not self.request:
                return {"runs": []}
            return {"runs": [{"id": "r-1", "request": self.request, "created": time.strftime("%Y-%m-%dT%H:%M:%S")}]}
        if method == "GET" and path == "/engineering/runs/r-1":
            self.polls += 1
            if self.status == "planning":
                self.events.append({"kind": "planned", "text": "Plan: 2 tasks"})
                self.status = "planned" if self.team_plan else "running"
            elif self.status == "running":
                self.events.append({"kind": "task", "text": "Backend engineer finished the API"})
                self.status = self.finish
            return {"id": "r-1", "status": self.status, "events": list(self.events), "plan_summary": "Add the endpoint, then tests",
                    "tasks": [{"id": "t1", "title": "API", "role": "backend"}, {"id": "t2", "title": "Tests", "role": "qa"}],
                    "outcome": "Done: 2 files changed", "verified": True, "diff_stat": " a.py | 2 +-\n 1 file changed"}
        if method == "POST" and path == "/engineering/runs/r-1/approve":
            self.status = "running"
            return {"status": "running"}
        if method == "POST" and path == "/engineering/runs/r-1/cancel":
            self.status = "cancelled"
            return {"status": "cancelled"}
        raise AssertionError((method, path))


def test_a_team_job_is_found_followed_and_approved_once():
    war = FakeWarRoom()
    team = T.Team("http://127.0.0.1:1", "t", opener=war)
    seen, asked = [], []

    async def go():
        since = time.time()
        team.start("add a health endpoint", "/tmp/p")
        job = T.Job(await T.find_run(team, "add a health endpoint", since, poll=0.01))

        async def ask_go(detail):
            asked.append(T.plan_text(detail))
            return True
        return await T.follow(team, job, lambda k, t: seen.append(t), ask_go, poll=0.01)
    job = asyncio.run(go())
    assert job.status == "done" and job.run_id == "r-1" and len(asked) == 1
    assert "Add the endpoint, then tests" in asked[0] and "- API (backend)" in asked[0]
    assert seen == ["Plan: 2 tasks", "Backend engineer finished the API"]
    assert ("POST", "/engineering/runs/r-1/approve") in war.calls
    assert T.outcome_text(job.detail) == "Done: 2 files changed · verified (tests ran) · 1 file changed"


def test_saying_no_to_the_plan_cancels_the_run():
    war = FakeWarRoom()
    team = T.Team("http://127.0.0.1:1", "t", opener=war)

    async def go():
        war.request = "x y z"

        async def no(_):
            return False
        return await T.follow(team, T.Job("r-1"), lambda k, t: None, no, poll=0.01)
    assert asyncio.run(go()).status == "cancelled" and ("POST", "/engineering/runs/r-1/cancel") in war.calls


def test_xenio_code_cannot_push_through_the_team_door():
    team = T.Team("http://127.0.0.1:1", "t", opener=lambda *a: {})
    for act in ("push", "pull_request"):
        with pytest.raises(T.TeamError, match="Mission Control"):
            team.action("r-1", act)
    with pytest.raises(T.TeamError, match="mode must be"):
        team.start("x", "/p", mode="deploy")


def test_no_xenio_running_is_said_plainly(tmp_path):
    with pytest.raises(T.TeamError, match="isn't running"):
        T.Team.find(tmp_path)
    T.bridge_file(tmp_path).parent.mkdir(parents=True)
    T.bridge_file(tmp_path).write_text(json.dumps({"url": "http://127.0.0.1:9", "token": "x", "pid": 99999999}))
    with pytest.raises(T.TeamError, match="stopped"):
        T.Team.find(tmp_path)


def test_the_bridge_file_is_private_and_removed_by_its_own_xenio(tmp_path):
    path = T.write_bridge(tmp_path, "http://127.0.0.1:8765/", "secret-team-token")
    assert oct(path.stat().st_mode & 0o777) == "0o600" and oct(path.parent.stat().st_mode & 0o777) == "0o700"
    found = T.Team.find(tmp_path)
    assert found.url == "http://127.0.0.1:8765" and found.token == "secret-team-token"
    T.remove_bridge(tmp_path)
    assert not path.exists()


# ---- the real server: the team token opens the engineering-run routes and nothing else ---------------------------------


class _Ctl:
    """Enough of UiController for these routes."""
    engineering = object()

    class hub:  # noqa: N801 - what UiServer.stop wakes
        @staticmethod
        def wake_all():
            pass

    def __init__(self):
        self.started = []

    def runs(self):
        return {"available": True, "runs": []}

    def run_start(self, payload):
        self.started.append(payload)
        return {"status": "started"}

    def run_action(self, run_id, action):
        return {"run": run_id, "action": action}

    def __getattr__(self, name):
        raise AssertionError(f"the team token reached {name}")


def _req(port, method, path, token, body=None):
    req = urllib.request.Request(f"http://127.0.0.1:{port}/api/v1{path}", method=method, data=json.dumps(body or {}).encode() if method != "GET" else None,
                                 headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read() or b"{}")


def test_the_team_token_only_opens_the_war_room_routes():
    pytest.importorskip("numpy", reason="XENIO's own server is not part of a --code-only install")
    from app.ui.server import UiServer

    ctl = _Ctl()
    server = UiServer(ctl, port=0)
    server.start()
    try:
        tok, port = server.team_token, server.port
        assert tok and tok != server.token
        assert _req(port, "GET", "/engineering/runs", tok)[0] == 200
        assert _req(port, "POST", "/engineering/runs", tok, {"request": "add a health endpoint", "path": "/p"})[0] == 202
        assert _req(port, "POST", "/engineering/runs/r-123/apply", tok) == (200, {"run": "r-123", "action": "apply"})
        for method, path in [("POST", "/engineering/runs/r-123/push"), ("POST", "/engineering/runs/r-123/pull_request"),
                             ("GET", "/memory"), ("GET", "/models"), ("POST", "/command"), ("GET", "/settings")]:
            code, body = _req(port, method, path, tok)
            assert code == 403 and "War Room" in body["error"], (method, path)
        assert _req(port, "GET", "/engineering/runs", "wrong")[0] == 401
    finally:
        server.stop()


def test_xenio_code_reaches_a_real_server_with_the_bridge(tmp_path):
    pytest.importorskip("numpy", reason="XENIO's own server is not part of a --code-only install")
    from app.ui.server import UiServer

    ctl = _Ctl()
    server = UiServer(ctl, port=0)
    server.start()
    try:
        T.write_bridge(tmp_path, server.url, server.team_token)
        team = T.Team.find(tmp_path)
        assert team.start("tidy the logging", str(tmp_path)) == {"status": "started"}
        assert ctl.started[0]["request"] == "tidy the logging" and team.runs() == []
        assert os.stat(T.bridge_file(tmp_path)).st_mode & 0o077 == 0
    finally:
        server.stop()


# ---- /team end to end: XENIO Code's agent, the scripted War Room ------------------------------------------------------


class WarRoomWithChanges(FakeWarRoom):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.applied = False

    def __call__(self, method, path, body):
        if path == "/engineering/runs/r-1/diff":
            return {"files": [{"status": "M", "path": "a.py"}], "diff": "--- a/a.py\n+++ b/a.py\n-x = 1\n+x = 2"}
        if path == "/engineering/runs/r-1/apply":
            self.applied = True
            return {"applied": ["a.py"]}
        return super().__call__(method, path, body)


def _agent(tmp_path, answers):
    from app.code.loop import Agent
    from app.code.sessions import Session, SessionStore
    from tests.test_code_engine import FakeModel, project

    root = project(tmp_path)
    events, asked = [], []

    async def ask(tool, target, summary):
        asked.append((tool, summary))
        return answers.get(tool, "deny")
    store = SessionStore(tmp_path / "data" / "code" / "sessions")
    agent = Agent(Session(id="xc-t", cwd=str(root), model="nabh:main"), store, ask, events.append, model_factory=FakeModel,
                  home=tmp_path / "home")
    return agent, events, asked


def test_team_job_end_to_end_plan_yes_diff_back_and_applied(tmp_path):
    agent, events, asked = _agent(tmp_path, {"Team": "allow_once", "TeamApply": "allow_once"})
    war = WarRoomWithChanges()
    status = asyncio.run(T.run_job(agent, "add a health endpoint", team=T.Team("http://127.0.0.1:1", "t", opener=war), poll=0.01))
    assert status == "done" and war.applied
    assert [t for t, _ in asked] == ["Team", "TeamApply"] and "a.py" in asked[1][1]
    kinds = [e["kind"] for e in events]
    assert kinds[0] == "team_start" and "team_end" in kinds and kinds[-1] == "team_applied"
    end = next(e for e in events if e["kind"] == "team_end")
    assert end["files"] == [{"status": "M", "path": "a.py"}] and "+x = 2" in end["diff"]
    note = agent.session.messages[-1]["content"]
    assert note.startswith("[War Room run r-1") and "Applied to the working tree" in note


def test_team_job_not_applied_when_you_say_no(tmp_path):
    agent, events, asked = _agent(tmp_path, {"Team": "allow_once"})
    war = WarRoomWithChanges()
    asyncio.run(T.run_job(agent, "add a health endpoint", team=T.Team("http://127.0.0.1:1", "t", opener=war), poll=0.01))
    assert not war.applied and "Not applied to the working tree." in agent.session.messages[-1]["content"]


def test_team_job_without_xenio_says_so(tmp_path):
    agent, events, _ = _agent(tmp_path, {})
    assert asyncio.run(T.run_job(agent, "add a health endpoint", data_dir=tmp_path / "nowhere")) == "unavailable"
    assert events[-1]["kind"] == "error" and "isn't running" in events[-1]["text"]


def test_esc_while_the_war_room_works_cancels_the_run(tmp_path):
    agent, events, _ = _agent(tmp_path, {"Team": "allow_once"})

    class Slow(FakeWarRoom):
        def __call__(self, method, path, body):
            if path == "/engineering/runs/r-1" and self.status == "running":
                agent.cancel()  # you press Esc while the team works
            return super().__call__(method, path, body)
    war = Slow(finish="running")
    status = asyncio.run(T.run_job(agent, "add a health endpoint", team=T.Team("http://127.0.0.1:1", "t", opener=war), poll=0.01))
    assert status == "cancelled" and ("POST", "/engineering/runs/r-1/cancel") in war.calls


def test_slash_team_in_the_terminal(tmp_path, monkeypatch):
    from tests.test_code_tui import make, screen
    from tests.test_code_engine import project

    war = WarRoomWithChanges()
    monkeypatch.setattr(T.Team, "find", classmethod(lambda cls, d: T.Team("http://127.0.0.1:1", "t", opener=war)))
    monkeypatch.setattr(T, "follow", _fast(T.follow))
    root = project(tmp_path)
    tui, console = make(tmp_path, root, ["/team add a health endpoint"], keys=["1", "2"])
    asyncio.run(tui.run())
    out = screen(console)
    assert "War Room(add a health endpoint)" in out and "The War Room's plan" in out and "Add the endpoint, then tests" in out
    assert "+x = 2" in out and not war.applied  # "No, leave them in the War Room"


def _fast(follow):
    async def quick(team, job, on_event, ask_go, poll=2.0, cancelled=None):
        return await follow(team, job, on_event, ask_go, poll=0.01, cancelled=cancelled)
    return quick


def test_session_team_over_the_protocol_streams_the_war_room(tmp_path, monkeypatch):
    from app.code.server import Engine
    from app.code.sessions import SessionStore
    from tests.test_code_engine import FakeModel, project

    war = WarRoomWithChanges(team_plan=False)
    monkeypatch.setattr(T.Team, "find", classmethod(lambda cls, d: T.Team("http://127.0.0.1:1", "t", opener=war)))
    monkeypatch.setattr(T, "follow", _fast(T.follow))
    root = project(tmp_path)

    async def go():
        engine = Engine(SessionStore(tmp_path / "s"), model_factory=FakeModel, fallbacks=[])
        sent = []
        engine.conn = type("C", (), {"notify": lambda self, m, p: sent.append(p["update"])})()
        await engine.handle("initialize", {"protocolVersion": 1, "capabilities": {}}, 1)
        sid = (await engine.handle("session/new", {"cwd": str(root)}, 2))["sessionId"]
        done = await engine.handle("session/team", {"sessionId": sid, "request": "add a health endpoint"}, 3)
        return done, sent
    done, sent = asyncio.run(go())
    assert done == {"status": "done"} and not war.applied  # no editor to say yes: nothing applied
    assert [u["kind"] for u in sent if u["kind"].startswith("team")][:1] == ["team_start"]
    assert any(u["kind"] == "team_end" and u["files"] for u in sent)
