"""XENIO on Windows and Linux, as far as a Mac (or any one machine) can try it: what each system is asked for, with the system pretended. What only the real thing
can show is in tests/live_linux.py and tests/live_windows.py, which GitHub's own Windows and Linux machines run."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace as Done

import pytest

from app import host
from tests.where import private

ROOT = Path(__file__).resolve().parent.parent
_ONE_SYSTEM = ("app.desktop.win32", "app.desktop.windows", "app.desktop.macos", "app.desktop.mac_windows")  # each for one system, and only loaded there
_ONLY_UNIX = ("fcntl", "grp", "posix_ipc", "pty", "pwd", "readline", "resource", "syslog", "termios", "tty")


def _pretend(monkeypatch, system: str) -> None:
    monkeypatch.setattr(host, "MAC", system == "mac")
    monkeypatch.setattr(host, "WINDOWS", system == "windows")
    monkeypatch.setattr(host, "LINUX", system == "linux")
    monkeypatch.setattr(host, "THIS", {"mac": "Mac", "windows": "PC"}.get(system, "computer"))
    monkeypatch.setattr(host, "SYSTEM", {"mac": "macOS", "windows": "Windows"}.get(system, "Linux"))


def test_every_part_starts_without_what_only_unix_has():
    """One "import fcntl" at the top of a file, and XENIO does not start on Windows at all."""
    code = f"""
import importlib, os, pkgutil, signal, sys
import asyncio, multiprocessing, subprocess, tempfile, shutil, tarfile, socketserver, http.server, ssl, webbrowser  # Python's own parts know where they are
for name in {_ONLY_UNIX!r}:
    sys.modules[name] = None  # "import x" then fails, as on Windows
for name in ("getuid", "geteuid", "getgid", "setsid", "killpg", "getpgid", "fork", "getloadavg", "O_NOFOLLOW"):
    if hasattr(os, name): delattr(os, name)
for name in ("start_unix_server", "open_unix_connection"):
    if hasattr(asyncio, name): delattr(asyncio, name)
bad = []
import app
for m in pkgutil.walk_packages(app.__path__, "app."):
    if m.name.endswith("__main__") or m.name in {_ONE_SYSTEM!r}: continue
    try: importlib.import_module(m.name)
    except Exception as exc: bad.append(f"{{m.name}}: {{type(exc).__name__}}: {{exc}}")
print("\\n".join(bad)); raise SystemExit(bool(bad))
"""
    done = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=240, env={**os.environ, "PYTHONPATH": str(ROOT)})
    assert done.returncode == 0, done.stdout + done.stderr[-2000:]


def test_what_runs_inside_hermes_needs_no_packages():
    """XENIO's plugin runs in Hermes' own Python, which has none of XENIO's packages: app.host, app.keys and the desktop must not ask for any."""
    code = """
import sys
class No:
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] in {"PIL", "numpy", "cryptography", "sounddevice", "sherpa_onnx", "rich", "yaml", "Xlib"}:
            raise ImportError("not in Hermes' Python: " + name)
sys.meta_path.insert(0, No())
import app.host, app.keys, app.media, app.desktop.apps, app.desktop.atspi, app.desktop.clipboard_other, app.desktop.input, app.desktop.linux, app.desktop.notify, app.desktop.service, app.desktop.volume, app.vision.capture, app.tools.desktop, app.tools.filesystem
"""
    done = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr[-2000:]


# ---- which computer ------------------------------------------------------------------------------------------------------


def test_dates_look_the_same_on_windows(monkeypatch):
    at = datetime(2026, 12, 5, 8, 7)
    mac = [at.strftime("%A, %-d %B") if os.name != "nt" else "Saturday, 5 December", "8:07 AM"]
    _pretend(monkeypatch, "windows")
    assert [host.when(at, "%A, %-d %B"), host.when(at, "%-I:%M %p")] == mac
    assert host.when(at.replace(hour=0), "%-H:%M") == "0:07"


def test_it_says_pc_only_where_it_is_one(monkeypatch):
    _pretend(monkeypatch, "mac")
    assert host.here("I work on your Mac.") == "I work on your Mac."
    _pretend(monkeypatch, "windows")
    assert host.here("I work on your Mac. A MacBook is a Mac book.") == "I work on your PC. A MacBook is a PC book."
    _pretend(monkeypatch, "linux")
    assert host.here("This Mac is locked") == "This computer is locked"


