"""XENIO Code's evals (Milestone 8): a fixed set of real tasks, run the same way before and after a change, so "better"
is a number (HARNESS_PLAN section 4).

Each task (evals/code/tasks/<name>/) is a small repository (``repo/``), a request (``task.json``), a hidden check
(``check/check_hidden.py``, never shown to the agent) and a reference ``solution/``: the check must fail on the repo as
given and pass on the solution (tests/test_code_evals.py proves both, so a task can't be unfair or trivially passed).

A run copies the repo to a fresh folder (git, one commit), runs ``xenio code -p <request> --mode auto`` headless with
its own data folder (your sessions are not touched), then runs the hidden check there. Recorded per task: passed, time,
tokens, tool calls (and failed ones), the model that answered, files changed, and whether a test file the agent was
given was weakened (a test that existed and lost lines).

    python -m app.code.evals run [--model M] [--tasks a,b] [--repeat N] [--out evals/code/results]
    python -m app.code.evals compare BEFORE.json AFTER.json
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parents[2]
TASKS = HERE / "evals" / "code" / "tasks"
RESULTS = HERE / "evals" / "code" / "results"


@dataclass
class Task:
    name: str
    prompt: str
    category: str
    timeout: float
    folder: Path
    level: str = "standard"
    allow: tuple[str, ...] = ()  # what a user would say yes to when asked (Auto still asks before deleting files)

    @classmethod
    def load(cls, folder: Path) -> "Task":
        spec = json.loads((folder / "task.json").read_text())
        return cls(folder.name, spec["prompt"], spec.get("category", ""), float(spec.get("timeout", 300)), folder,
                   spec.get("level", "standard"), tuple(spec.get("allow") or ()))


@dataclass
class Result:
    task: str
    category: str
    passed: bool
    seconds: float
    level: str = "standard"
    model: str = ""
    stop: str = ""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cached_tokens: int = 0
    tool_calls: int = 0
    failed_tools: int = 0
    files_changed: list[str] = field(default_factory=list)
    weakened_tests: list[str] = field(default_factory=list)
    check_output: str = ""
    error: str = ""


def tasks(names: list[str] | None = None, root: Path = TASKS) -> list[Task]:
    found = [Task.load(d) for d in sorted(root.iterdir()) if (d / "task.json").exists()]
    if names:
        unknown = set(names) - {t.name for t in found}
        if unknown:
            raise SystemExit(f"no such task: {', '.join(sorted(unknown))}")
        found = [t for t in found if t.name in names]
    return found


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True,
                          env={**os.environ, "GIT_AUTHOR_NAME": "eval", "GIT_AUTHOR_EMAIL": "eval@example.com",
                               "GIT_COMMITTER_NAME": "eval", "GIT_COMMITTER_EMAIL": "eval@example.com"}).stdout


def prepare(task: Task, into: Path, overlay: Path | None = None) -> Path:
    """The task's repo in a fresh git folder (``overlay``: files laid on top, e.g. the reference solution)."""
    work = into / task.name
    shutil.copytree(task.folder / "repo", work)
    _git(work, "init", "-q", "-b", "main")
    _git(work, "add", "-A")
    _git(work, "commit", "-qm", "the task as given")
    if overlay is not None:
        shutil.copytree(overlay, work, dirs_exist_ok=True, ignore=shutil.ignore_patterns(".delete"))
        gone = overlay / ".delete"  # files the solution removes, one per line
        for name in (gone.read_text().split() if gone.exists() else []):
            (work / name).unlink()
    return work


def check(task: Task, work: Path, timeout: float = 120) -> tuple[bool, str]:
    """The hidden check, run in the work folder from outside it (the agent never saw it)."""
    script = task.folder / "check" / "check_hidden.py"
    try:
        done = subprocess.run([sys.executable, str(script)], cwd=work, capture_output=True, text=True, timeout=timeout,
                              env={**os.environ, "PYTHONPATH": str(work), "PYTHONDONTWRITEBYTECODE": "1"})
    except subprocess.TimeoutExpired:
        return False, "the check timed out"
    return done.returncode == 0, (done.stdout + done.stderr).strip()[-1500:]


def _changes(work: Path) -> tuple[list[str], list[str]]:
    """Files changed since the task was given, and given test files that lost lines (weakened)."""
    _git(work, "add", "-A")
    files = [f for f in _git(work, "diff", "--cached", "--name-only").split() if "__pycache__" not in f]
    weakened = []
    for row in _git(work, "diff", "--cached", "--numstat").splitlines():
        added, removed, path = row.split("\t", 2)
        name = Path(path).name
        if (name.startswith("test") or name.endswith("_test.py") or name == "test.js") and removed != "-" and int(removed) > int(added):
            weakened.append(path)
    return files, weakened


