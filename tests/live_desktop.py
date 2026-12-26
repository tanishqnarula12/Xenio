"""XENIO's hands and eyes on a real Windows or Linux screen: python tests/live_desktop.py
GitHub's own machines run it, and you can too. It opens a small editor of its own (Notepad, Mousepad) with a file of its own, and works only in that one: what it
typed is read back from the file that the editor saved, so "it typed" is proven, not believed."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
FOLDER = Path(tempfile.mkdtemp(prefix="xenio-live-"))
os.environ["XENIO_DATA_DIR"] = str(FOLDER / "data")

from app import host  # noqa: E402

results: list[tuple[str, bool]] = []


def check(name: str, work, needed: bool = True) -> bool:
    started = time.monotonic()
    try:
        said = work()
        ok, note = said is True, "" if said is True else str(said)[:300]
    except Exception as exc:  # noqa: BLE001 - every part is tried
        ok, note = False, f"{type(exc).__name__}: {exc}"[:300]
    if needed or ok:
        results.append((name, ok))
    print(f"{'ok  ' if ok else 'FAIL' if needed else 'n/a '} {name} ({time.monotonic() - started:.2f} s) {note}", flush=True)
    return ok


def until(what, seconds: float = 15.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if got := what():
            return got
        time.sleep(0.1)
    return None


def main() -> int:
    from app.tools import desktop
    from app.tools.base import ToolContext
    from app.safety.policy import default_path_policy

    if host.MAC or not host.has_screen():
        print("this is for a Windows or Linux screen")
        return 2
    if host.LINUX:
        from app.desktop import linux

        if not check("the X server lets XENIO work", lambda: linux.why_not() or True):
            return 1
    ctx = ToolContext(paths=default_path_policy(), cwd=str(FOLDER), session="live")

    def do(tool, **args) -> dict:
        out = tool(args, ctx)
        data = getattr(out, "data", None) or {}
        if not out.success:
            raise RuntimeError(f"{out.status}: {out.message}")
        return data

    paper = FOLDER / "xenio live paper.txt"
    paper.write_text("", encoding="utf-8")
    if os.environ.get("CI"):
        for old in ("notepad.exe",) if host.WINDOWS else ():
            subprocess.run(["taskkill", "/IM", old, "/F"], capture_output=True)
    editor = shutil.which("notepad" if host.WINDOWS else "mousepad")
    if editor is None:
        print("no editor to try it with (mousepad)")
        return 2
    own = subprocess.Popen([editor, str(paper)])

    def find():
        return next((w for w in do(desktop.window, action="list").get("windows", []) if "xenio live paper" in str(w.get("title", "")).lower()), None)

    try:
        if not check("a new window is seen", lambda: until(find) is not None or f"windows: {do(desktop.window, action='list')}"):
            return 1
        check("it comes to the front", lambda: bool(do(desktop.window, action="focus", name="xenio live paper")))
        words = "Hello from XENIO: 5 < 6 & ünïcödé, नमस्ते {}[]\\|~ 'quotes'"
        check("the keyboard types", lambda: bool(do(desktop.gui, action="type", text=words, window="xenio live paper")))
        check("a shortcut saves", lambda: bool(do(desktop.gui, action="key", keys="ctrl+s", window="xenio live paper")))
        check("the editor really has every letter", lambda: until(lambda: paper.read_text(encoding="utf-8-sig").strip() == words, 5) is True or repr(paper.read_text(encoding="utf-8-sig")))
        long = "\n".join(f"line {i}: the quick brown fox" for i in range(40))
        check("a long text is pasted", lambda: bool(do(desktop.gui, action="paste", text=long, select_all=True, window="xenio live paper")))
        do(desktop.gui, action="key", keys="ctrl+s", window="xenio live paper")
        check("all of it is there", lambda: until(lambda: paper.read_text(encoding="utf-8-sig").replace("\r\n", "\n").strip() == long, 5) is True or repr(paper.read_text(encoding="utf-8-sig")[:200]))
        check("text is read back by copying", lambda: "line 39" in str(do(desktop.gui, action="copy", select_all=True, window="xenio live paper")))
        check("controls are found by name", lambda: bool(do(desktop.find_ui, query="File", window="xenio live paper").get("elements")) or "none", needed=True)

        def picture():
            from app.vision.capture import ScreenCapture

            image = ScreenCapture().capture_window()
            sizes = (image.width, image.height, len(image.data))
            return sizes[0] > 100 and sizes[1] > 50 and sizes[2] > 500 or str(sizes)

        check("the window is seen as a picture", picture)
        check("minimize and back", lambda: bool(do(desktop.window, action="minimize", name="xenio live paper")) and bool(do(desktop.window, action="focus", name="xenio live paper")))
        check("the installed apps are known", lambda: len(do(desktop.list_apps, query="").get("apps", [])) > 0)
        check("it closes", lambda: bool(do(desktop.window, action="close", name="xenio live paper")) and until(lambda: find() is None, 8) is True)
    finally:
        if own.poll() is None:
            own.kill()

    from app.keys import Keys

    def keys() -> bool:
        k = Keys("xenio-live-test")
        k.put("a", "invented")
        try:
            return k.get("a") == "invented"
        finally:
            k.delete("a")

    check("a key is kept and given back", keys)

    def volume():
        from app.desktop import volume as v

        try:
            now = v.change("40")
        except v.VolumeError as exc:
            return f"no speakers here: {exc}"
        return now["volume"] == 40

    check("the volume", volume, needed=False)

    def note():
        from app.desktop.notify import notify

        return notify("XENIO", "This is the live test") or "refused"

    check("a notification", note, needed=False)

    def trash():
        from app.tools import filesystem

        gone = Path.home() / "xenio live trash test.txt"
        gone.write_text("x", encoding="utf-8")
        filesystem._recycle(gone)
        return not gone.exists()

    check("a file goes to the trash", trash)
    bad = [n for n, ok in results if not ok]
    print(f"\n{len(results) - len(bad)} of {len(results)} work" + (f"; not: {', '.join(bad)}" if bad else ""))
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
