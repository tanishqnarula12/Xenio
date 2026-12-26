"""Team mode (Milestone 7): XENIO Code hands a job to XENIO's War Room and gets one diff back.

XENIO Code owns its coding loop; the War Room (app/engineering) owns multi-agent work: it plans, splits the job across
role agents in its own isolated workspace, runs the tests and reviews. They meet here, through one narrow door:

* XENIO (``xenio --ui``) writes ``<data>/code/team/token.json`` (0600: url, a token, its pid) when it starts and
  removes it when it stops. The token opens only the engineering-run routes of XENIO's local server
  (app/ui/server.py ``TEAM_ROUTES``): start, follow, the diff, the report, approve, cancel, apply. Not push, not pull
  requests, not anything else. Commands XENIO Code runs cannot read it (the sandbox denies reading the home folder;
  ``token.json`` is a secret by name to XENIO's policy).
* The user's files change only through ``apply``, which XENIO's PermissionGate confirms: the question appears on the
  orb and in Approvals, the same as a War Room job started from the chat.
"""

from __future__ import annotations

import asyncio
import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from app import host

FINAL = {"done", "failed", "cancelled"}
MODES = ("", "change", "plan", "explain", "review", "test")


class TeamError(Exception):
    pass


def bridge_file(data_dir: Path) -> Path:
    return Path(data_dir) / "code" / "team" / "token.json"