def test_a_process_is_seen_without_being_disturbed():
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        assert host.alive(child.pid) and child.poll() is None
        assert host.parents().get(child.pid) == os.getpid()
        if os.name == "nt":
            assert host.own_child(child.pid, os.getpid()) and not host.own_child(os.getpid(), child.pid)
            assert host._program(child.pid).lower().endswith("python.exe")
    finally:
        child.kill()
        child.wait()
    assert not host.alive(0) and not host.alive(-1)


def test_a_group_ends_with_everything_that_it_started():
    code = "import subprocess, sys, time; c = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); print(c.pid, flush=True); time.sleep(60)"
    top = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True, **host.apart())
    inner = int(top.stdout.readline())
    host.end_tree(top.pid)
    top.wait(10)
    for _ in range(50):
        if not host.alive(inner):
            break
        import time

        time.sleep(0.1)
    # an orphan that ended may stay in the list for a moment on Linux, until somebody collects it
    gone = not host.alive(inner) or (host.LINUX and ") Z " in Path(f"/proc/{inner}/stat").read_text())
    assert gone


@pytest.mark.skipif(os.name == "nt", reason="a shell script stands in for the browser")
def test_the_window_opens_as_an_app(monkeypatch, tmp_path):
    seen = tmp_path / "seen"
    browser = tmp_path / "google-chrome-stable"  # the first that is looked for: the machine may have a real one
    browser.write_text(f"#!/bin/sh\necho \"$@\" > '{seen}'\n")
    browser.chmod(0o755)
    _pretend(monkeypatch, "linux")
    monkeypatch.setenv("DISPLAY", ":9")
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}/usr/bin{os.pathsep}/bin")
    assert host.open_window("http://127.0.0.1:1/#once=x")
    for _ in range(100):
        if seen.exists() and seen.read_text().strip():
            break
        import time

        time.sleep(0.05)
    assert "--app=http://127.0.0.1:1/#once=x" in seen.read_text()
    monkeypatch.delenv("DISPLAY")
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    assert not host.open_window("http://127.0.0.1:1/")  # nobody there to see it


# ---- keys ------------------------------------------------------------------------------------------------------------------


@pytest.mark.skipif(os.name == "nt", reason="Windows keeps them in its Credential Manager")
def test_keys_without_a_keyring_are_in_a_file_that_only_you_can_read(tmp_path, monkeypatch):
    from app.keys import Keys, KeysError

    monkeypatch.delenv("DBUS_SESSION_BUS_ADDRESS", raising=False)
    keys = Keys("xenio-test", folder=tmp_path / "xenio")
    assert keys.get("a") == ""
    keys.put("a", "one")
    keys.put("b", "two")
    assert (keys.get("a"), keys.get("b")) == ("one", "two")
    assert private((tmp_path / "xenio" / "keys.json"), 0o600)
    keys.delete("a")
    assert keys.get("a") == "" and keys.get("b") == "two"
    with pytest.raises(KeysError):
        keys.put("c", "two\nlines")


def test_keys_go_to_the_keyring_and_never_into_a_command(tmp_path, monkeypatch):
    from app import keys as module

    ring, commands = {}, []

    def tool(argv, input=None, **_):
        commands.append(argv)
        name = argv[-1]
        if argv[1] == "store":
            ring[name] = input
        elif argv[1] == "clear":
            ring.pop(name, None)
        return Done(returncode=0 if argv[1] != "lookup" or name in ring else 1, stdout=ring.get(name, ""), stderr="")

    monkeypatch.setattr(module, "WINDOWS", False)
    monkeypatch.setattr(module.Keys, "_ring", staticmethod(lambda: True))
    keys = module.Keys("xenio-test", runner=tool, folder=tmp_path / "xenio")
    keys.put("a", "sk-invented-value")
    assert keys.get("a") == "sk-invented-value" and not (tmp_path / "xenio").exists()
    assert all("sk-invented-value" not in part for argv in commands for part in argv)
    keys.delete("a")
    assert keys.get("a") == ""


# ---- notifications, trash, volume, music, clipboard ------------------------------------------------------------------------


