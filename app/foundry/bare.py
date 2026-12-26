"""Windows: a command that you said yes to, run as you would run it yourself, without the wall of app/foundry/sandbox.py.

Windows has no tool like macOS's sandbox-exec or Linux's bubblewrap, so XENIO never says that there is one. Only XENIO Code comes here, and there every command
that is more than reading asks you first, in Auto mode too (app/code/permissions.py). Agents and skills, which work on their own, still refuse to run code there.

What a run does get: none of your keys, tokens or environment, a home folder of its own so that your logins are not found by accident, a time limit, and a Job
Object, which is how Windows counts and limits everything that a program starts: memory, processes, and an end for all of it."""

from __future__ import annotations

import ctypes
import os
import subprocess
import time
from pathlib import Path

from app import host
from app.foundry import limits as bounds
from app.foundry.sandbox import MAX_OUTPUT, SandboxResult, _said

_KEEP = ("SystemRoot", "SystemDrive", "windir", "ComSpec", "PATHEXT", "PATH", "TEMP", "TMP", "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE", "OS", "ProgramFiles", "ProgramFiles(x86)",
         "ProgramW6432", "ProgramData", "CommonProgramFiles", "LANG")
_QUOTA = 1816  # ERROR_NOT_ENOUGH_QUOTA: the job has as many processes as it may


def available() -> bool:
    return host.WINDOWS


def _env(extra: dict | None) -> dict:
    env = {k: os.environ[k] for k in _KEEP if k in os.environ}
    env.update({"NO_COLOR": "1", "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"})
    env.update(extra or {})
    if home := env.get("HOME"):
        env.update({"USERPROFILE": home, "APPDATA": str(Path(home) / "AppData" / "Roaming"), "LOCALAPPDATA": str(Path(home) / "AppData" / "Local")})
        for name in ("APPDATA", "LOCALAPPDATA"):
            Path(env[name]).mkdir(parents=True, exist_ok=True)
    return env


class Job:
    """Everything that one run starts, held together by Windows. Closing it ends all of it."""

    def __init__(self, limits: bounds.Limits):
        from ctypes import wintypes as w

        class Basic(ctypes.Structure):
            _fields_ = [("a", ctypes.c_int64), ("b", ctypes.c_int64), ("LimitFlags", w.DWORD), ("c", ctypes.c_size_t), ("d", ctypes.c_size_t), ("ActiveProcessLimit", w.DWORD),
                        ("e", ctypes.c_size_t), ("f", w.DWORD), ("g", w.DWORD)]

        class Extended(ctypes.Structure):
            _fields_ = [("Basic", Basic), ("Io", ctypes.c_uint64 * 6), ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                        ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]

        self._kind = Extended
        self.limits = limits
        self.k = k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateJobObjectW.restype, k.CreateJobObjectW.argtypes = ctypes.c_void_p, [ctypes.c_void_p, w.LPCWSTR]
        k.SetInformationJobObject.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, w.DWORD]
        k.QueryInformationJobObject.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, w.DWORD, ctypes.c_void_p]
        k.AssignProcessToJobObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        k.TerminateJobObject.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        k.CloseHandle.argtypes = [ctypes.c_void_p]
        self.handle = k.CreateJobObjectW(None, None)
        rules = Extended()
        rules.Basic.LimitFlags = 0x2000 | 0x200 | 0x8  # ends with its handle, memory of the whole job, number of processes
        rules.Basic.ActiveProcessLimit = limits.processes
        rules.JobMemoryLimit = limits.memory_mb * bounds.MB
        if not self.handle or not k.SetInformationJobObject(self.handle, 9, ctypes.byref(rules), ctypes.sizeof(rules)):
            raise bounds.LimitsUnavailable(f"Windows could not limit this run (error {ctypes.get_last_error()})")

    def take(self, process: subprocess.Popen) -> None:
        if not self.k.AssignProcessToJobObject(self.handle, int(process._handle)):  # type: ignore[attr-defined]
            process.kill()
            raise bounds.LimitsUnavailable(f"Windows could not limit this run (error {ctypes.get_last_error()})")

    def stopped(self) -> str:
        """"memory" when it came to the limit: Windows refuses more and the program usually ends by itself, without saying why."""
        now = self._kind()
        if not self.k.QueryInformationJobObject(self.handle, 9, ctypes.byref(now), ctypes.sizeof(now), None):
            return ""
        return "memory" if now.PeakJobMemoryUsed >= self.limits.memory_mb * bounds.MB * 0.97 else ""

    def end(self) -> None:
        if self.handle:
            self.k.TerminateJobObject(self.handle, 1)

    def close(self) -> None:
        if self.handle:
            self.k.CloseHandle(self.handle)
            self.handle = None


def _start(argv: list[str], cwd: Path, env: dict | None, job: Job, **pipes) -> subprocess.Popen:
    """It starts standing still, so that nothing runs before the limits hold."""
    proc = subprocess.Popen(argv, cwd=str(cwd), env=_env(env), creationflags=host.NO_WINDOW | 0x200 | 0x4, **pipes)  # a group of its own, suspended
    job.take(proc)
    resume = ctypes.WinDLL("ntdll").NtResumeProcess
    resume.argtypes = [ctypes.c_void_p]
    resume(int(proc._handle))  # type: ignore[attr-defined]
    return proc


def run(argv: list[str], cwd: Path, _writable=None, *, timeout: float = 300.0, env: dict | None = None, stdin: str | None = None, on_start=None, limits: bounds.Limits | None = None, **_wall) -> SandboxResult:
    """Takes what sandbox.run takes; what only a wall could do (readable, writable, network) is not promised here."""
    limits = limits or bounds.default()
    started, timed_out, job = time.monotonic(), False, Job(limits)
    try:
        proc = _start(argv, cwd, env, job, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.PIPE if stdin is not None else subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace")
        if on_start is not None:
            on_start(proc)
        try:
            output, _ = proc.communicate(stdin, timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            job.end()
            output, _ = proc.communicate()
        why = job.stopped() if proc.returncode else ""
    finally:
        job.close()  # and with it what the command left running
    output, seconds = (output or "")[-MAX_OUTPUT:], round(time.monotonic() - started, 1)
    if why:
        return SandboxResult(proc.returncode, _said(output, limits.words(why)), seconds, stopped=why)
    return SandboxResult(None if timed_out else proc.returncode, output, seconds, timed_out)


def spawn(argv: list[str], cwd: Path, _writable=None, *, env: dict | None = None, log: Path | None = None, limits: bounds.Limits | None = None, **_wall) -> subprocess.Popen:
    job = Job(limits or bounds.default())
    out = open(log, "ab") if log else subprocess.DEVNULL  # noqa: SIM115 - it lives as long as the process
    try:
        proc = _start(argv, cwd, env, job, stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    finally:
        if log:
            out.close()
    proc.xenio_job = job  # type: ignore[attr-defined] - the job ends with XENIO, or when this process is forgotten
    return proc