def write_bridge(data_dir: Path, url: str, token: str) -> Path:
    """Called by XENIO when its server starts."""
    path = bridge_file(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(path.parent, 0o700)
    tmp = path.with_name(path.name + ".tmp")
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as fh:
        json.dump({"url": url, "token": token, "pid": os.getpid()}, fh)
    os.replace(tmp, path)
    return path


def remove_bridge(data_dir: Path) -> None:
    path = bridge_file(data_dir)
    try:
        if json.loads(path.read_text()).get("pid") == os.getpid():
            path.unlink()
    except (OSError, ValueError):
        pass


def _alive(pid) -> bool:
    try:
        return host.alive(int(pid))
    except (ValueError, TypeError):
        return False


@dataclass
class Team:
    url: str
    token: str
    opener: object = None  # tests: a function (method, path, body) -> dict

    @classmethod
    def find(cls, data_dir: Path) -> "Team":
        path = bridge_file(data_dir)
        try:
            data = json.loads(path.read_text())
        except (OSError, ValueError):
            raise TeamError("XENIO isn't running, so its War Room can't take the job. Start XENIO (`xenio --ui`) and "
                            "try again.") from None
        if not _alive(data.get("pid")) or not str(data.get("url", "")).startswith("http://127.0.0.1:"):
            raise TeamError("XENIO stopped, so its War Room can't take the job. Start XENIO (`xenio --ui`) and try again.")
        return cls(str(data["url"]).rstrip("/"), str(data.get("token") or ""))

    # ---- XENIO's server, over the token's routes ----------------------------------------------------------------------

    def call(self, method: str, path: str, body: dict | None = None, timeout: float = 30.0) -> dict:
        if self.opener is not None:
            return self.opener(method, path, body)
        req = urllib.request.Request(f"{self.url}/api/v1{path}", method=method,
                                     data=json.dumps(body or {}).encode() if method != "GET" else None,
                                     headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - 127.0.0.1 only (checked in find)
                return json.loads(resp.read() or b"{}")
        except urllib.error.HTTPError as exc:
            try:
                why = json.loads(exc.read() or b"{}").get("error")
            except ValueError:
                why = None
            raise TeamError(why or f"XENIO answered {exc.code}") from None
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise TeamError(f"XENIO could not be reached ({getattr(exc, 'reason', exc)})") from None

    def start(self, request: str, path: str, mode: str = "") -> dict:
        if mode not in MODES:
            raise TeamError("mode must be change, plan, explain, review or test")
        return self.call("POST", "/engineering/runs", {"request": request, "path": path, "mode": mode}, timeout=90)

    def runs(self) -> list[dict]:
        return self.call("GET", "/engineering/runs").get("runs") or []

    def detail(self, run_id: str) -> dict:
        return self.call("GET", f"/engineering/runs/{run_id}")

    def diff(self, run_id: str) -> dict:
        return self.call("GET", f"/engineering/runs/{run_id}/diff")

    def action(self, run_id: str, action: str) -> dict:
        if action not in ("approve", "cancel", "apply"):
            raise TeamError(f"XENIO Code can't {action} a War Room run; do it in Mission Control")
        # apply waits for your answer on the orb / in Approvals
        return self.call("POST", f"/engineering/runs/{run_id}/{action}", {}, timeout=900 if action == "apply" else 60)


@dataclass
class Job:
    """One War Room run followed from XENIO Code: what has been said so far, and how it ended."""
    run_id: str = ""
    status: str = "planning"
    seen: int = 0
    detail: dict = field(default_factory=dict)


async def find_run(team: Team, request: str, since: float, timeout: float = 900.0, poll: float = 2.0, cancelled=None) -> str:
    """The run the War Room made for this request (it plans in the background, so `start` has no id yet)."""
    want = " ".join(request.split())[:200]
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if cancelled is not None and cancelled():
            raise TeamError("Stopped waiting. The War Room may still finish planning: see Mission Control")
        for r in await asyncio.to_thread(team.runs):
            if str(r.get("request") or "") == want and _epoch(r.get("created")) >= since - 5:
                return str(r["id"])
        await asyncio.sleep(poll)
    raise TeamError("the War Room did not start a run for this job (see XENIO's notifications)")


def _epoch(stamp) -> float:
    from datetime import datetime

    try:
        return datetime.fromisoformat(str(stamp).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


async def follow(team: Team, job: Job, on_event, ask_go, poll: float = 2.0, cancelled=None) -> Job:
    """Until the run ends: each new War Room event to ``on_event(kind, text)``; a team plan waiting for a go-ahead to
    ``await ask_go(detail) -> bool`` (yes: approve, no: cancel). ``cancelled()`` true: the run is cancelled."""
    asked = False
    while True:
        if cancelled is not None and cancelled():
            await asyncio.to_thread(team.action, job.run_id, "cancel")
            on_event("cancelled", "Asked the War Room to stop")
            cancelled = None
        d = await asyncio.to_thread(team.detail, job.run_id)
        job.detail, job.status = d, str(d.get("status") or "")
        events = d.get("events") or []
        for e in events[job.seen:]:
            on_event(str(e.get("kind") or ""), str(e.get("text") or ""))
        job.seen = len(events)
        if job.status in FINAL:
            return job
        if job.status == "planned" and not asked:
            asked = True
            go = await ask_go(d)
            await asyncio.to_thread(team.action, job.run_id, "approve" if go else "cancel")
            if not go:
                on_event("cancelled", "You said no to the plan")
        await asyncio.sleep(poll)


def plan_text(detail: dict) -> str:
    """The War Room's plan, for a yes/no: the summary, each task with its role, the risks."""
    lines = [str(detail.get("plan_summary") or "The War Room made a plan.")]
    for t in detail.get("tasks") or []:
        lines.append(f"- {t.get('title') or t.get('id')} ({t.get('role') or 'agent'})")
    if detail.get("risks"):
        lines.append("Risks: " + "; ".join(str(r) for r in detail["risks"]))
    return "\n".join(lines)


def outcome_text(detail: dict) -> str:
    bits = [str(detail.get("outcome") or detail.get("status") or "")]
    if detail.get("verified"):
        bits.append("verified (tests ran)")
    if detail.get("diff_stat"):
        bits.append(str(detail["diff_stat"]).strip().splitlines()[-1].strip())
    return " · ".join(b for b in bits if b)


YES = ("allow_once", "allow_always")
MAX_DIFF = 60_000


async def run_job(agent, request: str, mode: str = "", *, data_dir: Path | None = None, team: Team | None = None,
                  poll: float = 2.0) -> str:
    """``/team``: the job goes to the War Room; its progress comes back as events; a team plan waits for your yes (asked
    the way XENIO Code asks anything); the result comes back as one diff, applied to your files only if you say so here
    AND confirm in XENIO (the orb or Approvals). A note goes into the conversation so XENIO Code knows what happened.
    Returns the run's final status ("unavailable" when XENIO isn't running)."""
    emit, ask = agent._emit, agent._ask
    request = " ".join(str(request or "").split())
    if len(request) < 4:
        emit({"kind": "error", "text": "Say what the War Room should do: /team <the job>"})
        return "unavailable"
    try:
        if team is None:
            team = Team.find(data_dir or (Path(agent.store.folder).parents[1] if agent.store else Path.home() / ".local" / "share" / "xenio"))
        agent._stop.clear()
        emit({"kind": "team_start", "request": request, "mode": mode or "detected"})
        since = time.time()
        await asyncio.to_thread(team.start, request, str(agent.root), mode)
        emit({"kind": "team_event", "event": "planning", "text": "The War Room is inspecting the repository and planning"})
        run_id = await find_run(team, request, since, poll=poll, cancelled=agent._stop.is_set)
    except TeamError as exc:
        emit({"kind": "error", "text": str(exc)})
        return "unavailable"

    async def ask_go(detail: dict) -> bool:
        return await ask("Team", f"War Room run {run_id}", plan_text(detail)) in YES

    def said(kind: str, text: str) -> None:
        emit({"kind": "team_event", "run": run_id, "event": kind, "text": text})
    try:
        job = await follow(team, Job(run_id), said, ask_go, poll=poll, cancelled=agent._stop.is_set)
    except asyncio.CancelledError:  # Esc: the run stops too, not only the following
        try:
            await asyncio.to_thread(team.action, run_id, "cancel")
            emit({"kind": "notice", "text": f"Asked the War Room to stop run {run_id}"})
        except TeamError:
            pass
        raise
    except TeamError as exc:
        emit({"kind": "error", "text": f"War Room run {run_id}: {exc}"})
        return "failed"
    try:
        changes = await asyncio.to_thread(team.diff, run_id) if job.status == "done" and job.detail.get("diff_stat") else {}
    except TeamError as exc:
        emit({"kind": "error", "text": f"War Room run {run_id}: {exc}"})
        return "failed"
    files = changes.get("files") or []
    diff = str(changes.get("diff") or "")
    emit({"kind": "team_end", "run": run_id, "status": job.status, "outcome": outcome_text(job.detail),
          "answer": str(job.detail.get("answer") or "")[:20_000], "files": files[:200],
          "diff": diff[:MAX_DIFF], "more": max(0, len(diff) - MAX_DIFF)})
    applied: list = []
    if files:
        summary = f"{len(files)} file(s): " + ", ".join(f["path"] for f in files[:8]) + (" …" if len(files) > 8 else "")
        if await ask("TeamApply", f"War Room run {run_id}", summary) in YES:
            emit({"kind": "notice", "text": "Confirm it in XENIO (the orb, or Mission Control → Approvals) to write the files"})
            try:
                applied = (await asyncio.to_thread(team.action, run_id, "apply")).get("applied") or []
                emit({"kind": "team_applied", "run": run_id, "files": applied})
            except TeamError as exc:
                emit({"kind": "error", "text": f"Not applied: {exc}"})
    note = (f"[War Room run {run_id}, asked from XENIO Code: {request}] {job.status}: {outcome_text(job.detail)}. "
            + (f"Changed: {', '.join(f['path'] for f in files[:30])}. " if files else "")
            + (f"Applied to the working tree (not committed): {len(applied)} file(s)." if applied else
               "Not applied to the working tree." if files else "")
            + (f"\nIts answer: {str(job.detail.get('answer'))[:4000]}" if job.detail.get("answer") else ""))
    agent.session.messages.append({"role": "user", "content": note})
    if agent.store is not None:
        agent.store.save(agent.session)
    return job.status


__all__ = ["run_job", "Team", "TeamError", "Job", "find_run", "follow", "plan_text", "outcome_text", "bridge_file", "write_bridge",
           "remove_bridge", "FINAL"]
