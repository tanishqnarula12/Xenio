"""Starts the real XENIO window server on this machine and asks it what a person would: python tests/live_ui.py
Its own data folder, no key needed, nothing is sent anywhere. For Windows and Linux (a Mac has its own checks)."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PORT = 8799


def ask(path: str, body: dict | None = None, **headers) -> tuple[int, dict]:
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", data=data, headers={"Content-Type": "application/json", **headers}, method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(request, timeout=30) as answer:
            text = answer.read().decode("utf-8", "replace")
            return answer.status, json.loads(text) if text.startswith("{") else {"text": text}
    except urllib.error.HTTPError as exc:
        return exc.code, {}


def main() -> int:
    if sys.platform == "darwin" and not os.environ.get("XENIO_LIVE_COPY"):  # there it would find your own XENIO's keys and Hermes
        print("this is for Windows and Linux")
        return 2
    folder = Path(tempfile.mkdtemp(prefix="xenio-live-ui-"))
    out = folder / "out.txt"
    env = {**os.environ, "XENIO_DATA_DIR": str(folder / "data"), "XENIO_CI": "1", "PYTHONUNBUFFERED": "1", "PYTHONUTF8": "1"}
    with out.open("wb") as log:
        xenio = subprocess.Popen([sys.executable, "-m", "app.main", "--ui", "--no-browser", "--ui-port", str(PORT)], cwd=ROOT, env=env, stdout=log, stderr=log, stdin=subprocess.DEVNULL)
    started, bad = time.monotonic(), []

    def check(name: str, ok: bool, note: object = "") -> None:
        print(f"{'ok  ' if ok else 'FAIL'} {name} {'' if ok else str(note)[:3000]}", flush=True)
        if not ok:
            bad.append(name)

    try:
        token = ""
        while time.monotonic() - started < 120 and xenio.poll() is None and not token:
            found = re.search(r"#token=([\w-]+)", out.read_text(encoding="utf-8", errors="replace"))
            token = found[1] if found else ""
            time.sleep(0.3)
        check(f"it starts ({time.monotonic() - started:.1f} s)", bool(token), out.read_text(encoding="utf-8", errors="replace")[-3000:])
        if not token:
            return 1
        origin = {"Origin": f"http://127.0.0.1:{PORT}"}
        key = {"Authorization": f"Bearer {token}"}
        code, page = ask("/")
        check("the page is there", code == 200 and "<div id=\"root\"" in page.get("text", ""), page)
        check("nobody gets in without the key", ask("/api/v1/snapshot")[0] == 401)
        code, snap = ask("/api/v1/snapshot", **key)
        check("it says which computer it is on", code == 200 and snap.get("platform") == sys.platform and snap.get("can_quit") is True, (code, {k: snap.get(k) for k in ("platform", "can_quit")}))
        for path in ("/api/v1/health", "/api/v1/tools", "/api/v1/settings", "/api/v1/memory", "/api/v1/today", "/api/v1/remote", "/api/v1/plan"):
            code, got = ask(path, **key)
            check(path, code in (200, 404), code)
            if path.endswith("health"):
                for c in got.get("checks", []):
                    print(f"       {c.get('status', ''):5} {c.get('name', '')}: {str(c.get('detail', ''))[:160]}")
        check("a website cannot open or quit it", ask("/api/v1/window", {}, **{**origin, "X-XENIO-Show": "1"})[0] == 403 and ask("/api/v1/quit", {}, **origin)[0] == 401)
        again = subprocess.run([sys.executable, "-m", "app.main", "--ui", "--no-browser", "--ui-port", str(PORT)], cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
        check("a second start finds the first", again.returncode == 0 and "already running" in again.stdout, again.stdout[-500:] + again.stderr[-500:])
        check("Quit is heard", ask("/api/v1/quit", {}, **origin, **key)[0] == 200)
        try:
            check("and it ends", xenio.wait(40) == 0, xenio.returncode)
        except subprocess.TimeoutExpired:
            check("and it ends", False, "still running after 40 s")
        said = out.read_text(encoding="utf-8", errors="replace").replace(token, "...")
        check("nothing crashed on the way", "Traceback" not in said, said[max(0, said.find("Traceback") - 200):])

        # opened and quit at once, while Hermes is still starting: it has to end too, and that is no crash
        with out.open("wb") as log:
            xenio = subprocess.Popen([sys.executable, "-m", "app.main", "--ui", "--no-browser", "--ui-port", str(PORT)], cwd=ROOT, env=env, stdout=log, stderr=log, stdin=subprocess.DEVNULL)
        started, token = time.monotonic(), ""
        while time.monotonic() - started < 60 and xenio.poll() is None and not token:
            found = re.search(r"#token=([\w-]+)", out.read_text(encoding="utf-8", errors="replace"))
            token = found[1] if found else ""
            time.sleep(0.1)
        time.sleep(1)
        check("it can be quit right after it opened", bool(token) and ask("/api/v1/quit", {}, **origin, Authorization=f"Bearer {token}")[0] == 200)
        try:
            check("and it ends then too", xenio.wait(40) == 0, xenio.returncode)
        except subprocess.TimeoutExpired:
            check("and it ends then too", False, "still running after 40 s")
        said = out.read_text(encoding="utf-8", errors="replace").replace(token or "no token", "...")
        check("and calls nothing a crash", "Traceback" not in said and "exited unexpectedly" not in said, said[-3000:])
    finally:
        if xenio.poll() is None:
            xenio.kill()
    print(f"\n{'all good' if not bad else 'not: ' + ', '.join(bad)}")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
