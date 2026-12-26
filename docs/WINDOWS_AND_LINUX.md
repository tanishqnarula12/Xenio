# XENIO on Windows and Linux

XENIO was built on a Mac, and the Mac is still where it can do the most. Since December 2026 the same XENIO also installs and
runs on a Windows PC and on Linux. This page says what works there, what does not, and why.

## Install

**Windows 10 or 11**, in PowerShell (no administrator needed):

```powershell
irm https://raw.githubusercontent.com/tanishqnarula12/Xenio/main/install.ps1 | iex
```

**Linux** with glibc (Ubuntu, Debian, Fedora, Arch, openSUSE...), in a terminal:

```bash
curl -fsSL https://raw.githubusercontent.com/tanishqnarula12/Xenio/main/install.sh | sh
```

Each asks one question (which free key to use). XENIO is then in your Start menu or among your apps, and `xenio` works in every
terminal. It opens in a window of its own when Chrome, Edge, Brave or Chromium is there, else as a tab of your browser. To end it:
Settings, **Quit XENIO**.

On Linux the installer names the small things that your system is missing (for example `bubblewrap` for the sandbox) and the one
command that brings them. It never asks for your password itself. Without them XENIO works too, only less well:

| Named by the installer as | Package (Ubuntu, Debian) | For |
|---|---|---|
| sound | `libportaudio2` | your microphone and speakers |
| sandbox | `bubblewrap` ([on Ubuntu, one more step](SANDBOX.md#linux)) | running code that a model wrote |
| notes | `libnotify-bin` | notifications |
| clipboard | `xclip`, or `wl-clipboard` on Wayland | pasting long text and code |
| music | `playerctl` | what is playing, and the right player |
| controls | `python3-gi gir1.2-atspi-2.0` | reading buttons and fields by their names |

For C++ in the DSA coach: `g++` runs and judges your code, and `clang` is needed only to step through it.

## What works where

| | Mac | Windows | Linux |
|---|---|---|---|
| Chat, voice, "Hey XENIO", spoken answers | yes | yes | yes |
| Hearing without any key | Apple's recognition | on the PC (Moonshine, English) | on the computer (Moonshine, English) |
| Opens apps and pages | yes | yes | yes |
| Mouse, keyboard, windows, reading buttons by name | yes | yes | with X11 ([Wayland](#wayland)) |
| Looks at your screen when you ask | yes | yes | yes |
| Music: play, pause, next, volume | yes | media keys, exact volume | yes, and what is playing (`playerctl`) |
| My day, reminders, mail, calendar, briefing, outreach | yes | yes | yes |
| Notifications | yes | yes | yes |
| DSA coach: lessons, drills, interviews | yes | yes | yes |
| DSA coach: running your code | yes | [not yet](#why-code-does-not-run-by-itself-on-windows) | yes |
| The War Room (a team that builds software) | yes | plans and writes, [cannot run code yet](#why-code-does-not-run-by-itself-on-windows) | yes |
| XENIO Code (terminal, VS Code) | yes, sandboxed | yes, every command asks first | yes, sandboxed |
| Your phone and XENIO Cloud | yes | the app through XENIO Cloud; not the PC's own screen yet | yes |
| The floating orb, Reflex, Phantom Mode | yes | no | no |
| Forms filled from your saved details, Safari's pages by name | yes | no | no |
| Listening to a meeting's sound | yes | no | no |

## Wayland

Most new Linux desktops run on Wayland, and Wayland lets no program move the mouse or press keys in another program's window. That
is a decision of Wayland's makers, and a sensible one. XENIO does not work around it: it talks, answers, opens apps and pages, plays
music, and says plainly that it cannot click there. If you want XENIO's hands, choose the **Xorg** session (Ubuntu: the gear
on the sign-in screen, "Ubuntu on Xorg").

## Why code does not run by itself on Windows

XENIO's rule is: code that a model wrote runs inside a wall, or it does not run. On a Mac that wall is `sandbox-exec`, on Linux
[bubblewrap](SANDBOX.md#linux). Windows has nothing like them that works without an administrator and that XENIO has tested, so there
the War Room's agents and the coach's judge refuse to run code, and say so.

**XENIO Code** is the exception, because you sit in front of it: each command that is more than reading waits for your yes, also in
Auto mode. It then runs as if you had typed it, only without your keys in its environment, with a time limit, and in a Windows
Job Object, which limits its memory and processes and ends everything that it started.

## Where things are

| | Windows | Linux |
|---|---|---|
| XENIO itself | `%LOCALAPPDATA%\xenio-app` | `~/.local/share/xenio-app` |
| Chats, memory, voice models | `%LOCALAPPDATA%\xenio` | `~/.local/share/xenio` |
| Tokens and passwords | Windows' Credential Manager | your desktop's keyring, else `~/.config/xenio/keys.json` (readable only by you) |
| Hermes Agent | `%LOCALAPPDATA%\hermes` | `~/.hermes` |
| The install log | `%LOCALAPPDATA%\xenio\logs\install.log` | `~/.local/state/xenio/XENIO-install.log` |

Take it off again: `powershell -ExecutionPolicy Bypass -File "$env:LOCALAPPDATA\xenio-app\install.ps1" -Uninstall`, or
`~/.local/share/xenio-app/install.sh --uninstall`.

## How it is tested

Every change is installed with the real installers on GitHub's Windows and Ubuntu machines. There XENIO's window server is really
started and asked, and XENIO's hands write into a real editor (Notepad, Mousepad), save, and compare the file letter by
letter (`tests/live_ui.py`, `tests/live_desktop.py`), next to the test suite. What a machine without a microphone, speakers and a
person cannot show is newer and less tried than on the Mac. If something is off, `xenio health` names it, and
[an issue](https://github.com/tanishqnarula12/Xenio/issues) helps a lot.

## For developers

`app/host.py` is the one place that knows which computer it is. The Mac's own code stayed where it was; the other two branch off
before it: `app/desktop/windows.py`, `win32.py` and `uia.py` for Windows, `linux.py` and `atspi.py` for Linux, `app/keys.py` for
secrets, `app/foundry/bare.py` for XENIO Code's commands on Windows.
