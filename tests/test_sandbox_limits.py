"""Memory and processes of a sandboxed run, tested for real: a run that wants too much is stopped, all of it, and one that cannot be limited does not start."""

import os
import signal
import sys
import threading
import time

import pytest

from app.engineering import verify
from app.foundry import limits, sandbox
from app.foundry.limits import Limits
from app.teacher import sandbox as lessons
from tests.where import walled

needs_sandbox = pytest.mark.skipif(not sandbox.available(), reason="needs a sandbox")
PYTHON = "/usr/bin/python3"
HOG = "import time\nkept = []\nwhile True:\n    kept.append(bytearray(b'x' * 20_000_000))\n    time.sleep(0.01)\n"
SMALL = Limits(memory_mb=300, processes=30)


@pytest.fixture
def work(tmp_path):
    folder = tmp_path / "work"
    folder.mkdir()
    return folder


def python(work, code, **kw):
    (work / "run.py").write_text(code)
    out = sandbox.run([PYTHON, "run.py"], work, [work], timeout=kw.pop("timeout", 40), limits=kw.pop("limits", SMALL), **kw)
    out.output = "".join(line for line in out.output.splitlines(keepends=True) if "xcrun_db" not in line)  # Apple's python3 says on some Macs (GitHub's) that it has no cache
    return out


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def gone(pid: int, seconds: float = 5) -> bool:
    until = time.monotonic() + seconds
    while alive(pid) and time.monotonic() < until:
        time.sleep(0.05)
    return not alive(pid)


@needs_sandbox
class TestMemory:
    def test_a_runaway_is_stopped_and_the_output_says_why(self, work):
        out = python(work, "print('started', flush=True)\n" + HOG)
        assert out.stopped == "memory" and not out.ok and not out.timed_out and out.seconds < 30
        assert out.output.startswith("started") and "more than 300 MB of memory" in out.output

    def test_it_is_counted_over_everything_the_run_started(self, work):
        part = "import time; kept = bytearray(b'x' * 90_000_000); time.sleep(20)"  # each one alone is far below the limit
        out = python(work, f"import subprocess, sys\nps = [subprocess.Popen([sys.executable, '-c', {part!r}]) for _ in range(5)]\n[p.wait() for p in ps]\n")
        assert out.stopped == "memory"

    def test_it_cannot_be_left_by_leaving_the_group(self, work):
        code = ("import os, sys, time\n"
                "if os.fork() == 0:\n    os.setsid()\n    if os.fork() == 0:\n        open('pid', 'w').write(str(os.getpid()))\n"
                + "".join("        " + line + "\n" for line in HOG.splitlines()) + "    os._exit(0)\n"
                "time.sleep(30)\n")
        out = python(work, code)
        assert out.stopped == "memory" and gone(int((work / "pid").read_text()))

    def test_an_ordinary_run_is_left_alone(self, work):
        out = python(work, "kept = bytearray(b'x' * 50_000_000)\nprint(len(kept))\n")
        assert out.ok and out.output.strip() == "50000000" and out.stopped == ""


@needs_sandbox
class TestProcesses:
    BOMB = "import os, time\nopen('main', 'w').write(str(os.getpid()))\nwhile True:\n    try:\n        os.fork()\n    except OSError:\n        time.sleep(0.05)\n"

    def test_a_fork_bomb_is_stopped_whole(self, work):
        out = python(work, self.BOMB)
        assert out.stopped == "processes" and "more than 30 processes" in out.output and out.seconds < 30
        assert gone(int((work / "main").read_text()))

    def test_the_kernel_holds_the_line_too(self, work):
        """Even with nobody looking, a run cannot start more than its share."""
        got = sandbox.run(["/bin/bash", "-c", "ulimit -u"], work, [work], limits=SMALL)
        assert 30 <= int(got.output) <= limits.process_ceiling(Limits(300, 30)) + 500

    def test_what_is_left_behind_ends_with_the_run(self, work):
        code = ("import os, time\n"
                "if os.fork() == 0:\n    os.setsid()\n    if os.fork() == 0:\n        for fd in (0, 1, 2):\n            os.close(fd)\n"
                "        open('pid.new', 'w').write(str(os.getpid())); os.rename('pid.new', 'pid'); time.sleep(60)\n    os._exit(0)\n"
                "while not os.path.exists('pid'):\n    time.sleep(0.02)\nprint('done')\n")
        out = python(work, code)
        assert out.ok and out.output == "done\n" and gone(int((work / "pid").read_text()))

    def test_two_runs_do_not_count_each_other(self, work):
        """The mark belongs to one run: the other one is a stranger to it."""
        a = sandbox.spawn(["/bin/sleep", "20"], work, [work], limits=SMALL)
        try:
            out = sandbox.run(["/bin/echo", "fine"], work, [work], limits=Limits(memory_mb=300, processes=5))
            assert out.output == "fine\n" and a.poll() is None  # and the end of one run leaves the other alone
        finally:
            a.kill()
            a.wait()


@needs_sandbox
def test_something_that_keeps_running_is_watched_too(work, tmp_path):
    (work / "run.py").write_text(HOG)
    log = tmp_path / "log"
    process = sandbox.spawn([PYTHON, "run.py"], work, [work], log=log, limits=SMALL)
    process.wait(timeout=40)
    until = time.monotonic() + 5
    while "memory" not in log.read_text() and time.monotonic() < until:
        time.sleep(0.05)
    assert "more than 300 MB of memory" in log.read_text()


