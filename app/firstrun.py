"""``xenio setup``: from "just installed" to "XENIO answers", with one question.

The installer (install.sh) brings the pieces; this makes them one working XENIO: which brain (one key, or none for now), the voice models, Hermes with that
brain and with XENIO's guard, the app in ~/Applications, and at the end a real answer from XENIO, because "installed" only counts once it has spoken.
Safe to run again at any time: what is already right is left alone, a key can be changed, and nothing the user chose in Hermes themselves is touched.

Free on purpose (2026-12-24): both keys offered cost nothing to make and need no card. XENIO then hears with the Mac's own speech recognition and speaks
with its own voice on the Mac, so a free key is enough to talk to it."""

from __future__ import annotations

import asyncio
import getpass
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from app import host
from app.config import DEFAULT_ENV_FILE, PLACEHOLDER, PROJECT_ROOT, Settings, default_hermes_home, load_settings

NABH = "https://api.nabh.cloud/v1"
OPENROUTER = "https://openrouter.ai/api/v1"
KEY_PAGES = {"openrouter": "https://openrouter.ai/settings/keys", "nabh": "https://nabh.cloud"}
FREE_NABH = "gpt-oss-20b"            # the one model of Nabh's free plan (nabh.cloud, read 2026-12-24)
PAID_NABH = "deepseek-v4-1-flash"    # answers only on a paid plan: that is how the plan is found out
FREE_OPENROUTER = "nvidia/nemotron-3.5-super-vl:free"
NABH_SPEECH = {"STT_API_URL": f"{NABH}/models/whisper-large-v3-turbo/audio/transcriptions", "STT_MODEL": "whisper-large-v3-turbo",
               "TTS_API_URL": f"{NABH}/models/kokoro-tts/audio/speech", "TTS_MODEL": "kokoro-tts"}
OURS = ".xenio-made-this"            # in Hermes' folder: its settings are XENIO's to fill, because XENIO installed it
APP_DIR = Path.home() / "Applications" / "XENIO.app"


class SetupError(Exception):
    pass


@dataclass(frozen=True)
class Brain:
    provider: str  # nabh | openrouter
    key: str
    model: str
    free: bool

    @property
    def picker_id(self) -> str:
        return f"custom:nabh:{self.model}" if self.provider == "nabh" else f"openrouter:{self.model}"

    def __repr__(self) -> str:  # the key is never printed, not even by a traceback
        return f"Brain({self.provider}, {self.model}, free={self.free})"


# ---- what is said ------------------------------------------------------------------------------------------------------

def _colour(code: str, text: str) -> str:
    return f"\033[{code}m{text}\033[0m" if sys.stdout.isatty() and not os.environ.get("NO_COLOR") else text


def say(text: str = "") -> None:
    print(f"  {text}" if text else "", flush=True)


def good(text: str) -> None:
    say(_colour("32", "✓ ") + text)


def warn(text: str) -> None:
    say(_colour("33", "! ") + text)


def title(text: str) -> None:
    print(f"\n{_colour('1;35', '▸')} {_colour('1', text)}", flush=True)


# ---- settings files ----------------------------------------------------------------------------------------------------

