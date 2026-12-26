"""Running a learner's code (V4 phase 3). Only ever because they pressed Run, on their own Mac, in a macOS sandbox that denies the network,
everything in their home folder and any write outside a throwaway folder, with limits on CPU time, memory, processes, output and file size.

Measured: inside it, reading and listing the home folder, writing to it and connecting out all fail, and an endless loop ends at 5 s. If the
sandbox cannot be used, nothing runs: code is never run outside it.
"""

from __future__ import annotations

import os
import functools
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from app import host
from app.foundry import limits as bounds
from app.foundry import sandbox as wall

MAX_CODE = 40_000
MAX_INPUT = 20_000
MAX_OUTPUT = 40_000
CPU_SECONDS = 5
WALL_SECONDS = 10
COMPILE_SECONDS = 25
LIMITS = bounds.Limits(memory_mb=2048, processes=64)
_SANDBOX = "/usr/bin/sandbox-exec"
_TOOLS = "/Library/Developer/CommandLineTools"
_PROFILE = """(version 1)
(deny default)
(allow process-exec*)
(allow process-fork)
(allow signal (target self))
(allow sysctl-read)
(allow mach-lookup)
(allow ipc-posix-shm)
(allow file-read-metadata)
(allow file-read* (subpath "/usr") (subpath "/bin") (subpath "/System") (subpath "/Library/Developer") (subpath "/Library/Apple") (subpath "/Library/Preferences/Logging")
                  (subpath "/private/var/db/dyld") (subpath "/private/var/db/timezone") (subpath "/dev") (subpath "/private/etc") (subpath "/opt/homebrew/bin") (subpath "/opt/homebrew/Cellar") (subpath "/opt/homebrew/opt") (subpath "/opt/homebrew/lib") (subpath "/opt/homebrew/etc")
                  (literal "/") (literal "/private") (literal "/private/tmp") (literal "/tmp") (literal "/var") (literal "/etc") (literal "/opt") (literal "/opt/homebrew"))
(allow file-read* (subpath "{work}"))
(allow file-write* (subpath "{work}") (literal "/dev/null") (literal "/dev/dtracehelper") (literal "/dev/tty"))
(deny network*)
"""
LANGUAGES = {"python": "Python", "javascript": "JavaScript", "c": "C", "cpp": "C++"}
_ALIASES = {"py": "python", "python3": "python", "js": "javascript", "node": "javascript", "nodejs": "javascript", "c++": "cpp", "cxx": "cpp"}
_NOISE = re.compile(r"^.*(?:xcrun_db|couldn't create cache file|xcrun: error: cannot be used within an App Sandbox).*$\n?", re.MULTILINE)


class CodeError(Exception):
    pass


def language_of(name: str) -> str | None:
    wanted = str(name or "").strip().lower()
    wanted = _ALIASES.get(wanted, wanted)
    return wanted if wanted in LANGUAGES else None


def _python() -> str | None:
    if not host.MAC:
        return shutil.which("python3", path="/usr/bin:/bin:/usr/local/bin")
    for candidate in (f"{_TOOLS}/usr/bin/python3", "/usr/bin/python3"):
        if os.path.exists(candidate):
            return candidate
    return None


def _node() -> str | None:
    if not host.MAC:
        return shutil.which("node")
    for candidate in ("/opt/homebrew/bin/node", "/usr/local/bin/node", shutil.which("node")):
        if candidate and os.path.exists(candidate):
            return candidate
    return None


def _clang(cpp: bool) -> str | None:
    if not host.MAC:
        return shutil.which("g++" if cpp else "gcc", path="/usr/bin:/usr/local/bin") or shutil.which("clang++" if cpp else "clang", path="/usr/bin:/usr/local/bin")
    name = "clang++" if cpp else "clang"
    for candidate in (f"{_TOOLS}/usr/bin/{name}", f"/usr/bin/{name}"):
        if os.path.exists(candidate):
            return candidate
    return None


def clang_cpp() -> str | None:
    """clang itself, not only a C++ compiler: the step-through reads its view of the code. Linux has it only where somebody installed it."""
    if host.MAC:
        return _clang(True)
    return next((found for name in ("clang++", *(f"clang++-{n}" for n in range(30, 13, -1))) if (found := shutil.which(name, path="/usr/bin:/usr/local/bin"))), None)


@functools.lru_cache(maxsize=1)
def _sdk() -> list[str]:  # on Linux there is no such folder, so nothing is added
    """An SDK this Mac's linker can really use, found by trying. After a macOS update the Command Line Tools shipped a
    MacOSX27 SDK their own linker could not read ("unknown architecture"), and every C and C++ lesson stopped compiling."""
    folder = Path(_TOOLS) / "SDKs"

    def version(p: Path) -> tuple:
        return tuple(int(x) for x in re.findall(r"\d+", p.name)[:2]) or (0,)

    candidates = sorted((p for p in folder.glob("MacOSX*.sdk") if not p.is_symlink()), key=version, reverse=True)
    for sdk in candidates:
        try:
            with tempfile.TemporaryDirectory() as tmp:
                done = subprocess.run([_clang(False), "-isysroot", str(sdk), "-x", "c", "-", "-o", os.path.join(tmp, "probe")], input="int main(void){return 0;}",
                                      capture_output=True, text=True, timeout=30)
            if done.returncode == 0:
                return ["-isysroot", str(sdk)]
        except (OSError, subprocess.SubprocessError):
            continue
    return []


