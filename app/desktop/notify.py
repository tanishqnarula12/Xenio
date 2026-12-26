"""Desktop notifications (macOS Notification Center) through AppleScript's ``display notification``.

The title and text reach osascript as arguments (``on run argv``), never inside the script source, so a reminder, an
email subject or an agent's message cannot change what runs. macOS shows them as coming from "Script Editor"; if they
do not appear, allow notifications for Script Editor in System Settings > Notifications.
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys

from app import host
from app.logging_setup import event

log = logging.getLogger("xenio.desktop.notify")

_SCRIPT = """on run argv
  if (item 4 of argv) is "1" then
    display notification (item 2 of argv) with title (item 1 of argv) subtitle (item 3 of argv) sound name "Glass"
  else
    display notification (item 2 of argv) with title (item 1 of argv) subtitle (item 3 of argv)
  end if
end run"""


def _clip(text: str, limit: int) -> str:
    text = " ".join("".join(ch if ch.isprintable() else " " for ch in str(text or "")).split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


# The words come through the environment, never inside the script: as on the Mac, a mail's subject cannot change what runs.
_TOAST = """$ErrorActionPreference = 'Stop'
[void][Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]
[void][Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom, ContentType = WindowsRuntime]
$x = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02)
$t = $x.GetElementsByTagName('text')
[void]$t.Item(0).AppendChild($x.CreateTextNode($env:XENIO_NOTE_TITLE))
[void]$t.Item(1).AppendChild($x.CreateTextNode($env:XENIO_NOTE_TEXT))
if ($env:XENIO_NOTE_QUIET) { $a = $x.CreateElement('audio'); $a.SetAttribute('silent', 'true'); [void]$x.DocumentElement.AppendChild($a) }
$app = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe'
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($app).Show((New-Object Windows.UI.Notifications.ToastNotification $x))"""


def _elsewhere(title: str, text: str, sound: bool, run) -> bool:
    """A toast on Windows (through its own PowerShell 5, so it says so underneath), the desktop's notifications on Linux."""
    if host.WINDOWS:
        args = ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", _TOAST]
        more = {"env": {**os.environ, "XENIO_NOTE_TITLE": title, "XENIO_NOTE_TEXT": text, "XENIO_NOTE_QUIET": "" if sound else "1"}, "creationflags": host.NO_WINDOW}
    else:
        if shutil.which("notify-send") is None:
            return False
        args, more = ["notify-send", "--app-name=XENIO", "--", title, text], {}
    try:
        done = run(args, capture_output=True, text=True, timeout=20, stdin=subprocess.DEVNULL, **more)
    except (OSError, subprocess.SubprocessError) as exc:
        event(log, "Desktop notification failed", logging.WARNING, error=str(exc)[:200])
        return False
    if done.returncode != 0:
        event(log, "Desktop notification failed", logging.WARNING, error=(done.stderr or "")[:200])
    return done.returncode == 0


def notify(title: str, message: str, subtitle: str = "", sound: bool = True, run=subprocess.run) -> bool:
    """Show one notification. Returns False (and logs why) when it could not be shown; never raises."""
    if sys.platform != "darwin":
        return _elsewhere(_clip(title, 80) or "XENIO", _clip(f"{subtitle}: {message}" if subtitle else message, 400), sound, run)
    args = ["osascript", "-e", _SCRIPT, "--", _clip(title, 80) or "XENIO", _clip(message, 400), _clip(subtitle, 80),
            "1" if sound else "0"]
    try:
        done = run(args, capture_output=True, text=True, timeout=10, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as exc:
        event(log, "Desktop notification failed", logging.WARNING, error=str(exc)[:200])
        return False
    if done.returncode != 0:
        event(log, "Desktop notification failed", logging.WARNING, error=(done.stderr or "")[:200])
        return False
    return True