def write_env(path: Path, values: Mapping[str, str]) -> None:
    """Sets ``values`` in a .env and leaves every other line as it is. Only its owner can read it; a crash never leaves half a file."""
    for name, value in values.items():
        if not re.fullmatch(r"[A-Z][A-Z0-9_]*", name) or re.search(r"[\r\n\0]", value):
            raise SetupError(f"{name} cannot be written to {path.name}")
    lines = path.read_text(encoding="utf-8").splitlines() if path.is_file() else []
    left = dict(values)
    out = []
    for line in lines:
        m = re.match(r"^\s*(?:export\s+)?([A-Z][A-Z0-9_]*)\s*=", line)
        if m and m.group(1) in values:
            if m.group(1) in left:
                out.append(f"{m.group(1)}={_quoted(left.pop(m.group(1)))}")
            continue  # the same name twice: the first line has the new value
        out.append(line)
    out += [f"{name}={_quoted(value)}" for name, value in left.items()]
    path.parent.mkdir(parents=True, exist_ok=True)
    fresh = path.with_name(path.name + ".new")
    fd = os.open(fresh, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")
    os.replace(fresh, path)


def _quoted(value: str) -> str:
    return value if re.fullmatch(r"[\w./:@+,=-]*", value) else "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"


# ---- the key ------------------------------------------------------------------------------------------------------------

def provider_of(key: str) -> str:
    key = key.strip()
    return "openrouter" if key.startswith("sk-or-") else "nabh" if key.startswith("nbh_") else ""


def _ask(url: str, key: str, payload: dict | None = None, timeout: float = 40.0, opener=urllib.request.urlopen) -> tuple[int, dict]:
    """(HTTP status, answer). 0: the internet did not get there."""
    request = urllib.request.Request(url, data=json.dumps(payload).encode() if payload is not None else None, headers={
        "Authorization": f"Bearer {key}", "Content-Type": "application/json", "User-Agent": "XENIO setup"})
    try:
        with opener(request, timeout=timeout) as answer:
            body = json.loads(answer.read() or b"{}")
            return int(getattr(answer, "status", 200)), body if isinstance(body, dict) else {}
    except urllib.error.HTTPError as exc:
        return exc.code, {}
    except (OSError, ValueError):
        return 0, {}


def check_key(key: str, provider: str = "", ask=_ask, free_models: Callable[[], list[str]] | None = None) -> Brain:
    """The brain this key gives, tried for real (a word or two: well under a paisa). SetupError in plain words when it gives none."""
    key = key.strip()
    provider = provider or provider_of(key)
    if not provider:
        raise SetupError("that does not look like a key: OpenRouter's start with sk-or-, Nabh's with nbh_")
    if provider == "openrouter":
        status, _ = ask(f"{OPENROUTER}/key", key)
        _judge(status, "OpenRouter")
        listed = (free_models or _free_models)()
        return Brain("openrouter", key, FREE_OPENROUTER if not listed or FREE_OPENROUTER in listed else listed[0], True)

    def answers(model: str) -> int:
        return ask(f"{NABH}/chat/completions", key, {"model": model, "max_tokens": 16, "messages": [{"role": "user", "content": "Say hi."}]})[0]

    status = answers(PAID_NABH)
    if status == 200:
        return Brain("nabh", key, PAID_NABH, False)
    if status == 0:
        _judge(status, "Nabh")
    free = answers(FREE_NABH)
    _judge(free, "Nabh")
    if status == 429 or status >= 500:  # busy, not refused: the free plan is assumed only when the paid model is really refused
        return Brain("nabh", key, PAID_NABH, False)
    return Brain("nabh", key, FREE_NABH, True)


def _judge(status: int, who: str) -> None:
    if status == 200:
        return
    if status == 0:
        raise SetupError(f"{who} could not be reached: check the internet connection")
    if status in (401, 403):
        raise SetupError(f"{who} does not accept this key: copy it again, all of it")
    if status == 402:
        raise SetupError(f"this {who} account has no credit left")
    raise SetupError(f"{who} had a problem just now ({status}): try again in a minute")


def _free_models() -> list[str]:
    from app.hermes.models import MEASURED, ModelChoice

    live = [m["id"].partition(":")[2] for m in ModelChoice(PROJECT_ROOT / "data").live_free()]
    first = [m["id"].partition(":")[2] for m in MEASURED if m["provider"] == "OpenRouter"]
    return [m for m in first if m in live] + [m for m in live if m not in first]


def _open_page(url: str) -> None:
    if host.WINDOWS:
        host.show(url)
        return
    if sys.platform == "darwin":
        subprocess.run(["/usr/bin/open", url], check=False)
    elif os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"):  # over ssh a browser in the terminal would only be in the way
        import webbrowser

        webbrowser.open(url)


def ask_for_key(read=input, secret=getpass.getpass, open_page=None, check=check_key) -> Brain | None:
    """The one question. None: later."""
    open_page = open_page or _open_page
    say("XENIO needs a brain. Both of these are free to start and need no card:")
    say()
    say("  1  OpenRouter   free models, works everywhere (about 50 requests a day)")
    say("  2  Nabh         50 free credits; a paid plan adds the War Room, pictures and Hindi voice")
    say()
    while True:
        said = read("  Type 1 or 2 to open its page and make a key, or press Return to do this later: ").strip()
        if not said:
            return None
        given = provider_of(said)  # the key itself, pasted here
        if given and sys.stdout.isatty():
            print("\033[1A\033[2K  (key received)", flush=True)  # it does not stay readable in the window
        provider = given or {"1": "openrouter", "2": "nabh"}.get(said, "")
        if not provider:
            warn("Type 1, 2, or just press Return.")
            continue
        if not given:
            open_page(KEY_PAGES[provider])
            say(f"Its page, in your browser: {KEY_PAGES[provider]} . Sign in, make a key, copy it.")
        for _ in range(4):
            key = said if given else secret("  Paste the key here (it stays hidden), then Return: ").strip()
            if not key:
                break
            say("Trying it...")
            try:
                brain = check(key, provider_of(key) or provider)
            except SetupError as exc:
                warn(str(exc)[0].upper() + str(exc)[1:] + ".")
                given = ""
                continue
            good(f"It works: {brain.model}" + (" (free)" if brain.free else ""))
            return brain


def saved_brain(path: Path | None = None) -> Brain | None:
    """The brain chosen at an earlier set-up, from XENIO's .env: a set-up that stopped half way is finished with it."""
    from dotenv import dotenv_values

    from app.hermes.models import ModelChoice

    path = path or DEFAULT_ENV_FILE
    env = {k: str(v or "").strip() for k, v in dotenv_values(path).items()} if path.is_file() else {}
    nabh = env.get("NABH_API_KEY") or (env.get("STT_API_KEY", "") if "nabh.cloud" in env.get("STT_API_URL", "") else "")
    if nabh and nabh != PLACEHOLDER:
        only = env.get("NABH_ONLY_MODEL", "")
        return Brain("nabh", nabh, only or PAID_NABH, bool(only))
    key = env.get("OPENROUTER_API_KEY", "")
    if key and key != PLACEHOLDER:
        chosen = ModelChoice(load_settings(path).data_dir).current()
        return Brain("openrouter", key, chosen.partition(":")[2] if chosen.startswith("openrouter:") else FREE_OPENROUTER, True)
    return None


def env_for(brain: Brain) -> dict[str, str]:
    """What XENIO's own .env needs for this brain."""
    if brain.provider == "openrouter":
        return {"OPENROUTER_API_KEY": brain.key}
    if brain.free:  # speech in the cloud is not on the free plan: the Mac hears and speaks by itself
        return {"NABH_API_KEY": brain.key, "NABH_ONLY_MODEL": brain.model, "STT_API_KEY": "", "TTS_API_KEY": ""}
    return {"NABH_API_KEY": brain.key, "NABH_ONLY_MODEL": "", "STT_API_KEY": brain.key, "TTS_API_KEY": brain.key, **NABH_SPEECH}


# ---- Hermes --------------------------------------------------------------------------------------------------------------

def hermes_is_ours(home: Path) -> bool:
    """XENIO may choose Hermes' model: XENIO installed it, or nobody has chosen one yet."""
    from app.hermes.model_info import read_model_setup

    return (home / OURS).exists() or not read_model_setup(home).model


def _knows(home: Path, provider: str) -> bool:
    """Hermes' settings name this provider already."""
    from app.hermes.model_info import _block

    try:
        text = (home / "config.yaml").read_text(encoding="utf-8")
    except OSError:
        return False
    return bool(re.search(rf"^[ \t]+{re.escape(provider)}:", _block(text, "providers"), re.M)) or bool(
        re.search(rf"provider:[ \t]*['\"]?{re.escape(provider)}\b", _block(text, "model") + _block(text, "fallback_providers")))


def set_up_hermes(brain: Brain, command: tuple[str, ...], home: Path, choose: bool, run=subprocess.run) -> None:
    """Hermes gets the key (in its own .env, where it keeps keys) and, when ``choose``, this brain as its model."""
    if not choose and _knows(home, brain.provider):
        return  # their own Hermes, already set up for this: not a letter of it is changed
    if brain.provider == "nabh":
        settings = [("providers.nabh.base_url", NABH), ("providers.nabh.api_mode", "chat_completions"), ("providers.nabh.key_env", "NABH_API_KEY")]
        write_env(home / ".env", {"NABH_API_KEY": brain.key})
    else:
        settings = []
        write_env(home / ".env", {"OPENROUTER_API_KEY": brain.key})
    if choose:
        settings += [("model.provider", brain.provider), ("model.default", brain.model)]
    for name, value in settings:
        try:
            done = run([command[0], "config", "set", name, value], capture_output=True, text=True, timeout=600, stdin=subprocess.DEVNULL,
                       env={**os.environ, "HERMES_HOME": str(home)})
        except (OSError, subprocess.SubprocessError) as exc:
            raise SetupError(f"Hermes could not be set up ({type(exc).__name__})") from None
        if done.returncode != 0:
            lines = (done.stderr or done.stdout or "").strip().splitlines()
            raise SetupError(f"Hermes refused {name}: {lines[-1][:160] if lines else 'no reason given'}")


async def first_words(settings: Settings, timeout: float = 150.0) -> str:
    """One real turn: the proof that the key, the model, Hermes and XENIO's guard work together."""
    from app.hermes.adapter import HermesAcpClient
    from app.hermes.client import HermesError

    client = HermesAcpClient(settings.hermes, session_file=None)
    try:
        reply = await asyncio.wait_for(client.send_message(
            f"You have just been installed on this {host.THIS}. Greet your user in one short, warm sentence. Use no tools."), timeout)
        return " ".join((reply.text or "").split())
    except asyncio.TimeoutError:
        raise SetupError("no answer yet: the model may be busy") from None
    except HermesError as exc:
        raise SetupError(str(exc)[:240]) from None
    finally:
        await client.close()


# ---- the voice models ------------------------------------------------------------------------------------------------------

def hears_here(settings: Settings) -> bool:
    """XENIO's own ears, which need no key: on a Mac those are Apple's, elsewhere a model that has to be fetched once."""
    return not host.MAC and settings.voice.stt_engine == "local"


def fetch_models(settings: Settings, line=None) -> list[str]:
    """Everything that runs on this Mac, at the same time. What did not arrive is named, never fatal: XENIO fetches it at its next start."""
    from app.voice.models import ensure_kokoro
    from app.voice.vad import ensure_vad_model
    from app.voice.wakeword import ensure_kws_model

    where = settings.models_dir
    where.mkdir(parents=True, exist_ok=True)
    state: dict[str, tuple[int, int]] = {}
    lock = threading.Lock()
    show = line or _progress_line()

    def progress(done: int, total: int) -> None:
        with lock:
            state["voice"] = (done, total)
            show(done, total)

    jobs: dict[str, Callable[[], object]] = {
        "its voice": lambda: ensure_kokoro(where, progress), "the wake word (Hey XENIO)": lambda: ensure_kws_model(where),
        "knowing when you stop talking": lambda: ensure_vad_model(where)}
    if hears_here(settings):
        from app.voice.local_stt import ensure_moonshine

        jobs["hearing you without a key"] = lambda: ensure_moonshine(where)
    failed, whys = [], []
    with ThreadPoolExecutor(len(jobs)) as pool:
        for name, job in [(name, pool.submit(job)) for name, job in jobs.items()]:
            try:
                job.result()
            except Exception as exc:  # noqa: BLE001 - said below; each of them is optional
                failed.append(name)
                whys.append(f"{name}: {str(exc)[:200] or type(exc).__name__}")
    if state and sys.stdout.isatty():
        print("\r\033[K", end="", flush=True)
    for why in whys:
        print(f"  {why}", flush=True)
    return failed


def _progress_line() -> Callable[[int, int], None]:
    last = [0.0]

    def show(done: int, total: int) -> None:
        if sys.stdout.isatty() and time.monotonic() - last[0] > 0.2:
            last[0] = time.monotonic()
            share = done / total if total else 0
            bar = "█" * int(share * 24)
            print(f"\r  {bar:░<24} {done / 1e6:4.0f} of {total / 1e6:.0f} MB", end="", flush=True)

    return show


# ---- the app ----------------------------------------------------------------------------------------------------------------

def make_app(bundle: Path, target: Path = APP_DIR) -> Path:
    """XENIO in ~/Applications, for Spotlight, Launchpad and the Dock. A small door to the real one, which has to stay in XENIO's folder."""
    if target.exists() and not (target / "Contents" / "MacOS" / "open-xenio").exists():
        raise SetupError(f"{target} is another app, so it was left alone")
    tmp = target.with_name(".XENIO.app.new")
    shutil.rmtree(tmp, ignore_errors=True)
    (tmp / "Contents" / "MacOS").mkdir(parents=True)
    (tmp / "Contents" / "Resources").mkdir()
    icon = bundle / "Contents" / "Resources" / "XENIO.icns"
    if icon.is_file():
        shutil.copyfile(icon, tmp / "Contents" / "Resources" / "XENIO.icns")
    (tmp / "Contents" / "Info.plist").write_text("""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleIdentifier</key><string>local.xenio.door</string>
  <key>CFBundleName</key><string>XENIO</string>
  <key>CFBundleExecutable</key><string>open-xenio</string>
  <key>CFBundleIconFile</key><string>XENIO</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>1.0</string>
  <key>LSUIElement</key><true/>
</dict></plist>
""", encoding="utf-8")
    script = tmp / "Contents" / "MacOS" / "open-xenio"
    where = str(bundle).replace("'", "'\\''")
    script.write_text(f"#!/bin/sh\nexec /usr/bin/open '{where}'\n", encoding="utf-8")
    script.chmod(0o755)
    subprocess.run(["/usr/bin/codesign", "--force", "--sign", "-", str(tmp)], capture_output=True, check=False)
    if target.exists():
        shutil.rmtree(target)
    os.replace(tmp, target)
    return target


# Read by PowerShell from the environment, so that a folder with a quote in its name changes nothing.
_SHORTCUT = """$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:XENIO_LINK)
$s.TargetPath = $env:XENIO_PY; $s.Arguments = '-X utf8 -m app.main --ui'; $s.WorkingDirectory = $env:XENIO_AT; $s.IconLocation = $env:XENIO_ICON
$s.Description = 'XENIO, your assistant'; $s.Save()"""


def add_to_menu(root: Path = PROJECT_ROOT, run=subprocess.run) -> str:
    """XENIO among your apps: a shortcut in the Start menu on Windows, a .desktop file on Linux."""
    icon = root / "native" / "icons" / ("xenio.ico" if host.WINDOWS else "xenio.png")
    if host.WINDOWS:
        link = Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "XENIO.lnk"
        link.parent.mkdir(parents=True, exist_ok=True)
        done = run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", _SHORTCUT], capture_output=True, text=True, timeout=60, creationflags=host.NO_WINDOW,
                   env={**os.environ, "XENIO_LINK": str(link), "XENIO_PY": str(root / ".venv" / "Scripts" / "pythonw.exe"), "XENIO_AT": str(root), "XENIO_ICON": str(icon)})
        if done.returncode != 0 or not link.is_file():
            raise SetupError((done.stderr or "Windows made no shortcut").strip()[:160])
        return "XENIO is in your Start menu"
    folder = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "applications"
    folder.mkdir(parents=True, exist_ok=True)
    quoted = '"' + str(root / "bin" / "xenio").translate(str.maketrans({c: "\\\\" + c if c != "\\" else "\\\\\\\\" for c in '"`$\\'})).replace("%", "%%") + '"'  # as the .desktop rules want it
    (folder / "xenio.desktop").write_text(f"[Desktop Entry]\nType=Application\nName=XENIO\nComment=An assistant that hears you and works on your computer\nExec={quoted}\nIcon={icon}\n"
                                          "Terminal=false\nCategories=Utility;\nStartupNotify=false\n", encoding="utf-8")
    return "XENIO is in your apps"