@needs_sandbox
def test_what_broke_loose_does_not_keep_a_stopped_command_waiting(work):
    """Killed right after its start: a part of it that has left the group already still holds the output open."""
    (work / "loose.py").write_text("import os, sys, time\nif os.fork() == 0:\n    os.setsid()\n    print('loose', flush=True)\n    time.sleep(40)\ntime.sleep(40)\n")
    begun = time.monotonic()

    def stop_it(proc):
        def later():
            time.sleep(1.0)
            os.killpg(proc.pid, signal.SIGKILL)
        threading.Thread(target=later, daemon=True).start()

    out = sandbox.run([PYTHON, "loose.py"], work, [work], on_start=stop_it, timeout=25)
    assert time.monotonic() - begun < 8 and not out.timed_out and not out.ok


class TestTheOtherRunners:
    @needs_sandbox
    def test_a_projects_tests(self, work, monkeypatch):
        monkeypatch.setenv("XENIO_SANDBOX_MEMORY_MB", "300")
        (work / "test_hog.py").write_text("def test_it():\n" + "".join("    " + line + "\n" for line in HOG.splitlines()))
        done = verify.run(verify.TestCommand("pytest", [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"]), work, timeout=60)
        assert done.status == "error" and "more than 300 MB of memory" in done.detail

    @pytest.mark.skipif("python" not in lessons.available(), reason="needs the macOS sandbox with Python")
    def test_a_lesson(self, monkeypatch):
        monkeypatch.setattr(lessons, "LIMITS", SMALL)
        out = lessons.run("python", HOG)
        assert not out["ok"] and not out["timed_out"] and "more than 300 MB of memory" in out["stderr"]


class TestFailClosed:
    def test_without_limits_nothing_runs(self, work, monkeypatch):
        monkeypatch.setattr(limits, "available", lambda: False)
        with pytest.raises(sandbox.SandboxUnavailable):
            sandbox.run(["/usr/bin/touch", "made"], work, [work])
        with pytest.raises(sandbox.SandboxUnavailable):
            sandbox.spawn(["/usr/bin/touch", "made"], work, [work])
        done = verify.run(verify.TestCommand("make", ["/usr/bin/touch", "made"]), work)
        assert done.status == "blocked" and lessons.available() == {} and not (work / "made").exists()

    @needs_sandbox
    def test_a_run_that_cannot_be_watched_any_more_is_stopped(self, work, monkeypatch):
        def broken(*_a):
            raise OSError("no answer")
        monkeypatch.setattr(limits.Watch, "over", broken)
        out = sandbox.run(["/bin/sleep", "30"], work, [work])
        assert out.stopped == "unwatched" and not out.ok and out.seconds < 5

    @needs_sandbox
    def test_a_limit_the_kernel_refuses_stops_the_command_before_it_starts(self, work, monkeypatch):
        monkeypatch.setattr(limits, "process_ceiling", lambda _l: "nonsense")
        assert not sandbox.run(["/usr/bin/touch", "made"], work, [work]).ok and not (work / "made").exists()


class TestHowMuch:
    def test_the_defaults_fit_the_computer(self, monkeypatch):
        monkeypatch.delenv("XENIO_SANDBOX_MEMORY_MB", raising=False)
        for whole_gb, wanted in ((4, 2048), (8, 4096), (16, 8192), (64, 8192)):
            monkeypatch.setattr(limits.host, "memory_mb", lambda gb=whole_gb: gb * 1024)
            assert limits.default().memory_mb == wanted

    def test_you_can_change_them_but_not_switch_them_off(self, monkeypatch):
        monkeypatch.setenv("XENIO_SANDBOX_MEMORY_MB", "12000")
        monkeypatch.setenv("XENIO_SANDBOX_PROCESSES", "900")
        assert limits.default() == Limits(12000, 900)
        for off in ("0", "-1", "none", ""):
            monkeypatch.setenv("XENIO_SANDBOX_MEMORY_MB", off)
            monkeypatch.setenv("XENIO_SANDBOX_PROCESSES", off)
            assert limits.default().memory_mb >= 2048 and limits.default().processes == limits.PROCESSES


@walled
class TestToolsInTheHomeFolder:
    """A tool kept in ~/bin opened the whole home folder to the sandbox, and one in ~/.local/bin everything in ~/.local, XENIO's own data too."""

    @pytest.fixture
    def home(self, tmp_path, monkeypatch):
        home = (tmp_path / "home").resolve()
        monkeypatch.setenv("HOME", str(home))
        return home

    def tool(self, home, where):
        path = home / where
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("#!/bin/sh\n")
        path.chmod(0o755)
        return path

    @pytest.mark.parametrize("where, opened", [
        ("bin/node", ["bin"]),
        (".local/bin/uv", [".local/bin", ".local/lib"]),
        ("node", ["node"]),
        ("tools/node", ["tools/node"]),
        (".nvm/versions/node/v22/bin/node", [".nvm/versions/node/v22"]),
        ("project/.venv/bin/python", ["project/.venv"]),
    ])
    def test_only_the_tool_is_opened(self, home, where, opened):
        assert sandbox.tool_roots(str(self.tool(home, where))) == [home / o for o in opened]

    def test_a_tool_that_is_not_in_the_home_folder_opens_nothing(self, home):
        assert sandbox.tool_roots("/bin/sh") == []

    def test_the_test_runner_keeps_to_it_too(self, home, work):
        text = verify._sandbox_profile(work, str(self.tool(home, "bin/node")))
        allowed = next(line for line in text.splitlines() if line.startswith("(allow file-read* "))
        assert f'(subpath "{home / "bin"}")' in allowed and f'(subpath "{home}")' not in allowed

    @needs_sandbox
    def test_for_real(self, home, work):
        tool = self.tool(home, "bin/node")
        (home / "private.txt").write_text("private note")
        out = sandbox.run(["/bin/cat", str(home / "private.txt")], work, [work], readable=sandbox.tool_roots(str(tool)), home=home)
        assert not out.ok and "private note" not in out.output
