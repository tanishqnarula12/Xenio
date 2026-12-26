"""The same wall on Linux, built with bubblewrap (``bwrap``), the sandbox under Flatpak: nothing to run as root, and enforced by the kernel.

A run sees the system read-only, its own folder, and the tools it was given. Your home folder and everybody else's, other drives, and the sockets of
Docker, D-Bus and your desktop are not there at all. It has its own process list, its own /tmp, and a network that only reaches itself unless this step
needs the internet. When its first process ends, the kernel ends the rest.
"""

from __future__ import annotations

import atexit
import functools
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

# Folders a run sees empty. Home folders and other drives are yours; the others hold sockets, and a socket is a door out: whoever may talk to Docker,
# LXD or your tmux can start anything outside.
_HIDDEN = ("/home", "/root", "/run", "/mnt", "/media", "/var/lib/docker", "/var/lib/lxd", "/var/lib/incus", "/var/snap")
_TEMP = ("/tmp", "/var/tmp")
INSTALL = "bubblewrap is not installed, and without it XENIO will not run code it did not write: sudo apt install bubblewrap (Fedora: dnf, Arch: pacman -S)"
BLOCKED = "this system does not let bubblewrap make a sandbox, so XENIO will not run code it did not write. How to allow it: docs/SANDBOX.md#linux"


def why_not() -> str:
    """Why nothing can run here, in words; "" when it can."""
    bwrap = shutil.which("bwrap", path="/usr/bin:/bin:/usr/local/bin:/run/current-system/sw/bin")  # never one from a project's folder
    if not bwrap:
        return INSTALL
    if not shutil.which("bash", path="/bin:/usr/bin:/run/current-system/sw/bin"):
        return "bash is missing, which XENIO sets a run's limits with"
    said = _try(bwrap)
    return f"{BLOCKED} ({said})" if said else ""


@functools.lru_cache(maxsize=1)
def _try(bwrap: str) -> str:
    """Whether it really works: some systems have it and forbid what it does (Ubuntu 24.04's AppArmor, some containers)."""
    try:
        done = subprocess.run([bwrap, "--unshare-user", "--unshare-pid", "--unshare-net", "--ro-bind", "/", "/", "--proc", "/proc", "--dev", "/dev", "/bin/sh", "-c", "exit 0"],
                              capture_output=True, text=True, timeout=20, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as exc:
        return str(exc)[:200]
    return "" if done.returncode == 0 else (done.stderr.strip().splitlines() or [f"exit code {done.returncode}"])[-1][:200]


@functools.lru_cache(maxsize=1)
def _own_temp() -> Path:
    """What runs see as /tmp: a folder of this XENIO's own, gone when it ends. The real /tmp holds other programs' files and sockets."""
    folder = Path(tempfile.mkdtemp(prefix="xenio-sandbox-")).resolve()
    (folder / "tmp").mkdir()
    (folder / "shm").mkdir()
    atexit.register(shutil.rmtree, folder, ignore_errors=True)
    return folder


def _under(path: Path, folders) -> bool:
    return any(path == f or f in path.parents for f in folders)


def _topmost(folders: list[Path]) -> list[Path]:
    """Without the ones that are inside another one."""
    out: list[Path] = []
    for folder in sorted(set(folders), key=lambda p: len(p.parts)):
        if not _under(folder, out):
            out.append(folder)
    return out


def command(argv: list[str], cwd: Path, writable: list[Path], *, readable: list[Path] | None = None, network: bool = False, home: Path | None = None, protected: list[Path] | None = None) -> list[str]:
    """``argv`` inside the wall. What is mounted later lies on top, so parents come before what is inside them."""
    home = Path(home or Path.home()).resolve()
    if home == Path("/"):
        raise OSError("your home folder is /: there is no way to keep it out of the sandbox")
    temp = _topmost([Path(t).resolve() for t in (*_TEMP, tempfile.gettempdir()) if os.path.isdir(t)])
    hidden = [p for p in _topmost([home, *(Path(h).resolve() for h in _HIDDEN if os.path.isdir(h))]) if not _under(p, temp)]
    out = ["bwrap", "--die-with-parent", "--new-session", "--unshare-user", "--unshare-pid", "--unshare-ipc", "--unshare-uts", "--unshare-cgroup-try"]
    if not network:
        out.append("--unshare-net")
    out += ["--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "--bind", str(_own_temp() / "shm"), "/dev/shm"]
    for folder in temp:
        out += ["--bind", str(_own_temp() / "tmp"), str(folder)]
    for folder in hidden:
        out += ["--tmpfs", str(folder)]

    mounts: dict[Path, tuple[str, Path]] = {}
    write = [Path(w).resolve() for w in writable if Path(w).resolve() not in temp]  # its own /tmp is there already
    for given, flag in [*((p, "--ro-bind") for p in readable or []), *((p, "--bind") for p in writable)]:
        given = Path(os.path.abspath(given))
        real = given.resolve()
        if not real.exists() or real in temp or real != home and _under(home, [real]):  # a folder around your home folder would bring it back
            continue
        if flag == "--ro-bind" and _under(real, write):
            continue
        mounts[real] = (flag, real)
        if given != real and _under(given, [*hidden, *temp]):  # a link that is hidden with its folder: the same thing under its other name
            mounts[given] = (flag, real)
    if network:  # /etc/resolv.conf is often a link into /run, which is hidden
        names = Path("/etc/resolv.conf").resolve()
        if names.is_file() and _under(names, hidden):
            mounts[names] = ("--ro-bind", names)
    for path in sorted(mounts, key=lambda p: len(p.parts)):
        out += [mounts[path][0], str(mounts[path][1]), str(path)]
    if _under(home, [*hidden, *temp]) and home not in mounts:
        out += ["--dir", str(home)]
    for path in protected or []:
        if Path(path).exists():
            out += ["--ro-bind", str(Path(path).resolve()), str(Path(path).resolve())]
    for folder in [*(h for h in hidden if h not in mounts), Path("/dev")]:  # empty, and it stays so: a file there would be memory nobody counts
        out += ["--remount-ro", str(folder)]
    return [shutil.which("bwrap", path="/usr/bin:/bin:/usr/local/bin:/run/current-system/sw/bin") or "bwrap", *out[1:], "--chdir", str(Path(cwd).resolve()), "--", *argv]


def supported() -> bool:
    return sys.platform.startswith("linux")