def open_xenio(root: Path = PROJECT_ROOT) -> None:
    """XENIO on its own: it goes on when this terminal is closed."""
    python = root / ".venv" / ("Scripts/python.exe" if host.WINDOWS else "bin/python")
    subprocess.Popen([str(python), "-X", "utf8", "-m", "app.main", "--ui"], cwd=root, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **host.apart())


# ---- all of it ----------------------------------------------------------------------------------------------------------------

def has_brain(settings: Settings, home: Path) -> bool:
    """XENIO can already think: it has a key, or Hermes has a model its user chose."""
    from app.hermes.model_info import read_model_setup

    return bool(settings.hermes.nabh and settings.hermes.nabh.api_key) or saved_brain() is not None or (
        bool(read_model_setup(home).model) and not (home / OURS).exists())


def run_code() -> int:
    """Only the terminal agent (`xenio code --setup`, and `xenio setup` on Linux): its key, and whether it can run code here."""
    from app.foundry import sandbox

    title("The key for XENIO Code")
    if not sys.stdin.isatty():
        warn("This asks one question, so it needs a terminal")
        return 2
    if saved_brain() is None or input("  There is a key already. Press Return to keep it, or type c to change it: ").strip().lower() == "c":
        brain = ask_for_key()
        if brain is not None:
            write_env(DEFAULT_ENV_FILE, env_for(brain))
            good(f"Saved in {DEFAULT_ENV_FILE}, readable only by you")
    if sandbox.why_not():
        warn(f"It can read and edit, but not run anything yet: {sandbox.why_not()}")
    if saved_brain() is None:
        say("One thing is left: a free key. Run `xenio code --setup` when you have two minutes.")
        return 1
    say("In a project folder: xenio code")
    return 0


