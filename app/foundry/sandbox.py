"""A real wall around code XENIO did not write: macOS ``sandbox-exec``, or bubblewrap on Linux (sandbox_linux.py). Used for installing dependencies and for running skills.

Your home folder cannot be read, writes go only where allowed, the network is off unless this step needs it, nothing inherits your environment or keys, and time, memory, processes and file size are limited (limits.py). Where the sandbox is not available, this refuses: it never quietly runs the same thing without it.
"""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from app.foundry import limits as bounds
from app.foundry import sandbox_linux as linux

SANDBOX_EXEC = "/usr/bin/sandbox-exec"
_KEEP_ENV = ("LANG", "LC_ALL", "TERM")
_SYSTEM_PATH = "/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin:/usr/local/bin"
MAX_OUTPUT = 200_000


class SandboxUnavailable(Exception):
    pass


@dataclass
class SandboxResult:
    code: int | None
    output: str
    seconds: float
    timed_out: bool = False
    stopped: str = ""  # "memory" or "processes" when it used more than it may; the output's last line says so in words

    @property
    def ok(self) -> bool:
        return self.code == 0 and not self.timed_out and not self.stopped


def why_not() -> str:
    """Why nothing can run here, in words; "" when it can."""
    if linux.supported():
        return linux.why_not() or ("" if bounds.available() else "/proc is missing")
    if not (sys.platform == "darwin" and os.path.exists(SANDBOX_EXEC)):
        return "this computer has no sandbox XENIO knows (macOS sandbox-exec, or bubblewrap on Linux), so it will not run code it did not write"
    return "" if bounds.available() else "this Mac cannot limit what runs in the sandbox, so XENIO will not run code it did not write"


def available() -> bool:
    return not why_not()


def walled(argv: list[str], cwd: Path, writable: list[Path], *, readable: list[Path] | None = None, network: bool = False, home: Path | None = None, localhost: bool = False, protected: list[Path] | None = None, limits: bounds.Limits, cpu_seconds: int = 0, file_mb: int = 0) -> tuple[list[str], bounds.Mark | bounds.Family]:
    """The command inside the wall, and what finds the processes that belong to it."""
    if not available():
        raise SandboxUnavailable(why_not() or "there is no sandbox here, so XENIO will not run this")
    try:
        tracker, argv = bounds.tracker(), bounds.shell(argv, limits, cpu_seconds=cpu_seconds, file_mb=file_mb)
        if linux.supported():  # there each run has a network of its own, so talking to itself is always possible and reaches nobody else
            return linux.command(argv, cwd, writable, readable=readable, network=network, home=home, protected=protected), tracker
    except (bounds.LimitsUnavailable, OSError) as exc:
        raise SandboxUnavailable(str(exc)) from None
    return [SANDBOX_EXEC, "-p", profile(writable, readable, network, home, localhost, protected) + tracker.rule, *argv], tracker


def _quote(path: Path | str) -> str:
    return '"' + str(Path(path).resolve()).replace("\\", "\\\\").replace('"', '\\"') + '"'


def profile(writable: list[Path], readable: list[Path] | None = None, network: bool = False, home: Path | None = None, localhost: bool = False, protected: list[Path] | None = None) -> str:
    """The rules. In this language the last rule that matches wins, so what is allowed back comes after what is denied."""
    home = Path(home or Path.home())
    lines = ["(version 1)", "(allow default)", f"(deny file-read* (subpath {_quote(home)}))", "(allow file-read-metadata)"]
    open_up = [*writable, *(readable or [])]
    if open_up:
        lines.append("(allow file-read* " + " ".join(f"(subpath {_quote(p)})" for p in open_up) + ")")
    lines.append("(deny file-write*)")
    lines.append("(allow file-write* " + " ".join(f"(subpath {_quote(p)})" for p in writable) + ' (literal "/dev/null") (literal "/dev/tty") (regex #"^/dev/fd/"))')
    if protected:
        lines.append("(deny file-write* " + " ".join(f"(subpath {_quote(p)})" for p in protected) + ")")
    if not network:
        lines.append("(deny network*)")
        if localhost:  # a test server talking to itself, and nothing else. Outbound is matched on where it goes: a rule on the local side let the whole internet through (a test caught that)
            lines.append('(allow network-outbound (remote ip "localhost:*") (remote unix-socket))')
            lines.append('(allow network-bind (local ip "localhost:*"))')
            lines.append('(allow network-inbound (local ip "localhost:*"))')
    return "\n".join(lines) + "\n"