def run_one(task: Task, model: str = "", into: Path | None = None, launcher: Path | None = None) -> Result:
    into = into or Path(tempfile.mkdtemp(prefix="xenio-eval-"))
    work = prepare(task, into)
    data = into / f"{task.name}-data"
    cmd = [str(launcher or HERE / "bin" / "xenio"), "code", "-p", task.prompt, "--mode", "auto", "--output-format", "json",
           "--cwd", str(work)]
    if model:
        cmd += ["--model", model]
    for rule in task.allow:
        cmd += ["--allow", rule]
    started = time.monotonic()
    out: dict = {}
    error = ""
    try:
        done = subprocess.run(cmd, cwd=work, capture_output=True, text=True, timeout=task.timeout,
                              env={**os.environ, "XENIO_DATA_DIR": str(data)})
        line = next((x for x in reversed(done.stdout.splitlines()) if x.startswith("{")), "")
        out = json.loads(line) if line else {}
        if not out:
            error = (done.stderr or done.stdout).strip()[-600:]
    except subprocess.TimeoutExpired:
        error = f"timed out after {task.timeout:.0f}s"
    seconds = round(time.monotonic() - started, 1)
    passed, said = check(task, work)
    files, weakened = _changes(work)
    usage = out.get("usage") or {}
    tools = out.get("tools") or []
    return Result(task.name, task.category, passed and not weakened, seconds, task.level, out.get("model", model), out.get("stopReason", ""),
                  int(usage.get("prompt_tokens", 0)), int(usage.get("completion_tokens", 0)), int(usage.get("cached_tokens", 0)),
                  len(tools), sum(1 for t in tools if not t.get("ok")), files, weakened, said, error)


def summary(results: list[Result]) -> dict:
    n = len(results) or 1
    return {"tasks": len(results), "passed": sum(r.passed for r in results), "pass_rate": round(sum(r.passed for r in results) / n, 3),
            "seconds_median": sorted(r.seconds for r in results)[len(results) // 2] if results else 0,
            "tokens_total": sum(r.prompt_tokens + r.completion_tokens for r in results),
            "tool_calls": sum(r.tool_calls for r in results), "failed_tools": sum(r.failed_tools for r in results)}


def table(results: list[Result]) -> str:
    rows = ["| task | level | passed | time | tokens (cached) | tools (failed) | model |", "|---|---|---|---|---|---|---|"]
    for r in results:
        rows.append(f"| {r.task} | {r.level} | {'yes' if r.passed else 'no' + (' (weakened tests)' if r.weakened_tests else '')} | {r.seconds:.0f}s | "
                    f"{r.prompt_tokens + r.completion_tokens:,} ({r.cached_tokens:,}) | {r.tool_calls} ({r.failed_tools}) | {r.model} |")
    s = summary(results)
    rows.append(f"\n**{s['passed']}/{s['tasks']} passed** · median {s['seconds_median']:.0f}s · {s['tokens_total']:,} tokens")
    return "\n".join(rows)


def compare(before: dict, after: dict) -> str:
    b = {r["task"]: r for r in before["results"]}
    a = {r["task"]: r for r in after["results"]}
    rows = ["| task | before | after |", "|---|---|---|"]
    for name in sorted(set(a) | set(b)):
        f = lambda r: "—" if r is None else f"{'pass' if r['passed'] else 'fail'} {r['seconds']:.0f}s"  # noqa: E731
        rows.append(f"| {name} | {f(b.get(name))} | {f(a.get(name))} |")
    sb, sa = before["summary"], after["summary"]
    rows.append(f"\nBefore: {sb['passed']}/{sb['tasks']} · after: {sa['passed']}/{sa['tasks']} · "
                f"tokens {sb['tokens_total']:,} → {sa['tokens_total']:,}")
    return "\n".join(rows)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m app.code.evals")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--model", default="")
    r.add_argument("--tasks", default="")
    r.add_argument("--level", choices=("all", "standard", "hard"), default="all")
    r.add_argument("--repeat", type=int, default=1)
    r.add_argument("--out", default=str(RESULTS))
    r.add_argument("--label", default="")
    c = sub.add_parser("compare")
    c.add_argument("before")
    c.add_argument("after")
    args = p.parse_args(argv)
    if args.cmd == "compare":
        print(compare(json.loads(Path(args.before).read_text()), json.loads(Path(args.after).read_text())))
        return 0
    chosen = [t for t in tasks([t for t in args.tasks.split(",") if t] or None) if args.level in ("all", t.level)]
    results = []
    with tempfile.TemporaryDirectory(prefix="xenio-eval-") as tmp:
        for i in range(args.repeat):
            for t in chosen:
                res = run_one(t, args.model, Path(tmp) / str(i))
                results.append(res)
                print(f"{t.name:18s} {'PASS' if res.passed else 'fail'} {res.seconds:6.1f}s  {res.model}  {res.error[:80]}", flush=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    label = args.label or (args.model or "default").replace("/", "_").replace(":", "_")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    data = {"when": stamp, "model": args.model or "default", "label": label, "summary": summary(results),
            "results": [asdict(x) for x in results]}
    (out / f"{stamp}-{label}.json").write_text(json.dumps(data, indent=1))
    (out / f"{stamp}-{label}.md").write_text(f"# XENIO Code evals · {label} · {stamp}\n\n{table(results)}\n")
    print("\n" + table(results))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