def test_a_note_cannot_change_what_runs(monkeypatch):
    from app.desktop import notify

    seen = []

    def run(args, **more):
        seen.append((args, more))
        return Done(returncode=0, stdout="", stderr="")

    evil = "'; Remove-Item C:\\ -Recurse; '"
    monkeypatch.setattr(notify.sys, "platform", "win32")
    _pretend(monkeypatch, "windows")
    assert notify.notify(evil, "$(calc)", run=run)
    args, more = seen.pop()
    assert args[0] == "powershell" and not any("Remove-Item" in a or "calc" in a for a in args)
    assert more["env"]["XENIO_NOTE_TITLE"] == evil and more["env"]["XENIO_NOTE_TEXT"] == "$(calc)"
    monkeypatch.setattr(notify.sys, "platform", "linux")
    _pretend(monkeypatch, "linux")
    monkeypatch.setattr(notify.shutil, "which", lambda name: f"/usr/bin/{name}")
    assert notify.notify("--help", "hello", run=run)
    args, _ = seen.pop()
    assert args[args.index("--") + 1:] == ["--help", "hello"]
    monkeypatch.setattr(notify.shutil, "which", lambda _name: None)
    assert not notify.notify("a", "b", run=run) and not seen


@pytest.mark.skipif(os.name == "nt", reason="the freedesktop trash")
def test_linux_trash_can_be_put_back(tmp_path, monkeypatch):
    from app.tools import filesystem

    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "share"))
    monkeypatch.setattr(filesystem.shutil, "which", lambda _name: None)
    for text in ("first", "second"):
        (tmp_path / "my notes.txt").write_text(text)
        filesystem._linux_trash(tmp_path / "my notes.txt")
    trash = tmp_path / "share" / "Trash"
    assert (trash / "files" / "my notes.txt").read_text() == "first" and (trash / "files" / "my notes 2.txt").read_text() == "second"
    assert f"Path={str(tmp_path).replace(' ', '%20')}/my%20notes.txt" in (trash / "info" / "my notes 2.txt.trashinfo").read_text()


def test_linux_volume_is_read_back(monkeypatch):
    from app.desktop import volume

    now = {"level": 0.40, "muted": True}

    def run(args, **_):
        if args[1] == "set-volume":
            now["level"] = int(args[3].rstrip("%")) / 100
        elif args[1] == "set-mute":
            now["muted"] = args[3] == "1"
        return Done(returncode=0, stdout=f"Volume: {now['level']:.2f}{' [MUTED]' if now['muted'] else ''}\n", stderr="")

    monkeypatch.setattr(volume.shutil, "which", lambda name: name if name == "wpctl" else None)
    assert volume._linux("up", 10, run) == (50, False)
    assert volume._linux("100", 10, run) == (100, False)
    assert volume._linux("up", 10, run) == (100, False)
    assert volume._linux("mute", 10, run) == (100, True)
    monkeypatch.setattr(volume.shutil, "which", lambda _name: None)
    with pytest.raises(volume.VolumeError):
        volume._linux("up", 10, run)


def test_linux_music(monkeypatch):
    from app import media

    song = {"state": "Playing", "title": "One"}

    def run(args, **_):
        if args[1].startswith("--player="):
            song.update({"pause": {"state": "Paused"}, "play": {"state": "Playing"}, "next": {"title": "Two"}}[args[2]])
            return Done(returncode=0, stdout="")
        return Done(returncode=0, stdout=f"spotify\x1f{song['state'].lower()}\x1f{song['title']}\x1fSomebody\n")

    monkeypatch.setattr(media.sys, "platform", "linux")
    monkeypatch.setattr(media.shutil, "which", lambda name: name)
    monkeypatch.setattr(media.time, "sleep", lambda _s: None)
    music = media.Music(runner=run) if "runner" in media.Music.__init__.__code__.co_varnames else media.Music()
    music._run = run
    assert music.playing_now() == (True, {"app": "Spotify", "title": "One", "artist": "Somebody"})
    assert music._linux_control("next") == {"player": "Spotify", "verified": True, "state": "playing", "now_playing": "Two by Somebody"}
    assert music._linux_control("pause")["verified"]
    assert music._linux_control("pause") is None  # nothing plays: the media key instead