async def run(ask: bool = True, open_it: bool = False, talk: bool = True) -> int:
    settings = load_settings()
    home = default_hermes_home()
    command = settings.hermes.command
    hermes = shutil.which(command[0])
    problems: list[str] = []

    title("Its brain")
    brain: Brain | None = None
    if ask and sys.stdin.isatty():
        if has_brain(settings, home):
            good("XENIO already has one")
            if input("  Press Return to keep it, or type c to change it: ").strip().lower() == "c":
                brain = ask_for_key()
        else:
            brain = ask_for_key()
    elif not has_brain(settings, home):
        warn("No key yet: run `xenio setup` when you have one")
    else:
        good("XENIO already has one")
    if brain is not None:
        write_env(DEFAULT_ENV_FILE, env_for(brain))
        settings = load_settings()

    if hermes is None:
        problems.append("Hermes Agent is not installed: run XENIO's install line again")
    else:
        title("Hermes, the engine under the chat")
        if command[0] == "hermes":  # started from the Dock there may be no PATH to find it with
            write_env(DEFAULT_ENV_FILE, {"HERMES_COMMAND": f"{_quoted_for_command(hermes)} acp"})
            settings = load_settings()
            command = settings.hermes.command
        try:
            use = brain or saved_brain()
            if use is not None:
                await asyncio.to_thread(set_up_hermes, use, command, home, hermes_is_ours(home))
            if brain is not None:
                from app.hermes.models import ModelChoice

                settings.data_dir.mkdir(parents=True, exist_ok=True)
                ModelChoice(settings.data_dir, hermes_home=home).save(brain.picker_id, "chosen at set-up")
            from app.hermes.guard import install_guard

            status = await asyncio.to_thread(install_guard, command, settings.data_dir / "backups")
            if status.ok:
                good("connected, with XENIO's safety guard in front of every tool")
            else:
                problems.append("XENIO's safety guard is not on: run `xenio setup` again")
        except (SetupError, OSError, RuntimeError) as exc:
            problems.append(str(exc))

    title(f"Its ears and voice (once, about {250 if hears_here(settings) else 140} MB; they run on this {host.THIS})")
    missing = await asyncio.to_thread(fetch_models, settings)
    if missing:
        problems.append("not downloaded yet: " + ", ".join(missing) + " (run `xenio setup` again on a better connection)")
    else:
        good("ready")

    if not host.MAC:
        try:
            good(add_to_menu())
        except (SetupError, OSError, subprocess.SubprocessError) as exc:
            warn(f"XENIO could not be added to your apps: {exc}")
    if sys.platform == "darwin":
        from app.overlay import APP_BUNDLE

        if APP_BUNDLE.exists():
            try:
                make_app(APP_BUNDLE)
                good("XENIO is in your Applications: open it with Spotlight, or keep it in the Dock")
            except (SetupError, OSError) as exc:
                warn(str(exc))

    if talk and hermes is not None and has_brain(settings, home) and not problems:
        title("Its first words")
        try:
            words = await first_words(settings)
            good(f"XENIO: {words}" if words else "it answered, without words")
        except SetupError as exc:
            problems.append(f"XENIO did not answer yet: {exc}")

    print()
    for line in problems:
        warn(line)
    if not has_brain(settings, home):
        say("One thing is left: a free key. Run `xenio setup` when you have two minutes.")
    if open_it and not host.MAC and hermes is not None:
        open_xenio()
        say('XENIO is opening in a window of its own. Allow the microphone if you are asked, then say: "Hey XENIO".')
    if open_it and sys.platform == "darwin":
        from app.overlay import APP_BUNDLE

        if APP_BUNDLE.exists():
            subprocess.run(["/usr/bin/open", str(APP_BUNDLE)], check=False)
            say("XENIO is opening. macOS asks what it may do: Microphone and Speech Recognition so you can talk to it,")
            say("Accessibility and Screen Recording so it can work on your Mac. Then say: \"Hey XENIO\".")
    return 1 if problems else 0


def _quoted_for_command(path: str) -> str:
    import shlex

    return f'"{path}"' if host.WINDOWS and " " in path else path if host.WINDOWS else shlex.quote(path)