def available() -> dict:
    """Which languages can really run here."""
    if not (wall.available() if host.LINUX else sys.platform == "darwin" and os.path.exists(_SANDBOX) and bounds.available()):
        return {}
    return {name: LANGUAGES[name] for name, there in (("python", _python()), ("javascript", _node()), ("c", _clang(False)), ("cpp", _clang(True))) if there}


# clang on macOS has no <bits/stdc++.h> (it is GCC's): judge sites have it and learners write it, so each C++ run gets one
STDCXX = "\n".join(f"#include <{h}>" for h in (
    "algorithm", "array", "bitset", "cassert", "cctype", "cfloat", "chrono", "cinttypes", "climits", "cmath", "complex", "cstddef", "cstdint", "cstdio",
    "cstdlib", "cstring", "deque", "fstream", "functional", "iomanip", "ios", "iostream", "istream", "iterator", "limits", "list", "map", "memory",
    "numeric", "optional", "ostream", "queue", "random", "ratio", "regex", "set", "sstream", "stack", "stdexcept", "string", "string_view", "tuple",
    "type_traits", "unordered_map", "unordered_set", "utility", "valarray", "variant", "vector")) + "\n"


def _limits(cpu: int, processes: int) -> None:
    import resource

    resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu))
    resource.setrlimit(resource.RLIMIT_FSIZE, (10_000_000, 10_000_000))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_NPROC, (processes, processes))
    os.setsid()


def _deep_stack() -> None:
    """Linux gives a program 8 MB of stack, and a deep recursion in a right answer needs more: 63 MB, as the linker's option gives it on a Mac."""
    import resource

    most = resource.getrlimit(resource.RLIMIT_STACK)[1]
    want = 63 * 1024 * 1024
    resource.setrlimit(resource.RLIMIT_STACK, (want if most == resource.RLIM_INFINITY else min(want, most), most))


def _sandboxed(argv: list[str], work: str, stdin: str, timeout: float, cpu: int = CPU_SECONDS) -> dict:
    started = time.monotonic()
    env = {"PATH": "/usr/bin:/bin:/opt/homebrew/bin", "HOME": work, "TMPDIR": work, "LANG": "en_US.UTF-8", "PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8"}
    if host.LINUX:
        argv = [str(Path(work) / argv[0]) if argv[0].startswith("./") else argv[0], *argv[1:]]
        command, mark = wall.walled(argv, Path(work), [Path(work)], readable=wall.tool_roots(argv[0]), limits=LIMITS, cpu_seconds=cpu, file_mb=10)
        env["ASAN_OPTIONS"] = "detect_leaks=0"  # Linux only: it would call memory that was never freed an error, which no judge site does
        process = subprocess.Popen(command, cwd=work, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, start_new_session=True, preexec_fn=_deep_stack)
    else:
        mark = bounds.Mark()
        process = subprocess.Popen([_SANDBOX, "-p", _PROFILE.format(work=work) + mark.rule, *argv], cwd=work, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, preexec_fn=functools.partial(_limits, cpu, bounds.process_ceiling(LIMITS)))
    with bounds.Watch(process, mark, LIMITS) as watch:
        try:
            out, err = process.communicate(stdin.encode("utf-8"), timeout=timeout)
            timed_out = False
        except subprocess.TimeoutExpired:
            try:
                os.killpg(process.pid, 9)
            except OSError:
                process.kill()
            watch.end()
            out, err = process.communicate()
            timed_out = True
    code = process.returncode
    cpu_out = code in (-24, -9, 152, 137) and not timed_out and not watch.stopped
    errors = _NOISE.sub("", err.decode("utf-8", "replace"))
    if watch.stopped:
        code, errors = code or -9, f"{errors.rstrip()}\n{LIMITS.words(watch.stopped)}\n".lstrip()
    return {"stdout": out.decode("utf-8", "replace"), "stderr": errors, "exit": code, "timed_out": timed_out or cpu_out, "ms": int((time.monotonic() - started) * 1000)}


_HAS_MAIN = re.compile(r"\b(int|void|signed)\s+main\s*\(")