def test_the_clipboard_gives_back_what_you_had(monkeypatch):
    from app.desktop import clipboard_other as other

    held = {"text": "mine", "kinds": "TARGETS\nUTF8_STRING\n"}

    def run(args, input=None, **_):
        if input is not None:
            held["text"] = input.decode()
        return Done(returncode=0, stdout=(held["kinds"] if "TARGETS" in args else held["text"]).encode())

    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    monkeypatch.setattr(other.shutil, "which", lambda name: name if name == "xclip" else None)
    clip = other.LinuxClipboard(run)
    saved = clip.save()
    mark = clip.set_text("XENIO's")
    assert held["text"] == "XENIO's" and clip.restore(saved, mark) and held["text"] == "mine"
    mark = clip.set_text("XENIO's")
    held["text"] = "you copied something new"
    assert not clip.restore(saved, mark) and held["text"] == "you copied something new"
    held["kinds"] = "TARGETS\nimage/png\n"
    assert clip.save().items is None  # a picture cannot be put back, so XENIO keeps away


# ---- Linux: the apps, the picture ---------------------------------------------------------------------------------------------


def test_a_desktop_file_is_read_as_the_menu_reads_it(tmp_path):
    from app.desktop import linux

    file = tmp_path / "code.desktop"
    file.write_text("# a comment\n[Desktop Entry]\nName=Code\nName[de]=Kode\nExec=env A=1 \"/opt/my code/code\" --new %F\nNoDisplay=false\n[Desktop Action new]\nName=Other\nExec=other\n")
    entry = linux.read_entry(file)
    assert entry["Name"] == "Code" and entry["Name[de]"] == "Kode"
    assert linux.program_of(entry["Exec"]) == "/opt/my code/code"
    started = []
    linux.shutil, kept = SimpleWhich(None), linux.shutil
    try:
        linux.start(str(file), run=lambda words, **_: started.append(words))
    finally:
        linux.shutil = kept
    assert started == [["env", "A=1", "/opt/my code/code", "--new"]]


class SimpleWhich:
    def __init__(self, answer):
        self.which = lambda _name: answer


def test_a_big_screen_is_made_smaller_evenly():
    from app.desktop import linux

    wide, high = 5120, 4
    row = b"".join(bytes((x % 251, 0, 0, 0)) for x in range(wide))
    small, w, h = linux.shrink(row * high, wide, high, 1568)
    assert (w, h) == (2560, 2) and len(small) == w * h * 4 and small[:12:4] == bytes((0, 2, 4))
    assert linux.shrink(row * high, wide, high, 5000)[1:] == (5120, 4)


def test_wayland_is_said_plainly(monkeypatch):
    from app.desktop import linux

    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-0")
    monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
    assert "Wayland" in linux.why_not() and "Xorg" in linux.why_not()


def test_pictures_without_the_macs_tools(tmp_path):
    Image = pytest.importorskip("PIL.Image")
    from app import pictures

    big = tmp_path / "big.png"
    Image.new("RGBA", (800, 400), (255, 0, 0, 0)).save(big)
    small = Image.open(__import__("io").BytesIO(pictures.fit(big, 200) or b""))
    assert small.size == (200, 100) and small.format == "JPEG" and small.getpixel((5, 5)) == (255, 255, 255)  # see-through becomes white, not black
    assert pictures.fit(b"no picture", 200) is None
    out = tmp_path / "out.jpg"
    assert pictures.edit(big, out, longest=400, crop=(100, 60), turn=90) == "" and Image.open(out).size == (60, 100)
    assert pictures.edit(tmp_path / "none.png", out) != ""


# ---- the window and its key ------------------------------------------------------------------------------------------------------


def test_the_windows_code_works_once():
    from app.ui.server import UiServer

    server = UiServer.__new__(UiServer)
    import threading

    server._once, server._once_lock, server.token, server.host, server.port = {}, threading.Lock(), "the-key", "127.0.0.1", 1
    code = server.window_url().partition("#once=")[2]
    assert "the-key" not in server.window_url()
    assert server.redeem("guess") == "" and server.redeem(code) == "the-key" and server.redeem(code) == ""


# ---- the setup --------------------------------------------------------------------------------------------------------------------


@pytest.mark.skipif(os.name == "nt", reason="a .desktop file")
def test_xenio_is_among_your_apps_on_linux(tmp_path, monkeypatch):
    from app import firstrun
    from app.desktop import linux

    _pretend(monkeypatch, "linux")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "share"))
    root = tmp_path / 'my "own" $folder'
    assert firstrun.add_to_menu(root) == "XENIO is in your apps"
    entry = linux.read_entry(tmp_path / "share" / "applications" / "xenio.desktop")
    assert entry["Name"] == "XENIO" and entry["Icon"].endswith("xenio.png") and entry["Terminal"] == "false"


