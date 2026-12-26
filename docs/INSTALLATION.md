# Installing XENIO

## One line

A Mac or Linux, in a terminal:

```bash
curl -fsSL https://raw.githubusercontent.com/tanishqnarula12/Xenio/main/install.sh | sh
```

Windows, in PowerShell:

```powershell
irm https://raw.githubusercontent.com/tanishqnarula12/Xenio/main/install.ps1 | iex
```

(The tables below are for the Mac. **[Windows and Linux](WINDOWS_AND_LINUX.md)** have a page of their own: what works there, and where things are.)

That is all of it. It asks one question (which free key to use) and ends with XENIO speaking to you. You can read
[the script](../install.sh) first; it needs no password. If it stops (weak internet, a closed window), run the same line
again: it goes on where it was.

| It brings | Where it goes |
|---|---|
| XENIO's code, its own Python and packages, its screens, its Mac app | `~/.local/share/xenio-app` (or `$XENIO_HOME`) |
| The `xenio` command | `~/.local/bin/xenio` |
| XENIO for Spotlight and the Dock | `~/Applications/XENIO.app` |
| Its voice and wake word (about 140 MB), and later your chats and memory | `~/.local/share/xenio` |
| [Hermes Agent](https://github.com/NousResearch/hermes-agent), the engine under the chat, by its own installer | `~/.hermes` (an existing one is used, and its settings stay yours) |
| Apple's Command Line Tools, if they are missing | Apple's own window asks you |

| Option (after `sh -s --`) | |
|---|---|
| `--no-questions` | the key later, with `xenio setup` |
| `--code-only` | only [XENIO Code](../README.md#xenio-code): the terminal command and the editor extension ([on Linux](#xenio-code-on-linux)) |
| `--upgrade` | the newest version first (the same as `xenio update`) |
| `--uninstall` | takes XENIO off; your key, chats and memory stay until you delete the two folders |

**Which key?** [OpenRouter](https://openrouter.ai/settings/keys): free models, no card, about 50 requests a day.
[Nabh](https://nabh.cloud): 50 free credits for one model (GPT OSS 20B), no card; a paid plan adds the War Room's
stronger models, pictures, reading your screen and Hindi speech. With a free key XENIO hears with Apple's speech recognition
and speaks with its own voice, both on your Mac. Change the key at any time with `xenio setup`.

**Something is not right?** `xenio health` names it in plain words. The installer's log is `~/Library/Logs/XENIO-install.log`.

## XENIO Code on Linux

All of XENIO [runs on Linux](WINDOWS_AND_LINUX.md). On a server, or if you only want the coding agent for the terminal:

```bash
sudo apt install bubblewrap git curl     # the sandbox commands run in (Fedora: dnf, Arch: pacman -S)
curl -fsSL https://raw.githubusercontent.com/tanishqnarula12/Xenio/main/install.sh | sh -s -- --code-only
```

It asks for one key, and then `xenio code` works in any project folder. On Ubuntu 23.10 and later bubblewrap needs one
permission first: [two lines, and why](SANDBOX.md#linux). Without a working sandbox XENIO Code still reads and edits, but refuses
to run commands, and says what is missing. `/team` needs the War Room, so all of XENIO. Log: `~/.local/state/xenio/XENIO-install.log`.

# Step by step

The same by hand, for developers and for a look at each part. ## What is supported

| | Supported | Notes |
|---|---|---|
| **Operating system** | macOS 26 or later, Apple silicon | Built and used here every day. The orb, Reflex, Safari scripting and the native helpers are macOS-only. |
| | Linux with glibc, x86-64 or ARM | New. Installed and tested in CI on Ubuntu 24.04. [What works](WINDOWS_AND_LINUX.md#what-works-where) |
| | Windows 10 (1809) or later | New. Installed and tested in CI on GitHub's Windows machines. [What works](WINDOWS_AND_LINUX.md#what-works-where) |
| **Python** | 3.11 or later | CI tests 3.12 and 3.14. Development uses 3.14. |
| **Node.js** | 22 | Only to build the interface (`ui/`). |
| **Hermes Agent** | 0.22 or later | XENIO's chat assistant. It is installed separately; XENIO never imports its code. |

## 1. Get the code

```bash
git clone https://github.com/tanishqnarula12/Xenio.git
cd Xenio
```

## 2. Python environment

```bash
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.lock   # exact, tested versions
```

`requirements.txt` lists the same packages with version ranges, if you prefer those.

## 3. Keys and settings

```bash
cp .env.example .env
```

Open `.env` and set at least:

```ini
STT_API_KEY=PASTE_YOUR_KEY_HERE   # speech to text
TTS_API_KEY=PASTE_YOUR_KEY_HERE   # text to speech
```

The defaults use [nabh.cloud](https://nabh.cloud), whose key also runs the War Room's models. Any OpenAI-compatible
speech endpoint works: change `STT_API_URL`, `STT_MODEL`, `TTS_API_URL`, `TTS_MODEL` and `TTS_VOICE`. Every other
setting in `.env.example` is optional and documented there. `.env` is git-ignored; never commit it.

**Optional: a voice that runs on your Mac.** English replies can be spoken by Kokoro on the Mac itself, which starts
speaking sooner and does not depend on the speech service being fast. Download the model (about 185 MB, from the
sherpa-onnx project's official release) into XENIO's data folder:

```bash
mkdir -p ~/.local/share/xenio/models && cd ~/.local/share/xenio/models
curl -fLO https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/kokoro-int8-multi-lang-v1_0.tar.bz2
tar xjf kokoro-int8-multi-lang-v1_0.tar.bz2 && rm kokoro-int8-multi-lang-v1_0.tar.bz2
```

XENIO uses it on its next start when it is there (`TTS_ENGINE=auto`); other languages still use the remote voice.
`TTS_VOICE=af_heart` is the most natural-sounding English voice. You can also choose one in Settings, Voice: that goes before `TTS_VOICE`. If you set `XENIO_DATA_DIR`, put `models/` there instead.

## 4. Hermes Agent

Install [Hermes Agent](https://github.com/NousResearch/hermes-agent) and check it works with `hermes status`. Then
install XENIO's guard plugin into it, which gives Hermes XENIO's tools and puts XENIO's safety policy in front of every
tool call:

```bash
.venv/bin/python -m app.main --install-guard
```

To undo this later, see [SETUP.md](SETUP.md#undoing-xenios-change-to-hermes).

## 5. The interface

```bash
cd ui && npm ci && npm run build && cd ..
```

## 6. Native helpers (macOS)

The floating orb, the War Room's private browsers and the password vault are small Swift programs. They build on
first use; to build them up front:

```bash
bash native/orb/build.sh
bash native/hands/build.sh
```

They need Apple's Command Line Tools (`xcode-select --install`).

## 7. Check everything

```bash
.venv/bin/python -m app.main --health
```

It names anything missing, including each macOS permission below.

## 8. Start it

```bash
.venv/bin/python -m app.main --ui      # the app: chat, War Room, Mission Control
.venv/bin/python -m app.main --voice   # voice only: say "Hey Xenio"
```

## macOS permissions

macOS grants these to the app XENIO is started from (Terminal, your editor, or XENIO Orb when you start it from the
Dock), not to Python. Allow them in *System Settings > Privacy & Security*:

| Permission | Needed for |
|---|---|
| **Microphone** | voice mode (macOS asks the first time) |
| **Speech Recognition** | hearing you with a free key: Apple's own, on this Mac (macOS asks the first time) |
| **Accessibility** | reading and pressing controls in other apps, typing, window control |
| **Screen & System Audio Recording** | "look at my screen", window titles |
| **Automation** | controlling Safari, Terminal, Music and Spotify (macOS asks the first time) |

## Optional

| What | How |
|---|---|
| **Agents in your own Safari** | Safari > Settings > Advanced > *Show features for web developers*, then Develop > Developer Settings > *Allow JavaScript from Apple Events*. This lets any app you allowed to control Safari run scripts in your pages, so turn it on only if you are comfortable with that. |
| **Figma** | In the Figma desktop app: Plugins > Development > *Import plugin from manifest*, pick `native/figma-plugin/manifest.json`, run it in your file and paste the pairing code from War Room > Connectors. |
| **GitHub** | `gh auth login`. XENIO uses that sign-in and never sees the token. |
| **Google Calendar and Gmail (read-only)** | [PERSONAL_INTEGRATIONS.md](PERSONAL_INTEGRATIONS.md) |
| **MCP servers** | War Room > Connectors. Tokens are kept in the macOS Keychain. |
| **Spotify instead of YouTube for songs** | `SPOTIFY_CLIENT_ID` and `SPOTIFY_CLIENT_SECRET` in `.env` |

## Uninstall

Remove the guard from Hermes ([SETUP.md](SETUP.md#undoing-xenios-change-to-hermes)), delete the folder, and delete
XENIO's data in `~/.local/share/xenio`.
