"""The computer XENIO runs on: a Mac, a Windows PC or Linux. What each of them does its own way, and nothing else, so the rest of XENIO asks here instead of
knowing three systems. Standard library only: it also runs inside Hermes' Python, through XENIO's plugin.

The Mac is where XENIO was built, and its own paths stay where they were. What is here for a Mac is only what all three need."""

from __future__ import annotations

import base64
import contextlib
import functools
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from datetime import date, datetime
from pathlib import Path

MAC = sys.platform == "darwin"
WINDOWS = os.name == "nt"
LINUX = sys.platform.startswith("linux")
THIS = "Mac" if MAC else "PC" if WINDOWS else "computer"  # "your Mac", "your PC"
SYSTEM = "macOS" if MAC else "Windows" if WINDOWS else "Linux"
NO_WINDOW = 0x08000000 if WINDOWS else 0  # CREATE_NO_WINDOW: a small program in the background flashes no black window


def here(text: str) -> str:
    """XENIO's own words for the computer it is on: written for a Mac, and said as "PC" or "computer" elsewhere. Not for what people wrote."""
    if MAC or "Mac" not in text and "mac" not in text:
        return text
    text = re.sub(r"\b([Yy]our|[Tt]his|[Tt]he|user's|[Aa]) Mac\b", lambda m: f"{m[1]} {THIS}", text)
    return re.sub(r"\bmacOS(?:'s)?(?= (?:has not|did not|does not|asks))", SYSTEM, text)


def when(moment: date | datetime, form: str) -> str:
    """``strftime`` with "%-d" and "%-I" (no leading zero) on every system: Windows does not know them."""
    if not WINDOWS:
        return moment.strftime(form)
    kept = re.sub(r"%-([dmHIMSj])", lambda m: (moment.strftime(f"%{m[1]}").lstrip("0") or "0").replace("%", "%%"), form)
    return moment.strftime(kept)


# ---- programs ----------------------------------------------------------------------------------------------------------


def alive(pid: int) -> bool:
    """Does this process still run? (On Windows ``os.kill(pid, 0)`` is no question: it sends Ctrl+C.)"""
    if pid <= 0:
        return False
    if not WINDOWS:
        try:
            os.kill(pid, 0)
        except PermissionError:
            return True  # it runs, as somebody else
        except OSError:
            return False
        return True
    import ctypes
    from ctypes import wintypes as w

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype, k.OpenProcess.argtypes = ctypes.c_void_p, [w.DWORD, w.BOOL, w.DWORD]
    k.WaitForSingleObject.restype, k.WaitForSingleObject.argtypes = w.DWORD, [ctypes.c_void_p, w.DWORD]
    k.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = k.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
    if not handle:
        return ctypes.get_last_error() == 5  # refused, so it is there; anything else: no such process
    try:
        return k.WaitForSingleObject(handle, 0) == 0x102  # still running
    finally:
        k.CloseHandle(handle)


def parents() -> dict[int, int]:
    """Every process and the one that started it."""
    if WINDOWS:
        return _windows_parents()
    if LINUX and os.path.isdir("/proc/self"):
        out = {}
        for name in os.listdir("/proc"):
            if name.isdigit():
                try:
                    out[int(name)] = int(Path(f"/proc/{name}/stat").read_text(encoding="utf-8", errors="replace").rpartition(")")[2].split()[1])
                except (OSError, ValueError, IndexError):
                    continue
        return out
    try:
        done = subprocess.run(["ps", "-axo", "pid=,ppid="], capture_output=True, text=True, timeout=5)
        return {int(a): int(b) for a, b in (line.split() for line in done.stdout.splitlines() if len(line.split()) == 2)}
    except (OSError, ValueError, subprocess.SubprocessError):
        return {}