def test_xenio_is_in_the_start_menu_on_windows(tmp_path, monkeypatch):
    from app import firstrun

    _pretend(monkeypatch, "windows")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    seen = {}

    def run(args, env=None, **_):
        seen.update(env, script=args[-1])
        Path(env["XENIO_LINK"]).write_text("")
        return Done(returncode=0, stderr="")

    root = tmp_path / "it's here"
    assert firstrun.add_to_menu(root, run=run) == "XENIO is in your Start menu"
    assert seen["XENIO_PY"].endswith("pythonw.exe") and "it's here" not in seen["script"]


def test_the_icons_are_there():
    assert (ROOT / "native/icons/xenio.png").read_bytes()[:4] == b"\x89PNG"
    assert (ROOT / "native/icons/xenio.ico").read_bytes()[:4] == b"\0\0\1\0"


def test_the_server_gets_the_part_that_knows_the_computer():
    from app.cloud import setup

    assert "app/host.py" in setup.MODULES


def test_windows_words_reach_the_right_part(monkeypatch, tmp_path):
    import importlib.util

    spec = importlib.util.spec_from_file_location("xenio_words", ROOT / "bin" / "words.py")
    words = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(words)
    import app.code.cli
    import app.main

    seen = []
    monkeypatch.setattr(app.code.cli, "main", lambda argv: seen.append(("code", argv)) or 0)
    monkeypatch.setattr(app.main, "main", lambda argv: seen.append(("xenio", argv)) or 0)
    monkeypatch.setattr(words, "HERE", tmp_path)
    assert words.main(["code", "--version"]) == 0 and seen.pop() == ("code", ["--cwd", os.getcwd(), "--version"])
    assert words.main(["health"]) == 0 and seen.pop() == ("xenio", ["--health"])
    assert words.main(["chat"]) == 0 and seen.pop() == ("xenio", [])
    (tmp_path / ".venv").mkdir()
    (tmp_path / ".venv" / ".code-only").write_text("")
    assert words.main(["health"]) == 1 and not seen
    assert words.main(["setup"]) == 0 and seen.pop() == ("code", ["--cwd", os.getcwd(), "--setup"])


def test_the_windows_files_are_plain():
    """PowerShell 5.1 reads a file without a mark as the PC's old alphabet, and cmd needs its own line ends (.gitattributes)."""
    assert (ROOT / "install.ps1").read_bytes().isascii() and (ROOT / "bin" / "xenio.cmd").read_bytes().isascii()
    assert "*.cmd text eol=crlf" in (ROOT / ".gitattributes").read_text()


@pytest.mark.skipif(sys.platform == "win32", reason="install.sh is for Mac and Linux; CI runs install.ps1 with a broken download")
@pytest.mark.parametrize("shell", [s for s in ("sh", "bash", "dash") if shutil.which(s)])
def test_the_installer_tries_again_and_says_why(tmp_path, shell):
    """A friend's PC said only "Python could not be downloaded": now it tries twice, and the program's own last words are on the screen."""
    text = (ROOT / "install.sh").read_text()
    parts = text[text.index("say() {"):text.index("download() {")]
    come = tmp_path / "come"
    script = tmp_path / "try.sh"
    script.write_text(f"""set -eu
LOG='{tmp_path}/log'; STEP=0; STEPS=6; : >"$LOG"
{parts}
sleep() {{ :; }}
second() {{ if [ -e '{come}' ]; then echo fine; else : >'{come}'; echo 'broke off'; return 1; fi; }}
never() {{ echo old; echo; echo 'error: the connection was reset'; return 7; }}
twice "getting it" second || fail "not this"
case "$1" in
  why) twice "getting Python" never || fail "Python could not be set up" ;;
  other) quietly "a try" never || warn "going on"; fail "something else" ;;
esac
""")
    runs = [subprocess.run([shell, str(script), what], capture_output=True, text=True, timeout=30) for what in ("why", "other")]
    assert [r.returncode for r in runs] == [1, 1]
    assert runs[0].stdout.count("trying once more") == 2, "once for what then came, once for what did not"
    assert "Python could not be set up" in runs[0].stderr and "Why:" in runs[0].stderr and "    error: the connection was reset\n" in runs[0].stderr
    assert "broke off" not in runs[0].stderr, "only the words of the program that failed"
    assert "Why:" not in runs[1].stderr, "what went wrong before has nothing to do with it"


