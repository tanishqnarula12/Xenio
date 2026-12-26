"""How much memory and how many processes a sandboxed run may use, everything it starts counted together.

macOS has no such limit to switch on: it accepts a memory limit (``ulimit -v``) and ignores it. So XENIO looks at each run ten times a second, and
stops all of it when it is over. The number of processes also has a ceiling in the kernel (``ulimit -u``), so a fork bomb stands still until then.

What belongs to a run is asked of the kernel, not guessed from parents or groups, which a program can leave: each run's rules carry a secret mark, and
whatever the run starts inherits those rules for good. When a run ends, what it left behind is stopped too, or it would go on without any limit.

On Linux a run is all that bubblewrap's first process started: it has a process list of its own, so nothing in it can be adopted by a stranger, and when
that first process ends the kernel ends the rest.

If any of this cannot be done, the run is refused.
"""

from __future__ import annotations

import ctypes
import functools
import os
import secrets
import shutil
import signal
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

try:
    import resource
except ImportError:  # Windows: there is no sandbox either (sandbox.why_not), so nothing asks for a limit
    resource = None  # type: ignore[assignment]

LINUX = sys.platform.startswith("linux")
MB = 1024 * 1024
PROCESSES = 400
LOOK_EVERY = 0.1
_FORGET_EVERY = 1.0  # a process id that was somebody else's can be handed to ours later
_THREADS = 8  # Linux: how many a process has, roughly (Node has 11, most have 1)
_MACH_NAME = 2  # sandbox_check's kind of question: may this process look up a service of this name
_QUIET = 0x40000000  # and do not write the answer to the system log


class LimitsUnavailable(Exception):
    pass


def _positive(name: str) -> int:
    try:
        return max(0, int(os.environ.get(name, "") or 0))
    except ValueError:
        return 0


@dataclass(frozen=True)
class Limits:
    memory_mb: int
    processes: int = PROCESSES

    def words(self, what: str) -> str:
        if what == "memory":
            size = f"{self.memory_mb / 1024:g} GB" if self.memory_mb >= 1024 else f"{self.memory_mb} MB"
            return f"XENIO stopped this: it used more than {size} of memory"
        if what == "processes":
            return f"XENIO stopped this: it started more than {self.processes} processes"
        return "XENIO stopped this: its memory and processes could not be watched any more"