def _windows_parents() -> dict[int, int]:
    import ctypes
    from ctypes import wintypes as w

    class Entry(ctypes.Structure):
        _fields_ = [("dwSize", w.DWORD), ("cntUsage", w.DWORD), ("pid", w.DWORD), ("heap", ctypes.c_size_t), ("module", w.DWORD), ("threads", w.DWORD),
                    ("parent", w.DWORD), ("priority", ctypes.c_long), ("flags", w.DWORD), ("exe", w.WCHAR * 260)]

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateToolhelp32Snapshot.restype, k.CreateToolhelp32Snapshot.argtypes = ctypes.c_void_p, [w.DWORD, w.DWORD]
    k.Process32FirstW.argtypes = k.Process32NextW.argtypes = [ctypes.c_void_p, ctypes.POINTER(Entry)]
    k.CloseHandle.argtypes = [ctypes.c_void_p]
    snap = k.CreateToolhelp32Snapshot(2, 0)
    if snap in (None, ctypes.c_void_p(-1).value):
        return {}
    out, entry = {}, Entry()
    entry.dwSize = ctypes.sizeof(Entry)
    try:
        more = k.Process32FirstW(snap, ctypes.byref(entry))
        while more:
            out[int(entry.pid)] = int(entry.parent)
            more = k.Process32NextW(snap, ctypes.byref(entry))
    finally:
        k.CloseHandle(snap)
    return out


def _program(pid: int) -> str:
    """Windows: the file that a process runs, or ""."""
    import ctypes
    from ctypes import wintypes as w

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype, k.OpenProcess.argtypes = ctypes.c_void_p, [w.DWORD, w.BOOL, w.DWORD]
    k.QueryFullProcessImageNameW.argtypes = [ctypes.c_void_p, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD)]
    k.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = k.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return ""
    try:
        room, size = ctypes.create_unicode_buffer(32768), w.DWORD(32768)
        return room.value if k.QueryFullProcessImageNameW(handle, 0, room, ctypes.byref(size)) else ""
    finally:
        k.CloseHandle(handle)


def only_starts(pid: int) -> bool:
    """Windows: is this one of the small programs that only start the real one (a venv's python.exe, hermes.exe)?"""
    *_, folder, name = ("", "", *_program(pid).lower().replace("\\", "/").split("/"))
    return name == "hermes.exe" or folder == "scripts" and name in ("python.exe", "pythonw.exe")


def own_child(pid: int, of: int) -> bool:
    """Windows: did ``of`` start ``pid`` itself? A program that only starts the real one does not count; anything else in between does, so a command
    that Hermes runs for an agent is not XENIO's own child."""
    table = parents()
    for _ in range(5):
        pid = table.get(pid, 0)
        if pid == of:
            return True
        if pid <= 1 or not only_starts(pid):
            return False
    return False


def port_owner(local: int, remote: int) -> int | None:
    """Windows: which process holds this end of a connection inside this PC."""
    import ctypes
    from ctypes import wintypes as w

    class Row(ctypes.Structure):
        _fields_ = [("state", w.DWORD), ("local", w.DWORD), ("local_port", w.DWORD), ("remote", w.DWORD), ("remote_port", w.DWORD), ("pid", w.DWORD)]

    get = ctypes.WinDLL("iphlpapi").GetExtendedTcpTable
    get.argtypes = [ctypes.c_void_p, ctypes.POINTER(w.DWORD), w.BOOL, w.ULONG, ctypes.c_int, w.ULONG]
    get.restype = w.DWORD
    size = w.DWORD(0)
    for _ in range(5):  # the list may have grown between asking how long it is and asking for it
        room = ctypes.create_string_buffer(size.value or 1)
        answer = get(room, ctypes.byref(size), False, 2, 5, 0)  # AF_INET, every connection with its process
        if answer == 0:
            count = w.DWORD.from_buffer(room).value
            for row in (Row * count).from_buffer(room, ctypes.sizeof(w.DWORD)):
                if (_port(row.local_port), _port(row.remote_port)) == (local, remote):
                    return int(row.pid)
            return None
        if answer != 122:  # anything but "that is too little room"
            return None
    return None


def _port(kept: int) -> int:
    """Ports stand in network order, in the low two bytes."""
    return ((kept & 0xFF) << 8) | ((kept >> 8) & 0xFF)


def apart() -> dict:
    """For Popen: a group of its own, so that ``end_tree`` can end all of it."""
    return {"creationflags": NO_WINDOW | 0x00000200} if WINDOWS else {"start_new_session": True}


def end_tree(pid: int, gently: bool = False) -> None:
    """Ends a program started with ``apart()``, and everything that it started."""
    if WINDOWS:  # there is no gentle way for a program without a window: taskkill without /F asks it nothing and ends nothing
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True, timeout=10, creationflags=NO_WINDOW, check=False)
        return
    os.killpg(pid, signal.SIGTERM if gently else signal.SIGKILL)