@pytest.mark.parametrize("system", ["linux", "win32"])
def test_hermes_hears_about_the_right_computer(system):
    """XENIO's instructions for the model: no Mac words on a PC, and never longer than Hermes takes (4000 a section, 8000 in all)."""
    code = f"""
import importlib.util, json, os, sys, tempfile
os.environ.update(XENIO_GUARD="1", XENIO_ROOT={str(ROOT)!r}, XENIO_DATA_DIR=tempfile.mkdtemp())
import app.host, app.tools.desktop, subprocess, asyncio, ctypes  # loaded as what this is; only the prompts look at the name below
sys.platform = {system!r}
spec = importlib.util.spec_from_file_location("guard", {str(ROOT / "hermes_plugin/xenio-guard/__init__.py")!r})
g = importlib.util.module_from_spec(spec); spec.loader.exec_module(g)
g._DESKTOP_PLATFORM = True
from app.safety import policy
g._state["paths"] = policy.default_path_policy()
print(json.dumps([g._system_prompt(), g._web_prompt(), g._personal_prompt()]))
"""
    done = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr[-2000:]
    parts = json.loads(done.stdout.strip().splitlines()[-1])
    said = " ".join(parts)
    assert "macOS" not in said and "Safari" not in said and "Mac " not in said
    assert ("Recycle Bin" in said) == (system == "win32") and ("Git Bash" in said) == (system == "win32")
    assert all(len(p) <= 3900 for p in parts) and sum(map(len, parts)) + 240 <= 8000


def test_without_a_key_the_ears_come_with_the_setup(monkeypatch):
    from app import firstrun

    settings = Done(voice=Done(stt_engine="local"))
    _pretend(monkeypatch, "windows")
    assert firstrun.hears_here(settings) and not firstrun.hears_here(Done(voice=Done(stt_engine="cloud")))
    _pretend(monkeypatch, "mac")
    assert not firstrun.hears_here(settings)


def test_nothing_uses_pillows_imagemath():
    # CI accepts CVE-2026-137940 (a crash in ImageMath's division, no fixed Pillow yet) only because of this.
    root = Path(__file__).resolve().parent.parent
    named = [str(p.relative_to(root)) for folder in ("app", "bin", "hermes_plugin") for p in (root / folder).rglob("*.py")
             if "ImageMath" in p.read_text(encoding="utf-8")]
    assert named == []


# ---- what the first real Windows runs taught ------------------------------------------------------------------------------------


def test_a_file_that_git_wrote_on_windows_is_edited_and_keeps_its_line_ends(tmp_path):
    from app.code import tools
    from app.foundry import runtime

    text = "def add(a, b):\r\n    # sum\r\n    return a - b\r\n"
    changed, n = tools._replace(text, "    # sum\n    return a - b", "    # the sum\n    return a + b", False, "a.py")
    assert n == 1 and changed == "def add(a, b):\r\n    # the sum\r\n    return a + b\r\n"
    file = tmp_path / "a.py"
    file.write_bytes(text.encode())
    said, ok = runtime._patch({"path": "a.py", "old_string": "    # sum\n    return a - b", "new_string": "    return a + b"}, tmp_path)
    assert ok, said
    assert file.read_bytes() == b"def add(a, b):\r\n    return a + b\r\n"
    assert tools._replace("a\r\nb\nc", "b", "x\ny", False, "mixed")[0] == "a\r\nx\ny\nc"  # both kinds in one file: only what was asked


def test_the_memory_of_this_computer_is_known(monkeypatch):
    assert 1024 < host.memory_mb() < 4_000_000


def test_a_folder_that_git_filled_goes_away(tmp_path):
    folder = tmp_path / "copy"
    subprocess.run(["git", "init", "-q", str(folder)], check=True)
    (folder / "a.txt").write_text("a")
    subprocess.run(["git", "-C", str(folder), "add", "."], check=True)  # its objects are read-only
    host.clear_away(folder)
    assert not folder.exists()
    host.clear_away(folder)  # and nothing to do is no problem