def tool_roots(*programs: str) -> list[Path]:
    """Where a tool's own files live, if that is inside the home folder (uv's Python, nvm's Node): they have to stay readable for it to run at all."""
    found = []
    for program in programs:
        path = shutil.which(program) if not os.path.isabs(program) else program
        if not path:
            continue
        for candidate in (Path(path).resolve(), Path(path)):
            found += install_of(candidate)
    return list(dict.fromkeys(found))


def install_of(program: Path) -> list[Path]:
    """The folders a program in the home folder is installed in: the one above its bin. But ~/bin and ~/.local/bin are shared by everything: above
    them are your home folder itself and ~/.local, where XENIO and other apps keep their data. From those only the programs and their libraries."""
    home = Path.home().resolve()
    if not program.is_relative_to(home):
        return []
    above = program.parent.parent
    if program.parent == home or program == home:
        return [program]
    if above == home:
        return [program.parent] if program.parent.name == "bin" else [program]
    if above == home / ".local":
        return [program.parent, above / "lib"]
    return [above]


def run(argv: list[str], cwd: Path, writable: list[Path], *, readable: list[Path] | None = None, network: bool = False, timeout: float = 300.0, env: dict | None = None, home: Path | None = None, cpu_seconds: int = 900, file_mb: int = 1024, stdin: str | None = None, localhost: bool = False, protected: list[Path] | None = None, on_start=None, limits: bounds.Limits | None = None) -> SandboxResult:
    limits = limits or bounds.default()
    command, mark = walled(argv, cwd, writable, readable=readable, network=network, home=home, localhost=localhost, protected=protected, limits=limits, cpu_seconds=cpu_seconds, file_mb=file_mb)
    clean = {k: os.environ[k] for k in _KEEP_ENV if k in os.environ}  # nothing else: no keys, no tokens, no agent environment
    clean.update({"PATH": _SYSTEM_PATH, "CI": "1", "NO_COLOR": "1"})
    clean.update(env or {})
    started = time.monotonic()
    proc = subprocess.Popen(command, cwd=str(cwd), env=clean, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.PIPE if stdin is not None else subprocess.DEVNULL, text=True, errors="replace", start_new_session=True)
    timed_out = False
    with bounds.Watch(proc, mark, limits) as watch:
        if on_start is not None:
            on_start(proc)
        try:
            output = _until_it_ends(proc, watch, stdin, timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except OSError:
                pass
            watch.end()  # also what left the group and still holds the output open
            output, _ = proc.communicate()
    output, seconds = (output or "")[-MAX_OUTPUT:], round(time.monotonic() - started, 1)
    if watch.stopped:
        return SandboxResult(proc.returncode, _said(output, limits.words(watch.stopped)), seconds, stopped=watch.stopped)
    return SandboxResult(None if timed_out else proc.returncode, output, seconds, timed_out)


def _until_it_ends(proc: subprocess.Popen, watch: bounds.Watch, stdin: str | None, timeout: float) -> str:
    """Its output, once it has ended. When somebody stops it, a part that has left the group already may still hold the output open (seen on Linux when Stop came
    right after the start): that part is ended too, instead of waited for."""
    until, ended = time.monotonic() + timeout, False
    while True:
        try:
            return proc.communicate(stdin, timeout=max(0.0, min(1.0, until - time.monotonic())))[0]
        except subprocess.TimeoutExpired:
            if time.monotonic() >= until:
                raise
            stdin = None  # handed over already
            if not ended and proc.poll() == -signal.SIGKILL:
                ended = True
                watch.end()


def _said(output: str, words: str) -> str:
    return f"{output.rstrip()}\n[{words}]\n".lstrip()


def spawn(argv: list[str], cwd: Path, writable: list[Path], *, readable: list[Path] | None = None, env: dict | None = None, log: Path | None = None, cpu_seconds: int = 7200, limits: bounds.Limits | None = None) -> subprocess.Popen:
    """Something that keeps running, like a preview of an app, inside the same wall. It can talk to itself on localhost and to nothing else. When it uses more
    than it may, it is stopped, and its log says why."""
    limits = limits or bounds.default()
    command, mark = walled(argv, cwd, writable, readable=readable, localhost=True, limits=limits, cpu_seconds=cpu_seconds)
    clean = {k: os.environ[k] for k in _KEEP_ENV if k in os.environ}
    clean.update({"PATH": _SYSTEM_PATH, "NO_COLOR": "1"})
    clean.update(env or {})
    out = open(log, "ab") if log else subprocess.DEVNULL  # noqa: SIM115 - it lives as long as the process

    def tell(words: str) -> None:
        if log:
            with open(log, "ab") as end:
                end.write(f"\n[{words}]\n".encode())

    try:
        proc = subprocess.Popen(command, cwd=str(cwd), env=clean, stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)
        bounds.Watch(proc, mark, limits).follow(tell)
        return proc
    finally:
        if log:
            out.close()