def add_line(path: Path, line: bytes) -> None:
    """One line at the end of a file that several programs write to. On a Mac and Linux one small append is whole by itself; on Windows two at once write over
    each other, so there each waits for its turn (a lock on a byte far behind the end)."""
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_BINARY", 0), 0o600)
    try:
        if not WINDOWS:
            os.write(fd, line)
            return
        import msvcrt

        far = 1 << 30
        for _ in range(400):
            os.lseek(fd, far, os.SEEK_SET)
            try:
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)  # type: ignore[attr-defined]
                break
            except OSError:
                time.sleep(0.005)
        os.write(fd, line)
        os.lseek(fd, far, os.SEEK_SET)
        with contextlib.suppress(OSError):  # it never got its turn in two seconds: the line is written all the same
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)  # type: ignore[attr-defined]
    finally:
        os.close(fd)


def end_own_children() -> None:
    """The programs that this one started, when it has to leave at once."""
    if not WINDOWS:
        subprocess.run([shutil.which("pkill") or "/usr/bin/pkill", "-TERM", "-P", str(os.getpid())], check=False, capture_output=True, timeout=3)
        return
    for pid, parent in parents().items():
        if parent == os.getpid():
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True, timeout=10, creationflags=NO_WINDOW, check=False)


def shell(command: str) -> list[str]:
    """What runs a line of shell. On Windows that is the bash that comes with Git, which nearly everything written for a shell expects; never the one in
    System32, which is another Linux with other files."""
    if not WINDOWS:
        return ["/bin/sh", "-c", command]
    if bash := git_bash():
        # Windows hands a program one line of text, and bash takes that apart with its own rules: \\\\ and new lines do not survive. Base64 does.
        if re.search(r"[\\\n]", command):
            command = f'eval "$(/usr/bin/base64 -d <<< {base64.b64encode(command.encode()).decode()})"'
        return [bash, "-c", command]
    return ["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand", base64.b64encode(command.encode("utf-16-le")).decode()]