def run(language: str, code: str, stdin: str = "") -> dict:
    """{"ok", "stdout", "stderr", "exit", "timed_out", "ms", "phase"}. A program that fails is an ordinary result, not an exception.
    C and C++ code with no main() (a lesson's snippet: just a function) is checked to compile and says so, instead of a linker error
    about "_main" (2026-12-11): "note" tells the learner how to make it run."""
    name = language_of(language)
    if name in ("c", "cpp") and not _HAS_MAIN.search(code or ""):
        out = run_many(language, code + "\nint main(void) { return 0; }\n", [stdin])[0]
        if out["phase"] == "compile":
            return out
        return {**out, "stdout": "", "note": "It compiles. There is no main(), so nothing runs: add an int main() that calls the function "
                                              "and prints the result to see it work."}
    return run_many(language, code, [stdin])[0]


def run_many(language: str, code: str, stdins: list[str], stop_after_timeouts: int = 0, *, files: dict[str, str] | None = None, flags: tuple = (),
             cpu: int = CPU_SECONDS, wall: float = WALL_SECONDS, max_input: int = MAX_INPUT, max_output: int = MAX_OUTPUT) -> list[dict]:
    """The same program on several inputs: built once (C, C++), then run on each, each in the sandbox. With stop_after_timeouts, once that
    many runs have hit the time limit the rest are not run (a judge stops too); their results say so. A failed build is one result.
    The judge (app/teacher/judge.py) adds files beside the source, compiler flags, and its own limits: all tests in one run need more."""
    name = language_of(language)
    if name is None:
        raise CodeError(f"XENIO can run {', '.join(LANGUAGES.values())}, not {language}")
    if name not in available():
        raise CodeError(f"{LANGUAGES[name]} cannot run on this {host.THIS}: it is not installed, or the sandbox is missing")
    if len(code) > MAX_CODE + 60_000 * bool(files is not None) or any(len(s) > max_input for s in stdins):
        raise CodeError("that is too long to run")
    with tempfile.TemporaryDirectory(prefix="xenio-run-") as raw:
        work = os.path.realpath(raw)
        source = Path(work) / {"python": "main.py", "javascript": "main.js", "c": "main.c", "cpp": "main.cpp"}[name]
        source.write_text(code, encoding="utf-8")
        extra = dict(files or {})
        if name == "cpp":
            extra.setdefault("bits/stdc++.h", STDCXX)
        for rel, text in extra.items():
            target = (Path(work) / rel).resolve()
            if not str(target).startswith(work + os.sep):
                raise CodeError("a file the judge adds must stay in the run's folder")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
        built = None
        if name in ("c", "cpp"):
            argv = [_clang(name == "cpp"), *_sdk(), *(["-std=c++17", "-I."] if name == "cpp" else []), "-O1", *flags, "-o", "main", source.name]
            built = _sandboxed(argv, work, "", COMPILE_SECONDS)
            if built["exit"] != 0:
                return [_result({**built, "stderr": built["stderr"] or "the compiler stopped"}, "compile", max_output)]
            argv = ["./main"]
        elif name == "python":
            argv = [_python(), "-I", "-S", source.name]
        else:
            argv = [_node(), source.name]
        results, timeouts = [], 0
        for stdin in stdins:
            if stop_after_timeouts and timeouts >= stop_after_timeouts:
                results.append({"ok": False, "stdout": "", "stderr": "not run: the judge stopped after the time limit was hit", "exit": -1,
                                "timed_out": False, "ms": 0, "phase": "skipped"})
                continue
            done = _sandboxed(argv, work, stdin, wall, cpu)
            if built:
                done["compile_ms"] = built["ms"]
            timeouts += bool(done["timed_out"])
            results.append(_result(done, "run", max_output))
        return results


def _result(done: dict, phase: str, limit: int = MAX_OUTPUT) -> dict:
    def clip(text: str) -> str:
        return text if len(text) <= limit else text[:limit] + "\n… (output cut)"
    return {**done, "phase": phase, "stdout": clip(done["stdout"]), "stderr": clip(done["stderr"]), "ok": done["exit"] == 0 and not done["timed_out"]}


def same_output(expected: str, actual: str) -> bool:
    """The output is right if the words and numbers are, whatever the spacing at line ends."""
    norm = lambda text: "\n".join(line.rstrip() for line in str(text).strip().splitlines())  # noqa: E731
    return norm(expected) == norm(actual)


def check(language: str, code: str, checks: list[dict], limit: int = 8, stop_after_timeouts: int = 0) -> dict:
    """An exercise: the learner's code against its test inputs (the first `limit` of them), read from what really ran."""
    items = checks[:limit]
    outs = run_many(language, code, [str(item.get("stdin") or "") for item in items], stop_after_timeouts) if items else []
    results, passed = [], 0
    for item, out in zip(items, outs):
        ok = out["ok"] and same_output(item.get("expected") or "", out["stdout"])
        passed += ok
        results.append({"name": item.get("name") or "", "stdin": item.get("stdin") or "", "expected": item.get("expected") or "", "got": out["stdout"][:2000], "error": out["stderr"][:1200] if not out["ok"] else "", "timed_out": out["timed_out"], "passed": bool(ok)})
    return {"passed": passed, "total": len(items), "results": results, "all_passed": passed == len(items) and bool(items)}