def default() -> Limits:
    """Half of this computer's memory, but never less than 2 GB nor more than 8. XENIO_SANDBOX_MEMORY_MB and XENIO_SANDBOX_PROCESSES change it; there is no off."""
    try:
        whole = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") // MB
    except (OSError, ValueError):
        whole = 8192
    return Limits(_positive("XENIO_SANDBOX_MEMORY_MB") or min(8192, max(2048, whole // 2)), _positive("XENIO_SANDBOX_PROCESSES") or PROCESSES)


# ---- asking the kernel ---------------------------------------------------------------------------------------------

@functools.lru_cache(maxsize=1)
def _system():
    """The three calls this needs, or None when this Mac does not have them."""
    if sys.platform != "darwin":
        return None
    try:
        lib = ctypes.CDLL(None)
        lib.sandbox_check.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int]  # the name comes after these, as a variable argument
        lib.sandbox_check.restype = ctypes.c_int
        lib.proc_listallpids.argtypes = [ctypes.c_void_p, ctypes.c_int]
        lib.proc_pid_rusage.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_void_p]
        return lib
    except (OSError, AttributeError):
        return None


def available() -> bool:
    return Path("/proc/self/status").exists() if LINUX else _system() is not None


def _all_pids() -> list[int]:
    lib = _system()
    room = max(0, lib.proc_listallpids(None, 0)) + 512
    found = (ctypes.c_int * room)()
    count = lib.proc_listallpids(found, ctypes.sizeof(found))
    if count <= 0:
        raise LimitsUnavailable("macOS did not list the processes")
    return [pid for pid in found[:count] if pid > 0]


def _memory(pid: int) -> int:
    """What Activity Monitor calls Memory: its own and compressed pages, not files it only reads. 0 when it is gone."""
    usage = (ctypes.c_uint64 * 64)()
    return int(usage[9]) if _system().proc_pid_rusage(pid, 0, ctypes.byref(usage)) == 0 else 0


class Mark:
    """The secret name only this run is forbidden to look up. Everybody else either may (most programs) or may not look up any name at all."""

    def __init__(self) -> None:
        if not available():
            raise LimitsUnavailable("this Mac cannot say what belongs to a sandboxed run, so its memory could not be limited")
        self.name = f"xenio.run.{secrets.token_hex(12)}"
        self.others: set[int] = set()
        self._forget = 0.0

    @property
    def rule(self) -> str:
        """Goes at the end of the profile: the last rule that matches wins."""
        return f'(deny mach-lookup (global-name "{self.name}"))\n'

    def on(self, pid: int) -> bool:
        ask = _system().sandbox_check
        if ask(pid, b"mach-lookup", _MACH_NAME | _QUIET, ctypes.c_char_p(self.name.encode())) != 1:
            return False
        return ask(pid, b"mach-lookup", _MACH_NAME | _QUIET, ctypes.c_char_p(f"{self.name}.other".encode())) == 0

    def pids(self, main: int = 0) -> list[int]:
        now = time.monotonic()
        if now >= self._forget:
            self.others, self._forget = set(), now + _FORGET_EVERY
        ours = []
        for pid in _all_pids():
            if pid in self.others:
                continue
            if self.on(pid):
                ours.append(pid)
            elif pid != main:  # the main one takes on the rules a moment after it starts
                self.others.add(pid)
        return ours

    def memory(self, pids: list[int], _limit: int) -> int:
        return sum(_memory(pid) for pid in pids)

    def end(self, process: subprocess.Popen) -> None:
        """Stops all of it, also what left its group. First everything stands still, so that nothing new starts behind our back, then it is ended."""
        still: set[int] = set()
        until = time.monotonic() + 5
        while time.monotonic() < until:
            try:
                self.others.clear()
                ours = set(self.pids())
            except LimitsUnavailable:
                break
            if not ours:
                break
            moving = ours - still
            for pid in moving or ours:
                _signal(pid, signal.SIGSTOP if moving else signal.SIGKILL)
            still = ours if moving else set()
        if process.poll() is None:  # it was so early that it does not carry the mark yet
            _group(process.pid)


# ---- Linux ---------------------------------------------------------------------------------------------------------

def _parent(pid: int) -> int:
    """0 when it is gone. The name in the middle may hold spaces and brackets, so it is read from the last bracket on."""
    try:
        return int(Path(f"/proc/{pid}/stat").read_text(errors="replace").rpartition(")")[2].split()[1])
    except (OSError, ValueError, IndexError):
        return 0


def _sizes(pid: int, name: str, wanted: tuple[str, ...]) -> int | None:
    """The sum of these lines, in bytes; None when the file may not be read."""
    try:
        lines = Path(f"/proc/{pid}/{name}").read_text(errors="replace").splitlines()
    except OSError:
        return None
    return sum(int(line.split()[1]) * 1024 for line in lines if line.partition(":")[0] in wanted)


class Family:
    """Linux: a run's first process and all that comes from it."""

    rule = ""

    def __init__(self) -> None:
        if not available():
            raise LimitsUnavailable("/proc is missing, so the memory of a sandboxed run could not be limited")
        self.others: set[int] = set()
        self.ours: set[int] = set()
        self._forget = 0.0

    def pids(self, main: int = 0) -> list[int]:
        now = time.monotonic()
        if now >= self._forget:
            self.others, self._forget = set(), now + _FORGET_EVERY
        parents = {pid: _parent(pid) for pid in map(int, filter(str.isdigit, os.listdir("/proc"))) if pid not in self.others}
        ours, found = set(), {main} if parents.get(main) else set()
        while found:
            ours |= found
            found = {pid for pid, parent in parents.items() if parent in found and pid not in ours}
        self.others |= parents.keys() - ours
        self.ours = ours
        return list(ours)

    def memory(self, pids: list[int], limit: int) -> int:
        """Its own pages, shared ones and swapped ones. After a fork both processes count the same pages, so only when the quick sum is over the limit
        are the pages shared out exactly, which takes the kernel longer."""
        quick = {pid: _sizes(pid, "status", ("RssAnon", "RssShmem", "VmSwap")) or 0 for pid in pids}
        if sum(quick.values()) <= limit:
            return sum(quick.values())
        exact = {pid: _sizes(pid, "smaps_rollup", ("Pss_Anon", "Pss_Shmem", "SwapPss")) for pid in pids}
        return sum(quick[pid] if size is None else size for pid, size in exact.items())

    def end(self, process: subprocess.Popen) -> None:
        if process.poll() is None:
            _group(process.pid)


def tracker() -> Mark | Family:
    return Family() if LINUX else Mark()


def shell(argv: list[str], limits: Limits, *, cpu_seconds: int = 0, file_mb: int = 0) -> list[str]:
    """The command, behind the limits the kernel does enforce. If one of them cannot be set, the command does not start."""
    rules = [f"ulimit -t {_at_most(resource.RLIMIT_CPU, int(cpu_seconds))}"] if cpu_seconds else []
    if file_mb:
        block = 1024 if LINUX else 512  # what bash counts in, and macOS's sh
        rules.append(f"ulimit -f {_at_most(resource.RLIMIT_FSIZE, int(file_mb) * MB) // block}")
    rules.append(f"ulimit -u {process_ceiling(limits)}")
    sh = shutil.which("bash", path="/bin:/usr/bin:/run/current-system/sw/bin") or "/bin/bash" if LINUX else "/bin/sh"  # Debian's sh has no ulimit -u
    return [sh, "-c", " && ".join(rules) + ' && exec "$@"', "sh", *argv]


def _at_most(kind: int, wanted: int) -> int:
    """A limit that is already lower stays: raising it is not allowed, and the command would not start."""
    hard = resource.getrlimit(kind)[1]
    return wanted if hard == resource.RLIM_INFINITY else min(hard, wanted)


def process_ceiling(limits: Limits) -> int:
    """The kernel counts all of a user's processes, so it is what runs now and the run's own on top. Linux counts each thread as one."""
    if LINUX:
        threads = 0
        for folder in Path("/proc").glob("[0-9]*"):
            try:
                threads += len(os.listdir(folder / "task"))
            except OSError:
                continue
        return _at_most(resource.RLIMIT_NPROC, threads + limits.processes * _THREADS)
    return _at_most(resource.RLIMIT_NPROC, len(_all_pids()) + limits.processes)


# ---- watching a run ------------------------------------------------------------------------------------------------

@dataclass
class Watch:
    """Looks at one run from its start to its end: ``with Watch(process, tracker, limits) as watch: ...``. ``stopped`` says what it was stopped for."""

    process: subprocess.Popen
    mark: Mark | Family
    limits: Limits
    stopped: str = ""  # "" | memory | processes | unwatched
    _done: threading.Event = field(default_factory=threading.Event)
    _thread: threading.Thread | None = None

    def start(self) -> Watch:
        self._thread = threading.Thread(target=self._look, name="xenio-sandbox-watch", daemon=True)
        self._thread.start()
        return self

    def __enter__(self) -> Watch:
        return self.start()

    def __exit__(self, *_exc) -> None:
        self.close()

    def close(self) -> None:
        self._done.set()
        self._thread.join()
        self.end()

    def over(self) -> str:
        ours = self.mark.pids(self.process.pid)
        if len(ours) > self.limits.processes:
            return "processes"
        most = self.limits.memory_mb * MB
        return "memory" if self.mark.memory(ours, most) > most else ""

    def _look(self) -> None:
        while not self._done.is_set():
            try:
                self.stopped = self.over()
            except Exception:  # noqa: BLE001 - whatever the reason: a run nobody watches is not allowed to go on
                self.stopped = "unwatched"
            if self.stopped:
                self.end()
                return
            self._done.wait(LOOK_EVERY)

    def end(self) -> None:
        self.mark.end(self.process)

    def follow(self, tell) -> None:
        """For something that keeps running after the call that started it: watched until it ends. ``tell(words)`` hears why it was stopped."""
        def look() -> None:
            while not self.stopped and self.process.poll() is None:
                try:
                    self.stopped = self.over()
                except Exception:  # noqa: BLE001 - as above
                    self.stopped = "unwatched"
                if not self.stopped:
                    time.sleep(LOOK_EVERY)
            self.end()
            if self.stopped:
                tell(self.limits.words(self.stopped))

        self._thread = threading.Thread(target=look, name="xenio-sandbox-watch", daemon=True)
        self._thread.start()


def _signal(pid: int, sign: int) -> None:
    try:
        os.kill(pid, sign)
    except OSError:
        pass


def _group(pid: int) -> None:
    try:
        os.killpg(pid, signal.SIGKILL)
    except OSError:
        pass