def git_bash() -> str:
    git = shutil.which("git")
    around = [Path(git).resolve().parents[1]] if git else []
    around += [Path(p) / "Git" for p in (os.environ.get("ProgramFiles"), os.environ.get("ProgramW6432"), os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs")) if p]
    return next((str(p) for root in around for p in (root / "bin" / "bash.exe", root / "usr" / "bin" / "bash.exe") if p.is_file()), "")


def git_env() -> dict[str, str]:
    """What git gets instead of the settings of the whole computer, which could start programs. On Windows the few that belong to how Git was installed are
    kept: without core.autocrlf every file that Git wrote with Windows' line ends looks changed."""
    if not WINDOWS:
        return {"GIT_CONFIG_NOSYSTEM": "1"}
    return {"GIT_CONFIG_SYSTEM": _git_settings()}


@functools.lru_cache(maxsize=1)
def _git_settings() -> str:
    kept = [("core.longpaths", "true")]
    for key in ("core.autocrlf", "core.symlinks", "http.sslbackend", "http.sslcainfo"):
        try:
            done = subprocess.run(["git", "config", "--system", "--get", key], capture_output=True, text=True, timeout=15, creationflags=NO_WINDOW, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError):
            break
        if value := done.stdout.strip():
            kept.append((key, value))
    file = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "xenio" / "git.config"
    text = "".join("[{}]\n\t{} = \"{}\"\n".format(*key.split("."), value.replace("\\", "\\\\")) for key, value in kept)
    if not file.is_file() or file.read_text(encoding="utf-8") != text:
        file.parent.mkdir(parents=True, exist_ok=True)
        fresh = file.with_name(f"git.{os.getpid()}.tmp")
        fresh.write_text(text, encoding="utf-8", newline="\n")
        os.replace(fresh, file)
    return str(file)


def memory_mb() -> int:
    """How much memory this computer has. 8 GB when it does not say."""
    if not WINDOWS:
        try:
            return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") // 1048576
        except (OSError, ValueError):
            return 8192
    import ctypes

    class Status(ctypes.Structure):
        _fields_ = [("size", ctypes.c_uint32), ("load", ctypes.c_uint32), *((name, ctypes.c_uint64) for name in ("whole", "free", "a", "b", "c", "d", "e"))]

    now = Status(size=ctypes.sizeof(Status))
    return now.whole // 1048576 if ctypes.WinDLL("kernel32").GlobalMemoryStatusEx(ctypes.byref(now)) else 8192


def file_type(name: str) -> str:
    """What kind of file this is, by its name ("text/javascript"), or "". Windows asks its registry, where any program may have written something else: a page
    whose script counts as plain text stays empty. So there Python's own list comes first."""
    import mimetypes

    return WINDOWS and mimetypes.MimeTypes().guess_type(name)[0] or mimetypes.guess_type(name)[0] or ""


def patient(replace, seconds: float = 1.5):
    """Windows refuses to put a file in the place of one that anything has open, even for the moment a virus scanner or another part of XENIO reads it. So
    ``os.replace`` tries again for a little while there (app/__init__.py); what is still refused then is an error, as before."""
    @functools.wraps(replace)
    def again(src, dst, **kw):
        until = time.monotonic() + seconds
        while True:
            try:
                return replace(src, dst, **kw)
            except PermissionError:
                if time.monotonic() > until or os.path.isdir(dst):
                    raise
                time.sleep(0.01)

    return again


def clear_away(folder: str | Path, quietly: bool = True) -> None:
    """A folder with everything in it. Windows does not delete a read-only file, and everything that git keeps is read-only."""
    def writable(remove, path, problem):
        if not WINDOWS or not isinstance(problem, PermissionError):
            raise problem
        os.chmod(path, 0o666)
        remove(path)

    try:
        shutil.rmtree(folder, onexc=writable)
    except OSError:
        if not quietly:
            raise
        shutil.rmtree(folder, ignore_errors=True)  # what can go goes


def stay_awake(run=subprocess.Popen) -> None:
    """The screen does not go dark in the next minute and a half, because XENIO is working on it."""
    if WINDOWS:
        import ctypes

        ctypes.windll.kernel32.SetThreadExecutionState(0x3)  # as if a key was pressed just now; it runs out by itself
    elif LINUX and has_screen() and shutil.which("xdg-screensaver"):
        try:
            run(["xdg-screensaver", "reset"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError:
            pass


# ---- opening things ------------------------------------------------------------------------------------------------------


def has_screen() -> bool:
    """Somebody can see a window here (not a server, not an ssh session)."""
    return MAC or WINDOWS or bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def show(target: str | Path, run=subprocess.run) -> bool:
    """A web address, a file or a folder in the app that it belongs to, as a double click does."""
    target = str(target)
    try:
        if MAC:
            return run(["/usr/bin/open", target], capture_output=True, timeout=20).returncode == 0
        if WINDOWS:
            os.startfile(target)  # type: ignore[attr-defined]
            return True
        opener = shutil.which("xdg-open") or shutil.which("gio")
        if opener is None or not has_screen():
            return False
        subprocess.Popen([opener, *(["open"] if opener.endswith("gio") else []), target], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        return True
    except (OSError, subprocess.SubprocessError):
        return False


def reveal(target: str | Path, run=subprocess.run) -> bool:
    """The folder that a file is in, with the file picked out where the system can do that."""
    target = Path(target)
    try:
        if MAC:
            return run(["/usr/bin/open", "-R", str(target)], capture_output=True, timeout=20).returncode == 0
        if WINDOWS:
            subprocess.Popen(f'explorer /select,"{target}"')  # one string: explorer does not take the usual quoting
            return True
    except (OSError, subprocess.SubprocessError):
        return False
    return show(target.parent)


_CHROMIUMS = ("chrome", "msedge", "brave", "chromium", "vivaldi")


def app_browser() -> str:
    """A Chromium browser, which can show XENIO in a window of its own without tabs or an address bar. "" when there is none."""
    if WINDOWS:
        import winreg

        for name in _CHROMIUMS:
            for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
                try:
                    with winreg.OpenKey(root, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{name}.exe") as key:
                        path = str(winreg.QueryValueEx(key, None)[0]).strip('"')
                except OSError:
                    continue
                if os.path.isfile(path):
                    return path
        return ""
    for name in ("google-chrome-stable", "google-chrome", "chromium", "chromium-browser", "microsoft-edge-stable", "microsoft-edge", "brave-browser", "vivaldi-stable"):
        if path := shutil.which(name):
            return path
    return ""


def open_window(url: str, size: tuple[int, int] = (1280, 860)) -> bool:
    """XENIO's window on Windows and Linux: the page in an app window of the browser that is there. False: only a normal tab is possible."""
    browser = app_browser() if has_screen() else ""
    if not browser:
        return False
    try:
        subprocess.Popen([browser, f"--app={url}", f"--window-size={size[0]},{size[1]}"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **apart())
    except OSError:
        return False
    return True