def test_a_line_of_shell_arrives_as_it_was_written():
    line = "printf '%s|' 'C:\\Users\\me' \"it's\" 'a\\\\b'\nprintf '%s' \"two \\\"lines\\\"\""
    done = subprocess.run(host.shell(line), capture_output=True, text=True, timeout=60)
    assert done.stdout == "C:\\Users\\me|it's|a\\\\b|two \"lines\"", done.stderr


def test_windows_paths_are_judged_in_a_command(monkeypatch, tmp_path):
    from app.safety import policy

    monkeypatch.setattr(policy, "_WINDOWS", True)
    assert policy._with_slashes(r"echo x > C:\Users\me\.ssh\config") == "echo x > C:/Users/me/.ssh/config"
    assert policy._with_slashes(r"grep 'a\|b' notes.txt") == r"grep 'a\|b' notes.txt"
    record = r"C:\Users\me\xenio\engineering\sessions.json"
    for way in (record, record.replace("\\", "/"), "/c/Users/me/xenio/engineering/sessions.json", record.upper()):
        assert policy._names_file(policy.json_text({"command": f"echo x > {way}"}), record), way
    assert not policy._names_file(policy.json_text({"command": "echo x > notes.txt"}), record)


def test_the_secrets_of_connected_servers_never_go_into_a_backup(tmp_path):
    from app.backup import secret_file

    file = tmp_path / "servers.json"
    file.write_text("{}")
    file.chmod(0o644)  # as every file looks on Windows
    assert secret_file(file)
    (tmp_path / "servers.json.txt").write_text("")
    (tmp_path / "servers.json.txt").chmod(0o644)
    assert not secret_file(tmp_path / "servers.json.txt")


def test_a_script_is_a_script_whatever_the_registry_says(monkeypatch):
    import mimetypes

    monkeypatch.setattr(mimetypes, "guess_type", lambda _name, strict=True: ("text/plain", None))  # what some Windows programs leave behind
    _pretend(monkeypatch, "windows")
    assert host.file_type("app.js") == "text/javascript" and host.file_type("look.css") == "text/css" and host.file_type("a.unheard-of") == "text/plain"
    _pretend(monkeypatch, "mac")
    assert host.file_type("app.js") == "text/plain"  # there the computer's own list is asked, as always


def test_a_file_in_use_for_a_moment_is_replaced_and_one_in_use_for_long_is_an_error(tmp_path):
    new, old = tmp_path / "new", tmp_path / "old"
    new.write_text("new")
    old.write_text("old")
    tries = []

    def busy(src, dst, times=3):
        tries.append(1)
        if len(tries) <= times:
            raise PermissionError(13, "Access is denied")
        os.rename(src, dst) if os.name != "nt" else Path(dst).write_text(Path(src).read_text())

    host.patient(busy)(new, old)
    assert old.read_text() == "new" and len(tries) == 4
    with pytest.raises(PermissionError):
        host.patient(lambda src, dst: (_ for _ in ()).throw(PermissionError(13, "Access is denied")), seconds=0.05)(new, old)


def test_only_its_own_children_count_as_xenio_on_windows(monkeypatch):
    """1000 is XENIO, 5000 the gateway. Hermes comes through its two starters; what Hermes runs for an agent has the same XENIO above it, further up."""
    programs = {1000: r"C:\Python\python.exe", 1001: r"C:\Users\me\hermes\venv\Scripts\hermes.exe", 1002: r"C:\Users\me\hermes\venv\Scripts\python.exe", 1003: r"C:\Python\python.exe",
                1004: r"C:\Program Files\Git\bin\bash.exe", 1005: r"C:\x\Scripts\python.exe", 1006: r"C:\Python\python.exe", 1007: r"C:\Python\python.exe"}
    monkeypatch.setattr(host, "_program", lambda pid: programs.get(pid, ""))
    monkeypatch.setattr(host, "parents", lambda: {1001: 1000, 1002: 1001, 1003: 1002, 1004: 1003, 1005: 1004, 1006: 1005, 1007: 1003, 1000: 4})
    assert host.own_child(1001, 1000) and host.own_child(1003, 1000)  # Hermes
    assert not host.own_child(1006, 1000) and not host.own_child(1007, 1000) and not host.own_child(1004, 1000)  # what it runs
    assert not host.own_child(4242, 1000) and not host.only_starts(1003) and not host.only_starts(4242)
